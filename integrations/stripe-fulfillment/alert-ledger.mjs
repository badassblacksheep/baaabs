// Generate a one-time, additive Sheets batchUpdate for a private fulfillment ledger.
// Calling the batch twice fails atomically because the tab titles and IDs already exist.
import {readFileSync} from "node:fs";
import {pathToFileURL} from "node:url";

import {QUEUE, RECEIPTS, ORDERS, LOG, formula, row, at, range, format, head,
  repairOrderBatch, receiptBatch} from "./ledger.mjs";
export {QUEUE, RECEIPTS, orderMarker, repairOrderBatch, receiptBatch} from "./ledger.mjs";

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
    at(queueId,0,0,[row("Last full scan (UTC)","Scan health","Orders checked","Open discrepancies","","Email backup")]),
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
