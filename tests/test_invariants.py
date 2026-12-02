"""
Stateful fuzz test (Hypothesis): random sequences of deposits, withdrawals, loan requests,
approvals, repayments, liquidations, cancellations and time jumps. After every step the
pool's accounting must hold:
  1. locked_collateral == sum of collateral of REQUESTED and ACTIVE loans
  2. total_lent       == sum of principal of ACTIVE loans
  3. contract balance == cash + locked_collateral (no forced ETH actions in this fuzz test)
  4. total_shares     == sum of the lenders' shares
  5. pool_value       == independent Python model of the pool minus overdue write-down
"""
from ape import accounts, chain, project
from ape.exceptions import ContractLogicError
from eth_account import Account
from hypothesis import HealthCheck, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from conftest import DAY, ETH, INPUT_HASH, MODEL_HASH, SIGNER_KEY
from scripts.signer import sign_attestation

REQUESTED, ACTIVE = 1, 2


class PoolMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.admin, self.l1, self.l2, self.b1, self.b2 = (accounts.test_accounts[i] for i in range(5))
        self.c = self.admin.deploy(project.GreenLending, Account.from_key(SIGNER_KEY).address)
        self.lenders = [self.l1, self.l2]
        self.borrowers = [self.b1, self.b2]
        self.model_value = 0          # independent pool accounting before overdue write-down (wei)
        self.nonce = 0

    # ---------------------------------------------------------------- lender actions
    @rule(i=st.integers(0, 1), eth=st.integers(1, 20))
    def deposit(self, i, eth):
        self.c.deposit(sender=self.lenders[i], value=eth * ETH)
        self.model_value += eth * ETH

    @rule(i=st.integers(0, 1), frac=st.integers(1, 100))
    def withdraw(self, i, frac):
        who = self.lenders[i]
        shares = self.c.shares(who) * frac // 100
        if shares == 0:
            return
        amount = shares * self.c.pool_value() // self.c.total_shares()
        try:
            self.c.withdraw(shares, sender=who)
            self.model_value -= amount
        except ContractLogicError:
            assert amount > self.c.available_liquidity()   # only allowed reason to fail

    # ---------------------------------------------------------------- borrower actions
    @rule(j=st.integers(0, 1), amount=st.integers(1, 5), coll_pct=st.integers(10, 100), days=st.integers(1, 60))
    def request(self, j, amount, coll_pct, days):
        self.c.request_loan(amount * ETH, days * DAY, INPUT_HASH, sender=self.borrowers[j], value=amount * ETH * coll_pct // 100)

    @rule(data=st.data())
    def approve(self, data):
        reqs = [i for i in range(self.c.loan_count()) if self.c.loans(i).status == REQUESTED]
        if not reqs:
            return
        lid = data.draw(st.sampled_from(reqs))
        tier, esg = data.draw(st.integers(1, 3)), data.draw(st.integers(1, 3))
        loan = self.c.loans(lid)
        self.nonce += 1
        expiry = chain.pending_timestamp + 3600
        sig = sign_attestation(
            SIGNER_KEY,
            chain_id=chain.chain_id,
            contract=self.c.address,
            borrower=loan.borrower,
            loan_id=lid,
            principal=loan.principal,
            duration=loan.duration,
            tier=tier,
            esg_group=esg,
            model_hash=MODEL_HASH,
            input_hash=INPUT_HASH,
            nonce=self.nonce,
            expiry=expiry,
        )
        try:
            self.c.approve_loan(lid, tier, esg, MODEL_HASH, self.nonce, expiry, sig["v"], sig["r"], sig["s"],
                                sender=self._acct(loan.borrower))
        except ContractLogicError as e:
            assert "Insufficient collateral" in str(e) or "Pool liquidity too low" in str(e)

    @rule(data=st.data())
    def repay(self, data):
        act = [i for i in range(self.c.loan_count()) if self.c.loans(i).status == ACTIVE]
        if not act:
            return
        lid = data.draw(st.sampled_from(act))
        loan = self.c.loans(lid)
        due = self.c.amount_due(lid)
        try:
            self.c.repay_loan(lid, sender=self._acct(loan.borrower), value=due)
            self.model_value += due - loan.principal
        except ContractLogicError as e:
            assert "Overdue" in str(e)

    @rule(data=st.data())
    def liquidate(self, data):
        act = [i for i in range(self.c.loan_count()) if self.c.loans(i).status == ACTIVE]
        if not act or self.c.shares(self.l1) == 0:
            return
        lid = data.draw(st.sampled_from(act))
        loan = self.c.loans(lid)
        try:
            self.c.liquidate_loan(lid, sender=self.l1)
            self.model_value -= loan.principal - loan.collateral
        except ContractLogicError as e:
            assert "Not overdue" in str(e)

    @rule(data=st.data())
    def cancel(self, data):
        reqs = [i for i in range(self.c.loan_count()) if self.c.loans(i).status == REQUESTED]
        if reqs:
            lid = data.draw(st.sampled_from(reqs))
            self.c.cancel_request(lid, sender=self._acct(self.c.loans(lid).borrower))

    @rule(days=st.integers(1, 90))
    def time_passes(self, days):
        chain.pending_timestamp += days * DAY
        chain.mine()
        # Keep write-down buckets synced after each time jump (400-day sync limit).
        while self.c.synced_day() < chain.blocks.head.timestamp // DAY:
            self.c.sync(sender=self.admin)

    def _acct(self, address):
        return next(a for a in self.borrowers if a.address == address)

    # ---------------------------------------------------------------- invariants
    @invariant()
    def accounting_holds(self):
        loans = [self.c.loans(i) for i in range(self.c.loan_count())]
        active = [l for l in loans if l.status == ACTIVE]
        assert self.c.locked_collateral() == sum(l.collateral for l in loans if l.status in (REQUESTED, ACTIVE))
        assert self.c.total_lent() == sum(l.principal for l in active)
        assert self.c.balance == self.c.cash() + self.c.locked_collateral()
        assert self.c.total_shares() == sum(self.c.shares(a) for a in self.lenders)

        # Week 5: active loans lose uncovered principal at the first day boundary after due.
        today = chain.blocks.head.timestamp // DAY
        writedown = sum(max(l.principal - l.collateral, 0) for l in active if today >= l.due // DAY + 1)
        expected = self.model_value - writedown
        assert abs(self.c.pool_value() - expected) <= 10   # integer-division rounding only


TestPoolInvariants = PoolMachine.TestCase
# quick by default (25 runs x 30 steps); FUZZ=thorough for the report run (200 runs x 50 steps)
import os  # noqa: E402
_THOROUGH = os.environ.get("FUZZ") == "thorough"
TestPoolInvariants.settings = settings(max_examples=200 if _THOROUGH else 25,
                                       stateful_step_count=50 if _THOROUGH else 30, deadline=None,
                                       suppress_health_check=list(HealthCheck))