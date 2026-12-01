# Patch checkout

The BAAABS storefront lives at `/patch/`. The original edition at `/patch/v1/` offers $5 patches in quantities of 1–5. The second edition at `/patch/v2/` offers a $5 single and a fixed three-pack for $10.50 ($3.50 per patch). Both include US shipping. The former `/patch.html` address forwards to the shop.

## Integration

Maintain the displayed offers and Stripe Payment Links in `site/assets/patch-config.js`. Run `node tools/sync-site-config.mjs --write` to regenerate the static storefront. Each purchase button links directly to its hosted checkout, including without JavaScript. Mad Dragon Fire’s original storefront still uses its existing shared configuration and Stripe buy button.

The public links carry the storefront reference `baaabs_patch` or `mdf_patch`. Stripe is authoritative for payment, shipping address and line-item quantity. Checkout may include optional add-ons. The fulfillment worker verifies signed events and records the quantities to pack for each edition. Keep its payment link and price IDs in sync when adding offers.

Run `node --test tests/patch-checkout.test.cjs tests/stripe-fulfillment.test.mjs` and `node tools/sync-site-config.mjs --check` before publishing.
