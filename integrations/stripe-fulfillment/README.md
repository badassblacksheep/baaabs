# BAAABS Stripe → Fulfillment Ledger integration

Worker deployed at `https://baaabs-stripe-fulfillment.maddragonfire.workers.dev/stripe/webhook`. Verify Stripe delivery and the ledger before retiring Gmail monitoring. The live BAAABS ledger is:
https://docs.google.com/spreadsheets/d/1WTzo6wRm4YWE5p0yUoUo3GgoDcI8kljbQF684JBVIFA/edit

## Invariants

- Stripe is authoritative for payment status and paid quantity.
- The owner's explicit mailing confirmation is authoritative for fulfillment.
- Never infer a shipment from a successful payment.
- Never treat a webhook alone as proof of delivery.
- Keep manually confirmed shipments unmatched until their Stripe IDs are verified.
- Idempotency key: Stripe Checkout Session ID; additionally persist event IDs for auditing.
- Reconciliation must retrieve paid Checkout Sessions from Stripe and identify missed events.

## Recommended implementation

Deploy a Cloudflare Worker (or equivalent server-side endpoint) under a dedicated endpoint. The static GitHub Pages site must never hold Stripe or Google credentials.

1. Receive Stripe `checkout.session.completed` and `checkout.session.async_payment_succeeded`.
2. Verify the `Stripe-Signature` header against the exact raw request body using the endpoint signing secret and enforce timestamp tolerance.
3. Require `payment_status === "paid"`; optionally fetch the Checkout Session and line items using a restricted server-side Stripe key to determine actual patch quantities. Do not assume quantity 1 for multi-item purchases.
4. Extract customer/shipping information from Checkout Session fields, respecting which fields are present. Avoid exposing private shipping addresses in logs.
5. Upsert the matching row in the BAAABS Google Sheet by Checkout Session ID, never blindly append on retries.
6. Preserve existing `Mailed` statuses and owner-confirmed fulfillment dates during payment reconciliation.
7. On success return HTTP 2xx. On transient Google Sheets errors return non-2xx so Stripe retries.
8. Notify the owner only for newly paid, deduplicated orders. Avoid duplicate notifications.
9. Run periodic reconciliation against Stripe to catch missed webhook deliveries and refund/chargeback updates.

## Credentials / deployment prerequisites

- Cloudflare Worker deployment access (or another server runtime).
- Stripe webhook endpoint registration and its `whsec_...` signing secret.
- Restricted Stripe API key scoped to Checkout Sessions / line items (and relevant payment/refund reads for reconciliation).
- A Google service account with edit access to the ledger, or a securely authorized Google OAuth connection.
- Store all secrets in the runtime's secret manager, not in this repository, commits, or chat.

## Worker configuration

Deploy from this directory using Wrangler. Set the encrypted Worker secrets
`GOOGLE_SERVICE_ACCOUNT_JSON`, `STRIPE_RESTRICTED_KEY` (Checkout Sessions Read),
and `STRIPE_WEBHOOK_SECRET`. The Worker rejects deliveries until all are configured.

The Worker checks the headers and existing Checkout Session IDs, then adds a unique
named range for the session and appends its row in one atomic Sheets request. Keep
the `baaabs_` named ranges. Further events leave owner-edited rows intact. Missing
addresses are flagged in Notes. Quantity counts physical patches across the configured v1 and v2 prices, including checkout add-ons. Notes record the packing count for each edition.

For sandbox verification use a separate Worker, sandbox payment link and price,
signing secret, restricted test key, and a test ledger with matching headers.
Set `STRIPE_MODE=test`, `LEDGER_ID`, `ORDERS_SHEET_ID`, `PATCH_LINK_ID`, and
`PATCH_PRICE_ID` for that deployment. Test mode rejects the production ledger.
Run `node --test tests/stripe-fulfillment.test.mjs` from the repository root.
See the live alert and reconciliation flow below.

## Ledger schema

`Orders & Fulfillment`: Order ID | Customer | Quantity | Amount USD | Payment Status | Fulfillment Status | Date Mailed | Carrier | Tracking | Shipping Address | Stripe Payment ID | Source | Notes

`Operating Rules` documents the source-of-truth policy.

## Live order alerts and recovery

The signed Stripe webhook writes paid orders to **Orders & Fulfillment**. A separately scheduled hourly ChatGPT task reads live Stripe Checkout Sessions and their line items, checks the ledger and repairs missing orders. Both writers use the same session marker. Reconciliation checks the Payment Intent as a second identity and preserves mailing fields. At checkout volume beyond a complete paginated scan per run, introduce a stored cursor and retain a periodic full audit.

**Order Alerts** derives a row from each paid order. Each alert channel has its own state. **Alert Receipts** records the Checkout Session, channel, outcome, UTC time and supporting reference. An attempt leaves the order pending. A later observed ChatGPT result or a verified inbox message can close the corresponding channel. A known historical order can be explicitly baselined during installation without claiming an old alert was delivered. Keep both tabs private.

**Scan health** shows the last completed Stripe comparison in UTC. A separate three-hour check raises an incident for a stale primary scan or an overdue order alert. During a Sheets outage the order monitor can alert from Stripe, then repair the spreadsheet and receipts when it returns. During a ChatGPT outage the webhook and Sheet queue continue accepting orders. ChatGPT publication and device push receipt are distinct; an uncertain send can be repeated with the same payment reference.

### Recovery requests

`alert-ledger.mjs` builds native Sheets requests. Supply private input via stdin, inspect the batch and submit it through an authorized Sheets client. The helper does not store credentials or send alerts. For an install on a fresh ledger use unused sheet IDs and an explicitly reviewed list of historical session IDs. A current ledger already containing the alert tabs needs no installation.

```sh
node integrations/stripe-fulfillment/alert-ledger.mjs < private-input.json
node --test tests/stripe-fulfillment.test.mjs tests/patch-order-recovery.test.mjs
```

| Action | Arguments in the JSON `args` array |
| --- | --- |
| `install` | One object containing `queueId`, `receiptId`, optional `historicalIds`, ISO UTC `utc` and optional `emailEnabled`. Enable email only after configuring an authorized sender and recipient. |
| `repair` | Orders tab ID, header values, existing unformatted rows, verified patch order. The order contains `session`, `intent`, `paymentStatus`, `currency`, `quantity`, `amountCents`, `customer`, `address` and `notes`. Verify live mode, eligible price and link, refund status and physical quantity in Stripe before passing the order. |
| `receipt` | Receipts tab ID, session ID, channel, outcome, UTC time, evidence. Use `ChatGPT / Published` for an observed chat result, `Email / Inbox verified` for a destination inbox message, and `Cutover / Known at cutover` for an explicit historical baseline. |

The envelope is `{"action":"repair","args":[...]}`. Re-read both Stripe identifiers after an ambiguous write. An identical replay returns an empty request list. A conflicting identity or amount requires review. Stop if a named marker exists but the expected row is missing. Investigate the ledger history before removing any marker.
