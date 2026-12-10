# FDA records and repository activity

These modes extend QuantLab2's existing `openfda` and `github` connectors without adding separate provider entries to the catalog. Both work anonymously against public endpoints, and optional free API keys or personal access tokens can be saved in **Setup → Connections**.

## openFDA records

Select an explicit `mode` on `openfda` to choose the target endpoint:

| Mode | Records | Source date retained as event context |
| --- | --- | --- |
| `drug_labels` | Submitted drug labels and structured sections | Label effective date |
| `drug_events` | Drug adverse-event reports | FDA receipt date |
| `device_events` | Device adverse-event reports | FDA receipt date |
| `device_recalls` | Device recall records | Recall initiation date |
| `food_enforcement` | Food enforcement/recall reports | Report date |
| `drug_enforcement` | Drug enforcement/recall reports | Report date |

Queries accept `limit` from 1 to 100, `skip` from 0 to 25,000, an optional openFDA `search` expression, and an optional `sort` field. Omitting `mode` preserves the existing `drug_enforcement` behavior for backward compatibility, and every snapshot retains original records, provider totals, and explicit pagination metadata.

```json
{"mode":"drug_labels","search":"openfda.brand_name:aspirin","limit":3}
```

For `drug_labels`, structured sections such as `description_text`, `indications_and_usage_text`, `warnings_text`, and `clinical_studies_text` join their original paragraph arrays with two newlines (`\n\n`) so they can be selected directly in [text features](TEXT_FEATURES.md) while keeping the raw paragraph arrays and original JSON intact.

Keep openFDA's material limits in mind when using these datasets in research. Retained event dates do not certify first public release, and missing or invalid provider dates stay unknown while preserving the raw string. Drug labels represent the current submitted document rather than a historical version archive. Adverse-event reports neither measure population incidence nor establish causality, and none of these records implies regulatory approval, clinical efficacy, issuer mapping, or an investment signal. See the official [FDA drug label](https://open.fda.gov/apis/drug/label/) and [device adverse-event](https://open.fda.gov/apis/device/event/) documentation for full schema caveats.

## GitHub repository activity

Select `mode` as `repository`, `commits`, `issues`, or `pulls` along with an exact `repository="owner/name"` identifier; omitting `mode` preserves the existing releases connector.

List modes support `limit` from 1 to 100 and explicit `page` numbers from 1 to 10,000. Commit queries also accept timezone-aware `since` and `until` bounds plus an explicit `sha` or branch name, while issue and pull-request queries accept `state=open|closed|all`. Because GitHub's issues endpoint can return pull requests alongside issues, normalized rows expose `is_pull_request` to keep them distinct.

```json
{"mode":"commits","repository":"microsoft/vscode","limit":10,"page":1}
```

Repository star, fork, and open-issue totals are point-in-time current counters, and mutable issue bodies are recorded as observed at retrieval time rather than backdated to issue creation. Commit timestamps reflect committer metadata rather than verified proof of when code first became public. When a query returns a full page, provenance exposes a next-page *candidate* without claiming to have verified GitHub's `Link` header or complete stream history. Because HTTP redirects remain disabled, renamed repositories require their current canonical `owner/name`. Returned source snippets, URLs, scripts, and attachments are never executed. Refer to GitHub's [Commits REST API documentation](https://docs.github.com/en/rest/commits/commits) for filter details; standard API rate limits and token permissions apply.

## Retention and error handling

Every successful call persists raw response bytes, normalized rows, content hashes, selection parameters, and actual local retrieval and knowledge clocks (`retrieved_at`, `known_from`), while leaving `available_at` unknown. Schema-valid empty pages are stored as zero-row snapshots, whereas HTTP errors, malformed payloads, and provider no-match HTTP error responses fail explicitly rather than turning into silent empty datasets.
