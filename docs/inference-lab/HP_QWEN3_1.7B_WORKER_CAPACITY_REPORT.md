# HP QWEN3-1.7B WORKER CAPACITY REPORT

**Gate:** HP FINAL WORKER TOPOLOGY GATE — Qwen3-1.7B worker capacity, concurrency and meaningful scaling
**Node:** HP (worker-only node, `192.168.1.104`, hostname `WINDOWS`)
**Date:** 2026-09-27
**Model:** Qwen3-1.7B Q4_K_M (already-qualified artefact, hash-verified — see §4)
**Scope:** Inference laboratory only. No production AutoForge component was modified.

---

## 1. Executive Summary

The HP can run **5** concurrent Qwen3-1.7B workers without a crash, a hang or a
timeout, but running 5 is **not safe** (commit 96.4 %, 1.78 GB of pagefile,
53,575 pages/s) and is **not useful** (aggregate throughput is *lower* than at
1 worker).

The useful ceiling is **2 workers**. This is the first HP result that is *not*
simply "more workers is worse": a paired, interleaved A/B experiment (repeated
twice, **10 of 10 paired alternations**) shows a second worker adds a small but
statistically unambiguous **+5.1 % aggregate throughput** (24.43 → 25.68 tok/s,
paired sd 0.169 tok/s). A **third** worker adds nothing: paired A/B gives
**−1.1 %** and worker 3 wins only **1 of 5** pairings (25.60 → 25.32 tok/s).

The decisive structural finding is that the HP is **throughput-saturated at one
worker**. Per-worker throughput at every level equals `baseline / N` almost
exactly (time-share ratio 0.99–1.02 at N = 1…5), i.e. the workers divide one
fixed decode budget rather than each adding capacity. No threads-per-worker
configuration in the tested space exceeds **~26 tok/s** aggregate, so the machine's
entire Qwen3-1.7B decode capacity is ~26 tok/s and one canonical worker already
captures ~93 % of it.

Because memory is the second-order constraint, the useful count and the safe
count coincide at **2**: worker 3 drops available RAM to 238 MB and commit to
78.4 %, which is not enough headroom for normal Windows operation on this host.

**Recommendation: HP runs `2 × Qwen3-1.7B` as a worker-only node.**

### Summary Table

| Metric                             | Result |
| ---------------------------------- | ------ |
| Single-worker tok/s                | **24.29** (llama.cpp decode; 5 rounds, CV 0.5 %; 23.18–24.43 across all 7 single-worker blocks) |
| Maximum tested workers             | **5** (L6 not attempted — §6 continuation criteria failed) |
| Maximum technically stable         | **5** |
| Maximum safe                       | **2** |
| Maximum useful                     | **2** |

---

## 2. HP Hardware Identity

| Property | Value | Source |
|---|---|---|
| Computer name | `WINDOWS` | `Win32_OperatingSystem` |
| OS | Microsoft Windows 11 Home Single Language, 10.0.26200, build 26200, 64-bit | `Win32_OperatingSystem` |
| Last boot | 2026-09-25 05:20:13 — **unchanged across this entire gate** | `Win32_OperatingSystem` |
| CPU | AMD Ryzen 3 7320U with Radeon Graphics | `Win32_Processor` |
| Physical / logical cores | 4 / 8 | `Win32_Processor` |
| Max / current clock | 2401 MHz / 2401 MHz | `Win32_Processor` |
| Total physical RAM | 7,596,528 KB = **7.245 GiB** | `Win32_OperatingSystem` |
| RAM at Gate A start | 3,366,920 KB free; 3,275 MB available | `Win32_OperatingSystem` |
| Pagefile | `C:\pagefile.sys`, base 4,352 MB, 301 MB used, 1,314 MB peak (pre-gate) | `Win32_PageFileUsage` |
| Commit limit | 11,770.5 MB; 52.6 % in use at Gate A → `LOW` pressure | `Win32_OperatingSystem` |
| Power | **High performance**, on **mains**, battery 96 % — matches the Gate 2.3 precondition | `powercfg`, `Win32_Battery` |
| Antivirus | Windows Defender running (268 MB); McAfee registered | `SecurityCenter2` |
| Pre-existing inference | 0 `llama-server` processes. One pre-existing `ollama.exe` (PID 16556, 38.5 MB, port 11434) owned by a *different* user (`C:\Users\tapas\...`); left untouched — it was also present during Gate 1 qualification | `Get-Process`, `Get-NetTCPConnection` |

The host identity matches HP Gate 1 (`docs/inference-lab/AUXILIARY_WORKER_HP_QUALIFICATION_REPORT.md` §identity) exactly on every hardware field.

## 3. Runtime Identity

| Property | Value |
|---|---|
| Server executable | `C:\Users\autoforge\AppData\Local\Temp\autoforge_gate2_llama_hp\bin\llama-server.exe` |
| SHA-256 of `llama-server.exe` | `AA2E1F5C67BE55F11BE26AE58D643A545CA07C6DE498F6F870330AC2F4DFEC73` — **matches Gate 1 exactly** |
| Version | `llama-server 0.4.1-dev (build 10964, commit b29c606e2)`, built with Clang 20.1.8 for Windows x86_64 |
| Build layout | `llama-server.exe` is a 9,216-byte shim over `llama-server-impl.dll` (8,904,192 B); GGML backends `ggml-cpu-*.dll` incl. `ggml-cpu-zen4.dll`; OpenMP via `libomp.dll` |
| Backend | CPU only (no CUDA/ROCm DLLs present) |
| No Ollama path used | Ollama is **not** installed for this user; all inference in this gate is llama.cpp |

**Server command (canonical, identical for every worker at every level):**

```
llama-server -m C:\Users\autoforge\hpgate1_models\qwen3-1.7b-q4_k_m.gguf \
              --host 127.0.0.1 --port <19701..19705> -c 2048 -t 4 -tb 4 -np 1 \
              --temp 0 --seed 42 --no-warmup --reasoning off
```

| Generation parameter | Value |
|---|---|
| Context | 2,048 (model declares 32,768) |
| Threads / batch threads | 4 / 4 |
| Parallel slots (`-np`) | 1 — one request at a time per worker, so extra workers are real OS processes, not slots |
| Temperature / seed | 0 / 42 (deterministic) |
| Warmup | off (`--no-warmup`) |
| Reasoning | **`--reasoning off`** (required for the canonical Qwen3 llama.cpp path) |
| Port | 19701 + (worker index − 1), bound to **127.0.0.1 only** |
| Reachability | SSH local-forward from the control host; no firewall rule, no new LAN exposure |

## 4. Model Identity and Hash

| Property | Value |
|---|---|
| Path | `C:\Users\autoforge\hpgate1_models\qwen3-1.7b-q4_k_m.gguf` |
| Size | 1,107,409,472 bytes |
| **SHA-256** | `B139949C5BD74937AD8ED8C8CF3D9FFB1E99C866C823204DC42C0D91FA181897` |
| Gate A verdict | `QWEN3_HASH_MATCHES_CERTIFIED=YES` — re-hashed on the HP at the start of this gate |
| Provenance | `unsloth/Qwen3-1.7B-GGUF`, Q4_K_M |
| Matches Gate 1 | **YES — exact** (same hash, same size as `AUXILIARY_WORKER_HP_QUALIFICATION_REPORT.md` §model) |

No substitute model was used. The retired Qwen2.5-Coder-0.5B (18.5 % correctness)
was **not** used anywhere in this gate. No authority model was installed on the HP.

**Independent confirmation of machine identity:** the single worker's settled
working set measured **1,990.2 MB**, which matches Gate 1's certified peak RSS of
**1,990.2 MB** to the decimal. Same machine, same runtime, same model.

| Recommended HP workers             | **2** |
| Aggregate tok/s at recommendation  | **25.68** (paired A/B, N=2; ladder block independently gave 24.32) |
| Per-worker tok/s at recommendation | **12.84** (25.68 / 2) |
| Scaling efficiency                 | **52.6 %** at N=2 (25.68 / (24.43 × 2)); 50.1 % using the L1 ladder baseline |
| Memory at recommendation           | **3,980.7 MB** worker working set; **899 MB** available under load; commit **69.7 %** of 11,770 MB |
| Pagefile at recommendation         | **438 MB** used (base 4,352 MB); peak 1,314 MB pre-gate |
| Errors                             | **0** across every run in this gate (ladder, A/B, burst, isolation, stability) |

---

## 5. Single-Worker Baseline (`SINGLE_WORKER_BASELINE`)

Exactly one worker, no other inference process, canonical configuration, warm
repetitions. Throughput is llama.cpp **server-side decode** throughput
(`timings.predicted_per_second`), immune to the SSH-forward hop used to reach the
loopback-bound server.

| Block | Rounds | Mean | Median | Min | Max | StDev | CV |
|---|---:|---:|---:|---:|---:|---:|---:|
| Gate B block 1 | 5 | 23.18 | 24.36 | 19.04 | 24.60 | 2.37 | 10.2 % |
| Gate B block 2 | 5 | 23.59 | 24.04 | 21.62 | 24.25 | 1.11 | 4.7 % |
| **Gate C ladder L1** | **5** | **24.29** | **24.27** | **24.18** | **24.47** | **0.12** | **0.5 %** |
| Head-to-head A1×4 | 6 | 24.09 | 24.15 | 23.67 | 24.26 | 0.22 | 0.9 % |
| Stability STAB1 | 5×2 | 24.28 | — | 23.99 | 24.48 | — | 0.6 % |
| Interleaved A/B arm A | 3×5 | 24.43 | — | 24.06 | 24.73 | — | 1.1 % |

**`SINGLE_WORKER_BASELINE` = 24.29 tok/s** — the reference for every scaling
efficiency in §6. Across all single-worker repetitions the range is
**23.18 – 24.43 tok/s**; the two lower blocks each contain one transient dip
(19.04, 21.62) that did not reproduce once the host settled.

| Baseline property | Value |
|---|---|
| Generated tokens per request | 111 (deterministic; 160 cap not reached) |
| Client wall / server compute | 4.76 s / 4.56 s mean |
| Working set / private | 1,990.2 MB / 1,035.4 MB |
| Available RAM under load | 1,663 MB |
| Commit | 60.9 % of 11,770 MB |
| Pagefile | 283 MB used (base 4,352 MB) |
| CPU (`\Processor(_Total)\% Processor Time`) | **43.8 %** mean while generating |
| Errors / crashes / hangs / timeouts | **0 / 0 / 0 / 0** |

**Note on the 26.50 tok/s figure.** Gate 1 certified 26.50 tok/s for this model
on this host; this gate measures 24.29 tok/s. Identity evidence is exact (§4), so
the difference is measurement path, not a different machine or model: Gate 1's
figure came from a 27-item suite of short mixed-length generations, whereas this
gate uses one fixed 111-token generation per request. Both numbers are reported;
this gate does not claim they are interchangeable.

## 6. Concurrent Worker Ladder

Every level launched **N** simultaneously alive `llama-server` processes, one per
loopback port, and drove **all N concurrently** with independent requests.
Proven overlap per round is in §12.

| Workers | Per-worker tok/s | Aggregate tok/s | Scaling efficiency | Latency | RAM/Working Set | Commit/Pagefile | CPU | Errors | Stability |
| ------: | ---------------: | --------------: | -----------------: | ------: | --------------: | --------------: | --: | -----: | --------- |
| 1 | 24.29 | 24.29 | 100.0 % | 4.76 s | 1,990 MB / 1,663 MB avail | 60.9 % / 283 MB | 43.8 % | 0 | stable |
| 2 | 12.16 | 24.32 | 50.1 % | 9.30 s (1.95×) | 3,981 MB / 899 MB avail | 69.7 % / 438 MB | 96.9 % | 0 | stable |
| 3 | 8.29 | 24.87 | 34.1 % | 13.53 s (2.84×) | 5,970 MB / 238 MB avail | 78.4 % / 447 MB | 96.9 % | 0 | stable, memory-tight |
| 4 | 6.09 | 24.36 | 25.1 % | 18.33 s (3.85×) | 7,869 MB / 95 MB avail | 87.5 % / 576 MB | 98.6 % | 0 | stable, memory-critical |
| 5 | 4.81 | 24.04 | 19.8 % | 23.19 s (4.87×) | 7,248 MB / 64 MB avail | 96.4 % / 1,776 MB | 96.9 % | 0 | completes, heavy paging |

*(Per-worker = mean over the N workers' individual server-side decode rates.
Latency = mean client wall time per request. "avail" = minimum
`\Memory\Available MBytes` under load. Pagefile = maximum used under load.
5 rounds per level, 111 generated tokens per request.)*

**Why level 6 was not attempted.** The gate permits continuing past 5 only if the
machine "remains clearly stable, memory remains safe, no pathological paging
occurs". At N=5: commit **96.4 %**, pagefile **1,776 MB**, **53,575 pages/s**,
available RAM **64 MB**, and one worker's model load slowing from 2.05 s to
**4.09 s**. That is pathological paging with failed headroom, so driving to 6
would have been an unsafe state change made only to find a maximum. **Level 5 is
the maximum tested.**

## 7. Throughput Scaling

**Regime at each level: saturation from N=2 onward.**

| Transition | Regime | Evidence |
|---|---|---|
| 1 → 2 | **Sublinear**, collapsing immediately | 24.29 → 24.32 (+0.03 tok/s) while CPU doubles 43.8 % → 96.9 % |
| 2 → 3 | **Saturation** | 24.32 → 24.87 (+0.55 tok/s, +2.3 %); per-worker 12.16 → 8.29 |
| 3 → 4 | **Saturation** | 24.87 → 24.36 (**−0.51** tok/s) |
| 4 → 5 | **Collapse of value** | 24.36 → 24.04 (**−0.32** tok/s) while memory pressure exploded |

The decisive structural test is the **time-share ratio** — per-worker throughput
divided by `baseline / N`. A ratio of 1.000 means each worker gets exactly its

## 8. Marginal Worker Value

The naive ladder marginals are contaminated by between-block drift (L2 measured
24.32 while a dedicated 2-worker block later measured 25.08). Because the whole
recommendation turns on a single-digit percentage, a **paired, interleaved A/B**
was run: arms are alternated repeatedly so any slow drift in machine state is
shared equally. Two independent 1-vs-2 runs were executed.

**Worker 2 (N=1 vs N=2), canonical −t 4, 3 rounds/arm, 5 alternations each:**

| Run | Alt | N=1 | N=2 | Paired Δ |
|---|---:|---:|---:|---:|
| 1 | 1 | 24.29 | 25.77 | +1.48 |
| 1 | 2 | 24.58 | 25.53 | +0.95 |
| 1 | 3 | 23.21 | 25.73 | +2.52 |
| 1 | 4 | 24.31 | 25.75 | +1.44 |
| 1 | 5 | 24.15 | 25.70 | +1.55 |
| 2 (replication) | 1 | 24.73 | 25.88 | +1.15 |
| 2 | 2 | 24.69 | 25.91 | +1.22 |
| 2 | 3 | 24.21 | 25.30 | +1.09 |
| 2 | 4 | 24.06 | 25.59 | +1.53 |
| 2 | 5 | 24.45 | 25.70 | +1.25 |

| Statistic | Value |
|---|---|
| Mean N=1 / N=2 (run 2) | 24.43 / **25.68** tok/s |
| Mean paired gain | **+1.25 tok/s (+5.11 %)** |
| StDev of paired differences | 0.169 tok/s → gain ≈ 7.4 σ |
| **Paired wins for worker 2** | **10 of 10** (5/5 in each independent run) |
| Errors | 0 in every arm |

**Worker 3 (N=2 vs N=3), canonical −t 4, 5 alternations:**

| Alt | 1 | 2 | 3 | 4 | 5 | Mean |
|---|---:|---:|---:|---:|---:|---:|
| N=2 | 25.07 | 25.82 | 25.67 | 25.72 | 25.74 | **25.60** |
| N=3 | 25.32 | 25.30 | 25.46 | 25.20 | 25.30 | 25.32 |
| Paired Δ | +0.25 | −0.52 | −0.21 | −0.52 | −0.44 | **−0.29 (−1.12 %)** |

| Statistic | Value |
|---|---|
| **Paired wins for worker 3** | **1 of 5** |
| Verdict | worker 3 adds **no** useful capacity and is marginally negative |

| Worker | Marginal aggregate tok/s | Verdict |
|---|---|---|
| 1 | +24.29 | the entire budget |
| 2 | **+1.25 (+5.11 %), 10/10 paired wins** | **useful** |
| 3 | **−0.29 (−1.12 %), 1/5 paired wins** | **not useful** |
| 4 | −0.51 (ladder) | not useful, memory-critical |
| 5 | −0.32 (ladder) | not useful, pathological paging |

## 9. Memory Behaviour

| N | Worker WS (MB) | Worker private (MB) | Available RAM min under load (MB) | Commit max | Pagefile max (MB) | Pages/s max | Slowest model load (s) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1,990.2 | 1,035.4 | 1,663 | 60.9 % | 283 | 463 | 2.11 |
| 2 | 3,980.7 | 2,071.1 | 899 | 69.7 % | 438 | 9,774 | 2.10 |
| 3 | 5,970.3 | 3,106.7 | 238 | 78.4 % | 447 | 13,617 | 2.10 |
| 4 | 7,869.1 | 4,142.5 | **95** | 87.5 % | 576 | 1,521 | 2.56 |
| 5 | 7,248.4 | 5,178.1 | **64** | **96.4 %** | **1,776** | **53,575** | **4.09** |

* Working set grows ~1,990 MB per worker; private commit ~1,035 MB per worker.
  The gap is the shared, file-backed, mmapped GGUF, so physical pressure grows
  more slowly than the working-set sum — N=2 still leaves 899 MB available
  despite a 3,981 MB working-set sum.
* The pagefile base is only **4,352 MB**. At N=5 the pagefile reached
  **1,776 MB** and commit **96.4 %** — very little absorbing capacity remains
  before the 11,770 MB commit limit.
* Paging is negligible at N=1–2 (283–438 MB of a 4,352 MB base) and becomes
  pathological at N=5.
* **Memory, not CPU, is what makes high worker counts unsafe.** CPU saturates at
  N=2 (96.9 %) and stays flat; commit and pagefile keep degrading through N=5.
* Resident process count must not be confused with useful capacity: all 5
  processes were resident and serving at N=5, yet aggregate throughput was
  *lower* than at N=1.

## 10. CPU Behaviour

| N | CPU % (total, 8 logical) under load | Interpretation |
|---:|---:|---|
| 1 | 43.8 % | 4 threads on 4 physical cores ≈ 88 % of physical compute already busy |
| 2 | 96.9 % | machine saturated |
| 3 | 96.9 % | saturated |
| 4 | 98.6 % | saturated |
| 5 | 96.9 % | saturated |

**This is the key structural finding.** One worker already drives the CPU to
~44 % of 8 logical processors — close to 100 % of the 4 *physical* cores. Going
to 2 workers roughly doubles total CPU consumption (43.8 % → 96.9 %) while
aggregate throughput rises only ~5 %. The second worker therefore does not unlock
unused compute; it converts idle-but-unusable capacity into contention.

The binding resource is not raw CPU percentage. A one-worker configuration
leaves >50 % of the reported CPU figure idle, yet no worker count extracts more
than ~26 tok/s, and per-worker throughput tracks `baseline/N` exactly. This is
consistent with a single shared serial decode path (the memory-bandwidth-bound
regime typical of CPU llama.cpp decode) — **but memory bandwidth was not directly
instrumented, so that is offered as the reading consistent with the data, not as
a measured mechanism.**

## 11. Latency Behaviour

| N | 1 | 2 | 3 | 4 | 5 |
|---|---:|---:|---:|---:|---:|
| Mean client wall (s) | 4.76 | 9.30 | 13.53 | 18.33 | 23.19 |
| vs baseline | 1.00× | 1.95× | 2.84× | 3.85× | 4.87× |

Latency grows strictly linearly with worker count — each additional worker
roughly doubles the wait for any individual request. An **uncontended** request
at N=2 is served at ~12.8 tok/s instead of 24.3 tok/s.

### 11.1 Concurrent burst / queueing behaviour

Each server runs `-np 1`, so one worker genuinely serialises a burst. A burst of
K simultaneous requests was submitted to pools of N workers:

| Pool | Burst | Mean completion (s) | Max completion (s) | Burst throughput (tok/s) | Burst drain (s) |
|---|---:|---:|---:|---:|---:|
| 1 | 2 | **7.28** | 9.54 | 23.29 | 9.5–10.1 |
| 2 | 2 | 8.80 | **8.80** | **25.22** | **8.80** |
| 1 | 3 | **9.56** | 14.11 | 23.59 | 14.1 |
| 3 | 3 | 13.29 | **13.37** | **24.90** | **13.37** |

The second worker buys a genuinely two-sided result:

* **Gains:** burst aggregate throughput +8.3 % (burst of 2) and +5.6 % (burst of
  3); **worst-case** completion improves 7.8 % and 5.3 %; the whole burst drains
  ~8 % sooner.
* **Cost:** **mean** completion time worsens by 21 % (burst of 2) and 39 %
  (burst of 3).

A second worker therefore **redistributes latency from the mean to the tail** —
a real if modest benefit, and the reason worker 2 is recommended, but a
latency-shape change rather than extra compute capacity.

## 12. Concurrency Verification

Workers were not merely loaded sequentially. Every request records absolute
start/end epochs, and each round's overlap ratio is `Σ(busy) / (span × N)` where
*span* is first-start to last-end. A ratio of 1.000 means all N workers were
generating simultaneously for the entire round.

| Level | L1 | L2 | L3 | L4 | L5 |
|---|---:|---:|---:|---:|---:|
| Overlap ratio (mean) | 1.000 | 1.000 | 0.990 | 1.000 | 1.000 |

Raw per-round timeline (L5, offsets from first request start, seconds):

```
r0  p19701[ 0.000->23.415] p19702[ 0.000->23.420] p19703[ 0.001->23.418] p19704[ 0.001->23.421] p19705[ 0.001->23.421]
r1  p19701[ 0.000->23.256] p19702[ 0.000->23.223] p19703[ 0.001->23.260] p19704[ 0.001->23.321] p19705[ 0.001->23.292]
r2  p19701[ 0.000->22.930] p19702[ 0.000->22.929] p19703[ 0.001->22.956] p19704[ 0.001->23.027] p19705[ 0.002->22.985]
r3  p19701[ 0.000->22.927] p19702[ 0.000->22.927] p19703[ 0.001->22.925] p19704[ 0.001->22.964] p19705[ 0.001->22.969]
r4  p19701[ 0.000->23.184] p19702[ 0.000->23.312] p19703[ 0.001->23.377] p19704[ 0.001->23.405] p19705[ 0.001->23.393]
```

All five workers start within **2 ms** of each other and remain in flight for
the full ~23 s. Aggregate throughput is therefore a true simultaneous-generation
measurement, not the sum of five sequential runs.

## 13. Worker Isolation

Run at a 2-worker topology (the multi-worker topology at which isolation is
meaningful; at the 1-worker recommendation it is trivially satisfied).

| Step | Action | Result |
|---|---|---|
| 1 | Baseline | 19701 = 25.76 tok/s, 19702 = 25.15 tok/s, both HTTP 200 |
| 2 | **Kill** worker on 19702 (PID 13936) | 19702 dead (`RemoteDisconnected`); **19701 unaffected, 25.76 tok/s** |
| 3 | **Restart** pool | 19701 = 24.14, 19702 = 24.44 — both healthy again |
| 4 | **Kill the busiest** worker (19701, 25.15 tok/s, PID 6864) | **19702 unaffected, 23.95 tok/s** |

**PASS.** Killing any single worker — including the busiest — leaves every other
worker fully operational. Restarting a worker restores a healthy pool. No worker
corrupted another worker's responses, and no shared state was disturbed.


| N | CPU % (total, 8 logical) under load | Interpretation |
|---:|---:|---|
| 1 | 43.8 % | 4 threads on 4 physical cores ≈ 88 % of physical compute already busy |
| 2 | 96.9 % | machine saturated |
| 3 | 96.9 % | saturated |
| 4 | 98.6 % | saturated |
| 5 | 96.9 % | saturated |

**This is the key structural finding.** One worker already drives the CPU to
~44 % of 8 logical processors — close to 100 % of the 4 *physical* cores. Going
to 2 workers roughly doubles total CPU consumption (43.8 % → 96.9 %) while
aggregate throughput rises only ~5 %. The second worker therefore does not unlock
unused compute; it converts idle-but-unusable capacity into contention.

The binding resource is not raw CPU percentage. A one-worker configuration
leaves >50 % of the reported CPU figure idle, yet no worker count extracts more
than ~26 tok/s, and per-worker throughput tracks `baseline/N` exactly. This is
consistent with a single shared serial decode path (the memory-bandwidth-bound
regime typical of CPU llama.cpp decode) — **but memory bandwidth was not directly
instrumented, so that is offered as the reading consistent with the data, not as
a measured mechanism.**

fair share of a fixed budget, i.e. **zero parallel speed-up**:

| N | 1 | 2 | 3 | 4 | 5 |
|---|---:|---:|---:|---:|---:|
| time-share ratio | 1.000 | 1.001 | 1.024 | 1.003 | 0.990 |

Every level is 0.99–1.02. The workers divide one budget rather than each
contributing independent capacity.

### 7.1 Thread-configuration control (why the ceiling is ~26 tok/s)

A fair objection to the ladder is that `-t 4 × N` oversubscribes 4 physical
cores. This control varies the threads-per-worker split:

| N | −t 2 | −t 4 (canonical) | −t 8 |
|---|---:|---:|---:|
| 1 | 16.76 | **24.09** | 23.39 |
| 2 | 25.89 | 24.32 | — |
| 3 | 26.14 | 24.87 | — |
| 4 | 25.95 | 24.36 | — |
| 5 | — | 24.04 | — |

**No configuration anywhere in the tested space exceeds ~26 tok/s.** The HP's
total Qwen3-1.7B decode capacity is ~26 tok/s, and a single canonical worker
already captures 24.29 / 26.1 ≈ **93 %** of everything this machine can produce.
This control is a diagnostic; it does not change the canonical configuration.

| Stability result                   | **PASS** — 5 reps × 2 workers: 25.08 / 25.15 / 24.71 / 25.36 / 25.33 tok/s, 0 errors, 24/24 semantic items correct |
| Final verdict                      | **PASS** |

## 14. Stability Test

Sustained repeated load with HP resource sampling across the whole sequence.

**At the recommended topology (N=2), 5 repetitions:**

| Rep | 1 | 2 | 3 | 4 | 5 |
|---|---:|---:|---:|---:|---:|
| Aggregate tok/s | 25.08 | 25.15 | 24.71 | 25.36 | 25.33 |

| Metric | Value |
|---|---|
| Repetitions | 5 (2 rounds each, 111 tokens/request) |
| Mean / min / max | 25.13 / 24.71 / 25.36 tok/s |
| Drift first→last | **+0.99 %** (25.08 → 25.33) |
| Spread as % of mean | 2.6 % |
| Errors / crashes / hangs / timeouts | **0 / 0 / 0 / 0** |
| Semantic sanity (concurrent) | **24/24 correct**, 0 empty, 0 malformed, 0 identity confusion |

**At N=1, 5 repetitions:** 24.22 / 24.12 / 24.30 / 24.41 / 24.37 tok/s
(mean 24.28, drift +0.62 %, 0 errors, 12/12 sanity correct).

No throughput, latency, memory or pagefile drift indicates degradation over the
tested duration. **This is a bounded repeated run, not a long-duration soak
certification**, and is not claimed as one.

## 15. Technical Maximum

**5 workers.**

All five levels (N=1…5) completed every round with **zero errors, zero crashes,
zero hangs, zero timeouts** and no system failure. At N=5 all five processes were
resident, listening and concurrently generating (§12).

This is a *technical* maximum only. It says the machine can run 5 workers without
breaking — it does not say 5 workers are safe or useful (§16, §17).

## 16. Safe Maximum

**2 workers.**

| N | Available RAM min | Commit | Pagefile | Safe for normal Windows operation? |
|---:|---:|---:|---:|---|
| 1 | 1,663 MB | 60.9 % | 283 MB | yes — ample |
| **2** | **899 MB** | **69.7 %** | **438 MB** | **yes — 899 MB headroom** |
| 3 | 238 MB | 78.4 % | 447 MB | no — 238 MB is not enough for desktop, Edge, Defender, OneDrive |
| 4 | 95 MB | 87.5 % | 576 MB | no — critical |
| 5 | 64 MB | 96.4 % | 1,776 MB | no — commit exhaustion risk, 53,575 pages/s |

At Gate A the host already had ~3,275 MB available *before* any worker started,
with the desktop, Edge, Defender (268 MB), OneDrive and PhoneExperienceHost
resident. Dropping to 238 MB available at N=3 leaves essentially no headroom for
normal Windows operation, and the 4,352 MB pagefile base cannot absorb a large
transient. **2 is the largest count that leaves sufficient memory and paging
headroom.**

## 17. Useful Maximum

**2 workers.**

* Worker 2: **+1.25 tok/s (+5.11 %)**, paired A/B, **10 of 10** paired wins across
  two independent runs, 7.4 σ. Plus better worst-case burst latency (−7.8 %).
* Worker 3: **−0.29 tok/s (−1.12 %)**, paired A/B, **1 of 5** wins. No capacity.
* Workers 4 and 5: negative marginals, and inside the memory-unsafe region.

Per the gate's definition — *"largest count where adding another worker still
provides meaningful additional aggregate inference capacity"* — worker 2 is the
last one that qualifies. Worker 3 does not.

**Honest qualifier.** The gain from worker 2 is single-digit, not a doubling. A
reader who weights mean latency above aggregate throughput could defensibly
choose N=1: the burst test shows N=1 gives a 21 % better *mean* completion time.
This gate weights aggregate useful throughput first (§19 rule 1) and worst-case
latency second, which is why it recommends 2. Both options are stable and safe.

## 18. Recommended HP Worker Count

### **`2 × Qwen3-1.7B` — worker-only node**

| Option | Aggregate throughput | Marginal value | Memory safety | Latency | Stability | Verdict |
|---|---|---|---|---|---|---|
| 1 worker | 24.43 tok/s | +24.29 (whole budget) | 1,663 MB avail, 60.9 % | best mean (7.28 s burst) | PASS | fallback |
| **2 workers** | **25.68 tok/s** | **+1.25 (+5.11 %), 10/10** | **899 MB avail, 69.7 %** | best tail (8.80 s burst max) | **PASS** | **RECOMMENDED** |
| 3 workers | 25.32 tok/s | **−0.29 (−1.12 %), 1/5** | 238 MB avail, 78.4 % | worst mean | PASS | rejected — no value, unsafe |
| 4–5 workers | ≤25 tok/s | negative | critical | worst | completes | rejected — unsafe |

## 19. Cross-Machine Context

| Node | Authority | Recommended workers | Basis |
|---|---|---:|---|
| **M6** | Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2 | **0** | Gate 3 established continuous auxiliaries are not justified on M6 |
| **M1** | Qwen2.5-Coder-3B | **2 × Qwen3-1.7B** | Certified M1 topology (3B + 2 auxiliaries; a 3rd gave no further gain) |
| **HP** | **none — worker-only node** | **2 × Qwen3-1.7B** | **This gate, measured on HP** |

**HP's count was measured, not transferred.** M1's "2" happens to coincide with
HP's "2", but they are different machines with different bottlenecks, and the
coincidence is not evidence of anything. HP is a 4-core/8-thread Ryzen 3 7320U
with 7.245 GiB; M1 is a different host. The HP result would have been 1 or 3 had
the measurements said so — and the first (naive) reading of HP's own ladder did
in fact say 1, until the paired A/B corrected it.

**No HP authority model was invented, installed or required.** The HP runs no 3B
and no 30B; it is purely a worker node.

## 20. Final Gate Verdict

**PASS**

Every identity gate passed: correct host, correct runtime hash, correct model
hash. Every level up to 5 ran with zero errors. Concurrency was proven by
timestamp overlap (0.99–1.00). Isolation passed. Stability passed at both the
recommended topology and the 1-worker fallback. The marginal-worker question —
the reason this gate exists — was answered with a paired, replicated A/B rather
than a single noisy block, and it is the only reason the answer is 2 rather than
the 1 the naive ladder suggested.

### Final topology

```text
M6
└── Qwen3-Coder-30B  (authority)
    └── 0 workers

M1
└── Qwen2.5-Coder-3B  (authority)
    ├── Qwen3-1.7B worker
    └── Qwen3-1.7B worker

HP
└── worker-only node (no authority)
    ├── Qwen3-1.7B worker
    └── Qwen3-1.7B worker
```

## 21. Raw Evidence Index

All evidence under `inference-lab/hp-qwen3-topology-gate/evidence/`.

| File | Contents |
|---|---|
| `01_gate_a_environment.txt` | Gate A identity: host, CPU, RAM, pagefile, commit, power, model hash, listener scan |
| `02_gate_a_runtime.txt` | Runtime identity: llama.cpp version, bin directory, Defender, top memory consumers |
| `03_level1_launch.json` | First 1-worker launch record (RSS 1,990.2 MB identity match) |
| `L1..L5_launch.json` | Per-level worker launch state, load seconds, model + runtime hashes, commit/pagefile at launch |
| `L1..L5_ladder.json` | Per-level concurrent load: per-worker stats, aggregate stats, per-request timings, absolute epochs, error lists |
| `L1..L5_samples.jsonl` | Windows resource samples per level: available RAM, commit, pagefile, pages/s, CPU % |
| `10_level1.json`, `11_level1_repeat.json` | Gate B baseline blocks 1 and 2 |
| `ab_k1..5_A.json` / `ab_k1..5_B.json` | Interleaved paired A/B, N=1 vs N=2 (primary run) |
| `ab23_k1..5_A.json` / `ab23_k1..5_B.json` | Interleaved paired A/B, N=2 vs N=3 |
| `ab_interleaved.log`, `ab_interleaved_1v2.log`, `ab_interleaved_2v3.log` | A/B run logs (run 1 preserved as `ab_interleaved_1v2.log`) |
| `A1x4`, `A2x2`, `A3x2`, `A4x2`, `A1x2`, `T1x2`, `T1x8` `*_ladder.json` / `*_samples.jsonl` | Thread-configuration control (§7.1) and head-to-head blocks |
| `burst_1worker_b2.json`, `burst_2worker_b2.json`, `burst_1worker_b3.json`, `burst_3worker_b3.json` | Burst / queueing tests (§11.1) |
| `percore_N1/N2/N3.jsonl` + `percore_analysis.py` | Per-logical-processor utilisation control (§10) |
| `isolation_2w.json`, `isolation.log` | Worker isolation: kill, restart, kill-busiest (§13) |
| `STAB1_stab_rep1..5.json`, `STAB2_stab_rep1..5.json` | Stability repetitions |
| `STAB1_sanity.json`, `STAB2_sanity.json` | Concurrent semantic sanity checks (§14, §17) |
| `STAB1_stab_samples.jsonl`, `STAB2_stab_samples.jsonl` | Resource samples across the stability runs |
| `HEAD_before.txt` | Git HEAD before the gate |
| `MASTER_SUMMARY.json`, `LADDER_SUMMARY.json`, `PERCORE_SUMMARY.json` | Derived summaries |

Harness (experiment-only, contains no AutoForge code):
`capacity_ladder.py`, `burst_test.py`, `isolation_test.py`, `isolation_probe.ps1`,
`sanity_check.py`, `master_analysis.py`, `ladder_analysis.py`,
`percore_sampler.ps1`, `resource_sampler.ps1`, `start_workers.ps1`,
`stop_workers.ps1`, `start_sampler.ps1`, `stop_sampler.ps1`,
`start_percore.ps1`, `run_level.sh`, `run_bursts.sh`, `run_stability.sh`,
`run_thread_control.sh`, `ab_interleaved.sh`, `tunnels.sh`,
`verify_report_claims.py`.

### Re-verify

```bash
cd inference-lab/hp-qwen3-topology-gate
python3 master_analysis.py        # rebuilds MASTER_SUMMARY.json from raw evidence
python3 verify_report_claims.py   # re-derives every claim in this report
```

**No judge model was used at any point.** This is a systems/inference capacity
experiment; every correctness check in it is a deterministic string/pattern match
defined in `sanity_check.py`, never an LLM adjudication.

## 22. Closing Verification (Gate 25)

| Check | Result |
|---|---|
| All experimental HP inference processes stopped | **yes** — `TOTAL_LLAMA_SERVER_PROCS=0` |
| No inference listeners remain on 19700–19799 | **yes** — `EXPERIMENT_LISTENERS_REMAINING=0` |
| Gate scratch files removed from the HP | **yes** — harness, sampler output and logs deleted |
| Pre-existing assets preserved | **yes** — all 3 Gate 1 candidate models and `llama-server.exe` intact |
| Unrelated processes untouched | **yes** — the pre-existing `ollama.exe` (different user) was never stopped |
| HP RAM returned to pre-gate state | **yes** — 4,357 MB available (3,275 MB at Gate A; pre-gate baseline restored after the gate's transient pressure) |
| HP commit returned to pre-gate state | **yes** — 52.07 % vs 52.6 % at Gate A |
| HP boot time unchanged | **yes** — 2026-09-25 05:20:11, identical to Gate A |
| AutoForge processes started by this gate | **0** |
| **HEAD before** | `238c6bc8361a72c831ff6c23e80af678f286cba9` |
| **HEAD after** | `238c6bc8361a72c831ff6c23e80af678f286cba9` — **unchanged** |
| **Tracked changes** | **none** (`git diff --stat` empty) |
| **Staged changes** | **none** (`git diff --cached --stat` empty) |
| Production `packages/**` files modified | **none** |
| Regression suite | **96 passed, 1 skipped** — no regressions |
| Report claim verification | **49 / 49 PASS**, 0 FAIL |
| Committed / pushed | **no** — nothing committed, nothing pushed |

**Untracked artifacts** (all pre-existing directories plus this gate's output;
none staged or committed):

| Path | Origin |
|---|---|
| `inference-lab/hp-qwen3-topology-gate/` | **this gate** — 24 harness files + 107 evidence files |
| `docs/inference-lab/HP_QWEN3_1.7B_WORKER_CAPACITY_REPORT.md` | **this gate** — the report |
| `inference-lab/{hp-aux-worker-gate1,m1-aux-worker-gate2,m1-aux-worker-topology-gate,m6-authority-gate3}/` | prior gates, untouched |
| `docs/inference-lab/` (other reports) | prior gates, untouched |
| `gate-2.3-power-validation/`, `gate-2.3-reconciliation/` | prior gates, untouched |
| `Cline_TaskComplete_Hook_SUMMARY.md`, `ENHANCED_HOOK_SUMMARY.md`, `pytest.ini` | pre-existing, untouched by this gate |

## 23. Final Verdict

**PASS**

> **The HP can meaningfully run 2 concurrent Qwen3-1.7B workers, with 5 technically stable, 2 safe, and 2 recommended.**


Operating parameters, all already qualified:

* Model `C:\Users\autoforge\hpgate1_models\qwen3-1.7b-q4_k_m.gguf`
  (SHA-256 `B139949C…181897`), **unchanged**
* `--reasoning off` — **required**
* `-c 2048 -t 4 -tb 4 -np 1 --temp 0 --seed 42 --no-warmup`
* Two loopback ports, e.g. 19701 and 19702, **127.0.0.1 only**

*Certification evidence only. Nothing in this report has been promoted into
AutoForge production routing, the worker registry, the Model Router, the
Scheduler, the Kernel, the Brain, Context Engineering or Context Compaction.*


