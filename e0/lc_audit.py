"""Sprint e0 (G1, 20/12/2026): audit of the Lending Club 2007-2018Q4 accepted-loans file.

One command, no manual steps after the download:

    uv run --with pandas python e0/lc_audit.py data/lending_club/archive.zip

The argument can be the Kaggle archive (.zip), the .csv.gz or the .csv. The file is read in chunks, so a laptop with
8 GB RAM is enough. Outputs, all in e0/:

    feature_audit.csv   every column: group (application / LC decision / post-disbursement / label / time / id-text),
                        why, missing rate overall and in the first and last issue year, `reviewed_by` left empty
    label_counts.csv    loan_status counts and how each status is labelled (1 default, 0 repaid, dropped)
    cohorts.csv         per issue quarter and term: loans, labelled loans, defaults, default rate, share matured
    test_year_sizes.csv per issue year: 36-month loans that are matured and labelled (G1 needs >= 20,000 per test year)
    lgd_by_grade.csv    LGD = (EAD - recoveries) / EAD clipped to [0, 1], EAD = funded_amnt - total_rec_prncp,
                        per grade and per issue year (defaults only)
    rho_preliminary.csv preliminary Vasicek rho from quarterly 36-month cohort default rates (upper bound: LC changed
                        its credit policy over the years)
    source.json         file name, size, SHA-256, rows, data end date, script version
    g1_checklist.md     every G1 criterion with the measured number and pass / open

Nothing here trains a model: before G1 the group only audits data (lecturer's data note, Sect. 7).
Only the standard library and pandas are used.
"""
import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import random
import statistics
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

import pandas as pd

VERSION = "e0-lc-audit 1.0 (2026-12-07)"
OUT = Path(__file__).resolve().parent
CHUNK = 100_000
PREFIX = "Does not meet the credit policy. Status:"
DEFAULT = {"Charged Off", "Default"}
REPAID = {"Fully Paid"}

# ---- column groups (lecturer's data note, Table 2); anything not listed is "application" and flagged for review ----
LABEL = {"loan_status"}
TIME = {"issue_d"}
ID_TEXT = {"id", "member_id", "url", "desc", "emp_title", "title", "zip_code"}
LC_DECISION = {"grade", "sub_grade", "int_rate", "installment", "funded_amnt", "funded_amnt_inv",
               "initial_list_status", "policy_code", "verification_status", "verification_status_joint"}
POST = {"total_pymnt", "total_pymnt_inv", "total_rec_prncp", "total_rec_int", "total_rec_late_fee", "recoveries",
        "collection_recovery_fee", "last_pymnt_d", "last_pymnt_amnt", "next_pymnt_d", "last_credit_pull_d",
        "last_fico_range_high", "last_fico_range_low", "out_prncp", "out_prncp_inv", "pymnt_plan",
        "debt_settlement_flag", "debt_settlement_flag_date", "deferral_term", "payment_plan_start_date",
        "orig_projected_additional_accrued_interest", "disbursement_method"}
POST_PREFIX = ("hardship_", "settlement_")
# application columns that are easy to misuse: kept as features, but the reviewer must confirm them
REVIEW_NOTE = {
    "earliest_cr_line": "convert to years of credit history at issue_d; never the raw date",
    "loan_amnt": "requested amount (funded_amnt is LC's decision)",
    "term": "chosen by the borrower; also used to select 36-month loans",
}
for c in ("annual_inc_joint", "dti_joint", "revol_bal_joint"):
    REVIEW_NOTE[c] = "joint-application column added in later years: check missing rate by year"


def group_of(col):
    if col in LABEL:
        return "label", "outcome"
    if col in TIME:
        return "time", "split key, not a feature"
    if col in ID_TEXT:
        return "id_text", "identifier or free text: drop"
    if col in LC_DECISION:
        return "lc_decision", "set by LendingClub at review: benchmark only, never a feature"
    if col in POST or col.startswith(POST_PREFIX):
        return "post_disbursement", "known only after funding: never a feature; recoveries etc. only for LGD"
    if col.startswith("sec_app_"):
        return "application", "co-borrower column added later: check missing rate by year"
    return "application", REVIEW_NOTE.get(col, "available at application per data dictionary: reviewer confirms")


def open_source(path):
    """Return (binary stream of the accepted-loans CSV, compression, member name)."""
    p = Path(path)
    if p.suffix == ".zip":
        z = zipfile.ZipFile(p)
        names = [n for n in z.namelist() if "accepted" in n.lower() and (n.endswith(".csv.gz") or n.endswith(".csv"))]
        if not names:
            sys.exit(f"no accepted_*.csv(.gz) inside {p.name}: members are {z.namelist()[:10]}")
        name = sorted(names, key=lambda n: (not n.endswith(".csv.gz"), n))[0]
        return z.open(name), ("gzip" if name.endswith(".gz") else None), name
    return open(p, "rb"), ("gzip" if p.suffix == ".gz" else None), p.name


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def label_of(status):
    s = str(status)
    flag = s.startswith(PREFIX)
    core = s[len(PREFIX):].strip() if flag else s.strip()
    y = 1 if core in DEFAULT else 0 if core in REPAID else None
    return core, flag, y


def month(s):
    return pd.to_datetime(s, format="%b-%Y", errors="coerce")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="archive.zip, accepted_2007_to_2018Q4.csv.gz or .csv")
    ap.add_argument("--rows", type=int, default=0, help="read only the first N rows (quick test)")
    args = ap.parse_args()
    src = Path(args.source)
    if not src.exists():
        sys.exit(f"not found: {src}")
    print(f"{VERSION}\nsource {src} ({src.stat().st_size / 1e6:.0f} MB); hashing ...", flush=True)
    digest = sha256(src)

    stream, comp, member = open_source(src)
    if comp == "gzip":
        stream = gzip.GzipFile(fileobj=stream)
    reader = pd.read_csv(io.TextIOWrapper(stream, encoding="utf-8", errors="replace"), chunksize=CHUNK,
                         low_memory=False, nrows=args.rows or None)

    cols, n_rows = None, 0
    miss = defaultdict(int)
    miss_year = defaultdict(lambda: defaultdict(int))
    rows_year = defaultdict(int)
    status_n = defaultdict(int)
    cohort_rows = []
    lgd_rows = []
    last_pay = pd.NaT
    for i, ch in enumerate(reader):
        cols = cols or list(ch.columns)
        ch = ch[ch["loan_amnt"].notna()] if "loan_amnt" in ch else ch       # the file ends with summary lines
        n_rows += len(ch)
        issue = month(ch["issue_d"])
        year = issue.dt.year
        for c in ch.columns:
            m = ch[c].isna()
            miss[c] += int(m.sum())
            for y, k in m.groupby(year).sum().items():
                miss_year[c][int(y)] += int(k)
        for y, k in year.value_counts().items():
            rows_year[int(y)] += int(k)
        lab = ch["loan_status"].map(label_of)
        for s, k in ch["loan_status"].value_counts(dropna=False).items():
            status_n[str(s)] += int(k)
        term = ch["term"].astype(str).str.extract(r"(\d+)")[0].astype(float)
        lp = month(ch["last_pymnt_d"]) if "last_pymnt_d" in ch else pd.Series(pd.NaT, index=ch.index)
        if pd.notna(lp.max()) and (pd.isna(last_pay) or lp.max() > last_pay):
            last_pay = lp.max()
        cohort_rows.append(pd.DataFrame({"issue": issue, "term": term, "y": lab.map(lambda t: t[2]),
                                         "policy_flag": lab.map(lambda t: t[1])}))
        d = ch[lab.map(lambda t: t[2] == 1).astype(bool)]
        if len(d) and {"funded_amnt", "total_rec_prncp", "recoveries"} <= set(d.columns):
            ead = d["funded_amnt"] - d["total_rec_prncp"]
            ok = ead > 0
            lgd = ((ead - d["recoveries"].fillna(0)) / ead).clip(0, 1)
            lgd_rows.append(pd.DataFrame({"grade": d["grade"], "year": month(d["issue_d"]).dt.year, "lgd": lgd,
                                          "ead_pos": ok, "rec_missing": d["recoveries"].isna()}))
        print(f"  chunk {i + 1}: {n_rows:,} rows", flush=True)

    data_end = last_pay
    years = sorted(rows_year)
    first, last = years[0], years[-1]

    # feature audit
    fa = []
    for c in cols:
        g, why = group_of(c)
        fa.append({"column": c, "group": g, "reason": why,
                   "needs_review": g == "application",
                   "missing_rate": round(miss[c] / n_rows, 4),
                   f"missing_rate_{first}": round(miss_year[c][first] / max(rows_year[first], 1), 4),
                   f"missing_rate_{last}": round(miss_year[c][last] / max(rows_year[last], 1), 4),
                   "reviewed_by": "", "review_note": ""})
    fa = pd.DataFrame(fa)
    fa.to_csv(OUT / "feature_audit.csv", index=False)

    # labels
    lc = []
    for s, k in sorted(status_n.items(), key=lambda t: -t[1]):
        core, flag, y = label_of(s)
        lc.append({"loan_status": s, "n": k, "policy_flag": flag, "label": "" if y is None else y,
                   "rule": "default (1)" if y == 1 else "repaid (0)" if y == 0 else "dropped (not finished)"})
    pd.DataFrame(lc).to_csv(OUT / "label_counts.csv", index=False)

    # cohorts by quarter and term
    co = pd.concat(cohort_rows, ignore_index=True)
    co = co[co["issue"].notna()]
    end_m = data_end.year * 12 + data_end.month if pd.notna(data_end) else 0
    co["matured"] = (co["issue"].dt.year * 12 + co["issue"].dt.month + co["term"]) <= end_m
    co["quarter"] = co["issue"].dt.to_period("Q").astype(str)
    co["year"] = co["issue"].dt.year
    g = co.groupby(["quarter", "term"])
    cohorts = pd.DataFrame({"loans": g.size(), "labelled": g["y"].count(), "defaults": g["y"].sum(),
                            "matured_share": g["matured"].mean(), "policy_flag_share": g["policy_flag"].mean()})
    cohorts["default_rate"] = cohorts["defaults"] / cohorts["labelled"]
    cohorts.reset_index().to_csv(OUT / "cohorts.csv", index=False)

    m36 = co[(co["term"] == 36) & co["matured"] & co["y"].notna()]
    ty = m36.groupby("year").agg(loans=("y", "size"), defaults=("y", "sum"))
    ty["default_rate"] = ty["defaults"] / ty["loans"]
    ty["meets_20000"] = ty["loans"] >= 20_000
    ty.reset_index().to_csv(OUT / "test_year_sizes.csv", index=False)

    # LGD
    lg = pd.concat(lgd_rows, ignore_index=True) if lgd_rows else pd.DataFrame(columns=["grade", "year", "lgd"])
    lgv = lg[lg.get("ead_pos", True) == True] if len(lg) else lg  # noqa: E712
    def summ(df, key):
        r = df.groupby(key)["lgd"].agg(["size", "mean", "median", lambda s: s.quantile(0.25),
                                        lambda s: s.quantile(0.75)])
        r.columns = ["defaults", "lgd_mean", "lgd_median", "lgd_p25", "lgd_p75"]
        return r.reset_index().rename(columns={key: "value"}).assign(by=key)
    lgd = pd.concat([summ(lgv, "grade"), summ(lgv, "year")], ignore_index=True) if len(lgv) else pd.DataFrame()
    rec_missing = float(lg["rec_missing"].mean()) if len(lg) else float("nan")
    lgd.to_csv(OUT / "lgd_by_grade.csv", index=False)

    # preliminary rho (Vasicek moment estimate on quarterly matured 36-month cohorts with >= 500 loans)
    qc = m36.assign(q=m36["issue"].dt.to_period("Q")).groupby("q")["y"].agg(["size", "mean"])
    qc = qc[(qc["size"] >= 500) & (qc["mean"] > 0) & (qc["mean"] < 1)]
    nd = statistics.NormalDist()
    def rho_of(xs):
        ys = [nd.inv_cdf(x) for x in xs]
        v = statistics.pvariance(ys)
        return v / (1 + v)
    rho_rows = []
    if len(qc) >= 4:
        xs = list(qc["mean"])
        est = rho_of(xs)
        rnd = random.Random(42)
        boots = sorted(rho_of([rnd.choice(xs) for _ in xs]) for _ in range(2000))
        rho_rows.append({"cohorts": len(xs), "first": str(qc.index.min()), "last": str(qc.index.max()),
                         "rho": round(est, 4), "ci_low": round(boots[50], 4), "ci_high": round(boots[1949], 4),
                         "note": "preliminary moment estimate; upper bound (LC policy changed over time)"})
    pd.DataFrame(rho_rows).to_csv(OUT / "rho_preliminary.csv", index=False)

    src_info = {"file": src.name, "member": member, "bytes": src.stat().st_size, "sha256": digest, "rows": n_rows,
                "columns": len(cols), "issue_years": [first, last],
                "data_end_last_pymnt_d": str(data_end.date()) if pd.notna(data_end) else None,
                "script": VERSION, "run_at": dt.datetime.now().isoformat(timespec="seconds"),
                "partial_read": bool(args.rows)}
    (OUT / "source.json").write_text(json.dumps(src_info, indent=2))

    # G1 checklist
    tests = {y: int(ty.loc[y, "loans"]) if y in ty.index else 0 for y in (2014, 2015)}
    n_app = int((fa["group"] == "application").sum())
    lines = [
        "# G1 checklist (sprint e0)", "",
        f"Generated by `{VERSION}` on {src_info['run_at']}; source `{src.name}`, SHA-256 `{digest[:16]}…`, "
        f"{n_rows:,} rows, {len(cols)} columns, issue years {first}–{last}, data end {src_info['data_end_last_pymnt_d']}.",
        "" if not args.rows else "**Partial read (--rows): numbers are a test only.**", "",
        "| Criterion | Requirement | Measured | Status |", "| --- | --- | --- | --- |",
        "| Source, terms | Terms quoted verbatim; use for research and publishing aggregates confirmed | "
        "see `terms.md` | open (fill `terms.md`) |",
        f"| Variable classes | 100% of columns grouped, with a reviewer | {len(cols)}/{len(cols)} grouped; "
        f"{n_app} application columns to review | open (fill `reviewed_by`) |",
        f"| Labels | loan_status counts; rule written down | `label_counts.csv` ({len(status_n)} statuses) | pass |",
        f"| Cohorts | loans, default rate, matured share per quarter | `cohorts.csv` ({len(cohorts)} rows) | pass |",
        f"| Sample size | >= 20,000 matured 36-month loans per test year | 2014: {tests[2014]:,}; 2015: {tests[2015]:,} |"
        f" {'pass' if min(tests.values()) >= 20_000 else 'FAIL'} |",
        f"| LGD | LGD by grade; share of missing recoveries | `lgd_by_grade.csv`; recoveries missing "
        f"{rec_missing:.1%} of defaults | pass |",
        f"| Reproducible | hash of the raw file; script re-runs | SHA-256 in `source.json`; `{Path(__file__).name}` | pass |",
        "", "Preliminary rho: see `rho_preliminary.csv` (not a G1 criterion).",
        "", "Decision PA1 (Lending Club) / PA2 (Home Credit): open until terms and review are done.",
    ]
    (OUT / "g1_checklist.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
