"""Shared constants. Other modules import these and never redefine them."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW_CSV = ROOT / "data/raw/train.csv"
COMPARISONS = ROOT / "data/processed/comparisons.parquet"
SPLITS = ROOT / "data/splits"
ARTIFACTS, REPORTS, BENCH = ROOT / "artifacts", ROOT / "reports", ROOT / "benchmarks"

HF_REVISION = "18c298340948c0e7f7727399fd459cca6ce0ca6f"
RAW_SHA256 = "0692154aaf20fc6649090c3f49b6b5dd1e693a765ecb5f0856ae0da5946f5be2"
SEED, N_FOLDS = 242, 3
A, B, TIE = 0, 1, 2          # label codes AND column order of every probability array
MIN_ROWS, MIN_OPPONENTS = 100, 5

FEATURE_SETS = ["ids", "eng", "eng_text"]
FAMILIES = ["davidson", "logistic", "boosting", "forest"]   # most to least interpretable

GRIDS = {
    # lam_alpha is tuned on "ids", then held fixed while lam_beta is tuned
    "davidson_alpha": [1e-6, 1e-5, 1e-4, 1e-3],
    "davidson_beta": [0.001, 0.003, 0.01, 0.03, 0.1, 0.3],
    "logistic": [{"C": c} for c in (0.01, 0.1, 1.0, 10.0)],
    "boosting": [
        {"learning_rate": 0.03, "max_iter": 200, "max_leaf_nodes": 15, "min_samples_leaf": 200},
        {"learning_rate": 0.05, "max_iter": 200, "max_leaf_nodes": 15, "min_samples_leaf": 50},
        {"learning_rate": 0.03, "max_iter": 200, "max_depth": 3, "min_samples_leaf": 200},
        {"learning_rate": 0.05, "max_iter": 100, "max_depth": 4, "min_samples_leaf": 100},
    ],
    "forest": [{"n_estimators": 200, "max_depth": d, "min_samples_leaf": m}
               for d in (8, 16, None) for m in (5, 20)],
}
TAU_GRID = [0.0, 0.01, 0.02, 0.03, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 1.0]  # 1.0 = never switch

_PATTERNS = [(n, re.compile(p, re.IGNORECASE)) for n, p in [
    ("coding", r"```|\b(python|javascript|java|c\+\+|sql|html|css|code|function|script|regex|api|bash|compile|algorithm|program)\b"),
    ("math", r"\b(solve|equation|integral|derivative|probability|calculate|matrix|theorem|prove|how many|sum of)\b|\\frac|\\int|\d\s*[\+\*/=^]\s*\d"),
    ("writing", r"\b(write|rewrite|essay|story|poem|email|letter|paragraph|lyrics|article|haiku|joke|blog|novel|script)\b"),
    ("analysis", r"\b(summari[sz]e|translate|extract|classify|compare|analy[sz]e|list|table|json)\b"),
    ("question", r"^\s*(what|who|when|where|why|how|which|is|are|can|does|do)\b"),
]]
CATEGORIES = [n for n, _ in _PATTERNS] + ["other"]


def task_category(text: str) -> str:
    """First matching category; the order above is the tie-break."""
    return next((n for n, p in _PATTERNS if p.search(text[:4000])), "other")
