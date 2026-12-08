# News inputs for research

**Direct world and Canadian news feeds** (`news_rss`) fetches selected RSS/Atom
endpoints without a key. The fixed registry contains 1,377 endpoint facts:

- 23 primary publisher routes with a successful bounded XML sample, from 12
  publishers and six declared languages.
- 1,354 additional endpoint facts from the audited World Monitor public source
  catalog. Their upstream commit, path and source hash are retained. They have
  not all been requested or independently checked for current availability,
  publisher identity or usage rights. No World Monitor application code is copied.

Use `{"mode":"feeds","query":"Canada","limit":100,"offset":0}` to find
local registry entries. This mode does not contact publishers. Filters
`categories`, `countries` and `languages` select declared editorial feed metadata;
`WORLD` means global coverage and `UNSPECIFIED`/`unspecified` means the source
catalog did not establish that attribute. They are not automatic article
geocoding, language detection or a claim of complete coverage in a country.

For news, choose explicit IDs, for example:

```json
{"mode":"fetch","feed_ids":["bbc_world","cbc_business","un_en"],"limit":100}
```

Each request selects at most eight feeds, examines at most 200 entries per feed
and returns at most 500 deduplicated articles. Category filters that match more
than eight show selection truncation. `query` filters the fetched titles and
summaries locally; it is not a publisher historical-search endpoint. Publisher
plus canonical URL/reported ID deduplicates overlapping feeds; the first selected
feed supplies the text and all matched feed identities remain linked. Partial
failures and row/selection limits are explicit in coverage metadata. The original
XML and selected feed definition remain in the snapshot. No linked article page
is scraped; RSS summaries are not represented as complete article bodies.

**The Guardian article text** (`guardian`) uses a masked user key against the
official [Content API](https://open-platform.theguardian.com/documentation/).
Requests support `query`, a `section` list, `from_date`, `to_date`, `page`, `limit`
(1–50), `order` and `include_body`. The default includes API-supplied `bodyText`
for custom NLP. Titles, summaries, bylines, section, publication/first-publication
and last-modified fields are retained separately. A request fetches one page and
reports a next page rather than automatically consuming the account quota.

The [developer access terms](https://open-platform.theguardian.com/access/)
currently describe 500 calls/day and one call/second for non-commercial use.
Commercial text mining, sentiment services and other commercial derived use
require the applicable Guardian permission. Possessing a key or a public RSS
address is not blanket redistribution permission. Keep publisher attribution and
review each feed's conditions. The API key goes only to the fixed Guardian host;
it is excluded from retained requests and scrubbed from echoed response data.

## Clocks and custom code

`published_at` and `updated_at` are publisher assertions. `event_time` retains
reported publication when present. Current feed/API text may have changed since
that date. `available_at`, `known_from` and `retrieved_at` therefore use actual
retrieval, with `availability_basis="observed_payload_at_retrieval"` and
`historical_text_version_available_at=null`. This supports prospective snapshots
without backdating today's body text into historical tests. A provider archive
query is not a historical text-vintage archive.

Select saved news snapshots under **Code** to process their normalized `text`,
`body_text` or retained XML/JSON with user Python/SQL/C++. The runtime's NLP
libraries work offline; downloaded pretrained corpora/models are not implied.
Publish derived features with reviewed source clocks, then bind eligible data to
existing validation methods. Neither the connector nor access to more headlines
creates a trading signal or establishes predictive value.
