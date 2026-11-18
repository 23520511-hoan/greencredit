from conftest import DAY, ETH, INPUT_HASH, approve


def test_two_lenders_share_interest_proportionally(
    lending, lender, accounts, borrower, attest
):
    lender_2 = accounts[4]

    # Hai lender góp vốn theo tỷ lệ 3:1.
    lending.deposit(sender=lender, value=6 * ETH)
    lending.deposit(sender=lender_2, value=2 * ETH)

    shares_1 = lending.shares(lender)
    shares_2 = lending.shares(lender_2)

    assert shares_1 == 3 * shares_2

    # Borrower vay 2 ETH, thế chấp 0.5 ETH.
    lending.request_loan(
        2 * ETH,
        30 * DAY,
        INPUT_HASH,
        sender=borrower,
        value=ETH // 2,
    )
    approve(lending, borrower, attest(lending, 0))

    # Trả đủ nợ để pool nhận được lãi.
    due = lending.amount_due(0)
    interest = due - 2 * ETH

    assert interest > 0

    lending.repay_loan(0, sender=borrower, value=due)

    pool_before = lending.pool_value()
    assert pool_before == 8 * ETH + interest

    # Lender 1 sở hữu 75% shares nên nhận 75% giá trị pool.
    expected_1 = pool_before * shares_1 // (shares_1 + shares_2)

    lending.withdraw(shares_1, sender=lender)

    assert lending.shares(lender) == 0
    assert lending.pool_value() == pool_before - expected_1

    # Lender 2 rút phần còn lại, gồm phần lãi tương ứng.
    lending.withdraw(shares_2, sender=lender_2)

    assert lending.shares(lender_2) == 0
    assert lending.pool_value() == 0