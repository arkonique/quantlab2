# Paper-history browsing

Paper accounts retain three append-only audit streams—valuation summaries, ledger events, and calculation receipts—that can be paginated server-side without loading an entire account history at once. In **Tools → Paper portfolios**, each history table displays the current row slice, total retained count, and pinned snapshot revision, with **Older** and **Newer** controls to step through the stream. Selecting **Latest** (or refreshing or switching accounts) opens a fresh snapshot and resets pagination to the first page. If a page request fails, the current table stays intact so you can retry without losing your place.

Rows are always returned newest first: valuations follow revision order, events follow ledger sequence, and receipts follow retained insertion order. Equal timestamps are never merged or reordered. Uncommitted rebalance previews remain visible in receipt history without advancing the account's committed revision, and every receipt carries its SHA-256 digest so existing account and receipt replay commands continue to work unchanged.

Loading the first page of a history table pins a verified account revision and receipt boundary. Deposits, withdrawals, marks, rebalances, or new previews recorded afterward do not shift subsequent pages inside that snapshot; choose **Latest** to pull newer activity into view. Every paged row still passes the ledger and valuation-history integrity checks enforced on full-account replays.

The existing `paper-account` detail endpoint keeps its bounded recent arrays for backward compatibility, while the desktop tables query the complete paged history. Pagination adds no external provider requests and leaves accounting rules, data-rights enforcement, execution constraints, and local account/event capacity limits unchanged.

## HTTP API, CLI, and Python SDK

Three authenticated endpoints serve paginated history for a given account:

```text
GET /api/paper/accounts/ACCOUNT_ID/history?section=valuations&limit=25
GET /api/paper/accounts/ACCOUNT_ID/history?section=events&limit=25
GET /api/paper/accounts/ACCOUNT_ID/history?section=receipts&limit=25
```

Each response returns `items`, `total`, `offset`, `limit`, `cursor`, `next_cursor`, `snapshot_revision`, and `snapshot_receipt_id`. To request the next older page within the same frozen snapshot, pass `next_cursor` along with the same `ACCOUNT_ID`, `section`, and `limit`. Retain earlier cursors if you need to step back toward newer pages, omit `cursor` to open a new snapshot at the current head, and stop when `next_cursor` is `null`. Page `limit` must be an integer between `1` and `100`; malformed, duplicate, or unsupported query parameters are rejected.

From the CLI:

```powershell
python -m quantlab paper-history ACCOUNT_ID --section valuations --limit 25
python -m quantlab paper-history ACCOUNT_ID --section events --limit 25 --cursor CURSOR
```

From Python (`LocalClient` and `APIClient` share the same interface):

```python
from quantlab.sdk import LocalClient

client = LocalClient()
page = client.paper_history(account_id, section="valuations", limit=100)
while True:
    for row in page["items"]:
        print(row["revision"], row["equity"])
    if page["next_cursor"] is None:
        break
    page = client.paper_history(
        account_id,
        section="valuations",
        limit=100,
        cursor=page["next_cursor"],
    )
```

Cursors are opaque navigation tokens—they neither grant authentication nor authorize mutations on an account. Reusing the same cursor to retry a failed read is idempotent and never records a transaction. For account creation, trading, rebalancing, and monitoring workflows, see [Paper portfolios and local monitoring](PAPER_PORTFOLIOS.md).
