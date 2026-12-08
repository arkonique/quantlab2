# Paper-history browsing

Paper portfolios retain valuation summaries, ledger events and calculation
receipts. **Older** and **Newer** in each history section browse server pages
through all retained rows. Each table shows its position, total and snapshot
revision. **Latest** starts a new snapshot; refreshing or changing the account
also resets paging. A failed request keeps the current page available to retry.

Pages are newest first. Valuations use revision order, events use ledger sequence,
and receipts use their retained insertion order. Equal timestamps do not merge
or reorder rows. Previews remain visible in receipt history without becoming
committed account revisions. Receipt metadata includes its SHA256; existing
account and receipt replay commands remain available.

Each table's first page freezes a verified account revision and receipt boundary. A new
deposit, mark, rebalance or preview does not change subsequent pages in that
snapshot. Start **Latest** to include that activity. Paged rows still pass the
existing ledger and valuation-history integrity checks.

The compatible account-detail response retains its bounded recent arrays;
dashboard tables use the complete paged history. Paging adds no provider requests
and changes no accounting, source rights, execution rules or existing local
account/event capacity limits.

## API and clients

```text
GET /api/paper/accounts/ACCOUNT_ID/history?section=valuations&limit=25
GET /api/paper/accounts/ACCOUNT_ID/history?section=events&limit=25
GET /api/paper/accounts/ACCOUNT_ID/history?section=receipts&limit=25
```

The authenticated response contains `items`, `total`, `offset`, `limit`,
`cursor`, `next_cursor`, `snapshot_revision` and `snapshot_receipt_id`.
Send `next_cursor` with the same account, section and limit for the next older
page. Save page cursors to revisit newer pages. A null next cursor marks the end.
Omit the cursor to start a new snapshot. Page size is an integer from 1 to 100.
Malformed, duplicate or unsupported query parameters reject.

```powershell
python -m quantlab paper-history ACCOUNT_ID --section valuations --limit 25
python -m quantlab paper-history ACCOUNT_ID --section events --limit 25 --cursor CURSOR
```

```python
from quantlab.sdk import LocalClient

client = LocalClient()
page = client.paper_history(account_id, section="valuations", limit=100)
while True:
    for row in page["items"]:
        print(row["revision"], row["equity"])
    if page["next_cursor"] is None:
        break
    page = client.paper_history(account_id, section="valuations", limit=100,
                                cursor=page["next_cursor"])
```

`APIClient` exposes the same method. Cursors are opaque navigation metadata;
they do not grant authentication or authorize changes to an account. Keep
revisiting the same cursor for retries; reusing it does not create a transaction.
The existing `paper-account` detail response remains compatible and bounded.
