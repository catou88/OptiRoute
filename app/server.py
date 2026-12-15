"""The web app: a small API over the saved results, plus the page in app/static.

Run it with: uv run uvicorn --app-dir app server:app
Restart it to pick up new results.
"""
import json
from functools import lru_cache
from inspect import signature
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest, norm
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from optiroute import common
from optiroute.common import TAU_GRID, TIE, A, B, task_category
from optiroute.data import load_comparisons
from optiroute.evaluation import (
    calibration_table,
    category_scores,
    cluster_bootstrap,
    cluster_se,
    policy_choices,
    policy_table,
    prob_metrics,
    utility,
)
from optiroute.router import Router

SPLITS = ["val", "test"]
MIN_SCORED = 30   # below this, a what-if result is not worth showing


# ---------- Saved results ----------

@lru_cache
def router():
    return Router.load(common.ARTIFACTS / "final_model.joblib")


@lru_cache
def predictions():
    """Stored predictions by split. Test results older than the model are left out."""
    paths = {s: common.ARTIFACTS / f"predictions_{s}.parquet" for s in SPLITS}
    model_time = (common.ARTIFACTS / "final_model.joblib").stat().st_mtime
    if paths["test"].exists() and paths["test"].stat().st_mtime < model_time:
        del paths["test"]
    return {s: pd.read_parquet(p) for s, p in paths.items() if p.exists()}


@lru_cache
def training_votes():
    return load_comparisons(("train",))[["model_a", "model_b", "y", "category"]]


# ---------- Model estimates for a typed prompt ----------

def setup():
    r = router()
    return {"models": sorted(r.model_names), "excluded": r.excluded_models, "splits": list(predictions()),
            "pair": max(r.saved["pair_counts"], key=r.saved["pair_counts"].get), "circular": r.family != "davidson",
            "taus": TAU_GRID, "tau": min(TAU_GRID, key=lambda t: abs(t - r.tau)), "n_votes": len(training_votes())}


def rank(prompt, models=None):
    """The ranking, and every pairing as a grid with the models in order of overall strength."""
    r = router()
    ranking = r.rank(prompt, models or None)
    strength = dict(zip(r.model_names, r.saved["alpha"]))
    order = sorted(ranking["model"], key=strength.get, reverse=True)

    first, second = np.triu_indices(len(order), k=1)
    index = np.array([r.model_names.index(m) for m in order])
    p = r._predict(r.saved["model"], index[first], index[second], r._features(prompt))
    preference = (p[:, 0] + 0.5 * p[:, 2]).round(6)
    return {"category": task_category(prompt), "strongest": order[0], "ranking": ranking.to_dict("records"),
            "order": order, "pairs": preference.tolist(),              # stronger model over weaker, row by row
            "n_changed": int((preference < 0.5).sum())}


def compare(prompt, a, b):
    r = router()
    estimate = r.pair(prompt, a, b)
    votes = training_votes()
    as_shown = votes[(votes["model_a"] == a) & (votes["model_b"] == b)]
    swapped = votes[(votes["model_a"] == b) & (votes["model_b"] == a)]
    outcomes = pd.concat([as_shown, swapped.assign(y=swapped["y"].map({A: B, B: A, TIE: TIE}))])
    category = task_category(prompt)

    def count(y):
        return {"a": int((y == A).sum()), "tie": int((y == TIE).sum()), "b": int((y == B).sum())}
    return estimate | {"stronger": r.strongest([a, b]), "category": category, "votes": count(outcomes["y"]),
                       "category_votes": count(outcomes["y"][outcomes["category"] == category])}


# ---------- Results on recorded votes ----------

@lru_cache
def analytics(n_models=10):
    """What people voted for in the training data, by task type."""
    r, votes = router(), training_votes()
    scores = category_scores(votes).pivot(index="model", columns="category", values="score").loc[r.model_names]
    tasks = votes.groupby("category").agg(n=("y", "size"), ties=("y", lambda y: (y == TIE).mean()))
    tasks = tasks.sort_values("n", ascending=False)
    strongest = sorted(r.model_names, key=dict(zip(r.model_names, r.saved["alpha"])).get, reverse=True)[:n_models]
    return {"tasks": [{"name": c, "n": int(t.n), "ties": t.ties} for c, t in tasks.iterrows()],
            "models": [{"model": m, "scores": scores.loc[m, tasks.index].tolist()} for m in strongest]}


def finding(gain, lo, hi):
    """What the interval supports, whichever way the result went."""
    if lo == hi == 0:
        return "Using the prompt made no difference to the score."
    if lo > 0:
        return "Using the prompt scored higher than always choosing the stronger model."
    if hi < 0:
        return "Using the prompt scored lower than always choosing the stronger model."
    return "No difference detected between using the prompt and always choosing the stronger model."


@lru_cache
def results(split):
    data, tau = predictions()[split], router().tau
    table = policy_table(data, tau, by="category")
    overall = table[table["group"] == "all"].set_index("policy", drop=False)
    ml = overall.loc["ml"]
    categories = table[(table["policy"] == "ml") & (table["group"] != "all")].sort_values("n", ascending=False)
    calibration = calibration_table(data[["p_a", "p_b", "p_tie"]].to_numpy(), data["y"])
    return {"n": len(data), "finding": finding(ml["gain"], ml["gain_lo"], ml["gain_hi"]), "tau": tau,
            "policies": records(overall), "categories": records(categories), "calibration": records(calibration)}


def sensitivity(split, tie, tau, models=None):
    """Score the stored predictions again under different assumptions. Nothing is retrained."""
    if not 0 <= tie <= 1:
        raise ValueError("A tie must be worth between 0 and 1.")
    data = predictions()[split]
    if models:
        router().check_supported(models)
        data = data[data["model_a"].isin(models) & data["model_b"].isin(models)]
    if len(data) < MIN_SCORED:
        raise ValueError(f"Only {len(data)} comparisons are between these models. Include more models to see a result.")
    table = policy_table(data, tau, tie=tie).set_index("policy")
    row = table.loc["threshold"]

    thresholds = []
    for t in TAU_GRID:
        choice = policy_choices(data, t)
        difference = utility(choice["threshold"], data["y"]) - utility(choice["global"], data["y"])
        gain, margin = difference.mean(), 1.96 * cluster_se(difference, data["group_id"])
        thresholds.append({"tau": t, "gain": gain, "gain_lo": gain - margin, "gain_hi": gain + margin})

    choice = policy_choices(data, tau)
    ties = [{"tie": t, "router": utility(choice["threshold"], data["y"], t).mean(),
             "baseline": utility(choice["global"], data["y"], t).mean()} for t in [0, 0.25, 0.5, 0.75, 1]]
    return {"n": len(data), "finding": finding(row["gain"], row["gain_lo"], row["gain_hi"]),
            "router": row["mean_score"], "baseline": table.loc["global", "mean_score"],
            "switch_rate": row["switch_rate"], "gain": row["gain"], "gain_lo": row["gain_lo"],
            "gain_hi": row["gain_hi"], "thresholds": thresholds, "ties": ties}


PREDICTORS = {"guess": "Equal chances (1/3 each)", "frequency": "Outcome shares only",
              "global": "Baseline: model strength only", "ml": "Prompt-aware model"}
Z95, Z90, Z80 = norm.ppf(0.975), norm.ppf(0.95), norm.ppf(0.8)


def fit_row(p, y):
    """Fit metrics for one set of predicted chances (columns A, B, tie)."""
    m = prob_metrics(p, y)
    decided = y != TIE
    return {"log_loss": m["log_loss"], "brier": float(((p - np.eye(3)[y]) ** 2).sum(axis=1).mean()),
            "accuracy": float((p.argmax(axis=1) == y).mean()), "balanced_accuracy": m["balanced_accuracy"],
            "macro_f1": float(np.mean([c["f1"] for c in m["per_class"].values()])), "ece": m["ece"],
            "per_class": m["per_class"],
            "decided_accuracy": float(((p[:, B] > p[:, A]).astype(int) == y)[decided].mean())}


@lru_cache
def evaluation():
    """Method, fit, power and equivalence numbers, all computed from the stored predictions."""
    preds, r, votes = predictions(), router(), training_votes()
    split = "test" if "test" in preds else "val"
    data = preds[split]
    y, groups, n = data["y"].to_numpy(), data["group_id"].to_numpy(), len(data)

    shares = np.bincount(votes["y"], minlength=3) / len(votes)
    chances = {"guess": np.full((n, 3), 1 / 3), "frequency": np.tile(shares, (n, 1)),
               "global": data[["g_a", "g_b", "g_tie"]].to_numpy(), "ml": data[["p_a", "p_b", "p_tie"]].to_numpy()}
    fit = [{"name": k, "label": PREDICTORS[k]} | fit_row(p, y) for k, p in chances.items()]
    for row in fit[:2]:
        row["decided_accuracy"] = None     # these give both models the same chance, so they cannot pick a winner
    rows = np.arange(n)
    loss_gain = cluster_bootstrap(np.log(chances["ml"][rows, y]) - np.log(chances["global"][rows, y]), groups)

    choice = policy_choices(data, r.tau)
    ml, base = choice["ml"].to_numpy(), choice["global"].to_numpy()
    switched = ml != base
    wins, ties = int(((y == ml) & switched).sum()), int(((y == TIE) & switched).sum())
    losses = int(switched.sum()) - wins - ties
    sign = binomtest(wins, wins + losses)
    decided = y != TIE
    base_wins = int(((y == base) & decided).sum())
    base_test = binomtest(base_wins, int(decided.sum()))

    difference = utility(ml, y) - utility(base, y)
    gain, se = float(difference.mean()), cluster_se(difference, groups)
    boot = cluster_bootstrap(difference, groups)
    mde = (Z95 + Z80) * se

    def power(delta):
        return float(norm.cdf(delta / se - Z95) + norm.cdf(-delta / se - Z95))

    def tost(margin):
        return float(max(norm.sf((gain + margin) / se), norm.sf((margin - gain) / se)))

    comparisons = pd.read_parquet(common.COMPARISONS, columns=["split", "group_id", "eligible"])
    comparisons = comparisons[comparisons["eligible"]]
    sizes = comparisons.groupby("split").agg(n=("group_id", "size"), prompts=("group_id", "nunique"))

    decided_votes = votes[votes["y"] != TIE]
    winner = np.where(decided_votes["y"] == A, decided_votes["model_a"], decided_votes["model_b"])
    played = pd.concat([decided_votes["model_a"], decided_votes["model_b"]]).value_counts()
    won = pd.Series(winner).value_counts().reindex(played.index, fill_value=0)
    strength = sorted(zip(r.model_names, r.saved["alpha"]), key=lambda m: -m[1])
    models = [{"model": m, "rank": i + 1, "strength": float(a), "decided": int(played.get(m, 0)),
               "win_rate": float(won.get(m, 0) / played[m]) if played.get(m, 0) else None}
              for i, (m, a) in enumerate(strength)]

    return {
        "split": split, "n": n, "tau": r.tau, "family": r.family, "feature_set": r.saved.get("feature_set"),
        "sizes": [{"split": s, "n": int(sizes.loc[s, "n"]), "prompts": int(sizes.loc[s, "prompts"])}
                  for s in ["train", "val", "test"] if s in sizes.index],
        "fit": fit, "loss_gain": loss_gain,           # log loss of the baseline minus the prompt-aware model's
        "example": {"model_a": data["model_a"].iloc[0], "model_b": data["model_b"].iloc[0],
                    "y": int(y[0]), "ml": chances["ml"][0].tolist(), "global": chances["global"][0].tolist()},
        "switched": {"n": int(switched.sum()), "wins": wins, "ties": ties, "losses": losses,
                     "p": float(sign.pvalue), "rate": wins / (wins + losses),
                     "rate_lo": float(sign.proportion_ci().low), "rate_hi": float(sign.proportion_ci().high)},
        "baseline_decided": {"n": int(decided.sum()), "wins": base_wins, "rate": base_wins / int(decided.sum()),
                             "lo": float(base_test.proportion_ci().low), "hi": float(base_test.proportion_ci().high)},
        "gain": {"mean": gain, "lo": boot["lo"], "hi": boot["hi"], "se": se,
                 "lo90": gain - Z90 * se, "hi90": gain + Z90 * se},
        "mde": mde,
        "power_curve": [{"delta": d / 100, "power": power(d / 100)} for d in np.arange(0, 2.01, 0.05).round(2)],
        "sample_sizes": [{"delta": d / 100, "n": round(n * (mde / (d / 100)) ** 2), "power_now": power(d / 100)}
                         for d in [0.25, 0.5, 1, 2]],
        "equivalence": [{"margin": m / 100, "p": tost(m / 100)} for m in [0.25, 0.5, 0.75, 1]],
        "models": models,
    }


EXTRAS = Path(__file__).resolve().parent.parent / "extensions" / "presentation_numbers.json"


def extras():
    """The data, model-choice and cost numbers from extensions/presentation_numbers.py."""
    if not EXTRAS.exists():
        raise ValueError("These numbers are missing. Create them with: uv run python extensions/presentation_numbers.py")
    return json.loads(EXTRAS.read_text())


FALLBACK = Path(__file__).resolve().parent.parent / "extensions" / "fallback_numbers.json"


def fallback():
    """Fallback plans and the extra baselines from extensions/fallback_numbers.py."""
    if not FALLBACK.exists():
        raise ValueError("These numbers are missing. Create them with: uv run python extensions/fallback_numbers.py")
    return json.loads(FALLBACK.read_text())


def records(table):
    """Rows as plain dicts. Missing numbers become null, which JSON allows and NaN does not."""
    return table.astype(object).where(table.notna(), None).to_dict("records")


# ---------- Web ----------

TYPES = {"prompt": str, "a": str, "b": str, "split": str, "tie": (int, float), "tau": (int, float), "models": list}


async def read_arguments(request, function):
    """The request's JSON, checked against what `function` takes."""
    arguments = await request.json() if request.method == "POST" else {}
    signature(function).bind(**arguments)
    if not all(isinstance(value, TYPES[name]) for name, value in arguments.items()):
        raise TypeError
    if arguments.get("split", "val") not in SPLITS:
        raise ValueError
    return arguments


def api(function):
    """Call `function` with the request's JSON. Its ValueErrors are written for people, so show them."""
    async def endpoint(request):
        try:
            arguments = await read_arguments(request, function)
        except (TypeError, ValueError):
            return JSONResponse({"error": "The server could not read that request."}, 400)
        try:
            return JSONResponse(await run_in_threadpool(function, **arguments))
        except FileNotFoundError:
            return JSONResponse({"error": "The saved results are missing. Create them with: uv run optiroute all"}, 503)
        except ValueError as error:
            return JSONResponse({"error": str(error)}, 400)
    return endpoint


class Page(StaticFiles):
    """Browsers must check for a newer file each time, so a new version never mixes with an old one."""
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app = Starlette(
    routes=[*[Route(f"/api/{f.__name__}", api(f)) for f in (setup, analytics, evaluation, extras, fallback)],
            *[Route(f"/api/{f.__name__}", api(f), methods=["POST"]) for f in (rank, compare, results, sensitivity)],
            Mount("/", Page(directory=Path(__file__).parent / "static", html=True))],
    middleware=[Middleware(GZipMiddleware)], max_body_size=200_000)
