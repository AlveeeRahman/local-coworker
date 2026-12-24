---
name: machine-learning
description: Applied machine learning in Python across three libraries - scikit-learn for classical/tabular ML (classification, regression, clustering, dimensionality reduction, preprocessing, cross-validation, hyperparameter search, pipelines), Hugging Face Transformers for pretrained models (LLM text generation, embeddings, NER, summarization, translation, image/audio classification, Trainer fine-tuning), and Google TimesFM for zero-shot time-series forecasting (sales, demand, sensors, energy, weather, vitals) with prediction intervals. Use this skill whenever the user wants to train, fine-tune, evaluate, or predict with a model, build an ML pipeline, pick an algorithm, fix overfitting or leakage, forecast a time series, detect anomalies, or run inference with a Hub model - even if they never say "machine learning" and just describe the task ("predict churn from this CSV", "classify these reviews", "what will sales look like next quarter", "find the weird readings in this sensor log").
license: Apache-2.0 AND BSD-3-Clause
allowed-tools: Read Write Edit Bash
compatibility: Requires Python 3.11+ for full coverage (scikit-learn 1.7+ needs 3.11+; transformers 5.x and TimesFM need 3.10+). Transformers requires PyTorch 2.4+. Gated or private Hub models need an HF token. TimesFM downloads ~800 MB of weights on first use.
metadata:
  version: "1.0"
  composed-from: "scikit-learn, transformers, timesfm-forecasting (K-Dense AI scientific-agent-skills)"
---

# Machine Learning

Three libraries, one skill. Each covers a different kind of problem, and picking the
wrong one wastes far more time than any amount of tuning saves. Route first, then read
only the guide you need — the guides are large and loading all three crowds out the
context you need for the actual task.

## Route to the right library

| The task | Library | Read |
| -------- | ------- | ---- |
| Predict a label or number from tabular/CSV features | scikit-learn | `guides/scikit-learn.md` |
| Cluster, reduce dimensions, or detect outliers in tabular data | scikit-learn | `guides/scikit-learn.md` |
| Cross-validation, metrics, hyperparameter search, leakage-safe pipelines | scikit-learn | `guides/scikit-learn.md` |
| Encode/scale/impute features, feature selection | scikit-learn | `guides/scikit-learn.md` |
| Generate text with an LLM, or run any Hub model | transformers | `guides/transformers.md` |
| Embeddings, NER, QA, summarization, translation, sentiment | transformers | `guides/transformers.md` |
| Image or audio classification, object detection, multimodal | transformers | `guides/transformers.md` |
| Fine-tune a pretrained model on custom data | transformers | `guides/transformers.md` |
| Forecast a time series without training anything | TimesFM | `guides/timesfm-forecasting.md` |
| Probabilistic forecasts with prediction intervals | TimesFM | `guides/timesfm-forecasting.md` |
| Batch-forecast hundreds or thousands of series | TimesFM | `guides/timesfm-forecasting.md` |

Read the matching guide before writing code. Each one ends with pointers into
`references/` for depth (algorithm parameters, API surfaces, tuning) — follow those only
when the guide alone doesn't answer the question.

## When the route isn't obvious

**"Classify this text."** Both scikit-learn and Transformers can do it, and the right
answer depends on the data. With a few thousand labeled examples and topic-level classes,
TF-IDF plus a linear model in scikit-learn trains in seconds and is easy to explain. When
the distinction depends on meaning rather than vocabulary, or labels are scarce,
Transformers earns its cost — either embeddings fed to a scikit-learn classifier or a
fine-tune. Build the scikit-learn baseline first; it is cheap and you need something to
beat.

**"Forecast this."** TimesFM handles the case where the history *is* the signal — one
column of values over time, no training. When the prediction depends mainly on other
features you know in advance (price, promotion, store size), that is a supervised
regression problem and belongs in scikit-learn. If a few known drivers matter alongside
the temporal pattern, TimesFM's covariate support bridges the two.

**"Find the anomalies."** Tabular rows with no time dimension → scikit-learn's
`IsolationForest` or `LocalOutlierFactor`. A series where "unusual" means "unusual for
this point in time" → TimesFM quantile intervals, since a value can be perfectly normal
in isolation and clearly wrong for a Tuesday in December.

**"Which model is best?"** Whatever the domain, this is a model-evaluation question, and
scikit-learn's cross-validation and metrics apply even when the models come from
elsewhere. `references/sklearn/model_evaluation.md` covers it.

## Conventions that hold across all three

These are the failure modes that produce results which look good and are wrong. They
matter more than algorithm choice.

**Split before you touch the data.** Hold out a test set first, then fit everything —
scalers, imputers, encoders, feature selectors — on training data only. In scikit-learn,
putting preprocessing inside a `Pipeline` makes this automatic across CV folds. Fitting a
scaler on the full dataset before splitting leaks test information into training and
inflates every number you report afterward.

**Respect time when data is temporal.** Random shuffling on a time series lets the model
see the future. Use `TimeSeriesSplit` or a chronological cutoff, and backtest forecasts
against a held-out tail.

**Set seeds and pin versions.** `random_state=42` on estimators and splitters,
`torch.manual_seed()` for training runs. Pin library versions when results need to
reproduce; each guide lists the versions it was tested against.

**Always have a baseline.** Majority-class or `DummyClassifier` for classification, mean or last-value ("naive") for forecasting. A model that can't beat the naive baseline isn't finished, and reporting accuracy without one hides that. And the baseline must leave headroom: if the naive baseline already saturates the metric (random or mean hits the optimum at round 0), the comparison cannot discriminate methods — escalate problem difficulty or change the metric before spending compute on the full grid.

**Check the hardware before loading large models.** TimesFM ships a mandatory preflight
checker (`scripts/timesfm/check_system.py`) — run it before the first model load rather
than discovering the limit through a crash. The same caution applies to large Hub
checkpoints; check available RAM and VRAM first.

**Report honestly.** Accuracy on imbalanced data is misleading; use precision, recall, or
balanced accuracy and say which. Report the metric on held-out data, not training data,
and mention the split when you present a number.

## Combining the libraries

The most common cross-library pattern is Transformers for representation, scikit-learn
for the model on top — embed text or images once, then treat the vectors as ordinary
features:

```python
# Transformers produces features; scikit-learn does the learning
from transformers import pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score
import numpy as np

embedder = pipeline("feature-extraction", model="sentence-transformers/all-MiniLM-L6-v2")
X = np.array([np.mean(embedder(t)[0], axis=0) for t in texts])  # mean-pool per text

scores = cross_val_score(LogisticRegression(max_iter=1000), X, y, cv=5)
```

This is usually cheaper than fine-tuning and often close in quality — try it before
reaching for `Trainer`. Two other pairings worth knowing: scikit-learn's metrics and
cross-validation are the right way to score a TimesFM backtest, and a scikit-learn
regression on lagged features makes a good sanity-check baseline against a TimesFM
forecast.

## Environment setup

Install only what the task needs — these are large dependency trees and installing all
three when the job is a logistic regression wastes minutes.

```bash
uv pip install "scikit-learn>=1.7" pandas numpy          # tabular ML
uv pip install "transformers[torch]==5.12.0" datasets    # Hub models
uv pip install timesfm[torch]                            # forecasting
```

Each guide has fuller installation notes, including GPU-specific PyTorch builds,
authentication for gated Hub models, and optional extras for vision, audio, and
covariate forecasting.

## What's bundled

```
machine-learning/
├── guides/
│   ├── scikit-learn.md          # classical ML — start here for tabular data
│   ├── transformers.md          # pretrained models, inference, fine-tuning
│   └── timesfm-forecasting.md   # zero-shot forecasting + preflight checks
├── references/
│   ├── sklearn/     # supervised, unsupervised, evaluation, preprocessing,
│   │                # pipelines, workflows, capabilities, quick reference
│   ├── transformers/ # pipelines, models, generation, training, tokenizers
│   └── timesfm/     # API, data prep, config/output, workflows, tuning,
│                    # system requirements, validation checklist
└── scripts/
    ├── sklearn/     # classification_pipeline.py, clustering_analysis.py
    └── timesfm/     # check_system.py (run first), forecast_csv.py
```

The scripts are runnable end-to-end and double as worked examples — reading
`scripts/sklearn/classification_pipeline.py` is often faster than reassembling the same
workflow from documentation.

## Attribution

Composed from three skills in K-Dense AI's `scientific-agent-skills` repository:
`scikit-learn` (BSD-3-Clause) and `transformers` (Apache-2.0) by K-Dense Inc., and
`timesfm-forecasting` (Apache-2.0) by Clayton Young / Superior Byte Works, LLC. Guide
bodies are preserved from the originals with cross-reference paths updated for this
layout.
