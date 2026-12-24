# Reproducing the portfolio results

[Try the public search demo](https://mohammed-luqman-ai-lab.proudcamel8193.chatgpt.site). Searches use the 16 synthetic runbooks inside the page. They stay in the browser. For a routing example, enter “printer ink purchase request”.

## Checks from the portfolio-lab directory

Use Python 3.12 and Node 22. In a fresh Python environment run

```sh
python -m pip install -r requirements.txt scikit-learn==1.8.0
python verify.py
python crosscheck.py
python parity.py
python render.py
```

The [original verification record](VERIFICATION.md) covers 71 tests. The following additional comparisons were run locally.

- **StrataChart.** A separate script reads the monthly series from Matplotlib, builds the lag windows from NumPy slices and fits scikit-learn Ridge with the SVD solver. It also recomputes EWMA, the expanding mean and the trailing mean. All 4,224 model predictions across 1,056 targets matched within 1e-10. The maximum absolute difference across targets and forecasts was 4.44e-16. This checks the calculations under the same specification. It does not establish profitability or a forecasting advantage.
- **CareDesk.** The browser ranker agreed with the Python implementation on all 444 ranked lists (222 synthetic queries, with and without routing). Matching an implementation does not mean every suggestion is right. For example, the router rejects a valid PACS request mentioning lunch. The 32 follow-up queries are author-written.

These checks are technical reproductions. An independent reviewer has not signed off. The GitHub Actions workflow stores its own run outcome separately from these local observations.

## Independent review protocol

1. Record the commit, environment and evaluation date. Run the checks before modifying code.
2. Have a reviewer who did not build the rules write new supported, ambiguous and unrelated test requests before seeing outputs. Record the expected guide or abstention and publish only synthetic text. Report supported top-1 agreement and unrelated rejection with separate denominators.
3. For forecasting, fix the training protocol before collecting a later holdout. Use the same forecast dates for every baseline. Report paired loss differences with uncertainty by series.
4. State any conflicts, failed checks, dataset limitations and permission to quote results. A review should identify its author and date.
