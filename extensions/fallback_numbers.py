"""Fallback strategies and the proposal's remaining baselines, scored on the stored test predictions.

Run from the project folder:  uv run python extensions/fallback_numbers.py
Writes extensions/fallback_numbers.json (read by the website at /api/fallback),
reports/fallback.csv, reports/baselines_extra.csv and reports/figures/fallback.png.

Like presentation_numbers.py, nothing here trains or chooses the final model: it reads the
prepared data and deploy/predictions_test.parquet. The official result is unchanged.

Fallback here means: if the first model's answer is not good enough, the system asks the other
model. In the Arena data we only see one vote per prompt, so we use it as the stand-in for
"the user was not satisfied": the first answer lost the vote. A detected loss triggers a second
call, and the user then keeps the preferred answer. `r` is the share of losses the system detects
(a "regenerate" click, a thumbs-down, an automatic check). This is an offline scenario under these
assumptions, not a measured deployment effect.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from optiroute import common
from optiroute.evaluation import cluster_bootstrap, utility

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).with_name("fallback_numbers.json")
DETECT = [0.25, 0.5, 0.75, 1.0]          # share of losses that trigger the fallback
RATIOS = [2, 5, 10]                      # cost of a higher-tier call vs a lower-tier call
BUDGETS = [0.05, 0.10, 0.20, 0.30, 0.50]  # share of prompts sent to both models up front
HIGH_TIER = {"claude-1", "claude-2.0", "claude-2.1"}


def high(m):
    return m.startswith("gpt-4") or m in HIGH_TIER


def ci(x, groups):
    r = cluster_bootstrap(np.asarray(x, float), groups)
    return {"mean": float(r["mean"]), "lo": float(r["lo"]), "hi": float(r["hi"])}


def load():
    test = pd.read_parquet(ROOT / "deploy/predictions_test.parquet")
    comp = pd.read_parquet(common.COMPARISONS)
    text = comp.set_index("id")["text"]
    assert test.id.isin(text.index).all(), "test ids missing from the prepared data"
    test["chars"] = test.id.map(text).str.len().to_numpy()
    train = comp[(comp.split == "train") & comp.eligible].copy()
    train["chars"] = train.text.str.len()
    return test, train


# ---------- the proposal's remaining baselines ----------

def length_rule(train, test, prior=20):
    """Prompt-length rule: each model's training score on short vs long prompts (split at the training
    median), pulled toward its overall score; pick the model with the higher score for this prompt's length."""
    cut = float(train.chars.median())
    rows = pd.concat([pd.DataFrame({"model": train[f"model_{s}"], "long": train.chars > cut,
                                    "score": utility(c, train.y)}) for s, c in [("a", 0), ("b", 1)]])
    overall = rows.groupby("model").score.mean()
    st = rows.groupby(["model", "long"]).score.agg(["sum", "count"])
    shrunk = (st["sum"] + prior * overall.reindex(st.index.get_level_values(0)).to_numpy()) / (st["count"] + prior)
    long = (test.chars > cut).to_numpy()
    sa = np.array([shrunk.get((m, l), overall.get(m, 0.5)) for m, l in zip(test.model_a, long)])
    sb = np.array([shrunk.get((m, l), overall.get(m, 0.5)) for m, l in zip(test.model_b, long)])
    best = (test.alpha_b > test.alpha_a).astype(int).to_numpy()
    lead = np.round(sb - sa, 12)
    return np.where(lead == 0, best, lead > 0).astype(int), cut


def baselines(train, test):
    y, g = test.y.to_numpy(), test.group_id.to_numpy()
    glob = (test.alpha_b > test.alpha_a).astype(int).to_numpy()
    ml_lead = np.round((test.p_b - test.p_a).to_numpy(), 12)
    ml = np.where(ml_lead == 0, glob, ml_lead > 0).astype(int)
    length, cut = length_rule(train, test)
    base = utility(glob, y)
    out = []
    for name, ch in [("Always the globally stronger model (baseline)", glob),
                     ("Always model A (first position)", np.zeros_like(y)),
                     ("Always model B (second position)", np.ones_like(y)),
                     (f"Prompt-length rule (split at {cut:.0f} characters)", length),
                     ("Prompt-aware model (main result)", ml)]:
        u = utility(ch, y)
        d = ci(u - base, g)
        out.append({"policy": name, "score": float(u.mean()), "loss_rate": float((u == 0).mean()),
                    "switched": float((ch != glob).mean()),
                    "gain": d["mean"] * 100, "lo": d["lo"] * 100, "hi": d["hi"] * 100})
    return out, cut


# ---------- fallback strategies ----------

def reactive(test):
    """Ask the first-choice model; on a detected loss, ask the other one."""
    y, g = test.y.to_numpy(), test.group_id.to_numpy()
    glob = (test.alpha_b > test.alpha_a).astype(int).to_numpy()
    ml_lead = np.round((test.p_b - test.p_a).to_numpy(), 12)
    ml = np.where(ml_lead == 0, glob, ml_lead > 0).astype(int)
    rows = []
    for r in DETECT:
        res = {}
        for name, ch in [("global", glob), ("prompt", ml)]:
            u = utility(ch, y)
            lost = (u == 0).astype(float)
            score = u + r * lost                     # a detected loss ends with the preferred answer
            calls = 1 + r * lost
            res[name] = (score, calls)
            rows.append({"detect": r, "first_choice": name, "score": float(score.mean()),
                         "calls": float(calls.mean()), "fallback_rate": float((r * lost).mean())})
        ds = ci(res["prompt"][0] - res["global"][0], g)
        dc = ci(res["prompt"][1] - res["global"][1], g)
        rows.append({"detect": r, "first_choice": "prompt minus global",
                     "score": ds["mean"], "score_lo": ds["lo"], "score_hi": ds["hi"],
                     "calls": dc["mean"], "calls_lo": dc["lo"], "calls_hi": dc["hi"]})
    return rows


def cascade(test):
    """Cross-tier pairs: start cheap and escalate on a detected loss, vs always paying for the higher tier."""
    x = test[test.model_a.map(high) != test.model_b.map(high)].reset_index(drop=True)
    a_high = x.model_a.map(high).to_numpy()
    y, g = x.y.to_numpy(), x.group_id.to_numpy()
    hi_choice = np.where(a_high, 0, 1)
    lo_choice = 1 - hi_choice
    glob = (x.alpha_b > x.alpha_a).astype(int).to_numpy()
    ml_lead = np.round((x.p_b - x.p_a).to_numpy(), 12)
    ml = np.where(ml_lead == 0, glob, ml_lead > 0).astype(int)
    rows = []
    for ratio in RATIOS:
        def price(ch):
            return np.where(ch == hi_choice, ratio, 1.0)
        for r in DETECT:
            plans = {}
            for name, first, fb in [("Always higher tier, no fallback", hi_choice, False),
                                    ("Lower tier first, escalate on a detected loss", lo_choice, True),
                                    ("Global-strength pick, fall back to the other", glob, True),
                                    ("Prompt-aware pick, fall back to the other", ml, True)]:
                u = utility(first, y)
                lost = (u == 0).astype(float) * (r if fb else 0.0)
                score = u + lost
                cost = price(first) + lost * price(1 - first)
                plans[name] = (score, cost)
                rows.append({"ratio": ratio, "detect": r, "plan": name, "score": float(score.mean()),
                             "cost": float(cost.mean()), "calls": float(1 + lost.mean())})
            base_s, base_c = plans["Always higher tier, no fallback"]
            for name in ["Lower tier first, escalate on a detected loss", "Prompt-aware pick, fall back to the other"]:
                ds, dc = ci(plans[name][0] - base_s, g), ci(plans[name][1] - base_c, g)
                rows.append({"ratio": ratio, "detect": r, "plan": f"{name} minus always higher tier",
                             "score": ds["mean"], "score_lo": ds["lo"], "score_hi": ds["hi"],
                             "cost": dc["mean"], "cost_lo": dc["lo"], "cost_hi": dc["hi"]})
    return rows, len(x)


def ask_both(test):
    """Send the least certain prompts to both models up front and keep the preferred answer.
    Which prompts? The ones where the predicted lead is smallest: prompt-aware vs global (names only)."""
    y, g = test.y.to_numpy(), test.group_id.to_numpy()
    glob = (test.alpha_b > test.alpha_a).astype(int).to_numpy()
    ml_lead = np.round((test.p_b - test.p_a).to_numpy(), 12)
    ml = np.where(ml_lead == 0, glob, ml_lead > 0).astype(int)
    best = np.where(y == 2, 0.5, 1.0)                 # both answers seen: the preferred one, or a tie
    conf = {"prompt": np.abs(test.p_b - test.p_a).to_numpy(), "global": np.abs(test.g_b - test.g_a).to_numpy()}
    first = {"prompt": ml, "global": glob}
    rows = []
    for b in BUDGETS:
        res = {}
        for name in ["prompt", "global"]:
            k = int(round(b * len(y)))
            both = np.zeros(len(y), bool)
            both[np.argsort(conf[name], kind="stable")[:k]] = True
            score = np.where(both, best, utility(first[name], y))
            res[name] = score
            rows.append({"budget": b, "gate": name, "score": float(score.mean()), "calls": 1 + b})
        d = ci(res["prompt"] - res["global"], g)
        rows.append({"budget": b, "gate": "prompt minus global", "score": d["mean"],
                     "score_lo": d["lo"], "score_hi": d["hi"], "calls": 1 + b})
    return rows


def figure(casc, ratio=5, r=0.5):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    d = pd.DataFrame(casc)
    d = d[(d.ratio == ratio) & ~d.plan.str.contains("minus")]
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    marks = {"Always higher tier, no fallback": "s", "Lower tier first, escalate on a detected loss": "o",
             "Global-strength pick, fall back to the other": "^", "Prompt-aware pick, fall back to the other": "D"}
    colors = {"Always higher tier, no fallback": "#555555", "Lower tier first, escalate on a detected loss": "#2a7ab8",
              "Global-strength pick, fall back to the other": "#e07b39", "Prompt-aware pick, fall back to the other": "#2f9e6e"}
    for plan, sub in d.groupby("plan"):
        sub = sub.sort_values("detect")
        ax.plot(sub.cost, sub.score * 100, marker=marks[plan], color=colors[plan], label=plan, lw=1.5)
        for _, row in sub.iterrows():
            if plan == "Lower tier first, escalate on a detected loss":
                ax.annotate(f"r={row.detect:g}", (row.cost, row.score * 100), fontsize=7,
                            xytext=(4, -9), textcoords="offset points", color=colors[plan])
    ax.set_xlabel(f"expected cost per request (lower tier = 1, higher tier = {ratio})")
    ax.set_ylabel("score per 100 requests")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, loc="lower right", frameon=False)
    ax.set_title("Fallback plans on cross-tier test pairs (r = share of losses detected)", fontsize=9)
    fig.tight_layout()
    path = ROOT / "reports/figures/fallback.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200)
    return path


def main():
    test, train = load()
    base, cut = baselines(train, test)
    react = reactive(test)
    casc, n_cross = cascade(test)
    both = ask_both(test)
    out = {"n_test": len(test), "n_cross": n_cross, "length_cut": cut, "detect": DETECT, "ratios": RATIOS,
           "budgets": BUDGETS, "baselines": base, "reactive": react, "cascade": casc, "ask_both": both}
    OUT.write_text(json.dumps(out, indent=1))
    pd.DataFrame(base).to_csv(ROOT / "reports/baselines_extra.csv", index=False)
    pd.concat([pd.DataFrame(react).assign(analysis="reactive"), pd.DataFrame(casc).assign(analysis="cascade"),
               pd.DataFrame(both).assign(analysis="ask_both")]).to_csv(ROOT / "reports/fallback.csv", index=False)
    print("figure:", figure(casc))
    print(pd.DataFrame(base).round(4).to_string())


if __name__ == "__main__":
    main()
