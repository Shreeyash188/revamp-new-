import test from "node:test";
import assert from "node:assert/strict";
import {scanRead, scanRetryDelay, submitScan, validScanReply} from "./client/src/lib/scanNetwork.ts";

test("incomplete and mismatched results are retried while zero findings are valid", () => {
  const status = {scan_id:"one", status:"completed"};
  const result = {...status, vulnerabilities:[], severity_summary:{}};
  assert.equal(validScanReply(status,"one",false),true);
  assert.equal(validScanReply(status,"one",true),false);
  assert.equal(validScanReply(result,"one",true),true);
  assert.equal(validScanReply(result,"two",true),false);
  assert.equal(validScanReply({...result,status:"queued"},"one",true),false);
  assert.equal(validScanReply({...result,status:"unknown"},"one",false),false);
});

test("scan polling backs off then pauses", () => {
  assert.deepEqual([1,2,3,4,5,6].map(scanRetryDelay),[1500,3000,6000,12000,15000,null]);
});

test("repository reads retry a temporary outage once and stop on auth errors", async () => {
  for (const [status,count] of [[503,2],[401,1],[403,1],[429,1]]) {
    let calls = 0;
    globalThis.fetch = async (_, options) => {
      assert.ok(options.signal instanceof AbortSignal);
      return Response.json({}, {status: ++calls === 1 ? status : 200});
    };
    assert.equal((await scanRead("/repos")).status, count === 2 ? 200 : status);
    assert.equal(calls,count);
  }
});

test("failed, partial or lost scan confirmations never repeat a POST", async () => {
  for (const reply of [new TypeError(), new DOMException("timeout","TimeoutError"),
                       new Response("{"),Response.json({}), Response.json({scan_id:"saved"})]) {
    let calls = 0;
    globalThis.fetch = async (_,options) => {
      calls++;
      assert.equal(options.method,"POST");
      assert.ok(options.signal instanceof AbortSignal);
      if (reply instanceof Error) throw reply;
      return reply;
    };
    if (reply instanceof Response && (await reply.clone().json().catch(() => null))?.scan_id)
      assert.equal(await submitScan("/scan"),"saved");
    else await assert.rejects(submitScan("/scan"), /Scan History/);
    assert.equal(calls,1);
  }
});
