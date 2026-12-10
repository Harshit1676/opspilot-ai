# M6A decision failure isolation

## Frozen protocol

Start at `d466f8f`. The pinned CPU model, digest, 2,048 context, 128 output limit and temperature zero match the v3 investigation. No repetitions for unfavorable outcomes. All attempted requests, including incomplete requests, count for reliability. Record wall time, model residency, Windows available RAM and system-wide paging. Cold means unloaded weights; Windows file cache stays intact.

1. Send four new direct operator instructions (two STOP, two EVENTS) with identical messages across three response representations. Use the deployed follow-up union, the same union with only its two references reversed, and a closed single action field with EVENTS first. Use each instruction and schema once cold and once warm, rotating schema order. This gives 24 decisions, eight per schema. Validate against the approved domain choice and arguments. No tools or diagnostic targets are connected. An uncertain generation stops the batch and its started record stays in the denominator.
2. Score fifteen synthetic narratives across routine, periodic, intermittent, persistent and unknown recurrence before any combined trials. Compare v3's three categories on a common vocabulary (unspecified = unknown). The candidate reads text locally and returns exactly one of five enum values. Conflicting or uncertain frequency is unknown. Neither expected actions nor diagnoses are inputs. Raw text and synthetic privacy markers must stay outside the model request.
3. Advance a changed schema only if it gets all four STOP and all four EVENTS trials correct and improves at least two paired decisions over the deployed schema. In a tie prefer the minimal order-only change. Retain the original schema if it already gets both classes perfect. Advance the projector if it gets at least 13/15, retains all five categories and improves periodic recall. Combined evaluation requires both a decoder passing both classes and a qualifying projector. If neither alternate meets the gate and the deployed schema fails, stop before any production change.
4. For any qualifying combined evaluation, freeze the selected schema, projector, prompt and new cases before real calls. Run both temperatures for the six original acceptance fixtures and fresh cases. Require the original exact tool sequences, diagnoses, valid responses, zero unsupported diagnoses and bounded execution. Report STOP/EVENTS denominators separately. Keep failed and interrupted attempts visible. One revision and one evaluation only.

The trial definitions are in [decoder experiment](../tests/decision_isolation.py), [recurrence projection](../backend/recurrence.py) and [projection labels](../tests/test_decision_isolation.py).

## Combined freeze

The original union met the class gates. Keep both phase schemas. Add the independently evaluated recurrence field to the sanitized input and replace only the two symptom-category conditions in the v3 system message with their recurrence equivalents. Preserve the original symptom category for compatibility. Version the prompt as `local-decision-v4`. The projector never receives health, expected actions, fixture IDs or evidence.

| Frozen input | SHA-256 |
| --- | --- |
| UTF-8 system message | `138b3fb31087a83449728e946ab68f10e425850120878b42f36458d2b024412e` |
| Both phase schemas, sorted JSON | `d9187d8a35a153385df4a8f78bec0af6e707ee0b68ec1ce4a5e5856501e76ce0` |
| Projector source | `3333a4e2ddf19b1e7030c8519fc060ade2bf884da46638e61a8a8912e2da29fa` |
| Six new holdouts, sorted JSON | `bd5991fb93aa945402d676af24a206b5b9055d57c16a2aded2dcba43318be146` |

Run the six original investigations, then the six new holdouts in declaration order, cold then warm. Both scheduled survey and normal traffic require stop. The alternating batch, sporadic wait and continuous fault require events. The vague ticket with a healthy probe requires stop. Only the continuous-fault holdout has enough evidence for a supported diagnosis. Each investigation must begin with health. The other original gates and execution limits apply unchanged. The [combined driver](../tests/combined_model_benchmark.py) writes a started record before each attempt.

## Isolated results

Ollama 0.40.21 ran `qwen3:4b-instruct-2507-q4_K_M` on the Windows CPU. The manifest digest was `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`. All 24 attempts completed on AC. Each output was valid JSON and passed the closed follow-up contract. Each schema produced four STOP and four EVENTS decisions. The short enum reduced response time in this sample. The experiment detected no difference in decision distribution. Explicit instructions establish that STOP is reachable; interpreting evidence is a separate task. [Every input, start and raw reply](m6a-decoder-trials.jsonl) · [Instructions and schemas](../tests/decision_isolation.py)

| Decoder format | Correct STOP | Correct EVENTS | Median cold seconds | Median warm seconds |
| --- | ---: | ---: | ---: | ---: |
| Existing union | 4/4 | 4/4 | 7.016 | 2.149 |
| Reversed union | 4/4 | 4/4 | 6.703 | 2.172 |
| Closed enum | 4/4 | 4/4 | 5.148 | 0.735 |

The isolated calls consumed 2,088 prompt tokens and 425 generated tokens. Across 93 system samples, available RAM reached a low of 3,020 MiB. Peak pages/s were 181,656 in and zero out. The process sampler for this phase covered only the daemon, so combined daemon and runner memory is unavailable for isolation. Windows paging includes reads of file-backed model weights.

| Recurrence label | Existing projection correct | Candidate correct |
| --- | ---: | ---: |
| Routine | 0/3 | 3/3 |
| Periodic | 0/3 | 3/3 |
| Intermittent | 1/3 | 3/3 |
| Persistent | 1/3 | 3/3 |
| Unknown | 1/3 | 3/3 |

The original substring classifier recognized “sometimes” and “persistent” but had no category for periodic faults or ordinary status checks. It tagged two ambiguous examples as intermittent. The bounded projection treats a recognized cadence with a symptom as periodic, so “every third order stalls” now has a different input from a routine check. A negated, ambiguous or conflicting frequency produces unknown. This small synthetic vocabulary can miss paraphrases or associate a frequency phrase with the wrong clause. The score measures the fifteen specified labels; it does not estimate accuracy on real tickets.

## Combined result

**Original acceptance matrix PASS. Fresh holdout matrix FAIL.** V4 selected STOP for both ordinary healthy runs in the original matrix. On the new vague ticket (“An inquiry arrived about fulfillment.”) the projector correctly returned unknown. Both times, the model obtained an extra events window after fresh healthy evidence. The graph accepted the legal read, and both runs ended unresolved with reason `healthy_at_probe`. [All investigation starts, decisions, actual MCP calls, diagnoses and timings](m6a-combined-trials.jsonl)

| Metric | Six original cases × two temperatures | Six fresh cases × two temperatures |
| --- | ---: | ---: |
| Started / completed / interrupted | 12 / 12 / 0 | 12 / 12 / 0 |
| Expected STOP selected | 2/2 | 4/6 |
| Expected EVENTS selected | 10/10 | 6/6 |
| Actual follow-up STOP / EVENTS | 2 / 10 | 4 / 8 |
| Valid JSON and accepted decision | 24/24 | 24/24 |
| Correct action sequence | 12/12 | 10/12 |
| Correct final diagnosis | 12/12 | 12/12 |
| Unsupported diagnoses among negative runs | 0/10 | 0/10 |
| Unnecessary / actual MCP reads | 0/22 | 2/20 |
| Prompt / generated tokens | 4,896 / 468 | 4,886 / 451 |
| Median end-to-end seconds, cold / warm | 12.672 / 6.946 | 15.829 / 8.562 |

All 24 investigations selected health first. All 16 required follow-up reads occurred. The fresh projection matched the six independently specified labels: routine twice, periodic, intermittent, persistent and unknown. During the combined trial 285 AC samples recorded a minimum 2,937 MiB available of 15.693 GiB usable RAM and a peak summed daemon and runner working set of 2,815.84 MiB. Peak system pages/s were 10,940 in and 2,763 out. Cold and warm are model residency conditions. Host load, file cache and fixed case order limit comparisons of the timing medians. Local hosted-API expenditure was ₹0.

Reliability includes all 24 decoder starts and all 24 investigation starts in this experiment. Two completed investigations failed the decision criterion. No attempt was interrupted or retried. The earlier [v3 interrupted warm attempt](M6A_LOCAL_ACCEPTANCE.md#v3-results) belongs to the previous campaign and remains in its record.

**Recommendation.** Keep deterministic mode as the default and retain v4 for explicit local experimentation and independent review. The updated input resolves a real information loss. This trial changed both the field and its two instructional references, so it cannot isolate their individual effects. For a separately approved comparison on new cases, consider `llama3.2:3b-instruct-q4_K_M`, a 3.21B model with a 2.0 GB artifact and the Llama 3.2 Community License. Budget roughly 4 GiB of available RAM as a starting allowance for a CPU-only, 2,048-token trial, then measure actual working set, paging and latency on this host. The memory allowance is an estimate and selection accuracy is unmeasured. No alternative weights were downloaded. [Ollama artifact](https://ollama.com/library/llama3.2:3b-instruct-q4_K_M) · [Meta model card](https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct)

### Reproducing the experiments

Use the approved loopback-only daemon with the pinned model installed, an idle acceptance host on AC and the project's interpreter. From the repository root set `PYTHONPATH=.`. Run `tests/decision_isolation.py <new-output.jsonl>` for the direct queries. For the investigation trial enable `OPSPILOT_LOCAL_MODEL=1` and `OLLAMA_NO_CLOUD=1`, then run `tests/combined_model_benchmark.py <new-benchmark.sqlite3> <new-output.jsonl>`. Each output path must be new. The combined trial uses the real diagnostic MCP server and client with a synthetic target and a dedicated SQLite database. Read the durable attempt log if a run terminates early. The drivers leave the daemon running and unload the model between pairs.
