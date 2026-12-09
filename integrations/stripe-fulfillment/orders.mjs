import catalog from "../../site/assets/patch-config.js";
import {Review} from "./ledger.mjs";

export function offers(env) {
  const entries = catalog.editions.flatMap(edition => edition.offers.map(offer =>
    ({key: offer.fulfillmentKey, edition: edition.id, current: true})));
  entries.push({key: "PREVIOUS_PATCH", edition: "v1"});
  return entries.flatMap(({key, edition, current}) => {
    const link = env[key + "_LINK_ID"], price = env[key + "_PRICE_ID"];
    if (!link && !price && !(current && env.STRIPE_MODE === "live")) return [];
    if (!link || !price) throw new Error("Incomplete patch catalog binding");
    return [{link, price, edition}];
  });
}

export class StripeReadError extends Error {
  constructor(status) { super("Stripe read failed: " + status); this.status = status; }
}

export async function stripe(env, path, params = {}) {
  const url = new URL("https://api.stripe.com/v1/" + path);
  for (const [key,value] of Object.entries(params)) url.searchParams.set(key,value);
  const response = await fetch(url.href, {headers: {authorization: "Bearer " + env.STRIPE_RESTRICTED_KEY}});
  if (!response.ok) throw new StripeReadError(response.status);
  return response.json();
}

export async function page(env, path, params, cursor) {
  const data = await stripe(env, path, {...params, limit: 100, ...(cursor && {starting_after: cursor})});
  if (!Array.isArray(data.data) || typeof data.has_more !== "boolean" ||
      (data.has_more && !data.data.at(-1)?.id)) throw new Error("Incomplete Stripe page");
  return {items: data.data, next: data.has_more ? data.data.at(-1).id : null};
}

export async function* all(env, path, params = {}) {
  let cursor;
  const cursors = new Set();
  do {
    const result = await page(env, path, params, cursor);
    cursor = result.next;
    if (cursor && cursors.has(cursor)) throw new Error("Repeated Stripe cursor");
    cursors.add(cursor);
    yield* result.items;
  } while (cursor);
}

export function candidate(session, env) {
  return offers(env).some(offer => offer.link === session.payment_link);
}

export async function verifyOrder(env, id) {
  const path = "checkout/sessions/" + encodeURIComponent(id);
  const session = await stripe(env, path);
  if (session.id !== id || session.object !== "checkout.session" ||
      session.livemode !== (env.STRIPE_MODE === "live")) throw new Review("Session identity or mode mismatch");
  const catalog = offers(env);
  const primary = catalog.find(offer => offer.link === session.payment_link);
  if (!primary) return null;
  if (session.payment_status === "unpaid") return null;
  const amount = session.amount_total;
  if (session.status !== "complete" || session.mode !== "payment" || session.payment_status !== "paid" ||
      session.currency !== "usd" || !Number.isSafeInteger(amount) || amount <= 0 ||
      !/^pi_[A-Za-z0-9_]+$/.test(session.payment_intent)) throw new Review("Inconsistent paid session");

  const intent = await stripe(env, "payment_intents/" + encodeURIComponent(session.payment_intent), {"expand[]":"latest_charge"});
  const charge = intent.latest_charge;
  if (intent.id !== session.payment_intent || intent.livemode !== session.livemode || intent.status !== "succeeded" ||
      intent.currency !== "usd" || intent.amount !== amount || intent.amount_received !== amount ||
      !charge?.id || charge.payment_intent !== intent.id || charge.livemode !== session.livemode ||
      charge.currency !== "usd" || charge.paid !== true || charge.status !== "succeeded" ||
      charge.amount_captured !== amount || !Number.isSafeInteger(charge.amount_refunded) ||
      charge.amount_refunded < 0 || charge.amount_refunded > amount || typeof charge.disputed !== "boolean") {
    throw new Review("Payment Intent or charge mismatch");
  }

  let found = false, quantity = 0, itemCents = 0;
  const counts = {};
  const seen = new Set();
  for await (const item of all(env, path + "/line_items")) {
    if (!item.id || seen.has(item.id)) throw new Error("Missing or repeated line item");
    seen.add(item.id);
    const offer = catalog.find(offer => offer.price === item.price?.id);
    if (!offer || item.currency !== "usd" || !Number.isSafeInteger(item.quantity) || item.quantity < 1) {
      throw new Review("Unrecognized price, currency or quantity");
    }
    if (!Number.isSafeInteger(item.amount_total) || item.amount_total < 0) throw new Review("Invalid line total");
    itemCents += item.amount_total;
    found ||= offer.price === primary.price;
    counts[offer.edition] = (counts[offer.edition] || 0) + item.quantity;
    quantity += item.quantity;
  }
  if (!found || !Number.isSafeInteger(quantity)) throw new Review("Missing primary price or invalid total quantity");

  const shippingCents = session.shipping_cost?.amount_total ?? 0;
  if (!Number.isSafeInteger(shippingCents) || shippingCents < 0 || itemCents + shippingCents !== amount)
    throw new Review("Line items and shipping do not match the paid total");
  const shipping = session.collected_information?.shipping_details ?? session.shipping_details;
  const a = shipping?.address;
  const address = a ? [a.line1, a.line2, a.city, a.state, a.postal_code, a.country].filter(Boolean).join(", ") : "";
  const shippingComplete = Boolean(a?.line1 && a.city && a.country && a.postal_code && (a.country !== "US" || a.state));
  const notes = Object.entries(counts).sort().map(([edition, count]) => edition + " × " + count);
  if (address && !shippingComplete) notes.push("Shipping address incomplete; review before mailing.");
  const review = [];
  if (charge.amount_refunded) review.push("Refund (" + charge.amount_refunded + " cents)");
  if (charge.disputed) review.push("Disputed charge");
  return {session: id, intent: intent.id, amountCents: amount, currency: "usd", paymentStatus: "paid",
    customer: shipping?.name || session.customer_details?.name || "", address, shippingComplete,
    quantity, counts, notes: notes.join(". "), review};
}
