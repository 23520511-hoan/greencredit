"""E3 (exploratory, after the Week 5 review): risk-based lending policies, chosen on validation, tested once.

Policies (XGBoost seed-0 PDs, Week 5 split):
  P0  one tier for everyone: approve all, c = 50%, break-even rate + 2% margin at the pool's mean PD
  P1  proposal table (Week 1), Week 5 tier edges
  P2  adjusted lending policy of Week 5 (A 20%/7%, B 50%/20%, C 80%/20%)
  P3  Week 5 edges and collateral, rates from the break-even formula + 2% margin (capped at 25%)
  P4  risk-constrained policy: tier edges t1 < t2 < t3, collateral cA <= cB <= cC and a margin m chosen on
      VALIDATION to need the least collateral (amount-weighted; ties: the lowest mean rate) while P(R < 0) <= alpha
      under correlated defaults (rho = 0.10) and approval >= 75%; rates from the P3 formula with margin m, capped at
      20% (the highest Week 5 rate). alpha = 5% is the main policy; 1/2.5/10% trace the frontier.
  P4b the same constraints, but the lowest mean rate (ties: least collateral): the other end of the trade-off.
  P4r the lecturer's literal form, max E[R] s.t. ES95 >= -2%, approval >= 75%, c in [0.2, 0.8], r <= 25%, over a
      grid at the Week 5 edges: reported to show where it ends without a demand model (r and c at their caps).
Test set: realised return with the actual outcomes (bootstrap 95% CI, B = 2,000, paired difference to P2), approval,
approved default rate, mean collateral, and the one-factor risk (rho = 0.10) at k = 1.0 and 1.5.
Run:  python analysis/final/e3_policy.py
"""
import itertools

import numpy as np

import policy as P
from common import EDGES, P1, P2, load_preds, save

RHO, ALPHAS, MAIN_ALPHA, MIN_APPROVAL, MARGIN, RMAX, RCAP4 = 0.10, [0.01, 0.025, 0.05, 0.10], 0.05, 0.75, 0.02, 0.25, 0.20
M_GRID = [0.02, 0.04, 0.06, 0.08, 0.10]
T_GRID = [0.05, 0.075, 0.10, 0.125, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50]
C_GRID = [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]
R_GRID = [0.06, 0.08, 0.10, 0.12, 0.15, 0.20, 0.25]
B, SEED = 2000, 42


def p4_search(grid, alpha, by="collateral"):
    best = None
    for edges in itertools.combinations(T_GRID, 3):
        tpd = grid.tier_pd(edges)
        for cs, m in itertools.product(itertools.combinations_with_replacement(C_GRID, 3), M_GRID):
            table = {n: (c, min(RCAP4, (tpd[n] * (1 - c) + m) / (1 - tpd[n]))) for n, c in zip("ABC", cs)}
            ev = grid.evaluate(edges, table)
            if ev is None or ev["approval_rate"] < MIN_APPROVAL or ev["p_loss"] > alpha:
                continue
            ev["margin"] = m
            key = ((round(ev["mean_collateral"], 6), round(ev["mean_rate"], 6)) if by == "collateral"
                   else (round(ev["mean_rate"], 6), round(ev["mean_collateral"], 6)))
            if best is None or key < best[0]:
                best = (key, list(edges), table, ev)
    return best


def p4r_search(grid):
    best = None
    for cs in itertools.combinations_with_replacement(C_GRID, 3):
        for rs in itertools.combinations_with_replacement(R_GRID, 3):
            table = {n: (c, r) for n, c, r in zip("ABC", cs, rs)}
            ev = grid.evaluate(EDGES, table)
            if ev is None or ev["approval_rate"] < MIN_APPROVAL or ev["es95"] > 0.02:
                continue
            if best is None or ev["mean"] > best[2]["mean"]:
                best = (table, None, ev)
    return best


def boot(amt, y, policies, b=B, seed=SEED):
    rng = np.random.default_rng(seed)
    n = len(y)
    out = {k: np.empty(b) for k in policies}
    for i in range(b):
        idx = rng.integers(0, n, n)
        for k, (c, r, appr) in policies.items():
            out[k][i] = P.realised(amt[idx], y[idx], c[idx], r[idx], appr[idx])
    return out


def main():
    va, te = load_preds(42)
    pv, av = va["pd_xgb"].to_numpy(), va["loan_amnt"].to_numpy(float)
    pt, at, y = te["pd_xgb"].to_numpy(), te["loan_amnt"].to_numpy(float), te["y"].to_numpy()
    grid = P.Grid(pv, av, RHO)

    tables = {"P1": (EDGES, P1), "P2": (EDGES, P2),
              "P3": (EDGES, P.formula_table(pv, av, EDGES, {k: v[0] for k, v in P2.items()}, m=MARGIN, rmax=RMAX))}
    mean_pd = float(np.average(pv, weights=av))
    tables["P0"] = ([1.01, 1.02, 1.03], {n: (0.5, min(RMAX, (mean_pd * 0.5 + MARGIN) / (1 - mean_pd))) for n in "ABC"})
    frontier = []
    for a in ALPHAS:
        res = p4_search(grid, a)
        if res is None:
            frontier.append({"alpha": a, "feasible": False})
            continue
        _, edges, table, ev = res
        frontier.append({"alpha": a, "feasible": True, "edges": edges,
                         "table": {k: [round(v[0], 2), round(v[1], 4)] for k, v in table.items()},
                         "validation": ev})
        if a == MAIN_ALPHA:
            tables["P4"] = (edges, table)
        print(f"P4 alpha {a}: edges {edges} m {ev['margin']} table { {k: (v[0], round(v[1], 3)) for k, v in table.items()} } "
              f"val coll {ev['mean_collateral']:.3f} rate {ev['mean_rate']:.3f} P(loss) {ev['p_loss']:.3f} appr {ev['approval_rate']:.3f}")
    rb = p4_search(grid, MAIN_ALPHA, by="rate")
    if rb:
        tables["P4b"] = (rb[1], rb[2])
        frontier.append({"alpha": MAIN_ALPHA, "objective": "lowest mean rate", "feasible": True, "edges": rb[1],
                         "table": {k: [round(v[0], 2), round(v[1], 4)] for k, v in rb[2].items()}, "validation": rb[3]})
        print(f"P4b (min rate): edges {rb[1]} m {rb[3]['margin']} coll {rb[3]['mean_collateral']:.3f} rate {rb[3]['mean_rate']:.3f}")
    r4 = p4r_search(grid)
    p4r = None
    if r4:
        tables["P4r"] = (EDGES, r4[0])
        p4r = {"table": {k: list(v) for k, v in r4[0].items()}, "validation": r4[2]}
        print(f"P4r: {r4[0]}")

    rows, applied = [], {}
    for name, (edges, table) in tables.items():
        c, r, appr = P.apply(pt, edges, table)
        applied[name] = (c, r, appr)
        rows.append({"policy": name, "edges": list(edges), "table": {k: [round(v[0], 2), round(v[1], 4)]
                                                                     for k, v in table.items()},
                     "approval": float(appr.mean()), "approved_default": float(y[appr].mean()),
                     "mean_collateral": float(np.average(c[appr], weights=at[appr])),
                     "mean_rate": float(np.average(r[appr], weights=at[appr])),
                     "realised_return": P.realised(at, y, c, r, appr),
                     "expected_return": P.expected(at, pt, c, r, appr),
                     "risk_rho010_k1": P.risk(at, pt, c, r, appr, RHO),
                     "risk_rho010_k15": P.risk(at, pt, c, r, appr, RHO, k=1.5)})
    bs = boot(at, y, applied)
    for row in rows:
        v = bs[row["policy"]]
        row["realised_ci95"] = [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]
        d = v - bs["P2"]
        row["diff_vs_P2"] = {"mean": float(d.mean()), "ci95": [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))]}
        print(f"{row['policy']:4s} appr {row['approval']:.3f} def {row['approved_default']:.3f} coll "
              f"{row['mean_collateral']:.3f} rate {row['mean_rate']:.3f} real {row['realised_return']:.4f} {row['realised_ci95']} "
              f"P(loss) {row['risk_rho010_k1']['p_loss']:.3f} ES95 {row['risk_rho010_k1']['es95']:.4f}")
    save("E3", "policies", {"rows": rows, "frontier": frontier, "p4r": p4r},
         {"split": 42, "model": "xgb seed 0", "rho": RHO, "alphas": ALPHAS, "main_alpha": MAIN_ALPHA,
          "min_approval": MIN_APPROVAL, "margin": MARGIN, "rmax": RMAX, "rcap_p4": RCAP4, "m_grid": M_GRID, "t_grid": T_GRID, "c_grid": C_GRID,
          "r_grid": R_GRID, "bootstrap": B, "seed": SEED, "chosen_on": "validation", "tested_on": "test, once"})


if __name__ == "__main__":
    main()
