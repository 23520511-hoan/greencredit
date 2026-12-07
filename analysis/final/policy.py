"""Lending-policy arithmetic shared by E1, E3, E4, E5.

A policy = tier edges (PD thresholds t1 < t2 < t3; PD >= t3 is rejected) + collateral ratio c and annual rate r per
tier. Pool return on lent capital of one-year loans (Week 5 eq. 1, generalised):

    R = sum_i P_i [ (1 - D_i) r_i - D_i * loss_i ] / sum_i P_i,   loss_i = max(0, 1 - c_i * rec)

rec = (1 - h)(1 + s): h = liquidation discount, s = change in the collateral's value (s < 0 when the loan is in a
stablecoin and the ETH collateral falls). Week 5 is h = s = 0 (loss = 1 - c).

Portfolio risk under correlated defaults uses the one-factor (Vasicek) model in its large-portfolio form: given the
common factor z, loan i defaults with p_i(z) = Phi((Phi^-1(PD_i) - sqrt(rho) z) / sqrt(1 - rho)), and R(z) is the
expected return given z. z runs over NZ equal-probability nodes, so P(R < 0), VaR and ES are quantiles of R(z).
With ~5,000 approved loans the idiosyncratic noise this leaves out is small (Week 5 MC: SD 0.4 pp).
"""
import numpy as np
from scipy.stats import norm

NZ = 2001
Z = norm.ppf((np.arange(NZ) + 0.5) / NZ)


def tiers(pd_, edges):
    """0 = A, 1 = B, 2 = C, 3 = rejected."""
    return np.digitize(pd_, edges)


def apply(pd_, edges, table):
    """Per-loan c, r and approval mask for a table {"A": (c, r), ...}."""
    t = tiers(pd_, edges)
    c = np.array([table["A"][0], table["B"][0], table["C"][0], 0.0])[t]
    r = np.array([table["A"][1], table["B"][1], table["C"][1], 0.0])[t]
    return c, r, t < 3


def formula_table(pd_, amt, edges, coll, m=0.02, rmax=0.25, rec=1.0):
    """P3: break-even rate plus margin m per tier, r_k = (PD_k (1 - c_k rec) + m) / (1 - PD_k), capped at rmax;
    PD_k = amount-weighted mean PD of the tier."""
    t = tiers(pd_, edges)
    out = {}
    for k, name in enumerate("ABC"):
        msk = t == k
        pk = float(np.average(pd_[msk], weights=amt[msk])) if msk.any() else 0.0
        c = coll[name]
        out[name] = (c, float(min(rmax, (pk * max(0.0, 1 - c * rec) + m) / (1 - pk))))
    return out


def realised(amt, y, c, r, appr, rec=1.0):
    """Pool return with the actual outcomes y (1 = default) of the approved loans."""
    p, d = amt[appr], y[appr].astype(bool)
    loss = np.maximum(0.0, 1 - c[appr] * rec)
    return float(np.sum(np.where(d, -p * loss, p * r[appr])) / p.sum())


def expected(amt, pd_, c, r, appr, rec=1.0):
    """Return the model expects (independent defaults, its own PD)."""
    p, q = amt[appr], pd_[appr]
    loss = np.maximum(0.0, 1 - c[appr] * rec)
    return float(np.sum(p * ((1 - q) * r[appr] - q * loss)) / p.sum())


def risk(amt, pd_, c, r, appr, rho, k=1.0, rec=1.0):
    """Large-portfolio one-factor model: mean, P(R<0), VaR and ES at 95% and 99% (as losses, % of capital)."""
    p, q = amt[appr], np.clip(k * pd_[appr], 1e-9, 1 - 1e-9)
    loss = np.maximum(0.0, 1 - c[appr] * rec)
    if rho <= 0:
        pz = np.broadcast_to(q[:, None], (len(q), NZ))
    else:
        pz = norm.cdf((norm.ppf(q)[:, None] - np.sqrt(rho) * Z[None, :]) / np.sqrt(1 - rho))
    rz = (p[:, None] * ((1 - pz) * r[appr][:, None] - pz * loss[:, None])).sum(0) / p.sum()
    return summarise(rz)


def summarise(rz):
    s = np.sort(rz)
    out = {"mean": float(s.mean()), "p_loss": float((s < 0).mean())}
    for a in (0.95, 0.99):
        n = max(1, int(round((1 - a) * len(s))))
        out[f"var{int(a * 100)}"] = float(-s[n - 1])
        out[f"es{int(a * 100)}"] = float(-s[:n].mean())
    return out


class Grid:
    """Fast evaluation of many policies on one set of loans: sorted by PD, with prefix sums of P_i and of
    P_i p_i(z), so a tier's totals for any PD interval cost two lookups."""

    def __init__(self, pd_, amt, rho, k=1.0):
        o = np.argsort(pd_)
        self.pd, self.amt = pd_[o], amt[o]
        q = np.clip(k * self.pd, 1e-9, 1 - 1e-9)
        pz = norm.cdf((norm.ppf(q)[:, None] - np.sqrt(rho) * Z[None, :]) / np.sqrt(1 - rho))
        self.cp = np.concatenate([[0.0], np.cumsum(self.amt)])
        self.cpd = np.concatenate([[0.0], np.cumsum(self.amt * self.pd)])
        self.cpz = np.vstack([np.zeros(NZ), np.cumsum(self.amt[:, None] * pz, axis=0)])
        self.total = self.amt.sum()

    def idx(self, x):
        return int(np.searchsorted(self.pd, x, side="left"))

    def evaluate(self, edges, table, rec=1.0):
        b = [0, self.idx(edges[0]), self.idx(edges[1]), self.idx(edges[2])]
        lent = self.cp[b[3]] - self.cp[0]
        if lent <= 0:
            return None
        rz = np.zeros(NZ)
        coll = rate = 0.0
        for k, name in enumerate("ABC"):
            c, r = table[name]
            s = self.cp[b[k + 1]] - self.cp[b[k]]
            q = self.cpz[b[k + 1]] - self.cpz[b[k]]
            rz += r * (s - q) - max(0.0, 1 - c * rec) * q
            coll += c * s
            rate += r * s
        rz /= lent
        out = summarise(rz)
        out.update({"approval_amount_share": float(lent / self.total), "approved": b[3],
                    "approval_rate": b[3] / len(self.pd), "mean_collateral": float(coll / lent), "mean_rate": float(rate / lent)})
        return out

    def tier_pd(self, edges):
        b = [0, self.idx(edges[0]), self.idx(edges[1]), self.idx(edges[2])]
        out = {}
        for k, name in enumerate("ABC"):
            s = self.cp[b[k + 1]] - self.cp[b[k]]
            out[name] = float((self.cpd[b[k + 1]] - self.cpd[b[k]]) / s) if s > 0 else 0.0
        return out
