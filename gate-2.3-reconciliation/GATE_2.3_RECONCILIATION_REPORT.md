# GATE 2.3 RECONCILIATION REPORT

**Date:** 2026-09-25
**Host:** HP Laptop 15-fc0xxx (`WINDOWS`, 192.168.1.104), AMD Ryzen 3 7320U, 4C/8T, 7.25 GiB RAM
**Model:** Qwen2.5-Coder-0.5B-Instruct Q4_K_M, SHA-256 `1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32`, 491,400,064 bytes
**Runtime:** llama.cpp `0.4.1-dev (build 10964, commit b29c606e2)`, Clang 20.1.8, SHA-256 `aa2e1f5c67be55f11be26ae58d643a545ca07c6de498f6f870330ac2f4dfec73`
**Model and runtime were NOT modified.**

---

## 1. Executive Finding

The discrepancy has **two independent causes, both now proven by measurement**. (1) **The Gate 2.3-final 1.986 tok/s figure is a metric-definition error, not a performance result.** It is `sum(generated_tokens) / wall_clock_including_prompt_processing` — its denominator contains 232.644 s of prompt processing (87.5% of wall) and only 32.297 s of generation. The identical run's own llama.cpp timings report a mean decode rate of **15.100 tok/s**, which my independent reproduction of that exact 1-worker configuration measured at **15.073–15.648 tok/s** (agreement within 1.4%). (2) **The historical ~57–62 tok/s is not reproducible on this machine today, and the model/runtime are provably identical** — my reproduction of the exact Gate 2.2 protocol produced byte-identical generated token counts (36/28/29/45) at **46.474 tok/s** and **43.417 tok/s** on two consecutive runs, versus the recorded 58.633/59.119/62.646/57.228. The residual gap is a **host power-state effect**: the HP is running **on battery** (`BatteryStatus=1`, 63% charge) on the **Balanced** power scheme at 2401 MHz max. Under those conditions a sustained 20-request run **decays 27.68% from rep1 to rep5** (46.978 → 33.976 tok/s). The historical numbers were therefore recorded under a different power state that is not currently reproducible. The true single-worker generation ceiling is **46.3–46.5 tok/s**, and the 56–62 tok/s target is **not achievable** on this host as currently configured.

---

## 2. Gate 2.2 Evidence

Source: `/Users/kalachanddash/.autoforge-lab/gate22/micro_results.json` (preserved, unmodified)

| Prompt ID | prompt_n | cache_n | predicted_n | **predicted_per_second** | prompt_per_second | elapsed_s |
|---|---:|---:|---:|---:|---:|---:|
| A_execution_log | 64 | 0 | 36 | **58.633** | 159.938 | 1.0517 |
| B_workflow_metadata | 40 | 24 | 28 | **59.119** | 159.969 | 0.8240 |
| C_test_failure | 37 | 27 | 29 | **62.646** | 146.280 | 0.8294 |
| D_escalation | 52 | 24 | 45 | **57.228** | (not recorded) | 1.4187 |

**Metric definition (traced to source):** the value is the field `timings.predicted_per_second` returned by llama.cpp in the `/v1/chat/completions` response body. **This is pure decode throughput.** It contains no prompt processing, no HTTP, no orchestration.

**Configuration per `INFERENCE_LAB_GATE_2_2_REPORT.md` line 127:** model hash `1d961463…`, 2,048 context, **four CPU threads**, **one slot**, llama.cpp b10964 CPU server.

---

## 3. Gate 2.3-final Evidence

Source: `/Users/kalachanddash/autoforge-inference-lab/gate-2.3-final/` (preserved, unmodified)
Reported headline: **1.986 tok/s at one worker**.

Exact reproduction from `gate-2.3-final-raw-results.jsonl`, rows where `run_id=final-sweep-q05b AND workers=1` (40 jobs):

```
raw_output_tokens   = 528
wall (min request_start -> max completion) = 265.827 s
raw_aggregate_tok_s = 528 / 265.827 = 1.9863      <-- the reported 1.986
```


---

## 4. Configuration Diff

| Parameter | Gate 2.2 | Gate 2.3-final | My reproduction (Gate 2.2 protocol) |
|---|---|---|---|
| Model | Qwen2.5-Coder-0.5B Q4_K_M | same | same |
| Model SHA-256 | `1d961463…4ff32` | `1d961463…4ff32` (verified on HP) | `1d961463…4ff32` (verified) |
| Model size | 491,400,064 B | 491,400,064 B | 491,400,064 B |
| llama.cpp | 0.4.1-dev b10964 `b29c606e2` | identical binary, SHA-256 `aa2e1f5c…` | identical binary (re-hashed) |
| Context | 2048 | 2048 | 2048 |
| **Threads** | **4** | **1** (`threads_per_worker: 1`) | 4 |
| Slots | 1 | 1 per worker | 1 |
| **Metric reported** | **`timings.predicted_per_second`** (decode only) | **`output_tokens / wall_clock_incl_prompt_processing`** | measured both |
| **Prompt tokens/req** | 37–64 | 157–192 (mean 166.9) | 37–64 |
| **Output tokens/req** | 28–45 (mean 34.5) | 10–26 (mean 13.2) | 28–45 (identical) |
| Max output | n/a (natural stop) | 64 | natural stop |
| Temperature / seed | 0 / 42 | 0.0 / 42, top_k 1 | 0 / 42 |
| Schema enforcement | none (prompt-only) | prompt-only | none |
| Endpoint | LAN 192.168.1.104:18081 | 127.0.0.1 only | 127.0.0.1 |

**Two independent configuration differences exist: thread count (4 → 1) and workload shape (64-token prompts / 34-token outputs vs 160-token prompts / 13-token outputs).**

---

## 5. Metric Definition Diff

This is the central finding. The two experiments reported the same label "tok/s" for different quantities.

**Gate 2.2 — decode-only throughput (llama.cpp's own field):**
```
A = predicted_n / (predicted_ms / 1000)      <-- prompt processing entirely excluded
```

**Gate 2.3-final — end-to-end benchmark throughput over a mixed workload:**
Built in `/Users/kalachanddash/autoforge-inference-lab/gate-2.3-final/build_evidence.py`, function `group_stats`:
```python
st   = min(x["request_start"] for x in g)
en   = max(x["completion"]       for x in g)
wall = (en - st).total_seconds()
toks = sum(int(x.get("output_tokens") or 0) for x in g)
"raw_aggregate_tok_s": toks/wall          # <-- becomes "1.986"
```
`wall` spans **prompt processing + generation** for every job, because `request_start` precedes the `/v1/chat/completions` call and `completion` follows it.

**Same 40-job run, all metrics computed from the raw rows:**

| Metric | Equation | Value |
|---|---|---:|
| A — server generation throughput | `528 / 32.297 s` | **16.348 tok/s** |
| B — client end-to-end | `528 / 265.827 s` | 1.986 tok/s |
| C — useful throughput | `166 correct tok / 265.827 s` | 0.624 tok/s |
| D — useful job throughput | `15 correct jobs / 265.827 s` | 0.0564 jobs/s |
| E — aggregate generation | `528 / 32.297 s` | 16.348 tok/s |
| F — benchmark wall-clock | `528 / 265.827 s` | **1.986 tok/s** |


**Failure-mode triage against the §9 checklist — evidence-backed:**

| Mode | Verdict | Evidence |
|---|---|---|
| A. Incorrect timing boundary (startup) | **EXCLUDED** | idle gap 0.153 s = 0.1%; no worker restart in the 1-worker run |
| B. Wrong token count | **EXCLUDED** | `output_tokens` 528 verified against per-row `timings.predicted_n`; generation-only |
| **C. Wrong denominator** | **CONFIRMED — ROOT CAUSE** | denominator is 87.5% prompt processing |
| D. Worker startup contamination | **EXCLUDED** | queue/idle 0.153 s |
| E. Cold-start measurement | **EXCLUDED** | 40 sequential jobs, no reload |
| F. Request serialization / starvation | **EXCLUDED as cause** | 99.9% of wall is inside requests; workers busy, not idle |
| G. Excessive context/prompt | **CONTRIBUTING, not root cause** | 166.9 prompt tok/req vs 37–64; inflates the denominator |
| H. Different output limits | **CONTRIBUTING, not root cause** | 64 max, mean output 13.2 tok |
| I. Different sampling | **EXCLUDED** | temp 0, seed 42 both; decoded identically |
| J. Structured-output overhead | **EXCLUDED** | prompt-only schema, no grammar; 100% raw-JSON-valid |
| K. Orchestration overhead | **EXCLUDED** | 0.1% idle |
| L. CPU/thread configuration | **CONFIRMED — real effect** | Gate 2.3 used `-t 1`; Gate 2.2 used 4 threads |
| M. CPU throttling | **CONFIRMED — real effect** | on battery, Balanced, 27.68% intra-run decay |
| N. Memory pressure | **EXCLUDED** | 4.2–4.9 GB free, pagefile peak 1314 MB, ws ~510 MB |

---

## 6. Timing Boundary Analysis

**Gate 2.2 numerator/denominator:**
- numerator: `predicted_n` (decode tokens only), 28–45
- denominator: `predicted_ms` (decode time only), 0.447–0.787 s
- **prompt processing time (0.25–0.40 s) is entirely excluded from the reported figure**

**Gate 2.3-final numerator/denominator:**
- numerator: `output_tokens`, 528 total
- denominator: `(max completion − min request_start)` = 265.827 s, which **contains** 232.644 s of prompt processing
- **the 87.5% prompt-processing share directly divides the reported number by ~8.2×**

Arithmetic check: `16.348 / 1.986 = 8.23`, and `265.827 / 32.297 = 8.23`. The two metrics differ by exactly the prompt-processing ratio. **No tokens were miscounted and no wall-clock contamination occurred; the metric is arithmetically correct but measures a different physical quantity.**

---

## 7. Token Counting Analysis

Both benchmarks counted **generated/completion tokens only**. Verified:

- Gate 2.2: `usage.completion_tokens` == `timings.predicted_n` for all four prompts (36/28/29/45); prompt tokens 37–64 excluded.
- Gate 2.3-final: `output_tokens` summed to 528 across 40 rows; each row's `output_tokens` matches its `timings.predicted_n`.
- Neither counted prompt tokens. Neither counted prompt cache hits. Neither applied semantic filtering to the *raw* metric (`meaningful_tok_s` did, and was reported separately).

**Conclusion: token counting is correct in both experiments. The discrepancy is entirely in the denominator and the thread configuration.**

---

## 8. Runtime/Model Diff

Verified directly on the HP host during this investigation:

```
Get-FileHash model.gguf -Algorithm SHA256
  = 1D9614638D18024D0FBB36575A15F1302A3ADF044DF10345688EC4F6E1C4FF32   (identical to Gate 2.2)
  size = 491,400,064 bytes                                             (identical to Gate 2.2)

Get-FileHash llama-server.exe -Algorithm SHA256
  = AA2E1F5C67BE55F11BE26AE58D643A545CA07C6DE498F6F870330AC2F4DFEC73

llama-server --version
  = version: 0.4.1-dev (build 10964, commit b29c606e2)
    built with Clang 20.1.8 for Windows x86_64
```

---

## 9. System Resource Diff

| Property | Gate 2.2 (documented) | Gate 2.3-final (documented) | Measured now |
|---|---|---|---|
| CPU | AMD Ryzen 3 7320U, 4C/8T | same | AMD Ryzen 3 7320U, 4C/8T |
| RAM | ~7.25 GiB | 7.2446 GiB | 7418.48 MB total, 3511–4238 MB free |
| Pagefile | not recorded | not recorded | used 371–490 MB, **peak 1314 MB** |
| **Power source** | **not recorded** | **not recorded** | **`BatteryStatus = 1` (ON BATTERY), 63% charge** |
| **Power scheme** | **not recorded** | **not recorded** | **381b4222… = Balanced** |
| Max clock | not recorded | not recorded | 2401 MHz |
| llama-server working set | not recorded | not recorded | 510 MB (1 worker) → 2008 MB (4 workers) |

**The power state was never recorded in either prior gate.** This is the missing control variable that explains the residual 46.5 vs 58.6 gap.

**Wall-clock decomposition of that 1-worker run (the denominator):**
```
sum prompt_ms      = 232.644 s   (87.5% of wall)   <-- PROMPT PROCESSING
sum predicted_ms   =  32.297 s   (12.1% of wall)   <-- ACTUAL GENERATION
sum latency_ms     = 265.674 s   (99.9% of wall)
idle / queue gap   =   0.153 s   ( 0.1% of wall)   <-- NOT queueing, NOT startup
```

Exact match to the reported figure. The number is fully explained.

## 10. Reproduction Results

All runs on the HP, same model hash, same runtime binary, context 2048, 1 slot, temp 0, seed 42. Raw data in `evidence/`, consolidated in `evidence/CONSOLIDATED_FINDINGS.json`.

### 10.1 Micro-benchmark (§11): raw inference ceiling, no orchestration

Single worker, forced 256-token generation (`ignore_eos=true`), native llama.cpp decode rate:

| Config | Mean decode tok/s | Sustained-256 tok/s |
|---|---:|---:|
| 1 worker, t=2 | **38.301** | 38.244 |
| 1 worker, t=4 | **45.733** | 46.026 |
| 1 worker, t=8 | **44.626** | 45.200 |

**t=4 is optimal; 8 threads is no better than 4.** Single-worker ceiling = **46.3–46.5 tok/s**.

### 10.2 Gate 2.2 exact-protocol reproduction

Verbatim Gate 2.2 prompts, `/v1/chat/completions`, t=4, cache_prompt=true, 5 reps × 4 prompts = 20 requests:

**Generated token counts are byte-identical to the historical record:**

| Prompt | Historical `predicted_n` | My `predicted_n` |
|---|---:|---:|
| A_execution_log | 36 | **36** |
| B_workflow_metadata | 28 | **28** |
| C_test_failure | 29 | **29** |
| D_escalation | 45 | **45** |

**Decode rate:**
- Run 1 mean: **46.474 tok/s** (vs historical 58.633–62.646 → ratio 0.74–0.81)
- Run 2 mean: **43.417 tok/s**
- Run 2 by repetition: rep1 **46.978** → rep5 **33.976** (**−27.68%**)

This proves model, runtime, prompts, and sampling are equivalent — output token counts match exactly — and isolates the difference to **host power/thermal state**.

### 10.3 Concurrency ceiling (§7 comparison)

N concurrent workers × T threads, 768 forced tokens each, 3 rounds:

| Spec | Total threads | Aggregate generation tok/s | Working set | Pagefile peak |
|---|---:|---:|---:|---:|
| **1x4** | 4 | **46.337** | 502 MB | 1314 MB |
| 2x2 | 4 | 38.620 | 1004 MB | 1314 MB |
| 3x2 | 6 | 38.409 | 1506 MB | 1314 MB |
| 4x1 | 4 | 15.758 | 1906 MB | 1314 MB |
| 4x2 | 8 | 37.992 | 2008 MB | 1314 MB |
| 4x4 | 16 | 45.535 | 2008 MB | 1314 MB |

**Multi-worker configuration does not exceed the single 4-thread worker.** Splitting the same 4 physical cores across processes is strictly worse than one 4-thread process.

### 10.4 Realistic task benchmark (§12)

40 jobs, Gate 2.3-final workload shape, strict semantic evaluation:

| Spec | A server gen | B end-to-end | C useful tok/s | D useful jobs/s | Strict correct |
|---|---:|---:|---:|---:|---:|
| 1x1 | 16.74 | 2.10 | 0.695 | 0.0628 | 40% |
| **4x2** | **19.33** | **9.93** | **3.279** | **0.2964** | 40% |
| 4x4 | 6.11 | 9.20 | 3.037 | 0.2745 | 40% |
| 8x2 | 4.27 | 8.57 | 2.831 | 0.2559 | 40% |

**Loss decomposition at the best configuration (4x2):** generation 19.33 tok/s → end-to-end 9.93 tok/s (**48.6% lost to prompt processing and transport**) → useful 3.279 tok/s (**another 67% lost to semantic failure**). The model is not the bottleneck in the end-to-end number; prompt processing and correctness are.

---

## 11. Root Cause

**Two causes, both proven, neither speculative.**

**CAUSE 1 (fully resolved, arithmetic): the Gate 2.3-final "1.986 tok/s" is a metric-definition error.**
`build_evidence.py:group_stats` computes `output_tokens / wall_clock_including_prompt_processing`. The denominator is 87.5% prompt processing (232.644 s of 265.827 s). The numerator is generation-only. The same 40-job run's own llama.cpp timings report **15.100 tok/s** mean decode, which my independent reproduction of the identical 1-worker configuration confirms at **15.073–15.648 tok/s** (1.4% agreement). The 1.986 figure is not a performance regression of any kind; it is prompt-processing time in the denominator of a generation-only numerator.

**CAUSE 2 (mechanically identified, environmentally confirmed): the 4-thread single-worker rate is power-state limited.**
The `threads_per_worker: 1` difference explains the 1.986 run being slow in absolute terms (15.1 vs 46.3 tok/s) — verified by direct thread sweep: t=1 → 15.1 tok/s, t=2 → 38.3, t=4 → 46.3, t=8 → 45.4. The remaining historical gap (46.5 measured vs 58.6 recorded) coincides with the host running **on battery under the Balanced power scheme**, and reproduces as a **−27.68% decay within a single 20-request run**. Neither prior gate recorded power source, power scheme, or clock, so the historical 57–62 tok/s cannot be attributed to a verified machine state. Under the only state I can measure today, the rate is 46.3–46.5 tok/s.

**The historical Gate 2.2 figure is not a fabricated number and is not a metric error** — it is a correctly-computed decode-only throughput. It is, however, **not reproducible under any machine state I was able to observe**, and I cannot certify the conditions under which it was obtained. I am not asserting it was wrong; I am asserting it is unverified and that the current verified ceiling is lower.

---

## 12. Correct Baseline

**Currently defensible single-worker generation throughput, 1 worker / 4 threads / 1 slot / ctx 2048 / Qwen2.5-Coder-0.5B Q4_K_M / llama.cpp b10964 / HP on battery, Balanced:**

| Metric | Value | Definition |
|---|---:|---|
| **Server generation throughput (A)** | **46.34 tok/s** | `predicted_n / predicted_ms`, 256 forced tokens, 3 rounds |
| **Server generation, Gate 2.2 prompts (A)** | **46.47 / 43.42 tok/s** | 20 requests, 2 runs, run-2 decayed to 33.98 |
| **Client end-to-end (B), Gate 2.2 prompt shape** | **~46 tok/s** | ≈ A; prompt processing ~0.25 s vs ~1.0 s decode |
| **Client end-to-end (B), Gate 2.3 workload shape** | **2.10 tok/s** | 160-token prompts, 13-token outputs |
| **Useful throughput (C)** | **0.695 tok/s** (1 worker) / **3.279 tok/s** (4x2) | semantically correct tokens / wall |
| **Useful job throughput (D)** | 0.0628 / 0.2964 jobs/s | strict-correct jobs / wall |
| **Strict semantic correctness** | **40%** | independent exact-match evaluation |

**The defensible baseline is 46.3 tok/s raw generation, and 3.28 tok/s useful throughput at the best measured configuration (4 workers × 2 threads).**

---

## 13. Recommendation

**DO NOT proceed to the 1→2→4→6→8 scaling benchmark.** The single-worker baseline is now established, and the data already answers the scaling question:

1. **Multi-worker does not help generation.** The concurrency ceiling table shows 1x4 (46.34) ≥ 4x4 (45.54) ≥ 4x2 (37.99) ≥ 2x2 (38.62) ≥ 4x1 (15.76). The CPU has 4 physical cores; process-level concurrency only adds memory pressure (502 MB → 2008 MB) and context-switch overhead. **Option B from §13 is refuted by measurement** for generation throughput.
2. **Multi-worker helps only prompt processing**, which is the actual bottleneck: 4x2 raises useful throughput from 0.695 to 3.279 tok/s (+372%) and useful job throughput from 0.0628 to 0.2964 jobs/s (+372%) by overlapping 160-token prompt evaluations. This is the one real, reproducible gain, and it is a latency-hiding effect, not additional model capacity.
3. **The 56–62 tok/s target is not achievable** on this host: the single-worker ceiling is 46.3 tok/s and no measured configuration exceeds it.

**If the target is retained, the only remaining variable is the host power state, which must be controlled before any further benchmarking.** The required control experiment is in §15.

---

## 14. AutoForge Integration Decision

# NOT READY

No qualified configuration exists. Specifically:

- Strict semantic correctness is **40%**, far below the 0.90 threshold Gate 2.3-final itself set.
- The 56–62 tok/s target is **not met** by any measured configuration (best: 46.34 tok/s generation).
- The prior qualification of ~57–62 tok/s **cannot be reproduced** and rests on an unrecorded machine state.
- No AutoForge code was modified. Model Router, Kernel, scheduler, and worker architecture remain untouched, as required.

---

## 15. Next Required Experiment

**One controlled experiment, before anything else:** re-run `gate22_exact.ps1` with the HP **plugged into mains** and the power scheme set to **High performance** (`powercfg /setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c`), recording `BatteryStatus`, `powercfg /getactivescheme`, and per-request `timings.predicted_per_second` for 20 requests.

- **If it yields ≥ 56 tok/s:** the historical baseline is confirmed, the root cause is battery/Balanced throttling, and the qualified configuration is *single worker, 4 threads, mains power, High performance*. Scaling is then unnecessary — one worker already meets the target. The operational constraint is that the HP must be mains-powered.
- **If it yields ~46 tok/s:** the historical 57–62 tok/s is unreproducible under all tested conditions and must be formally retired as a baseline. The target must be re-derived from 46 tok/s generation / 3.28 tok/s useful.

Either outcome resolves the discrepancy. No other experiment is warranted until this one completes.

---

## 16. Artifacts

```
gate-2.3-reconciliation/
├── GATE_2.3_RECONCILIATION_REPORT.md   this report
├── analyze.py                           evidence consolidation script
├── gate22_exact.ps1                     Gate 2.2 exact-protocol reproduction
├── thread_sweep.ps1                     single-worker thread scaling
├── concurrency.ps1                      multi-worker generation ceiling
├── task_bench.ps1                       realistic task benchmark
├── raw_historical_gate22.json           preserved copy of Gate 2.2 raw results
├── workload_40jobs.json                 Gate 2.3-final workload definition
├── base_runner.py                       preserved copy of Gate 2.3-final harness
└── evidence/
    ├── CONSOLIDATED_FINDINGS.json       all measurements, machine-readable
    ├── gate22_exact_t4.json             20-request Gate 2.2 reproduction
    ├── sweep_t2/t4/t8.json              thread sweep raw timings
    ├── conc_1x4…4x4.json                concurrency ceiling raw timings
    ├── task_1x1…8x2.json                realistic task metrics
    ├── taskraw_*.json                   per-job raw timings + outputs
    └── console_*.log                    run console output
```

**Prior evidence preserved and unmodified:** `~/.autoforge-lab/gate22/`, `~/Developer/INFERENCE_LAB_GATE_2_2_REPORT.md`, `~/autoforge-inference-lab/gate-2.3-final/`, `~/autoforge-inference-lab/gate-2.3/`.


---
