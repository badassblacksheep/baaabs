import {Review} from "./ledger.mjs";

export const DAY = 24 * 60 * 60 * 1000;

// This journal lives in the private coordinator. The authenticated monitor
// inspects its actual ChatGPT outputs; the Worker never publishes to ChatGPT.
export async function rememberOrder(storage, order) {
  const key = "notice:" + order.session;
  const prior = await storage.get(key);
  let reference = prior?.reference;
  if (!reference) {
    const raw = order.intent.slice(3);
    for (let length = Math.min(12,raw.length); length <= raw.length; length++) {
      const ref = length === raw.length ? order.intent : "pi_…" + raw.slice(-length);
      const owner = await storage.get("reference:" + ref);
      if (owner && owner !== order.session) continue;
      await storage.put("reference:" + ref, order.session);
      reference = ref;
      break;
    }
    if (!reference) throw new Error("Payment reference collision");
  }
  // Do not copy mailing addresses, raw Stripe payloads or buyer email to this feed.
  const notice = {session:order.session, intent:order.intent, customer:order.customer,
    counts:order.counts, quantity:order.quantity, amountCents:order.amountCents,
    shippingAvailable:order.shippingComplete, reference, ledger:prior?.ledger || "pending",
    review:order.review};
  await storage.put(key, notice);
  return notice;
}

export async function flushReceipts(storage, ledger, session) {
  for (const outcome of ["Attempt", "Published"]) {
    const key = "unsynced:" + session + ":" + outcome;
    const receipt = await storage.get(key);
    if (receipt) {
      await ledger.saveReceipt(receipt);
      await storage.delete(key);
    }
  }
}

function orderSummary(notice) {
  const editions = Object.entries(notice.counts).sort().map(([edition,count]) => edition + " × " + count).join(", ");
  return "Paid patch order " + notice.reference + "\n" + (notice.customer || "Buyer name unavailable") + " · " +
    editions + " (" + notice.quantity + " total) · $" + (notice.amountCents / 100).toFixed(2) + " USD";
}

export async function recordNotice(storage, input, now = Date.now(), ledgerId) {
  const {session, action} = input;
  const notice = await storage.get("notice:" + session);
  if (!notice) throw new Review("Unknown verified order");
  const key = "delivery:" + session;
  const state = await storage.get(key) || {};
  if (state.published || state.baseline) return {action:"silent"};
  const reference = notice.reference;
  if (action === "published") {
    const {outputRef, outputUTC, outputText} = input;
    if (typeof outputText !== "string" || !outputText.includes(state.summary || orderSummary(notice)) ||
        typeof outputRef !== "string" || !outputRef.trim() || outputRef.length > 512 ||
        typeof outputUTC !== "string" || !outputUTC.endsWith("Z") || !Number.isFinite(Date.parse(outputUTC)) || Date.parse(outputUTC) > now)
      throw new Review("Matching observed output, UTC and result reference required");
    const receipt = [session,"ChatGPT","Published",outputUTC,outputRef];
    await storage.put({[key]:{...state,published:true},["unsynced:" + session + ":Published"]:receipt});
    return {action:"silent"};
  }
  if (action !== "attempt" || input.reference !== reference) throw new Review("Invalid attempt reference");
  if (state.lastAttempt && now - state.lastAttempt < DAY) return {action:"silent"};
  const utc = new Date(now).toISOString();
  const summary = orderSummary(notice);
  const record = {utc,reference};
  const message = summary + "\nShipping details " + (notice.shippingAvailable ? "available" : "incomplete") +
    " · Ledger: " + notice.ledger + (notice.review.length ? "\nReview: " + notice.review.join(", ") : "") +
    (ledgerId ? "\n[Private ledger](https://docs.google.com/spreadsheets/d/" + encodeURIComponent(ledgerId) + "/edit)" : "");
  const writes = {[key]:{...state,summary,lastAttempt:now,reported:Boolean(state.lastAttempt)}, ["attempt:" + session + ":" + utc]:record};
  if (!state.lastAttempt) writes["unsynced:" + session + ":Attempt"] = [session,"ChatGPT","Attempt",utc,reference];
  await storage.put(writes);
  return {action:"publish",reference,message,previousUnconfirmed:Boolean(state.lastAttempt && !state.reported),
    ...(state.lastAttempt && {retry:true})};
}

export async function importReceipts(storage, rows) {
  for (const [session,channel,outcome,utc,evidence] of rows) {
    if (!evidence || !Number.isFinite(Date.parse(utc))) continue;
    const key = "delivery:" + session;
    const prior = await storage.get(key) || {};
    if (channel === "Cutover" && outcome === "Known at cutover") await storage.put(key,{...prior,baseline:true});
    if (channel === "ChatGPT" && outcome === "Published") await storage.put(key,{...prior,published:true});
    if (channel === "ChatGPT" && outcome === "Attempt" && !prior.lastAttempt)
      await storage.put(key,{...prior,lastAttempt:Date.parse(utc)});
  }
}
