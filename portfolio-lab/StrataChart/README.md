# StrataChart 4.4 • offline market data and volatility research

From the project root in a Python 3.12 virtual environment run

    python -m pip install -r requirements.txt
    python -m unittest discover -s tests -v
    python evaluate.py

## Evaluation

The evaluation uses three synthetic hourly series and rejects mixed symbols, missing hours, duplicate timestamps and invalid closing prices. It forecasts the mean squared hourly log return for the next 24 hours from trailing 24, 168 and 720-hour windows. Ridge uses training-only scaling and refits every 72 hours. The first fit uses 900 complete labels. At origin t the last eligible training target ends at t−25, leaving 24 full unused hours. The previous split left one unused hour and trained on 876 labels initially. Each output row records both training cutoffs.

Read data/volatility_eval_summary.json alongside data/volatility_walk_forward_oos.csv. Lower QLIKE is better. The naive forecast uses the preceding 24-hour average. Intervals use 500 circular block resamples with 24-hour blocks. Forecasts overlap. The paired loss intervals include zero for every symbol. The small synthetic sample cannot establish an edge.

## Replay and integrity

data/checks.json compares OHLC and volume aggregation with an independent pandas resample of the same 10,000 synthetic ticks. Boundary buckets may be partial. The hourly modeling dataset is a separate fixture. No exchange validation was performed. Journal reopening now separates incomplete tails before appending. Use a single writer. The bundled journal deliberately has a damaged final record. The frontend is a sample renderer. Historical v4.3 timings under benchmarks are supplied local measurements only. No live exchange connection or automated trading is included.
