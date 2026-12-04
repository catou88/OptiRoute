"""Models for P(A wins), P(B wins), P(tie). All share fit(a, b, y, X, n_models) and predict_proba(a, b, X).

`a` and `b` are model indices, and `X` holds prompt features (it may have zero columns).
Swapping A and B always swaps the first two probabilities.
"""
import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix
from scipy.special import log_softmax
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression

from optiroute.common import SEED, TIE, A, B

SWAP = np.array([B, A, TIE])   # relabels outcomes, or reorders probability columns, after an A/B swap


def signed_ids(a, b, n_models):
    """Sparse (n, n_models) matrix with +1 for model A and -1 for model B."""
    rows, ones = np.arange(len(a)), np.ones(len(a))
    return csr_matrix((np.r_[ones, -ones], (np.r_[rows, rows], np.r_[a, b])), shape=(len(a), n_models))


def davidson_log_probs(d, gamma):
    """Log probabilities from the strength difference d = s_A - s_B and the tie parameter."""
    return log_softmax(np.column_stack([d / 2, -d / 2, np.full(len(d), gamma)]), axis=1)


def davidson_loss(theta, D, y, X, lam_alpha, lam_beta):
    """Penalized mean negative log-likelihood and its gradient. theta = [alpha, gamma, beta]."""
    n, M = D.shape
    alpha, gamma, beta = theta[:M], theta[M], theta[M + 1:].reshape(M, X.shape[1])
    logp = davidson_log_probs(D @ alpha + ((D @ beta) * X).sum(axis=1), gamma)
    loss = -logp[np.arange(n), y].mean() + lam_alpha * (alpha**2).sum() + lam_beta * (beta**2).sum()

    P = np.exp(logp)
    grad_d = 0.5 * (P[:, A] - P[:, B] - (y == A) + (y == B)) / n
    grad_gamma = (P[:, TIE] - (y == TIE)).mean()
    grad_alpha = D.T @ grad_d + 2 * lam_alpha * alpha
    grad_beta = D.T @ (X * grad_d[:, None]) + 2 * lam_beta * beta
    return loss, np.r_[grad_alpha, grad_gamma, grad_beta.ravel()]


class Davidson:
    """Bradley-Terry with ties. The strength of model m on prompt x is alpha[m] + beta[m] @ x."""

    def __init__(self, lam_alpha, lam_beta):
        self.lam_alpha, self.lam_beta = lam_alpha, lam_beta

    def fit(self, a, b, y, X, n_models):
        X = np.asarray(X, dtype=np.float64)
        start = np.zeros(n_models + 1 + n_models * X.shape[1])
        theta = minimize(
            davidson_loss, start, args=(signed_ids(a, b, n_models), y, X, self.lam_alpha, self.lam_beta),
            jac=True, method="L-BFGS-B", options={"maxiter": 500, "ftol": 1e-10, "gtol": 1e-6},
        ).x
        self.alpha, self.gamma = theta[:n_models], theta[n_models]
        self.beta = theta[n_models + 1:].reshape(n_models, X.shape[1])
        return self

    def predict_proba(self, a, b, X):
        d = self.alpha[a] - self.alpha[b] + ((self.beta[a] - self.beta[b]) * X).sum(axis=1)
        return np.exp(davidson_log_probs(d, self.gamma))


def logistic_design(a, b, X, n_models):
    """Sparse columns: one-hot A, one-hot B, X, then 0.1 * (one-hot A - one-hot B) times each X column."""
    n, p = X.shape
    a, b = np.asarray(a, dtype=np.int32)[:, None], np.asarray(b, dtype=np.int32)[:, None]
    features = np.arange(p, dtype=np.int32)
    inter = 2 * n_models + p   # first interaction column
    cols = np.hstack([a, n_models + b, np.tile(2 * n_models + features, (n, 1)),
                      inter + a * p + features, inter + b * p + features])
    X = X.astype(np.float32)
    values = np.hstack([np.ones((n, 2), dtype=np.float32), X, 0.1 * X, -0.1 * X])
    row_starts = np.arange(n + 1) * cols.shape[1]
    return csr_matrix((values.ravel(), cols.ravel(), row_starts), shape=(n, inter + n_models * p))


class SwapClassifier:
    """A scikit-learn classifier trained on both orderings of every pair and averaged over both."""

    def __init__(self, family, params):
        self.family, self.params = family, params

    def _estimator(self):
        if self.family == "logistic":
            return LogisticRegression(max_iter=300, tol=1e-3, **self.params)
        if self.family == "boosting":
            return HistGradientBoostingClassifier(categorical_features=[0, 1], l2_regularization=1.0,
                                                  early_stopping=False, random_state=SEED, **self.params)
        return RandomForestClassifier(n_jobs=4, random_state=SEED, **self.params)

    def _design(self, a, b, X):
        if self.family == "logistic":
            return logistic_design(a, b, X, self.n_models)
        if self.family == "boosting":
            return np.column_stack([a, b, X]).astype(np.float32)
        return np.hstack([signed_ids(a, b, self.n_models).toarray(), X]).astype(np.float32)

    def fit(self, a, b, y, X, n_models):
        self.n_models = n_models
        both = self._design(np.r_[a, b], np.r_[b, a], np.vstack([X, X]))
        weight = np.full(2 * len(y), 0.5)
        self.estimator = self._estimator().fit(both, np.r_[y, SWAP[y]], sample_weight=weight)
        if self.family == "forest":
            self.estimator.n_jobs = 1   # threads add up trees in random order, which changes the last digits
        return self

    def predict_proba(self, a, b, X):
        forward = self.estimator.predict_proba(self._design(a, b, X))
        backward = self.estimator.predict_proba(self._design(b, a, X))
        return (forward + backward[:, SWAP]) / 2


def make_model(family, params):
    return Davidson(**params) if family == "davidson" else SwapClassifier(family, params)
