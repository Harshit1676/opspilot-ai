# M6A final local model comparison

## Frozen protocol

Compare the two approved quantizations on the same Windows CPU and AC power using local-decision-v4 from `99565f57`. Retain the system message, recurrence projector, native phase schemas, 2,048-token context, 128-token generation cap, temperature zero, 30-second decision and 75-second investigation deadlines. Only the model identity and its packaged tokenizer/template differ. No diagnostic or recovery authority is delegated to either model.

Use all six original cases, all four v3 holdouts, all six isolation holdouts and six new shared cases. Keep the original labels. The new shift handover and vague status request require health then STOP. Periodic retry, uneven response, sustained outage and opposed signals require health then EVENTS. Only the sustained outage supports a fault diagnosis. Contradictory evidence must remain unresolved. Exact synthetic texts, events and expected reasons appear in [the fixture catalog](../tests/local_model_benchmark.py).

Run each case once cold then warm for each model (44 investigations per model). In catalog order, alternate which model goes first for each case. Confirm empty residency before each cold run and exactly one matching CPU model for each warm run. Keep the OS file cache. Record each start before dispatch. Use the investigator, real diagnostic MCP exchange with a synthetic service and one dedicated SQLite database. Check the durable generation reservation before continuing. Keep unsuccessful and interrupted attempts in the reliability denominator and do not rerun a completed case. Only completed validated decisions count as successes. Score follow-up STOP and EVENTS against the expected class regardless of earlier failure. Require every complete sequence and final diagnosis, valid structured choices, and zero unsupported diagnoses for acceptance. Preserve deterministic mode for operators.

Capture per-attempt reads, outcome, decision counters, wall time and contemporaneous Windows RAM and paging samples. Use median cold and warm investigation latency and aggregate prompt and generated tokens separately. Compare selection accuracy first, then reliability and resource consumption. A candidate failing the complete gate cannot be promoted on resource savings.

| Frozen input | SHA-256 |
| --- | --- |
| All 22 case definitions, sorted JSON | `a7e60872e0ca93ec18dcf4a82514ef6a7f70426ccf9fb28543ae44082e28cf65` |
| Six shared holdouts, sorted JSON | `8e415a4fbbeed98ad9d8dbdb7f175bf365c6e05e81d52359009def66b6338058` |
| System message, UTF-8 | `138b3fb31087a83449728e946ab68f10e425850120878b42f36458d2b024412e` |
| Ordered pair of phase schemas, sorted JSON | `d9187d8a35a153385df4a8f78bec0af6e707ee0b68ec1ce4a5e5856501e76ce0` |
| Recurrence projector source | `3333a4e2ddf19b1e7030c8519fc060ade2bf884da46638e61a8a8912e2da29fa` |

## Model identities and licensing

| Registry artifact | Full manifest SHA-256 |
| --- | --- |
| `qwen3:4b-instruct-2507-q4_K_M` | `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0` |
| `llama3.2:3b-instruct-q4_K_M` | `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72` |

The Qwen model carries Apache-2.0 terms. Llama 3.2 uses Meta's Community License and Acceptable Use Policy. For redistribution of the materials or a product containing them, review the agreement's license-copy, NOTICE and prominent “Built with Llama” attribution requirements. The agreement also specifies naming requirements for distributed models improved using Llama materials or outputs, and separate licensing above its 700-million monthly-active-user threshold at release. The benchmark uses separately installed weights and includes them only in the operator's local Ollama store. [Qwen model card](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) · [Official Ollama artifact](https://ollama.com/library/llama3.2:3b-instruct-q4_K_M) · [Meta license](https://www.llama.com/llama3_2/license/) · [Acceptable Use Policy](https://www.llama.com/llama3_2/use-policy/)

Before the first inference, both installed manifests and every referenced layer matched SHA-256 and byte length. The catalog contained exactly the two pinned models, with zero initially loaded. Llama's six payloads total 2,019,393,189 bytes including both license layers, its packaged template, parameters and configuration. Qwen's retained payloads total 2,497,293,803 bytes. After intermittent CDN/TLS failures the download resumed with verified HTTPS ranges from the official registry. The native pull also completed. Payload sizes exclude retries and transport overhead.

The [Windows runner](../tests/compare_local_models.ps1) takes new database, JSONL and CSV output paths. Use `OLLAMA_NO_CLOUD=1` and a dedicated loopback daemon configured for one loaded model and one generation. It invokes the [paired schedule](../tests/combined_model_benchmark.py) and stores sanitized decision records and operating-system counters. The [summary script](../tests/model_comparison_summary.py) accepts those JSONL and CSV paths with the repository on Python's import path.

## Results

**Neither model passed.** Qwen ranked higher on action selection. Llama completed every trial and used less time and memory, but requested events on every follow-up. Keep deterministic investigations available to operators. Neither model has approval for experimental operator use.

| Measure | Qwen3 | Llama 3.2 |
| --- | ---: | ---: |
| Original sequences | 12/12 | 10/12 |
| Previous v3 holdouts | 8/8 | 4/8 |
| Previous v4 holdouts | 10/12 | 6/12 |
| New shared holdouts | 9/12 | 8/12 |
| All sequences | 39/44 | 28/44 |
| Correct STOP / expected STOP | 12/16 | 0/16 |
| Correct EVENTS / expected EVENTS | 27/28 | 28/28 |
| Valid JSON and phase schema / replies | 86/86 | 88/88 |
| Correct diagnosis / attempts | 43/44 | 44/44 |
| Unsupported diagnoses | 0 | 0 |
| Unnecessary / actual reads | 4/74 | 16/88 |
| Started / completed / interrupted | 44 / 43 / 1 | 44 / 44 / 0 |
| Median seconds cold / warm | 17.430 / 8.109 | 14.836 / 7.219 |
| Prompt / generated tokens | 17,530 / 1,633 | 18,994 / 1,976 |
| Peak sampled daemon + runner working set, MiB | 2,826 | 2,338 |
| Minimum available system RAM, MiB | 765 | 1,304 |
| Peak system pages/s in / out | 197,646 / 87,757 | 172,469 / 45 |

Both cold and warm runs of the vague-ticket regression and the new status-request case caused unnecessary reads for Qwen. Its periodic-retry warm attempt stopped before inference when the residency check failed. The cause of the unexpected residency was not established. We kept that start in the denominator. The first database had 73 completed runs and zero reserved generations. The remaining 14 unstarted investigations ran against a fresh benchmark database with the same fixtures and ordering. Both databases ended with zero reservations, both model artifacts remained installed, and neither was loaded afterward.

All 87 completed investigations ran on CPU and reached their expected diagnosis. The interruption produced no diagnosis or token measurement. Latencies and resource aggregates cover completed investigation windows. The elapsed gap between benchmark workers is outside those windows. Native token counts use different tokenizers; OS paging is system-wide and includes file-backed reads. These synthetic measurements establish performance on this host. Hosted expenditure was INR 0. [Sanitized trials](m6a-final-trials.jsonl) and [raw Windows samples](m6a-final-resources.csv).
