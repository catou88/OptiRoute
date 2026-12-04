"""The saved predictor, wrapped for the dashboard.

Everything here is a model estimate for a new prompt, not recorded evidence.
"""
import joblib
import numpy as np
import pandas as pd

from .common import MIN_OPPONENTS, MIN_ROWS, task_category
from .evaluation import apply_temperature
from .features import engineered

THIN_CATEGORY = 30   # fewer training comparisons than this in a task type gets a warning


class UnsupportedModelError(ValueError):
    """Raised when a model has too little training data to be scored."""


class Router:
    def __init__(self, saved: dict):
        self.saved = saved
        self.family = saved["family"]
        self.tau = saved["tau"]
        self.model_names = list(saved["model_names"])
        self.excluded_models = list(saved["excluded_models"])
        self._index = {name: i for i, name in enumerate(self.model_names)}

    @classmethod
    def load(cls, path) -> "Router":
        return cls(joblib.load(path))

    def check_supported(self, models) -> None:
        for name in models:
            if name in self._index:
                continue
            if name in self.excluded_models:
                raise UnsupportedModelError(
                    f"{name} is not supported: the training data has too few comparisons for it "
                    f"(at least {MIN_ROWS} comparisons against {MIN_OPPONENTS} other models are needed).")
            raise UnsupportedModelError(f"{name} is not supported: it is not in the training data.")

    def strongest(self, models=None) -> str:
        """The global-strength choice: the best model on average, ignoring the prompt."""
        models = self.model_names if models is None else models
        self.check_supported(models)
        return max(models, key=lambda name: self.saved["alpha"][self._index[name]])

    def pair(self, prompt: str, model_a: str, model_b: str) -> dict:
        """Outcome probabilities for one pair. `interval` is the 90% range of p_a + p_tie/2."""
        self.check_supported([model_a, model_b])
        if model_a == model_b:
            raise ValueError("Choose two different models.")
        a, b = np.array([self._index[model_a]]), np.array([self._index[model_b]])
        x = self._features(prompt)
        p_a, p_b, p_tie = self._predict(self.saved["model"], a, b, x)[0]

        interval = None
        if self.saved["boot_models"]:
            draws = [self._predict(m, a, b, x)[0] for m in self.saved["boot_models"]]
            lo, hi = np.percentile([p[0] + 0.5 * p[2] for p in draws], [5, 95])
            interval = (float(lo), float(hi))
        return {"p_a": float(p_a), "p_b": float(p_b), "p_tie": float(p_tie), "interval": interval,
                "n_pair": int(self.saved["pair_counts"].get(tuple(sorted((model_a, model_b))), 0))}

    def rank(self, prompt: str, models=None) -> pd.DataFrame:
        """Average expected preference of each model against the others in `models` (default: all)."""
        models = self.model_names if models is None else list(dict.fromkeys(models))
        self.check_supported(models)
        if len(models) < 2:
            raise ValueError("Choose at least two models to rank.")

        # Predictions are the same when A and B are swapped, so each pair is scored once.
        first, second = np.triu_indices(len(models), k=1)
        index = np.array([self._index[name] for name in models])
        p = self._predict(self.saved["model"], index[first], index[second], self._features(prompt))
        preference = p[:, 0] + 0.5 * p[:, 2]
        total = (np.bincount(first, preference, len(models))
                 + np.bincount(second, 1 - preference, len(models)))

        category = task_category(prompt)
        ranking = pd.DataFrame({
            "model": models,
            "score": total / (len(models) - 1),
            "n_train": [self.saved["train_counts"].get(m, 0) for m in models],
            "n_category": [self.saved["category_counts"].get((m, category), 0) for m in models],
        })
        ranking["warning"] = np.where(ranking["n_category"] < THIN_CATEGORY, "Few examples", "")
        return ranking.sort_values("score", ascending=False, ignore_index=True)

    def _features(self, prompt: str) -> np.ndarray:
        return self.saved["featurizer"].transform([prompt], engineered([prompt]))

    def _predict(self, model, a, b, x) -> np.ndarray:
        p = model.predict_proba(a, b, np.repeat(x, len(a), axis=0))
        return apply_temperature(p, self.saved["temperature"])
