# Patch order ingestion and push notifications — specification

Status: proposed extension of the existing Stripe fulfillment integration
Date: 2026-12-09

## Objective

Make successful BAAABS patch purchases visible to the owner promptly without
depending on Gmail, ChatGPT authentication, or hourly polling for primary
order ingestion. Keep Stripe authoritative for money, the private fulfillment
ledger authoritative for owner-entered shipping state, and reconciliation
independent of notification delivery.

This specification extends [the existing worker](README.md) and
[storefront checkout](../../STRIPE_CHECKOUT.md). The README documents a deployed
Cloudflare Worker; its current production health and Stripe endpoint
subscriptions are not established by this specification.

## Architecture

```mermaid
flowchart TD
    S[Stripe Checkout] --> W[Signed webhook endpoint]
    W --> Q[Durable ingestion / retry]
    Q --> V[Verify paid patch order]
    V --> L[Atomic fulfillment ledger commit]
    V --> A[Owner alert eligibility]
    S --> P[Native Stripe mobile push]
    R[Hourly independent reconciliation] --> S
    R --> L
    R --> A
    A --> C[Event-only ChatGPT feed]
    S --> X[Refund / dispute review]
```

Use the existing Worker rather than deploying a competing ledger writer.
Prefer native Stripe iOS payment notifications for immediate awareness;
they may include unrelated Mad Dragon Fire payments and are not evidence
of a BAAABS-specific notification or receipt. The webhook processes orders
without waiting for the mobile application or ChatGPT. The scheduled
monitor supplies independent recovery and BAAABS-specific exceptions.

## Functional requirements

### FR-01 — Event intake

- Register the existing HTTPS endpoint for `checkout.session.completed`,
  `checkout.session.async_payment_succeeded`, `charge.refunded`, and
  `charge.dispute.created`. Consider dispute lifecycle updates for review
  resolution. Confirm subscriptions in the live Stripe account.
- Verify the Stripe signature against the unmodified request body and
  endpoint secret with timestamp tolerance. Reject invalid signatures and
  isolate sandbox events from production.
- Acknowledge with HTTP 2xx only after durable acceptance (or successful
  processing if no durable queue exists). If introducing a queue, retain
  retryable work until processing succeeds; alert on dead-lettered work.
  Without a queue, return non-2xx on transient processing failures so Stripe
  can retry. Do not acknowledge and discard failed work.
- Handle duplicated, concurrent, delayed and out-of-order events.
  Event IDs are diagnostic identifiers, not the business idempotency key.
  Do not assume Stripe retries guarantee permanent delivery.

### FR-02 — Payment and item verification

- Accept only completed, live, successful USD BAAABS patch purchases from
  the Mad Dragon Fire Stripe account. A completed but unpaid Checkout Session
  is not a paid order; delayed payment success must be processed separately.
- Retrieve the canonical Checkout Session, Payment Intent and every page
  of line items. Verify successful payment, currency, total paid including
  tax, and recognized patch offer/price IDs. Flag inconsistent or ambiguous
  records rather than inferring facts.
- Include historical and current v1/v2 offers and subsequently verified
  storefront offers. Derive offer mapping from the existing worker and
  `site/assets/patch-config.js`; do not create an independent price catalog.
  Include eligible checkout add-ons. Pack price quantity is already the
  number of physical patches; do not multiply it again.
- Store physical quantities by edition, total quantity, actual paid cents,
  session ID, Payment Intent ID, customer and available shipping fields.
  Missing shipping information is an exception, not grounds to discard
  an otherwise paid order. Never guess a shipping address.
- Refunds (including partial refunds), disputes and conflicting payment
  status require explicit review. Preserve the original payment record
  and owner-entered shipping state; never infer mailing or reshipping.

### FR-03 — Atomic fulfillment persistence

Preserve the existing thirteen-column Orders & Fulfillment schema and
its existing tab ID (685135190). Session ID is column A; Payment Intent
ID is column K. Compare both before inserting.

For session ID s, use the following exact named-range marker:

    key = "baaabs_" + lowercase_hex(SHA256(UTF8(s)))

In one Google Sheets spreadsheets.batchUpdate, add the named range with
both name and namedRangeId equal to key, scoped to A1 of the orders tab,
and append the corresponding row. A new paid order starts as Awaiting
fulfillment. Write verified shipping data and packing notes according to
the existing schema. Do not modify commercial terms or the spreadsheet
layout as part of this work.

A duplicate marker or ambiguous network response is not proof of a
successful write. Reread and verify both IDs and the expected payment
fields. A legacy row matching the Payment Intent, conflicting IDs,
duplicate rows, or a marker without a matching row is a review exception,
not permission to append another order. Preserve all existing owner
fulfillment status, dates, carrier, tracking and notes. Never mark mailed
without explicit owner confirmation.

### FR-04 — Owner notifications

- Enable Stripe Dashboard mobile payment notifications for the Mad Dragon
  Fire account on the owner's iPhone; verify configuration on-device.
  Stripe native notifications are a separate channel, not a BAAABS
  fulfillment or ChatGPT publication receipt.
- Keep BAAABS-specific ChatGPT alerts event-only. Assess each paid order
  independently of its age, ledger presence, shipment state or a previous
  write failure. A Sheets outage must not suppress a first verified alert.
- Include buyer, edition and physical count, actual USD paid, shipping
  availability, abbreviated unique payment reference and ledger-write
  outcome. Link the private ledger for the address; do not expose shipping
  addresses in public logs, source code or public site assets.
- Do not send buyer messages or enable backup email without authorization.
- Do not repeat already-published alerts, unchanged blockers, no-change
  summaries or heartbeats. Report a new actionable discrepancy or materially
  changed outage once, and retry recovery on schedule.
- Do not implement a custom push provider unless native Stripe push proves
  inadequate. A custom provider would require its own durable outbox,
  idempotency and delivery-evidence contract. Do not assume an arbitrary
  webhook can post into a ChatGPT conversation.

### FR-05 — Alert evidence

Retain the existing Order Alerts derived ChatGPT state (E) and backup
email state (F), and Alert Receipts tab (186305302) schema:
Checkout Session | Channel | Outcome | Recorded UTC | Evidence.

- The seven preexisting Cutover / Known at cutover records establish the
  historical baseline; they do not establish delivery. Keep historical
  payment references in the existing private monitor configuration.
- Before publishing a pending alert, inspect actual previous task outputs
  for the unique reference. Record ChatGPT / Published only after observing
  matching published output and its actual message/chat/result reference
  and UTC. A completed run, a ledger row, an attempt, or a promise is not
  publication evidence; device delivery remains unknown.
- Record ChatGPT / Attempt immediately before publishing, with UTC and
  stable reference. An attempt is not a publication receipt. If publication
  cannot be verified, keep pending and retry after 24 hours with the same
  reference; tell the owner once that previous publication is unconfirmed.
- Append receipts atomically with unique named ranges scoped to the receipt
  tab, using name and namedRangeId:

      "baaabs_alert_" + lowercase_hex(SHA256(UTF8(sessionID + "|" + channel + "|" + outcome)))

  On ambiguous writes, reread the receipt and evidence. Preserve the
  first Attempt receipt for this key; track later retry attempts in separate
  durable attempt history without replacing the original receipt.
- During Sheets outages use the verified Stripe records, fixed historical
  baseline and actual prior outputs; repair ledger and receipt journal
  after recovery. Do not claim publication if output history is inaccessible.

### FR-06 — Independent reconciliation and health

Every hour independently enumerate all completed Checkout Sessions from
shop launch, following every page, and every line-item page for each
eligible session. Compare against the ledger by both identifiers,
regardless of the webhook or prior alerts. Repair missing rows using FR-03;
surface conflicts, refunds, disputes and ambiguous payments for review.
Do not declare a complete check when Stripe access, pagination, required
verification, or ledger comparison fails.

Only after a complete comparison update Order Alerts A2 (UTC date serial),
C2 (eligible paid sessions checked) and D2 (unresolved discrepancies).
Preserve the formula in B2. Retain the last successful comparison time
through outages. Monitor ingestion failures and stale successful
reconciliation independently of order alerts.

Gmail is optional evidence, never a prerequisite or a complete order
stream. Do not repeatedly report known missing Gmail notifications.

## Security and operations

Keep signing secrets, restricted Stripe API keys and Google credentials
in the server-side secret manager. Grant least-privilege access to required
Stripe reads and the private ledger. Never place credentials, customer
addresses, raw payment payloads or receipt history in the public GitHub
repository or Pages build. Redact logs. Separate test and live endpoints,
keys, offers and spreadsheets. Rotate credentials and verify endpoint
health after rotation. No static-site browser code may write the ledger.

## Acceptance criteria

| Test | Required result |
| --- | --- |
| Invalid signature / test event at live endpoint | No production write or paid alert |
| Completed unpaid session | No paid row or alert until verified success |
| Paid v1, v2 single, v2 pack and mixed/add-on order | Correct physical counts and actual USD total |
| Paginated sessions and line items | All eligible orders and quantities accounted for |
| Concurrent webhook and reconciler; duplicate deliveries | Exactly one order row; owner fields unchanged |
| Sheets timeout after commit | Reread confirms both IDs; no duplicate append |
| Legacy intent match or conflicting IDs | Explicit review, no speculative repair |
| Sheets unavailable before first alert | Verified order alert still eligible; retry persistence |
| Missed webhook | Hourly scan repairs missing order |
| Refund/dispute | Review exception; fulfillment unchanged |
| Pending alert already present in ledger or mailed | Alert independently evaluated |
| Prior actual published alert | No repeat; evidence-backed receipt |
| Attempt without publication evidence | Pending, controlled 24-hour retry |
| No new order or actionable change | No ChatGPT output |
| Stripe unavailable | One actionable outage report; last-success timestamp unchanged |

Run the existing Stripe fulfillment and patch-checkout tests and add
regression tests for new behavior. Exercise the above failure cases in
sandbox, then verify production endpoint delivery, one real eligible
payment's ledger insertion, and native iPhone push separately. Do not
manufacture production orders or mark existing orders mailed to test.

## Rollout

1. Audit the current worker, webhook subscriptions, credentials, ledger
   idempotency and scheduled monitor against these requirements.
2. Enable native Stripe push and verify the owner's account settings.
3. Close worker/reconciler gaps, test in sandbox, and verify live ingestion.
4. Keep hourly independent reconciliation; retire Gmail polling only
   after live ingestion is verified. Do not disable existing alerting
   until the replacement path is proven.

No implementation, account setting change, credential rotation or
production deployment is authorized merely by recording this spec.

## References

- [Stripe webhooks](https://docs.stripe.com/webhooks)
- [Checkout fulfillment](https://docs.stripe.com/checkout/fulfillment)
- [Stripe Dashboard webhook settings](https://dashboard.stripe.com/webhooks)
- [Stripe Dashboard for iOS](https://apps.apple.com/us/app/stripe-dashboard/id978516833)
- [Google Sheets batch requests](https://developers.google.com/workspace/sheets/api/guides/batch)
