"""The router and every dashboard tab, run on small fake artifacts in a temporary folder."""
import importlib.util

import joblib
import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from optiroute import common
from optiroute.common import ROOT, task_category
from optiroute.evaluation import category_scores
from optiroute.features import Featurizer, engineered
from optiroute.models import Davidson
from optiroute.router import Router, UnsupportedModelError

APP = ROOT / "app/dashboard.py"
MODELS = ["ant", "bee", "cat", "dog", "eel", "fox"]
PROMPTS = ["Write a python function", "Solve the equation x + 2", "Write a poem about rain",
           "Summarize this article", "What is the capital of Peru?", "Hello there"]


def make_artifacts(folder, test_split=True, boot=True):
    """Write everything the dashboard reads, in the layout of plan section 1.3."""
    rng = np.random.default_rng(0)
    n = 3000
    df = pd.DataFrame({"text": [f"{PROMPTS[i]} {j}" for j, i in enumerate(rng.integers(0, len(PROMPTS), n))]})
    a, shift = rng.integers(0, len(MODELS), n), rng.integers(1, len(MODELS), n)
    b = (a + shift) % len(MODELS)
    strength = np.linspace(1, -1, len(MODELS))
    edge = strength[a] - strength[b] + rng.logistic(size=n)
    df["id"], df["group_id"] = np.arange(n), [f"g{i}" for i in range(n)]
    df["model_a"], df["model_b"] = np.array(MODELS)[a], np.array(MODELS)[b]
    df["y"] = np.select([edge > 0.5, edge < -0.5], [0, 1], 2)
    df["category"] = df["text"].map(task_category)
    df["split"] = np.select([np.arange(n) < 2000, np.arange(n) < 2500], ["train", "val"], "test")
    df["fold"], df["eligible"] = -1, True
    df.to_parquet(folder / "comparisons.parquet")

    train = (df["split"] == "train").to_numpy()
    y, eng = df["y"].to_numpy(), engineered(df["text"])
    featurizer = Featurizer("eng").fit(df["text"][train], eng[train])
    X, ids = featurizer.transform(df["text"], eng), np.zeros((n, 0))

    def fit(features, rows):
        return Davidson(1e-4, 0.01).fit(a[rows], b[rows], y[rows], features[rows], len(MODELS))

    model, global_model = fit(X, np.flatnonzero(train)), fit(ids, np.flatnonzero(train))
    both = pd.concat([df[train][["model_a", "category"]].set_axis(["model", "category"], axis=1),
                      df[train][["model_b", "category"]].set_axis(["model", "category"], axis=1)])
    pairs = pd.Series([tuple(sorted(p)) for p in zip(df["model_a"][train], df["model_b"][train])]).value_counts()
    counts = both["model"].value_counts()
    joblib.dump({
        "model": model, "featurizer": featurizer, "family": "davidson", "feature_set": "eng", "params": {},
        "temperature": 1.0, "tau": 0.05, "model_names": MODELS, "excluded_models": ["tiny-model"],
        "alpha": global_model.alpha, "train_counts": counts.to_dict(),
        "category_counts": both.value_counts().to_dict(), "pair_counts": pairs.to_dict(),
        "boot_models": [fit(X, rng.choice(2000, 2000)) for _ in range(5)] if boot else None,
        "global_model": global_model, "global_temperature": 1.0,
    }, folder / "final_model.joblib")

    df[["p_a", "p_b", "p_tie"]] = model.predict_proba(a, b, X)
    df[["g_a", "g_b", "g_tie"]] = global_model.predict_proba(a, b, ids)
    df["alpha_a"], df["alpha_b"] = global_model.alpha[a], global_model.alpha[b]
    simple = category_scores(df[train]).set_index(["category", "model"])["score"]
    for side in "ab":
        df[f"simple_{side}"] = simple.loc[list(zip(df["category"], df[f"model_{side}"]))].to_numpy()
        df[f"n_{side}"] = df[f"model_{side}"].map(counts)
    df["n_pair"] = [pairs.get(tuple(sorted(p)), 0) for p in zip(df["model_a"], df["model_b"])]
    for split in ["val", "test"] if test_split else ["val"]:
        df[df["split"] == split].drop(columns=["text", "fold", "eligible"]).to_parquet(
            folder / f"predictions_{split}.parquet")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for name in ["ARTIFACTS", "REPORTS", "BENCH", "SPLITS"]:
        monkeypatch.setattr(common, name, tmp_path)
    monkeypatch.setattr(common, "COMPARISONS", tmp_path / "comparisons.parquet")
    return tmp_path


@pytest.fixture
def router(folder):
    make_artifacts(folder)
    return Router.load(folder / "final_model.joblib")


@pytest.fixture
def app(folder):
    make_artifacts(folder)
    return run_app()


def run_app():
    app = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not app.exception
    return app


def text_of(elements):
    return " ".join(str(e.value) for e in elements)


# --- Router ---

def test_pair_probabilities_and_interval(router):
    result = router.pair("Write a poem", "ant", "fox")
    assert result["p_a"] + result["p_b"] + result["p_tie"] == pytest.approx(1)
    lo, hi = result["interval"]
    assert 0 < lo <= hi < 1
    swapped = router.pair("Write a poem", "fox", "ant")
    assert swapped["p_b"] == pytest.approx(result["p_a"])
    assert swapped["n_pair"] == result["n_pair"] > 0


def test_interval_is_none_without_resampled_models(folder):
    make_artifacts(folder, boot=False)
    assert Router.load(folder / "final_model.joblib").pair("Hi", "ant", "fox")["interval"] is None


def test_rank_matches_the_pairwise_estimates(router):
    ranking = router.rank("Write a poem", ["ant", "cat", "fox"]).set_index("model")
    expected = np.mean([p["p_a"] + 0.5 * p["p_tie"] for p in
                        (router.pair("Write a poem", "cat", other) for other in ["ant", "fox"])])
    assert ranking.loc["cat", "score"] == pytest.approx(expected)
    assert list(router.rank("Write a poem").columns) == ["model", "score", "n_train", "n_category", "warning"]


@pytest.mark.parametrize("name", ["tiny-model", "never-heard-of-it"])
def test_unsupported_models_are_refused(router, name):
    with pytest.raises(UnsupportedModelError, match=name):
        router.pair("Hi", "ant", name)
    with pytest.raises(UnsupportedModelError, match=name):
        router.rank("Hi", ["ant", "bee", name])


# --- Dashboard ---

def test_all_tabs_render(app):
    assert [t.label for t in app.tabs] == ["Recommendation", "Compare two", "Routing analytics", "Sensitivity"]
    for tab in app.tabs:
        headings = [h.value for h in tab.subheader]
        assert "Historical evidence" in headings
    for tab in app.tabs[:2]:
        assert "Model estimate (hypothetical)" in [h.value for h in tab.subheader]


def test_recommendation_refuses_unsupported_model(app):
    app.multiselect(key="rank_pool").set_value(["ant", "tiny-model"]).run()
    tab = app.tabs[0]
    assert "tiny-model is not supported" in text_of(tab.error)
    assert not tab.dataframe


def test_compare_refuses_unsupported_model(app):
    app.selectbox(key="model_b").set_value("tiny-model").run()
    tab = app.tabs[1]
    assert "tiny-model is not supported" in text_of(tab.error)
    assert not tab.metric


def test_sensitivity_refuses_unsupported_model(app):
    app.multiselect(key="sens_pool").set_value(["ant", "tiny-model"]).run()
    tab = app.tabs[3]
    assert "tiny-model is not supported" in text_of(tab.error)
    assert not tab.metric


def test_tie_value_moves_scores_but_not_the_gain(app):
    table = app.tabs[3].dataframe[0].value
    assert table["router"].is_monotonic_increasing and table["router"].nunique() > 1
    assert table["gain"].to_numpy() == pytest.approx(table["gain"].iloc[0])


def test_sensitivity_recomputes(app):
    before = [m.value for m in app.tabs[3].metric]
    app.select_slider(key="tau").set_value(1.0).run()
    assert app.tabs[3].metric[3].value == "0.0%"   # never switches
    app.multiselect(key="sens_pool").set_value(["ant", "bee", "cat"]).run()
    assert app.tabs[3].metric[0].value != before[0]


def test_test_data_is_labeled_exploratory_in_sensitivity(app):
    assert app.radio(key="sens_split").value == "val"
    assert "Exploratory" not in text_of(app.tabs[3].warning)
    app.radio(key="sens_split").set_value("test").run()
    assert "Exploratory" in text_of(app.tabs[3].warning)


def test_works_before_the_final_test_has_run(folder):
    make_artifacts(folder, test_split=False)
    app = run_app()
    assert "final test has not been run" in text_of(app.tabs[2].caption)


def test_missing_artifacts_show_the_command(folder):
    app = run_app()
    assert app.code[0].value == "uv run optiroute all"
    assert not app.tabs


@pytest.mark.parametrize("lo, hi, finding", [(0.001, 0.01, "scored higher"), (-0.01, -0.001, "scored lower"),
                                             (-0.001, 0.01, "No difference detected")])
def test_finding_follows_the_interval(lo, hi, finding):
    spec = importlib.util.spec_from_file_location("dashboard", APP)
    dashboard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dashboard)
    assert finding in dashboard.describe_gain((lo + hi) / 2, lo, hi)
