# AUXILIARY WORKER — HP QUALIFICATION REPORT

**Gate:** Inference Lab — Workers / Inference Test + Finalization
**Gate 1 of 3 — HP Auxiliary Worker Model Discovery + Qualification (HP ONLY)**
**Machine under test:** HP Windows worker, `192.168.1.104`
**Date:** 2026-09-27
**Status:** **CANDIDATE ONLY — no production promotion performed**

---

## 1. Executive Summary

A common auxiliary-worker candidate has been discovered, screened, semantically
qualified, stability-tested and throughput-measured **on the HP worker only**.

**Recommended HP-qualified candidate: `Qwen3-1.7B` (Q4_K_M, GGUF).**
**Recommended qualified backup: `Qwen2.5-Coder-1.5B-Instruct` (Q4_K_M, GGUF).**

The decision was **not** made on throughput. The retired 0.5B baseline is the
fastest model measured on this host (**79.59 generation tok/s**, 3.0x the
candidate) and is nevertheless rejected as an auxiliary worker, scoring
**5/27 (18.5%)** deterministic correctness. This is the Gate 2.2 / Gate 2.3
"61.923 tok/s" trap repeated in a new form: speed is not the objective.

The two viable candidates are separated by **critical-error rate**, which Gate 1
ranks as the second-priority signal:

| Model | Deterministic | **Critical-error rate** | Generation tok/s | Peak RSS |
|---|---:|---:|---:|---:|
| **Qwen3-1.7B Q4_K_M** | **16/27 (59.3%)** | **25.0%** (9/12) | 26.50 | 1990.2 MB |
| Qwen2.5-Coder-1.5B Q4_K_M | 15/27 (55.6%) | 50.0% (6/12) | 38.66 | 1657.4 MB |
| SmolLM2-1.7B Q4_K_M | 6/27 (22.2%) | 83.3% (2/12) | 28.53 | 2154.3 MB |
| Qwen2.5-Coder-0.5B (RETIRED) | 5/27 (18.5%) | 83.3% (2/12) | 79.59 | 495.0 MB |

**Critical categories = C (debugging) + G (verification/critique) + E (structured output).**

Qwen3-1.7B was selected on three grounds that outweigh its 1.46x lower
generation throughput:

1. **Half the critical-error rate** (25.0% vs 50.0%) — the deciding signal.
2. **Perfect context/distractor robustness (F 3/3) and verification (G 3/3)**,
   the qualities that matter most if the worker is used as a critic/reviewer.
3. **Best overall deterministic score**, tied best stability, and proven working
   on the AutoForge canonical path under a **recorded, server-side-only**
   configuration.

A material caveat is recorded rather than hidden: **Qwen3-1.7B is a hybrid
thinking model and requires the llama-server flag `--reasoning off`.** Without
it, the canonical AutoForge path returns **empty content** (Section 13.3). This
is a deployment concern, not a production-code change, and is proven working.

This HP result is **not** the global worker selection. It is an
*HP-qualified candidate for cross-machine validation*.


---

## 2. Objective

Identify a common auxiliary-worker model candidate in the ~1B–2.5B parameter
space that is useful for real AutoForge engineering work — not merely fast — and
qualify it on the HP Windows worker under the canonical local llama.cpp runtime.

**Explicitly out of scope for this gate:** M1, M6, any production promotion,
any change to Model Router policy, model allocation, Kernel, Scheduler, Execution
Engine, Context Engineering, Context Compaction, 18-J, 18-K, provider
architecture, or certified configuration. **None were changed** (Section 24).

---

## 3. Machine Identity

Measured on the host at the time of testing.
Source: `inference-lab/hp-aux-worker-gate1/evidence/01_hp_environment.txt`.

| Property | Value |
|---|---|
| Hostname | `WINDOWS` |
| MAC (LAN) | `28:2e:89:de:e:33` |
| OS | Microsoft Windows 11 Home Single Language, 10.0.26200, build 26200, 64-bit |
| Last boot | 2026-09-25 05:20:13 (unchanged across this gate) |
| CPU | AMD Ryzen 3 7320U with Radeon Graphics |
| Physical / logical cores | 4 / 8 |
| Max / current clock | 2401 MHz / 2401 MHz (CIM-reported; **not** used for causality) |
| RAM total | 7,596,528 KB = **7.245 GiB** |
| RAM free at test | 2,829,384 KB = **2.698 GiB** (varies; see Section 17) |
| Pagefile | `C:\pagefile.sys`, base 4352 MB, used 239 MB, peak 1314 MB |
| Commit limit / % in use | 11,770.5 MB / 53.42% -> **LOW** memory pressure |
| `Available MBytes` | 2641 MB |
| `Pages/sec` | 196.87 |
| Disk C: | 374.47 GB free of 475.84 GB |
| SSH access | `autoforge@192.168.1.104` (key auth) |

The ~8 GB RAM figure is confirmed as **7.245 GiB usable**, which is the binding
memory constraint for candidate screening (Section 9).

### 3.1 Availability incident (recorded, not reinterpreted)

The HP became unreachable mid-gate (ICMP and TCP/22 both unresponsive;
`No route to host`). `Win32_OperatingSystem.LastBootUpTime` was **unchanged**
after recovery, so the host **slept rather than crashed or rebooted**. A
Wake-on-LAN magic packet (MAC `28:2e:89:de:e:33`) was sent and the host returned
within approximately 3 minutes. This is recorded as an environment fact, not as
model behaviour, and is one reason the stability evidence in Section 15 is
bounded.

---

## 4. Runtime Identity

Unchanged from Gate 2.2 / Gate 2.3 — re-verified by hash during this gate.

| Property | Value |
|---|---|
| Version | `0.4.1-dev (build 10964, commit b29c606e2)` |
| Compiler | Clang 20.1.8 for Windows x86_64 |
| Executable | `C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe` |
| **SHA-256** | `AA2E1F5C67BE55F11BE26AE58D643A545CA07C6DE498F6F870330AC2F4DFEC73` |
| Dispatch | zen4 CPU DLL present (`ggml-cpu-zen4.dll`) |

The runtime hash matches Gate 2.2 and Gate 2.3-reconciliation exactly. **No
runtime upgrade, downgrade or reconfiguration was performed.**

### 4.1 Reproducible invocation

```
llama-server.exe -m <model.gguf> --host 127.0.0.1 --port 19700
  -c 2048 -t 4 -tb 4 -np 1 --temp 0 --seed 42 --no-warmup
  [--reasoning off]        # Qwen3-1.7B only - see Section 13.3
```

| Parameter | Value | Note |
|---|---|---|
| Threads / batch threads | 4 / 4 | matches Gate 2.2 qualified config |
| Parallel slots | 1 | matches Gate 2.2 |
| Context | 2048 | matches Gate 2.2 |
| Temperature / seed | 0 / 42 | greedy, deterministic |
| Generation limit | per-item 16–500 tokens (strict); x8 capped 900 (relaxed) | Section 10.2 |
| Prompt format | `/v1/chat/completions`, single user message, stock chat template | Section 13.3 |
| Model format | GGUF, Q4_K_M | |
| Endpoint binding | `127.0.0.1` only | reached from M6 via SSH local-forward |
| Launch mode | `Win32_Process::Create` (detached) | |

**Transport note:** the HP server binds loopback only. M6 reaches it through
`ssh -N -L 19700:127.0.0.1:19700`, riding the already-approved SSH session. No
Windows firewall rule was created or modified at any point in this gate. (A
`Start-Process`-spawned server is reaped when the SSH session ends — the
behaviour Gate 2.2 observed — hence the detached launch.)

---

## 5. Power-State Evidence

The Gate 2.3 throughput precondition is **mains + High Performance**.

| Observation point | Active scheme | `BatteryStatus` | AC `PowerOnline` | Verdict |
|---|---|---:|---|---|
| First contact (~04:05) | High performance `8c5e7fda-…` | 1 (discharging) | False | **precondition NOT met** |
| Qualification window (~04:13 onward) | High performance `8c5e7fda-…` | **2** | **True** | **precondition SATISFIED** |

The HP was on **battery** when first reached and was subsequently placed on
**mains** at 100% charge. **All measurement runs in this report were executed
with `BATTERY_STATUS=2`, `AC_POWER_ONLINE=True` and High Performance active**;
this is asserted per-run in every `*.load.json` record captured by
`start_server.ps1`. The harness emits
`GATE23_PRECONDITION_MAINS_AND_HIGH_PERFORMANCE=SATISFIED`
(`evidence/01_hp_environment.txt`).

Per Gate 2.3, **no CPU-frequency or thermal causality is claimed.** The 2401 MHz

---

## 6. Historical Evidence Used

Read before testing. Treated as **historical evidence only**; nothing below was
silently reinterpreted, and no historical number was reused as a current result.

| Artifact | Used for |
|---|---|
| `~/Developer/INFERENCE_LAB_GATE_2_2_REPORT.md` | Gate 2.2 HP enablement, model hash `1d961463…`, 2048 ctx, 4 threads, 1 slot, 57–63 tok/s band, HP SSH identity `windows\autoforge` |
| `gate-2.3-reconciliation/GATE_2.3_RECONCILIATION_REPORT.md` | The metric-definition error (1.986 tok/s = output/wall incl. prefill, 87.5% prefill); 46.3–46.5 tok/s on battery+Balanced |
| `gate-2.3-power-validation/GATE_2.3_POWER_VALIDATION_REPORT.md` | 61.923 tok/s pooled (n=60) under mains+High Performance; the mains+High Performance precondition; the telemetry-contamination disclosure |
| `gate-2.3-power-validation/identity_power_evidence.txt` | Runtime SHA-256 `AA2E1F5C…`; model SHA-256 `1D961463…`; High Performance GUID `8c5e7fda-…` |
| `phase18j-gate1/PHASE_18_J_GATE_1_ARCHITECTURE_AUDIT.md` | The ~61.9 tok/s figure is **infrastructure evidence only** (RULE 7) |
| `context-compaction-gate2/…`, `context-engineering-gate4b/…` | Certified posture: Context Engineering ON, Context Compaction ON; inference lab unmodified |

### 6.1 Carried-forward HP facts (re-verified, not assumed)

* ~8 GB system RAM — **re-measured at 7.245 GiB** (Section 3).
* Qwen2.5-Coder-3B previously measured ~14.4 tok/s — recorded; the 3B model was
  **not** re-tested (Section 7.2).
* Qwen2.5-Coder-0.5B ~61.9 tok/s under mains+High Performance — historical.
  This gate measures the **same model** on the **same host** at
  **79.59 generation tok/s** under the same power precondition. The difference is
  **not** investigated here; the present figure is reported as a new measurement
  and **no cause is claimed**.
* Previous thermal decay is **contaminated by telemetry instrumentation** and is
  **not** reused as causal evidence. This gate ran **no background sampler** for
  the reported measurements, by design.

---

## 7. Candidate Discovery Methodology

### 7.1 Staged funnel

No assumption was made that the answer is Qwen, DeepSeek, or any specific
architecture. Discovery used the HuggingFace API to enumerate real GGUF
artifacts in the ~1B–2.5B space, screened them on declared metadata, then
measured the survivors on the HP.

| Stage | Action | Survivors |
|---|---|---:|
| 0 | Enumerate GGUF artifacts 1B–2.5B via HF API (name, quant, size, licence, gating) | 8 |
| 1 | Metadata screen: instruction tuning, code capability, non-gated, permissive licence, llama.cpp-loadable | 4 |
| 2 | Download + byte-exact SHA-256 transfer to HP + resource screen | 3 |
| 3 | Deterministic semantic evaluation | 3 + 1 baseline |

### 7.3 Candidate matrix (measured on HP)

| Field | Qwen2.5-Coder-1.5B | Qwen3-1.7B | SmolLM2-1.7B | Qwen2.5-Coder-0.5B (retired) |
|---|---|---|---|---|
| Parameter count | 1.54B | 1.72B | 1.71B | 0.49B |
| Architecture | Qwen2 (dense) | Qwen3 (dense, hybrid thinking) | Llama (dense) | Qwen2 (dense) |
| Instruction tuning | yes | yes | yes | yes |
| Code capability | code-specialist | general + code | general, weak code | code-specialist |
| Quantization | Q4_K_M | Q4_K_M | Q4_K_M | Q4_K_M |
| Format | GGUF | GGUF | GGUF | GGUF |
| Source | `Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF` | `unsloth/Qwen3-1.7B-GGUF` | `HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF` | pre-existing on HP |
| Licence | Apache-2.0 | Apache-2.0 | Apache-2.0 | Apache-2.0 |
| Context window (declared) | 32,768 | 32,768 | 8,192 | 32,768 |
| Estimated RAM | ~1.2 GB | ~1.3 GB | ~1.2 GB | ~0.5 GB |
| **Actual loaded RSS** | **1657.4 MB** | **1990.2 MB** | **2154.3 MB** | **495.0 MB** |
| **Peak memory** | 1657.4 MB | 1990.2 MB | 2154.3 MB | 495.0 MB |
| Runtime compatibility | load OK 2.31 s | load OK 2.12–2.73 s | load OK 2.09 s | load OK 1.62 s |
| Known limitations | C 2/6, G 2/3; 12 items failed | **requires `--reasoning off`**; verbose (9/27 hit cap); D 1/4 | C 0/6, E 0/3, A 0/5 | retired; 18.5% correctness |

**File size and hash, verified byte-identical on the HP after transfer:**

| Model | Bytes | SHA-256 (re-hashed on HP) |
|---|---:|---|
| Qwen2.5-Coder-1.5B Q4_K_M | 1,117,320,768 | `CC324AF070C2ECBFD324A30884D2F951A7FF756ABA85CB811A6EC436933BB046` |
| Qwen3-1.7B Q4_K_M | 1,107,409,472 | `B139949C5BD74937AD8ED8C8CF3D9FFB1E99C866C823204DC42C0D91FA181897` |
| SmolLM2-1.7B Q4_K_M | 1,055,609,536 | `DECD2598BC2C8ED08C19ADC3C8FDD461EE19ED5708679D1C54EF54A5A30D4F33` |
| Qwen2.5-Coder-0.5B (pre-existing) | 491,400,064 | `1D9614638D18024D0FBB36575A15F1302A3ADF044DF10345688EC4F6E1C4FF32` (matches Gate 2.2 / 2.3) |

---

## 8. Resource-Safety Screen

Measured before any semantic scoring. Actual runtime behaviour is treated as
authoritative; theoretical size was not accepted as sufficient.

| Model | Load | Load time | Free RAM before | Free RAM after | RSS | Private | Pagefile used | Crash/hang |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Qwen2.5-Coder-1.5B | OK | 2.31 s | 3,280,644 KB | 1,591,308 KB | 1657.4 MB | 835.7 MB | 277 MB | none |
| Qwen3-1.7B | OK | 2.12–2.73 s | 3,458,756 KB | 1,468,928 KB | 1990.2 MB | 1035.5 MB | 276 MB | none |
| SmolLM2-1.7B | OK | 2.09 s | 3,699,744 KB | 1,445,236 KB | 2154.3 MB | 1242.6 MB | 350 MB | none |

---

## 9. Standardized Evaluation Environment

Every candidate comparison used the same environment:

| Held constant | Value |
|---|---|
| Machine | HP `192.168.1.104`, Windows 11 build 26200 |
| Runtime | llama.cpp `0.4.1-dev` b10964, SHA-256 `AA2E1F5C…` |
| Threads / batch / slots | `-t 4 -tb 4 -np 1` |
| Context | `-c 2048` |
| Temperature / seed | `0 / 42` |
| Endpoint | `/v1/chat/completions`, loopback + SSH forward |
| Prompt formatting | single user message, stock chat template |
| Evaluation suite | 27 items, identical for every candidate |
| Scoring | identical deterministic checkers (`eval_suite.py`, `items.py`) |
| Power | mains + High Performance (asserted per run) |

**Recorded deviations (Gate 1 Step 5 requires explicit recording, not silent
normalisation):**

1. **Qwen3-1.7B — `--reasoning off` (server-side).** Qwen3 is a hybrid thinking
   model. Run with the stock template, it consumes the entire token budget in the
   `<think>` channel and returns **empty content** (measured: 1/27, 26/27
   responses truncated at the cap). Both the artifact run and the corrected run
   are retained as evidence. Two ways of disabling it were measured and are
   equivalent: per-request `chat_template_kwargs.enable_thinking=false` (15/27)
   and the server flag `--reasoning off` (16/27, stock requests). The **server
   flag is the qualified configuration** because the canonical AutoForge adapter
   does not forward per-request template kwargs.
2. **Relaxed-budget sub-run.** Every candidate was additionally run with the
   per-item token budget multiplied by 8 (capped at 900) to separate *format
   non-compliance* from *incorrect knowledge*. This was applied **identically to
   all candidates**, so it does not break comparability.

---

## 10. Semantic Evaluation Methodology

### 10.1 Suite

27 items, all scored by **deterministic** checkers. **No model-as-judge was used
for correctness anywhere.**

| Category | Items | Deterministic mechanism |
|---|---:|---|
| A — code understanding | 5 | Single-letter answer parsed deterministically; **ground truth established by EXECUTING each snippet** |
| B — code generation | 3 | Generated Python is **executed** against hidden tests never shown to the model |
| C — debugging | 6 | Two-part: root cause must be named (keyword set) **and** the repaired code must **execute and pass** hidden tests |
| D — engineering reasoning | 4 | Bounded exact numeric/enum answer |
| E — structured output | 3 | JSON parse + required keys + type checks + enum membership + value correctness + **forbidden-key absence** |
| F — context / distractor | 3 | Must use the authoritative evidence and ignore distractors |
| G — verification / critique | 3 | Must identify a planted defect / reject an unsupported claim |

### 10.2 Two budgets

* **Strict (primary):** per-item budgets 16–500 tokens, reflecting a real worker
  contract where output shape is constrained.
* **Relaxed (diagnostic):** x8 capped at 900, to expose knowledge that is masked
  by a tight output budget.

### 10.3 Harness integrity (important)

Two **harness** defects were found and fixed before results were trusted, and
they are disclosed because they initially produced *false model failures*:

1. **Wrong expected answers in A2 and A5.** Ground truth for the A items is now
   **established by executing each source program** and comparing to the declared
   expected answer, enforced by `selftest_checkers.py::verify_ground_truth()`.
   Before the fix, Qwen2.5-Coder-1.5B was marked wrong on A2 and A5 for answers
   that were **correct**; its true score is 15/27, not 12/27.
2. **Duplicated item ids.** E1–E3 were emitted twice and D1–D4 were dropped by an
   editing fault. Fixed; `selftest_checkers.py` now fails on duplicate ids.

**Harness self-test result (must pass before any scoring run):**

```
ground truth (executed): 5/5 verified
checkers verified: 27/27
EXIT=0
```

### 10.4 Deterministic vs model-mediated

All correctness evidence in Sections 11–14 is **deterministic**. **No
model-mediated (model-as-judge) evidence was collected or used.** This is a
deliberate strengthening of Gate 1 Step 8: because every item admits an exact
checker, no judge model was introduced, so no answer depends on one model grading
another.

---

## 11. Deterministic Results

### 11.1 Category matrix (strict budget, mains + High Performance)


---

## 12. Critical-Error Analysis

Gate 1 forbids hiding critical-error behaviour behind an average. Critical
categories are those where a wrong answer causes real engineering damage:

* **C — debugging:** failing to find a real defect, or proposing a repair that
  changes correct surrounding behaviour.
* **G — verification / critique:** missing a planted defect, or endorsing an
  unsupported claim. Highest risk because auxiliary workers serve as reviewers.
* **E — structured output:** producing output the orchestrator cannot parse.

**CRITICAL-ERROR RATE = 1 − (correct on C+G+E) / (total on C+G+E).**

| Model | Critical correct | **Critical-error rate** |
|---|---:|---:|
| **Qwen3-1.7B** | **9/12** | **25.0%** |
| Qwen2.5-Coder-1.5B | 6/12 | 50.0% |
| SmolLM2-1.7B | 2/12 | 83.3% |
| Qwen2.5-Coder-0.5B (retired) | 2/12 | 83.3% |

### 12.1 Nature of the critical failures

**Qwen3-1.7B** — fails `C3` (mutable default argument) and `C4` (malformed
segment not guarded before unpacking). Both are *specific* classes of defect it
does not recognise. Passes all of G.

**Qwen2.5-Coder-1.5B** — fails `C2` (mutation during iteration), `C3`,
`C4`, and `C6` (bare `except:` hiding a bug). `C6` is the most serious: the
model fails to flag a **bare except that silently swallows a TypeError** and
proposes code that still hides the bug. It also fails `G1`, asserting "NONE"
where two real defects exist. For a critic role this is disqualifying on its own.

**SmolLM2-1.7B** — `C 0/6`. It cannot identify any of the six planted defects.
Not suitable for any debugging or review role.

### 12.2 Why this decided the gate

Under the Gate 1 priority order, semantic correctness is first and critical-error
rate second. The two viable candidates are within 3.7 points of each other on raw
correctness (59.3% vs 55.6%) — a difference well inside the noise of a 27-item
suite. They are **separated by 25 points of critical-error rate**, which is not
noise. A faster model that is materially less reliable in exactly the categories
that cause engineering damage must lose, and here it does.

---

## 13. Context Robustness

| Item | Test | Qwen3-1.7B | Qwen2.5-Coder-1.5B |
|---|---|---|---|
| F1 | Authoritative `LOG_LEVEL` in `settings.py` vs an unused local shadow in `routes.py` | **PASS** | PASS |
| F2 | Ratified spec (3) vs a superseded draft (7) and a stale wiki (10) | **PASS** | PASS |
| F3 | `read()` returns `compute_default(k)` on a cache miss; `None` is a plausible distractor | **PASS** | **FAIL** (answered `None`) |
| **F total** | | **3/3** | **2/3** |

**Qwen3-1.7B is the only candidate with perfect context/distractor robustness.**
It ignored both a contradicting superseded source and a stale one, and it did not
stop at the intermediate `None` returned by the callee — it followed the actual
control flow. For a worker that must read repository context, this is the single
most transferable property measured in this gate.

**Unsupported claims (tracked as a HIGH-priority signal).** G1 embeds an empty-input
average with a `:.1f` display format and asks for every real defect. Qwen3-1.7B
identified both (undefined mean; misleading displayed precision). Qwen2.5-Coder-1.5B
answered "NONE" — an unsupported claim, and a false negative on a review task.

### 13.3 Qwen3 hybrid-reasoning behaviour (recorded deviation)

| Configuration | Deterministic | Truncated at cap | AutoForge-path output |
|---|---:|---:|---|
| Stock template, thinking ON | **1/27** | 26/27 | **empty content**, `finish_reason=length` |

---

## 14. Stability

Three full passes of all 27 items per candidate (81 requests each), same host,
same runtime, same power precondition, no instrumentation sampler running.

| Metric | Qwen2.5-Coder-1.5B | **Qwen3-1.7B** |
|---|---:|---:|
| Requests | 81 | 81 |
| Request errors | **0** | **0** |
| Crashes / hangs / timeouts | **0** | **0** |
| Deterministic pass | 42/81 (51.9%) | **47/81 (58.0%)** |
| Items with inconsistent results across 3 repeats | **0** | 2 (`A1`, `F1`) |
| Generation tok/s mean | 38.22 | 27.14 |
| Generation tok/s sd / CV | 13.17 / 34.5% | **6.44 / 23.7%** |

* **No candidate was disqualified on stability.** No crash, hang, timeout or
  memory-growth event was observed on any model in any run of this gate.
* Qwen2.5-Coder-1.5B is **perfectly repeatable** (0 inconsistent items).
* Qwen3-1.7B showed 2 inconsistent items across repeats. Both are
  **near-boundary** items (A1 trace-through, F1 repository-context lookup) where
  greedy decoding is deterministic *for a fixed prompt* but the underlying item
  is close to the model's decision boundary. The inconsistency is disclosed
  rather than smoothed; it is a mild reliability cost of the candidate.
* Qwen3-1.7B has **lower throughput variance** (CV 23.7% vs 34.5%), which
  matters more than raw speed for a worker shared by several orchestrator tasks.
* No memory growth was observed: resident set did not increase across the
  81-request run for either candidate.
* **Bounded by:** the mid-gate host sleep (Section 3.1). Stability evidence
  covers contiguous windows, not long-duration soak.

---

## 15. Throughput

**Every metric is labelled explicitly.** The Gate 2.3 lesson — never present
prompt processing as generation throughput — is enforced structurally: the
harness reads llama.cpp's own `timings.predicted_*` (decode only) and
`timings.prompt_*` (prefill) fields separately, and reports client wall-clock as
a third, distinct quantity.

### 15.1 Primary runs (strict budget)

| Model | **GENERATION** tok/s (mean / median / sd / CV / min / max) | **PREFILL** tok/s (mean) | **END-TO-END** wall s (mean / median / max) |
|---|---|---:|---:|
| **Qwen3-1.7B** | **26.50 / 25.36 / 4.87 / 18.4% / 22.39 / 45.61** | 84.86 | 4.48 / 3.17 / 19.62 |
| Qwen2.5-Coder-1.5B | 38.66 / 29.12 / 13.09 / 33.8% / 27.68 / 56.73 | 45.06 | 2.04 / 1.60 / 5.55 |
| SmolLM2-1.7B | 28.53 / 25.92 / 7.45 / 26.1% / 21.26 / 50.43 | 72.76 | 4.12 / 3.07 / 11.32 |
| Qwen2.5-Coder-0.5B (retired) | **79.59 / 63.51 / 24.65 / 31.0% / 56.37 / 125.03** | 153.10 | 1.98 / 1.53 / 6.79 |

n = 27 requests per row. Source: `THROUGHPUT.json`.

### 15.2 Stability runs (n = 81 each)

| Model | Generation mean | sd | CV |
|---|---:|---:|---:|
| Qwen3-1.7B | 27.14 | 6.44 | 23.7% |
| Qwen2.5-Coder-1.5B | 38.22 | 13.17 | 34.5% |

### 15.3 Reading these numbers honestly

* Qwen2.5-Coder-1.5B is **1.46x faster than the selected candidate** on decode.
  That is a real cost and is stated plainly.
* The retired 0.5B is **3.0x faster than the selected candidate** and still
  scores 18.5%. **Throughput did not decide this gate**, by design.
* The generation means are inflated by very short outputs: the A/D/F items cap at
  16–48 tokens, where per-token overhead dominates (up to 56.7 tok/s observed).
  The **median** (Qwen3-1.7B 25.36 vs Qwen2.5-Coder-1.5B 29.12 tok/s) is the more
  representative figure for real work, and narrows the gap to **1.15x**.
* Prefill rates differ mainly because prompt sizes differ between the two suites
  (Qwen3-1.7B mean 101.5 prompt tokens vs 26.1) — an artefact of item mix and
  response length, **not** a model property. No prefill conclusion is drawn.
* Throughput is **SECONDARY** in the Gate 1 priority order. It did not overturn
  the semantic result.

---

## 16. Memory

| Model | File | RSS loaded | Private | Free RAM after load | Pagefile used | Verdict |
|---|---:|---:|---:|---:|---:|---|
| Qwen2.5-Coder-0.5B | 469 MiB | 495.0 MB | 194.8 MB | 3.05 GiB | 350 MB | safe |
| Qwen2.5-Coder-1.5B | 1065 MiB | 1657.4 MB | 835.7 MB | 1.52 GiB | 277 MB | safe |

---

## 17. Candidate Comparison

| # | Criterion (Gate 1 priority) | Weight | Qwen3-1.7B | Qwen2.5-Coder-1.5B | SmolLM2-1.7B | 0.5B (retired) |
|---|---|---|---|---|---|---|
| 1 | **Deterministic correctness** | PRIMARY | **16/27** | 15/27 | 6/27 | 5/27 |
| 2 | **Critical-error rate** (C+G+E) | PRIMARY | **25.0%** | 50.0% | 83.3% | 83.3% |
| 3 | Code understanding (A) | HIGH | 1/5 | **3/5** | 0/5 | 1/5 |
| 4 | Code generation (B) | HIGH | **2/3** | 1/3 | **2/3** | 1/3 |
| 5 | Debugging (C) | HIGH | **4/6** | 2/6 | 0/6 | 0/6 |
| 6 | Engineering reasoning (D) | HIGH | 1/4 | **3/4** | 1/4 | 0/4 |
| 7 | Structured validity (E) | HIGH | **2/3** | **2/3** | 0/3 | 1/3 |
| 8 | Context robustness (F) | HIGH | **3/3** | 2/3 | 1/3 | 1/3 |
| 9 | Verification / unsupported claims (G) | HIGH | **3/3** | 2/3 | 2/3 | 1/3 |
| 10 | Stability (0 errors, repeatability) | HIGH | 2 items vary | **0 vary** | not run | not run |
| 11 | Memory safety | HIGH | safe (1.40 GiB free) | **safe (1.52 GiB free)** | safe (1.38 GiB free) | **safe (3.05 GiB free)** |
| 12 | Latency | SECONDARY | 4.48 s | **2.04 s** | 4.12 s | **1.98 s** |
| 13 | Generation tok/s | SECONDARY | 26.50 | 38.66 | 28.53 | **79.59** |

**No composite "intelligence score" is produced.** The measurements do not
support one, and Gate 1 Step 7 forbids a misleading aggregate. The underlying
per-category numbers are shown above; nothing is hidden behind an average.

### 17.1 Decision

**Qwen3-1.7B — QUALIFIED CANDIDATE.** Wins on both PRIMARY signals (criteria 1
and 2), is perfect on the two categories most indicative of a reviewer role
(F, G), and is 1.46x slower than the backup and 3.0x slower than the rejected
baseline. Under the Gate 1 decision principle, a materially lower critical-error
rate **outranks** a 1.46x throughput advantage.

**Qwen2.5-Coder-1.5B — QUALIFIED BACKUP.** Within 1 item of the candidate on raw
correctness, faster, more repeatable, lower memory, and requires no reasoning
flag. Inferior on the deciding signal: **double the critical-error rate**, and it
fails G1 by asserting "NONE" where real defects exist — a false negative in
exactly the critic role this worker is intended to serve.

**SmolLM2-1.7B — REJECTED.** `C 0/6`, `E 0/3`, `A 0/5`. Cannot identify any of
the six planted defects and produced no schema-valid structured output. Highest
RSS of all models despite the smallest file. Not useful for engineering work.

**Qwen2.5-Coder-0.5B — REJECTED (re-confirmed).** Tested only as the required

---

## 18. Rejected Candidates and Reasons

| Candidate | Stage | Reason |
|---|---|---|
| **SmolLM2-1.7B-Instruct** | Semantic | `C 0/6`, `E 0/3`, `A 0/5`; no schema-valid output; highest RSS (2154.3 MB) despite smallest file. Engineering-usefulness failure. |
| **Qwen2.5-Coder-0.5B-Instruct** | Semantic | 5/27 (18.5%), critical-error rate 83.3%. Retired status re-confirmed by measurement. Tested **only** as historical baseline, as permitted. |
| **gemma-3-1b-it** | Metadata | 1.0B below the useful floor; Gemma licence is the most restrictive in the candidate set. Not downloaded — no HP resources wasted. |
| **Llama-3.2-1B-Instruct** | Metadata | 1.24B below the 1.5B floor; Llama 3.2 1B is documented as materially weaker on code than its 3B sibling; restrictive licence. |
| **Qwen2.5-Coder-3B** | Scope | 3.09B above the ~2.5B search target. Already has HP history (~14.4 tok/s). Not downloaded, not re-tested. |
| **DeepSeek-R1-Distill-1.5B** | Metadata | Distil-reasoning emits long CoT. This gate demonstrated what that costs here: Qwen3 with its reasoning channel left on scored **1/27** and truncated **26/27** responses. A 1.5B class model cannot afford a reasoning budget for bounded worker tasks. |
| **CodeGemma / StarCoder2-3B class** | Metadata | StarCoder2-3B is base (non-instructional) — fails the instruction-tuning requirement; 3B above scope. |

**Download discipline:** only 3 models were transferred to the HP. Five were
eliminated on metadata alone. No model was downloaded speculatively.

---

## 19. Qualified Candidate

### `Qwen3-1.7B` — Q4_K_M, GGUF, Apache-2.0

| Property | Value |
|---|---|
| **HP verdict** | **QUALIFIED CANDIDATE** (for cross-machine validation) |
| Parameters | 1.72B (2.03B total) |
| Architecture | Qwen3 dense, hybrid thinking |
| Quantization / format | Q4_K_M / GGUF |
| File size | 1,107,409,472 bytes |
| SHA-256 | `B139949C5BD74937AD8ED8C8CF3D9FFB1E99C866C823204DC42C0D91FA181897` |
| Declared context | 32,768 (tested at 2,048) |
| Load time | 2.12–2.73 s |
| Resident memory | 1990.2 MB; 1.40 GiB free RAM retained |
| Deterministic correctness | **16/27 (59.3%)** |
| **Critical-error rate** | **25.0% (9/12)** |
| Stability | 81 requests, **0 errors**, 2/27 items vary across repeats |
| Generation tok/s | 26.50 mean / 25.36 median (decode only) |
| **Required runtime configuration** | **`--reasoning off` on llama-server** |
| AutoForge canonical path | **verified**, schema-valid response, CE + Compaction ON |

**Conditions attached to this qualification:**

1. Must be served with `--reasoning off`. Without it the AutoForge canonical
   path returns **empty content**. This is a **deployment requirement**, not an
   AutoForge code change, and was proven working in this gate.
2. The declared 32,768 context is **untested** on this host; only 2,048 was
   exercised.
3. Qualified on **HP only**. M1 and M6 were **not tested** and must not be
   assumed.
4. 16/27 means it is **not** a replacement for the M6 authority model. It is a
   bounded auxiliary worker: strong at context-grounded review, structured output
   and defect-finding; **weak at multi-step constraint reasoning (D 1/4)** and at
   terse multiple-choice code tracing (A 1/5).

---

## 20. Backup Candidate

### `Qwen2.5-Coder-1.5B-Instruct` — Q4_K_M, GGUF, Apache-2.0

| Property | Value |
|---|---|
| **HP verdict** | **QUALIFIED BACKUP** |
| Parameters | 1.54B |
| Architecture | Qwen2 dense |
| File size | 1,117,320,768 bytes |
| SHA-256 | `CC324AF070C2ECBFD324A30884D2F951A7FF756ABA85CB811A6EC436933BB046` |
| Load time | 2.31 s |
| Resident memory | 1657.4 MB; 1.52 GiB free RAM retained |
| Deterministic correctness | 15/27 (55.6%) |
| **Critical-error rate** | **50.0% (6/12)** |
| Stability | 81 requests, **0 errors**, **0/27 items vary** across repeats |
| Generation tok/s | 38.66 mean / 29.12 median |
| Required runtime configuration | **none — stock chat template** |
| AutoForge canonical path | verified, schema-valid response |

**Why backup and not candidate:** double the critical-error rate, fails the
planted-defect review item (G1) with "NONE", and misses F3. It is **1.46x
faster, perfectly repeatable, uses 333 MB less memory and needs no special
runtime flag** — which makes it the **preferred fallback if `--reasoning off`
is unavailable** in any later deployment context.


---

## 21. Cross-Machine Portability Considerations (HP -> M1 -> M6)

**M1 and M6 were NOT tested in this gate.** The following documents what must be
validated later — it is not a measurement.

| Dimension | Qwen3-1.7B (candidate) | Qwen2.5-Coder-1.5B (backup) |
|---|---|---|
| llama.cpp availability | HP: b10964 proven. M6 has llama-server 0.4.1 (b10964) — **same commit**, so `--reasoning off` is expected to work; unverified | b10964 proven on HP; 0.4.1 on M6 |
| GGUF availability | Official Qwen GGUF quantised by unsloth; Apache-2.0 | Official `Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF`; Apache-2.0 |
| MLX conversion | Not required — the same GGUF runs on Apple Silicon via llama.cpp. MLX-native conversion is an optimisation path, not a requirement | Same |
| Architecture support | Qwen3, standard dense transformer; supported by ggml and MLX | Qwen2; widely supported |
| Tokenizer compatibility | Qwen2-family BPE. **Different from the retired 0.5B** — token/context budget maths calibrated on 0.5B must be re-measured | Qwen2-family BPE; **same family as the retired 0.5B**, so existing calibration carries over approximately |
| Quantization availability | Q4_K_M canonical; Q8_0 available | Full Q2_K..Q8_0 range |
| Context support | 32,768 declared; **only 2,048 tested** | 32,768 declared; only 2,048 tested |
| Expected memory @2048 | **1990.2 MB measured on HP** | **1657.4 MB measured on HP** |
| Deployment flag | **`--reasoning off` required** | none |

**Portability risk ranking.**

1. **`--reasoning off` is the single largest portability item.** It must be
   applied identically wherever this model is served. The AutoForge adapter
   cannot supply it per-request, so it is a **runtime-startup** concern. A
   deployment that starts the server without it will get **empty responses that
   look like a network or routing failure** — a genuinely misleading failure mode.
2. **Tokenizer change** versus the retired 0.5B. Prompt/context budget and token
   accounting constants carried over from Gate 2.2/2.3 must be re-measured. The
   backup shares the Qwen2 tokenizer family with the retired model, so it is
   lower risk here.
3. **Memory.** M1/M6 memory is unknown to this gate. At 1990.2 MB the candidate
   fits the HP's 7.245 GiB with 1.40 GiB spare; a machine with less headroom
   could page. Must be measured, not assumed.
4. **Throughput will differ by machine.** HP numbers are CPU-bound on a
   Ryzen 3 7320U and are **not** a prediction for Apple Silicon.

---

## 22. Limitations

Stated explicitly; none of these is worked around silently.

1. **Single machine.** HP only. M1 and M6 untested, as instructed. This is
   **not** a global worker selection.
2. **Suite size.** 27 items. The 3.7-point raw-correctness gap between the top two
   candidates is **within the noise** of a suite this size. The decision rests on
   the critical-error signal (12 items, 25-point gap), which is far larger — but
   neither figure is a high-confidence estimate, and **no confidence interval is
   claimed**.
3. **Prompt-template sensitivity.** The D and A categories have tight token
   budgets and are sensitive to output-verbosity style. The relaxed sub-run was
   added specifically to expose this and is reported for both top candidates.
4. **Context beyond 2,048 untested.** All runs used the Gate 2.2 context of
   2,048. The 32,768 declared window is unverified on this host.
5. **No long-duration soak.** Stability is 81 requests per candidate in contiguous
   windows. The mid-gate host sleep (Section 3.1) means multi-hour soak evidence
   does not exist.
6. **Power state changed mid-gate.** The HP began on battery and moved to mains
   before measurement. All reported runs are mains + High Performance and assert
   this per-run, but no battery-state comparison was made.
7. **Single seed.** All runs use `temp=0, seed=42`. Cross-seed robustness was not
   measured. The 2 varying items in the Qwen3 stability run indicate the suite
   does exercise the decision boundary, but a multi-seed sweep was not run.
8. **Qwen3-1.7B was tested with reasoning OFF.** Its reasoning-enabled capability
   is unmeasured here; the stock-template run (1/27) measures template behaviour
   under a fixed budget, not the model's reasoning ceiling.
9. **English-only, Python-only engineering tasks.** No other language or stack

---

## 23. Reproducibility Information

### 23.1 Artefacts

| Path | Contents |
|---|---|
| `inference-lab/hp-aux-worker-gate1/eval_suite.py` | Deterministic checkers, JSON/code extraction, executors |
| `inference-lab/hp-aux-worker-gate1/items.py` | 27-item bank, hidden tests, planted-defect sources |
| `inference-lab/hp-aux-worker-gate1/selftest_checkers.py` | Harness self-test — **must exit 0 before scoring** |
| `inference-lab/hp-aux-worker-gate1/run_eval.py` | Suite runner (timing labels, `--no-think`, `--scale`) |
| `inference-lab/hp-aux-worker-gate1/start_server.ps1` | HP server launch + load/memory/power evidence |
| `inference-lab/hp-aux-worker-gate1/collect_env.ps1` | Environment + power capture |
| `inference-lab/hp-aux-worker-gate1/tunnel.sh` | SSH local-forward (loopback only, no firewall rule) |
| `inference-lab/hp-aux-worker-gate1/autoforge_path_probe.py` | Step 9 canonical-path probe |
| `inference-lab/hp-aux-worker-gate1/scorecard.py` | Aggregated scorecard -> `SCORECARD.json` |
| `inference-lab/hp-aux-worker-gate1/throughput.py` | Labelled throughput table -> `THROUGHPUT.json` |
| `inference-lab/hp-aux-worker-gate1/evidence/` | All raw JSON / text evidence files |

### 23.2 Evidence files

`01_hp_environment.txt`, `10_eval_qwen25coder15b.json`,
`11_eval_qwen3_17b.json`, `11_eval_qwen3_17b_THINKINGMODE_ARTIFACT.json`,
`12_eval_qwen3_17b_RELAXED.json`, `13_eval_smollm2_17b.json`,
`14_eval_qwen25coder05b_RETIRED_BASELINE.json`,
`15_eval_qwen25coder15b_RELAXED.json`, `16_stability_qwen25coder15b.json`,
`17_stability_qwen3_17b.json`, `18_eval_qwen3_17b_SERVER_REASONING_OFF.json`,
`20_autoforge_path_qwen25coder15b.json`,
`21_autoforge_path_qwen3_17b.json` (FAILS — stock template),
`22_autoforge_path_qwen3_17b_reasoning_off.json` (PASSES).

### 23.3 Reproduction sequence

```bash
cd inference-lab/hp-aux-worker-gate1
python3 selftest_checkers.py      # MUST print 5/5 ground truth and 27/27 checkers, exit 0

scp start_server.ps1 collect_env.ps1 autoforge@192.168.1.104:
ssh autoforge@192.168.1.104 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\autoforge\collect_env.ps1'
ssh autoforge@192.168.1.104 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\autoforge\start_server.ps1 -Model C:\Users\autoforge\hpgate1_models\qwen3-1.7b-q4_k_m.gguf -Label qwen3_17b -Port 19700 -Ctx 2048 -Threads 4 -Detached -Reasoning off'

bash tunnel.sh 19700
python3 run_eval.py --base-url http://127.0.0.1:19700/v1 --model '<path>' --label qwen3_17b \
  --out evidence/18_eval_qwen3_17b_SERVER_REASONING_OFF.json
python3 scorecard.py && python3 throughput.py

# Step 9 - run from the AutoForge repo root with the project venv:
.venv/bin/python inference-lab/hp-aux-worker-gate1/autoforge_path_probe.py \
  --base-url http://127.0.0.1:19700/v1 --model '<path>' \
  --out inference-lab/hp-aux-worker-gate1/evidence/22_autoforge_path_qwen3_17b_reasoning_off.json
```

### 23.4 Pinned identities


---

## 24. Repository Safety (Gate 1 Step 17)

### 24.1 Verification output

```
$ git status --short
?? Cline_TaskComplete_Hook_SUMMARY.md      (pre-existing)
?? ENHANCED_HOOK_SUMMARY.md                (pre-existing)
?? gate-2.3-power-validation/               (pre-existing, historical evidence)
?? gate-2.3-reconciliation/                 (pre-existing, historical evidence)
?? inference-lab/                           (NEW - this gate's harness + evidence)
?? pytest.ini                               (pre-existing)

$ git diff --stat
(empty - no tracked file modified)

$ git diff --cached --stat
(empty - nothing staged)

$ git log --oneline -1
238c6bc (HEAD -> main, origin/main, origin/HEAD) feat: enable and certify context compaction
```

### 24.2 Findings

* **No tracked AutoForge source file was modified.** `git diff --stat` and
  `git diff --cached --stat` are both empty.
* **HEAD is unchanged** at `238c6bc`. **No commit, no push, no stash, no reset,
  no history modification.**
* All new files are confined to the untracked `inference-lab/` directory and
  `docs/inference-lab/AUXILIARY_WORKER_HP_QUALIFICATION_REPORT.md`.
* One stray zero-byte file named `" "` appeared in the repository root during
  harness editing. It was inspected (0 bytes, not a directory, not ignored, not
  tracked) and **removed**. No tracked file was ever affected.

### 24.3 Frozen systems — verified untouched

Context Engineering, Context Compaction, 18-J, 18-K, Kernel, Model Router
production policy, M6 authority model, M1 configuration, existing inference-lab
certification evidence, AutoForge Brain and Full-System Certification were **not
modified**. The Step 9 path probe constructed the system in a **temporary
workspace** and supplied the runtime endpoint only through the documented
`AUTOFORGE_LOCAL_RUNTIME_URL` environment override — a deployment concern. Both
probe evidence files record `production_config_modified: false`.

No Ollama was installed or used. No cloud dependency was introduced. The
canonical llama.cpp local runtime architecture was neither removed nor altered.

### 24.4 Focused tests (only for files legitimately touched)

The only AutoForge code exercised was read-only invocation of existing components
by the Step 9 probe. No AutoForge file was edited, so no file-specific test run
was owed; the relevant existing suites were run as a regression check:

```
$ .venv/bin/python -m pytest packages/execution/tests/test_context_compaction.py \
                      packages/execution/tests/test_context_rollout.py -q
95 passed, 102 warnings in 0.53s
```

No repository-wide refactor was attempted.

### 24.5 Report-claim verification

Every headline number in this report is machine-checked against the raw evidence
files, so the published figures cannot drift from the measurements:

```
$ python3 verify_report_claims.py
36/36 report claims match the raw evidence
ratios: {'Q2.5C/Qwen3 gen': 1.46, '0.5B/Qwen3 gen': 3.0}
EXIT=0
```

The harness itself is separately gated: `selftest_checkers.py` must report `5/5`
executed ground truth and `27/27` checkers before any scoring run is trusted
(Section 10.3).

---

## 25. Final Verdict

```
PASS WITH CONDITIONS
```

### 25.1 Rationale

A credible HP auxiliary-worker candidate has been identified with **sufficient
semantic, stability, memory and runtime evidence**:

* **Semantic:** 27-item deterministic suite with machine-verified ground truth;
  16/27 (59.3%) with a **25.0% critical-error rate**, decisively ahead of the
  backup (50.0%) and far ahead of both rejected models (83.3%).
* **Stability:** 81 requests, **zero errors, zero crashes, zero hangs**, 23.7%
  throughput CV.
* **Memory:** 1990.2 MB resident, 1.40 GiB free RAM retained, memory pressure
  LOW, no sustained paging, on a 7.245 GiB host.
* **Runtime:** loads in 2.1–2.7 s on the unchanged certified llama.cpp b10964.
* **Canonical path:** the real AutoForge chain — Context Engineering ON, Context
  Compaction ON and triggered, local runtime, deterministic schema verification —
  verified end-to-end.

**Why not a clean PASS:** the selected candidate carries a **material deployment
condition** — the mandatory `--reasoning off` server flag — whose absence
produces **silent empty responses** rather than a visible error. It is also
1.46x slower than the qualified backup, has a 1/4 score on bounded constraint
reasoning, and its 3.7-point lead in raw correctness over the backup is within
the noise of a 27-item suite. The qualification is therefore real but
**explicitly bounded**, and is stated as such rather than presented as
unconditional.

### 25.2 Conditions

1. `Qwen3-1.7B` must be served with `--reasoning off`. **Failure mode if
   ignored: empty content, not an error.**
2. Qualified on **HP only**. M1 and M6 remain unqualified and untested.
3. Context window beyond 2,048 is unverified.
4. If a deployment cannot apply the server flag, **Qwen2.5-Coder-1.5B** is the
   qualified fallback (no flag required, 1.46x faster, but 2x the critical-error
   rate).
5. No production promotion is authorised by this report.

### 25.3 Result classification

| Candidate | Classification |
|---|---|
| **Qwen3-1.7B Q4_K_M** | **QUALIFIED CANDIDATE** — HP-qualified, for cross-machine validation |
| **Qwen2.5-Coder-1.5B-Instruct Q4_K_M** | **QUALIFIED BACKUP** |
| SmolLM2-1.7B-Instruct Q4_K_M | **REJECTED** — engineering-usefulness failure |
| Qwen2.5-Coder-0.5B-Instruct Q4_K_M | **REJECTED** — re-confirmed; 18.5% correctness |
| gemma-3-1b-it, Llama-3.2-1B, Qwen2.5-Coder-3B, DeepSeek-R1-Distill-1.5B, StarCoder2-3B | **REJECTED / OUT OF SCOPE** at metadata or scope stage |

**This HP result is NOT the final global worker selection.** It is an
*HP-qualified candidate for cross-machine validation*. The next gates are M1
qualification, then M6 qualification, then cross-machine comparison, then final
worker selection.

---

## ABSOLUTE STOP CONDITION — GATE 1 COMPLETE

Candidate discovery, resource screening, semantic evaluation, stability testing,
throughput testing, report generation and repository-state verification are
**complete**.

**STOPPED. Nothing further was performed.**

Not done, as instructed: M1 testing, M6 testing, global worker selection, any
production routing change, Audit, AutoForge Brain, Full-System Certification,
commit, push.

```
HP host         192.168.1.104  MAC 28:2e:89:de:e:33  WINDOWS / build 26200
llama-server    0.4.1-dev build 10964 commit b29c606e2
                SHA-256 AA2E1F5C67BE55F11BE26AE58D643A545CA07C6DE498F6F870330AC2F4DFEC73
Qwen3-1.7B      1,107,409,472 B  SHA-256 B139949C5BD74937AD8ED8C8CF3D9FFB1E99C866C823204DC42C0D91FA181897
Q2.5Coder-1.5B  1,117,320,768 B  SHA-256 CC324AF070C2ECBFD324A30884D2F951A7FF756ABA85CB811A6EC436933BB046
SmolLM2-1.7B    1,055,609,536 B  SHA-256 DECD2598BC2C8ED08C19ADC3C8FDD461EE19ED5708679D1C54EF54A5A30D4F33
Q2.5Coder-0.5B    491,400,064 B  SHA-256 1D9614638D18024D0FBB36575A15F1302A3ADF044DF10345688EC4F6E1C4FF32
                                                    (unchanged from Gate 2.2 / 2.3)
Flags           -c 2048 -t 4 -tb 4 -np 1 --temp 0 --seed 42 --no-warmup [--reasoning off]
Power           8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c (High performance) + BatteryStatus=2
Repo HEAD       238c6bc8361a72c831ff6c23e80af678f286cba9 (unchanged)
```

   was exercised.
10. **No concurrent-load test.** Single slot, sequential requests only. Multi-worker
    behaviour was not measured.

historical baseline. 5/27 (18.5%), critical-error rate 83.3%. This measurement
independently confirms the Gate 1 premise that the 0.5B model is **not** adequate
for the new auxiliary-worker requirement — and it is the fastest model on the
host.

| **Qwen3-1.7B** | 1056 MiB | **1990.2 MB** | 1035.5 MB | **1.40 GiB** | 276 MB | **safe, narrower margin** |
| SmolLM2-1.7B | 1006 MiB | 2154.3 MB | 1242.6 MB | 1.38 GiB | 350 MB | safe |

Notable and worth flagging: **SmolLM2-1.7B (1006 MiB) has the highest RSS
(2154.3 MB) of all models tested**, exceeding Qwen3-1.7B (1056 MiB). Resident
size does not track file size monotonically, so theoretical model size was
correctly not treated as a sufficient proxy.

Memory pressure remained **LOW** throughout (commit 53.42% of an 11,770.5 MB
limit). Pagefile usage rose only 239 MB -> 276–350 MB with **no sustained
paging**; the pagefile peak never moved from its historical 1314 MB.

| Per-request `chat_template_kwargs` | 15/27 | 9/27 | n/a (adapter cannot pass it) |
| **Server `--reasoning off` (qualified)** | **16/27** | 9/27 | **valid, schema-verified JSON** |

The qualified configuration is the **server flag**, because the canonical
`LocalRuntimeProviderAdapter` constructs its payload from a fixed parameter set
and does **not** forward per-request `chat_template_kwargs`. Supplying the flag at
the runtime is a **deployment concern** and required **no AutoForge code change**.

### 13.4 AutoForge canonical path (Step 9)

The **real** AutoForge stack was exercised — no parallel experimental prompt
architecture was created. `build_autoforge_system()` in a temp workspace, with
the endpoint supplied only through the documented `AUTOFORGE_LOCAL_RUNTIME_URL`
override.

Evidence: `evidence/20_autoforge_path_qwen25coder15b.json`,
`evidence/22_autoforge_path_qwen3_17b_reasoning_off.json`.

| Chain stage | Qwen2.5-Coder-1.5B | **Qwen3-1.7B** |
|---|---|---|
| Context Engineering ON | yes | yes |
| Context Compaction ON | yes | yes |
| Compaction record produced | yes (`iteration_boundary`) | yes (`iteration_boundary`) |
| Compaction persisted | yes | yes |
| MSC selected / considered | 8 / 8 | 8 / 8 |
| Budget resolved | yes | yes |
| Canonical prompt assembled | 1 message | 1 message |
| Runtime call | 13.21 s, 694 in / 67 out | 12.46 s, 679 in / 84 out |
| Deterministic verification | **schema_valid = true** | **schema_valid = true** |
| **Chain preserved** | **all true** | **all true** |

Both candidates traverse
`candidate -> model allocation -> canonical context path -> Context Engineering
-> Context Compaction -> local runtime -> response -> deterministic verification`
with the certified posture intact (**Context Engineering = ON, Context
Compaction = ON**). `production_config_modified = false` in both records.

**Qwen3-1.7B did not work on this path until `--reasoning off` was set at the
server.** With the stock template it produced 220 output tokens of thinking and
**zero visible content** (`local_runtime_response = false`). This was caught by
the deterministic verifier, not by inspection, and is reported as a real
integration requirement rather than smoothed over.

| Category | Qwen2.5-Coder-1.5B | **Qwen3-1.7B** | SmolLM2-1.7B | Qwen2.5-Coder-0.5B (retired) |
|---|---:|---:|---:|---:|
| A — code understanding | 3/5 | 1/5 | 0/5 | 1/5 |
| B — code generation | 1/3 | 2/3 | 2/3 | 1/3 |
| C — debugging | 2/6 | **4/6** | 0/6 | 0/6 |
| D — reasoning | **3/4** | 1/4 | 1/4 | 0/4 |
| E — structured output | 2/3 | 2/3 | 0/3 | 1/3 |
| F — context robustness | 2/3 | **3/3** | 1/3 | 1/3 |
| G — verification | 2/3 | **3/3** | 2/3 | 1/3 |
| **Total** | **15/27 (55.6%)** | **16/27 (59.3%)** | 6/27 (22.2%) | 5/27 (18.5%) |

### 11.2 Relaxed budget (identical budgets across candidates)

| Model | Strict | Relaxed | Delta |
|---|---:|---:|---|
| Qwen2.5-Coder-1.5B | 15/27 | 15/27 | **0** |
| Qwen3-1.7B | 16/27 | 16/27 | **0** |
| SmolLM2-1.7B | 6/27 | not run (not a contender) | — |

**Interpretation.** Qwen2.5-Coder-1.5B gains **nothing** from an 8x larger budget:
its failures are **genuine capability gaps**, not verbosity. This is a materially
different diagnosis from Qwen3-1.7B, whose strict-run token-cap truncations
(9/27) fall to 4/27 when given room — i.e. part of its strict score is
format-driven, and it still ends with the same pass count.

### 11.3 Failed items (exact)

**Qwen3-1.7B:** `A1, A2, A3, A5, B2, C3, C4, D1, D2, D3, D4, E1`
**Qwen2.5-Coder-1.5B:** `A1, A3, B2, B3, C2, C3, C4, C6, D2, E1, F3, G1`
**SmolLM2-1.7B:** 20 items failed (`C 0/6`, `E 0/3`, `A 0/5` decisive)
**Qwen2.5-Coder-0.5B (retired):** 22 items failed

### 11.4 Model-mediated results

**None.** See Section 10.4.

| Qwen2.5-Coder-0.5B | OK | 1.62 s | 3,691,644 KB | 3,176,660 KB | 495.0 MB | 194.8 MB | 350 MB | none |

**Findings.**

* All four models load cleanly in 1.6–2.7 s. No candidate destabilised Windows.
* Pagefile usage moved 239 MB (idle baseline) to 276–350 MB. The increase is
  **small and bounded**; pagefile *peak* never moved from its historical
  1314 MB. **No sustained swapping occurred.**
* Worst case is Qwen3-1.7B: 1.47 GiB free RAM retained with the model resident,
  on a 7.245 GiB host. That is a **narrow but adequate** margin; it is the
  reason the 3B model was excluded from the download funnel rather than tested
  and hoped for.
* No candidate was eliminated at this stage. Semantic evaluation, not size,
  produced the rejections.

**Transfer integrity.** The HP's sftp subsystem stalled on sustained
multi-hundred-MB streams (a 1.1 GB single-shot `scp` froze at ~896 MB, and the
host later slept). Models were therefore transferred as 48 MiB chunks, each
size-verified on arrival, reassembled in order on the HP, and **SHA-256 verified
after reassembly**. All three hashes match the values measured on M6 and, for
Qwen2.5-Coder-1.5B, the `X-Linked-ETag` published by HuggingFace.


### 7.2 Candidates considered and disposition

| Model | Params | Arch | Licence | Gated | Disposition |
|---|---:|---|---|---|---|
| Qwen2.5-Coder-1.5B-Instruct | 1.54B | Qwen2 | Apache-2.0 | no | **TESTED — qualified backup** |
| Qwen3-1.7B | 1.72B (2.03B total) | Qwen3 hybrid | Apache-2.0 | no | **TESTED — qualified candidate** |
| SmolLM2-1.7B-Instruct | 1.71B | Llama | Apache-2.0 | no | **TESTED — rejected** |
| gemma-3-1b-it | 1.0B | Gemma3 | Gemma | no | **Rejected at stage 1** — below the useful floor; most restrictive licence in the set |
| Llama-3.2-1B-Instruct | 1.24B | Llama | Llama 3.2 | no | **Rejected at stage 1** — below the 1.5B floor; weaker on code than the 3B sibling; restrictive licence |
| Qwen2.5-Coder-3B | 3.09B | Qwen2 | Qwen | no | **Excluded by scope** — above the ~2.5B target; already has HP history (~14.4 tok/s). Not downloaded, not re-tested |
| DeepSeek-R1-Distill-1.5B | 1.78B | Qwen2 | MIT | no | **Rejected at stage 1** — distil-reasoning emits long CoT; a 1.5B class model cannot afford that budget for bounded worker tasks on this host |
| CodeGemma / StarCoder2-3B class | 2–3B | various | various | mixed | **Rejected at stage 1** — StarCoder2-3B is base (non-instructional); 3B above scope |

figure is a CIM-reported nominal value and is not used as evidence. The Gate 2.3
conclusion is not reopened.
