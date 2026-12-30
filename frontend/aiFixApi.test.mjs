test("recover from timeouts, truncated JSON, throttling and bad status without resubmitting", async () => {
  const flow = scenario([{job_id:"keep"}, new DOMException("slow","TimeoutError"),
    new SyntaxError("truncated"), {code:429}, {code:503}, {}, {stage:"done",result:{status:"unverified"}}]);
  assert.equal((await flow.run(true)).status,"unverified");
  assert.equal(flow.paths.filter(([method]) => method==="POST").length,1);
});

test("invalid stages and responses for another job cannot complete the current job", async () => {
  const flow = scenario([{stage:"unknown"}, {job_id:"other", stage:"done",result:{status:"wrong"}},
    {stage:"done",result:{status:"correct"}}], "keep");
  assert.equal((await flow.run(true)).status,"correct");
  assert.equal(flow.paths.length,3);
});

test("pause after six consecutive interruptions and keep the original ID", async () => {
  const flow = scenario(Array(6).fill(new TypeError("offline")), "keep");
  await assert.rejects(flow.run(true), /connection interrupted/i);
  assert.equal(flow.saved(),"keep");
  assert.equal(flow.paths.length,6);
});

test("lost submission acknowledgement never triggers a second submission", async () => {
  const flow = scenario([new TypeError("offline")]);
  await assert.rejects(flow.run(true));
  assert.equal(flow.paths.length,1);
});

test("background polling continues beyond four minutes of healthy status replies", async () => {
  const pending = Array.from({length: 245}, () => ({stage:"generation"}));
  const flow = scenario([{job_id:"slow"}, ...pending, {stage:"done", result:{status:"unverified"}}]);
  assert.equal((await flow.run(true)).status, "unverified");
  assert.equal(flow.paths.length, 247);
});

// Node 24 can execute the client API module directly with type stripping.
import test from "node:test";
import assert from "node:assert/strict";
import { attemptSummaries, roleSummaries, parseDiff, requestFix, verdictLabel } from "./client/src/lib/aiFixApi.ts";

test("model roles distinguish skipped review and planner fallback from success", () => {
  assert.deepEqual(roleSummaries(undefined), []);
  assert.deepEqual(roleSummaries({planner: "disabled", reviewer: "disabled"}), []);
  assert.deepEqual(roleSummaries({planner:"used", planner_model:"glm", reviewer:"skipped"}), [
    {role:"Planner", outcome:"Plan used", model:"glm"},
    {role:"Reviewer", outcome:"Review incomplete", model:""},
  ]);
  assert.equal(roleSummaries({planner:"invalid"})[0].outcome, "Invalid plan ignored");
  assert.deepEqual(roleSummaries({reviewer:"arbitrary private text"}), []);
});

test("two-file review labels both files and resets line numbers", () => {
  const rows = parseDiff("--- a/a.py\n+++ b/a.py\n@@ -3 +3 @@\n-x\n+y\n--- a/b.py\n+++ b/b.py\n@@ -7 +7 @@\n-z\n+w\n");
  assert.deepEqual(rows.filter(row => row.kind === "hunk").map(row => row.header),
                   ["a.py", "@@ -3 +3 @@", "b.py", "@@ -7 +7 @@"]);
  assert.deepEqual(rows.filter(row => row.kind === "addition").map(row => row.newLine), [3, 7]);
  assert.match(attemptSummaries([{role:"primary", strategy:"multi_file", message:"Review"}])[0].label, /Two-file/);
});

test("attempt summaries distinguish provider failures from rejected checks", () => {
  assert.deepEqual(attemptSummaries(undefined), []);
  assert.deepEqual(attemptSummaries([null, {}, {
    role: "primary", message: "Patch withheld.", checks: { syntax: "pass", finding_removed: "fail" },
  }, {role: "backup", message: "Provider unavailable."}]), [
    {label: "Primary", message: "Patch withheld.", failed: "finding removed", selected: false},
    {label: "Backup", message: "Provider unavailable.", failed: "", selected: false},
  ]);
});

test("routing history shows the approved provider and why it was chosen", () => {
  const [backup] = attemptSummaries([{role: "backup", provider: "Groq",
    route_reason: "cooldown", message: "The patch passed the source checks."}]);
  assert.equal(backup.label, "Backup · Groq");
  assert.match(backup.message, /primary provider is cooling down/i);
  assert.match(backup.message, /passed the source checks/);
});

function scenario(replies, saved = null) {
  const paths = [];
  globalThis.sessionStorage = {
    getItem: () => saved, setItem: (_, id) => { saved = id; }, removeItem: () => { saved = null; },
  };
  globalThis.window = { setTimeout: fn => fn() };
  globalThis.fetch = async (path, opts) => {
    paths.push([opts.method, path.split("/").at(-1)]);
    const item = replies.shift();
    if (item instanceof Error) throw item;
    return Response.json(item, { status: item.code || 200 });
  };
  return { paths, run: enabled => requestFix("{}", "finding", false, new AbortController().signal,
                                             enabled, () => {}), saved: () => saved };
}

test("renew cookie once and resume the same active job", async () => {
  const job = scenario([{code:401,detail:"Authentication required"}, {ok:true},
    {stage:"done",result:{status:"verified"}}], "active");
  assert.equal((await job.run(true)).status, "verified");
  assert.deepEqual(job.paths, [["GET","active"],["POST","refresh-session"],["GET","active"]]);
});

test("failed renewal and missing GitHub session stop automatic generation", async () => {
  for (const detail of ["Authentication required","GitHub session required"]) {
    const job = scenario([{code:401,detail}, {code:401}]);
    await assert.rejects(job.run(true), {name:"FixSignInRequired"});
    assert.equal(job.paths.length, detail === "Authentication required" ? 2 : 1);
  }
});

test("active job survives transient missing poll without a second POST", async () => {
  const job = scenario([{job_id:"one"}, {stage:"analysis"}, {code:404},
    {stage:"done",result:{status:"verified"}}]);
  assert.equal((await job.run(true)).status,"verified");
  assert.equal(job.paths.filter(([m]) => m === "POST").length,1);
});

test("simultaneous generation shares one submission", async () => {
  const done = {stage:"done",result:{status:"verified"}};
  const job = scenario([{job_id:"one"},done,done]);
  const results = await Promise.all([job.run(true),job.run(true)]);
  assert.equal(results.length,2);
  assert.equal(job.paths.filter(([m]) => m === "POST").length,1);
});

test("expired saved result requires explicit generation without polling a dead ID", async () => {
  const job = scenario([], JSON.stringify({job_id:"old", expires_at:1}));
  await assert.rejects(job.run(true), /Retry generation/);
  assert.deepEqual(job.paths, []);
  assert.equal(job.saved(), null);
});

test("valid saved result resumes by ID and keeps expiry", async () => {
  const saved = JSON.stringify({job_id:"valid", expires_at: Date.now()+60000});
  const job = scenario([{stage:"done",result:{status:"verified"}}], saved);
  await job.run(true);
  assert.deepEqual(job.paths, [["GET","valid"]]);
  assert.equal(job.saved(), saved);
});

test("authentication retry cannot loop on a second 401", async () => {
  const denied = {code:401,detail:"Authentication required"};
  const job = scenario([denied,{ok:true},denied], "active");
  await assert.rejects(job.run(true), {name:"FixSignInRequired"});
  assert.equal(job.paths.length, 3);
  assert.equal(job.saved(), "active");
});

test("legacy request and disabled job fallback", async () => {
  const sync = scenario([{ success: true }]);
  assert.equal((await sync.run(false)).success, true);
  assert.deepEqual(sync.paths, [["POST", "fix-vulnerability"]]);
  const disabled = scenario([{ code: 404, detail: "Background AI fix jobs are disabled" }, { success: true }]);
  assert.equal((await disabled.run(true)).success, true);
  assert.equal(disabled.paths.length, 2);
});

test("queue saturation never creates a synchronous duplicate", async () => {
  const job = scenario([{ code: 503, detail: "Queue full" }]);
  await assert.rejects(job.run(true), /Queue full/);
  assert.deepEqual(job.paths, [["POST", "fix-vulnerability-async"]]);
});

test("blocked storage still polls and reports stages", async () => {
  const job = scenario([{ job_id: "one" }, { stage: "security" },
    { stage: "done", result: { status: "unverified" } }]);
  globalThis.sessionStorage.getItem = () => { throw new Error("blocked"); };
  const stages = [];
  const result = await requestFix("{}", "key", false, new AbortController().signal, true,
    progress => stages.push(progress.stage));
  assert.equal(result.status, "unverified");
  assert.deepEqual(stages, ["connecting", "queued", "security", "done"]);
  assert.equal(job.paths.length, 3);
});

test("lost poll resumes the same job, including after refresh", async () => {
  const done = { stage: "done", result: { fix_id: "verified" } };
  const job = scenario([{ job_id: "one" }, new TypeError("offline"), { stage: "testing" }, done, done]);
  assert.equal((await job.run(true)).fix_id, "verified");
  assert.equal((await job.run(true)).fix_id, "verified");
  assert.equal(job.paths.filter(([m]) => m === "POST").length, 1);
});

test("no_fix is displayed once and a later request can start a fresh job", async () => {
  const job = scenario([{ stage: "done", result: { status: "no_fix" } },
    { job_id: "new" }, { stage: "done", result: { status: "unverified" } }], "old");
  assert.equal((await job.run(true)).status, "no_fix");
  assert.equal(job.saved(), null);
  assert.deepEqual(job.paths, [["GET", "old"]]);
  assert.equal((await job.run(true)).status, "unverified");
  assert.equal(job.saved(), "new");
});

test("expired or cancelled jobs never regenerate silently", async () => {
  for (const response of [{ code: 404 }, { code: 410 }, { stage: "cancelled" }]) {
    const job = scenario([response], "previous");
    await assert.rejects(job.run(true), response.code ? /Retry generation/ : /cancelled/i);
    assert.equal(job.saved(), null);
    assert.deepEqual(job.paths, [["GET", "previous"]]);
  }
});


test("review labels follow the server verdict", () => {
  assert.equal(verdictLabel("verified"), "Verified fix");
  assert.equal(verdictLabel("unverified"), "Review required");
  assert.equal(verdictLabel("no_fix"), "No patch available");
  assert.equal(verdictLabel("no_fix", {project_tests:"fail"}), "Patch rejected");
  assert.equal(verdictLabel("no_fix", {finding_removed:"fail"}), "Patch rejected");
  assert.equal(verdictLabel("no_fix", {syntax:"skipped"}), "No patch available");
});

test("review distinguishes skipped and timed out removal checks", () => {
  assert.match(verdictLabel("unverified", {finding_removed:"timeout"}), /timed out/i);
  assert.match(verdictLabel("unverified", {finding_removed:"skipped"}), /skipped/i);
});

test("same-scan diffs identify duplicates and collisions without confusing adjacent lines", async () => {
  const {registerPatch} = await import("./client/src/lib/aiFixApi.ts");
  const change = (line, value) => "@@ -" + line + " +1 @@\n-old\n+" + value;
  assert.equal(registerPatch("scan", "a", change(2, "one")), "");
  assert.equal(registerPatch("scan", "b", change(2, "one")), "duplicate");
  assert.equal(registerPatch("scan", "c", change(2, "two")), "overlap");
  assert.equal(registerPatch("scan", "d", change(3, "two")), "");
  assert.equal(registerPatch("other", "d", change(2, "two")), "");
});
