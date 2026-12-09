import assert from "node:assert/strict";
import test from "node:test";
import {createHmac,generateKeyPairSync} from "node:crypto";
import worker,{OrderCoordinator} from "../integrations/stripe-fulfillment/worker.mjs";
import {ORDER_HEADERS,orderMarker} from "../integrations/stripe-fulfillment/ledger.mjs";
import {RECEIPT_HEADERS} from "../integrations/stripe-fulfillment/sheets.mjs";
import {DAY,recordNotice} from "../integrations/stripe-fulfillment/alerts.mjs";

const account = generateKeyPairSync("rsa",{modulusLength:2048,privateKeyEncoding:{type:"pkcs8",format:"pem"},
  publicKeyEncoding:{type:"spki",format:"pem"}});
function fixture(t) {
  const env = {STRIPE_MODE:"test",LEDGER_ID:"test-ledger",ORDERS_SHEET_ID:"11",ALERTS_SHEET_ID:"12",RECEIPTS_SHEET_ID:"13",
    PATCH_LINK_ID:"original",PATCH_PRICE_ID:"patch",PREVIOUS_PATCH_LINK_ID:"earlier",PREVIOUS_PATCH_PRICE_ID:"previous",
    V2_SINGLE_LINK_ID:"second",V2_SINGLE_PRICE_ID:"single",V2_PACK_LINK_ID:"pack-link",V2_PACK_PRICE_ID:"pack",
    STRIPE_RESTRICTED_KEY:"rk_test_fixture",STRIPE_WEBHOOK_SECRET:"whsec_fixture",MONITOR_TOKEN:"x".repeat(32),
    GOOGLE_SERVICE_ACCOUNT_JSON:JSON.stringify({client_email:"example@example.invalid",private_key:account.privateKey})};
  const values = new Map();
  const storage = {get:async k=>structuredClone(values.get(k)),delete:async k=>values.delete(k),
    put:async (k,v)=>{for (const [key,value] of typeof k === "object" ? Object.entries(k) : [[k,v]]) values.set(key,structuredClone(value));},
    list:async ({prefix,startAfter,limit})=>new Map([...values].sort(([a],[b])=>a.localeCompare(b))
      .filter(([k])=>k.startsWith(prefix)&&(!startAfter||k>startAfter)).slice(0,limit)),
    setAlarm:async ()=>{}};
  const coordinator = new OrderCoordinator({storage},env);
  env.ORDER_COORDINATOR = {idFromName:()=>1,get:()=>({fetch:(url,init)=>coordinator.fetch(new Request(url,init))})};
  const rows=[], receipts=[],markers=new Set(),sessions=new Map(),intents=new Map(),items=new Map(),stats=[];
  const faults = {};
  function add(name,link="original",parts=[["patch",1]],total=500) {
    const id = "cs_test_" + name, pi = "pi_" + name;
    const session = {id,livemode:false,object:"checkout.session",status:"complete",payment_status:"paid",mode:"payment",
      currency:"usd",amount_total:total,payment_intent:pi,payment_link:link,created:100,customer_details:{name:"Test purchaser"}};
    sessions.set(id,session);
    intents.set(pi,{id:pi,livemode:false,status:"succeeded",currency:"usd",amount:total,amount_received:total,
      latest_charge:{id:"ch_"+name,livemode:false,payment_intent:pi,paid:true,status:"succeeded",currency:"usd",
        amount_captured:total,amount_refunded:0,disputed:false}});
    items.set(id,parts.map(([price,quantity],i)=>({id:"li_"+name+i,price:{id:price},quantity,currency:"usd",
      amount_total:Math.floor(total/parts.length)+(i===0?total%parts.length:0)})));
    return session;
  }
  function paginate(list,url) {
    const after = url.searchParams.get("starting_after");
    const start = after ? list.findIndex(i=>i.id===after)+1 : 0;
    const data = list.slice(start,start+(faults.pageSize || 100));
    return Response.json({data,has_more:start+data.length<list.length});
  }
  t.mock.method(globalThis,"fetch",async (raw,init)=>{
    const url = new URL(raw), p = url.pathname;
    if (url.hostname === "api.stripe.com") {
      if (faults.stripe) return new Response(null,{status:503});
      if (p === "/v1/checkout/sessions") {
        const pi = url.searchParams.get("payment_intent");
        return paginate([...sessions.values()].filter(s=>!pi || pi===s.payment_intent),url);
      }
      const [, , resource, sub, id, line] = p.split("/");
      if (resource === "checkout" && sub === "sessions") return line ? paginate(items.get(id),url) : Response.json(sessions.get(id));
      if (resource === "payment_intents") return Response.json(intents.get(sub));
    }
    if (faults.sheets) return new Response(null,{status:503});
    if (url.hostname === "oauth2.googleapis.com") return Response.json({access_token:"fixture"});
    assert.equal(url.hostname,"sheets.googleapis.com");
    if (p.endsWith("/values:batchGet")) {
      const range = url.searchParams.get("ranges");
      return Response.json({valueRanges:[{values:range.startsWith("'Orders & Fulfillment'") ?
        [ORDER_HEADERS,...rows] : [RECEIPT_HEADERS,...receipts]}]});
    }
    if (url.searchParams.has("fields")) return Response.json({sheets:
      [[11,"Orders & Fulfillment"],[12,"Order Alerts"],[13,"Alert Receipts"]].map(([sheetId,title])=>({properties:{sheetId,title}})),
      namedRanges:[...markers].map(name=>({name,namedRangeId:name}))});
    assert.ok(p.endsWith(":batchUpdate"));
    const {requests}=JSON.parse(init.body);
    if (!requests[0].addNamedRange) {stats.push(requests);return Response.json({});}
    const marker=requests[0].addNamedRange.namedRange;
    assert.equal(marker.name,marker.namedRangeId);
    if (markers.has(marker.name)) return new Response(null,{status:400});
    markers.add(marker.name);
    const append=requests[1].appendCells;
    (append.sheetId===11 ? rows : receipts).push(append.rows[0].values.map(c=>Object.values(c.userEnteredValue)[0]));
    if (faults.timeout) throw new TypeError("lost committed response");
    return Response.json({});
  });
  async function send(id,object,type="checkout.session.completed",age=0,secret=env.STRIPE_WEBHOOK_SECRET) {
    const raw=JSON.stringify({id,type,livemode:object.livemode,data:{object}});
    const timestamp=Math.floor(Date.now()/1000)-age;
    const digest=createHmac("sha256",secret||"").update(timestamp+"."+raw).digest("hex");
    return worker.fetch(new Request("https://test.invalid/stripe/webhook",{method:"POST",body:raw,
      headers:{"stripe-signature":"t="+timestamp+",v1="+digest}}),env);
  }
  async function monitor(input) {
    const res=await worker.fetch(new Request("https://test.invalid/monitor",{method:"POST",body:JSON.stringify(input),
      headers:{authorization:"Bearer "+env.MONITOR_TOKEN}}),env);
    return res.json();
  }
  async function scan() {
    await worker.scheduled({},env);
    for(let i=0;i<60 && values.has("scan");i++) await coordinator.alarm();
    assert.equal(values.has("scan"),false,"scan should finish");
  }
  return {env,values,storage,coordinator,rows,receipts,markers,stats,sessions,intents,faults,add,send,monitor,scan};
}

test("verify signature, mode and canonical payment before accepting a paid order",async t=>{
  const f=fixture(t), s=f.add("delayed");
  assert.equal((await f.send("evt",s,undefined,301)).status,400);
  assert.equal((await f.send("evt",s,undefined,0,"wrong")).status,400);
  for (const change of [{livemode:true},{payment_link:"unrelated"},{payment_status:"unpaid"}])
    assert.equal((await (await f.send("ignored",{...s,...change})).json()).ignored,true);
  s.payment_status="unpaid";
  await f.send("early",{...s,payment_status:"paid"});
  assert.equal(f.rows.length,0);
  s.payment_status="paid";
  await f.send("async",{...s,amount_total:9999},"checkout.session.async_payment_succeeded");
  assert.equal(f.rows[0][3],5);
  assert.match(f.rows[0][12],/Shipping address missing/);
  assert.equal((await f.monitor({action:"list"})).items[0].shippingAvailable,false);
  f.env.STRIPE_WEBHOOK_SECRET=undefined;
  assert.equal((await f.send("missing",s)).status,503);
});

test("every session and line page, legacy v1, v2 single, physical pack, optional editions and actual paid tax",async t=>{
  const f=fixture(t);
  f.faults.pageSize=1;
  f.add("old","earlier",[["previous",2]],2000);
  f.add("single","second",[["single",1]],550);
  const mixed=f.add("mixed","pack-link",[["pack",3],["patch",1]],1705);
  mixed.collected_information={shipping_details:{name:"Recipient",address:{line1:"Fixture line",city:"Example",state:"WA",postal_code:"00000",country:"US"}}};
  f.add("other","unrelated");
  await f.scan();
  assert.deepEqual(f.rows.map(r=>r.slice(2,4)),[[2,20],[1,5.5],[4,17.05]]);
  assert.equal(f.rows[2][12],"v1 × 1. v2 × 3");
  assert.match(f.rows[2][9],/Fixture line/);
  const feed=await f.monitor({action:"list"});
  assert.ok(feed.items.every(r=>!JSON.stringify(r).includes("Fixture line")));
  assert.equal(f.stats.length,1);
  assert.deepEqual(f.stats[0].map(x=>x.updateCells.start.columnIndex),[0,2]);
  assert.equal(f.stats[0][1].updateCells.rows[0].values[0].userEnteredValue.numberValue,3);
});

test("racing retries and lost commit response preserve a mailed row",async t=>{
  const f=fixture(t),s=f.add("race");
  f.faults.timeout=true;
  assert.equal((await f.send("first",s)).status,200);
  f.rows[0].splice(5,4,"Mailed","2026-12-01","USPS","owner-tracking");
  f.rows[0][12]="owner note";
  const before=[...f.rows[0]];
  await Promise.all([f.send("first",s),f.send("other",s),f.scan()]);
  assert.deepEqual(f.rows,[before]);
  assert.ok(f.markers.has(orderMarker(s.id)));
  assert.equal((await f.monitor({action:"list"})).items.length,1);
});

test("orphan markers, legacy intent rows, unknown prices and divergent canonical totals require review",async t=>{
  const f=fixture(t);
  const orphan=f.add("orphan"),legacy=f.add("legacy"),amount=f.add("amount");
  f.markers.add(orderMarker(orphan.id));
  f.rows.push(["legacy","",1,5,"Paid","Mailed","","","","",legacy.payment_intent]);
  f.intents.get(amount.payment_intent).amount_received=400;
  f.add("unknown","original",[["patch",1],["unverified",2]]);
  await f.scan();
  assert.equal(f.rows.length,1);
  assert.equal(f.stats.length,0);
  assert.equal(f.values.get("scanFailed"),true);
  assert.equal((await f.monitor({action:"list",reviews:true})).items.length,4);
});

test("refunds and disputes are scoped to patch orders and preserve existing fulfillment",async t=>{
  const f=fixture(t), s=f.add("risk");
  await f.send("sale",s);
  f.rows[0][5]="Mailed";
  const original=[...f.rows[0]],charge=f.intents.get(s.payment_intent).latest_charge;
  charge.amount_refunded=100;
  await f.send("refund",{...charge,object:"charge"},"charge.refunded");
  charge.disputed=true;
  await f.send("dispute",{id:"dp_fixture",object:"dispute",payment_intent:s.payment_intent,livemode:false},"charge.dispute.created");
  const other=f.add("other","unrelated");
  await f.send("other",{id:"ch_other",object:"charge",payment_intent:other.payment_intent,livemode:false},"charge.refunded");
  assert.deepEqual(f.rows,[original]);
  assert.deepEqual((await f.monitor({action:"list",reviews:true})).items,[{session:s.id,issues:["Refund (100 cents)","Disputed charge","Shipping information incomplete"]}]);
});

test("Sheets outage leaves first alert eligible, durable attempts survive ambiguity and receipts repair on recovery",async t=>{
  const f=fixture(t), s=f.add("outage");
  f.faults.sheets=true;
  assert.equal((await f.send("sale",s)).status,503);
  const notice=(await f.monitor({action:"list"})).items[0];
  const input={session:s.id,action:"attempt",reference:notice.reference};
  assert.equal(notice.ledger,"pending");
  assert.deepEqual((await Promise.all([f.monitor(input),f.monitor(input)])).map(r=>r.action).sort(),["publish","silent"]);
  const first=await f.storage.get("unsynced:"+s.id+":Attempt");
  const t0=Date.parse(first[3]);
  assert.equal((await recordNotice(f.storage,input,t0+DAY-1)).action,"silent");
  assert.equal((await recordNotice(f.storage,input,t0+DAY)).previousUnconfirmed,true);
  assert.equal((await recordNotice(f.storage,input,t0+2*DAY)).previousUnconfirmed,false);
  assert.equal([...f.values.keys()].filter(k=>k.startsWith("attempt:")).length,3);
  assert.deepEqual(await f.storage.get("unsynced:"+s.id+":Attempt"),first);
  const proof={session:s.id,action:"published",outputUTC:first[3],outputRef:"fixture-chat/result",outputText:"Run completed"};
  assert.ok((await f.monitor(proof)).error);
  await f.monitor({...proof,outputText:(await f.storage.get("delivery:"+s.id)).summary});
  assert.equal((await f.monitor({action:"list"})).items.length,0);
  f.faults.sheets=false;
  f.faults.timeout=true;
  await f.scan();
  assert.equal(f.rows.length,1);
  assert.deepEqual(f.receipts.map(r=>r[2]),["Attempt","Published"]);
  assert.equal(f.receipts[0][3],first[3]);
  await f.scan();
  assert.equal(f.receipts.length,2);
});

test("failed Stripe pagination preserves last complete comparison and retries",async t=>{
  const f=fixture(t);
  f.add("existing");
  await f.scan();
  const last=f.values.get("lastSuccess");
  f.faults.stripe=true;
  await worker.scheduled({},f.env);
  await f.coordinator.alarm();
  assert.ok(f.values.has("scan"));
  assert.equal(f.values.get("lastSuccess"),last);
  assert.equal(f.stats.length,1);
  f.faults.stripe=false;
  await f.scan();
  assert.equal(f.stats.length,2);
});

test("unavailable Sheets cannot strand a scan or suppress later verified notices",async t=>{
  const f=fixture(t);
  f.faults.sheets=true;
  f.add("one"); f.add("two");
  await f.scan();
  assert.equal((await f.monitor({action:"list"})).items.length,2);
  assert.equal(f.stats.length,0);
  f.add("three");
  f.faults.sheets=false;
  await f.scan();
  assert.equal(f.rows.length,3);
  assert.equal(f.stats.length,1);
});

test("existing publication evidence and private cutover rows suppress alerts even before the first full scan",async t=>{
  const f=fixture(t),past=f.add("past"),published=f.add("published");
  f.receipts.push([past.id,"Cutover","Known at cutover","2026-12-01T00:00:00Z","fixture baseline"],
    [published.id,"ChatGPT","Published","2026-12-01T00:00:00Z","fixture observed result"]);
  for (const s of [past,published]) {
    await f.send("evt_"+s.id,s);
    const notice=f.values.get("notice:"+s.id);
    assert.deepEqual(await f.monitor({action:"attempt",session:s.id,reference:notice.reference}),{action:"silent"});
  }
  assert.deepEqual((await f.monitor({action:"list"})).items,[]);
  assert.equal(f.receipts.length,2);
});

test("monitor data is private and health reveals only changes in operational status",async t=>{
  const f=fixture(t),s=f.add("status");
  assert.equal((await worker.fetch(new Request("https://test.invalid/monitor",{method:"POST"}),f.env)).status,401);
  const health=()=>worker.fetch(new Request("https://test.invalid/health"),f.env);
  assert.equal((await health()).status,503);
  f.faults.sheets=true;
  assert.equal((await f.send("sale",s)).status,503);
  assert.deepEqual(await (await health()).json(),{ingestionFailed:true,scanFailed:false,stale:true});
  f.faults.sheets=false;
  await f.scan();
  assert.deepEqual(await (await health()).json(),{ingestionFailed:false,scanFailed:false,stale:false});
});
