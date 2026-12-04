"""The whole experiment, one function per stage. `uv run optiroute all` runs them in order.

prepare  download the data, split it by prompt group, and audit it
tune     choose hyperparameters by cross-validation inside the training rows
select   fit every tuned model on train, compare them on validation, and save the chosen one
test     score the chosen model on the test rows, once
report   write the tables, the figures and reports/results.md
"""
import argparse
import hashlib
import json
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from optiroute import common, data
from optiroute.benchmarks import (
    _source_hash,
    _split_hashes,
    build_leaderboard,
    log_run,
    read_log,
)
from optiroute.common import FAMILIES, FEATURE_SETS, N_FOLDS, SEED
from optiroute.evaluation import (
    apply_temperature,
    calibration_table,
    category_scores,
    cluster_se,
    fit_temperature,
    policy_choices,
    policy_table,
    prob_metrics,
    tune_tau,
    utility,
)
from optiroute.features import Featurizer, engineered
from optiroute.models import make_model

CANDIDATES = [(family, features) for family in FAMILIES for features in ("eng", "eng_text")]   # simplest first
N_BOOT_MODELS = 100
TRAIN_SHARES = [0.25, 0.5, 0.75, 1.0]
COVERAGE_BANDS = [(100, 499), (500, 999), (1000, None)]   # training comparisons of the pair's less-covered model
RECEIPT_CODE = ["common.py", "data.py", "features.py", "models.py", "evaluation.py"]
RECEIPT_FIELDS = ["data_sha256", "split_sha256", "code_sha256", "family", "feature_set", "params", "seed"]
P, G = ["p_a", "p_b", "p_tie"], ["g_a", "g_b", "g_tie"]   # final predictor, global Davidson


def say(text):
    print(f"{time.strftime('%H:%M:%S')}  {text}", flush=True)


# ---------- Shared pieces ----------

def model_names():
    """The supported models. Model number i in every array is model_names()[i]."""
    return json.loads((common.SPLITS / "split_meta.json").read_text())["eligible_models"]


def fit_model(family, params, rows, X, names):
    a, b = (pd.Categorical(rows[c], categories=names).codes.astype(int) for c in ["model_a", "model_b"])
    return make_model(family, params).fit(a, b, rows["y"].to_numpy(dtype=int), X, len(names))


def predict(model, rows, X, names):
    a, b = (pd.Categorical(rows[c], categories=names).codes.astype(int) for c in ["model_a", "model_b"])
    return model.predict_proba(a, b, X)


def no_features(rows):
    return np.zeros((len(rows), 0))


def fit_global(lam_alpha, rows, names):
    """The baseline: one strength per model, whatever the prompt."""
    return fit_model("davidson", {"lam_alpha": lam_alpha, "lam_beta": 0.0}, rows, no_features(rows), names)


def training_counts(train):
    """Comparisons per model, per (model, category) and per sorted pair of names."""
    sides = pd.concat([train[[f"model_{s}", "category"]].set_axis(["model", "category"], axis=1) for s in "ab"])
    pairs = Counter(tuple(sorted(pair)) for pair in zip(train["model_a"], train["model_b"]))
    return sides["model"].value_counts().to_dict(), sides.value_counts().to_dict(), dict(pairs)


def prediction_frame(rows, train, names, alpha, p, g):
    """The table every policy is scored on. Strengths, scores and counts come only from `train`."""
    pred = rows[["id", "group_id", "split", "category", "model_a", "model_b", "y"]].reset_index(drop=True)
    strength = dict(zip(names, alpha))
    simple = category_scores(train).set_index(["category", "model"])["score"]
    counts, _, pairs = training_counts(train)
    for side in "ab":
        name = pred[f"model_{side}"]
        pred[f"alpha_{side}"] = name.map(strength)
        pred[f"simple_{side}"] = simple.reindex(pd.MultiIndex.from_arrays([pred["category"], name])).to_numpy()
        pred[f"n_{side}"] = name.map(counts)
    pred["n_pair"] = [pairs.get(tuple(sorted(pair)), 0) for pair in zip(pred["model_a"], pred["model_b"])]
    pred[P], pred[G] = p, g
    return pred


def summary(p, y):
    """The headline probability metrics, for the benchmark log."""
    metrics = prob_metrics(p, y)
    return {name: metrics[name] for name in ["log_loss", "balanced_accuracy", "ece"]}


def ml_result(pred):
    """The prompt-aware policy's row of the policy table: its score, and its gain over global strength."""
    return policy_table(pred, tau=1.0).set_index("policy").loc["ml"]


def gain_metrics(row):
    return {name: float(row[name]) for name in ["mean_score", "gain", "gain_lo", "gain_hi"]}


# ---------- prepare ----------

def prepare():
    data.download_raw()
    data.prepare()


# ---------- tune ----------

def build_folds(train):
    """Row numbers and feature matrices for each fold. Everything fitted, including the rule for which
    models have enough data, sees only the rows of the other folds."""
    eng, folds = engineered(train["text"]), []
    for k in range(N_FOLDS):
        in_fold = (train["fold"] == k).to_numpy()
        supported = data.eligible_models(train[~in_fold])
        keep = (train["model_a"].isin(supported) & train["model_b"].isin(supported)).to_numpy()
        fit, held = np.flatnonzero(keep & ~in_fold), np.flatnonzero(keep & in_fold)
        fit_text, held_text = train["text"].iloc[fit], train["text"].iloc[held]
        X = {}
        for feature_set in FEATURE_SETS:
            featurizer = Featurizer(feature_set).fit(fit_text, eng[fit])
            X[feature_set] = featurizer.transform(fit_text, eng[fit]), featurizer.transform(held_text, eng[held])
        folds.append({"fit": fit, "held": held, "X": X})
    return folds


def setting_key(family, feature_set, params):
    return json.dumps([family, feature_set, params], sort_keys=True)


def logged_tuning():
    """Cross-validated log loss of every setting already logged for this data, split and source code."""
    log = read_log()
    if log.empty:
        return {}
    current = {**_split_hashes(), "source_sha256": _source_hash(), "stage": "tune"}
    for column, value in current.items():
        log = log[log[column] == value]
    return {setting_key(r.family, r.feature_set, r.params): r.metrics["log_loss"] for r in log.itertuples()}


def tune(only=None):
    """Score every setting in the grids, skipping those already logged.

    Returns the best parameters for each (family, feature set).
    """
    done, results, loaded = logged_tuning(), defaultdict(list), {}

    def score(family, feature_set, params):
        key = setting_key(family, feature_set, params)
        if key not in done:
            if not loaded:   # only needed when there is something left to run
                say("Building the feature matrices of each fold")
                train = data.load_comparisons(("train",))
                loaded["folds"] = build_folds(train)
                loaded["train"] = train.drop(columns="text")   # no longer needed, and large
            done[key] = cross_validate(family, feature_set, params, **loaded)
        results[family, feature_set].append((done[key], params))
        return done[key]

    for family in [only] if only else FAMILIES:
        if family == "davidson":
            alphas = common.GRIDS["davidson_alpha"]
            # Model strengths first, then prompt effects with the strength penalty held fixed
            lam_alpha = min(alphas, key=lambda lam: score(family, "ids", {"lam_alpha": lam, "lam_beta": 0.0}))
            for feature_set in ["eng", "eng_text"]:
                for lam_beta in common.GRIDS["davidson_beta"]:
                    score(family, feature_set, {"lam_alpha": lam_alpha, "lam_beta": lam_beta})
            continue
        for feature_set in FEATURE_SETS:
            for params in common.GRIDS[family]:
                score(family, feature_set, params)
            if family == "forest":   # more trees are tried only on the best setting, to save time
                score(family, feature_set, {**best_params(results[family, feature_set]), "n_estimators": 400})
    build_leaderboard()
    return {key: best_params(runs) for key, runs in results.items()}


def best_params(runs):
    return min(runs, key=lambda run: run[0])[1]


def cross_validate(family, feature_set, params, train, folds):
    """Log loss over the held-out rows of all folds. Adds one line to the benchmark log."""
    start, names, p = time.perf_counter(), model_names(), []
    for fold in folds:
        X_fit, X_held = fold["X"][feature_set]
        model = fit_model(family, params, train.iloc[fold["fit"]], X_fit, names)
        p.append(predict(model, train.iloc[fold["held"]], X_held, names))
    held = np.concatenate([fold["held"] for fold in folds])
    metrics = summary(np.vstack(p), train["y"].iloc[held])
    seconds = round(time.perf_counter() - start, 1)
    log_run(stage="tune", family=family, feature_set=feature_set, params=params, eval_split="train_cv",
            n_rows=len(held), metrics=metrics, seconds=seconds)
    say(f"{family:9} {feature_set:9} log loss {metrics['log_loss']:.4f}  {seconds:6.1f} s  {params}")
    return metrics["log_loss"]


# ---------- select ----------

def choose_candidate(candidates, global_log_loss, groups):
    """The selection rule, fixed before any result was seen.

    `candidates` maps (family, feature set) to its validation "log_loss" and its policy "score" on each row.
    1. Keep candidates that predict at least as well as global Davidson (or all of them, if none do).
    2. Keep those within one standard error of the best policy score.
    3. Take the simplest. CANDIDATES lists them in that order.
    Returns the choice, and whether any candidate passed step 1.
    """
    passed = [c for c in CANDIDATES if candidates[c]["log_loss"] <= global_log_loss]
    pool = passed or CANDIDATES
    best = max(pool, key=lambda c: candidates[c]["score"].mean())

    def close_to_best(c):
        shortfall = candidates[best]["score"] - candidates[c]["score"]
        return shortfall.mean() <= cluster_se(shortfall, groups)

    return next(c for c in pool if close_to_best(c)), bool(passed)


def bootstrap_models(params, train, X, names):
    """The final Davidson model refitted on resampled prompt groups, for the dashboard's ranges."""
    rows_in_group = list(train.groupby("group_id").indices.values())
    train = train[["model_a", "model_b", "y"]]   # copying the text 100 times would be slow
    rng, models = np.random.default_rng(SEED), []
    for _ in range(N_BOOT_MODELS):
        rows = np.concatenate([rows_in_group[g] for g in rng.integers(len(rows_in_group), size=len(rows_in_group))])
        models.append(fit_model("davidson", params, train.iloc[rows], X[rows], names))
    return models


def select():
    best, names = tune(), model_names()   # tune() only runs settings that are not logged yet
    train, val = data.load_comparisons(("train",)), data.load_comparisons(("val",))
    eng_train, eng_val = engineered(train["text"]), engineered(val["text"])

    global_model = fit_global(best["davidson", "ids"]["lam_alpha"], train, names)
    g = predict(global_model, val, no_features(val), names)
    global_temperature = fit_temperature(g, val["y"])
    g = apply_temperature(g, global_temperature)

    candidates, table = {}, []
    for feature_set in FEATURE_SETS:
        featurizer = Featurizer(feature_set).fit(train["text"], eng_train)
        X_train, X_val = featurizer.transform(train["text"], eng_train), featurizer.transform(val["text"], eng_val)
        for family in FAMILIES:
            start, params = time.perf_counter(), best[family, feature_set]
            p = predict(fit_model(family, params, train, X_train, names), val, X_val, names)
            temperature = fit_temperature(p, val["y"])
            pred = prediction_frame(val, train, names, global_model.alpha, apply_temperature(p, temperature), g)
            metrics = {**summary(pred[P].to_numpy(), pred["y"]), **gain_metrics(ml_result(pred))}
            log_run(stage="validation", family=family, feature_set=feature_set, params=params, eval_split="val",
                    n_rows=len(pred), metrics=metrics, seconds=round(time.perf_counter() - start, 1))
            table.append({"family": family, "feature_set": feature_set, "params": json.dumps(params),
                          "temperature": temperature, **metrics})
            candidates[family, feature_set] = {
                "log_loss": metrics["log_loss"], "pred": pred, "temperature": temperature,
                "score": utility(policy_choices(pred, tau=1.0)["ml"], pred["y"])}
            say(f"{family:9} {feature_set:9} validation log loss {metrics['log_loss']:.4f}, "
                f"gain {metrics['gain']:+.4f}")
    common.REPORTS.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(table).to_csv(common.REPORTS / "ablation_validation.csv", index=False)

    global_log_loss = summary(g, val["y"])["log_loss"]
    (family, feature_set), any_passed = choose_candidate(candidates, global_log_loss, val["group_id"])
    say(f"Selected {family} with {feature_set}. Fitting the version to save")
    params, chosen = best[family, feature_set], candidates[family, feature_set]
    featurizer = Featurizer(feature_set).fit(train["text"], eng_train)
    X_train = featurizer.transform(train["text"], eng_train)
    tau = tune_tau(chosen["pred"])
    counts, category_counts, pair_counts = training_counts(train)
    everyone = pd.read_parquet(common.COMPARISONS, columns=["model_a", "model_b"])   # names only, no outcomes

    common.ARTIFACTS.mkdir(parents=True, exist_ok=True)
    chosen["pred"].to_parquet(common.ARTIFACTS / "predictions_val.parquet", index=False)
    joblib.dump({
        "model": fit_model(family, params, train, X_train, names), "featurizer": featurizer,
        "family": family, "feature_set": feature_set, "params": params,
        "temperature": chosen["temperature"], "tau": tau,
        "model_names": names, "excluded_models": sorted(set(everyone.to_numpy().ravel()) - set(names)),
        "alpha": global_model.alpha, "train_counts": counts, "category_counts": category_counts,
        "pair_counts": pair_counts,
        "boot_models": bootstrap_models(params, train, X_train, names) if family == "davidson" else None,
        "global_model": global_model, "global_temperature": global_temperature,
    }, common.ARTIFACTS / "final_model.joblib")
    selection = {**_split_hashes(), "code_sha256": code_hash(), "family": family, "feature_set": feature_set,
                 "params": params, "temperature": chosen["temperature"], "tau": tau, "seed": SEED,
                 "any_candidate_matched_global_log_loss": any_passed}
    (common.ARTIFACTS / "selection.json").write_text(json.dumps(selection, indent=2))
    build_leaderboard()


# ---------- test ----------

def code_hash():
    """Fingerprint of the source files that can change a test result."""
    folder = Path(__file__).parent
    return hashlib.sha256(b"".join((folder / name).read_bytes() for name in RECEIPT_CODE)).hexdigest()


def receipt_hash(selection):
    """Temperature and tau are left out: the main result depends on neither, and they can vary by machine."""
    fixed = {field: selection[field] for field in RECEIPT_FIELDS}
    return hashlib.sha256(json.dumps(fixed, sort_keys=True).encode()).hexdigest()


def claim_test_set(selection, exploratory=None):
    """Record that the test set is being used for this model. Must be called before any metric is computed.

    Returns a note for the log: empty for the first run. Stops if a different model was already tested.
    """
    path, receipt = common.BENCH / "test_receipt.json", receipt_hash(selection)
    if path.exists():
        same = json.loads(path.read_text())["receipt_sha256"] == receipt
        if not same and not exploratory:
            raise SystemExit("The test set has already been used for a different model, data or code, so this run "
                             "would no longer be a fair test.\nTo look anyway, and have it recorded as exploratory: "
                             'uv run optiroute test --exploratory "your reason"')
        if not same:
            return exploratory
    if exploratory:
        raise SystemExit("--exploratory is only for a model that differs from the one already tested. "
                         "Run the test without it.")
    if path.exists():
        log = read_log()
        recorded = len(log) and ((log["stage"] == "test") & ~log["exploratory"].astype(bool)).any()
        return "repeat of the final test" if recorded else "second attempt: the first stopped before recording a result"
    common.BENCH.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"receipt_sha256": receipt, "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
                                **{field: selection[field] for field in RECEIPT_FIELDS}}, indent=2))
    return ""


def test(exploratory=None):
    selection = json.loads((common.ARTIFACTS / "selection.json").read_text())
    final = joblib.load(common.ARTIFACTS / "final_model.joblib")
    current = {**_split_hashes(), "code_sha256": code_hash(),
               **{k: final[k] for k in ["family", "feature_set", "params"]}}
    if any(selection[k] != v for k, v in current.items()):
        raise SystemExit("The data, the code or the saved model changed after the model was selected. "
                         "Run `uv run optiroute select` again first.")
    notes = claim_test_set(selection, exploratory)

    start, names = time.perf_counter(), final["model_names"]
    train, rows = data.load_comparisons(("train",)), data.load_comparisons(("test",))
    X = final["featurizer"].transform(rows["text"], engineered(rows["text"]))
    p = apply_temperature(predict(final["model"], rows, X, names), final["temperature"])
    g = apply_temperature(predict(final["global_model"], rows, no_features(rows), names), final["global_temperature"])
    pred = prediction_frame(rows, train, names, final["alpha"], p, g)
    suffix = f"_exploratory_{receipt_hash(selection)[:8]}" if exploratory else ""
    pred.to_parquet(common.ARTIFACTS / f"predictions_test{suffix}.parquet", index=False)

    policies = policy_table(pred, final["tau"]).set_index("policy")
    runs = {
        "final": (final["family"], final["feature_set"], final["params"], gain_metrics(policies.loc["ml"])),
        "global": ("davidson", "ids", {"lam_alpha": final["global_model"].lam_alpha, "lam_beta": 0.0},
                   {"mean_score": float(policies.loc["global", "mean_score"])}),
        "frequencies": ("outcome frequencies", "none", {}, {}),
    }
    for name, probabilities in test_probabilities(pred, train).items():
        family, feature_set, params, policy = runs[name]
        log_run(stage="test", exploratory=bool(exploratory), family=family, feature_set=feature_set, params=params,
                eval_split="test", n_rows=len(pred), metrics={**summary(probabilities, pred["y"]), **policy},
                seconds=round(time.perf_counter() - start, 1), notes=notes)
    build_leaderboard()
    ml = policies.loc["ml"]
    say(f"Test gain {ml['gain']:+.4f} (95% interval {ml['gain_lo']:+.4f} to {ml['gain_hi']:+.4f})")


def test_probabilities(pred, train):
    """Test-set probabilities of the final predictor and the two baselines."""
    shares = train["y"].value_counts(normalize=True).reindex([0, 1, 2], fill_value=0).to_numpy()
    return {"final": pred[P].to_numpy(), "global": pred[G].to_numpy(), "frequencies": np.tile(shares, (len(pred), 1))}


# ---------- report ----------

def metrics_table(pred, train):
    """Overall and per-class test metrics, one row per predictor (acceptance criterion 9)."""
    rows = []
    for name, p in test_probabilities(pred, train).items():
        metrics = prob_metrics(p, pred["y"])
        per_class = metrics.pop("per_class")
        rows.append({"predictor": name, "n": len(pred), **metrics,
                     **{f"{outcome}_{k}": v for outcome, values in per_class.items() for k, v in values.items()}})
    return pd.DataFrame(rows)


def out_of_fold_frame(final, train):
    """Predictions for every training row from models that never saw its prompt group."""
    names, frames = final["model_names"], []
    for fold in build_folds(train):
        fit, held = train.iloc[fold["fit"]], train.iloc[fold["held"]]
        X_fit, X_held = fold["X"][final["feature_set"]]
        model = fit_model(final["family"], final["params"], fit, X_fit, names)
        base = fit_global(final["global_model"].lam_alpha, fit, names)
        frames.append(prediction_frame(held, fit, names, base.alpha, predict(model, held, X_held, names),
                                       predict(base, held, no_features(held), names)))
    return pd.concat(frames, ignore_index=True)


def learning_curve(final, train, val):
    """Validation result of the same settings trained on part of the training prompt groups."""
    names, rows = final["model_names"], []
    eng_train, eng_val = engineered(train["text"]), engineered(val["text"])
    group = pd.factorize(train["group_id"])[0]
    order = np.random.default_rng(SEED).permutation(group.max() + 1)   # each share contains the smaller ones
    for share in TRAIN_SHARES:
        start = time.perf_counter()
        part = np.flatnonzero(np.isin(group, order[:round(share * len(order))]))
        fit = train.iloc[part]
        featurizer = Featurizer(final["feature_set"]).fit(fit["text"], eng_train[part])
        model = fit_model(final["family"], final["params"], fit, featurizer.transform(fit["text"], eng_train[part]), names)
        base = fit_global(final["global_model"].lam_alpha, fit, names)
        p = predict(model, val, featurizer.transform(val["text"], eng_val), names)
        p = apply_temperature(p, fit_temperature(p, val["y"]))
        pred = prediction_frame(val, fit, names, base.alpha, p, predict(base, val, no_features(val), names))
        metrics = {**summary(p, val["y"]), **gain_metrics(ml_result(pred))}
        setting = f"{share:.0%} of train"
        log_run(stage="robustness", family=final["family"], feature_set=final["feature_set"], params=final["params"],
                eval_split="val", n_rows=len(val), metrics=metrics, notes=setting,
                seconds=round(time.perf_counter() - start, 1))
        rows.append({"check": "learning curve", "setting": setting, "eval_split": "val", "exploratory": False,
                     "n": len(val), **metrics})
    return rows


def coverage_bands(pred, excluded_rows):
    """Test gain by how much training data the pair's less-covered model had."""
    rows = [{"setting": "under 100 (excluded: too little data to support)", "n": excluded_rows}]
    least = pred[["n_a", "n_b"]].min(axis=1)
    for low, high in COVERAGE_BANDS:
        band = pred[(least >= low) & (least <= (high or np.inf))]
        if len(band):
            rows.append({"setting": f"{low} to {high}" if high else f"{low} or more", "n": len(band),
                         **gain_metrics(ml_result(band))})
    return [{"check": "coverage", "eval_split": "test", "exploratory": True, **row} for row in rows]


def tie_scoring(pred):
    """The same policies with a tie worth more or less. Only the mean scores can move."""
    return [{"check": "tie value", "setting": f"tie = {tie}", "eval_split": "test", "exploratory": True, "n": len(pred),
             **gain_metrics(policy_table(pred, 1.0, tie=tie).set_index("policy").loc["ml"])}
            for tie in [0, 0.25, 0.5, 0.75, 1]]


def robustness_table(final, train, val, pred):
    start = time.perf_counter()
    oof = ml_result(out_of_fold_frame(final, train))
    log_run(stage="robustness", family=final["family"], feature_set=final["feature_set"], params=final["params"],
            eval_split="train_cv", n_rows=int(oof["n"]), metrics=gain_metrics(oof), notes="out-of-fold training gain",
            seconds=round(time.perf_counter() - start, 1))
    excluded = json.loads((common.SPLITS / "split_meta.json").read_text())["excluded_rows"]["test"]
    return pd.DataFrame([
        {"check": "out-of-fold training rows", "setting": "all", "eval_split": "train_cv", "exploratory": False,
         "n": int(oof["n"]), **gain_metrics(oof)},
        *learning_curve(final, train, val), *coverage_bands(pred, excluded), *tie_scoring(pred)])


def describe_gain(row, se):
    """One plain sentence about the main result. It follows from the numbers, whichever way they came out."""
    if row["n_switched"] == 0:
        return "The prompt-aware policy never chose a different model from the baseline, so there was no gain to measure."
    if row["gain_lo"] > 0:
        return ("Using the prompt scored higher than always picking the globally stronger of the two models: the 95% interval "
                "excludes zero.")
    if row["gain_hi"] < 0:
        return ("Using the prompt scored lower than always picking the globally stronger of the two models: the 95% interval "
                "excludes zero.")
    return ("A gain was not detected: the 95% interval includes zero. That does not prove there is none. A test of this "
            f"size has an 80% chance of detecting a gain of {2.8 * se * 100:.1f} points, and less for smaller ones.")


def points(x):
    return f"{100 * x:+.2f}"


def markdown_table(table):
    lines = [list(table.columns), ["---"] * len(table.columns), *table.astype(str).to_numpy().tolist()]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


POLICY_NAMES = {"global": "Always the globally stronger model (baseline)", "simple": "Best model for the task category",
                "ml": "Prompt-aware model (main result)", "threshold": "Prompt-aware, only when confident"}
PREDICTOR_NAMES = {"final": "Final predictor", "global": "Global Davidson (model names only)",
                   "frequencies": "Outcome frequencies"}
INK, MUTED, GRID, BLUE, ORANGE = "#191919", "#666666", "#e3e3e3", "#257de0", "#f47230"


def style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def calibration_figure(pred, path):
    """Predicted against observed frequency on test, for the final predictor and global Davidson."""
    fig = Figure(figsize=(10, 4), layout="constrained")
    axes = fig.subplots(1, 3, sharey=True)
    tables = []
    for name, columns, color, marker in [("final", P, BLUE, "o"), ("global", G, ORANGE, "s")]:
        table = calibration_table(pred[columns].to_numpy(), pred["y"])
        tables.append(table.assign(predictor=name))
        for ax, outcome in zip(axes, ["A", "B", "tie"]):
            shown = table[(table["outcome"] == outcome) & (table["n"] >= 30)]
            ax.plot(shown["predicted"], shown["observed"], color=color, marker=marker, markersize=8, linewidth=2,
                    markeredgecolor="white", markeredgewidth=1.5, label=PREDICTOR_NAMES[name])
    for ax, title in zip(axes, ["Model A won", "Model B won", "Tie"]):
        ax.plot([0, 1], [0, 1], color="#999999", linewidth=1, zorder=1)
        ax.set_title(title, color=INK, loc="left", fontsize=11)
        ax.set_xlabel("Predicted probability", color=MUTED)
        style(ax)
    axes[0].set_ylabel("How often it happened", color=MUTED)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="outside lower center", ncols=2, frameon=False)
    fig.suptitle("Points near the grey line mean the predicted probabilities can be trusted (test set)", color=INK,
                 x=0.01, ha="left", fontsize=12)
    fig.savefig(path, dpi=150)
    return pd.concat(tables)


def gain_figure(policies, path):
    """Each policy's test gain over the baseline, with its 95% interval."""
    shown = policies[policies["policy"] != "global"].iloc[::-1]
    fig = Figure(figsize=(8, 2.8), layout="constrained")
    ax = fig.subplots()
    ax.axvline(0, color="#999999", linewidth=1)
    for i, row in enumerate(shown.itertuples()):
        ax.plot([100 * row.gain_lo, 100 * row.gain_hi], [i, i], color=BLUE, linewidth=2)
        ax.plot(100 * row.gain, i, "o", color=BLUE, markersize=9, markeredgecolor="white", markeredgewidth=1.5)
    ax.set_yticks(range(len(shown)), shown["policy"].map(POLICY_NAMES))
    ax.set_ylim(-0.6, len(shown) - 0.4)
    ax.set_xlabel("Points per 100 comparisons, with 95% interval", color=MUTED)
    ax.set_title("Gain over always picking the stronger model (test set)", color=INK, loc="left", fontsize=12)
    style(ax)
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", colors=INK)
    fig.savefig(path, dpi=150)


def results_text(selection, final, metrics, policies, ablation, robustness, se):
    """reports/results.md. Every number and every conclusion comes from the arguments."""
    overall = policies[policies["group"] == "all"].set_index("policy")
    ml = overall.loc["ml"]
    oof = robustness[robustness["check"] == "out-of-fold training rows"].iloc[0]
    policy_rows = pd.DataFrame({
        "Policy": [POLICY_NAMES[p] for p in overall.index],
        "Mean score": overall["mean_score"].map("{:.4f}".format).tolist(),
        "Switched": overall["switch_rate"].map("{:.1%}".format).tolist(),
        "Gain, points (95% interval)": ["-" if p == "global" else
                                        f"{points(r.gain)} ({points(r.gain_lo)} to {points(r.gain_hi)})"
                                        for p, r in overall.iterrows()]})
    metric_rows = pd.DataFrame({
        "Predictor": metrics["predictor"].map(PREDICTOR_NAMES),
        **{title: metrics[c].map("{:.4f}".format)
           for title, c in [("Log loss", "log_loss"), ("Balanced accuracy", "balanced_accuracy"),
                            ("Calibration error", "ece"), ("Tie recall", "tie_recall")]}})
    losses = ablation.pivot(index="family", columns="feature_set", values="log_loss").loc[FAMILIES, FEATURE_SETS]
    losses = losses.map("{:.4f}".format).reset_index().set_axis(
        ["Family", "Model names only", "+ engineered features", "+ engineered and text"], axis=1)
    if final["family"] == "davidson":
        n_models, n_features = final["model"].beta.shape
        size = f" It has {(n_models - 1) * (n_features + 1) + 1:,} free parameters."
    else:
        size = ""
    passed = "" if selection["any_candidate_matched_global_log_loss"] else (
        "\n\nNo prompt-aware candidate matched global Davidson's validation log loss, so all eight stayed in the "
        "comparison.")
    if final["tau"] == 1:
        threshold = "On validation the best choice was never to switch, so the last policy equals the baseline."
    elif final["tau"] == 0:
        threshold = ("On validation the best threshold was 0, so the last policy makes the same choices as the "
                     "prompt-aware model.")
    else:
        threshold = (f"The last policy switches only when the other model's expected preference is ahead by more than "
                     f"{final['tau']:.1%}, a threshold tuned on validation.")

    compatible = (f" The two results are compatible, because the test interval includes {points(oof['gain'])}."
                  if ml["gain_lo"] <= oof["gain"] <= ml["gain_hi"] else "")

    return f"""# Results

Generated by `uv run optiroute report`. Do not edit by hand. The terms are explained at the end.

## Does using the prompt beat always picking the stronger of the two models?

**{describe_gain(ml, se)}**

On {int(ml['n']):,} test comparisons, the prompt-aware policy's gain over the baseline was **{points(ml['gain'])} points per 100
comparisons** (95% interval {points(ml['gain_lo'])} to {points(ml['gain_hi'])}). It chose a different model from the baseline
{ml['switch_rate']:.1%} of the time. A win scores 1 point, a tie 0.5 and a loss 0.

The interval comes from resampling prompt groups. It leaves out the uncertainty from training the model again.

## All four policies on the test set

{markdown_table(policy_rows)}

The gain of the prompt-aware model was fixed in advance as the main result. The other policies are secondary.
{threshold} Breakdowns by task category are in `policy_results.csv`. They are descriptive, because each category is small.

![Gain of each policy](policy_gain.png)

## Predicted probabilities on the test set

{markdown_table(metric_rows)}

Lower log loss is better. Davidson has one tie setting for all prompts, so it rarely predicts a tie outright.
Per-class metrics are in `test_metrics.csv`, and the numbers behind the figure are in `calibration.csv`.
The figure leaves out bins with fewer than 30 comparisons.

![Calibration](calibration.png)

## How the final model was chosen

The final model is **{final['family']}** with the **{final['feature_set']}** features.{size} Validation log loss of each family and feature set:

{markdown_table(losses)}

The rule was fixed in advance: keep candidates that match global Davidson's log loss, keep those within one standard error
of the best policy score, then take the simplest. Validation gains in `ablation_validation.csv` are optimistic, because the same rows chose the
model.{passed}

## Supporting evidence

Within the training data, predicting each prompt with models that never saw its group gave a gain of {points(oof['gain'])} points
({points(oof['gain_lo'])} to {points(oof['gain_hi'])}). This is more precise than the test but slightly optimistic, because the same
folds chose the settings. It does not replace the test result.{compatible}

`robustness.csv` has learning curves, gains by how much training data each pair had, and other values for a tie.
Rows marked `exploratory` use test data and were not planned as confirmatory. Changing what a tie is worth cannot change
the gain, because both policies get the same score on a tied comparison.

## Limits

- The results apply to the model pairs that Chatbot Arena showed to its users. They do not verify a ranking of all the
  models, or show that routing makes people more satisfied.
- Prompts that are near-duplicates were kept in one split, but looser paraphrases can still appear in two.
- Every comparison is used in both orders to train every family except Davidson. For the random forest and boosting, that
  means the minimum leaf size counts each one twice.

## Terms

- **Policy:** a rule for choosing one of the two models in a comparison.
- **Global Davidson:** gives each model one strength score, whatever the prompt, and predicts a win, loss or tie from the
  difference between two scores. The baseline policy picks the model with the higher score.
- **Prompt group:** prompts that are the same or nearly the same.
- **Engineered features (`eng`):** 18 measurements of the prompt, such as its length and whether it mentions code.
  `eng_text` adds a numeric summary of its words.
- **Log loss:** how far the predicted probabilities were from what happened. Lower is better.
- **Balanced accuracy:** the share of A wins, B wins and ties predicted correctly, averaged over the three.
- **Calibration error:** the average gap between predicted and actual frequencies.
- **Tie recall:** the share of real ties that were predicted as ties.
"""


def report():
    selection = json.loads((common.ARTIFACTS / "selection.json").read_text())
    receipt = common.BENCH / "test_receipt.json"
    if not receipt.exists() or not (common.ARTIFACTS / "predictions_test.parquet").exists():
        raise SystemExit("The final test has not been run yet: uv run optiroute test")
    if json.loads(receipt.read_text())["receipt_sha256"] != receipt_hash(selection):
        raise SystemExit("The selected model is not the one the final test scored, so the report would mix two models.")
    if selection["code_sha256"] != code_hash():
        raise SystemExit("The modelling code changed after the final test, so the report would not match that test.")
    final = joblib.load(common.ARTIFACTS / "final_model.joblib")
    pred = pd.read_parquet(common.ARTIFACTS / "predictions_test.parquet")
    train, val = data.load_comparisons(("train",)), data.load_comparisons(("val",))

    metrics, policies = metrics_table(pred, train), policy_table(pred, final["tau"], by="category")
    say("Running the robustness checks")
    robustness = robustness_table(final, train, val, pred)
    choices = policy_choices(pred, final["tau"])
    difference = utility(choices["ml"], pred["y"]) - utility(choices["global"], pred["y"])

    folder = common.REPORTS
    metrics.to_csv(folder / "test_metrics.csv", index=False)
    policies.to_csv(folder / "policy_results.csv", index=False)
    robustness.to_csv(folder / "robustness.csv", index=False)
    calibration_figure(pred, folder / "calibration.png").to_csv(folder / "calibration.csv", index=False)
    gain_figure(policies[policies["group"] == "all"], folder / "policy_gain.png")
    ablation = pd.read_csv(folder / "ablation_validation.csv")
    (folder / "results.md").write_text(results_text(
        selection, final, metrics, policies, ablation, robustness, cluster_se(difference, pred["group_id"])))
    build_leaderboard()
    say(f"Wrote {folder / 'results.md'}")


# ---------- Command line ----------

def main(argv=None):
    parser = argparse.ArgumentParser(prog="optiroute", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    stages = parser.add_subparsers(dest="stage", required=True)
    for name in ["prepare", "select", "report", "all"]:
        stages.add_parser(name)
    stages.add_parser("tune").add_argument("--family", choices=FAMILIES, help="tune only this family")
    stages.add_parser("test").add_argument("--exploratory", metavar="REASON",
                                           help="score a model that differs from the one already tested")
    args = parser.parse_args(argv)

    run = {"prepare": prepare, "tune": lambda: tune(getattr(args, "family", None)), "select": select,
           "test": lambda: test(getattr(args, "exploratory", None)), "report": report}
    for name in list(run) if args.stage == "all" else [args.stage]:
        start = time.perf_counter()
        say(f"--- {name} ---")
        run[name]()
        say(f"{name} finished in {(time.perf_counter() - start) / 60:.1f} minutes")


if __name__ == "__main__":
    main()
