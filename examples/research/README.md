# One retained research project

Run from the QuantLab2 application folder with its native engine available:

```powershell
python examples/research/complete_workflow.py --home "build/research-tutorial-state" --output "build/research-tutorial.json"
```

The runner creates an explicitly **SIMULATED** activity/price dataset and site
mapping, prepares a lagged feature and forward label, runs native factor,
nested-validation variants and a manual-target execution ledger, compares the
variants, saves Python/SQL/C++ drafts, reopens the project, and verifies retained
preparation/native replay. It fetches no provider and submits no order. Read
`checks` and `passed` in the report; `economic_null_rejected` stays false.

Use a separate persistent state directory, and a new output filename on each
run. The report supplies project, dataset, code and experiment IDs to reopen in
the dashboard or terminal. The six existing product exercises remain in
[`examples/tutorials`](../tutorials/README.md).

To exercise the optional runtime, first explicitly build it in that same state:

```powershell
python -m quantlab --home "build/research-tutorial-state" research-runtime --build
python examples/research/complete_workflow.py --home "build/research-tutorial-state" --with-runtime --output "build/research-tutorial-runtime.json"
```

The build needs an existing Docker Linux engine and network access for the fixed
recipe. The tutorial does not install Docker or change OS settings. The optional
run executes all three languages without network access, verifies every output
artifact, publishes Python JSON with explicitly reviewed **SIMULATED** clocks,
binds the published feature to a native factor fit, and replays the code runs.
Without `--with-runtime`, code is saved as drafts and publication is skipped.
Full image/package and deterministic-output requirements still apply to replay.

For actual source studies, use the shipping/roads/aviation/satellite designs in
the [workbook](../../docs/manuals/TUTORIAL_WORKBOOK.md). Their observed values,
publication vintages, issuer mappings, resolution and usage rights must be
established separately. This runner supplies no real market validation.
