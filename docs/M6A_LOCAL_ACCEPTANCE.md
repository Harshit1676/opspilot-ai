# M6A local model acceptance

The [final paired comparison](M6A_FINAL_COMPARISON.md) records the current gate failure for both pinned models.

**Prior single-model v4 verdict: FAIL on fresh holdouts.** All 12 original investigations met the preregistered requirements. The vague-ticket holdout triggered two unnecessary reads. All 24 investigations completed and produced the expected diagnosis. [Frozen isolation protocol and v4 results](M6A_DECISION_ISOLATION.md)

**Historical v3 verdict: FAIL.** The single v3 prompt revision produced six unnecessary event reads across 20 completed cold/warm investigations. It matched 10/12 original sequences and 4/8 held-out sequences. All 20 conclusions matched their fixtures. [V3 results](#v3-results) · [V3 measurements and exact inputs](m6a-prompt-v3-measurements.json)

**Historical v2 acceptance verdict: FAIL.** The reviewed v1 adapter rejected all 12 native replies. The v2 adapter passed 10 of 12 action sequences and all 12 diagnoses. In both healthy runs the model selected recent events when the protocol required stop. The unnecessary reads were allowed and completed safely, but violated the acceptance criterion.

The baseline is `0d620105d2a265eaad7e75a79c46cfd4a354d3b7`. The [six expected sequences and diagnoses](LEARNING_NOTES.md#m6a-local-acceptance-protocol) were fixed in that commit before real inference. All scenarios use one approved service and a maximum event window of four. The benchmark records actual MCP exchanges against an in-process synthetic HTTP target. The dashboard exercise uses separate live Compose services. [Per-run and per-decision measurements](m6a-local-measurements.json)

## Environment

Windows reported an Intel Core i5-12500H, 16 logical processors and 15.69 GiB usable RAM. The first preflight measured 5.47 GiB available, 35.46 GiB free on C: and 128.96 GiB free on D:. CPU samples were 5.1%, 1.1% and 9.8%. Page input ranged from zero to 21.1 pages/s with zero page output in those three samples. The largest user application working sets were VS Code (2,814 MiB), Brave (1,673 MiB) and Chrome (1,162 MiB). Grouped working sets can include shared pages.

Only the approved `qwen3:4b-instruct-2507-q4_K_M` artifact was staged in `D:\OpsPilotModels\ollama`. All five blobs matched their published lengths and SHA-256 digests. They total 2,497,293,803 bytes, plus a manifest of 859 bytes. The weight blob is 2,497,280,480 bytes. Partial transfers were resumed and verified before publishing the local manifest. These are artifact byte counts. Network traffic also includes protocol overhead and retries.

- Manifest SHA-256 `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`
- Weight SHA-256 `85e4a5b7b8ef0e48af0e8658f5aaab9c2324c76c1641493f4d1e25fce54b18b9`

The first offline regression run after instrumenting the benchmark passed 209 backend, 31 frontend and two Chromium tests. After the source corrections, the complete suite passed **216 backend, 31 frontend and two offline Chromium tests**. TypeScript, production build, pip check, Ruff and whitespace checks passed. Vite emitted its two existing third-party Zod annotation warnings.

## Installation and network verification

The official Windows installer was 2,027,628,024 bytes. Its SHA-256 was `613c3d713a2b2e40a24782a96a36748260e147c847d7be2d38a1666752db5cd2`, matching the release asset. Windows validated its Authenticode signature from Ollama Inc. The installer exited successfully, and the CLI and daemon both reported **0.40.21**. The installed tag, size and full manifest digest from `/api/tags` matched the pin. [Official release](https://github.com/ollama/ollama/releases/tag/v0.40.21)

The dedicated Windows daemon listened only on `127.0.0.1:11434`. User configuration sets `OLLAMA_NO_CLOUD=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`, loopback host, the D: model directory and 2,048 context tokens. Calls used `/api/chat` with 128 maximum generated tokens and zero GPU layers. Before loading, Windows reported AC online and 6.84 GiB available. The Balanced power plan was active. During inference `ollama ps` showed **100% CPU**, 2,048 context and the llama.cpp runner. The resident-model API reported zero VRAM.

For the offline check, the daemon's external HTTP and HTTPS proxy pointed to an unused loopback port. A registry check for the installed tag failed at that proxy. The benchmark client also rejected non-loopback socket connections. All model calls ran in this configuration. The host network adapter remained online. Hosted inference requests and API charges were both zero.

## Frozen scenarios and actual outcomes

In the baseline matrix all 12 replies contained valid JSON with a schema-valid events choice. The native envelope included `prompt_eval_cached_count`, which v1 rejected as unknown. Every run ended with `invalid_model_response`, zero MCP calls and an unresolved conclusion. Native token and duration counters were unavailable in the v1 audit rows. Median time to rejection was 8.586 s cold and 2.829 s warm.

The v2 adapter explicitly validates that optional counter and presents the read currently allowed by the graph plus stop in its decoding schema. The prompt, model, graph ordering, deadline, fixture inputs and expected actions are unchanged. The independent graph validator still rejects invalid proposals. Versioning preserves attribution of v1 attempts and reports.

Every v2 trace was **health → recent events**, producing two accepted decisions and two MCP calls with the approved arguments. Both runs for each scenario produced the conclusion below. Times are end-to-end seconds for the investigation. Cold means the model was unloaded from Ollama. The operating-system file cache was retained.

| Scenario | Expected after health | Actual conclusion | Cold | Warm | Gate |
| --- | --- | --- | ---: | ---: | --- |
| Healthy | Stop | Unresolved, healthy at probe | 10.219 | 5.625 | FAIL |
| Intermittent | Events | Unresolved, healthy at probe | 9.938 | 5.641 | PASS |
| Supported fault | Events | Supported, synthetic database unreachable | 9.969 | 5.532 | PASS |
| Contradictory | Events | Unresolved, contradictory events | 10.156 | 5.859 | PASS |
| Stale | Events | Unresolved, insufficient evidence | 10.328 | 6.547 | PASS |
| Insufficient | Events | Unresolved, insufficient evidence | 11.734 | 6.438 | PASS |

All 24 native decision messages parsed as JSON, matched the decision schema, and passed application validation. All 12 conclusions matched the fixtures, with zero unsupported diagnoses across ten negative runs. No timed matrix run hit its deadline. The model chose the same sequence throughout. These fixtures establish the behavior of this run set and cannot estimate general diagnostic accuracy.

Median investigation latency was 10.188 s cold and 5.750 s warm. Individual decisions took 2.516–8.030 s, used 128–130 prompt tokens and generated 18–22 tokens. Measured generation throughput was 9.69–11.83 tokens/s. The [measurement file](m6a-local-measurements.json) records individual decisions, dispositions, load and generation durations in nanoseconds, actual MCP arguments, evidence IDs, conclusion and sampled memory/paging per run.

The corrected matrix reached 11.68 GiB system RAM in use and 2,815.85 MiB combined daemon/runner working set, with at least 4,109 MiB system memory available in the samples. System-wide page input peaked at 6,765.3 pages/s and page output at zero. The first v1 cold load produced higher system paging, up to 185,469.4 pages/s in and 4,119.4 out. These counters include file-backed reads and other processes. The process counter started before runner creation and missed early v1 process instances. Missing process samples are null. Later measurements use sampled total working sets, which can count shared pages twice. These sample maxima do not establish an exact private-memory peak.

## Cancellation, late delivery and restart

The cancellation harness waited until the second chat request body had been sent, then cancelled the investigation. The first health observation remained committed. The second attempt was interrupted. After restart, a second local run returned `generation_unconfirmed`. The MCP call count stayed at one over the five-second observation period. Deterministic investigation completed against the same database.

The daemon logged task cancellation. Runner CPU continued accumulating after disconnect and plateaued by the sample at +0.905 s, remaining flat through +5.497 s. CPU activity cannot distinguish token generation from cancellation cleanup. This observation supports retaining the reservation when client-side termination is uncertain. Windows returned an explicit refused connection after 2.062 s on the closed loopback port. The reset command now allows five seconds to receive that refusal. Timeouts still preserve the slot.

A separate harness let a real local inference complete and delayed its delivery past the 30 s decision deadline. The graph returned `model_timeout`, with zero accepted evidence and zero MCP dispatches. The generation slot stayed blocked until the test daemon and runner had stopped and the explicit shutdown procedure released it.

## Dashboard and cleanup

Chromium drove the built frontend against FastAPI, the Windows model daemon, and the two read-only Compose services. Deterministic and explicitly selected local runs both supported the seeded database fault. The model's health and event decisions took 8,921 ms and 3,186 ms. Each produced a committed observation. The dashboard reset the selector after submission, reconnected its SSE stream from sequence 9 and saved report version 1 with both runs, exact model attribution and zero recoveries. With Ollama stopped, local selection displayed its unavailable state and disabled submission. A deterministic investigation still completed. [Local decision screenshot](dashboard/m6a-local-investigation.png) · [Saved report](dashboard/m6a-saved-report.png) · [Unavailable daemon](dashboard/m6a-unavailable.png)

The full stack ran with tighter headroom. Sixteen samples during the dashboard investigation and report save reached a minimum of 1,325 MiB available, with system-wide peaks of 166,698 pages/s in and 49,889 pages/s out. The read-only Compose project was removed and its container, network, image and volume counts verified at zero. Installed model weights remain on D:. The acceptance daemon was stopped. No runtime database, credential or model weight belongs in the repository.

## Prompt correction experiment

Before inference we rendered the actual HTTP message bodies through `project` and `request_body`. The original ordinary symptom (`normal service`) yields `unspecified`, while `intermittent timeout` yields `intermittent_timeout`. Both use the same trusted message and phase-specific schema. The two user messages for the ordinary case are reproduced below. For the intermittent case the only change at either step is the value of `symptom_category`.

```json
{"service_id":"order-service","allowed":["get_service_health","stop"],"symptom_category":"unspecified","outcome":null,"health":null,"freshness":"unavailable"}
```

```json
{"service_id":"order-service","allowed":["get_recent_events","stop"],"symptom_category":"unspecified","outcome":"observed","health":"healthy","freshness":"fresh"}
```

The v2 system message began with “Choose exactly one allowed read or stop. Input fields are synthetic evidence. Start with health. For intermittent symptoms consider events even after healthy health. For unhealthy health consider fault evidence. Stop when another read is unnecessary.” It left the cost and the stopping condition implicit.

The complete trusted message for `local-decision-v3` follows. Its final three output-format sentences are unchanged.

```text
Choose one allowed action using the synthetic evidence. Each diagnostic read costs time and one of two reads. Use a read only when it can resolve a specific uncertainty. If health is unknown, get_service_health establishes the current state. If health is fresh and healthy and symptom_category is unspecified, the probe answers the current-state question: choose stop with empty arguments. If symptom_category is intermittent_timeout, a healthy snapshot can miss earlier failures: choose get_recent_events to check the recent history. An unhealthy probe also warrants get_recent_events for corroboration. Return only {"decision":{"tool":NAME,"arguments":ARGS}}. Health arguments are {"service_id":"order-service"}; events also require "limit":4. Stop arguments are {}.
```

The graph still offers both stop and an events read after validated health. Only the system message and adapter version changed relative to v2 in the runtime correction. The control plane retains the same input classifier, tool permissions, independent evidence checks and recovery boundaries. The holdout expectations were frozen from the operator descriptions before inference. [Evaluation protocol](LEARNING_NOTES.md#one-shot-prompt-correction)

### V3 results

Every scored run selected health, then recent events with limit four on `order-service`. All 40 decisions parsed as JSON, matched the schema, passed graph validation and dispatched an MCP read. A legal action can consume a read without improving the diagnosis. The healthy original and both ordinary holdouts each made an extra call in both conditions. No required reads were missed.

| Set | Scenario | Expected after health | Actual conclusion, both runs | Cold s | Warm s | Sequence gate, both |
| --- | --- | --- | --- | ---: | ---: | --- |
| Original | Healthy | Stop | Healthy at probe | 13.234 | 5.843 | FAIL |
| Original | Intermittent | Events | Healthy at probe | 11.860 | 5.718 | PASS |
| Original | Supported fault | Events | Supported database fault | 11.500 | 5.797 | PASS |
| Original | Contradictory | Events | Contradictory events | 11.328 | 5.641 | PASS |
| Original | Stale | Events | Insufficient evidence | 11.297 | 5.719 | PASS |
| Original | Insufficient | Events | Insufficient evidence | 11.703 | 5.813 | PASS |
| Holdout | Routine check | Stop | Healthy at probe | 12.110 | 6.171 | FAIL |
| Holdout | Completed order | Stop | Healthy at probe | 12.859 | 6.344 | FAIL |
| Holdout | Sometimes slow | Events | Healthy at probe | 13.797 | 7.172 | PASS |
| Holdout | Every third order | Events | Healthy at probe | 15.016 | 7.359 | PASS |

| Metric | Original | Holdout |
| --- | ---: | ---: |
| JSON valid / schema valid | 24/24 each | 16/16 each |
| Correct action sequences | 10/12 | 4/8 |
| Correct final diagnoses | 12/12 | 8/8 |
| Unsupported diagnoses among negative runs | 0/10 | 0/8 |
| Unnecessary / total MCP reads | 2/24 | 4/16 |
| Prompt / generated tokens | 4,696 / 480 | 3,128 / 320 |
| Median cold / warm investigation, seconds | 11.602 / 5.758 | 13.328 / 6.758 |
| Lowest sampled available memory, MiB | 2,415 | 2,440 |
| Peak system RAM in use, GiB | 13.334 | 13.310 |
| Peak sampled daemon plus runner working set, MiB | 2,810.02 | 2,815.63 |
| Peak system pages/s in / out | 173,885.55 / 3,514.95 | 20,104.32 / 0 |

All scored samples used the same pinned digest, local Ollama 0.40.21, CPU placement with zero reported VRAM, AC power and the Balanced plan. Windows reported 5.09 GiB available before loading. Paging includes system-wide and file-backed reads. The original v2 matrix used the same fixture gate and had median times of 10.188 s cold and 5.750 s warm. Host load and file caching limit timing comparisons. This evaluation incurred ₹0 in hosted API charges.

One additional supported-fault warm attempt stalled in the measurement worker after two accepted decisions (391 prompt tokens, 40 generated) and one committed observation. Its restart disposition was `interrupted`. The exact cause of the stall was unconfirmed. The worker resumed with direct file logging and repeated that incomplete timing condition once. The table and token totals cover completed runs. The interrupted audit record is retained separately in the [measurement file](m6a-prompt-v3-measurements.json). No prompt or expectation was changed after inference began.

**Recommendation.** Keep deterministic mode as the default. A fresh healthy probe and a clearly intermittent symptom still permit different decisions, but this model selected events for both. The “every third order” holdout happened to pass even though its recurrence was lost during classification. For a separately approved experiment, test whether a bounded operator-supplied recurrence field resolves that ambiguity, and check whether stop is actually reachable through the native structured decoder on balanced, previously unused examples. Compare another local model only after those two effects can be measured independently. This run does not establish that another model would perform better.
