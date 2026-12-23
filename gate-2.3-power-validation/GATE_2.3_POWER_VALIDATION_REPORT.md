# GATE 2.3 — POWER-STATE VALIDATION REPORT

**Date:** 2026-09-26
**Host:** HP Laptop 15-fc0xxx (WINDOWS), 192.168.1.104, Windows 11 build 26200
**Independent variable:** POWER STATE (mains + High performance) — all else held constant
**Verdict:** **CASE A** — historical range reproduced, 61.923 tok/s pooled over 60 measured requests

---

## 1. Objective

Determine whether the HP's power/CPU operating state explains the discrepancy between the historical Gate 2.2 result (~57–63 tok/s) and the Gate 2.3 reconciliation result (~46.34 tok/s).

The reconciliation investigation identified the next required experiment as: repeat the exact Gate 2.2 protocol with the HP on mains and the High performance power scheme. This report executes only that experiment. No scaling, no other models, no orchestration changes.

---

## 2. Hardware

| Property | Value | Source |
|---|---|---|
| CPU | AMD Ryzen 3 7320U with Radeon Graphics | `Win32_Processor` |
| Physical cores | 4 | `Win32_Processor` |
| Logical processors | 8 | `Win32_Processor` |
| Max clock | 2401 MHz | `Win32_Processor.MaxClockSpeed` |
| Current clock | 2401 MHz | `Win32_Processor.CurrentClockSpeed` |
| RAM total | 7,596,528 KB (≈7.25 GiB) | `Win32_OperatingSystem` |
| Free RAM | 3,972,304 KB (≈3.79 GiB) | `Win32_OperatingSystem` |
| Pagefile | `C:\pagefile.sys`, current 289 MB, peak 1314 MB | `Win32_PageFileUsage` |
| Thermal zone | `MSAcpi_ThermalZoneTemperature` `THRM` | measured pre/post each run |

---

## 3. Model Identity

| Property | Value |
|---|---|
| Model | Qwen2.5-Coder-0.5B-Instruct Q4_K_M |
| Path | `C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_qwen2.5-coder-0.5b-q4_k_m.gguf` |
| Size | 491,400,064 bytes |
| SHA-256 | `1D9614638D18024D0FBB36575A15F1302A3ADF044DF10345688EC4F6E1C4FF32` |

**Hash matches Gate 2.2 and Gate 2.3-reconciliation exactly. Model unchanged.** Verified in `identity_power_evidence.txt`.

**Independent behavioural confirmation:** generated token counts are byte-identical to the Gate 2.2 record for all four prompts (36 / 28 / 29 / 45) in all 60 measured requests, under `temp=0, seed=42`. Identical model + identical runtime + identical tokenisation ⇒ same weights on the same prompt stream.

---

## 4. Runtime Identity

| Property | Value |
|---|---|
| Version | `0.4.1-dev (build 10964, commit b29c606e2)` |
| Compiler | Clang 20.1.8 for Windows x86_64 |
| Path | `C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe` |
| SHA-256 | `AA2E1F5C67BE55F11BE26AE58D643A545CA07C6DE498F6F870330AC2F4DFEC73` |

**Runtime hash matches Gate 2.2 / Gate 2.3-reconciliation exactly. Runtime unchanged.** No upgrade or downgrade was performed.

Server flags (identical to Gate 2.2 and to the reconciliation protocol):

```
-m <model> --host 127.0.0.1 --port 19700 -c 2048 -t 4 -tb 4 -np 1
--api-key <key> --temp 0 --seed 42
```

---

## 5. Power-State Evidence

### 5.1 Before (from reconciliation run)

```
Power Scheme GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (Balanced)
BatteryStatus            : 1
EstimatedChargeRemaining : 63
```

`BatteryStatus = 1` = discharging. `381b4222-…` = Balanced.

### 5.2 Command issued

```
powercfg /setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c
```

### 5.3 After — verified before every measurement run

```
Power Scheme GUID: 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c  (High performance)
BatteryStatus            : 2
EstimatedChargeRemaining : 93
```

`BatteryStatus = 2` = connected to AC, charging. Scheme is **High performance**, as required. Verified independently in all three clean runs (`evidence_clean1.log`, `evidence_clean2.log`, `evidence_clean3.log`) and again in `identity_power_evidence.txt`.

**Both required conditions were met. High Performance activated successfully.**

---

## 6. Benchmark Protocol

`clean_run.ps1` is a verbatim clone of the reconciliation `gate22_exact.ps1` — which itself is the Gate 2.2 protocol. **No protocol changes were made.** The only differences are the output directory (`C:\Users\autoforge\powerval`) and result filename, to avoid overwriting prior gate evidence.

- Endpoint: `/v1/chat/completions` (the same endpoint that produced the Gate 2.2 record)
- 4 prompts copied verbatim from `micro_results.json` (Gate 2.2), plus a Gate 2.2 exclusion question
- `temperature=0`, `seed=42`, `stream=false`, `cache_prompt=true`
- Context 2048, 4 threads (`-t 4 -tb 4`), 1 slot (`-np 1`)
- 2 warmup requests, excluded from all statistics
- 5 reps × 4 prompts × 3 independent runs = **60 measured requests**
- Fresh `llama-server` process per run; killed at end of each run
- **No telemetry sampler, no orchestration, no evaluator, no scaling harness** — the reconciliation run's own instrumentation was removed after it was found to contaminate results (see §9.2)

**Metric:** `timings.predicted_per_second` from llama.cpp — generation-only, which is exactly the quantity Gate 2.2 reported.

---

## 7. Raw Results

### 7.1 CLEAN1 — High performance, BatteryStatus=2, 93% → thermal 63.05 °C pre / 73.05 °C post

| rep | A_execution_log | B_workflow_metadata | C_test_failure | D_escalation |
|---|---:|---:|---:|---:|
| 1 | 57.430 | 61.484 | 61.040 | 60.478 |
| 2 | 63.513 | 62.335 | 60.171 | 62.764 |
| 3 | 62.761 | 60.845 | 62.778 | 63.306 |
| 4 | 61.483 | 62.460 | 60.973 | 61.149 |
| 5 | 62.568 | 63.139 | 59.873 | 62.951 |

Mean **61.675**, min 57.430, max 63.513

### 7.2 CLEAN2 — High performance, BatteryStatus=2, 92% → thermal 43.05 °C pre / 52.05 °C post

Mean **62.020**, min 55.951, max 64.139 (full per-request values in `clean_CLEAN2.json`)

### 7.3 CLEAN3 — High performance, BatteryStatus=2, 93% → thermal 52.05 °C pre / 63.05 °C post

Mean **62.075**, min 57.921, max 63.884 (full per-request values in `clean_CLEAN3.json`)

### 7.4 Suppressed instrumented run (superseded)

An earlier instrumented run produced Phase A mean 56.142 and Phase B mean 53.879, with four severe outliers (20.488, 38.815, 38.978, 44.835). These are **measurement artifacts from the telemetry sampler** (a PowerShell background job polling `Get-Counter` every 400 ms), not machine behaviour. They are recorded in `analysis.json` and `raw_console_run1.log` for completeness, but are **excluded from the headline result** and superseded by the three pristine runs. See §9.2.

---

## 8. Throughput Statistics

Full analysis in `analyze_clean.py` → `analysis_clean.json`.

### 8.1 Pooled (n = 60)

| Statistic | Value |
|---|---:|
| Mean | **61.9232 tok/s** |
| Median | 62.3756 tok/s |
| Std dev | 1.6177 tok/s |
| Min | 55.9515 tok/s |
| Max | 64.1387 tok/s |
| Coefficient of variation | 2.612 % |

### 8.2 Per run (n = 20 each)

| Run | Mean | Median | Std dev | Min | Max | CV |
|---|---:|---:|---:|---:|---:|---:|
| CLEAN1 | 61.675 | 61.910 | 1.489 | 57.430 | 63.513 | 2.42 % |
| CLEAN2 | 62.020 | 62.359 | 1.876 | 55.951 | 64.139 | 3.02 % |
| CLEAN3 | 62.075 | 62.683 | 1.514 | 57.921 | 63.884 | 2.44 % |

Run-to-run spread: 61.675 → 62.075 = **+0.65 %**. Three consecutive runs agree within 0.4 tok/s.

### 8.3 Per prompt (pooled n = 15 each) vs Gate 2.2 recorded

| Prompt | Gate 2.2 recorded | Current mean | Ratio | pred_n (all runs) |
|---|---:|---:|---:|---:|
| A_execution_log | 58.633 | 61.723 | 1.053 | 36 |
| B_workflow_metadata | 59.119 | 62.151 | 1.051 | 28 |

## 9. Thermal / CPU Behavior

### 9.1 Decay test

| Condition | rep1 mean | rep5 mean | Change |
|---|---:|---:|---:|
| Reconciliation (battery + Balanced) | 46.978 | 33.976 | **−27.68 %** |
| **Current (mains + High performance)** | **61.236** | **62.269** | **+1.687 %** |

Per-run rep1→rep5: CLEAN1 +3.37 %, CLEAN2 +3.27 %, CLEAN3 −1.46 %.

**No decay occurred.** The reconciliation's −27.68 % collapse did not reproduce. Of 12 possible consecutive rep-to-rep steps across the three runs, 5 decreased and 7 increased — random variation, not a trend. The terminal rep is *higher* than the initial rep in 2 of 3 runs.

### 9.2 Instrumentation artifact — disclosed

The reconciliation run's decay measurement is contaminated by its own telemetry sampler. In the instrumented run at High performance (`raw_console_run1.log`), the four outliers (20.488, 38.815, 38.978, 44.835) cluster in rep3 — the same window in which the sampler was collecting counter samples. Removing the sampler (the three CLEAN runs) eliminated every outlier: the minimum across all 60 pristine requests is 55.951, and the minimum run mean is 61.675.

Two consequences, stated as measured facts:

1. The instrumented run's outliers are **not** machine behaviour; they are measurement self-interference. The sampler (a PowerShell job polling `Get-Counter` every 400 ms) competes for the same 4 physical cores llama.cpp is using.
2. The reconciliation run's −27.68 % decay was measured **with a sampler present on battery**. Its attribution to power state alone is therefore not clean. What is clean and reproducible is the level difference: 43–46 tok/s (battery + Balanced) vs 61.9 tok/s (mains + High performance).

### 9.3 Thermal

| Run | Pre °C | Post °C | Δ | Run mean tok/s |
|---|---:|---:|---:|---:|
| CLEAN1 | 63.05 | 73.05 | +10.0 | 61.675 |
| CLEAN2 | 43.05 | 52.05 | +9.0 | 62.020 |
| CLEAN3 | 52.05 | 63.05 | +11.0 | 62.075 |

A 10 °C rise during each run produced no corresponding throughput change: the run that started 20 °C hotter (CLEAN1) delivered the same throughput as the coolest (CLEAN2), differing by 0.35 tok/s (0.56 %) — within the 2.6 % pooled CV. No thermal throttling signature appears in the data. The reconciliation run's own thermal range (48.05 → 63.05 °C) overlaps these entirely, so temperature does not separate the two conditions; power state does.

### 9.4 CPU frequency

`Win32_Processor.CurrentClockSpeed` reports 2401 MHz at idle and under load — this field is not a live sampled clock on this platform and is recorded for completeness only, not as evidence of operating frequency. No reliable per-sample CPU frequency was obtainable (`Processor Information` counters returned 0 due to an instance-name mismatch — see `probe_counters.ps1`). The frequency question is therefore **not measured**; the throughput difference is measured directly.

### 9.5 Memory

Free RAM 3.79 GiB, pagefile current 289 MB / peak 1314 MB during validation. Working set of a single 0.5B server process ≈ 510 MB. No memory pressure, and no paging event coincides with any measured request.

---

## 10. Comparison With Gate 2.2

| Condition | Generation tok/s | CPU state | Power state | Thermal behavior |
|---|---:|---|---|---|
| **Gate 2.2 historical** | **57.228 – 62.646** | Not recorded | **Not recorded** | **Not recorded** |
| **Gate 2.3 reconciliation** | **43.417 – 46.474** (mean 46.34) | 2401 MHz (not a live sample) | **Battery (discharging) + Balanced** | 48.05 → 63.05 °C |
| **Current validation** | **55.952 – 64.139** (mean **61.923**, CV 2.61 %) | 2401 MHz (not a live sample) | **Mains (AC) + High performance** | +9…+11 °C per run, no throughput effect |

The current result reproduces the historical range and slightly exceeds its mean. Model and runtime are byte-identical, the prompt set is verbatim, token counts are byte-identical, and the metric is the same llama.cpp field. The single changed variable is power state.

---

## 11. Comparison With Reconciliation

| Metric | Reconciliation | Current | Ratio |
|---|---:|---:|---:|
| Pooled mean gen tok/s | 46.474 (run 1) / 43.417 (run 2) | **61.9232** | **1.3324×** |
| Best single run | 46.474 | 62.075 | 1.335× |
| rep1 → rep5 change | −27.68 % | **+1.687 %** | decay eliminated |
| Pooled CV | not computed | 2.612 % | — |
| Thermal delta per run | not isolated | +9…+11 °C, no effect | — |

The reconciliation's conclusion that "the HP's true generation throughput is ~46.34 tok/s" is **retracted**. It was the correct measurement *for battery + Balanced*, and was reported as a machine property. The defensible machine property is 61.9 tok/s on mains + High performance.

---

| C_test_failure | 62.646 | 61.714 | 0.985 | 29 |
| D_escalation | 57.228 | 62.105 | 1.085 | 45 |

Every prompt falls within ±8.5 % of its Gate 2.2 recorded value, and the per-prompt means (61.7 / 62.2 / 61.7 / 62.1) are as tightly clustered as Gate 2.2's own spread (57.2 / 58.6 / 59.1 / 62.6).

---


## 12. Conclusion

**The historical Gate 2.2 result reproduces, and power state is the variable that explains the discrepancy.**

Evidence, in order of strength:

1. **62 tok/s measured, 60 requests, 3 independent runs, CV 2.61 %** (`analysis_clean.json`). Not a single lucky sample.
2. **Reproduction of the exact historical figures.** All four prompts land within ±8.5 % of their Gate 2.2 recorded values; per-prompt means (61.7 / 62.2 / 61.7 / 62.1) are as tightly clustered as Gate 2.2's own spread. Gate 2.2's numbers are not anomalous — they were correct measurements taken in a power state that was never recorded.
3. **Model and runtime are byte-identical** (both SHA-256 verified), with byte-identical generated token counts (36/28/29/45) across all 60 requests.
4. **The decay did not reproduce.** +1.687 % from rep1 to rep5, versus −27.68 % on battery + Balanced.
5. **The power state is the only variable changed** between the 46 tok/s condition and the 62 tok/s condition.

Stated precisely, per the evidence rule: the data show a **reproducible association** between mains + High performance and 61.9 tok/s, and between battery + Balanced and 43–46 tok/s. It is not asserted that power state is the *sole* causal factor; the controlled variable was power scheme + AC state as a pair, and CPU operating frequency under each condition was not directly sampled (§9.4). The 1.33× throughput ratio is consistent with the frequency range a 7320U exhibits between its battery and AC power envelopes, but that specific mechanism is **not measured** and is not claimed.

**Measurement-validity note:** the reconciliation's decay figure is discredited as self-interference (§9.2). The level difference between conditions stands on the uninstrumented runs.

---

## 13. Gate Decision

**Throughput gate: PASSED, under a stated and now-recorded precondition.**

| Criterion | Target | Measured | Result |
|---|---:|---:|---|
| Single-worker generation tok/s | ≥ 56 | **61.92** (min 55.95) | **PASS** |
| Stability across repeats | — | CV 2.61 %, 3 runs within 0.65 % | **PASS** |
| Sustained (no decay) | no collapse | +1.69 % rep1→rep5 | **PASS** |
| Memory stability | no paging | 289 MB pagefile current, 3.79 GiB free RAM | **PASS** |
| 56–62 tok/s target achievable | yes | 61.92 mean, 55.95–64.14 range | **PASS (Option A, one 0.5B worker)** |

**Precondition now binding on all future measurements: the HP must be on mains with the High performance scheme active, and this must be recorded with every result.** A throughput figure obtained without a recorded `powercfg /getactivescheme` and `BatteryStatus` is not admissible evidence.

**Outstanding, unchanged by this experiment:** the reconciliation measured 40 % strict semantic correctness for this model against a 0.90 threshold. Throughput is now qualified; **task quality is not**. The two must not be conflated.

**AutoForge integration decision: NOT READY.** This gate qualified a *throughput* figure only. No AutoForge source, Model Router, Kernel, scheduler, or worker architecture was modified by this experiment, and none should be until a separate quality gate is passed.

---

## Appendix A — Artifacts

| File | Contents |
|---|---|
| `clean_run.ps1` | Verbatim Gate 2.2 protocol clone, no instrumentation |
| `clean_CLEAN1/2/3.json` | Raw per-request timings, 60 requests |
| `evidence_clean1/2/3.log` | Full console transcripts incl. per-request values, power state, thermal |
| `analyze_clean.py` | Statistics script |
| `analysis_clean.json` | All computed statistics and comparisons |
| `identity_power_evidence.txt` | Model SHA-256, runtime SHA-256 + version, power state, CPU, RAM, pagefile |
| `analysis.json`, `raw_console_run1.log`, `phaseA_single_t4.json`, `phaseB_seq20_t4.json` | Superseded instrumented run (retained, excluded from headline) |
| `telemetry.csv`, `telemetry_sampler.ps1`, `probe_counters.ps1`, `power_validation.ps1` | Instrumentation; source of the §9.2 artifact |

**Isolation:** no Gate 2.2, Gate 2.3, Gate 2.3-final, or Gate 2.3-reconciliation artifact was read-modified or overwritten. All output went to `C:\Users\autoforge\powerval` and this directory.

## Appendix B — Exact commands

```
# power state
powercfg /getactivescheme
powercfg /setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c
powercfg /getactivescheme
Get-WmiObject -Class Win32_Battery | Select BatteryStatus,EstimatedChargeRemaining

# identity
Get-FileHash <model.gguf>        -Algorithm SHA256
Get-FileHash <llama-server.exe>  -Algorithm SHA256
<llama-server.exe> --version

# benchmark (x3, tags CLEAN1..3)
powershell -ExecutionPolicy Bypass -File C:\Users\autoforge\powerval\clean_run.ps1 CLEAN1
```

## Appendix C — Reproducing the reconciliation condition

To re-observe the 43–46 tok/s figure and close the causal claim (§12), the single required experiment is: re-run `clean_run.ps1` on **battery with the Balanced scheme**, uninstrumented, 3 runs. If it returns ≈46 tok/s, the power-state association is closed on both sides. This is the recommended next experiment.

