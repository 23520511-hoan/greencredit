"""
Stateful fuzz test (Hypothesis): random sequences of deposits, withdrawals, loan requests,
approvals, repayments, liquidations, cancellations and time jumps. After every step the
pool's accounting must hold:
  1. locked_collateral == sum of collateral of REQUESTED and ACTIVE loans
  2. total_lent       == sum of principal of ACTIVE loans
  3. contract balance == cash + locked_collateral   (internal accounting matches the ETH actually held)
  4. total_shares     == sum of the lenders' shares
  5. pool_value       == independent Python model of the pool (deposits - withdrawals + interest - default losses
                           - write-down of ACTIVE loans past the first day boundary after their due date)
  6. overdue_writedown == sum of max(principal - collateral, 0) of ACTIVE loans whose bucket is <= synced_day
                           (the bucket bookkeeping never loses or double-counts a write-down)
"""
import json
import os

from ape import accounts, chain, project
from ape.exceptions import ContractLogicError
from eth_account import Account
from hypothesis import HealthCheck, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from conftest import DAY, ETH, INPUT_HASH, MODEL_HASH, SIGNER_KEY
from scripts.signer import sign_attestation

REQUESTED, ACTIVE = 1, 2
STATS = {}          # successful calls per action over the whole run (written to FUZZ_STATS if set)


def _count(name):
    STATS[name] = STATS.get(name, 0) + 1


class PoolMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.admin, self.l1, self.l2, self.b1, self.b2 = (accounts.test_accounts[i] for i in range(5))
        # the test chain keeps balances across the 200 runs and old pools keep their ETH: top up from spare accounts
        donors = [accounts.test_accounts[i] for i in range(5, 10)]
        for a in (self.l1, self.l2, self.b1, self.b2):
            if a.balance < 500 * ETH:
                donor = max(donors, key=lambda d: d.balance)
                donor.transfer(a, 1000 * ETH)
        self.c = self.admin.deploy(project.GreenLending, Account.from_key(SIGNER_KEY).address)
        self.lenders = [self.l1, self.l2]
        self.borrowers = [self.b1, self.b2]
        self.model_value = 0          # independent accounting of pool value (wei)
        self.nonce = 0
        self.c.deposit(sender=self.l1, value=40 * ETH)   # seed liquidity, so loans can be approved from step 1
        self.model_value += 40 * ETH

    # ---------------------------------------------------------------- lender actions
    @rule(i=st.integers(0, 1), eth=st.integers(1, 30))
    def deposit(self, i, eth):
        self.c.deposit(sender=self.lenders[i], value=eth * ETH)
        self.model_value += eth * ETH
        _count("deposit")

    @rule(i=st.integers(0, 1), frac=st.integers(1, 100))
    def withdraw(self, i, frac):
        who = self.lenders[i]
        shares = self.c.shares(who) * frac // 100
        if shares == 0:
            return
        amount = shares * self._model_pool_value(chain.pending_timestamp) // self.c.total_shares()
        try:
            tx = self.c.withdraw(shares, sender=who)
            paid = tx.events[-1].amount
            assert abs(paid - amount) <= 10                # paid at the written-down share price
            self.model_value -= paid
            _count("withdraw")
        except ContractLogicError:
            assert amount > self.c.available_liquidity()   # only allowed reason to fail

    # ---------------------------------------------------------------- borrower actions
    @rule(j=st.integers(0, 1), amount=st.integers(1, 5), coll_pct=st.integers(10, 100), days=st.integers(1, 90))
    def request(self, j, amount, coll_pct, days):
        self.c.request_loan(amount * ETH, days * DAY, INPUT_HASH, sender=self.borrowers[j], value=amount * ETH * coll_pct // 100)
        _count("request")

    @rule(j=st.integers(0, 1), amount=st.integers(1, 5), tier=st.integers(1, 3), days=st.integers(1, 90),
          extra_pct=st.integers(0, 30))
    def borrow(self, j, amount, tier, days, extra_pct):
        """Request with enough collateral for the tier, then approve at once (keeps ACTIVE loans common)."""
        coll = amount * ETH * (self.c.tier_collateral_bps(tier) // 100 + extra_pct) // 100
        self.c.request_loan(amount * ETH, days * DAY, INPUT_HASH, sender=self.borrowers[j], value=max(coll, 1))
        _count("request")
        self._approve(self.c.loan_count() - 1, tier, 1 + j)

    def _approve(self, lid, tier, esg):
        loan = self.c.loans(lid)
        self.nonce += 1
        expiry = chain.pending_timestamp + 3600
        sig = sign_attestation(SIGNER_KEY, chain_id=chain.chain_id, contract=self.c.address, borrower=loan.borrower,
                               loan_id=lid, principal=loan.principal, duration=loan.duration, tier=tier,
                               esg_group=esg, model_hash=MODEL_HASH, input_hash=INPUT_HASH, nonce=self.nonce,
                               expiry=expiry)
        try:
            self.c.approve_loan(lid, tier, esg, MODEL_HASH, self.nonce, expiry, sig["v"], sig["r"], sig["s"],
                                sender=self._acct(loan.borrower))
            _count("approve")
        except ContractLogicError as e:
            _count("approve_reverted:" + ("collateral" if "Insufficient collateral" in str(e) else "liquidity"))
            assert "Insufficient collateral" in str(e) or "Pool liquidity too low" in str(e)

    @rule(data=st.data())
    def approve(self, data):
        _count("approve_called")
        reqs = [i for i in range(self.c.loan_count()) if self.c.loans(i).status == REQUESTED]
        if not reqs:
            return
        lid = data.draw(st.sampled_from(reqs))
        loan = self.c.loans(lid)
        # mostly a tier the collateral allows (so loans get approved and later repaid), sometimes any tier
        ok = [t for t in (1, 2, 3) if loan.collateral * 10_000 >= loan.principal * self.c.tier_collateral_bps(t)]
        any_tier = data.draw(st.integers(0, 4)) == 0
        tier = data.draw(st.sampled_from(ok if ok and not any_tier else [1, 2, 3]))
        esg = data.draw(st.integers(1, 3))
        self._approve(lid, tier, esg)

    @rule(data=st.data())
    def repay(self, data):
        act = [i for i in range(self.c.loan_count()) if self.c.loans(i).status == ACTIVE]
        if not act:
            return
        # mostly a loan that can still be repaid, sometimes any (to hit "Overdue")
        now = chain.pending_timestamp
        open_ = [i for i in act if now <= self.c.loans(i).due + self.c.grace_period()]
        lid = data.draw(st.sampled_from(open_ if open_ and data.draw(st.integers(0, 4)) else act))
        loan = self.c.loans(lid)
        due = self.c.amount_due(lid)
        try:
            self.c.repay_loan(lid, sender=self._acct(loan.borrower), value=due)
            self.model_value += due - loan.principal
            _count("repay")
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
            _count("liquidate")
        except ContractLogicError as e:
            assert "Not overdue" in str(e)

    @rule(data=st.data())
    def cancel(self, data):
        reqs = [i for i in range(self.c.loan_count()) if self.c.loans(i).status == REQUESTED]
        if reqs:
            lid = data.draw(st.sampled_from(reqs))
            self.c.cancel_request(lid, sender=self._acct(self.c.loans(lid).borrower))
            _count("cancel")

    @rule(days=st.integers(1, 30))
    def time_passes(self, days):
        chain.pending_timestamp += days * DAY
        _count("time_passes")

    @rule()
    def sync(self):
        self.c.sync(sender=self.admin)
        _count("sync")

    def teardown(self):
        _count("runs")
        path = os.environ.get("FUZZ_STATS")
        if path:
            with open(path, "w") as f:
                json.dump(STATS, f)

    def _writedown(self, loan):
        return max(loan.principal - loan.collateral, 0)

    def _model_pool_value(self, ts):
        """Realised value minus the write-down of ACTIVE loans whose bucket (due // DAY + 1) is reached at ts."""
        loans = [self.c.loans(i) for i in range(self.c.loan_count())]
        wd = sum(self._writedown(l) for l in loans if l.status == ACTIVE and l.due // DAY + 1 <= ts // DAY)
        return self.model_value - wd

    def _acct(self, address):
        return next(a for a in self.borrowers if a.address == address)

    # ---------------------------------------------------------------- invariants
    @invariant()
    def accounting_holds(self):
        loans = [self.c.loans(i) for i in range(self.c.loan_count())]
        assert self.c.locked_collateral() == sum(l.collateral for l in loans if l.status in (REQUESTED, ACTIVE))
        assert self.c.total_lent() == sum(l.principal for l in loans if l.status == ACTIVE)
        assert self.c.balance == self.c.cash() + self.c.locked_collateral()
        assert self.c.total_shares() == sum(self.c.shares(a) for a in self.lenders)
        # a view may run at the head or the pending timestamp; they differ by ~1 s
        pv = self.c.pool_value()
        assert min(abs(pv - self._model_pool_value(t)) for t in (chain.blocks.head.timestamp, chain.pending_timestamp)) <= 10
        synced = self.c.synced_day()
        assert self.c.overdue_writedown() == sum(self._writedown(l) for l in loans
                                                 if l.status == ACTIVE and l.due // DAY + 1 <= synced)
        assert self.c.overdue_writedown() <= self.c.total_lent()


TestPoolInvariants = PoolMachine.TestCase
# quick by default (25 runs x 30 steps); FUZZ=thorough for the report run (200 runs x 50 steps)
_THOROUGH = os.environ.get("FUZZ") == "thorough"
TestPoolInvariants.settings = settings(max_examples=200 if _THOROUGH else 25,
                                       stateful_step_count=50 if _THOROUGH else 30, deadline=None,
                                       suppress_health_check=list(HealthCheck))
