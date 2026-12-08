# FDA records and repository activity

These modes extend the existing `openfda` and `github` sources. They do not add
provider names to the catalog count. Both support anonymous public requests;
optional free keys/tokens belong in masked connection setup.

## FDA

Choose an explicit `mode`:

| Mode | Records | Source date retained as event context |
|---|---|---|
| `drug_labels` | Submitted drug labels and structured sections | Label effective date |
| `drug_events` | Drug adverse-event reports | FDA receipt date |
| `device_events` | Device adverse-event reports | FDA receipt date |
| `device_recalls` | Device recall records | Recall initiation date |
| `food_enforcement` | Food enforcement/recall reports | Report date |
| `drug_enforcement` | Drug enforcement/recall reports | Report date |

Requests accept `limit` from 1 to 100, `skip` from 0 to 25,000, an optional FDA
`search` expression and optional `sort`. Original records, result totals and
explicit pagination remain in the snapshot. No mode keeps the existing drug
enforcement request behavior for backward compatibility.

```json
{"mode":"drug_labels","search":"openfda.brand_name:aspirin","limit":3}
```

Drug label sections such as `description_text`, `indications_and_usage_text`,
`warnings_text` and `clinical_studies_text` join the corresponding original
paragraph array with two newlines. Select those named fields in
[text features](TEXT_FEATURES.md); the original array and raw response remain
available for inspection.

The date context above does not establish first public release. Invalid or
missing source dates remain unknown while their original values are retained.
Label text is the current submitted record, not a historical text-version
archive. Adverse reports do not establish incidence or causality. Records do not
automatically establish regulatory approval, clinical effectiveness, an issuer
mapping or an investment signal. These are material interpretation limits of
the [FDA label](https://open.fda.gov/apis/drug/label/) and
[device-report](https://open.fda.gov/apis/device/event/) datasets.

## GitHub

Choose `mode=repository`, `commits`, `issues` or `pulls`, with an exact
`repository=owner/name`. Omit the mode to use the existing releases adapter.

List modes accept `limit` from 1 to 100 and explicit `page` from 1 to 10,000.
Commit queries also accept timezone-bearing `since`/`until` and an explicit
`sha` or branch. Issue and pull-request queries accept `state=open|closed|all`.
Issue pages can contain pull requests; `is_pull_request` distinguishes them.

```json
{"mode":"commits","repository":"microsoft/vscode","limit":10,"page":1}
```

Repository stars, forks and open-issue counts are current counters. Mutable
issue text is observed at retrieval; it is not backdated to the issue's creation
time. Commit dates are committer assertions, not evidence of when code first
became public. A full page exposes a next-page *candidate*; this adapter does not
claim to have verified the provider's Link header or a complete historical
stream. Renamed repositories may need their canonical owner/name because
redirects remain disabled. No code, URLs, scripts or attachments from returned
records are executed.

See the official [commit API](https://docs.github.com/en/rest/commits/commits)
for filter semantics. Provider quotas and token permissions still apply.

## Retention and failures

Each successful request saves source data, normalized rows, hashes, explicit
selection and actual retrieval/knowledge clocks. `available_at` stays unknown.
A schema-valid empty page can be retained as zero rows. HTTP failures, malformed
schemas and provider no-match HTTP errors remain failures; they are not silently
converted into an empty successful dataset.
