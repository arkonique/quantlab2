# Offline Project Reports

Saved revisions in **Research projects** can be exported as self-contained, offline HTML reports suitable for archiving or browser printing to PDF. Open a saved project revision and select **Export saved report** for the HTML document, or **Report manifest** for its canonical JSON evidence manifest. Any historical saved revision can be exported, whereas unsaved editor edits must be saved as a new revision before they appear in a report.

## Included evidence and redaction boundaries

Each report (`quantlab2.research-report.v1`) assembles:

- The saved hypothesis, research notes, assumptions, verified artifact dependency graph, and curated entity mappings.
- Up to 20 linked experiment variants with their scalar outputs, diagnostics, warnings, and parameter identities. Observation arrays inside model parameters are represented by shape/length and SHA-256 content hashes rather than copied verbatim.
- Linked `quantlab2.plot.v1` chart definitions with their dataset hashes, plus eligible retained figures.

Raw provider rows, full dataset byte payloads, script source code, and connection credentials are never embedded in the report. Because user-authored notes, hypotheses, and model parameter names are included verbatim, review project text and settings before sharing a report externally.

## Figures, downloads, and size limits

Displayed figures consist of verified PNG/JPEG outputs from linked research runs alongside bounded static diagrams of finite numeric result arrays (plotted strictly against array index without inferring dates or units). Saved Data Explorer plot definitions are recorded with their source hashes, though arbitrary Explorer canvases are not automatically rasterized—export specific Explorer charts separately if you need a rendered snapshot.

Inert artifact downloads embedded inside the HTML are strictly bounded:

- At most 16 embedded files, 2 MiB per file, and 6 MiB total embedded payload.
- At most 8 displayed PNG/JPEG figures.
- At most 16 MiB for the complete HTML report.

Active SVG and PDF documents are never embedded as inline content, and outputs that exceed these limits remain listed by identity for separate download from their saved research run rather than being silently truncated. No JavaScript, remote fonts, remote images, or network requests are used. The canonical manifest is embedded as inert text and attached as a download with a SHA-256 hash covering all retained evidence, while the rendered HTML carries its own SHA-256 digest.

## SDK, HTTP API, and CLI

Both `LocalClient` and `APIClient` expose `project_report(id, revision=None)`. The authenticated HTTP endpoint is `GET /api/projects/<id>/report?revision=N`, which returns `content`, `sha256`, `filename`, canonical `manifest_json`, parsed `manifest`, `manifest_filename`, and coverage metadata describing any bounded omissions.

```powershell
python -m quantlab project-report PROJECT_ID --revision 2 --output report.html
```

The CLI writes the exact UTF-8 HTML document to `report.html` and the canonical manifest to `report.html.manifest.json`, refusing to overwrite existing files. Report generation verifies every saved dependency offline without executing code, querying providers, or mutating the project, and any integrity verification failure blocks export. An exported report documents saved research evidence—it is neither a statistical proof of predictive skill nor a broker deployment artifact.
