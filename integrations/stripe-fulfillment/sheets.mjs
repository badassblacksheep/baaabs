import {b64url, encoder} from "./auth.mjs";
async function googleToken(env) {
  const account=JSON.parse(env.GOOGLE_SERVICE_ACCOUNT_JSON);
  const now=Math.floor(Date.now()/1000);
  const header=b64url(encoder.encode(JSON.stringify({alg:"RS256",typ:"JWT"})));
  const claims=b64url(encoder.encode(JSON.stringify({iss:account.client_email,scope:"https://www.googleapis.com/auth/spreadsheets",aud:"https://oauth2.googleapis.com/token",iat:now,exp:now+3600})));
  const pem=account.private_key.replace(/-----BEGIN PRIVATE KEY-----|-----END PRIVATE KEY-----|\s/g,"");
  const bytes=Uint8Array.from(atob(pem),c=>c.charCodeAt(0));
  const key=await crypto.subtle.importKey("pkcs8",bytes,{name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"},false,["sign"]);
  const signature=b64url(await crypto.subtle.sign("RSASSA-PKCS1-v1_5",key,encoder.encode(header+"."+claims)));
  const r=await fetch("https://oauth2.googleapis.com/token",{method:"POST",headers:{"content-type":"application/x-www-form-urlencoded"},body:new URLSearchParams({grant_type:"urn:ietf:params:oauth:grant-type:jwt-bearer",assertion:header+"."+claims+"."+signature})});
  if(!r.ok)throw new Error("Google token failed: "+r.status);
  return (await r.json()).access_token;
}
async function googleReadOrWrite(url, token, body) {
  const response = await fetch(url, {
    method: body ? "POST" : "GET",
    headers: {authorization: "Bearer " + token, "content-type": "application/json"},
    body: body && JSON.stringify(body)
  });
  if (!response.ok) throw new Error("Sheets request failed: " + response.status);
  return response.json();
}

import {ORDER_HEADERS, ORDERS, LOG, QUEUE, RECEIPTS, Review, at, row, repairOrderBatch, receiptBatch} from "./ledger.mjs";

export const RECEIPT_HEADERS = ["Checkout Session","Channel","Outcome","Recorded UTC","Evidence"];

export async function openLedger(env) {
  const token = await googleToken(env);
  const base = "https://sheets.googleapis.com/v4/spreadsheets/" + encodeURIComponent(env.LEDGER_ID);
  const read = async range => {
    const query = new URLSearchParams({valueRenderOption:"UNFORMATTED_VALUE", ranges:range});
    const data = await googleReadOrWrite(base + "/values:batchGet?" + query, token);
    if (data.valueRanges?.length !== 1) throw new Error("Incomplete Sheets read");
    return data.valueRanges[0].values || [];
  };
  const meta = () => googleReadOrWrite(base + "?fields=sheets(properties(sheetId,title)),namedRanges(name,namedRangeId,range)", token);
  const batch = requests => googleReadOrWrite(base + ":batchUpdate", token, {requests});
  async function checked(tab, id) {
    const data = await meta();
    if (!data.sheets?.some(s => s.properties.sheetId === id && s.properties.title === tab)) throw new Error("Unexpected ledger tab");
    return data.namedRanges || [];
  }
  const ordersId = Number(env.ORDERS_SHEET_ID), receiptsId = Number(env.RECEIPTS_SHEET_ID);
  async function orders() {
    const [headers, ...rows] = await read(ORDERS + "A1:M");
    if (JSON.stringify(headers) !== JSON.stringify(ORDER_HEADERS)) throw new Error("Ledger header mismatch");
    return rows;
  }
  async function receipts() {
    const [headers, ...rows] = await read(LOG + "A1:E");
    if (JSON.stringify(headers) !== JSON.stringify(RECEIPT_HEADERS)) throw new Error("Receipt header mismatch");
    return rows;
  }
  // Read the markers before the rows. An append that races these reads is then
  // either visible in the rows or rejected by Sheets when its marker collides.
  async function commit(tab, id, prepare) {
    async function inspect() {
      const markers = await checked(tab, id);
      const requests = await prepare();
      if (!requests.length) return [];
      const key = requests[0].addNamedRange.namedRange.name;
      if (markers.some(m => m.name === key || m.namedRangeId === key)) throw new Review("Marker without matching row");
      return requests;
    }
    const requests = await inspect();
    if (!requests.length) return "already recorded";
    try {
      await batch(requests);
    } catch (error) {
      if (!(await inspect()).length) return "already recorded";
      throw error;
    }
    return "created";
  }
  return {orders, receipts,
    save(order) {
      return commit("Orders & Fulfillment", ordersId, async () => {
        const requests = repairOrderBatch(ordersId, ORDER_HEADERS, await orders(), order);
        if (requests.length && order.review.length) throw new Review("Payment review before adding fulfillment");
        return requests;
      });
    },
    saveReceipt(receipt) {
      const [session, channel, outcome, utc, evidence] = receipt;
      return commit(RECEIPTS, receiptsId, async () => {
        const matches = (await receipts()).filter(r => r[0] === session && r[1] === channel && r[2] === outcome);
        if (matches.length) {
          if (matches.length !== 1 || Date.parse(matches[0][3]) !== Date.parse(utc) || matches[0][4] !== evidence)
            throw new Review("Receipt time or evidence conflict");
          return [];
        }
        return receiptBatch(receiptsId, session, channel, outcome, utc, evidence);
      });
    },
    async finish(utc, count, discrepancies) {
      const id = Number(env.ALERTS_SHEET_ID);
      await checked(QUEUE, id);
      await batch([at(id,1,0,[row(utc / 86400000 + 25569)]), at(id,1,2,[row(count, discrepancies)])]);
    }
  };
}
