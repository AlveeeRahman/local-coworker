# Validation checklist and common pitfalls

Run through this before declaring a TimesFM task finished. The pitfalls below are the
mistakes that most often produce forecasts that look plausible and are wrong.

## Quality checklist

- [ ] **Output shape correct** — `point_fc` is `(n_series, horizon)`, `quant_fc` is
      `(n_series, horizon, 10)`.
- [ ] **Quantile indices** — index 0 is the mean, 1 is q10, 2 is q20, ... 9 is q90.
      **Not** 0 = q0.
- [ ] **Frequency flag** — TimesFM 1.0/2.0 need `freq=[0]` for monthly data. TimesFM 2.5
      removed the frequency flag entirely.
- [ ] **Series length** — context must be at least 32 points. Warn rather than silently
      forecasting from less.
- [ ] **No NaN** — check `np.isnan(point_fc).any()` is False, and inspect the input series
      for gaps first.
- [ ] **Visualization axes** — panels sharing a time dimension need `sharex=True`, and all
      time axes must cover the same span.
- [ ] **`matplotlib.use('Agg')`** — must appear before any pyplot import when running
      headless.
- [ ] **`infer_is_positive`** — set `False` for temperature anomalies, financial returns,
      or any series that can legitimately go negative. Leaving it True clamps forecasts at
      zero.
- [ ] **Backtested against a baseline** — compare to a naive (last-value or seasonal-naive)
      forecast on held-out data. A model that cannot beat naive is not finished.

## Common pitfalls

1. **Quantile index off-by-one.** The most frequent error. `quant_fc[..., 0]` is the mean,
   not q0. Define named constants rather than indexing by literal:
   ```python
   IDX_Q10, IDX_Q20, IDX_Q80, IDX_Q90 = 1, 2, 8, 9
   ```

2. **Variable shadowing in comprehensions.** When building per-series covariate dicts
   inside a loop, do not reuse the loop variable as the comprehension variable — the outer
   binding gets shadowed and every series silently receives the same array.
   ```python
   # WRONG — outer `store_id` is shadowed:
   covariates = {store_id: arr[store_id] for store_id in stores}
   # CORRECT — accumulate first, then assign:
   prices_by_store: dict[str, np.ndarray] = {}
   for store_id, config in stores.items():
       prices_by_store[store_id] = compute_price(config)
   ```

3. **Assuming column names.** Always `print(df.columns)` before accessing a CSV. Column
   names differ from what the documentation or filename implies more often than expected.

4. **`tight_layout()` warning with `sharex=True`.** Harmless. Suppress with
   `plt.tight_layout(rect=[0, 0, 1, 0.97])` or ignore it.

5. **`forecast_with_covariates()` needs TimesFM 2.5.** TimesFM 1.0 has no such method.
   Install `timesfm[xreg]` and use the `google/timesfm-2.5-200m-pytorch` checkpoint.

6. **Future covariates must span the full horizon.** Dynamic covariates (price,
   promotions, holidays) need values across both the context *and* the forecast horizon.
   Context-only arrays will not work — which also means covariates are only usable when
   their future values are genuinely known in advance.

7. **Anomaly thresholds defined inline.** Define `CRITICAL_Z = 3.0` and `WARNING_Z = 2.0`
   as module-level constants instead of hardcoding `3` and `2` at each use site.

8. **Z-scoring raw values on trending data.** Detrend first (`np.polyfit` linear, or
   seasonal decomposition), then Z-score the residuals. Raw-value Z-scores on a trending
   series flag the trend, not the anomalies.
