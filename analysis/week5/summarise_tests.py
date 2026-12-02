"""
Summarise the contract test run (JUnit XML from `ape test --junitxml`) by Week 4 scenario ID (T3-*, T4-*).

Run (any environment, repository root):
    ape test --junitxml results/logs/<machine>/T3-T4/junit.xml  # contract environment
    python analysis/week5/summarise_tests.py results/logs/<machine>/T3-T4/junit.xml [name]
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from runmeta import save  # noqa: E402

SCENARIOS = {
    "T3-01 deposit": ["test_deposit_mints_shares", "test_zero_deposit_rejected", "test_tiny_first_deposit_rejected",
                      "test_deposit_that_mints_no_shares_rejected"],
    "T3-02 withdraw": ["test_withdraw_all_shares", "test_withdraw_more_than_owned_rejected",
                       "test_withdraw_cannot_take_lent_funds", "test_two_lenders_share_interest_proportionally"],
    "T3-03 request_loan": ["test_request_locks_collateral", "test_invalid_requests_rejected"],
    "T3-04 approve_loan": ["test_approve_pays_out_with_esg_adjusted_rate", "test_high_esg_pays_premium",
                           "test_insufficient_collateral_for_tier_rejected", "test_pool_liquidity_limit"],
    "T3-05 repay_loan": ["test_repay_returns_collateral_and_pays_interest", "test_repay_overpayment_refunded",
                         "test_underpayment_and_wrong_payer_rejected", "test_late_repayment_rejected"],
    "T3-06 liquidate_loan": ["test_liquidation_only_after_due_plus_grace", "test_liquidation_by_non_lender_rejected"],
    "T3-07 cancel_request": ["test_cancel_refunds_collateral"],
    "T3-08 admin": ["test_deploy_sets_roles_and_tier_table", "test_admin_functions_are_protected",
                    "test_invalid_parameters_rejected", "test_pause_blocks_new_business_but_not_exits",
                    "test_default_esg_adjustment_and_pause_flag", "test_grace_period_must_be_at_least_one_day"],
    "T3-09 views": ["test_cash_tracks_balance_minus_collateral", "test_domain_separator_matches_eip712"],
    "T4-01 replay": ["test_same_loan_cannot_be_approved_twice", "test_nonce_cannot_be_reused_on_another_loan",
                     "test_signature_for_another_chain_rejected", "test_signature_for_another_contract_rejected",
                     "test_nonce_is_recorded_after_use"],
    "T4-02 forged / tampered": ["test_tampered_tier_rejected", "test_tampered_esg_group_rejected",
                                "test_tampered_model_hash_rejected", "test_unregistered_signer_rejected",
                                "test_expired_attestation_rejected", "test_only_borrower_can_submit",
                                "test_rejected_tier_has_no_valid_attestation",
                                "test_signature_for_smaller_principal_rejected",
                                "test_signature_for_shorter_duration_rejected",
                                "test_matching_principal_and_duration_accepted"],
    "T4-03 leaked signer key": ["test_leaked_signer_key_exposure_and_rotation", "test_signer_rotation_invalidates_old_key"],
    "T4-04 share inflation": ["test_forced_eth_does_not_inflate_share_price"],
    "T4-05 reentrancy": ["test_reentrant_repay_blocked", "test_reentrant_cancel_blocked", "test_reentrant_withdraw_blocked"],
    "T4-06 stale pool value": ["test_pool_value_written_down_after_due", "test_early_withdrawer_cannot_escape_default_loss",
                               "test_new_depositor_does_not_buy_at_stale_price", "test_repay_in_grace_reverses_writedown",
                               "test_repay_before_due_clears_scheduled_bucket",
                               "test_fully_collateralised_loan_has_no_writedown"],
    "T4-07 strategic default": ["test_strategic_default_gain_per_tier"],
    "T4-08 stateful fuzz": ["runTest"],
    "T4-09 contract wallets (2,300 gas)": ["test_cheap_contract_wallet_can_borrow_and_repay",
                                           "test_costly_contract_wallet_cannot_borrow",
                                           "test_costly_contract_wallet_lender_cannot_withdraw"],
}


def main():
    xml = Path(sys.argv[1])
    name = sys.argv[2] if len(sys.argv) > 2 else "tests"
    cases = []
    for tc in ET.parse(xml).getroot().iter("testcase"):
        status = "failed" if tc.find("failure") is not None or tc.find("error") is not None else \
            "skipped" if tc.find("skipped") is not None else "passed"
        cases.append({"name": tc.get("name"), "file": tc.get("classname"), "seconds": float(tc.get("time", 0)),
                      "status": status})
    by = {}
    used = set()
    for sc, names in SCENARIOS.items():
        sel = [c for c in cases if c["name"].split("[")[0] in names]
        used.update(id(c) for c in sel)
        by[sc] = {"cases": len(sel), "passed": sum(c["status"] == "passed" for c in sel),
                  "failed": sum(c["status"] == "failed" for c in sel)}
    unmapped = [c["name"] for c in cases if id(c) not in used]
    out = {"total": len(cases), "passed": sum(c["status"] == "passed" for c in cases),
           "failed": sum(c["status"] == "failed" for c in cases), "by_scenario": by, "unmapped": unmapped,
           "seconds": round(sum(c["seconds"] for c in cases), 1), "cases": cases}
    for sc, v in by.items():
        print(f"{sc:<38} {v['passed']}/{v['cases']}")
    print(f"total {out['passed']}/{out['total']} passed; unmapped: {unmapped}")
    save("T3-T4", name, out, {"junit": str(xml)})


if __name__ == "__main__":
    main()
