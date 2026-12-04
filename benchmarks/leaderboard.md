# Leaderboard

Log loss measures the predicted probabilities, and lower is better. Gain is the mean score minus the score from
always picking the globally stronger of the two models. If its interval includes zero, no difference was detected.
This file is generated from `runs.jsonl`; do not edit it.

## Cross-validation

Best setting per model family and feature set, scored inside the training data.

| Family | Features | Settings | Data | Rows | Log loss | Balanced accuracy | Mean score | Gain (95% interval) | Notes |
|---|---|---|---|---|---|---|---|---|---|
| logistic | eng_text | C=0.1 | train_cv | 34581 | 1.0359 | 0.4544 | - | - |  |
| boosting | eng_text | learning_rate=0.03, max_iter=200, max_depth=3, min_samples_leaf=200 | train_cv | 34581 | 1.0361 | 0.4514 | - | - |  |
| boosting | eng | learning_rate=0.03, max_iter=200, max_depth=3, min_samples_leaf=200 | train_cv | 34581 | 1.0377 | 0.4489 | - | - |  |
| logistic | eng | C=1.0 | train_cv | 34581 | 1.0382 | 0.4521 | - | - |  |
| davidson | eng_text | lam_alpha=1e-05, lam_beta=0.01 | train_cv | 34581 | 1.0397 | 0.4354 | - | - |  |
| davidson | eng | lam_alpha=1e-05, lam_beta=0.01 | train_cv | 34581 | 1.0403 | 0.4348 | - | - |  |
| davidson | ids | lam_alpha=1e-05, lam_beta=0.0 | train_cv | 34581 | 1.0426 | 0.4314 | - | - |  |
| logistic | ids | C=10.0 | train_cv | 34581 | 1.0437 | 0.4337 | - | - |  |
| boosting | ids | learning_rate=0.03, max_iter=200, max_depth=3, min_samples_leaf=200 | train_cv | 34581 | 1.0437 | 0.4371 | - | - |  |
| forest | ids | n_estimators=200, max_depth=None, min_samples_leaf=5 | train_cv | 34581 | 1.0493 | 0.4320 | - | - |  |
| forest | eng | n_estimators=400, max_depth=None, min_samples_leaf=5 | train_cv | 34581 | 1.0493 | 0.4485 | - | - |  |
| forest | eng_text | n_estimators=400, max_depth=None, min_samples_leaf=20 | train_cv | 34581 | 1.0660 | 0.4393 | - | - |  |

## Validation

Used to choose the final model and its threshold, so gains here are optimistic.

| Family | Features | Settings | Data | Rows | Log loss | Balanced accuracy | Mean score | Gain (95% interval) | Notes |
|---|---|---|---|---|---|---|---|---|---|
| boosting | eng_text | learning_rate=0.03, max_iter=200, max_depth=3, min_samples_leaf=200 | val | 7522 | 1.0368 | 0.4527 | 0.6002 | +0.0003 (-0.0037 to +0.0042) |  |
| logistic | eng_text | C=0.1 | val | 7522 | 1.0374 | 0.4552 | 0.6048 | +0.0048 (+0.0000 to +0.0095) |  |
| boosting | eng | learning_rate=0.03, max_iter=200, max_depth=3, min_samples_leaf=200 | val | 7522 | 1.0400 | 0.4450 | 0.6012 | +0.0012 (-0.0026 to +0.0051) |  |
| logistic | eng | C=1.0 | val | 7522 | 1.0429 | 0.4473 | 0.6041 | +0.0041 (-0.0010 to +0.0092) |  |
| davidson | eng_text | lam_alpha=1e-05, lam_beta=0.01 | val | 7522 | 1.0433 | 0.4344 | 0.6026 | +0.0027 (-0.0016 to +0.0071) |  |
| davidson | eng | lam_alpha=1e-05, lam_beta=0.01 | val | 7522 | 1.0434 | 0.4336 | 0.6018 | +0.0019 (-0.0022 to +0.0061) |  |
| boosting | ids | learning_rate=0.03, max_iter=200, max_depth=3, min_samples_leaf=200 | val | 7522 | 1.0445 | 0.4386 | 0.6001 | +0.0001 (-0.0031 to +0.0036) |  |
| davidson | ids | lam_alpha=1e-05, lam_beta=0.0 | val | 7522 | 1.0453 | 0.4318 | 0.6000 | +0.0000 (+0.0000 to +0.0000) |  |
| logistic | ids | C=10.0 | val | 7522 | 1.0458 | 0.4355 | 0.6009 | +0.0009 (-0.0010 to +0.0029) |  |
| forest | eng | n_estimators=400, max_depth=None, min_samples_leaf=5 | val | 7522 | 1.0494 | 0.4428 | 0.6009 | +0.0009 (-0.0067 to +0.0087) |  |
| forest | ids | n_estimators=200, max_depth=None, min_samples_leaf=5 | val | 7522 | 1.0504 | 0.4340 | 0.5945 | -0.0055 (-0.0113 to +0.0005) |  |
| forest | eng_text | n_estimators=400, max_depth=None, min_samples_leaf=20 | val | 7522 | 1.0606 | 0.4418 | 0.5917 | -0.0082 (-0.0157 to -0.0008) |  |

## Final test

The one planned evaluation on held-out test data. These are the results to report.

| Family | Features | Settings | Data | Rows | Log loss | Balanced accuracy | Mean score | Gain (95% interval) | Notes |
|---|---|---|---|---|---|---|---|---|---|
| logistic | eng | C=1.0 | test | 7487 | 1.0402 | 0.4548 | 0.6018 | +0.0003 (-0.0052 to +0.0059) |  |
| davidson | ids | lam_alpha=1e-05, lam_beta=0.0 | test | 7487 | 1.0459 | 0.4321 | 0.6016 | - |  |
| outcome frequencies | none | - | test | 7487 | 1.0978 | 0.3333 | - | - |  |

## Exploratory

Robustness checks and extra test runs. Useful context, not the main result.

| Family | Features | Settings | Data | Rows | Log loss | Balanced accuracy | Mean score | Gain (95% interval) | Notes |
|---|---|---|---|---|---|---|---|---|---|
| logistic | eng | C=1.0 | val | 7522 | 1.0429 | 0.4473 | 0.6041 | +0.0041 (-0.0010 to +0.0092) | 100% of train |
| logistic | eng | C=1.0 | val | 7522 | 1.0435 | 0.4414 | 0.6026 | +0.0019 (-0.0037 to +0.0077) | 75% of train |
| logistic | eng | C=1.0 | val | 7522 | 1.0462 | 0.4466 | 0.6022 | +0.0032 (-0.0034 to +0.0103) | 50% of train |
| logistic | eng | C=1.0 | val | 7522 | 1.0500 | 0.4405 | 0.6005 | +0.0020 (-0.0050 to +0.0089) | 25% of train |
| logistic | eng | C=1.0 | train_cv | 34581 | - | - | 0.6064 | +0.0051 (+0.0022 to +0.0079) | out-of-fold training gain |
