import assert from "node:assert/strict";
import test from "node:test";
import {createHmac, generateKeyPairSync} from "node:crypto";
import worker, {OrderCoordinator} from "../integrations/stripe-fulfillment/worker.mjs";

test("signed checkout deliveries, retries and isolation", async t => {
  const headers = ["Order ID","Customer","Quantity","Amount USD","Payment Status","Fulfillment Status",
    "Date Mailed","Carrier","Tracking","Shipping Address","Stripe Payment ID","Source","Notes"];
  const session = {id:"cs_test_fixture",object:"checkout.session",livemode:false,payment_link:"test-link",
    payment_status:"paid",currency:"usd",amount_total:3000,payment_intent:"pi_fixture",
    customer_details:{name:"Fixture"}};
  const account = generateKeyPairSync("rsa",{modulusLength:2048,
    privateKeyEncoding:{type:"pkcs8",format:"pem"},publicKeyEncoding:{type:"spki",format:"pem"}});
  const env = {STRIPE_MODE:"test", LEDGER_ID:"fixture", ORDERS_SHEET_ID:"123",
    PATCH_LINK_ID:"test-link", PATCH_PRICE_ID:"patch", STRIPE_WEBHOOK_SECRET:"whsec_fixture",
    STRIPE_RESTRICTED_KEY:"rk_test_fixture",
    GOOGLE_SERVICE_ACCOUNT_JSON:JSON.stringify({client_email:"fixture@example.invalid",private_key:account.privateKey})};
  env.V2_SINGLE_LINK_ID = "v2-single-link";
  env.V2_SINGLE_PRICE_ID = "v2-single";
  env.V2_PACK_LINK_ID = "v2-pack-link";
  env.V2_PACK_PRICE_ID = "v2-pack";
  const rows = [], storage = new Map();
  const object = new OrderCoordinator({blockConcurrencyWhile:fn=>fn(),
    storage:{get:k=>storage.get(k),put:(k,v)=>storage.set(k,v)}},env);
  env.ORDER_COORDINATOR = {idFromName:()=>1,get:()=>({fetch:(url,init)=>object.fetch(new Request(url,init))})};
  let failedResponse = false;
  t.mock.method(globalThis,"fetch",async (url,init) => {
    if (url.includes("/cs_mixed/")) return Response.json({has_more:false,data:[
      {price:{id:"v2-pack"},quantity:3},{price:{id:"patch"},quantity:1}]});
    if (url.includes("/cs_single/")) return Response.json({has_more:false,data:[
      {price:{id:"v2-single"},quantity:1},{price:{id:"v2-pack"},quantity:3}]});
    if (url.includes("/cs_previous/line_items")) return Response.json({has_more:false,data:[
      {price:{id:"previous-price"},quantity:2}]});
    if (url.startsWith("https://api.stripe.com/")) return Response.json({has_more:false,data:[
      {price:{id:"patch"},quantity:3},{price:{id:"other"},quantity:2}]});
    if (url.startsWith("https://oauth2.googleapis.com/")) return Response.json({access_token:"fixture"});
    if (url.includes("values:batchGet")) return Response.json({valueRanges:[
      {values:[headers]},{values:rows.map(r=>[r[0]])}]});
    assert.ok(url.endsWith(":batchUpdate"));
    const [marker,append] = JSON.parse(init.body).requests;
    assert.ok(marker.addNamedRange.namedRange.namedRangeId);
    rows.push(append.appendCells.rows[0].values.map(v=>Object.values(v.userEnteredValue)[0]));
    if (failedResponse) return new Response(null,{status:503});
    return Response.json({});
  });
  async function send(id, object=session, type="checkout.session.completed", age=0, secret=env.STRIPE_WEBHOOK_SECRET) {
    const raw = JSON.stringify({id,type,livemode:object.livemode,data:{object}});
    const time = Math.floor(Date.now()/1000)-age;
    const digest = createHmac("sha256",secret||"").update(time+"."+raw).digest("hex");
    return worker.fetch(new Request("https://fixture.invalid/stripe/webhook",{method:"POST",
      body:raw,headers:{"stripe-signature":"t="+time+",v1="+digest}}),env);
  }
  assert.equal((await send("x",session,undefined,301)).status,400);
  assert.equal((await send("x",session,undefined,0,"wrong")).status,400);
  for (const patch of [{payment_status:"unpaid"},{livemode:true},{payment_link:"other"}]) {
    assert.equal((await (await send("ignored",{...session,...patch})).json()).ignored,true);
  }
  assert.equal((await (await send("refund",session,"charge.refunded")).json()).ignored,true);
  assert.equal(rows.length,0);
  failedResponse = true;
  assert.equal((await send("evt1")).status,503);
  assert.equal(rows.length,1);
  assert.equal(rows[0][2],3);
  assert.equal(rows[0][3],30);
  assert.match(rows[0][12],/Shipping address missing/);
  rows[0][5]="Mailed";
  assert.equal((await (await send("evt1")).json()).result,"already recorded");
  assert.equal((await (await send("evt1")).json()).result,"duplicate");
  assert.equal((await (await send("evt2",session,"checkout.session.async_payment_succeeded")).json()).result,"already recorded");
  assert.equal(rows.length,1);
  assert.equal(rows[0][5],"Mailed");
  failedResponse = false;
  env.PREVIOUS_PATCH_LINK_ID = "previous-link";
  env.PREVIOUS_PATCH_PRICE_ID = "previous-price";
  const previous = {...session,id:"cs_previous",payment_link:"previous-link",amount_total:2000};
  assert.equal((await (await send("previous",previous)).json()).result,"created");
  assert.equal(rows[1][2],2);
  assert.equal(rows[1][3],20);
  assert.equal((await send("wrong-price",{...previous,id:"cs_mismatch"})).status,503);
  assert.equal(rows.length,2);
  for (const [id, link, amount, breakdown] of [
    ["cs_mixed", "v2-pack-link", 1550, "v1 × 1. v2 × 3"],
    ["cs_single", "v2-single-link", 1550, "v2 × 4"],
  ]) {
    const result = await send(id, {...session,id,payment_link:link,amount_total:amount});
    assert.equal((await result.json()).result, "created");
    assert.equal(rows.at(-1)[2], 4);
    assert.ok(rows.at(-1)[12].startsWith(breakdown));
  }
  env.STRIPE_WEBHOOK_SECRET=undefined;
  assert.equal((await send("x")).status,503);
});
