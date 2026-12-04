"""The selection rule, the one-time test guard, and every stage run once on a small invented data set."""
import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from optiroute import benchmarks, common, data, pipeline
from optiroute.common import FAMILIES, FEATURE_SETS
from optiroute.router import Router

MODELS = ["ant", "bee", "cat", "dog", "eel", "fox", "gnu"]
GRIDS = {
    "davidson_alpha": [1e-5, 1e-3],
    "davidson_beta": [0.01],
    "logistic": [{"C": 0.1}],
    "boosting": [{"learning_rate": 0.1, "max_iter": 5, "max_leaf_nodes": 5, "min_samples_leaf": 50}],
    "forest": [{"n_estimators": 5, "max_depth": 4, "min_samples_leaf": 20}],
}


# --- Selection rule ---

def make_candidates(**changes):
    """Eight equal candidates on 1,000 rows, each row its own prompt group. `changes` overrides some of them."""
    score = np.tile([0.0, 1.0], 500)
    candidates = {c: {"log_loss": 1.0, "score": score} for c in pipeline.CANDIDATES}
    for name, change in changes.items():
        family, feature_set = name.split("__")
        candidates[family, feature_set] = {**candidates[family, feature_set], **change}
    return candidates, np.arange(1000)


BETTER = np.r_[np.ones(200), np.tile([0.0, 1.0], 400)]   # 0.1 above the others, far more than one standard error


def test_equal_candidates_give_the_simplest():
    candidates, groups = make_candidates()
    assert pipeline.choose_candidate(candidates, 1.0, groups) == (("davidson", "eng"), True)


def test_a_clearly_better_policy_score_wins():
    candidates, groups = make_candidates(boosting__eng_text={"score": BETTER})
    assert pipeline.choose_candidate(candidates, 1.0, groups)[0] == ("boosting", "eng_text")


def test_a_better_policy_score_within_one_standard_error_loses_to_a_simpler_model():
    slightly = np.tile([0.0, 1.0], 500)
    slightly[[0, 1]] = [1.0, 1.0]   # one more win in 1,000: the difference is exactly one standard error
    candidates, groups = make_candidates(forest__eng={"score": slightly})
    assert pipeline.choose_candidate(candidates, 1.0, groups)[0] == ("davidson", "eng")


def test_candidates_worse_than_global_davidson_are_dropped():
    candidates, groups = make_candidates(logistic__eng={"log_loss": 1.01, "score": BETTER})
    assert pipeline.choose_candidate(candidates, 1.0, groups) == (("davidson", "eng"), True)


def test_if_no_candidate_matches_global_davidson_all_are_kept_and_it_is_reported():
    candidates, groups = make_candidates(logistic__eng={"score": BETTER})
    assert pipeline.choose_candidate(candidates, 0.9, groups) == (("logistic", "eng"), False)


# --- The written conclusion ---

@pytest.mark.parametrize("lo, hi, expected", [
    (0.001, 0.02, "scored higher"), (-0.02, -0.001, "scored lower"), (-0.01, 0.02, "A gain was not detected")])
def test_the_conclusion_follows_the_interval(lo, hi, expected):
    row = pd.Series({"n_switched": 10, "gain_lo": lo, "gain_hi": hi})
    assert expected in pipeline.describe_gain(row, se=0.0025)


def test_the_conclusion_when_the_policy_never_switches():
    row = pd.Series({"n_switched": 0, "gain_lo": 0.0, "gain_hi": 0.0})
    assert "never chose a different model" in pipeline.describe_gain(row, se=0.0)


# --- The one-time test guard ---

SELECTION = {"data_sha256": "d", "split_sha256": "s", "code_sha256": "c", "family": "davidson", "feature_set": "eng",
             "params": {"lam_alpha": 1e-5, "lam_beta": 0.01}, "seed": 242, "temperature": 1.0, "tau": 0.05}
OTHER = {**SELECTION, "feature_set": "eng_text"}


@pytest.fixture
def bench(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "BENCH", tmp_path)
    return tmp_path


def test_the_first_run_writes_a_receipt_and_an_identical_run_is_a_repeat(bench):
    assert pipeline.claim_test_set(SELECTION) == ""
    receipt = (bench / "test_receipt.json").read_text()
    recalibrated = {**SELECTION, "temperature": 1.1, "tau": 0.1}   # not part of the receipt
    assert "second attempt" in pipeline.claim_test_set(recalibrated)   # nothing was recorded, so not a repeat
    (bench / "runs.jsonl").write_text(json.dumps({"stage": "test", "exploratory": False}) + "\n")
    assert "repeat" in pipeline.claim_test_set(recalibrated)
    assert (bench / "test_receipt.json").read_text() == receipt


def test_a_different_model_is_refused_unless_exploratory(bench):
    pipeline.claim_test_set(SELECTION)
    receipt = (bench / "test_receipt.json").read_text()
    with pytest.raises(SystemExit, match="already been used"):
        pipeline.claim_test_set(OTHER)
    assert pipeline.claim_test_set(OTHER, "curious about text") == "curious about text"
    assert (bench / "test_receipt.json").read_text() == receipt   # the original receipt stays


def test_exploratory_cannot_be_used_before_the_final_test(bench):
    with pytest.raises(SystemExit, match="only for a model that differs"):
        pipeline.claim_test_set(SELECTION, "a first look")
    assert not (bench / "test_receipt.json").exists()


# --- Every stage ---

def write_raw_csv(path):
    rng = np.random.default_rng(0)
    n = 4000
    words = ["".join(w) for w in rng.choice(list("abcdefghijklmnopqrstuvwxyz"), (600, 6))]
    starts = ["write a poem about", "solve the equation", "python function for", "what is", "translate", "hello"]
    prompts = [" ".join([starts[k], *rng.choice(words, 12)]) for k in rng.integers(0, len(starts), n)]
    a = rng.integers(0, len(MODELS), n)
    b = (a + rng.integers(1, len(MODELS), n)) % len(MODELS)
    edge = (b - a) * 0.4 + rng.logistic(size=n)
    winner = np.select([edge > 0.5, edge < -0.5], [0, 1], 2)
    pd.DataFrame({
        "id": np.arange(n), "model_a": np.array(MODELS)[a], "model_b": np.array(MODELS)[b],
        "prompt": [json.dumps([p]) for p in prompts], "response_a": "unused", "response_b": "unused",
        **{column: (winner == k).astype(int) for k, column in enumerate(data.WINNERS)},
    }).to_csv(path, index=False)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    """Run `optiroute all` once in a temporary folder. The later tests look at what it left there."""
    folder = tmp_path_factory.mktemp("project")
    with pytest.MonkeyPatch.context() as patch:
        for name in ["ARTIFACTS", "REPORTS", "BENCH", "SPLITS"]:
            patch.setattr(common, name, folder / name.lower())
        patch.setattr(common, "RAW_CSV", folder / "train.csv")
        patch.setattr(common, "COMPARISONS", folder / "comparisons.parquet")
        patch.setattr(common, "GRIDS", GRIDS)
        patch.setattr(pipeline, "N_BOOT_MODELS", 3)
        patch.setattr(data, "RAW_SHA256", write_raw_csv(folder / "train.csv"))
        pipeline.main(["all"])
        yield folder


def test_every_output_exists(finished):
    for name in ["ablation_validation.csv", "test_metrics.csv", "policy_results.csv", "robustness.csv", "results.md",
                 "calibration.png", "calibration.csv", "policy_gain.png", "audit.json", "split_quality.csv"]:
        assert (finished / "reports" / name).exists(), name
    for name in ["final_model.joblib", "selection.json", "predictions_val.parquet", "predictions_test.parquet"]:
        assert (finished / "artifacts" / name).exists(), name
    for name in ["runs.jsonl", "leaderboard.md", "test_receipt.json"]:
        assert (finished / "bench" / name).exists(), name


def test_the_tables_cover_the_acceptance_criteria(finished):
    log = benchmarks.read_log()
    assert set(log[log.stage == "tune"].family) == set(FAMILIES)                          # 6
    ablation = pd.read_csv(finished / "reports/ablation_validation.csv")
    assert set(zip(ablation.family, ablation.feature_set)) == {(f, s) for f in FAMILIES for s in FEATURE_SETS}   # 8
    metrics = pd.read_csv(finished / "reports/test_metrics.csv")
    assert list(metrics.predictor) == ["final", "global", "frequencies"]                  # 9
    policies = pd.read_csv(finished / "reports/policy_results.csv")
    assert set(policies.policy) == {"global", "simple", "ml", "threshold"}                # 10
    assert {"all", "coding", "writing"} <= set(policies.group)
    assert {"gain_lo", "gain_hi"} <= set(policies.columns)                                # 11
    robustness = pd.read_csv(finished / "reports/robustness.csv")
    assert (robustness.exploratory == (robustness.eval_split == "test")).all()            # 12
    assert len(log[log.notes.str.endswith("of train")]) == len(pipeline.TRAIN_SHARES)


def test_tie_value_never_changes_the_gain(finished):
    ties = pd.read_csv(finished / "reports/robustness.csv").query("check == 'tie value'")
    assert len(ties) == 5 and np.allclose(ties.gain, ties.gain.iloc[0])


def test_the_dashboard_router_can_use_the_saved_model(finished):
    router = Router.load(finished / "artifacts/final_model.joblib")
    pairs = router.saved["pair_counts"]
    assert pairs
    assert all(pair == tuple(sorted(pair)) for pair in pairs)
    assert {name for pair in pairs for name in pair} <= set(router.model_names) | set(router.excluded_models)
    estimate = router.pair("Write a poem about rain", *max(pairs, key=pairs.get))
    assert estimate["p_a"] + estimate["p_b"] + estimate["p_tie"] == pytest.approx(1)
    assert estimate["n_pair"] == max(pairs.values())
    assert set(router.rank("Write a poem about rain")["model"]) == set(MODELS)


def test_tuning_again_repeats_nothing(finished):
    before = len(benchmarks.read_log())
    best = pipeline.tune()
    assert len(best) == len(FAMILIES) * len(FEATURE_SETS)
    assert len(benchmarks.read_log()) == before


def test_an_interrupted_run_continues_where_it_stopped(finished, tmp_path, monkeypatch):
    lines = (finished / "bench/runs.jsonl").read_text().splitlines()
    tuning = [line for line in lines if json.loads(line)["stage"] == "tune"]
    monkeypatch.setattr(common, "BENCH", tmp_path)
    (tmp_path / "runs.jsonl").write_text("\n".join(tuning[:-1]) + "\n")
    pipeline.tune()
    redone = [json.loads(line) for line in (tmp_path / "runs.jsonl").read_text().splitlines()]
    assert len(redone) == len(tuning)
    assert redone[-1]["metrics"] == pytest.approx(json.loads(tuning[-1])["metrics"])


def test_testing_again_is_a_repeat_and_a_changed_model_is_exploratory(finished):
    pipeline.test()
    log = benchmarks.read_log()
    assert (log[log.stage == "test"].notes == "repeat of the final test").sum() == 3

    # Pretend a different model had been tested first
    receipt = finished / "bench/test_receipt.json"
    original = receipt.read_text()
    receipt.write_text(json.dumps({**json.loads(original), "receipt_sha256": "something else"}))
    try:
        with pytest.raises(SystemExit, match="already been used"):
            pipeline.test()
        with pytest.raises(SystemExit, match="would mix two models"):
            pipeline.report()
        official = (finished / "artifacts/predictions_test.parquet").stat().st_mtime_ns
        pipeline.test(exploratory="checking the override")
        assert (finished / "artifacts/predictions_test.parquet").stat().st_mtime_ns == official
        assert len(list((finished / "artifacts").glob("predictions_test_exploratory_*.parquet"))) == 1
        extra = benchmarks.read_log().query("notes == 'checking the override'")
        assert len(extra) == 3 and extra.exploratory.all()
    finally:
        receipt.write_text(original)
