# BAAABS patch fulfillment

Stripe Checkout sends signed events to the existing Cloudflare Worker at `https://baaabs-stripe-fulfillment.maddragonfire.workers.dev/stripe/webhook`. The Worker records paid orders in the [private fulfillment ledger](https://docs.google.com/spreadsheets/d/1WTzo6wRm4YWE5p0yUoUo3GgoDcI8kljbQF684JBVIFA/edit). Only the owner confirms mailing, delivery, dates, carrier, tracking and shipping notes.

## Payment verification and recovery

Subscribe the existing Mad Dragon Fire endpoint to `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `charge.refunded` and `charge.dispute.created`. Checkout and risk events enter the same durable coordinator. The handler verifies the timestamp and signature over the original bytes, then retrieves the Session, Payment Intent with its charge, and every line-item page. A transient failure returns HTTP 503. A verified conflict is recorded for review. Duplicate events repeat the business identity check.

Current offers carry their fulfillment binding names in `site/assets/patch-config.js`. Wrangler supplies the corresponding link and price IDs and the previous v1 pair. Configure both IDs when verifying a new offer. A pack quantity already counts physical pieces. Unknown prices, inconsistent USD amounts, partial or full refunds, and disputed charges require review. Preserve existing payment and shipping records. A paid order missing an address has packing notes and starts in **Awaiting fulfillment**. A missing row for a refunded or disputed payment is held for review.

The orders tab keeps its original thirteen columns. The writer compares A and K, quantity, amount and payment status. It atomically adds the SHA-256 session marker and appends the row. A lost response or duplicate marker triggers a fresh comparison. An orphan marker, legacy intent-only match or duplicate row requires investigation before repair.

The hourly Cron Trigger starts an independent full account scan through all completed sessions up to its start time. Durable Object alarms checkpoint one page or one eligible session at a time. Each scan rechecks payments regardless of webhook or previous alert state, detects paid ledger rows missing from Stripe, and repairs eligible missing rows. Only a completed comparison advances Order Alerts A2, C2 and D2. B2 and the derived E/F columns are preserved. Public `GET /health` returns only `ingestionFailed`, `scanFailed` and `stale`. A degraded or never-completed scan returns 503. Check this independently of order notifications.

## ChatGPT and native push

The existing hourly **BAAABS New Patch Orders** task owns ChatGPT publication. It compares Stripe and Sheets independently and inspects actual prior task outputs. The task's private configuration holds the seven historical exceptions and a separate private, revision-checked attempt history. Gmail and the iOS app have no role in creating an order. Keep current monitoring during rollout.

An authenticated monitor can also use `POST /monitor` with `Authorization: Bearer <MONITOR_TOKEN>` from a secret-enabled runtime. An absent token disables this route. Each new verified order is saved privately before the Sheets request. Its notice contains buyer, edition counts, amount, shipping availability, stable reference and ledger outcome. Addresses remain in the ledger. Keep monitor responses private.

| Request action | Consumer behavior |
| --- | --- |
| `list` | Follow every `next` cursor, including pages with empty `items`. Use `reviews: true` to read outstanding review cases. Compare each issue with prior task outputs and report a material change once. |
| `attempt` | Inspect actual prior outputs first, including earlier payment-reference formats, plus the private cutover baseline. Send `session` and the notice's `reference` immediately before publishing. Publish the returned `message` only for a `publish` response. Suppress a `silent` response. Add the one-time unconfirmed notice only when requested. |
| `published` | Supply `session`, actual observed `outputText`, its `outputRef` and `outputUTC`. The consumer must verify the output belongs to this task and contains the matching published order. When history is inaccessible, leave the order pending. |

The first Attempt and first evidence-backed Published receipt each have a deterministic named range on the receipts tab. Later attempts are separate durable records. An uncertain attempt can be retried after 24 hours using the same reference. The coordinator repairs pending receipts after Sheets recovers. For the direct Stripe/Sheets task path, record each attempt in its private history and preserve the first Attempt receipt. Run completion alone cannot acknowledge an alert. Keep buyer messaging and backup email off.

Enable native push on the owner's iPhone for Mad Dragon Fire in Stripe Dashboard under the merchant icon → Global settings → Notification settings, and allow notifications in iOS. Confirm receipt separately on an actual payment. [Stripe mobile notification settings](https://support.stripe.com/questions/enabling-notifications-on-the-stripe-dashboard-mobile-app)

## Deployment and checks

1. Use the existing production Worker and Durable Object namespace. For sandbox use a separate Worker name, namespace, Stripe sandbox key and offers, endpoint signing secret, and test ledger. Copy the Wrangler configuration outside the repository for sandbox overrides. Set `STRIPE_MODE=test`, replace `LEDGER_ID`, the three tab IDs and every offer binding, and point `main` at this checkout's `worker.mjs`. Test mode rejects the live ledger.
2. Store `STRIPE_WEBHOOK_SECRET`, `STRIPE_RESTRICTED_KEY` and `GOOGLE_SERVICE_ACCOUNT_JSON` in Cloudflare secrets. Grant the Stripe key reads for Checkout Sessions, line items, Payment Intents and charges. Grant the Google service account edit access only to the intended spreadsheet. To enable private monitor access, provision the same random secret of at least 32 characters as `MONITOR_TOKEN` in the Worker and the monitor's secure runtime. Never put it in a prompt, URL or public site file.
3. Run the checks below from the repository root. Deploy the sandbox configuration first. Exercise signed success and delayed payment, replay, partial refund, dispute and Sheets failure there. Inspect the order, receipts and health after a full scan. Verify the production restricted key has the additional read scopes before promoting.
4. Deploy with `wrangler deploy --config integrations/stripe-fulfillment/wrangler.toml` from an authenticated Cloudflare environment. Confirm the hourly trigger, all four Stripe subscriptions, successful signed delivery and one naturally occurring payment written exactly once. Check native iPhone delivery separately. Keep Gmail fallback until live ingestion is proven.

```sh
node --test tests/stripe-fulfillment.test.mjs tests/patch-order-recovery.test.mjs tests/patch-checkout.test.cjs
node tools/sync-site-config.mjs --check
wrangler deploy --dry-run --config integrations/stripe-fulfillment/wrangler.toml
```

For private recovery, `node integrations/stripe-fulfillment/alert-ledger.mjs` accepts a JSON object on stdin with `action` and positional `args`. It prints a Sheets batch for an authorized client. Use `repair` with the orders tab ID, existing headers, unformatted rows and verified order. Use `receipt` with the receipts tab ID, Session ID, channel, outcome, recorded UTC and evidence. The `install` action sets up a fresh test ledger's alert tabs. The existing production ledger already has them. Never store private input or generated requests in Git.
