import {createHmac,timingSafeEqual} from "node:crypto";
import {Buffer} from "node:buffer";

export const encoder = new TextEncoder();
export const b64url = bytes => Buffer.from(bytes).toString("base64url");
export const json = (data,status=200) => Response.json(data,{status,headers:{"cache-control":"no-store"}});

export function verify(raw,header,secret) {
  const fields = (header || "").split(",").map(part=>part.trim().split("="));
  const times = fields.filter(([key])=>key === "t");
  if (times.length !== 1 || !/^\d+$/.test(times[0][1])) return false;
  const timestamp = times[0][1];
  if (Math.abs(Date.now()/1000-Number(timestamp)) > 300) return false;
  const digest = createHmac("sha256",secret).update(timestamp + ".").update(raw).digest();
  return fields.some(([key,signature])=>key === "v1" && /^[0-9a-f]{64}$/.test(signature) &&
    timingSafeEqual(Buffer.from(signature,"hex"),digest));
}
