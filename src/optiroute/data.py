"""Load the raw Arena comparisons, group near-duplicate prompts, split, and audit."""
import hashlib
import json
import re
import unicodedata
import urllib.request

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from sklearn.feature_extraction.text import TfidfVectorizer

from . import common
from .common import (
    HF_REVISION,
    MIN_OPPONENTS,
    MIN_ROWS,
    N_FOLDS,
    RAW_SHA256,
    SEED,
    task_category,
)

URL = f"https://huggingface.co/datasets/lmarena-ai/arena-human-preference-55k/resolve/{HF_REVISION}/train.csv"
WINNERS = ["winner_model_a", "winner_model_b", "winner_tie"]
MIN_CATEGORY_ROWS = 500   # a category slice smaller than this cannot show a gain of a few thousandths


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def download_raw():
    """Fetch the pinned train.csv. Downloads to a temporary name; renames only if the hash matches."""
    path = common.RAW_CSV
    if path.exists():
        if _sha256(path) != RAW_SHA256:
            raise RuntimeError(f"{path} does not match RAW_SHA256; delete it and rerun")
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with urllib.request.urlopen(URL, timeout=60) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    if _sha256(tmp) != RAW_SHA256:
        tmp.unlink()
        raise RuntimeError("downloaded file does not match RAW_SHA256")
    tmp.rename(path)
    return path


def load_raw():
    """All rows, without the response columns. `text` is the first turn of the prompt."""
    cols = ["id", "model_a", "model_b", "prompt"] + WINNERS
    df = pd.read_csv(common.RAW_CSV, usecols=cols)
    turns = df.pop("prompt").map(json.loads)
    df["n_turns"] = turns.map(len)
    df["text"] = turns.map(lambda t: t[0] or "" if t else "")
    return df


def canonical(text):
    s = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"\w+", s)) or " ".join(s.split())


def _hash(s): return int(hashlib.sha256(s.encode()).hexdigest()[:12], 16)


def assign_groups(text, seed=SEED, threshold=0.8):
    canon = text.map(canonical); uniq = sorted(canon.unique())
    X = TfidfVectorizer(analyzer="char_wb", ngram_range=(4, 4), min_df=2, max_df=0.05,
                        sublinear_tf=True, dtype=np.float32).fit_transform([s[:2000] for s in uniq])
    XT = X.T.tocsr(); rows, cols = [], []
    for i in range(0, len(uniq), 500):                       # blocks keep memory low
        S = (X[i:i + 500] @ XT).tocoo()
        keep = (S.data >= threshold) & (S.row + i < S.col)
        rows.append(S.row[keep] + i); cols.append(S.col[keep])
    r, c = np.concatenate(rows), np.concatenate(cols)
    _, comp = connected_components(
        coo_matrix((np.ones(len(r)), (r, c)), shape=(len(uniq),) * 2), directed=False)
    key = canon.map(dict(zip(uniq, pd.Series(uniq).groupby(comp).transform("min"))))
    ks = key.unique()
    frac = key.map({k: _hash(f"{seed}|split|{k}") / 16**12 for k in ks})
    fold = key.map({k: _hash(f"{seed}|fold|{k}") % N_FOLDS for k in ks})
    split = np.select([frac < 0.70, frac < 0.85], ["train", "val"], "test")
    return pd.DataFrame({
        "group_id": key.map({k: hashlib.sha256(k.encode()).hexdigest()[:12] for k in ks}),
        "split": split, "fold": np.where(split == "train", fold, -1)}, index=text.index)


def _components(a, b):
    """Connected components of the model graph. Returns (n_components, label per model, model names)."""
    names = sorted(set(a) | set(b)); idx = {m: i for i, m in enumerate(names)}
    ia, ib = a.map(idx).to_numpy(), b.map(idx).to_numpy()
    g = coo_matrix((np.ones(len(ia)), (ia, ib)), shape=(len(names),) * 2)
    n, label = connected_components(g, directed=False)
    return n, label, names


def eligible_models(train):
    """Models with >= MIN_ROWS rows and >= MIN_OPPONENTS opponents, in the largest connected component.
    Uses only the rows it is given (train) and repeats until the list stops changing."""
    keep = set(train.model_a) | set(train.model_b)
    while True:
        d = train[train.model_a.isin(keep) & train.model_b.isin(keep)]
        both = pd.concat([d[["model_a", "model_b"]].set_axis(["m", "o"], axis=1),
                          d[["model_b", "model_a"]].set_axis(["m", "o"], axis=1)])
        g = both.groupby("m").o.agg(["size", "nunique"])
        ok = set(g.index[(g["size"] >= MIN_ROWS) & (g["nunique"] >= MIN_OPPONENTS)])
        d = d[d.model_a.isin(ok) & d.model_b.isin(ok)]
        if d.empty:
            return []
        _, label, names = _components(d.model_a, d.model_b)
        sizes = pd.Series(label).value_counts()
        big = sizes.index[0]                                  # ties: the component holding the first name
        new = {m for m, c in zip(names, label) if c == big}
        if new == keep:
            return sorted(new)
        keep = new


def _winner_shares(d):
    return {"A": float(d.y.eq(0).mean()), "B": float(d.y.eq(1).mean()), "tie": float(d.y.eq(2).mean())}


def audit(raw, df):
    """Dataset audit (acceptance criterion 1). `raw` is load_raw(); `df` is the comparisons frame."""
    pair = np.sort(df[["model_a", "model_b"]].to_numpy().astype(str), axis=1)
    pair_n = pd.Series(list(map("|".join, pair))).value_counts()
    both = pd.concat([df.model_a, df.model_b]).value_counts()
    opp = pd.concat([df[["model_a", "model_b"]].set_axis(["m", "o"], axis=1),
                     df[["model_b", "model_a"]].set_axis(["m", "o"], axis=1)]).groupby("m").o.nunique()
    n_comp, label, names = _components(df.model_a, df.model_b)
    comp_sizes = pd.Series(label).value_counts()
    canon = df.text.map(canonical)
    gsize = df.groupby("group_id").size()
    n_groups_per_canon = canon.groupby(df.group_id).nunique()
    return {
        "rows": {"raw": len(raw), "single_turn": len(df), "multi_turn_dropped": int((raw.n_turns > 1).sum()),
                 "unique_ids": bool(raw.id.is_unique), "max_text_chars": int(raw.text.str.len().max())},
        "labels": {"rows_not_exactly_one_winner": int((raw[WINNERS].sum(axis=1) != 1).sum()),
                   "rows_same_model_both_sides": int((raw.model_a == raw.model_b).sum()),
                   "winner_shares": _winner_shares(df)},
        "duplicates": {
            "unique_exact_prompts": int(df.text.nunique()),
            "rows_with_a_repeated_exact_prompt": int(df.text.duplicated(keep=False).sum()),
            "unique_canonical_prompts": int(canon.nunique()),
            "groups_after_near_duplicate_merge": int(df.group_id.nunique()),
            "canonical_prompts_merged_by_similarity": int(canon.nunique() - df.group_id.nunique()),
            "rows_in_groups_with_more_than_one_row": int(gsize[gsize > 1].sum()),
            "largest_group_rows": int(gsize.max()),
            "groups_with_several_canonical_prompts": int((n_groups_per_canon > 1).sum())},
        "models": {"n_models": len(names), "rows_per_model_min": int(both.min()),
                   "rows_per_model_median": float(both.median()), "rows_per_model_max": int(both.max()),
                   "models_under_min_rows": sorted(both.index[both < MIN_ROWS]),
                   "models_under_min_opponents": sorted(opp.index[opp < MIN_OPPONENTS])},
        "pairs": {"n_pairs": len(pair_n), "possible_pairs": len(names) * (len(names) - 1) // 2,
                  "rows_per_pair_median": float(pair_n.median()), "rows_per_pair_max": int(pair_n.max()),
                  "pairs_with_under_5_rows": int((pair_n < 5).sum())},
        "connectivity": {"n_components": int(n_comp), "component_sizes": [int(s) for s in comp_sizes]},
        "eligibility": {"min_rows": MIN_ROWS, "min_opponents": MIN_OPPONENTS,
                        "n_eligible": len(eligible := sorted(set(df.model_a[df.eligible]) | set(df.model_b[df.eligible]))),
                        "excluded_models": sorted(set(names) - set(eligible)),
                        "ineligible_rows_by_split": {s: int((~g.eligible).sum()) for s, g in df.groupby("split")}},
    }


def split_quality(df):
    """Tidy table (acceptance criterion 4): one row per split x section x item x metric.
    `underpowered` is True for slices too small to evaluate; it is blank where the idea does not apply."""
    out = []

    def add(split, section, item, metric, value, under=None):
        out.append((split, section, item, metric, float(value), under))

    for s in ["train", "val", "test"]:
        d, e = df[df.split == s], df[(df.split == s) & df.eligible]
        add(s, "rows", "all", "rows", len(d))
        add(s, "rows", "eligible", "rows", len(e))
        add(s, "prompts", "all", "groups", d.group_id.nunique())
        add(s, "prompts", "all", "unique_canonical_prompts", d.text.map(canonical).nunique())
        mods = pd.concat([e.model_a, e.model_b]).value_counts()
        add(s, "models", "all", "models_present", len(mods))
        add(s, "models", "all", "models_under_min_rows", (mods < MIN_ROWS).sum())
        pairs = pd.Series(list(map("|".join, np.sort(e[["model_a", "model_b"]].to_numpy().astype(str), axis=1))))
        add(s, "pairs", "all", "distinct_pairs", pairs.nunique())
        add(s, "pairs", "all", "pairs_under_5_rows", (pairs.value_counts() < 5).sum())
        for k, v in _winner_shares(e).items():
            add(s, "outcomes", k, "share", v)
        for cat, n in e.category.value_counts().items():
            add(s, "categories", cat, "rows", n, bool(n < MIN_CATEGORY_ROWS))
        add(s, "connectivity", "eligible_models", "components", _components(e.model_a, e.model_b)[0])
        for m, n in mods.items():                              # per-model slices; underpowered = under MIN_ROWS
            add(s, "model_rows", m, "rows", n, bool(n < MIN_ROWS))
    return pd.DataFrame(out, columns=["split", "section", "item", "metric", "value", "underpowered"])


def prepare():
    """Filter to single-turn prompts, split by group, and write every data artifact."""
    raw = load_raw()
    df = raw[raw.n_turns == 1].reset_index(drop=True)
    df = pd.concat([df, assign_groups(df.text)], axis=1)
    df["y"] = df[WINNERS].to_numpy().argmax(axis=1).astype("int8")
    df["category"] = df.text.map(task_category)
    ok = eligible_models(df[df.split == "train"])
    df["eligible"] = df.model_a.isin(ok) & df.model_b.isin(ok)
    df = df[["id", "model_a", "model_b", "y", "text", "category", "group_id", "split", "fold", "eligible"]]

    common.COMPARISONS.parent.mkdir(parents=True, exist_ok=True)
    common.SPLITS.mkdir(parents=True, exist_ok=True)
    common.REPORTS.mkdir(parents=True, exist_ok=True)
    df.to_parquet(common.COMPARISONS, index=False)
    sp = df[["id", "group_id", "split", "fold"]]
    sp.to_parquet(common.SPLITS / "split.parquet", index=False)
    meta = {"seed": SEED, "raw_sha256": RAW_SHA256,
            "split_sha256": hashlib.sha256(sp.to_csv(index=False).encode()).hexdigest(),
            "counts": {"groups": int(df.group_id.nunique()),
                       **{s: int((df.split == s).sum()) for s in ["train", "val", "test"]},
                       **{f"{s}_eligible": int(((df.split == s) & df.eligible).sum()) for s in ["train", "val", "test"]}},
            "eligible_models": ok,
            "excluded_rows": {s: int(((df.split == s) & ~df.eligible).sum()) for s in ["train", "val", "test"]}}
    (common.SPLITS / "split_meta.json").write_text(json.dumps(meta, indent=2))
    (common.REPORTS / "audit.json").write_text(json.dumps(audit(raw, df), indent=2))
    split_quality(df).to_csv(common.REPORTS / "split_quality.csv", index=False)


def load_comparisons(splits, eligible_only=True):
    df = pd.read_parquet(common.COMPARISONS)
    df = df[df.split.isin(splits)]
    return (df[df.eligible] if eligible_only else df).reset_index(drop=True)
