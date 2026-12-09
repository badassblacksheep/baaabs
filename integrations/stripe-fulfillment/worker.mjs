import {timingSafeEqual, createHash} from "node:crypto";
import {verify, json} from "./auth.mjs";
import {candidate, offers, page, all, stripe, StripeReadError, verifyOrder} from "./orders.mjs";
import {openLedger} from "./sheets.mjs";
import {Review, recordedOrder} from "./ledger.mjs";
import {rememberOrder, importReceipts, recordNotice, flushReceipts} from "./alerts.mjs";

const LIVE_LEDGER = "1WTzo6wRm4YWE5p0yUoUo3GgoDcI8kljbQF684JBVIFA";
const CHECKOUT = new Set(["checkout.session.completed","checkout.session.async_payment_succeeded"]);
const RISK = new Map([["charge.refunded","charge"],["charge.dispute.created","dispute"]]);
const STALE_MS = 3 * 60 * 60 * 1000;

function configured(env) {
  const live = env.STRIPE_MODE === "live";
  return (live || env.STRIPE_MODE === "test") && env.LEDGER_ID && (env.LEDGER_ID === LIVE_LEDGER) === live &&
    env.STRIPE_RESTRICTED_KEY?.startsWith(live ? "rk_live_" : "rk_test_") && env.ORDER_COORDINATOR &&
    env.STRIPE_WEBHOOK_SECRET?.startsWith("whsec_") && /^\d+$/.test(env.ORDERS_SHEET_ID) && offers(env).length;
}
const coordinator = env => env.ORDER_COORDINATOR.get(env.ORDER_COORDINATOR.idFromName("baaabs-patch-orders"));
function call(env, path, data) {
  return coordinator(env).fetch("https://internal/" + path, {method:"POST",body:JSON.stringify(data)});
}
const hash = s => createHash("sha256").update(s).digest();
function authorized(request, env) {
  return env.MONITOR_TOKEN?.length >= 32 && timingSafeEqual(hash(request.headers.get("authorization") || ""),hash("Bearer " + env.MONITOR_TOKEN));
}

export default {
  async scheduled(event, env) {
    if (!configured(env)) throw new Error("Reconciler configuration incomplete");
    const result = await call(env,"start",{});
    if (!result.ok) throw new Error("Reconciler did not start");
  },
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (path === "/health" && request.method === "GET") return call(env,"health",{});
    if (path === "/monitor" && request.method === "POST") {
      if (!authorized(request, env)) return json({error:"unauthorized"},401);
      let input;
      try { input = await request.json(); } catch { return json({error:"invalid JSON"},400); }
      return call(env,"monitor",input);
    }
    if (path !== "/stripe/webhook" || request.method !== "POST") return json({error:"not found"},404);
    if (!configured(env)) return json({error:"not configured"},503);
    const raw = new Uint8Array(await request.arrayBuffer());
    if (!verify(raw,request.headers.get("stripe-signature"),env.STRIPE_WEBHOOK_SECRET)) return json({error:"invalid signature"},400);
    let event;
    try { event = JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw)); } catch { return json({error:"invalid JSON"},400); }
    if (!CHECKOUT.has(event?.type) && !RISK.has(event?.type)) return json({ok:true,ignored:true});
    const obj = event.data?.object;
    if (!event.id || !obj?.id || obj.object !== (RISK.get(event.type) || "checkout.session")) return json({error:"invalid event"},400);
    if (event.livemode !== (env.STRIPE_MODE === "live") || obj.livemode !== event.livemode) return json({ok:true,ignored:true});
    if (CHECKOUT.has(event.type)) {
      if (!candidate(obj,env) || (obj.payment_status === "unpaid" && event.type === "checkout.session.completed")) return json({ok:true,ignored:true});
      return call(env,"event",{id:event.id,session:obj.id});
    }
    if (!obj.payment_intent) return json({error:"missing payment identity"},503);
    return call(env,"event",{id:event.id,intent:obj.payment_intent,risk:event.type});
  }
};

export class OrderCoordinator {
  constructor(state,env) {
    this.store = state.storage;
    this.env = env;
    this.tail = Promise.resolve();
  }
  // Serialize sessions, scan checkpoints and notice claims without holding a
  // Durable Object input gate closed across Stripe or Google network requests.
  serial(work) {
    const promise = this.tail.then(work);
    this.tail = promise.catch(() => {});
    return promise;
  }
  async process(id, generation, risk, expectPaid = false) {
    const reviewKey = "review:" + id;
    let order;
    try { order = await verifyOrder(this.env,id); }
    catch (err) {
      if (!(err instanceof Review)) throw err;
      await this.store.put(reviewKey,[err.message]);
      await this.store.put("unverified:" + id,true);
      return {result:"review",incomplete:true,issues:1};
    }
    if (!order) {
      if (risk || expectPaid || await this.store.get("notice:" + id)) {
        await this.store.put(reviewKey,["Canonical payment conflicts with paid event or ledger"]);
        await this.store.put("unverified:" + id,true);
        return {result:"review",incomplete:true,issues:1};
      }
      return {result:"ignored",issues:0};
    }
    await this.store.delete("unverified:" + id);
    if (risk) await this.store.put("risk:" + id + ":" + risk,true);
    if (await this.store.get("risk:" + id + ":charge.refunded") && !order.review.some(r => r.startsWith("Refund")))
      order.review.push("Refund event requires review");
    if (await this.store.get("risk:" + id + ":charge.dispute.created") && !order.review.includes("Disputed charge"))
      order.review.push("Dispute event requires review");
    const notice = await rememberOrder(this.store,order);
    const issues = [...order.review];
    if (!order.shippingComplete) issues.push("Shipping information incomplete");
    let result;
    try {
      const ledger = await openLedger(this.env);
      try { result = await ledger.save(order); }
      catch (err) {
        if (!(err instanceof Review)) throw err;
        result = "review";
        issues.push(err.message);
      }
      try { await flushReceipts(this.store,ledger,id); }
      catch { issues.push("Alert receipt journal requires repair"); }
    } catch (err) {
      await this.store.put("notice:" + id,{...notice,ledger:"pending",review:issues});
      throw err;
    }
    await this.store.put("notice:" + id,{...notice,ledger:result,review:issues});
    if (issues.length) await this.store.put(reviewKey,issues);
    else await this.store.delete(reviewKey);
    if (generation) await this.store.put("seen:" + id,{
      generation,session:id,intent:order.intent,quantity:order.quantity,amountCents:order.amountCents,ledgerReviewed:result === "review"
    });
    await this.store.delete("failure:" + id);
    await this.store.delete("failure:" + order.intent);
    return {result,eligible:true,issues:issues.length};
  }
  async event(input) {
    const key = input.session || input.intent;
    try {
      let result = "ignored";
      if (input.session) result = (await this.process(input.session,null,null,true)).result;
      else {
        for await (const session of all(this.env,"checkout/sessions",{payment_intent:input.intent})) {
          if (candidate(session,this.env)) result = (await this.process(session.id,null,input.risk)).result;
        }
      }
      await this.store.delete("failure:" + key);
      await this.store.put("event:" + input.id,{processedAt:Date.now(),outcome:result});
      return json({ok:true,result});
    } catch {
      await this.store.put("failure:" + key,true);
      return json({error:"retry later"},503);
    }
  }
  async fetch(request) {
    const path = new URL(request.url).pathname;
    const input = await request.json();
    return this.serial(async () => {
      if (path === "/event") return this.event(input);
      if (path === "/start") {
        if (!await this.store.get("scan")) await this.store.put("scan",{
          generation:crypto.randomUUID(),cutoff:Math.floor(Date.now()/1000),cursor:null,queue:[],count:0,issues:0,incomplete:false
        });
        await this.store.setAlarm(Date.now());
        return json({ok:true});
      }
      if (path === "/health") {
        const last = await this.store.get("lastSuccess") || 0;
        const ingestionFailed = (await this.store.list({prefix:"failure:",limit:1})).size > 0;
        const scanFailed = Boolean(await this.store.get("scanFailed"));
        const stale = !last || Date.now()-last > STALE_MS;
        return json({ingestionFailed,scanFailed,stale},ingestionFailed || scanFailed || stale ? 503 : 200);
      }
      if (path === "/monitor") return this.monitor(input);
      return json({error:"not found"},404);
    });
  }
  async monitor(input) {
    if (!input || typeof input !== "object") return json({error:"invalid monitor request"},400);
    if (input.action === "list") {
      const prefix = input.reviews ? "review:" : "notice:";
      const options = {prefix,limit:50};
      if (input.cursor) options.startAfter = prefix + input.cursor;
      const entries = await this.store.list(options);
      const items = [];
      for (const [key,value] of entries) {
        const session = key.slice(prefix.length);
        const state = await this.store.get("delivery:" + session) || {};
        if (input.reviews) items.push({session,issues:value});
        else if (!state.published && !state.baseline && !await this.store.get("unverified:" + session)) items.push({...value,lastAttempt:state.lastAttempt || null});
      }
      return json({items,next:entries.size === options.limit ? [...entries.keys()].at(-1).slice(prefix.length) : null});
    }
    try {
      if (input?.action === "attempt") {
        if (await this.store.get("unverified:" + input.session)) throw new Review("Payment verification pending");
        let receipts;
        try { receipts = await (await openLedger(this.env)).receipts(); } catch { /* monitor uses its private baseline during outages */ }
        if (receipts) await importReceipts(this.store,receipts.filter(r => r[0] === input.session));
      }
      const result = await recordNotice(this.store,input,Date.now(),this.env.LEDGER_ID);
      // The durable journal is sufficient to authorize an attempt while Sheets
      // is unavailable. The next successful scan mirrors it to the receipt tab.
      try { await flushReceipts(this.store,await openLedger(this.env),input.session); }
      catch { /* unsynced receipts remain durable */ }
      return json(result);
    } catch (err) {
      if (err instanceof Review) return json({error:err.message},409);
      throw err;
    }
  }
  async compareSnapshot(scan, rows) {
    // The owner or an independent recovery writer can edit the sheet between
    // alarm ticks. Close the comparison against one final snapshot of all rows.
    let startAfter;
    do {
      const entries = await this.store.list({prefix:"seen:",limit:100,...(startAfter && {startAfter})});
      for (const expected of entries.values()) {
        if (expected.generation !== scan.generation || expected.ledgerReviewed) continue;
        try {
          if (recordedOrder(rows,expected)) continue;
        } catch (err) {
          if (!(err instanceof Review)) throw err;
        }
        const key = "review:" + expected.session;
        const issues = await this.store.get(key) || [];
        await this.store.put(key,[...new Set([...issues,"Ledger changed during comparison"])]);
        scan.incomplete = true;
      }
      startAfter = entries.size === 100 ? [...entries.keys()].at(-1) : null;
    } while (startAfter);
  }
  async alarm() {
    return this.serial(async () => {
      const scan = await this.store.get("scan");
      if (!scan) return;
      try {
        if (scan.queue.length) {
          const id = scan.queue[0];
          try {
            const result = await this.process(id,scan.generation);
            scan.count += Number(Boolean(result.eligible));
            scan.issues += result.issues;
            scan.incomplete ||= Boolean(result.incomplete);
          } catch {
            // An unavailable sheet or one unverified payment cannot hide later orders.
            scan.incomplete = true;
            await this.store.put("scanFailed",true);
          }
          scan.queue.shift();
        } else if (!scan.finishedPages) {
          const result = await page(this.env,"checkout/sessions",{status:"complete","created[lte]":scan.cutoff},scan.cursor);
          if (result.next) {
            const previous = await this.store.get("cursor:" + result.next);
            if (previous?.generation === scan.generation && previous.from !== scan.cursor) throw new Error("Repeated session page");
            await this.store.put("cursor:" + result.next,{generation:scan.generation,from:scan.cursor});
          }
          scan.queue = result.items.filter(s => candidate(s,this.env) && s.payment_status !== "unpaid").map(s => s.id);
          scan.cursor = result.next;
          scan.finishedPages = !result.next;
        } else {
          const ledger = await openLedger(this.env);
          const rows = await ledger.orders();
          await this.compareSnapshot(scan,rows);
          await importReceipts(this.store,await ledger.receipts());
          for (const r of rows) {
            if (typeof r[0] !== "string" || !r[0].startsWith("cs_") || r[4] !== "Paid") continue;
            if ((await this.store.get("seen:" + r[0]))?.generation === scan.generation) continue;
            // May be a new purchase created after the frozen scan boundary.
            try {
              const session = await stripe(this.env,"checkout/sessions/" + encodeURIComponent(r[0]));
              if (!Number.isSafeInteger(session.created)) throw new Error("Missing session creation time");
              if (session.created > scan.cutoff) continue;
            } catch (error) {
              if (!(error instanceof StripeReadError) || error.status !== 404) throw error;
            }
            if (!await this.store.get("unverified:" + r[0])) await this.store.put("review:" + r[0],["Paid ledger row absent from verified sessions"]);
            scan.issues++;
          }
          if (scan.incomplete) await this.store.put("scanFailed",true);
          else {
            const now = Date.now();
            await ledger.finish(now,scan.count,scan.issues);
            await this.store.put("lastSuccess",now);
            await this.store.delete("scanFailed");
          }
          await this.store.delete("scan");
          return;
        }
        await this.store.put("scan",scan);
        await this.store.setAlarm(Date.now());
      } catch {
        await this.store.put("scanFailed",true);
        // Keep the cursor and the item. Cron also re-arms a stalled scan.
        if (scan.finishedPages && !scan.queue.length) await this.store.delete("scan");
        else await this.store.setAlarm(Date.now()+60000);
      }
    });
  }
}
