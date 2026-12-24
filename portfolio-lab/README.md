# Mohammed Luqman | Applied AI evaluation lab

Open portfolio.html for the offline interactive report. For a local runbook demo and metrics, use Python 3.12 in a fresh environment from this directory (portfolio-lab).

    python -m pip install -r requirements.txt
    python verify.py
    python render.py
    python -m uvicorn app:app --host 127.0.0.1 --no-access-log

Open http://127.0.0.1:8000 and try “PACS viewer error” or “parking badge reimbursement”. The live form appears on localhost. Use only synthetic requests. The demo indexes 16 sample procedures and returns citations. It has no access to a real hospital. No query text is retained in the metrics buffer. GET /metrics shows the last 500 requests per process, decline count and p95 search time. GET /health checks that all 16 procedures loaded. No production service is configured.

## Reproduction

The top-level requirements pin direct dependencies for the tests and demo. Optional Streamlit features have separate requirements. The local suite covers 32 CareDesk tests, 34 StrataChart tests and five HTTP checks. verify.py also runs retrieval, routing, backup recovery and forecasting evaluations. Machine timing varies. The checks gate the original retrieval performance, monthly row count and audit integrity. Run render.py after changing results to refresh the static snapshot. The top-level GitHub Actions workflow is configured for Python checks and a Docker image test. It has not run remotely. To test Docker locally use the following commands.

    docker build -t portfolio-lab .
    docker run --rm -p 127.0.0.1:8000:8000 portfolio-lab

The two project directories extend reconstructed CareDesk 3.2 and StrataChart 4.4 reference implementations. Their own README files describe the original demonstrations. The root Dockerfile builds only the search demo, excluding the ticket database. Keep the database and test data local when using real systems. No real telecom customer records are bundled.

## Evidence map

- CareDesk/data/stress.json has 96 supported and 24 unrelated synthetic prompts. One exact duplicate with the old check was replaced before final evaluation. gate.json shows why a minimum score alone was unhelpful. The rule in router.py was developed after examining stress errors. Its stress score is development evidence. Use data/router.json followup for 32 separately written cases. Sixteen supported and 16 unrelated examples are too few to establish reliability. A false rejection involving lunch demonstrates ambiguity. The original CareDesk API is unchanged.
- StrataChart/data/monthly_predictions.csv contains 264 targets per symbol over 2000–2021. history.py uses the Matplotlib 3.10.8 Stocks.csv monthly series attributed to Yahoo Finance. Only complete months in 1990–2021 are used. The first ten years initialise the expanding fit. The target is squared monthly log return, a noisy variance proxy. Ridge uses lagged 1/3/12 month averages and an unpenalised intercept. data/monthly.json shows QLIKE and paired 12-month circular block bootstrap intervals from 2,000 draws. All include zero. These results cannot validate the original synthetic hourly strategy or establish trading returns.
- The bike demand result is from the MSc report, section 3.4. Original report data is outside this repository.

## Release status

The local Python checks passed. A local HTTP smoke test returned 16 runbooks and SOP-002 for a PACS query. 
