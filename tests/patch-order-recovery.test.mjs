import assert from "node:assert/strict";
import test from "node:test";
import {repairOrderBatch, receiptBatch, setupAlerts} from "../integrations/stripe-fulfillment/alert-ledger.mjs";

const headers = ["Order ID","Customer","Quantity","Amount USD","Payment Status","Fulfillment Status",
  "Date Mailed","Carrier","Tracking","Shipping Address","Stripe Payment ID","Source","Notes"];
const order = {session:"cs_test_replay",intent:"pi_replay",currency:"usd",paymentStatus:"paid",
  customer:"Fixture",quantity:3,amountCents:1050,notes:"v2 × 3"};
const asValues = row => row.values.map(c=>Object.values(c.userEnteredValue)[0]);

test("missed webhook is repaired once and owner updates survive replay", () => {
  const writes = repairOrderBatch(17,headers,[],order);
  const marker = writes[0].addNamedRange.namedRange;
  assert.match(marker.name,/^baaabs_[0-9a-f]{64}$/);
  const stored = asValues(writes[1].appendCells.rows[0]);
  assert.deepEqual(stored.slice(2,6),[3,10.5,"Paid","Awaiting fulfillment"]);
  assert.match(stored[12],/address missing/);
  stored.splice(5,4,"Mailed","2026-12-01","USPS","manual");
  assert.deepEqual(repairOrderBatch(17,headers,[stored],order),[]);
  assert.equal(stored[5],"Mailed");
  assert.throws(()=>repairOrderBatch(17,headers,[stored,stored],order),/Conflicting/);
  for (const [column,value] of [[0,"legacy"],[2,1],[3,5],[4,"Refunded"],[10,"pi_different"]]) {
    const copy = [...stored];
    copy[column] = value;
    assert.throws(()=>repairOrderBatch(17,headers,[copy],order),/Conflicting/);
  }
  assert.throws(()=>repairOrderBatch(17,headers,[],{...order,paymentStatus:"unpaid"}));
});

test("a receipt is keyed by order and channel and requires evidence", () => {
  const args = [42,order.session,"ChatGPT","Published"];
  const first = receiptBatch(...args,"2026-12-01T04:00:00Z","fixture result id");
  const retry = receiptBatch(...args,"2026-12-01T06:00:00Z","same result");
  const email = receiptBatch(42,order.session,"Email","Inbox verified","2026-12-01T06:00:00Z","fixture mail id");
  assert.deepEqual(first[0],retry[0]);
  assert.notDeepEqual(first[0],email[0]);
  assert.throws(()=>receiptBatch(...args,"2026-12-01T06:00:00Z"," "));
  assert.throws(()=>receiptBatch(42,order.session,"Email","Attempt","now","try"));
});

test("install is additive and historical baselines are explicit", () => {
  const input = {queueId:21,receiptId:22,historicalIds:[order.session],utc:"2026-12-01T06:00:00Z"};
  const requests = setupAlerts(input);
  assert.deepEqual(requests.filter(r=>r.addSheet).map(r=>r.addSheet.properties.title),["Order Alerts","Alert Receipts"]);
  assert.equal(requests.filter(r=>r.appendCells).length,1);
  assert.deepEqual(asValues(requests.find(r=>r.appendCells).appendCells.rows[0]).slice(0,3),
    [order.session,"Cutover","Known at cutover"]);
  assert.throws(()=>setupAlerts({...input,historicalIds:[order.session,order.session]}));
});
