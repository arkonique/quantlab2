# Offline project reports

In **Research projects**, save a revision, then choose **Export saved report**.
The HTML report opens offline and can be printed to PDF by the browser. **Report
manifest** downloads its canonical evidence manifest. Historical saved revisions
can be exported; unsaved editor changes are not included.

The report contains the saved hypothesis and notes/assumptions, verified artifact
graph and entity mappings, up to 20 linked experiment variants with scalar
results, diagnostics and parameter identities, linked plot definitions and
eligible retained figures. Model observation arrays are represented by length
and content hash. Raw provider rows, dataset bytes, source code and connection
credentials are not added. Review project text and settings before sharing.

Figures are verified PNG/JPEG outputs from linked research runs, plus bounded
static diagrams of finite numerical result arrays. Array diagrams use array
index; they do not infer dates or units. Saved explorer definitions are included
with their data hashes, but arbitrary explorer plots are not automatically
rasterized. Export a particular explorer view separately when needed.

Bounded inert output downloads are included inside the HTML: at most 16 files,
2 MiB each and 6 MiB total, including at most eight displayed PNG/JPEG figures.
Other outputs are listed by identity and remain downloadable from their saved
research run. Active SVG/PDF content is not embedded. The report is limited to
16 MiB; evidence beyond its bounds is identified or rejected, not silently
represented as complete. The canonical manifest is embedded as inert text and a
download; its SHA-256 binds the retained evidence. The returned HTML has its own
SHA-256. No scripts, remote fonts, remote images or provider requests are used.

Both SDK clients expose `project_report(id, revision=None)`. The authenticated
endpoint is `GET /api/projects/<id>/report?revision=N`. It returns `content`,
`sha256`, `filename`, the canonical `manifest_json` and its parsed `manifest`,
`manifest_filename` and bounded coverage metadata.

```powershell
python -m quantlab project-report PROJECT_ID --revision 2 --output report.html
```

The command writes the exact UTF-8 HTML and `report.html.manifest.json`, preserving
existing files. Report generation verifies saved dependencies and never runs
code, fetches sources or changes the project. An integrity failure blocks export.
This report is research evidence, not a claim of predictive value or a broker
deployment package.
