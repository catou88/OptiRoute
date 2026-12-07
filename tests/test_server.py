"""The website's API, run on the same small fake artifacts as the dashboard tests."""
import importlib.util

import pytest
from starlette.testclient import TestClient
from test_dashboard import MODELS, folder, make_artifacts  # noqa: F401  (folder is a fixture)

from optiroute.common import ROOT


def start():
    """A fresh copy of the server, so nothing is remembered between tests."""
    spec = importlib.util.spec_from_file_location("server", ROOT / "app/server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    return server, TestClient(server.app)


@pytest.fixture
def client(folder):  # noqa: F811
    make_artifacts(folder)
    return start()[1]


def post(client, name, **body):
    response = client.post(f"/api/{name}", json=body)
    return response.status_code, response.json()


def test_page_and_setup(client):
    page = client.get("/")
    assert "OptiRoute" in page.text and page.headers["cache-control"] == "no-cache"
    setup = client.get("/api/setup").json()
    assert setup["models"] == MODELS and setup["excluded"] == ["tiny-model"] and setup["splits"] == ["val", "test"]


def test_rank_pairs_match_the_pairwise_estimates(client):
    status, result = post(client, "rank", prompt="Write a poem", models=["fox", "ant", "cat"])
    assert status == 200 and result["order"] == ["ant", "cat", "fox"]
    expected = []
    for a, b in [("ant", "cat"), ("ant", "fox"), ("cat", "fox")]:
        pair = post(client, "compare", prompt="Write a poem", a=a, b=b)[1]
        expected.append(pair["p_a"] + pair["p_tie"] / 2)
    assert result["pairs"] == pytest.approx(expected, abs=0.001)
    assert result["n_changed"] == sum(p < 0.5 for p in expected)


def test_compare_counts_votes_from_either_side(client):
    votes = post(client, "compare", prompt="Hi", a="ant", b="fox")[1]["votes"]
    swapped = post(client, "compare", prompt="Hi", a="fox", b="ant")[1]["votes"]
    assert votes["a"] + votes["b"] + votes["tie"] > 0
    assert (votes["a"], votes["b"], votes["tie"]) == (swapped["b"], swapped["a"], swapped["tie"])


@pytest.mark.parametrize("name, body, message", [
    ("rank", {"prompt": "Hi", "models": ["ant", "tiny-model"]}, "tiny-model is not supported"),
    ("compare", {"prompt": "Hi", "a": "ant", "b": "tiny-model"}, "tiny-model is not supported"),
    ("compare", {"prompt": "Hi", "a": "ant", "b": "ant"}, "two different models"),
    ("sensitivity", {"split": "val", "tie": 0.5, "tau": 0, "models": ["ant"]}, "Include more models"),
])
def test_problems_are_explained(client, name, body, message):
    status, result = post(client, name, **body)
    assert status == 400 and message in result["error"]


@pytest.mark.parametrize("name, body", [
    ("results", '{"split": "train"}'), ("results", "[]"), ("results", "{"), ("rank", '{"prompt": 5}'), ("rank", '{"words": "Hi"}'),
])
def test_bad_requests_are_refused(client, name, body):
    assert client.post(f"/api/{name}", content=body).status_code == 400


@pytest.mark.parametrize("tie", ["NaN", "1e999", "-1"])
def test_impossible_tie_values_are_refused(client, tie):
    response = client.post("/api/sensitivity", content=f'{{"split": "val", "tau": 0, "tie": {tie}}}')
    assert response.status_code == 400 and "between 0 and 1" in response.json()["error"]


def test_tie_value_moves_scores_but_not_the_gain(client):
    ties = post(client, "sensitivity", split="val", tie=0.5, tau=0.0)[1]["ties"]
    assert ties[0]["router"] < ties[-1]["router"]
    assert [t["router"] - t["baseline"] for t in ties] == pytest.approx([ties[0]["router"] - ties[0]["baseline"]] * 5)


def test_results_and_analytics(client):
    result = post(client, "results", split="test")[1]
    assert result["policies"][0]["policy"] == "global" and len(result["calibration"]) > 0
    analytics = client.get("/api/analytics").json()
    assert sum(t["n"] for t in analytics["tasks"]) == client.get("/api/setup").json()["n_votes"]


def test_works_before_the_final_test_has_run(folder):  # noqa: F811
    make_artifacts(folder, test_split=False)
    assert start()[1].get("/api/setup").json()["splits"] == ["val"]


def test_missing_results_show_the_command(folder):  # noqa: F811
    response = start()[1].get("/api/setup")
    assert response.status_code == 503 and "uv run optiroute all" in response.json()["error"]


@pytest.mark.parametrize("lo, hi, finding", [(0.001, 0.01, "scored higher"), (-0.01, -0.001, "scored lower"),
                                             (-0.001, 0.01, "No difference detected")])
def test_finding_follows_the_interval(lo, hi, finding):
    assert finding in start()[0].finding((lo + hi) / 2, lo, hi)


def test_evaluation_numbers_agree_with_each_other(client):
    e = client.get("/api/evaluation").json()
    assert e["split"] == "test" and sum(s["n"] for s in e["sizes"]) > 0
    fit = {f["name"]: f for f in e["fit"]}
    assert fit["guess"]["log_loss"] == pytest.approx(1.0986, abs=1e-4)
    assert fit["guess"]["decided_accuracy"] is None and 0 <= fit["ml"]["macro_f1"] <= 1
    s = e["switched"]
    assert s["wins"] + s["ties"] + s["losses"] == s["n"]
    g = e["gain"]
    assert g["lo90"] <= g["mean"] <= g["hi90"] and e["mde"] == pytest.approx(2.8016 * g["se"], rel=1e-3)
    assert [c["power"] for c in e["power_curve"]] == sorted(c["power"] for c in e["power_curve"])
    assert [m["p"] for m in e["equivalence"]] == sorted((m["p"] for m in e["equivalence"]), reverse=True)
