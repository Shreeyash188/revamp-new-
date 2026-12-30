import test from "node:test";
import assert from "node:assert/strict";
import { boundaryChecks, compareLimit } from "./client/src/lib/boundaryReview.ts";

const patch = (before, after) => "--- a/a.py\n+++ b/a.py\n@@ -3 +3 @@\n-" + before + "\n+" + after;
test("only changed comparisons are suggested and the actual counterexample is shown", () => {
  const checks = boundaryChecks(patch("if count < 0: return -1", "if count < 0 or count >= 15: return -1"));
  assert.equal(checks.length, 1);
  assert.equal(checks[0].limit, 14);
  assert.equal(compareLimit(checks[0], "15").witness, 15);
  assert.equal(compareLimit(checks[0], "14").status, "match");
  assert.equal(compareLimit(checks[0], "11").witness, 12);
});

test("handles negative lower limits, strict inequalities and invalid inputs", () => {
  const [check] = boundaryChecks(patch("pass", "if days <= -3: return -1"));
  assert.equal(check.limit,-2);
  assert.equal(compareLimit(check,"-3").witness,-3);
  assert.equal(compareLimit(check,"1").witness,0);
  for (const raw of ["", "2.5","1e3", "1234567890123456789","NaN"])
    assert.equal(compareLimit(check,raw).status,"invalid");
});

test("no suggestions for unsupported, unchanged or ambiguous conditions", () => {
  for (const text of ["if a < 5 and b > 3: return -1", "# if a > 9: return -1",
                      "if a > 2.5: return -1", "if b > get(): return -1",
                      "if a > 05: return -1", "if n > 4: return 100"]) {
    assert.deepEqual(boundaryChecks(patch("pass",text)),[]);
  }
  assert.deepEqual(boundaryChecks(patch("if a<0: return -1", "if a < 0: return -1")),[]);
  assert.deepEqual(boundaryChecks(patch("pass","if n > 4: return -1").repeat(2)),[]);
});
