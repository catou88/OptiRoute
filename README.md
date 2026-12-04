# OptiRoute

On Chatbot Arena, people compared two chatbots' answers to the same prompt and voted for one. Some chatbots are stronger
overall, but the best choice may also depend on the prompt. This IEOR 242A project asks: **does reading the prompt pick the
preferred chatbot more often than always picking the one that is stronger overall?**

**Our answer: we found no detectable gain.** On 7,487 test comparisons, choosing with the prompt scored +0.03 points per 100
comparisons more than always picking the stronger of the two chatbots (95% interval -0.52 to +0.59). The interval includes
zero, so this doesn't show there is no gain, only that a test this size didn't find one. Details are in
[`reports/results.md`](reports/results.md).

## Setup

You need [uv](https://docs.astral.sh/uv/), about 2 GB of free disk space and 8 GB of memory. From this folder:

```bash
uv sync
```

## Run it

One command downloads the data (184 MB) and reproduces the whole evaluation:

```bash
uv run optiroute all
```

Expect about 30 minutes on a laptop with 8 GB of memory, most of it in `tune`. If it stops partway, run the same command again.
Tuning results already in `benchmarks/runs.jsonl` are reused if the data, the split and the code in `src/optiroute/` are
unchanged. That also means a fresh copy of the project skips tuning when the log came with it.

`all` runs these stages in order. You can also run them one at a time:

| Command | What it does | Time |
|---|---|---|
| `uv run optiroute prepare` | Downloads the data, splits it by prompt and checks it | about 1 minute |
| `uv run optiroute tune` | Tries the settings of every model family, using training data only | about 25 minutes |
| `uv run optiroute select` | Compares the tuned models on validation data and saves the chosen one | about 3 minutes |
| `uv run optiroute test` | Scores the chosen model on the test data, once | under 1 minute |
| `uv run optiroute report` | Runs the robustness checks and writes the tables, figures and summary | about 1 minute |

`tune --family logistic` tunes one family. The others are `davidson`, `boosting` and `forest`.

To open the website after `select` has finished, run this and go to http://localhost:8000:

```bash
uv run uvicorn --app-dir app server:app
```

There is also a simpler Streamlit dashboard with the same results: `uv run streamlit run app/dashboard.py`.

The website uses [three.js](https://threejs.org) and [Motion](https://motion.dev) (MIT), bundled in `app/static/vendor.js`, and
the [Mona Sans](https://github.com/github/mona-sans) font (SIL Open Font License). The team logo is in `app/static/brand/`.

To rerun the data exploration notebook:

```bash
JUPYTER_PREFER_ENV_PATH=1 uv run python -m nbconvert --to notebook --execute --inplace notebooks/exploration.ipynb
```

To run the tests:

```bash
uv run pytest
```

## Where things are

| Path | Contents |
|---|---|
| `reports/results.md` | The main result, in plain language. Start here. |
| `reports/policy_results.csv` | Test scores of the four ways to choose a chatbot, overall and by type of task |
| `reports/test_metrics.csv`, `calibration.png` | How good the predicted probabilities are, against two baselines |
| `reports/ablation_validation.csv` | Four model families with three sets of inputs each, on validation data |
| `reports/robustness.csv` | Less training data, rarely compared chatbots, and other values for a tie |
| `reports/audit.json`, `split_quality.csv` | Checks on the data and on the split |
| `notebooks/exploration.ipynb` | Data exploration, with figures and takeaways |
| `benchmarks/leaderboard.md` | Every benchmark result in one place, generated from `benchmarks/runs.jsonl` |
| `data/splits/` | Which comparisons are in the training, validation and test data |
| `artifacts/` | The saved model and its predictions. Not in git, so run the pipeline to create it. Opening a saved model can run code hidden in it, so only use one you made or got directly from a teammate. |
| `src/optiroute/` | The code. `pipeline.py` has one function per stage. |

## The test data is used once

If we could keep changing the model after seeing its test score, the score would stop being a fair check. So before the test
stage computes anything, it saves a receipt in `benchmarks/test_receipt.json` that identifies the data, the split, the chosen
model and the code that affects its score.

- Running the same model again is allowed and is logged as a repeat.
- A different model, or changed modelling code, is refused.
- `uv run optiroute test --exploratory "your reason"` scores it anyway. The run is logged as exploratory and does not replace
  the official result.

This also applies to `all`: after the final test, changing `common.py`, `data.py`, `features.py`, `models.py` or
`evaluation.py`, even a comment, makes it stop at the test stage. The receipt prevents accidents, not cheating: anyone could
delete it. To check, look at the `test` entries in `benchmarks/runs.jsonl`.

## What was cut for time

| Cut | Reason |
|---|---|
| 3 cross-validation folds instead of 5 or more | Run time |
| Random forest with a leaf size of 10 | Run time |
| Random forest with 400 trees | Tried only on the best 200-tree setting for each set of inputs |
| Boosting limited to 4 settings | Run time |
| Testing on chatbot pairs or task types left out of training | Optional in the assignment |

Logistic regression with `C=10` was also cut at first. It was added back after the first tuning and validation run, because
`C=1` had turned out best for two of the three sets of inputs. This was before the test data was used, and it did not change
the validation result of any model that could be chosen. The earlier runs are still in `benchmarks/runs.jsonl`.

## What the results do and don't show

- The main result is a difference in score between two ways of choosing, on comparisons the model never saw. Its 95% interval
  shows how precise it is. An interval that includes zero means that no gain was detected, not that there is none.
- Any gain is expected to be small, and the test set may be too small to detect it.
- Validation scores were used to choose the model, so they are optimistic.
- The results apply to the pairs of chatbots that Arena showed. The website can also rank many chatbots for a prompt, but
  those rankings were not tested.
- They do not show that choosing chatbots this way would make people more satisfied.
