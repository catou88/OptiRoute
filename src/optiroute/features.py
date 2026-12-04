"""Prompt features. `engineered` needs no fitting; `Featurizer` is fitted on training rows only."""
import re

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import StandardScaler

from optiroute.common import _PATTERNS, CATEGORIES, SEED, task_category

MAX_CHARS = 4000   # some prompts are very long; everything except the length features reads this much
_PATTERN = dict(_PATTERNS)
_LIST_ITEM = re.compile(r"^\s*([-*]|\d+\.)\s", re.MULTILINE)


def _row(text):
    head = text[:MAX_CHARS]
    n_words, n_head, category = len(text.split()), max(len(head), 1), task_category(text)
    return [
        np.log1p(len(text)), np.log1p(n_words), np.log1p(text.count("\n") + 1),
        min(len(text) / max(n_words, 1), 30),                    # mean word length
        "```" in head,
        *(bool(_PATTERN[c].search(head)) for c in ("coding", "math", "writing")),
        bool(_LIST_ITEM.search(head)),
        "?" in head,
        sum(map(str.isdigit, head)) / n_head,
        sum(not ch.isascii() for ch in head) / n_head,
        sum(map(str.isupper, head)) / n_head,
        *(category == c for c in CATEGORIES[:-1]),               # "other" is the reference
    ]


def engineered(texts):
    """(n, 18) unscaled features from a list of prompts, or from one prompt string."""
    texts = [texts] if isinstance(texts, str) else texts
    return np.array([_row(t) for t in texts], dtype=np.float32).reshape(-1, 18)


class Featurizer:
    """Turns prompts into the X matrix of one feature set: "ids" (no columns), "eng" or "eng_text"."""

    def __init__(self, feature_set):
        self.feature_set = feature_set

    def fit(self, texts, eng):
        self.scaler = StandardScaler().fit(eng)
        if self.feature_set == "eng_text":
            self.tfidf = TfidfVectorizer(min_df=5, max_features=50_000, sublinear_tf=True, dtype=np.float32)
            self.svd = TruncatedSVD(50, random_state=SEED)
            Z = self.svd.fit_transform(self.tfidf.fit_transform(t[:MAX_CHARS] for t in texts))
            # One constant for the whole block, so strong components keep their larger scale.
            self.text_scale = 3 / np.sqrt((Z**2).sum(axis=1).mean())
        return self

    def transform(self, texts, eng):
        if self.feature_set == "ids":
            return np.zeros((len(eng), 0), dtype=np.float32)
        X = self.scaler.transform(eng)
        if self.feature_set == "eng_text":
            Z = self.svd.transform(self.tfidf.transform(t[:MAX_CHARS] for t in texts))
            X = np.hstack([X, Z * self.text_scale])
        return X.astype(np.float32)
