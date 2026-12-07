"""E4 and E5 (exploratory, after the Week 5 review): what the Week 5 return formula left out.

E4  recovery and collateral price: a defaulted loan loses max(0, 1 - c (1 - h)(1 + s)) of its principal, with a
    liquidation discount h = 0 / 10 / 30% and, for a stablecoin loan backed by ETH, a collateral price change
    s = 0 / -30% / -50% at the time of default. Realised test return (actual outcomes) and one-factor risk (rho = 0.10).
E5  strategic default: a borrower who would repay defaults on purpose when what not repaying saves, 1 + r - c
    per unit of principal (principal and interest kept, collateral lost), is larger than the off-chain penalty pi
    (reputation, legal action); a share s of the repaying approved borrowers behaves this way.
    Realised test return averaged over 200 random draws of who defaults, for s = 0-30% and pi = 0-1.0.
    (Version 1 of this script compared pi with 1 - c only, i.e. it left out the interest saved.)
Policies: P2 (Week 5 adjusted policy) and P4 / P4b from E3 (read from its result file).
Run (after e3_policy.py):  python analysis/final/e4_e5_limits.py
"""
import json

import numpy as np

import policy as P
from common import EDGES, P2, RESULTS, load_preds, save

RHO = 0.10
H, S = [0.0, 0.10, 0.30], [0.0, -0.30, -0.50]
SHARES, PENALTIES, DRAWS, SEED = [0.0, 0.05, 0.10, 0.20, 0.30], [0.0, 0.2, 0.4, 0.6, 0.8, 0.9, 1.0], 200, 42


def policies():
    e3 = json.loads((RESULTS / "E3" / "policies.json").read_text())["result"]["rows"]
    out = {"P2": (EDGES, P2)}
    for r in e3:
        if r["policy"] in ("P4", "P4b"):
            out[r["policy"]] = (r["edges"], {k: tuple(v) for k, v in r["table"].items()})
    return out


def main():
    _, te = load_preds(42)
    pt, at, y = te["pd_xgb"].to_numpy(), te["loan_amnt"].to_numpy(float), te["y"].to_numpy()
    e4, e5 = [], []
    rng = np.random.default_rng(SEED)
    for name, (edges, table) in policies().items():
        c, r, appr = P.apply(pt, edges, table)
        for h in H:
            for s in S:
                rec = (1 - h) * (1 + s)
                rk = P.risk(at, pt, c, r, appr, RHO, rec=rec)
                e4.append({"policy": name, "h": h, "s": s, "realised_return": P.realised(at, y, c, r, appr, rec=rec),
                           "p_loss": rk["p_loss"], "es95": rk["es95"], "mean": rk["mean"]})
        repay = np.flatnonzero(appr & (y == 0))
        for share in SHARES:
            for pen in PENALTIES:
                vals = []
                for _ in range(DRAWS if share > 0 else 1):
                    yy = y.copy()
                    pick = repay[rng.random(len(repay)) < share]
                    pick = pick[(1 + r[pick] - c[pick]) > pen]   # only those for whom not repaying pays
                    yy[pick] = 1
                    vals.append(P.realised(at, yy, c, r, appr))
                e5.append({"policy": name, "share": share, "penalty": pen, "realised_return": float(np.mean(vals)),
                           "sd": float(np.std(vals)), "profitable": bool(np.mean(vals) >= 0)})
        print(name, "E4 worst", min(x["realised_return"] for x in e4 if x["policy"] == name),
              "E5 s=0.2 pi=0", [x["realised_return"] for x in e5 if x["policy"] == name and x["share"] == 0.2 and x["penalty"] == 0.0])
    save("E4", "recovery_price", {"rows": e4}, {"h": H, "s": S, "rho": RHO, "split": 42, "model": "xgb seed 0"})
    save("E5", "strategic_default", {"rows": e5}, {"shares": SHARES, "penalties": PENALTIES, "draws": DRAWS,
                                                    "seed": SEED, "split": 42})


if __name__ == "__main__":
    main()
