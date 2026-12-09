import {createHash} from "node:crypto";
export class Review extends Error {}
export const ORDER_HEADERS = ["Order ID","Customer","Quantity","Amount USD","Payment Status","Fulfillment Status",
    "Date Mailed","Carrier","Tracking","Shipping Address","Stripe Payment ID","Source","Notes"];
export const QUEUE = "Order Alerts";
export const RECEIPTS = "Alert Receipts";
export const ORDERS = "'Orders & Fulfillment'!";
export const LOG = "'Alert Receipts'!";
export const cell = value => ({userEnteredValue: typeof value === "number" ? {numberValue: value} : {stringValue: value}});
export const formula = value => ({userEnteredValue: {formulaValue: value}});
export const row = (...values) => ({values: values.map(cell)});
export const at = (sheetId, rowIndex, columnIndex, rows) => ({
  updateCells: {start: {sheetId, rowIndex, columnIndex}, rows, fields: "userEnteredValue"}
});
export const range = (sheetId, r0, r1, c0, c1) => ({
  sheetId, startRowIndex: r0, endRowIndex: r1, startColumnIndex: c0, endColumnIndex: c1
});
export function format(area, userEnteredFormat) {
  return {repeatCell: {range: area, cell: {userEnteredFormat}, fields: "userEnteredFormat"}};
}
export const head = {backgroundColor: {red: .93, green: .94, blue: .95}, textFormat: {bold: true}, wrapStrategy: "WRAP"};
const digest = key => createHash("sha256").update(key).digest("hex");

/** Use the same atomic order marker as the production webhook. */
export const orderMarker = session => "baaabs_" + digest(session);

export function recordedOrder(existingRows, {session, intent, quantity, amountCents}) {
  const matches = existingRows.filter(r => r[0] === session || r[10] === intent);
  if (matches.length) {
    if (matches.length !== 1 || matches[0][0] !== session || matches[0][10] !== intent ||
        matches[0][4] !== "Paid" || Number(matches[0][2]) !== quantity ||
        (!/^\d+(?:\.\d{1,2})?$/.test(String(matches[0][3])) || Math.round(Number(matches[0][3]) * 100) !== amountCents)) throw new Review("Conflicting order requires review");
    return true;
  }
  return false;
}

// A recovery writer recomputes these values from live Stripe and reads the sheet
// again after a timeout. Existing fulfillment data belongs to the owner.
export function repairOrderBatch(sheetId, headers, existingRows, order) {
  if (JSON.stringify(headers) !== JSON.stringify(ORDER_HEADERS)) throw new Error("Ledger header mismatch");
  const {session, intent, customer, quantity, amountCents, address, notes} = order;
  if (!/^cs_(?:live|test)_[A-Za-z0-9_]+$/.test(session) || !/^pi_[A-Za-z0-9_]+$/.test(intent) ||
      order.paymentStatus !== "paid" || order.currency !== "usd" ||
      !Number.isSafeInteger(amountCents) || amountCents < 0 || !Number.isSafeInteger(quantity) || quantity < 1) {
    throw new Error("Incomplete paid patch order");
  }
  if (recordedOrder(existingRows, order)) return [];
  const marker = orderMarker(session);
  const contents = row(session,customer || "",quantity,amountCents / 100,"Paid","Awaiting fulfillment",
    "","","",address || "",intent,"Stripe API", [notes, !address && "Shipping address missing; review before mailing."].filter(Boolean).join(" "));
  return [
    {addNamedRange: {namedRange: {name:marker,namedRangeId:marker,range:range(sheetId,0,1,0,1)}}},
    {appendCells: {sheetId,rows:[contents],fields:"userEnteredValue"}}
  ];
}

/** One durable acknowledgement per session, channel and outcome. */
export function receiptBatch(sheetId, session, channel, outcome, utc, evidence) {
  const allowed = {Cutover: "Known at cutover", ChatGPT: "Published", Email: "Inbox verified"};
  if (!/^cs_(?:test|live)_[A-Za-z0-9_]+$/.test(session) || (allowed[channel] !== outcome && !(channel === "ChatGPT" && outcome === "Attempt")) ||
      !Number.isFinite(Date.parse(utc)) || !evidence?.trim()) throw new Error("A session, supported receipt, time and evidence are required");
  const key = "baaabs_alert_" + digest([session, channel, outcome].join("|"));
  return [
    {addNamedRange: {namedRange: {name: key, namedRangeId: key, range: range(sheetId, 0, 1, 0, 1)}}},
    {appendCells: {sheetId, rows: [row(session, channel, outcome, utc, evidence)], fields: "userEnteredValue"}}
  ];
}
