"""Probability metrics, calibration, and the four routing policies with their uncertainty."""
import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_fscore_support

from optiroute.common import CATEGORIES, SEED, TAU_GRID, TIE, A, B

OUTCOMES = ["A", "B", "tie"]    # names for label codes 0, 1, 2
TEMPERATURES = np.arange(50, 301) / 100


# --- Probabilities ---

def _log_loss(p, y):
    return -np.log(np.maximum(p[np.arange(len(y)), y], 1e-15)).mean()


def apply_temperature(p, T):
    """T > 1 softens the probabilities, T < 1 sharpens them."""
    q = p ** (1 / T)
    return q / q.sum(axis=1, keepdims=True)


def fit_temperature(p, y):
    """The grid temperature with the lowest log loss."""
    y = np.asarray(y)
    return float(min(TEMPERATURES, key=lambda T: _log_loss(apply_temperature(p, T), y)))


def calibration_table(p, y, bins=10):
    """Predicted versus observed frequency per outcome and probability bin (empty bins are left out)."""
    rows = pd.DataFrame({
        "outcome": np.tile(OUTCOMES, len(y)),
        "predicted": p.ravel(),
        "observed": np.eye(3)[np.asarray(y)].ravel(),
    })
    rows["bin"] = np.minimum((rows["predicted"] * bins).astype(int), bins - 1)
    return rows.groupby(["outcome", "bin"]).agg(
        n=("predicted", "size"), predicted=("predicted", "mean"), observed=("observed", "mean"),
    ).reset_index()


def prob_metrics(p, y):
    y = np.asarray(y)
    precision, recall, f1, support = precision_recall_fscore_support(
        y, p.argmax(axis=1), labels=[A, B, TIE], zero_division=0)
    table = calibration_table(p, y)
    gap = (table["predicted"] - table["observed"]).abs()
    return {
        "log_loss": float(_log_loss(p, y)),
        "balanced_accuracy": float(recall[support > 0].mean()),
        "ece": float((table["n"] * gap).sum() / table["n"].sum()),   # averaged over the three outcomes
        "per_class": {name: {"precision": float(precision[k]), "recall": float(recall[k]),
                             "f1": float(f1[k]), "n": int(support[k])}
                      for k, name in enumerate(OUTCOMES)},
    }


# --- Policies ---

def utility(choice, y, tie=0.5):
    """Score of choosing A (0) or B (1): win 1, loss 0, tie `tie`."""
    y = np.asarray(y)
    return np.where(y == TIE, tie, np.asarray(choice) == y)


def category_scores(train, prior=20):
    """Each model's training score per category, pulled toward its overall score when data is thin."""
    rows = pd.concat([
        pd.DataFrame({"model": train[f"model_{side}"], "category": train["category"],
                      "score": utility(code, train["y"])})
        for side, code in [("a", A), ("b", B)]
    ])
    overall = rows.groupby("model")["score"].mean()
    pairs = pd.MultiIndex.from_product([CATEGORIES, overall.index], names=["category", "model"])
    stats = rows.groupby(["category", "model"])["score"].agg(["sum", "count"]).reindex(pairs, fill_value=0)
    r = overall.loc[pairs.get_level_values("model")].to_numpy()
    return ((stats["sum"] + prior * r) / (stats["count"] + prior)).rename("score").reset_index()


def policy_choices(pred, tau):
    """The model each policy picks on every row: 0 = A, 1 = B."""
    inputs = ["alpha_a", "alpha_b", "simple_a", "simple_b", "p_a", "p_b"]
    if pred[inputs].isna().any(axis=None):
        raise ValueError("Missing values in the policy inputs would silently choose model A")

    best = (pred["alpha_b"] > pred["alpha_a"]).to_numpy().astype(int)    # globally stronger model
    # How far B leads A. Rounding stops floating-point noise from breaking exact ties.
    simple_lead = (pred["simple_b"] - pred["simple_a"]).to_numpy().round(12)
    ml_lead = (pred["p_b"] - pred["p_a"]).to_numpy().round(12)    # 0.5*p(tie) cancels out
    advantage = np.where(best == B, -ml_lead, ml_lead)            # of the model `best` did not pick
    return pd.DataFrame({
        "global": best,
        "simple": np.where(simple_lead == 0, best, simple_lead > 0),
        "ml": np.where(ml_lead == 0, best, ml_lead > 0),
        "threshold": np.where(advantage > tau, 1 - best, best),
    }, index=pred.index)


def tune_tau(pred):
    """The tau with the best threshold-policy score; ties go to the larger tau."""
    def score(tau):
        return utility(policy_choices(pred, tau)["threshold"], pred["y"]).sum()
    return max(TAU_GRID, key=lambda tau: (score(tau), tau))


# --- Uncertainty ---

def _mean(x):
    return float(np.mean(x)) if len(x) else np.nan


def cluster_se(d, groups):
    """Standard error of the mean of d when rows in the same prompt group are related."""
    d, codes = np.asarray(d, dtype=float), pd.factorize(np.asarray(groups))[0]
    totals = np.bincount(codes, d - _mean(d))
    if len(totals) < 2:
        return np.nan
    return float(np.sqrt(len(totals) / (len(totals) - 1) * (totals ** 2).sum()) / len(d))


def cluster_bootstrap(d, groups, n_boot=5000, seed=SEED):
    """Mean of d, with a 95% interval from resampling whole prompt groups instead of rows."""
    d, codes = np.asarray(d, dtype=float), pd.factorize(np.asarray(groups))[0]
    totals = np.column_stack([np.bincount(codes, d), np.bincount(codes)])    # per group: sum of d, rows
    if len(totals) < 2:    # one group says nothing about how much groups vary
        return {"mean": _mean(d), "lo": np.nan, "hi": np.nan}
    # Groups with the same totals are interchangeable, so it is enough to draw how many of each
    # kind land in a resample. That is the same bootstrap, only faster.
    kinds, counts = np.unique(totals, axis=0, return_counts=True)
    draws = np.random.default_rng(seed).multinomial(len(totals), counts / len(totals), size=n_boot)
    sums, sizes = (draws @ kinds).T
    lo, hi = np.quantile(sums / sizes, [0.025, 0.975])
    return {"mean": _mean(d), "lo": float(lo), "hi": float(hi)}


def policy_table(pred, tau, tie=0.5, by=None):
    """Score every policy on all rows (group "all") and, if `by` is given, on each value of that column.

    `gain` is the mean score minus the global policy's. The interval leaves out training randomness.
    """
    choices = policy_choices(pred, tau)
    prompts = pred["group_id"].to_numpy()
    baseline = utility(choices["global"], pred["y"], tie)
    subsets = {"all": np.arange(len(pred))}    # row positions
    if by:
        subsets |= pred.groupby(by, observed=True).indices

    rows = []
    for group, idx in subsets.items():
        for policy in choices:
            score = utility(choices[policy], pred["y"], tie)[idx]
            base = baseline[idx]
            switched = (choices[policy] != choices["global"]).to_numpy()[idx]
            gain = cluster_bootstrap(score - base, prompts[idx])
            rows.append({
                "policy": policy, "group": group, "n": len(idx),
                "mean_score": _mean(score), "switch_rate": _mean(switched),
                "n_switched": int(switched.sum()),
                "switched_score": _mean(score[switched]),
                "switched_baseline_score": _mean(base[switched]),
                "gain": gain["mean"], "gain_lo": gain["lo"], "gain_hi": gain["hi"],
            })
    return pd.DataFrame(rows)
