"""Append-only log of every benchmark run, and the leaderboard built from it."""
import hashlib
import json
import math
import uuid
import warnings
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from optiroute import common

# Leaderboard section for each stage: title and the line that explains it.
SECTIONS = {
    "tune": ("Cross-validation", "Best setting per model family and feature set, scored inside the training data."),
    "validation": ("Validation", "Used to choose the final model and its threshold, so gains here are optimistic."),
    "test": ("Final test", "The one planned evaluation on held-out test data. These are the results to report."),
    "robustness": ("Exploratory", "Robustness checks and extra test runs. Useful context, not the main result."),
}
INTRO = """# Leaderboard

Log loss measures the predicted probabilities, and lower is better. Gain is the mean score minus the score from
always picking the globally stronger of the two models. If its interval includes zero, no difference was detected.
This file is generated from `runs.jsonl`; do not edit it."""
COLUMNS = ["Family", "Features", "Settings", "Data", "Rows", "Log loss", "Balanced accuracy", "Mean score",
           "Gain (95% interval)", "Notes"]


def _split_hashes():
    meta = json.loads((common.SPLITS / "split_meta.json").read_text())
    return {"data_sha256": meta["raw_sha256"], "split_sha256": meta["split_sha256"]}


def _source_hash():
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()


def log_run(**record):
    """Add one line to runs.jsonl. Existing lines are never changed."""
    if record.get("stage") not in SECTIONS:
        raise ValueError(f"stage must be one of {list(SECTIONS)}, got {record.get('stage')!r}")
    entry = {
        "run_id": uuid.uuid4().hex[:12], "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "stage": None, "exploratory": False, "family": None, "feature_set": None, "params": {},
        "seed": common.SEED, "eval_split": None, "n_rows": None, "metrics": {}, "seconds": None, "notes": "",
        **record, **_split_hashes(), "source_sha256": _source_hash(),
    }
    line = json.dumps(entry, default=lambda value: value.tolist())    # numpy values
    common.BENCH.mkdir(parents=True, exist_ok=True)
    path = common.BENCH / "runs.jsonl"
    cut_off = path.exists() and path.stat().st_size and not path.read_bytes().endswith(b"\n")
    with open(path, "a") as f:    # a run killed mid-write must not damage this record too
        f.write("\n" * bool(cut_off) + line + "\n")


def _read_records():
    path = common.BENCH / "runs.jsonl"
    records = []
    for number, line in enumerate(path.read_text().splitlines() if path.exists() else [], start=1):
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            warnings.warn(f"{path.name} line {number} was cut off and is skipped", stacklevel=2)
    return records


def read_log():
    """One row per run. `params` and `metrics` hold dicts."""
    return pd.DataFrame(_read_records())


def _log_loss(run):
    value = run["metrics"].get("log_loss", math.inf)
    return math.inf if math.isnan(value) else value    # a failed run must not rank first


def _table(runs):
    """Markdown table, best log loss first."""
    if not runs:
        return "No runs yet."
    lines = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    for run in sorted(runs, key=_log_loss):
        m = run["metrics"]
        gain = f"{m['gain']:+.4f}" if "gain" in m else "-"
        if "gain_lo" in m and "gain_hi" in m:
            gain += f" ({m['gain_lo']:+.4f} to {m['gain_hi']:+.4f})"
        numbers = [f"{m[k]:.4f}" if k in m else "-" for k in ("log_loss", "balanced_accuracy", "mean_score")]
        settings = ", ".join(f"{k}={v}" for k, v in run["params"].items()) or "-"
        cells = [run["family"], run["feature_set"], settings, run["eval_split"], run["n_rows"],
                 *numbers, gain, run["notes"]]
        # A line break or "|" inside a note would break the table
        cells = [" ".join(str("-" if c is None else c).split()).replace("|", "\\|") for c in cells]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def build_leaderboard():
    """Write leaderboard.md from the runs made on the current data and split."""
    current = _split_hashes()
    latest = {}    # a later run of the same configuration replaces the earlier one
    for run in _read_records():
        if any(run[k] != v for k, v in current.items()):
            continue
        section = "robustness" if run["exploratory"] else run["stage"]
        key = [section, run["stage"], run["family"], run["feature_set"], run["params"], run["seed"]]
        if section == "validation":    # one row per candidate, even if tuning later chose other settings
            key[4] = None
        if section == "robustness":    # these often share a configuration and differ only here
            key += [run["eval_split"], run["notes"]]
        key = json.dumps(key, sort_keys=True)
        if section == "test" and key in latest:    # a repeat never replaces the one planned test run
            continue
        latest[key] = (section, run)

    runs = {name: [run for section, run in latest.values() if section == name] for name in SECTIONS}
    best = {}    # one cross-validation row per family and feature set
    for run in sorted(runs["tune"], key=_log_loss):
        best.setdefault((run["family"], run["feature_set"]), run)
    runs["tune"] = list(best.values())

    parts = [INTRO]
    for name, (title, explanation) in SECTIONS.items():
        parts += [f"## {title}", explanation, _table(runs[name])]
    (common.BENCH / "leaderboard.md").write_text("\n\n".join(parts) + "\n")
