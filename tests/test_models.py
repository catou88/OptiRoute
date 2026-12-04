import joblib
import numpy as np
import pytest
from scipy.optimize import check_grad

from optiroute.common import FAMILIES, TIE, A, B
from optiroute.features import Featurizer, engineered
from optiroute.models import Davidson, davidson_loss, make_model, signed_ids

M = 5
PARAMS = {
    "davidson": {"lam_alpha": 1e-4, "lam_beta": 1e-3},
    "logistic": {"C": 1.0},
    "boosting": {"learning_rate": 0.3, "max_iter": 10, "min_samples_leaf": 20},
    "forest": {"n_estimators": 20, "min_samples_leaf": 10},
}


def make_data(p, n=2000):
    """Lower-numbered models are stronger. With prompt features, X[:, 0] > 0 reverses that order."""
    rng = np.random.default_rng(0)
    a = rng.integers(M, size=n)
    b = (a + rng.integers(1, M, size=n)) % M
    X = rng.normal(size=(n, p)).astype(np.float32)
    d = (b - a) * (np.where(X[:, 0] > 0, -1.0, 1.0) if p else 1.0)
    prob = np.column_stack([np.exp(d / 2), np.exp(-d / 2), np.full(n, 0.7)])
    y = (rng.random((n, 1)) > np.cumsum(prob / prob.sum(1, keepdims=True), axis=1)).sum(1)
    return a, b, y, X


@pytest.fixture(scope="module", params=[(f, p) for f in FAMILIES for p in (0, 3)], ids=lambda q: f"{q[0]}-{q[1]}")
def fitted(request):
    family, p = request.param
    data = make_data(p)
    return family, data, make_model(family, PARAMS[family]).fit(*data, M)


def test_probabilities_are_valid_and_swap_consistent(fitted):
    _, (a, b, _, X), model = fitted
    P = model.predict_proba(a, b, X)
    assert P.shape == (len(a), 3) and (P >= 0).all()
    np.testing.assert_allclose(P.sum(1), 1, atol=1e-6)
    np.testing.assert_allclose(P[:, [1, 0, 2]], model.predict_proba(b, a, X), atol=1e-12)


def test_learns_who_wins_and_how_the_prompt_changes_it(fitted):
    _, (*_, X), model = fitted
    x = np.zeros((2, X.shape[1]), dtype=np.float32)
    if X.shape[1]:
        x[:, 0] = [-1.5, 1.5]
    P = model.predict_proba(np.array([0, 0]), np.array([4, 4]), x)
    assert P[0, A] > P[0, B]
    if X.shape[1]:
        assert P[1, A] < P[1, B]


def test_refit_and_reload_give_identical_predictions(fitted, tmp_path):
    family, data, model = fitted
    joblib.dump(model, tmp_path / "m.joblib")
    prompt = np.repeat(data[3][:1], M - 1, axis=0)           # one prompt, model 0 against the others
    pair = np.zeros(M - 1, dtype=int), np.arange(1, M)
    expected = model.predict_proba(*pair, prompt)
    np.testing.assert_array_equal(joblib.load(tmp_path / "m.joblib").predict_proba(*pair, prompt), expected)
    refit = make_model(family, PARAMS[family]).fit(*data, M)
    np.testing.assert_array_equal(refit.predict_proba(*pair, prompt), expected)


def test_davidson_gradient():
    a, b, y, X = make_data(p=3, n=60)
    args = (signed_ids(a, b, M), y, X.astype(float), 0.01, 0.1)
    theta = np.random.default_rng(1).normal(size=M + 1 + 3 * M)
    assert check_grad(lambda t: davidson_loss(t, *args)[0], lambda t: davidson_loss(t, *args)[1], theta) < 1e-5


def davidson_with(alpha, gamma=0.0):
    model = Davidson(0, 0)
    model.alpha, model.beta, model.gamma = np.array(alpha, dtype=float), np.zeros((len(alpha), 0)), gamma
    return model


def test_davidson_depends_only_on_strength_differences():
    a, b, X = np.arange(4), np.full(4, 4), np.zeros((4, 0))
    P = davidson_with([-1, 0, 1, 2, 0]).predict_proba(a, b, X)
    assert (np.diff(P[:, A]) > 0).all() and (np.diff(P[:, B]) < 0).all()      # monotone in s_A
    np.testing.assert_allclose(davidson_with([6, 7, 8, 9, 7]).predict_proba(a, b, X), P)


def test_davidson_is_finite_at_extreme_strengths():
    a, b, X = np.array([0, 1]), np.array([1, 0]), np.zeros((2, 0))
    P = davidson_with([1e5, -1e5]).predict_proba(a, b, X)
    np.testing.assert_allclose(P, [[1, 0, 0], [0, 1, 0]], atol=1e-12)
    theta = np.array([1e5, -1e5, 0.0])
    loss, grad = davidson_loss(theta, signed_ids(a, b, 2), np.array([B, TIE]), X, 0, 0)
    assert np.isfinite(loss) and np.isfinite(grad).all()


def test_engineered_handles_odd_text():
    texts = ["", "   ", "x" * 1_000_000, "今天天气怎么样？", "😀", "\ud800", "Write a poem"]
    E = engineered(texts)
    assert E.shape == (len(texts), 18) and np.isfinite(E).all()
    assert engineered([]).shape == (0, 18)
    np.testing.assert_array_equal(engineered("Write a poem"), E[-1:])         # one prompt as a plain string


def test_engineered_values():
    row = engineered(["Fix this python code?\n1. A1"])[0]
    np.testing.assert_allclose(row[:4], [np.log1p(27), np.log1p(6), np.log1p(2), 27 / 6], rtol=1e-6)
    assert row[4:10].tolist() == [0, 1, 0, 0, 1, 1]          # fence, coding, math, writing, list, question mark
    np.testing.assert_allclose(row[10:13], [2 / 27, 0, 2 / 27], rtol=1e-6)    # digits, non-ASCII, uppercase
    assert row[13:].tolist() == [1, 0, 0, 0, 0]              # category: coding


def test_featurizer_ignores_rows_it_was_not_fitted_on():
    rng = np.random.default_rng(0)
    words = [f"word{i}" for i in range(80)]
    train = [" ".join(rng.choice(words, 20)) for _ in range(100)]
    new = [train[0] + " unseen"] + ["UNSEEN 12345?\n" * 50] * 20
    for feature_set, width in [("ids", 0), ("eng", 18), ("eng_text", 68)]:
        f = Featurizer(feature_set).fit(train, engineered(train))
        before = f.transform(train, engineered(train))
        together = f.transform(new, engineered(new))
        assert before.shape == (100, width) and together.dtype == np.float32
        np.testing.assert_allclose(f.transform(new[:1], engineered(new[:1])), together[:1], atol=1e-5)
        np.testing.assert_array_equal(f.transform(train, engineered(train)), before)
    assert "unseen" not in f.tfidf.vocabulary_
