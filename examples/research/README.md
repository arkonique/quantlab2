# Synthetic end-to-end research project example

Run this self-contained synthetic pipeline from the QuantLab2 workspace (no API keys or network calls required):

```powershell
python examples/research/complete_workflow.py --home "build/research-tutorial-state" --output "build/research-tutorial.json"
```

The script builds an explicitly **SIMULATED** activity-and-price dataset with a site mapping, prepares lagged features and forward labels, runs native C++20 factor, nested-validation, and execution-ledger models, saves Python, SQL, and C++20 code drafts, links everything into a project, and verifies deterministic replay. Check `checks` and `passed` in the JSON report (the synthetic exercise makes no economic claim, so `economic_null_rejected` stays `false`). Use a fresh `--home` directory and output path when rerunning.

To include isolated multi-language execution inside the offline Docker research runtime, build the image once in that workspace and pass `--with-runtime`:

```powershell
python -m quantlab --home "build/research-tutorial-state" research-runtime --build
python examples/research/complete_workflow.py --home "build/research-tutorial-state" --with-runtime --output "build/research-tutorial-runtime.json"
```

Building the runtime requires an existing local Docker Linux engine; execution itself runs completely offline without network access. For real empirical multi-source studies (rather than synthetic demos), see the eight bundled studies in [examples/multisource/README.md](../multisource/README.md) and [docs/manuals/CASE_STUDIES.md](../../docs/manuals/CASE_STUDIES.md).
