"""Numbers for the presentation's data, model and cost slides, saved for the website.

Run from the project folder:  uv run python extensions/presentation_numbers.py
It writes extensions/presentation_numbers.json, which the website reads at /api/extras.

Nothing here trains or chooses a model. It reads the prepared data, the validation results in
reports/ablation_validation.csv and the stored test predictions, and scores them again. The code in
src/optiroute/ is only imported, never changed, so the official result stays as it is.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from optiroute import common
from optiroute.data import assign_groups, load_raw
from optiroute.evaluation import cluster_bootstrap, utility

OUT = Path(__file__).with_name("presentation_numbers.json")
CUTOFFS = [0.7, 0.8, 0.9]            # 0.8 is the official one
CANDIDATE_SETS = ["eng", "eng_text"]  # the selection rule only compared prompt-aware models
LAM = 0.025                           # score points worth one cost unit
COST_RATIOS = [2, 5, 10]
SHOWN_RATIO = 5
HIGH_TIER = {"claude-1", "claude-2.0", "claude-2.1"}   # plus every gpt-4 model


def interval(r):
    return {"mean": r["mean"], "lo": r["lo"], "hi": r["hi"]}


def data_numbers():
    raw = load_raw()
    single = raw[raw.n_turns == 1].reset_index(drop=True)
    comparisons = pd.read_parquet(common.COMPARISONS)
    kept = comparisons[comparisons.eligible]
    excluded = sorted((set(comparisons.model_a) | set(comparisons.model_b)) - (set(kept.model_a) | set(kept.model_b)))
    return {
        "cleaning": {"raw": len(raw), "single_turn": len(single), "multi_turn": len(raw) - len(single),
                     "ineligible": int((~comparisons.eligible).sum()), "eligible": int(comparisons.eligible.sum()),
                     "excluded_models": excluded},
        "cutoffs": [{"cutoff": c, "groups": int(assign_groups(single.text, threshold=c).group_id.nunique()),
                     "official": c == 0.8} for c in CUTOFFS],
    }


def interval_numbers(test):
    best = (test.alpha_b > test.alpha_a).astype(int)
    ml = (test.p_b > test.p_a).astype(int)       # the final model's threshold is 0
    d = utility(ml, test.y) - utility(best, test.y)
    return {"rows": interval(cluster_bootstrap(d, np.arange(len(test)))),
            "prompts": interval(cluster_bootstrap(d, test.group_id))}


def model_numbers():
    table = pd.read_csv(common.REPORTS / "ablation_validation.csv")
    selection = json.loads((common.ARTIFACTS / "selection.json").read_text())
    global_log_loss = float(table.query("family == 'davidson' and feature_set == 'ids'").log_loss.iloc[0])
    pool = table[table.feature_set.isin(CANDIDATE_SETS)]
    lowest = pool.loc[pool.log_loss.idxmin()]
    highest = pool.loc[pool.gain.idxmax()]
    rules = [
        {"rule": "Fixed in advance", "detail": "Simplest model within one standard error of the best gain",
         "family": selection["family"], "feature_set": selection["feature_set"], "official": True},
        {"rule": "Lowest log loss", "detail": "The best fit on validation",
         "family": lowest.family, "feature_set": lowest.feature_set, "official": False},
        {"rule": "Highest gain", "detail": "The best routing score on validation",
         "family": highest.family, "feature_set": highest.feature_set, "official": False},
    ]
    for r in rules:
        row = table[(table.family == r["family"]) & (table.feature_set == r["feature_set"])].iloc[0]
        r.update(log_loss=float(row.log_loss), gain=float(row.gain), gain_lo=float(row.gain_lo), gain_hi=float(row.gain_hi))
    return {"global_log_loss": global_log_loss,
            "table": table[["family", "feature_set", "log_loss", "gain", "gain_lo", "gain_hi"]].to_dict("records"),
            "rules": rules}


def cost_numbers(test):
    def high(m):
        return m.startswith("gpt-4") or m in HIGH_TIER

    x = test[test.model_a.map(high) != test.model_b.map(high)].reset_index(drop=True)
    a_high = x.model_a.map(high).to_numpy()
    y, groups = x.y.to_numpy(), x.group_id.to_numpy()

    def cost_aware(pa, pb, margin):
        """Choose the higher-tier model only if its chance to win minus its chance to lose beats the margin."""
        pick_high = np.where(a_high, pa - pb, pb - pa) > margin
        return np.where(pick_high == a_high, 0, 1)          # 0 = A, 1 = B

    def cost(choice, ratio):
        return float(np.where((choice == 0) == a_high, ratio, 1.0).mean())

    p = (x.p_a.to_numpy(), x.p_b.to_numpy())
    g = (x.g_a.to_numpy(), x.g_b.to_numpy())
    quality = (x.p_b > x.p_a).astype(int).to_numpy()
    quality_score = utility(quality, y)

    sensitivity = []
    for ratio in COST_RATIOS:
        margin = LAM * (ratio - 1)
        choice = cost_aware(*p, margin)
        r = cluster_bootstrap(utility(choice, y) - quality_score, groups)
        sensitivity.append({"ratio": ratio, "margin": margin, "saving": 1 - cost(choice, ratio) / cost(quality, ratio),
                            "score_change": r["mean"], "lo": r["lo"], "hi": r["hi"]})

    margin = LAM * (SHOWN_RATIO - 1)
    policies = []
    for name, choice in [("Prompt-aware, quality first", quality),
                         ("Prompt-aware, cost aware", cost_aware(*p, margin)),
                         ("Global strength, quality first", (x.g_b > x.g_a).astype(int).to_numpy()),
                         ("Global strength, cost aware", cost_aware(*g, margin))]:
        policies.append({"policy": name, "cost": cost(choice, SHOWN_RATIO), "score": float(utility(choice, y).mean())})

    margins = sorted(set(np.round(np.r_[np.linspace(-1, 1, 201)], 3)))
    curves = {name: [{"margin": float(m), "cost": cost(cost_aware(*probs, m), SHOWN_RATIO),
                      "score": float(utility(cost_aware(*probs, m), y).mean())} for m in margins]
              for name, probs in [("prompt", p), ("global", g)]}
    return {"n": len(x), "lam": LAM, "ratio": SHOWN_RATIO, "margin": margin,
            "high_tier": sorted({m for m in pd.concat([test.model_a, test.model_b]) if high(m)}),
            "sensitivity": sensitivity, "policies": policies, "curves": curves}


def main():
    test = pd.read_parquet(common.ARTIFACTS / "predictions_test.parquet")
    numbers = {**data_numbers(), "intervals": interval_numbers(test), "models": model_numbers(),
               "cost": cost_numbers(test)}
    OUT.write_text(json.dumps(numbers, indent=1, default=float))
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
