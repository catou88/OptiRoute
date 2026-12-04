import json

import numpy as np
import pandas as pd
import pytest

from optiroute import benchmarks, common
from optiroute import evaluation as ev
from optiroute.common import TIE, A, B


def make_pred(**columns):
    """Small predictions frame. Model A is globally stronger unless a test says otherwise."""
    n = len(next(iter(columns.values())))
    defaults = {"alpha_a": 1.0, "alpha_b": 0.0, "simple_a": 0.6, "simple_b": 0.4,
                "p_a": 0.5, "p_b": 0.3, "y": A, "category": "coding"}
    pred = pd.DataFrame({**{k: [v] * n for k, v in defaults.items()}, **columns})
    pred["p_tie"] = 1 - pred["p_a"] - pred["p_b"]
    if "group_id" not in pred:
        pred["group_id"] = [f"g{i}" for i in range(n)]
    return pred


def random_pred(n=400, seed=0):
    rng = np.random.default_rng(seed)
    p = rng.dirichlet([4, 4, 3], n)
    return make_pred(
        alpha_a=rng.normal(size=n), alpha_b=rng.normal(size=n),
        simple_a=rng.random(n), simple_b=rng.random(n), p_a=p[:, 0], p_b=p[:, 1],
        y=rng.integers(0, 3, n), category=rng.choice(common.CATEGORIES, n),
        group_id=rng.integers(0, n // 2, n).astype(str))


# --- Probabilities ---

def test_temperature_keeps_swap_symmetry_and_improves_log_loss():
    rng = np.random.default_rng(0)
    true = rng.dirichlet([2, 2, 2], 3000)
    y = np.array([rng.choice(3, p=row) for row in true])
    sharp = ev.apply_temperature(true, 0.5)    # overconfident on purpose
    T = ev.fit_temperature(sharp, y)
    assert T == pytest.approx(2.0, abs=0.25)   # undoes the sharpening
    calibrated = ev.apply_temperature(sharp, T)
    assert np.allclose(calibrated.sum(axis=1), 1)
    assert np.allclose(calibrated[:, [1, 0, 2]], ev.apply_temperature(sharp[:, [1, 0, 2]], T))
    assert ev.prob_metrics(calibrated, y)["log_loss"] < ev.prob_metrics(sharp, y)["log_loss"]


def test_prob_metrics_by_hand():
    p = np.array([[0.8, 0.1, 0.1], [0.2, 0.7, 0.1], [0.6, 0.2, 0.2]])
    m = ev.prob_metrics(p, np.array([A, B, B]))
    assert m["log_loss"] == pytest.approx(-np.log([0.8, 0.7, 0.2]).mean())
    assert m["balanced_accuracy"] == pytest.approx((1 + 0.5) / 2)    # ties never occur, so they do not count
    assert m["per_class"]["B"]["recall"] == 0.5


def test_calibration_table_counts_every_row_once_per_outcome():
    pred = random_pred()
    table = ev.calibration_table(pred[["p_a", "p_b", "p_tie"]].to_numpy(), pred["y"])
    assert (table.groupby("outcome")["n"].sum() == len(pred)).all()


# --- Policies ---

def test_utility_by_hand():
    y = [A, B, TIE]
    assert ev.utility([A, A, A], y).tolist() == [1, 0, 0.5]
    assert ev.utility([B, B, B], y).tolist() == [0, 1, 0.5]
    assert ev.utility([A, A, A], y, tie=0.25).tolist() == [1, 0, 0.25]


def test_category_scores_by_hand():
    train = pd.DataFrame({"model_a": ["x", "x"], "model_b": ["z", "z"],
                          "category": ["math", "coding"], "y": [A, TIE]})
    scores = ev.category_scores(train).set_index(["category", "model"])["score"]
    assert len(scores) == 2 * len(common.CATEGORIES)
    assert scores["math", "x"] == pytest.approx((1 + 20 * 0.75) / 21)
    assert scores["other", "x"] == pytest.approx(0.75)    # never seen there, so the overall score


def test_ml_tie_goes_to_the_global_choice():
    pred = make_pred(alpha_a=[1.0, 0.0], alpha_b=[0.0, 1.0], p_a=[0.4, 0.4], p_b=[0.4, 0.4])
    assert ev.policy_choices(pred, 0.0)["ml"].tolist() == [A, B]
    noisy = pred.assign(p_a=0.1 + 0.2, p_b=0.3)    # equal apart from floating-point noise
    assert ev.policy_choices(noisy, 0.0)["ml"].tolist() == [A, B]


def test_simple_rule_tie_goes_to_the_higher_alpha():
    pred = make_pred(alpha_a=[1.0, 0.0], alpha_b=[0.0, 1.0], simple_a=[0.5, 0.5], simple_b=[0.5, 0.5])
    assert ev.policy_choices(pred, 0.0)["simple"].tolist() == [A, B]


def test_threshold_switches_only_above_tau():
    pred = make_pred(p_a=[0.45, 0.40], p_b=[0.55, 0.55])    # B leads by 0.10 and 0.15; A is global
    assert ev.policy_choices(pred, 0.1)["threshold"].tolist() == [A, B]


def test_tau_one_is_the_global_policy_and_tau_zero_is_the_ml_policy():
    pred = random_pred()
    pred.loc[0, ["alpha_a", "alpha_b", "p_a", "p_b"]] = [1.0, 0.0, 0.0, 1.0]    # the largest possible lead
    never, always = ev.policy_choices(pred, 1.0), ev.policy_choices(pred, 0.0)
    assert never["threshold"].equals(never["global"])
    assert always["threshold"].equals(always["ml"])


def test_tune_tau_prefers_the_larger_tau_on_ties():
    # B leads by 0.04. Switching wins the row, so every tau below 0.04 scores the same.
    assert ev.tune_tau(make_pred(p_a=[0.40], p_b=[0.44], y=[B])) == 0.03
    # Switching changes nothing on a tied row, so every tau scores the same.
    assert ev.tune_tau(make_pred(p_a=[0.40], p_b=[0.44], y=[TIE])) == 1.0


def test_missing_scores_are_refused():
    with pytest.raises(ValueError):
        ev.policy_choices(make_pred(simple_a=[np.nan]), 0.1)


def test_policy_table_by_hand():
    # The ML policy switches to B on rows 0 and 1, winning the first and losing the second.
    pred = make_pred(p_a=[0.3, 0.3, 0.6, 0.6], p_b=[0.6, 0.6, 0.3, 0.3], y=[B, A, A, TIE])
    row = ev.policy_table(pred, 1.0).set_index("policy").loc["ml"]
    assert (row["n"], row["n_switched"], row["switch_rate"]) == (4, 2, 0.5)
    assert (row["mean_score"], row["gain"]) == (0.625, 0.0)
    assert (row["switched_score"], row["switched_baseline_score"]) == (0.5, 0.5)


def test_policy_table_by_category_and_on_small_subsets():
    pred = random_pred()
    table = ev.policy_table(pred, 0.05, by="category")
    assert len(table) == 4 * (1 + pred["category"].nunique())
    alone = ev.policy_table(pred[pred["category"] == "math"], 0.05).drop(columns="group")
    in_table = table[table["group"] == "math"].drop(columns="group")
    pd.testing.assert_frame_equal(alone.reset_index(drop=True), in_table.reset_index(drop=True))

    one_row = ev.policy_table(pred.iloc[[5]], 0.05, by="category")
    assert one_row["gain_lo"].isna().all()    # no interval from a single prompt
    assert ev.policy_table(pred.iloc[:0], 0.05)["n"].eq(0).all()


def test_tie_value_never_changes_the_gain():
    pred = random_pred()
    assert np.allclose(ev.policy_table(pred, 0.05, tie=0)["gain"], ev.policy_table(pred, 0.05, tie=1)["gain"])


# --- Uncertainty ---

def test_bootstrap_resamples_groups_not_rows():
    rng = np.random.default_rng(1)
    d = rng.choice([-1.0, 0.0, 1.0], 100)
    groups = np.arange(100)
    once = ev.cluster_bootstrap(d, groups)
    # Copying every row 10 times inside its group adds no information, so the interval must not shrink.
    copied = ev.cluster_bootstrap(np.repeat(d, 10), np.repeat(groups, 10))
    assert copied == pytest.approx(once)
    assert ev.cluster_se(np.repeat(d, 10), np.repeat(groups, 10)) == pytest.approx(ev.cluster_se(d, groups))


def test_bootstrap_matches_plain_resampling():
    rng = np.random.default_rng(2)
    groups = rng.integers(0, 80, 300)    # groups of different sizes
    d = rng.choice([-1.0, 0.0, 1.0], 300)
    members = [d[groups == g] for g in np.unique(groups)]
    plain = [np.concatenate([members[i] for i in rng.integers(0, len(members), len(members))]).mean()
             for _ in range(5000)]
    fast = ev.cluster_bootstrap(d, groups)
    assert [fast["lo"], fast["hi"]] == pytest.approx(np.quantile(plain, [0.025, 0.975]), abs=0.01)
    assert fast["hi"] - fast["lo"] == pytest.approx(2 * 1.96 * ev.cluster_se(d, groups), rel=0.1)


# --- Benchmark log ---

@pytest.fixture
def bench(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "BENCH", tmp_path / "benchmarks")
    monkeypatch.setattr(common, "SPLITS", tmp_path)
    (tmp_path / "split_meta.json").write_text(json.dumps({"raw_sha256": "raw", "split_sha256": "split"}))
    return tmp_path / "benchmarks"


def log(stage, log_loss, **extra):
    record = {"family": "davidson", "feature_set": "eng", "metrics": {"log_loss": log_loss}} | extra
    benchmarks.log_run(stage=stage, **record)


def sections(bench):
    benchmarks.build_leaderboard()
    parts = (bench / "leaderboard.md").read_text().split("\n## ")[1:]
    return {part.splitlines()[0]: part for part in parts}


def test_log_run_appends_and_fills_in_the_hashes(bench):
    log("validation", np.float32(1.5), n_rows=np.int64(7))
    first = (bench / "runs.jsonl").read_text()
    log("validation", 1.25)
    assert (bench / "runs.jsonl").read_text().startswith(first)
    runs = benchmarks.read_log()
    assert len(runs) == runs["run_id"].nunique() == 2
    assert runs.loc[0, ["data_sha256", "split_sha256", "seed", "n_rows"]].tolist() == ["raw", "split", 242, 7]
    assert runs["source_sha256"].str.len().eq(64).all()
    with pytest.raises(ValueError):
        log("tset", 1.0)


def test_leaderboard_separates_exploratory_runs(bench):
    log("test", 1.1111)
    log("test", 1.2222, exploratory=True, notes="tried | again")    # same configuration as the real test
    out = sections(bench)
    assert "1.1111" in out["Final test"] and "1.2222" not in out["Final test"]
    assert "1.2222" in out["Exploratory"] and "1.1111" not in out["Exploratory"]
    assert "tried \\| again" in out["Exploratory"]


def test_leaderboard_keeps_the_latest_run_on_the_current_split(bench):
    log("validation", 1.1111)
    log("validation", 1.2222)    # rerun of the same configuration
    (bench.parent / "split_meta.json").write_text(json.dumps({"raw_sha256": "raw", "split_sha256": "new"}))
    log("validation", 1.3333, family="forest")
    assert "1.2222" not in sections(bench)["Validation"]    # made on the old split
    (bench.parent / "split_meta.json").write_text(json.dumps({"raw_sha256": "raw", "split_sha256": "split"}))
    out = sections(bench)["Validation"]
    assert "1.2222" in out and "1.1111" not in out and "1.3333" not in out


def test_leaderboard_shows_the_best_setting_and_sorts_by_log_loss(bench):
    log("tune", 1.3333, params={"C": 1})
    log("tune", 1.2222, params={"C": 2})
    log("tune", 1.1111, family="forest")
    out = sections(bench)["Cross-validation"]
    assert "1.3333" not in out
    assert out.index("1.1111") < out.index("1.2222")


def test_learning_curve_runs_are_all_kept(bench):
    log("robustness", 1.1111, notes="25% of train")
    log("robustness", 1.2222, notes="50% of train")
    out = sections(bench)["Exploratory"]
    assert "1.1111" in out and "1.2222" in out


def test_a_repeat_test_run_does_not_replace_the_first(bench):
    log("test", 1.1111)
    log("test", 1.2222)
    out = sections(bench)["Final test"]
    assert "1.1111" in out and "1.2222" not in out
    assert len(benchmarks.read_log()) == 2    # both stay in the log


def test_a_nan_log_loss_never_ranks_first(bench):
    log("tune", float("nan"), params={"C": 1})
    log("tune", 1.1111, params={"C": 2})
    assert "1.1111" in sections(bench)["Cross-validation"]


def test_a_cut_off_line_does_not_lose_other_runs(bench):
    log("validation", 1.1111)
    with open(bench / "runs.jsonl", "a") as f:
        f.write('{"run_id": "abc", "sta')
    log("validation", 1.2222)
    with pytest.warns(UserWarning, match="line 2"):
        assert len(benchmarks.read_log()) == 2
