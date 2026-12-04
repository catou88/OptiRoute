import csv
import hashlib
import io
import json
import random
import string

import pandas as pd
import pytest

from optiroute import common, data


def synthetic_prompt(i):
    """Prompt i: 400 unrelated base prompts, each in three near-duplicate variants (i // 400)."""
    rng = random.Random(i % 400)
    words = ["".join(rng.choices(string.ascii_lowercase, k=rng.randint(4, 9))) for _ in range(12)]
    return " ".join(words) + ["", " please", " now!"][i // 400]


def synthetic(n=1200):
    return pd.Series([synthetic_prompt(i) for i in range(n)])


def ring(prefix, k, n_rows):
    """Every pair among k models, n_rows comparisons each."""
    return [(f"{prefix}{i}", f"{prefix}{j}", "train") for i in range(k) for j in range(i + 1, k) for _ in range(n_rows)]


def frame(rows):
    return pd.DataFrame(rows, columns=["model_a", "model_b", "split"])


def test_canonical_merges_case_punctuation_and_unicode():
    assert data.canonical("Hello,  WORLD!") == data.canonical("hello world")
    assert data.canonical("ＡＢＣ") == data.canonical("abc")          # full-width letters, NFKC
    assert data.canonical("!!!") == "!!!"                            # no word characters: keep the symbols


def test_equivalent_prompts_share_a_group_and_no_group_crosses_splits():
    text = synthetic()
    g = data.assign_groups(text)
    assert g.groupby(text.map(data.canonical)).group_id.nunique().max() == 1
    assert (g.group_id[:400].to_numpy() == g.group_id[400:800].to_numpy()).all()   # near-duplicates merge
    assert g.group_id.nunique() < 450                                              # about 400 families
    assert g.groupby("group_id").split.nunique().max() == 1
    assert g.groupby("group_id").fold.nunique().max() == 1
    assert set(g.split) <= {"train", "val", "test"}
    assert (g.fold[g.split != "train"] == -1).all() and g.fold[g.split == "train"].between(0, 2).all()


def test_assign_groups_is_deterministic_with_odd_unicode():
    text = pd.Series(["emoji \U0001F600 prompt", "é café", "日本語のプロンプト", "\u200b\u200b", "x" * 12000])
    text = pd.concat([text, synthetic()], ignore_index=True)
    pd.testing.assert_frame_equal(data.assign_groups(text), data.assign_groups(text))


def test_eligibility_ignores_val_and_test_rows():
    rows = ring("M", 6, 40) + [("M0", "X", "train")] * 5 + [(f"M{i}", "X", "test") for i in range(6) for _ in range(20)]
    df = frame(rows)
    train = df[df.split == "train"]
    assert data.eligible_models(train) == [f"M{i}" for i in range(6)]
    assert "X" in data.eligible_models(df)                           # the test rows would have let X in


def test_eligibility_keeps_only_the_largest_component():
    df = frame(ring("P", 6, 40) + ring("Q", 7, 30))
    assert data.eligible_models(df) == [f"Q{i}" for i in range(7)]


def test_eligibility_repeats_until_stable():
    # X has 100 rows but only against Y, which has 99 rows in total with fewer than 5 opponents: both fall out
    df = frame(ring("M", 6, 40) + [("X", "Y", "train")] * 100 + [("M0", "Y", "train")] * 20)
    assert data.eligible_models(df) == [f"M{i}" for i in range(6)]


def test_eligibility_empty_when_nothing_qualifies():
    assert data.eligible_models(frame(ring("M", 6, 1))) == []


@pytest.fixture
def tmp_data(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "COMPARISONS", tmp_path / "processed" / "comparisons.parquet")
    monkeypatch.setattr(common, "SPLITS", tmp_path / "splits")
    monkeypatch.setattr(common, "REPORTS", tmp_path / "reports")
    monkeypatch.setattr(common, "RAW_CSV", tmp_path / "train.csv")
    return tmp_path


def write_raw(path, n=1200):
    """A small raw file in the real format: unusual Unicode, one two-turn prompt, quotes inside prompts."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "model_a", "model_b", "prompt", "response_a", "response_b",
                    "winner_model_a", "winner_model_b", "winner_tie"])
        for i in range(n):
            turns = [synthetic_prompt(i) + ' "q" \U0001F600 e\u0301'] * (2 if i == 0 else 1)
            w.writerow([i, f"M{i % 7}", f"M{(i + 1 + (i // 7) % 6) % 7}", json.dumps(turns), "r", "r",
                        int(i % 3 == 0), int(i % 3 == 1), int(i % 3 == 2)])


def test_prepare_on_small_raw_file(tmp_data):
    write_raw(tmp_data / "train.csv")
    data.prepare()
    df = data.load_comparisons(("train", "val", "test"), eligible_only=False)
    assert len(df) == 1199 and df.id.is_unique                      # the two-turn prompt is dropped
    assert set(df.y) == {0, 1, 2}
    assert df.groupby("group_id").split.nunique().max() == 1
    assert set(data.load_raw().columns) == {"id", "model_a", "model_b", "winner_model_a", "winner_model_b",
                                            "winner_tie", "n_turns", "text"}
    audit = json.loads((tmp_data / "reports" / "audit.json").read_text())
    assert audit["rows"]["raw"] == 1200 and audit["labels"]["rows_not_exactly_one_winner"] == 0
    assert (tmp_data / "reports" / "split_quality.csv").exists()
    assert (tmp_data / "splits" / "split.parquet").exists()


def test_labels_are_exclusive_in_real_raw_file():
    if not common.RAW_CSV.exists():
        pytest.skip("raw data not downloaded")
    raw = data.load_raw()
    assert (raw[data.WINNERS].sum(axis=1) == 1).all()
    assert not {"response_a", "response_b"} & set(raw.columns)


def test_saved_split_has_zero_group_overlap_and_matches_meta():
    if not (common.SPLITS / "split.parquet").exists():
        pytest.skip("run prepare() first")
    sp = pd.read_parquet(common.SPLITS / "split.parquet")
    assert sp.groupby("group_id").split.nunique().max() == 1
    assert sp.id.is_unique
    meta = json.loads((common.SPLITS / "split_meta.json").read_text())
    assert meta["split_sha256"] == hashlib.sha256(sp.to_csv(index=False).encode()).hexdigest()
    assert meta["raw_sha256"] == common.RAW_SHA256 and meta["seed"] == common.SEED


def test_saved_comparisons_match_the_split_and_eligibility_list():
    if not common.COMPARISONS.exists():
        pytest.skip("run prepare() first")
    df = data.load_comparisons(("train", "val", "test"), eligible_only=False)
    sp = pd.read_parquet(common.SPLITS / "split.parquet")
    assert df[["id", "group_id", "split", "fold"]].equals(sp)
    ok = set(json.loads((common.SPLITS / "split_meta.json").read_text())["eligible_models"])
    assert df.eligible.eq(df.model_a.isin(ok) & df.model_b.isin(ok)).all()
    assert eligible_from_train_only(df) == sorted(ok)
    assert set(data.load_comparisons(("test",)).split) == {"test"}


def eligible_from_train_only(df):
    return data.eligible_models(df[df.split == "train"])


def test_split_quality_is_tidy_and_flags_small_slices():
    df = pd.DataFrame({"model_a": ["M0"] * 30 + ["M1"] * 30, "model_b": ["M1"] * 30 + ["M2"] * 30,
                       "y": [0, 1, 2] * 20, "text": "hi", "category": ["math"] * 59 + ["other"],
                       "group_id": "g", "split": ["train"] * 30 + ["val"] * 15 + ["test"] * 15,
                       "fold": 0, "eligible": True})
    q = data.split_quality(df)
    assert list(q.columns) == ["split", "section", "item", "metric", "value", "underpowered"]
    flagged = q[q.underpowered.eq(True) & (q.section == "categories")]
    assert set(flagged.item) <= {"math", "other"} and len(flagged) > 0


def test_download_skips_good_file_and_rejects_bad_file(tmp_data, monkeypatch):
    (tmp_data / "train.csv").write_bytes(b"abc")
    monkeypatch.setattr(data, "RAW_SHA256", hashlib.sha256(b"abc").hexdigest())
    assert data.download_raw() == tmp_data / "train.csv"
    monkeypatch.setattr(data, "RAW_SHA256", "0" * 64)
    with pytest.raises(RuntimeError):
        data.download_raw()


def test_download_renames_only_after_hash_matches(tmp_data, monkeypatch):
    payload = b"hello,world\n"
    monkeypatch.setattr(data.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(payload))
    monkeypatch.setattr(data, "RAW_SHA256", "f" * 64)
    with pytest.raises(RuntimeError):
        data.download_raw()
    assert not (tmp_data / "train.csv").exists() and not (tmp_data / "train.csv.part").exists()
    monkeypatch.setattr(data, "RAW_SHA256", hashlib.sha256(payload).hexdigest())
    assert data.download_raw().read_bytes() == payload
