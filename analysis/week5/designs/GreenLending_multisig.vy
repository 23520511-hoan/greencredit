# pragma version ^0.4.3
"""
@title GreenLending, T4-10 design: 2-of-3 multisig attestation
@notice Partially collateralised ETH lending pool. Loan terms (collateral ratio,
        interest rate) come from an AI risk tier and a simulated ESG group,
        delivered as an EIP-712 score attestation signed off-chain by the
        registered signer.
        Week 3: tier table recalibrated by the pool stress test; pause switch and
        minimum first deposit. Week 4: internal cash counter (forced ETH ignored).
        Week 5: the attestation binds principal and duration; overdue loans are
        valued at their collateral from the first day boundary after the due date,
        so share prices are no longer stale before liquidation.
@dev    Payouts use send(), which forwards 2,300 gas: a borrower or lender that is a
        contract with a costly receive()/fallback (e.g. some multisig wallets) cannot
        receive ETH, so it cannot borrow, repay or withdraw (documented limitation).
"""

# ---------------------------------------------------------------- types
flag LoanStatus:
    REQUESTED
    ACTIVE
    REPAID
    DEFAULTED
    CANCELLED

struct Loan:
    borrower: address
    principal: uint256        # wei
    collateral: uint256       # wei, posted at request time
    duration: uint256         # seconds
    input_hash: bytes32       # hash of the off-chain applicant record (no personal data on-chain)
    tier: uint8               # 1 = A, 2 = B, 3 = C
    esg_group: uint8          # 1 = Low, 2 = Medium, 3 = High ESG risk (simulated)
    rate_bps: uint256         # annual rate in basis points
    model_hash: bytes32       # version hash of the AI model that produced the tier
    start: uint256
    due: uint256
    status: LoanStatus

# ---------------------------------------------------------------- events
event Deposited:
    lender: indexed(address)
    amount: uint256
    shares: uint256

event Withdrawn:
    lender: indexed(address)
    amount: uint256
    shares: uint256

event LoanRequested:
    loan_id: indexed(uint256)
    borrower: indexed(address)
    amount: uint256
    collateral: uint256
    duration: uint256

event LoanApproved:
    loan_id: indexed(uint256)
    tier: uint8
    esg_group: uint8
    rate_bps: uint256
    collateral_bps: uint256
    due: uint256
    model_hash: bytes32

event LoanRepaid:
    loan_id: indexed(uint256)
    amount_paid: uint256

event LoanLiquidated:
    loan_id: indexed(uint256)
    by: indexed(address)
    collateral_seized: uint256

event LoanCancelled:
    loan_id: indexed(uint256)

event SignerChanged:
    old_signer: indexed(address)
    new_signer: indexed(address)

event TierUpdated:
    tier: indexed(uint8)
    collateral_bps: uint256
    rate_bps: uint256

event ESGAdjustmentUpdated:
    esg_group: indexed(uint8)
    premium_bps: uint256
    discount_bps: uint256

event GracePeriodUpdated:
    seconds: uint256

event PauseChanged:
    paused: bool

# ---------------------------------------------------------------- constants
BPS: constant(uint256) = 10000
YEAR: constant(uint256) = 365 * 86400
MAX_DURATION: constant(uint256) = 365 * 86400
MIN_FIRST_DEPOSIT: constant(uint256) = 10 ** 16   # 0.01 ETH
DAY: constant(uint256) = 86400
MAX_SYNC_DAYS: constant(uint256) = 400            # loop bound of one write-down sync

DOMAIN_TYPEHASH: constant(bytes32) = keccak256(
    "EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"
)
ATTESTATION_TYPEHASH: constant(bytes32) = keccak256(
    "ScoreAttestation(address borrower,uint256 loanId,uint256 principal,uint256 duration,uint8 tier,uint8 esgGroup,bytes32 modelHash,bytes32 inputHash,uint256 nonce,uint256 expiry)"
)

# ---------------------------------------------------------------- storage
DOMAIN_SEPARATOR: public(immutable(bytes32))

admin: public(address)
is_signer: public(HashMap[address, bool])   # T4-10: three registered signers
signer: public(address)               # registered attestation signer (scoring service / ESG verifier)
grace_period: public(uint256)
paused: public(bool)                  # stops new deposits, requests and approvals; exits stay open

tier_collateral_bps: public(HashMap[uint8, uint256])
tier_rate_bps: public(HashMap[uint8, uint256])
esg_premium_bps: public(HashMap[uint8, uint256])    # added to the rate (High ESG risk)
esg_discount_bps: public(HashMap[uint8, uint256])   # subtracted from the rate (Low ESG risk)

loans: public(HashMap[uint256, Loan])
loan_count: public(uint256)
used_nonces: public(HashMap[uint256, bool])

shares: public(HashMap[address, uint256])
total_shares: public(uint256)
total_lent: public(uint256)           # outstanding principal of ACTIVE loans
cash: public(uint256)                 # lenders' free ETH, tracked internally: ETH forced into the
                                      # contract (SELFDESTRUCT, block reward) is never counted
locked_collateral: public(uint256)    # collateral of REQUESTED and ACTIVE loans

# Overdue write-down. An ACTIVE loan is valued at its principal until the first day
# boundary after its due date, then at its collateral: max(principal - collateral, 0) is
# scheduled in writedown_by_day[due // DAY + 1] at approval and moved into
# overdue_writedown when that day is reached (_sync). Repay/liquidate remove it again.
writedown_by_day: public(HashMap[uint256, uint256])
synced_day: public(uint256)           # every bucket with index <= synced_day is in overdue_writedown
overdue_writedown: public(uint256)


@deploy
def __init__(initial_signer: address, signer2: address, signer3: address):
    self.admin = msg.sender
    self.signer = initial_signer
    self.is_signer[initial_signer] = True
    self.is_signer[signer2] = True
    self.is_signer[signer3] = True
    self.grace_period = 3 * DAY
    self.synced_day = block.timestamp // DAY

    # Tier table recalibrated by the pool stress test (Notebook 02): rate cap 20%,
    # margin 2% at 1.5x validation default rates
    self.tier_collateral_bps[1] = 2000
    self.tier_rate_bps[1] = 700
    self.tier_collateral_bps[2] = 5000
    self.tier_rate_bps[2] = 2000
    self.tier_collateral_bps[3] = 8000
    self.tier_rate_bps[3] = 2000
    # ESG adjustment: Low -1.0 pp, Medium 0, High +1.0 pp
    self.esg_discount_bps[1] = 100
    self.esg_premium_bps[3] = 100

    DOMAIN_SEPARATOR = keccak256(abi_encode(
        DOMAIN_TYPEHASH,
        keccak256("GreenLending"),
        keccak256("1"),
        chain.id,
        self,
    ))


# ---------------------------------------------------------------- views
@view
@internal
def _available_liquidity() -> uint256:
    return self.cash


@view
@internal
def _writedown_now() -> uint256:
    # overdue_writedown including buckets reached since the last sync (bounded loop)
    w: uint256 = self.overdue_writedown
    d: uint256 = self.synced_day
    today: uint256 = block.timestamp // DAY
    for i: uint256 in range(MAX_SYNC_DAYS):
        if d >= today:
            break
        d += 1
        w += self.writedown_by_day[d]
    return w


@view
@internal
def _pool_value() -> uint256:
    # cash that belongs to lenders + principal lent out - write-down of overdue loans
    # (internal accounting, not self.balance)
    return self.cash + self.total_lent - self._writedown_now()


@internal
def _sync():
    d: uint256 = self.synced_day
    today: uint256 = block.timestamp // DAY
    w: uint256 = self.overdue_writedown
    for i: uint256 in range(MAX_SYNC_DAYS):
        if d >= today:
            break
        d += 1
        w += self.writedown_by_day[d]
    self.synced_day = d
    self.overdue_writedown = w


@view
@internal
def _writedown_of(loan: Loan) -> uint256:
    if loan.principal > loan.collateral:
        return loan.principal - loan.collateral
    return 0


@internal
def _clear_writedown(loan: Loan):
    # remove a resolved loan's write-down, wherever it currently is
    w: uint256 = self._writedown_of(loan)
    if w == 0:
        return
    bucket: uint256 = loan.due // DAY + 1
    if bucket <= self.synced_day:
        self.overdue_writedown -= w
    else:
        self.writedown_by_day[bucket] -= w


@view
@external
def available_liquidity() -> uint256:
    return self._available_liquidity()


@view
@external
def pool_value() -> uint256:
    return self._pool_value()


@external
def sync():
    """Move reached write-down buckets into overdue_writedown (anyone may call)."""
    self._sync()


@view
@internal
def _amount_due(loan: Loan) -> uint256:
    interest: uint256 = loan.principal * loan.rate_bps * loan.duration // (BPS * YEAR)
    return loan.principal + interest


@view
@external
def amount_due(loan_id: uint256) -> uint256:
    return self._amount_due(self.loans[loan_id])


# ---------------------------------------------------------------- lender pool
@payable
@external
def deposit():
    assert not self.paused, "Paused"
    assert msg.value > 0, "Zero deposit"
    self._sync()
    assert self.synced_day == block.timestamp // DAY, "Sync needed"
    if self.total_shares == 0:
        assert msg.value >= MIN_FIRST_DEPOSIT, "First deposit too small"
    minted: uint256 = msg.value
    if self.total_shares > 0:
        minted = msg.value * self.total_shares // self._pool_value()
    assert minted > 0, "Deposit mints no shares"
    self.cash += msg.value
    self.shares[msg.sender] += minted
    self.total_shares += minted
    log Deposited(lender=msg.sender, amount=msg.value, shares=minted)


@nonreentrant
@external
def withdraw(share_amount: uint256):
    assert share_amount > 0 and share_amount <= self.shares[msg.sender], "Bad share amount"
    self._sync()
    assert self.synced_day == block.timestamp // DAY, "Sync needed"
    amount: uint256 = share_amount * self._pool_value() // self.total_shares
    assert amount <= self._available_liquidity(), "Not enough free liquidity"
    self.shares[msg.sender] -= share_amount
    self.total_shares -= share_amount
    self.cash -= amount
    send(msg.sender, amount)
    log Withdrawn(lender=msg.sender, amount=amount, shares=share_amount)


# ---------------------------------------------------------------- loan lifecycle
@payable
@external
def request_loan(amount: uint256, duration: uint256, input_hash: bytes32) -> uint256:
    assert not self.paused, "Paused"
    assert amount > 0, "Zero amount"
    assert duration > 0 and duration <= MAX_DURATION, "Bad duration"
    assert msg.value > 0, "Collateral required"
    loan_id: uint256 = self.loan_count
    self.loan_count = loan_id + 1
    self.loans[loan_id] = Loan(
        borrower=msg.sender, principal=amount, collateral=msg.value, duration=duration,
        input_hash=input_hash, tier=0, esg_group=0, rate_bps=0, model_hash=empty(bytes32),
        start=0, due=0, status=LoanStatus.REQUESTED,
    )
    self.locked_collateral += msg.value
    log LoanRequested(loan_id=loan_id, borrower=msg.sender, amount=amount, collateral=msg.value, duration=duration)
    return loan_id


@nonreentrant
@external
def approve_loan(loan_id: uint256, tier: uint8, esg_group: uint8, model_hash: bytes32,
                 nonce: uint256, expiry: uint256, v1: uint8, r1: bytes32, s1: bytes32,
                 v2: uint8, r2: bytes32, s2: bytes32):
    # T4-10 comparison design: the same attestation, signed by 2 of 3 registered signers
    assert not self.paused, "Paused"
    loan: Loan = self.loans[loan_id]
    assert loan.status == LoanStatus.REQUESTED, "Not requested"
    assert msg.sender == loan.borrower, "Only borrower"
    assert block.timestamp <= expiry, "Attestation expired"
    assert not self.used_nonces[nonce], "Nonce used"
    assert tier >= 1 and tier <= 3, "Rejected or bad tier"
    assert esg_group >= 1 and esg_group <= 3, "Bad ESG group"

    struct_hash: bytes32 = keccak256(abi_encode(
        ATTESTATION_TYPEHASH, loan.borrower, loan_id, loan.principal, loan.duration,
        tier, esg_group, model_hash, loan.input_hash, nonce, expiry,
    ))
    digest: bytes32 = keccak256(concat(b"\x19\x01", DOMAIN_SEPARATOR, struct_hash))
    a: address = ecrecover(digest, v1, r1, s1)
    b: address = ecrecover(digest, v2, r2, s2)
    assert a != empty(address) and b != empty(address) and a != b, "Bad signature"
    assert self.is_signer[a] and self.is_signer[b], "Bad signature"
    self.used_nonces[nonce] = True

    collateral_bps: uint256 = self.tier_collateral_bps[tier]
    assert loan.collateral * BPS >= loan.principal * collateral_bps, "Insufficient collateral"
    assert self._available_liquidity() >= loan.principal, "Pool liquidity too low"

    rate: uint256 = self.tier_rate_bps[tier] + self.esg_premium_bps[esg_group]
    rate -= min(self.esg_discount_bps[esg_group], rate)

    loan.tier = tier
    loan.esg_group = esg_group
    loan.rate_bps = rate
    loan.model_hash = model_hash
    loan.start = block.timestamp
    loan.due = block.timestamp + loan.duration
    loan.status = LoanStatus.ACTIVE
    self.loans[loan_id] = loan
    self.total_lent += loan.principal
    self.cash -= loan.principal
    w: uint256 = self._writedown_of(loan)
    if w > 0:
        self.writedown_by_day[loan.due // DAY + 1] += w

    send(loan.borrower, loan.principal)
    log LoanApproved(loan_id=loan_id, tier=tier, esg_group=esg_group, rate_bps=rate,
                     collateral_bps=collateral_bps, due=loan.due, model_hash=model_hash)


@payable
@nonreentrant
@external
def repay_loan(loan_id: uint256):
    loan: Loan = self.loans[loan_id]
    assert loan.status == LoanStatus.ACTIVE, "Not active"
    assert msg.sender == loan.borrower, "Only borrower"
    assert block.timestamp <= loan.due + self.grace_period, "Overdue: liquidation only"
    due_amount: uint256 = self._amount_due(loan)
    assert msg.value >= due_amount, "Insufficient repayment"

    self.loans[loan_id].status = LoanStatus.REPAID
    self._clear_writedown(loan)
    self.total_lent -= loan.principal
    self.locked_collateral -= loan.collateral
    self.cash += due_amount

    send(loan.borrower, loan.collateral + (msg.value - due_amount))
    log LoanRepaid(loan_id=loan_id, amount_paid=due_amount)


@external
def liquidate_loan(loan_id: uint256):
    loan: Loan = self.loans[loan_id]
    assert loan.status == LoanStatus.ACTIVE, "Not active"
    assert self.shares[msg.sender] > 0, "Only lender"
    assert block.timestamp > loan.due + self.grace_period, "Not overdue"

    # collateral stays in the contract and becomes pool liquidity; principal is written off
    self.loans[loan_id].status = LoanStatus.DEFAULTED
    self._clear_writedown(loan)
    self.total_lent -= loan.principal
    self.locked_collateral -= loan.collateral
    self.cash += loan.collateral
    log LoanLiquidated(loan_id=loan_id, by=msg.sender, collateral_seized=loan.collateral)


@nonreentrant
@external
def cancel_request(loan_id: uint256):
    loan: Loan = self.loans[loan_id]
    assert loan.status == LoanStatus.REQUESTED, "Not requested"
    assert msg.sender == loan.borrower, "Only borrower"
    self.loans[loan_id].status = LoanStatus.CANCELLED
    self.locked_collateral -= loan.collateral
    send(loan.borrower, loan.collateral)
    log LoanCancelled(loan_id=loan_id)


# ---------------------------------------------------------------- admin
@external
def set_signer(new_signer: address):
    assert msg.sender == self.admin, "Only admin"
    assert new_signer != empty(address), "Zero address"
    log SignerChanged(old_signer=self.signer, new_signer=new_signer)
    self.signer = new_signer


@external
def set_tier(tier: uint8, collateral_bps: uint256, rate_bps: uint256):
    assert msg.sender == self.admin, "Only admin"
    assert tier >= 1 and tier <= 3, "Bad tier"
    assert collateral_bps <= BPS and rate_bps <= BPS, "Bad parameters"
    self.tier_collateral_bps[tier] = collateral_bps
    self.tier_rate_bps[tier] = rate_bps
    log TierUpdated(tier=tier, collateral_bps=collateral_bps, rate_bps=rate_bps)


@external
def set_esg_adjustment(esg_group: uint8, premium_bps: uint256, discount_bps: uint256):
    assert msg.sender == self.admin, "Only admin"
    assert esg_group >= 1 and esg_group <= 3, "Bad ESG group"
    assert premium_bps <= BPS and discount_bps <= BPS, "Bad parameters"
    self.esg_premium_bps[esg_group] = premium_bps
    self.esg_discount_bps[esg_group] = discount_bps
    log ESGAdjustmentUpdated(esg_group=esg_group, premium_bps=premium_bps, discount_bps=discount_bps)


@external
def set_grace_period(seconds: uint256):
    assert msg.sender == self.admin, "Only admin"
    # at least one day, so the write-down (first day boundary after due) always applies
    # before a loan can be liquidated
    assert seconds >= DAY and seconds <= 30 * DAY, "Bad parameters"
    self.grace_period = seconds
    log GracePeriodUpdated(seconds=seconds)


@external
def set_paused(state: bool):
    assert msg.sender == self.admin, "Only admin"
    self.paused = state
    log PauseChanged(paused=state)
