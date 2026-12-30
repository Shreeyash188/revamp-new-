# Phase 5 candidate trial

Search and replacement strings still refer to the original file. Each search
must resolve to one location after checking any optional one-based anchor
and enclosing method. Overlaps cancel the entire candidate. The optional
source_fingerprint is specific to this request and source snapshot.

A response can instead include an action (need_context, multi_file or defer)
and a nonempty reason. This ends generation with no patch. Only a fixed
description is returned to avoid forwarding untrusted text. New imports
outside the language allowlist and existing module names also require
review. These checks inspect source imports and cannot verify package
installation or runtime resolution.

The default limits are 40 added plus removed lines and a 30-line window.
Only standalone approved import insertions can sit outside that window by
default. An explicit larger server limit requires structural evidence of
the same method before and after the edit when the default is exceeded.

| Context | Output token cap |
| --- | ---: |
| Local | 1,024 |
| Method | 2,048 |
| Framework | 4,096 |
| Cross-file | 8,192 |

AI_FIX_MAX_TOKENS can lower any cap. Its fallback is 4,096. With
AI_FIX_TELEMETRY=1, request diagnostics include the output limit, incomplete
status, provider token counts and reported cost when available. Missing
cost is unknown. Keep provider units separate.

## Evaluation

The offline suite replays five held-out edits against expected text and
uses simulated responses for the budget and interruption checks. It does
not measure live generation quality or savings. Before expanding the trial,
compare paired runs on the same held-out findings, model and verification
settings with each switch enabled separately. Track verified correctness,
incomplete responses and total usage including retries. If correctness
declines, set AI_FIX_PROMPT_V2=0 or AI_FIX_ADAPTIVE_OUTPUT=0 for the
regressing change and repeat the comparison.
