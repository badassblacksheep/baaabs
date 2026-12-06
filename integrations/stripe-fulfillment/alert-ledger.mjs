// Generate a one-time, additive Sheets batchUpdate for a private fulfillment ledger.
// Calling the batch twice fails atomically because the tab titles and IDs already exist.
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {pathToFileURL} from "node:url";

export const QUEUE = "Order Alerts";
export const RECEIPTS = "Alert Receipts";
const ORDERS = "'Orders & Fulfillment'!";
const LOG = "'Alert Receipts'!";
const cell = value => ({userEnteredValue: typeof value === "number" ? {numberValue: value} : {stringValue: value}});
const formula = value => ({userEnteredValue: {formulaValue: value}});
const row = (...values) => ({values: values.map(cell)});
const at = (sheetId, rowIndex, columnIndex, rows) => ({
  updateCells: {start: {sheetId, rowIndex, columnIndex}, rows, fields: "userEnteredValue"}
});
const range = (sheetId, r0, r1, c0, c1) => ({
  sheetId, startRowIndex: r0, endRowIndex: r1, startColumnIndex: c0, endColumnIndex: c1
});
function format(area, userEnteredFormat) {
  return {repeatCell: {range: area, cell: {userEnteredFormat}, fields: "userEnteredFormat"}};
}
const head = {backgroundColor: {red: .93, green: .94, blue: .95}, textFormat: {bold: true}, wrapStrategy: "WRAP"};
const digest = key => createHash("sha256").update(key).digest("hex");

/** Use the same atomic order marker as the production webhook. */
export const orderMarker = session => "baaabs_" + digest(session);

// A recovery writer recomputes these values from live Stripe and reads the sheet
// again after a timeout. Existing fulfillment data belongs to the owner.
export function repairOrderBatch(sheetId, headers, existingRows, order) {
  const expected = ["Order ID","Customer","Quantity","Amount USD","Payment Status","Fulfillment Status",
    "Date Mailed","Carrier","Tracking","Shipping Address","Stripe Payment ID","Source","Notes"];
  if (JSON.stringify(headers) !== JSON.stringify(expected)) throw new Error("Ledger header mismatch");
  const {session, intent, customer, quantity, amountCents, address, notes} = order;
  if (!/^cs_(?:live|test)_[A-Za-z0-9_]+$/.test(session) || !/^pi_[A-Za-z0-9_]+$/.test(intent) ||
      order.paymentStatus !== "paid" || order.currency !== "usd" ||
      !Number.isSafeInteger(amountCents) || amountCents < 0 || !Number.isSafeInteger(quantity) || quantity < 1) {
    throw new Error("Incomplete paid patch order");
  }
  const matches = existingRows.filter(r => r[0] === session || r[10] === intent);
  if (matches.length) {
    if (matches.length !== 1 || matches[0][0] !== session || matches[0][10] !== intent ||
        matches[0][4] !== "Paid" || Number(matches[0][2]) !== quantity ||
        Math.round(Number(matches[0][3]) * 100) !== amountCents) throw new Error("Conflicting order requires review");
    return [];
  }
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
  if (!/^cs_(?:test|live)_[A-Za-z0-9_]+$/.test(session) || allowed[channel] !== outcome ||
      !utc || !evidence?.trim()) throw new Error("A session, supported receipt, time and evidence are required");
  const key = "baaabs_alert_" + digest([session, channel, outcome].join("|"));
  return [
    {addNamedRange: {namedRange: {name: key, namedRangeId: key, range: range(sheetId, 0, 1, 0, 1)}}},
    {appendCells: {sheetId, rows: [row(session, channel, outcome, utc, evidence)], fields: "userEnteredValue"}}
  ];
}
function sourceColumn(col) {
  const source = `${ORDERS}${col}2:${col}`;
  const values = ["C","D"].includes(col) ? `ARRAYFORMULA(IF(${source}="","",VALUE(${source})))` : source;
  return formula(`=IFNA(FILTER(${values},LEFT(${ORDERS}A2:A,3)="cs_",${ORDERS}E2:E="Paid"),"")`);
}
function alertState(channel, outcome) {
  const has = (ch, status) => `COUNTIFS(${LOG}A$2:A,id,${LOG}B$2:B,"${ch}",${LOG}C$2:C,"${status}",${LOG}E$2:E,"<>")>0`;
  const status = `IF(${has(channel,outcome)},"${outcome}",IF(${has("Cutover","Known at cutover")},"Known at cutover","Pending"))`;
  const enabled = channel === "Email" ? `IF($F$2="Enabled",${status},"Off")` : status;
  return formula(`=MAP(G5:G,LAMBDA(id,IF(id="","",${enabled})))`);
}
export function setupAlerts({queueId, receiptId, historicalIds = [], utc, emailEnabled = false}) {
  if (!Number.isSafeInteger(queueId) || !Number.isSafeInteger(receiptId) || queueId === receiptId ||
      new Set(historicalIds).size !== historicalIds.length) throw new Error("Invalid sheet IDs or duplicate baseline");
  const headers = ["Customer","Patches","Paid USD","Fulfillment","ChatGPT alert","Backup email","Checkout Session","Payment ID"];
  const queueWidth = [197,125,143,168,164,150,250,218];
  const logWidth = [252,112,160,207,435];
  const sheet = (sheetId, title, columns, frozenRowCount) => ({
    addSheet: {properties: {sheetId, title, gridProperties: {columnCount: columns, frozenRowCount}}}
  });
  const widths = (sheetId, columns) => columns.map((pixelSize, i) => ({
    updateDimensionProperties: {range: {sheetId, dimension: "COLUMNS", startIndex: i, endIndex: i+1},
      properties: {pixelSize}, fields: "pixelSize"}
  }));
  return [
    sheet(queueId, QUEUE, 8, 4), sheet(receiptId, RECEIPTS, 5, 1),
    at(queueId,0,0,[row("Last full scan (UTC)","Scan health","Paid orders checked","Open discrepancies","","Email backup")]),
    at(queueId,1,1,[{values: [formula('=IF(A2="","Never checked",IF(NOW()-A2>3/24,"Check overdue","Current"))')]}]),
    at(queueId,1,5,[row(emailEnabled ? "Enabled" : "Off")]),
    at(queueId,3,0,[row(...headers),{values: [
      sourceColumn("B"),sourceColumn("C"),sourceColumn("D"),sourceColumn("F"),
      alertState("ChatGPT","Published"),alertState("Email","Inbox verified"),sourceColumn("A"),sourceColumn("K")
    ]}]),
    at(receiptId,0,0,[row("Checkout Session","Channel","Outcome","Recorded UTC","Evidence")]),
    format(range(queueId,0,1,0,6),head), format(range(queueId,3,4,0,8),head), format(range(receiptId,0,1,0,5),head),
    format(range(queueId,1,2,0,1),{numberFormat: {type:"DATE_TIME",pattern:"yyyy-mm-dd hh:mm"}}),
    {repeatCell: {range: {sheetId:queueId,startRowIndex:4,startColumnIndex:2,endColumnIndex:3},
      cell: {userEnteredFormat:{numberFormat:{type:"CURRENCY",pattern:'"$"#,##0.00'}}},fields:"userEnteredFormat.numberFormat"}},
    ...widths(queueId,queueWidth), ...widths(receiptId,logWidth),
    ...historicalIds.flatMap(id=>receiptBatch(receiptId,id,"Cutover","Known at cutover",utc,
      "Reconciled before alert cutover. Historical delivery unknown."))
  ];
}

// Read private input from stdin. The caller authenticates to Sheets separately.
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const {action, args} = JSON.parse(readFileSync(0, "utf8"));
  const commands = new Map([["install",setupAlerts],["receipt",receiptBatch],["repair",repairOrderBatch]]);
  const command = commands.get(action);
  if (!command || !Array.isArray(args)) throw new Error("Expected install, receipt or repair with an args array");
  process.stdout.write(JSON.stringify({requests:command(...args)}) + "\n");
}
