# Historical US instrument data: source and access audit

Checked **December 6, 2026 (America/Toronto)** against the primary documentation linked below. This audit reviewed documentation and public product/licensing pages; it did not use API keys, call data APIs, create accounts, contact providers, or purchase access. Published prices are a dated reference in USD, not a checkout quote.

## Result and acceptance boundary

Product scope update, December 6, 2026: the user accepted reduced historical
capability and removed this item from the open development gaps. This audit
remains a record of optional data expansions. [Current supported bounds](HISTORICAL_COVERAGE.md).

The reviewed free sources do not establish a complete historical US issue master with all dated aliases, corporate-action consideration, economic terminal outcomes and original publication/correction vintages. More successful listing downloads can improve the saved listing grid; they cannot manufacture the missing evidence classes.

Distinguish these independently testable requirements:

1. The declared market/security-type/date scope has a defensible membership roster, including inactive securities.
2. A permanent security/share-class identity connects dated aliases and lifecycle intervals without joining recycled tickers or different share classes.
3. Relevant actions preserve their economic terms, effective time, knowledge time and any correction/cancellation history.
4. A terminal outcome has source-backed consideration, recovery or explicitly documented missingness; the last traded price is not automatically the final economic payoff.
5. A historical information claim has evidence of what was actually published/available then. A current corrected history downloaded today does not by itself meet this requirement.

Software can enforce these requirements on a bounded, documented research universe. It cannot certify universal coverage from a provider's product name, a large row count, synthetic fixtures, or an importer's own completeness declaration. Unknown terminal values must stay unknown, rather than becoming zero, a last-close liquidation, or an assumed haircut under a factual-data label.

## Free sources: what their documentation supports

| Source | Supported evidence | Boundary |
| --- | --- | --- |
| [Alpha Vantage listing status](https://www.alphavantage.co/documentation/#listing-status) | CSV active/delisted US stock and ETF lists for a requested date after 2010-01-01. | Does not document permanent issue IDs, a full dated alias ledger, terminal returns or original correction vintages. A successful response is a vendor listing snapshot. |
| [SEC EDGAR access/indexes](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) | Free filings/indexes from 1994Q3; accession-level source evidence. SEC discusses post-acceptance corrections and index rebuilding. | SEC explicitly does not guarantee ticker-association accuracy/scope. A filing index is not a complete trading-security universe or a market-price/return feed. |
| [SEC CIK definition](https://www.sec.gov/submit-filings/filer-support-resources/how-do-i-guides/look-central-index-key-cik-number) and [Form 25](https://www.sec.gov/files/form25.pdf) | CIK identifies a filing entity/individual. Form 25 documents legal removal/registration procedures. | CIK is not a permanent instrument ID. Legal listing removal and last trade/economic settlement are separate events. |
| [Nasdaq Symbol Lookup](https://www.nasdaqtrader.com/Trader.aspx?id=symbollookup) | Current official reference data and selected public event information. | Explicitly as of the current trading day. Selected event-data permissions do not establish a full historical archive or cover every separately licensed product. |
| [FINRA OTC Daily List documentation](https://developer.finra.org/docs#query_api-equity-otc_daily_list) and [user guide](https://www.finra.org/sites/default/files/OTCE_Daily_List_User_Guide.pdf) | OTC additions/deletions, old/new symbols and distributions; distinct publication and effective dates. A query API is documented under `otcMarket/otcDailyList`. | OTC/historical OTCBB scope, not all exchange-listed US issues. API credentials and applicable FINRA terms must be checked before enabling. No complete cross-market terminal-return guarantee established. |
| [OpenFIGI permanence](https://www.openfigi.com/about/overview) and [mapping API](https://www.openfigi.com/api/documentation) | Assigned identifiers are not reused and remain accessible after retirement. | Current mapping is not a documented complete historical ticker/universe timeline. Resolve the security from dated evidence before assigning a mapping. |

Nasdaq's [historical Daily List product](https://classic.nasdaqtrader.com/Trader.aspx?id=DailyListPD) has corporate-action history from 1999, but is a subscription/approval product with secured delivery. CUSIP inclusion has additional licensing conditions. Nasdaq's [November 5, 2026 migration announcement](https://www.nasdaqtrader.com/TraderNews.aspx?id=DTN2026-26) describes a future Data Link API/historical table and selected free information before June 30, 2027. It does not specify an available complete free archive today.

## Concrete single-person licensed path

For a single person's **daily US stock/ETF research from 2010 onward**, the most directly documented retail upgrade found in this audit is **Sharadar Prices, Full History**. The current [official plan table](https://sharadar.com/subscribe) lists **$39/month or $299/year**, and includes `tickers`, `stocks`, `funds`, `actions`, `sp500` and descriptions/metrics. A five- or ten-year plan cannot cover the saved 2010-era scope in December 2026. Fundamentals and Investors are not required merely to acquire these master/price/action tables.

The [stock-price documentation](https://sharadar.com/docs/stocks) describes active/delisted prices from December 1997, with raw and adjusted fields. The [master documentation](https://sharadar.com/docs/tickers) supplies permanent per-security/share-class `permaticker` identifiers. [Actions documentation](https://sharadar.com/docs/actions) covers ticker changes, distributions, splits, spinoffs, listing/delisting events and counterparties from January 1998. The [FAQ](https://sharadar.com/docs/faqs) describes different permatickers for separate share classes, ticker-reuse handling and historical listing-venue changes. It also estimates 99% freedom from survivorship bias rather than certifying 100% completeness.

This is a practical master/alias/price/action upgrade, **not a documented one-purchase closure of all strict requirements**. The reviewed schemas do not establish complete final recovery/consideration for every exit or original intraday publication/correction vintages for every historical observation. An acquisition counterparty or delisting reason is not its full cash/share consideration. These checks must remain open for affected instruments until additional evidence is imported.

The [Personal Use License](https://sharadar.com/terms) is for natural persons' personal, non-professional use; commercial/fund/organizational use requires separate permission. It restricts redistribution and requires deletion of covered copies after termination. Confirm the actual license before copying into dashboards, services or mobile clients. Keeping immutable research receipts does not override contractual retention/deletion requirements.

### Exact user action, after adapter review

1. Review the finished import adapter and its validation report, plus the intended research scope. A generic import gate alone is not proof of a provider-specific adapter.
2. If personal-use terms fit, independently choose **Prices -> Full History** on Sharadar's official subscription page, or use an existing authorized entitlement. No purchase is authorized or performed by this audit.
3. Keep the issued API key in QuantLab2 setup's secret field; do not paste it into chat, source files, ordinary parameters or evidence reports. A provider's sample key is not a production entitlement.
4. Export the full `tickers`, `actions`, `stocks` and `funds` tables through the provider's documented [bulk workflow](https://sharadar.com/docs/bulk), or use the documented authenticated table API. Include `sp500` only if index-membership research is intended. Preserve the same-pull master alongside price/action files and document selected date/security scope. `years=full` and explicit date bounds avoid default limited histories.
5. Run identity/alias/lifecycle/action/terminal/vintage validation on the actual files. Do not mark missing terminal or original-vintage evidence satisfied simply because the provider import succeeded. For a strict all-US acceptance scope, obtain written provider coverage details or supplementary evidence before certifying it.

For professional or commercial use, request a suitable Sharadar license/quote instead of buying a personal subscription. The public personal-use price is not an institutional entitlement.

## Other licensed candidates and why they are not automatic closure

| Candidate | Concrete package/access route | Material remaining limits |
| --- | --- | --- |
| Norgate US Stocks Platinum | [Official package comparison](https://norgatedata.com/stockmarketpackages.php): minimum tier with delisted data/back-to-1990 history; $346.50/6 months or $630/12 months. Diamond extends the historical range. | [Official FAQ](https://norgatedata.com/data-package-faq.php) explicitly omits prior ticker/name history and dates, exact historical listing exchange, delisting reason/return/recovery and post-delisting events. Stable `assetid` and daily prices are useful, but do not satisfy this gap's stricter alias/terminal requirements. [Content exclusions](https://norgatedata.com/data-content-tables.php) also constrain delisted security types. |
| Algoseek | [ASID guide](https://algoseek.com/data-docs/equity-reference/algoseek.US.Equity.SecId.Chains.Lookup.pdf) and [security-master endpoint docs](https://algoseek.com/docs/rest-api/reference/endpoint-v-1-data-us-equity-ref-sec-master-get) describe persistent chains and listed/delisted history since 2007. Request an individual dataset quote for ASID, master, announcements, daily OHLC and required actions; compare with its [Equities Research Package](https://algoseek.com/pricing/) at published $2,500/month on a two-year term. | The guide's word `complementary` does not mean free. Sandbox/sample access is separate from full licensing. Original delivery vintages, OTC transitions and economic terminal recoveries require explicit scope confirmation; a security master alone is insufficient. API documentation also contains version/path variants, so use the current contracted endpoint/schema rather than guessed URLs. |
| CRSP US Stock Databases | [Current official product](https://indexes.morningstar.com/research-data-products/crsp-us-stock-databases) and [access page](https://indexes.morningstar.com/research-data-products) provide a subscription inquiry route plus Windows/Linux/flat-file and third-party access. Request stock data with name/identity history, daily prices/returns, distributions and delisting tables; use existing institutional access only if authorized for this use. No public single-person minimum price was established. | Strongest documented terminal-return model among sources reviewed, but even CRSP documents missing delisting returns where evidence is insufficient. Access eligibility, redistribution, historical release vintages and scope must be confirmed. A license is not proof that every economic outcome is known. |

Norgate's [current EULA](https://norgatedata.com/subscribe/eula.php), dated November 29, 2026, also contains specific personal-use, processing-environment and AI-use restrictions. Do not ingest licensed content into an assistant or external service merely because a local Python interface exists.

CRSP's [data descriptions](https://www.crsp.org/crsp_pdf/crsp-us-stock-indexes-databases-data-descriptions-guide-crspaccess/) explain that terminal returns may use off-exchange value or distribution payments and may remain missing. Any import must retain the vendor's missing-value meaning rather than treating a sentinel as a numeric return.

## Assessed free-provider claims

[AltDataFeeds developer documentation](https://altdatafeeds.com/docs) separates free previews from key/pass full queries and exports. Its [split-history product](https://altdatafeeds.com/s/us-equities-corporate-splits-history) describes a bounded compiled snapshot and paid access, while [terms](https://altdatafeeds.com/terms) condition commercial rights on the purchased license. This audit did not substantiate an unrestricted complete free US master, original-vintage archive or terminal-return dataset there. Claimed row counts or an append-only ledger do not supply those missing guarantees.

## Operational conclusion

Free official evidence remains valuable for targeted reconciliation and future collection. A licensed package can substantially improve coverage, but universal completeness and original information vintages require evidence beyond current marketing descriptions. Keep the gate's evidence checks independent, preserve ambiguity/missingness, and certify only the actual documented scope that passes on real authorized inputs. No provider price, key, terminal value or completeness claim should be invented to force a green status.
