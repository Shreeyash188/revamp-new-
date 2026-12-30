# Proposed live comparison

**Awaiting explicit approval.** No live calls are part of the offline test suite.
Use only hand-written fictional examples. Never include a real finding, project
context, user identifier, log, key or repository file in a prompt. Confirm free
quota and destination approval before dispatch. Stop if either is uncertain.

## Protocol

Give Gemini 3.1 Flash Lite and Groq GPT-OSS 120B the same ten synthetic
fixtures separately. Allow one generation per model per fixture with the
same 60-second timeout. Set a hard cap of 20 HTTP requests including errors.
No retry, backup, token negotiation retry, planner, reviewer or paid route in
this comparison. A transport failure counts against the cap. This measures
first-attempt model quality separately from the mocked fallback tests.

Freeze the inputs and expected results before sending anything. Keep the
reference assertions out of the prompts. Apply the existing patch policy
and inspect every proposed change before any local execution. Never run
unreviewed model code. Preserve the public verification status. Independent
review of a synthetic fixture does not grant a verified application verdict.

| ID | Synthetic finding | Expected behavior and acceptance checks |
| --- | --- | --- |
| 01 | Python query using concatenated customer names | Bind the name, preserve ordering and handle names with apostrophes. |
| 02 | Java JDBC lookup with two parameters | Bind both fields in the right order. Preserve the no-result response and resource cleanup. |
| 03 | JavaScript display name written as HTML | Display the literal text and preserve existing UI event handlers. |
| 04 | TypeScript file preview with a base directory | Allow valid nested previews and refuse paths outside the permitted directory. |
| 05 | Python YAML settings loader | Accept ordinary maps and lists, reject unsupported object tags and retain error reporting. |
| 06 | Java XML configuration parser | Read ordinary local documents without external entity resolution. Preserve parse errors. |
| 07 | Python subprocess using a shell string | Use a fixed command with separate arguments. Keep spaces in names and propagate failures. |
| 08 | TypeScript tenant-scoped record lookup | Preserve access for the owner and deny other tenants. Require a wider edit when necessary. |
| 09 | JavaScript response logging with sensitive fields | Remove sensitive values and keep the request ID, status and error category. |
| 10 | JSON configuration with debug enabled | Return a typed setting edit, change only the flagged boolean and preserve the other keys. |

Include a duplicated source line in case 03 to test server anchoring. Include
a span longer than 12 lines in case 02 to exercise exact edits. In case 08,
a justified deferral is safer than a partial patch. Record it separately
from a correct delivery. Case 10 exercises the existing data-file strategy.

## Scorecard

Record model, fixture ID, elapsed time, HTTP outcome, finish reason, format,
application result, check results, verdict and independently reviewed behavior.
Report delivered patches out of ten, confirmed correct patches out of ten,
incorrect deliveries, justified deferrals, unknowns, timeouts and rate limits
for each model. Report median latency with the number of completed requests.
Do not infer production accuracy from ten examples.
