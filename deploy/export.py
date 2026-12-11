"""Copy the files the dashboard needs into deploy/, so the Dockerfile can include them.

Rerun after `uv run optiroute all`, then commit the changes:  uv run python deploy/export.py
"""
import shutil
from pathlib import Path

import pandas as pd

from optiroute import common

OUT = Path(__file__).parent
COLUMNS = ["model_a", "model_b", "y", "category", "split", "group_id", "eligible"]    # leaves out people's prompts

for name in ["final_model.joblib", "predictions_val.parquet", "predictions_test.parquet"]:
    shutil.copy(common.ARTIFACTS / name, OUT / name)
votes = pd.read_parquet(common.COMPARISONS, columns=COLUMNS)
votes.to_parquet(OUT / "comparisons.parquet", index=False)    # every split: the method section counts votes and prompt groups in each
