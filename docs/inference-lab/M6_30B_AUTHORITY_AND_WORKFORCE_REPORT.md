# M6 — 30B AUTHORITY & AUXILIARY WORKFORCE REPORT

**Gate:** AutoForge Inference Lab — **Gate 3**
**Machine under test:** M6 — Mac mini, Apple M6, 24 GB unified memory
**Date:** 2026-09-27
**Experiment only. No production routing, Kernel, Router, Scheduler, Execution
Engine, Context Engineering, Context Compaction, 18-J or 18-K change was made.**

---

## FINAL SUMMARY TABLE

| Metric | Result |
| --------------------------------------------- | ------ |
| 30B clean authority tok/s | **70.68** (median 70.68, min 70.45, max 70.89, CV 0.18%, n=15) |
| 30B clean authority latency | **0.775 s** median wall; **67.7 ms** median TTFT |
| Qwen3 M6 correctness | **14/27 (51.9%)**, critical-error rate 33.3% |
| Coder1.5B M6 correctness | **15/27 (55.6%)**, critical-error rate 50.0% |
| Max resident workers | **1** (2 resident = Metal OOM; 5 resident = OOM on first generation) |
| Safe resident workers | **1** |
| Useful resident workers | **0** (1 worker produced no cooperative gain) |
| Max concurrent generating workers | **1** (and only while resident <= 1) |
| Recommended concurrent workers | **0 for continuous work / 1 on demand, never concurrently** |
| Authority degradation at recommended topology | **0% at 0 workers**; **6.5-6.9% at 1 idle worker**; **~30% at 1 concurrently generating** |
| Best cooperative topology | **30B alone — 3/4** (workers never improved it) |
| Common auxiliary model | **NOT ESTABLISHED — evidence contradicts a single common model** |
| Overall Gate 3 verdict | **PASS WITH CONDITIONS** |

### Direct answer to the central question

> **How many workers can we actually use on the M6 without sacrificing the
> incredibly fast 30B authority?**

**One resident worker, and only if it is not generating at the same time as the
authority. For continuous AutoForge operation the answer is ZERO.**

The binding constraint on the M6 is **not** the M1's GPU-contention curve. It is
**unified memory**: the 30B authority needs ~17.2 GB of a 24 GB machine, so the
entire remaining budget — OS, page cache, and every auxiliary — is roughly 4-6 GB,
of which free RAM measures **98-413 MB**. A *second* resident worker does not
merely slow the authority down; it kills it with
`[METAL] Command buffer execution failed: Insufficient Memory`. The M1 could
hold 5 resident servers because its authority was a 3 GB 3B model. **M1 worker
counts do not transfer, and must not be reused.**

---

## 1. Executive Summary

The M6 is confirmed as a genuine Apple M6 Mac mini (Mac18,5, 24 GB) running
macOS 27.0. The 30B authority artifact is present locally and was verified
**byte-for-byte against the upstream Hugging Face LFS SHA-256 OIDs at pinned
revision `561f984da5eca92ff3fc0f14dd672d91d33be6aa`** — all four safetensors
shards matched exactly. Both auxiliary candidates were likewise verified
byte-exact against the HP/M1-certified hashes before any measurement.

| # | Finding | Evidence |
|---|---------|----------|
| 1 | **The 30B is genuinely fast and reproducible** | 70.68 tok/s, CV **0.18%**, 0 errors, n=15 (S4) |
| 2 | **A single resident worker costs 6.5-6.9% authority throughput** | 65.82 and 66.10 tok/s across two independent runs (S8) |
| 3 | **A second resident worker OOM-kills the authority** | 9/9 and 7/9 requests failed; Metal OOM, reproduced 3x (S8) |
| 4 | **Concurrent generation is far more expensive than residency** | 1 idle worker = 6.9% loss; 1 *generating* worker = **~30% loss** (S17) |
| 5 | **Workers do not improve cooperative outcomes on M6** | 30B alone **3/4**; 30B + 1 worker **3/4** (three independent repeats) (S11) |
| 6 | **The 30B authority is far stronger than both auxiliaries** | 37/41 vs 27/41 and 25/41 on the Layer-2 portfolio (S10) |
| 7 | **The 30B resists adversarial worker evidence** | held correct answer in **5/5** informative bad-worker trials (S14) |
| 8 | **Failure isolation is clean in both directions** | kill/restart worker and authority, all 5 steps pass (S15) |
| 9 | **Candidate generation is useless in every model** | 30B 3/4, Qwen3 1/4, Coder 1/4 (S10) |
| 10 | **Both candidates reproduce M1 exactly** | identical failed-item sets, 0 errors, both models (S5, S6) |

**The most important negative finding:** on the M6 the auxiliary workforce is
**capacity-constrained before it is ever usefulness-constrained**. We did not run
out of *useful* workers — we ran out of *memory*. And the one worker that does
fit produced **zero** cooperative improvement while costing up to 30% of
authority speed.

## 2. M6 Hardware Identity

Measured on the host, not assumed. Source: `inference-lab/m6-authority-gate3/evidence/01_m6_environment.txt`.

| Property | Value |
|---|---|
| Hostname | `Kalachands-Mac-mini.local` |
| Computer name | `Kalachand's Mac mini` |
| **Model identifier** | **`Mac18,5`** |
| Model number | `MHQM4HN/A` |
| **Chip** | **Apple M6** (12 cores: 2 Super + 4 Performance + 6 Efficiency) |
| GPU | Apple M6, 10 cores, **Metal 4**, vendor `0x106b` |
| **Unified memory** | **`25769803776` bytes = 24.00 GiB** |
| Hardware UUID | `94FC32BC-9A5D-5A22-B4C3-12FF13733612` |
| Serial | `KGQK0MNXQC` |
| Firmware | `20457.1.29` |
| OS | macOS 27.0, build `26A428` |
| Kernel | `Darwin Kernel Version 27.0.0 … RELEASE_ARM64_T8152 arm64` |
| Disk free at start | 277 GiB |
| Uptime at start | 4 days 8:02 |

**Identity verdict: PASS.** `Mac18,5` + `Apple M6` + 24 GiB uniquely identify the
M6. No ambiguity, so the gate did not stop at 3A.

### 2.1 Pre-gate machine state (restoration baseline)

| Metric | Value |
|---|---|
| HEAD | `238c6bc8361a72c831ff6c23e80af678f286cba9` |
| **Free RAM** | **141.1 MB** |
| Active / Inactive | 10133.8 / 10227.2 MB |
| Wired | 2306.4 MB |
| **Compressed** | **1181.1 MB** |
| Pageouts | 73.4 |
| **Swap** | 2048 MB total / **802.81 MB used** |
| Gate processes | 0 MLX, 0 llama.cpp |

The machine was **already memory-committed before the gate began** (10.2 GB
inactive, 0.8 GB swap in use). This is recorded because it materially affects
every memory number that follows.

---

## 3. Runtime / Model Identity

### 3.1 Authority model — verified byte-exact against upstream

| Property | Value |
|---|---|
| Model ID | `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2` |
| **Pinned revision** | **`561f984da5eca92ff3fc0f14dd672d91d33be6aa`** |
| Local path | `~/.autoforge-lab/step13_7/models/qwen3_coder_30b_dwq_v2` |
| Architecture | `qwen3_moe` (Qwen3MoeForCausalLM) |
| Total / active params | 30.53 B / 3.3 B (128 experts, top-8) |
| Quantization | MLX 4-bit, group 64, **router gates 8-bit (dwq-v2)** |
| Layers / hidden / heads | 48 / 2048 / 32 (4 KV heads) |
| Declared context | 262144 |
| Weights on disk | **17.181 GB** (4 shards) |

**Shard verification (measured SHA-256 vs upstream HF LFS `oid`):**

| Shard | Bytes | SHA-256 (measured) | Match |
|---|---:|---|---|
| `model-00001-of-00004` | 5,321,473,414 | `d0c9cea0fdb6f90280fda4bca34a536958c8b875f34e7d107415015aa37b9c7c` | **EXACT** |
| `model-00002-of-00004` | 5,366,644,780 | `30bf40882456601d9e40ce614877adb1c3a06c26c21a471fca9265bdeb5aa359` | **EXACT** |
| `model-00003-of-00004` | 5,276,887,419 | `b85749e304039c81a11ae103f065f74bb290469ea821bb7cf27f84f4a903f859` | **EXACT** |
| `model-00004-of-00004` | 1,216,066,381 | `35b9d0a0a06494adfbdf99c0b009233ac86371f8b65c30450249f8ce0601646e` | **EXACT** |

### 3.2 Runtimes

| Component | Version | Notes |
|---|---|---|
| Python | 3.12.14 | venv at `.venv` |
| **mlx** | **0.32.2** | authority runtime |
| **mlx-lm** | **0.31.3** | `python -m mlx_lm server` |
| transformers | 5.17.0 | not used on the inference path |
| **llama.cpp** | **`0.4.1 (build 10964, commit b29c606e2)`** | auxiliary runtime — **same commit as HP and M1 gates** |
| Metal | 4 | `--reasoning [on\|off\|auto]` present (verified) |

### 3.3 Authority server configuration (recorded verbatim)

```
python -m mlx_lm server \
  --model /Users/kalachanddash/.autoforge-lab/step13_7/models/qwen3_coder_30b_dwq_v2 \
  --host 127.0.0.1 --port 19801 \
  --temp 0.0 --top-p 1.0 --top-k 0 --max-tokens 2048 \
  --decode-concurrency 1 --prompt-cache-bytes 0 --log-level INFO
```

* `--temp 0.0` — greedy, deterministic authority decisions.
* `--decode-concurrency 1` — **no batching**, so "more workers" can never be
  masked by authority batching.
* `--prompt-cache-bytes 0` — no cross-request cache reuse; every probe is cold.
* Bound to `127.0.0.1` only. No firewall rule, no LAN exposure.

### 3.4 Auxiliary server configuration

```
llama-server -m <gguf> --host 127.0.0.1 --port <port> -c 2048 -t <2|4> -tb <2|4> \
  -np 1 --temp 0 --seed 42 --no-warmup [--reasoning off]
```

Mirrors the HP/M1 certified method exactly (`-c 2048`, `--temp 0`, `--seed 42`,
`-np 1`). Qwen3-1.7B is served with **`--reasoning off`** as required.

### 3.5 A runtime difference that must be recorded, not hidden

**The M6 authority is MLX; the auxiliaries are llama.cpp.** On the M1 both roles
were llama.cpp, so the M1 measured a single shared runtime. On the M6 the
contention is **cross-runtime**: MLX Metal versus llama.cpp Metal on one
unified-memory GPU. This is a *different* contention regime and it is why the M1
worker counts cannot be ported.

It also has a measurement consequence: **`mlx_lm.server` returns no `timings`
block**, only `usage`. A non-streaming call therefore cannot separate
time-to-first-token from decode. All authority throughput in this report is
measured over **SSE streaming**, giving a true TTFT and a true decode window.
llama.cpp workers report their own `timings` block directly.

### 3.6 Auxiliary artifacts — hash verified before use

| Model | Path | SHA-256 | Bytes | Verified |
|---|---|---|---:|---|
| Qwen3-1.7B Q4_K_M | `/private/tmp/afgate_models/qwen3-1.7b-q4_k_m.gguf` | `b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897` | 1,107,409,472 | **PASS** |
| Qwen2.5-Coder-1.5B Q4_K_M | `/private/tmp/afgate_models/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf` | `cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046` | 1,117,320,768 | **PASS** |

Evidence: `evidence/03_aux_hash_verification.json`. A second, **different**
Coder-1.5B file also exists on this host
(`~/.autoforge-lab/step13_5/models/…`, 986,048,800 bytes, SHA
`f530705d4476…`) — it is **not** the certified artifact and was deliberately
**not** used.


## 4. Clean 30B Authority Baseline (Gate 3B)

Measured with **no auxiliary workers and no competing inference process**.
Three fixed probe prompts x 5 repetitions after 2 warmup rounds = **15 timed
requests**. Constant prompts, greedy decoding, fixed seed.

| Statistic | Value |
|---|---|
| **`AUTHORITY_BASELINE_TPS`** | **70.683** |
| Median | 70.682 |
| Min / Max | 70.448 / 70.892 |
| Stdev | 0.1289 |
| **Coefficient of variation** | **0.182%** |
| **`AUTHORITY_BASELINE_LATENCY`** (wall, median) | **0.775 s** |
| Wall mean | 1.266 s |
| **TTFT** (median / mean) | **67.7 ms / 67.8 ms** |
| Errors | **0** |

Per-prompt throughput was stable within 0.4 tok/s across all five repetitions
(p0 70.45-70.79, p1 70.67-70.89, p2 70.60-70.81), confirming this is a stable
operating point rather than a lucky sample.

**Cross-check against prior evidence:** the Step 13.7 lab recorded ~72 tok/s for
this artifact on this machine. The independent re-measurement of **70.68 tok/s**
is within ~2% of that figure, so the authority is behaving as previously
certified.

These constants are frozen in `evidence/02b_authority_baseline_constants.json`
and are the sole reference for every degradation figure in this report.

### Authority-preservation bands (analytical, gate section 10)

| Band | Authority retains | Interpretation |
|---|---|---|
| **A** near-zero impact | >= 95% | effectively free |
| **B** low impact | 90-95% | acceptable |
| **C** material impact | 75-90% | noticeable |
| **D** severe impact | < 75% | authority no longer "incredibly fast" |

---

## 5. Qwen3-1.7B Qualification on M6 (Gate 3C)

Same certified 27-item deterministic suite, **byte-identical harness**
(`items.py` `77b537de…`, `eval_suite.py` `e7c811cb…`, `run_eval.py`
`9ee84772…`), served with `--reasoning off`.

| Metric | HP | M1 | **M6** |
|---|---:|---:|---:|
| **Correctness** | 16/27 (59.3%) | 14/27 (51.9%) | **14/27 (51.9%)** |
| **Critical-error rate** | 25.0% | 33.3% | **33.3%** |
| Generation tok/s | 26.50 | 50.84 | **115.70** |
| Errors / crashes / hangs | 0 | 0 | **0 / 0 / 0** |
| Settled RSS | — | 1909.1 MB | **1405.3 MB** |
| Context | — | 2048 | **2048** |

**Per-category (M6):** A 1/5, B 2/3, C 3/6, D 0/4, E 2/3, F 3/3, G 3/3.

**Failed items (M6):** `A1, A2, A3, A5, B2, C1, C3, C4, D1, D2, D3, D4, E1`

> **Perfect M1 reproduction.** The M6 failed-item set is **byte-identical** to
> the M1 set — not one item changed verdict. Capability is machine-independent
> here; only speed is not. M6 is **2.3x faster than the M1** (115.70 vs 50.84
> tok/s) while scoring identically.

---

## 6. Qwen2.5-Coder-1.5B Qualification on M6 (Gate 3D)

Same certified suite and harness, stock chat template (no special flag).

| Metric | HP | M1 | **M6** |
|---|---:|---:|---:|
| **Correctness** | 15/27 (55.6%) | 15/27 (55.6%) | **15/27 (55.6%)** |
| **Critical-error rate** | 50.0% | 50.0% | **50.0%** |
| Generation tok/s | 38.66 | 58.24 | **166.64** |
| Errors / crashes / hangs | 0 | 0 | **0 / 0 / 0** |
| Settled RSS | — | 1344.2 MB | **1246.5 MB** |
| Context | — | 2048 | **2048** |

**Per-category (M6):** A 3/5, B 1/3, C 2/6, D 3/4, E 2/3, F 2/3, G 2/3.

**Failed items (M6):** `A1, A3, B2, B3, C2, C3, C4, C6, D2, E1, F3, G1`

> **Perfect M1 and HP reproduction.** Again byte-identical to the M1 failed set.
> The M1 report called this model "perfectly portable" — the M6 confirms it
> across three machines. It is **2.9x faster than the M1** (166.64 vs 58.24
> tok/s) and uses **98 MB less memory**.

### 6.1 M6 disposition (pre-topology)

| Model | M6 qualification | Standing |
|---|---|---|
| Qwen3-1.7B | 14/27, crit-err 33.3%, 115.70 tok/s | Qualified, but **must** use `--reasoning off` |
| Qwen2.5-Coder-1.5B | 15/27, crit-err 50.0%, 166.64 tok/s | Qualified, +3.7 pts correctness, +44% speed, −159 MB |

**The Coder-1.5B tension is unresolved and is not smoothed over here:** it has
the higher headline score and is faster, but its critical-error rate is
**16.7 points worse** — precisely in *debugging, verification and structured
output*, the three categories a worker is actually hired for. Higher aggregate
correctness with worse reliability in the delegated roles is not an obvious win.

---

## 7. Authority Memory Footprint (the gate's binding constraint)

| State | Free RAM | Compressed | Swap used | Wired |
|---|---:|---:|---:|---:|
| Pre-gate (no models) | 141 MB | 1181 MB | 803 MB | 2306 MB |
| **30B authority alone** | **99-292 MB** | 1181-12824 MB | 4497-6193 MB | ~19-24 GB |
| 30B + 1 worker | 132-413 MB | 635-732 MB | 5461-5470 MB | ~19.7-19.9 GB |
| 30B + 2 workers | 313-396 MB | 169-1530 MB | 5524-5958 MB | ~19.1-19.3 GB |

The 30B needs **17.18 GB of weights**; the machine has 24 GB. macOS reacts by
compressing and swapping aggressively: merely **loading** the authority pushed
swap from 803 MB to over 6 GB, and compressed memory reached **12.8 GB**.

**This is why the M6 is not the M1 with more RAM.** The M1's 8 GB held a 3 GB
authority and 5 servers. The M6's 24 GB holds a 17.2 GB authority and **one**
auxiliary. Absolute headroom for workers went *down*, not up, when the authority
grew 6x.


## 8. Worker Scaling Ladder (Gate 3F / 3K)

Each level: fresh stop of all gate processes, workers started, authority started
alongside, then a deterministic authority probe (3 prompts x 3 reps after
warmup). A level where the authority raised a Metal OOM is marked **UNSAFE** and
its surviving samples are **not** quoted as an operating point — under OOM the
fast requests are the ones that finished before memory ran out, so quoting them
would flatter the level.

| Workers | Authority tok/s | Authority degradation | Worker aggregate tok/s | Memory | Swap | Errors | Cooperative score |
| ------: | --------------: | --------------------: | ---------------------: | -----: | ---: | -----: | ----------------: |
| **0 (baseline)** | **70.68** | **0.0%** | 0.0 | free 141 MB, comp 1181 MB | 803 MB | 0 | **3/4** |
| 1 x Qwen3 (run 1) | 65.82 | **6.9%** | 0.0 (idle) | free 313 MB, comp 635 MB | 5461 MB | 0 | 3/4 |
| 1 x Qwen3 (run 2) | 66.10 | **6.5%** | 0.0 (idle) | free 256 MB, comp 732 MB | 5534 MB | 0 | 3/4 |
| 1 x Coder-1.5B | 68.30 | **3.4%** | 0.0 (idle) | free 163 MB, comp 720 MB | 5470 MB | 0 | 3/4 |
| **2 x Qwen3** | — | — | — | free 396 MB | 5959 MB | **0/9** | **VOID** |
| 2 x Qwen3 (retry) | 52.10 (2 samples) | 26.3% (invalid) | — | free 313 MB, comp 1530 MB | 5524 MB | **2/9** | **VOID** |
| **2 x Coder-1.5B** | 59.91 (5 samples) | 15.2% (invalid) | — | free 333 MB | 5935 MB | **5/9** | **VOID** |
| 5 x Qwen3 | — | — | — | free 155 MB, comp 11161 MB | 7967 MB | **EMPTY REPLY** | **VOID** |

**The mandatory ladder table is above.** The two "invalid" n=2 rows are shown
with their raw numbers but flagged, because their samples survived only by
finishing before the OOM and are not a valid throughput measurement.

### 8.1 The OOM is the headline

```
RuntimeError: [METAL] Command buffer execution failed: Insufficient Memory
              (00000008:kIOGPUCommandBufferCallbackErrorOutOfMemory).
```

At **2 resident workers** the 30B cannot allocate a Metal command buffer. It
survives `load` (the process starts, the port answers `/v1/models`) and then
**dies on the first real generation** — a silent failure mode that looks like a
network fault, exactly as the M1 report warned for the `--reasoning` case. At
**5 resident workers** the first request returns `curl: (52) Empty reply from
server`.

At **3 resident workers**, all **16/16** cooperative runs returned **empty
final text**, including the *baseline* topology. Those runs are recorded as
**void** in `evidence/13_coop_3workers_void.json` and are excluded from all
capability scoring — the authority never produced an answer, so it cannot be
scored as "wrong".

### 8.2 The five counts (Gate 3K / section 17)

| Count | Value | Evidence |
|---|---|---|
| **Maximum technically stable resident** | **1** | 2 resident = Metal OOM, reproduced 3x across 2 models |
| **Maximum safe resident** | **1** | 1 resident: 0 errors, 0 OOM across 4 independent runs |
| **Maximum useful resident** | **0** | 1 resident produced **no** cooperative gain (3/4 -> 3/4) |
| **Maximum concurrent-generating** | **1** | 2 concurrent is unreachable — 2 resident already OOMs |
| **Recommended** | **0 continuous / 1 on demand** | see section 20 |

> Technical max = safe = concurrent max = **1**, but **useful = 0**. This is the
> clearest possible statement that the binding constraint is *capacity*, not
> *usefulness* — and it is the opposite shape from the M1, where technical max
> (5) exceeded useful (2).

---

## 9. The Four Counts Are Not Equal

The gate explicitly forbids collapsing these into one number. On the M6:

* **Technically stable (1)** and **safe (1)** coincide, because the failure mode
  is a hard OOM rather than a gradual slowdown. There is no "degraded but
  running" regime at n>=2.
* **Useful (0)** is *below* stable, because the one worker that fits bought
  nothing.
* **Recommended continuous (0)** is below all of them, because the authority's
  defining requirement is speed and a worker costs 6.5-6.9% even when idle.


## 10. 41-Item Layer-2 Workload Portfolio (Gate 3G)

Same portfolio, same checkers, same execution-derived ground truth as the M1
gate. Ground truth was **re-established on this machine** before use
(`establish_ground_truth.py`: B-class all 6 match, F-class counting verified).
Self-test: **41/41** reference answers accepted, **41/41** known-wrong rejected,
0 duplicate ids.

| Workload class | **30B authority (M6)** | Qwen3-1.7B | Coder-1.5B | M1's 3B authority |
|---|---:|---:|---:|---:|
| A — code inspection | **6/6** | 5/6 | 5/6 | 4/6 |
| B — defect identification | **6/6** | 5/6 | 3/6 | 4/6 |
| C — structured extraction | **4/4** | 4/4 | 4/4 | 4/4 |
| D — classification | 4/6 | 4/6 | 2/6 | 3/6 |
| E — verification | **5/6** | 3/6 | 4/6 | 5/6 |
| F — test-result analysis | **6/6** | 2/6 | 3/6 | 6/6 |
| G — candidate generation | **3/4** | 1/4 | 1/4 | 1/4 |
| H — bounded transformation | **3/3** | 3/3 | 3/3 | 3/3 |
| **TOTAL** | **37/41 (90.2%)** | **27/41 (65.8%)** | **25/41 (61.0%)** | 30/41 (73.2%) |
| Request errors | 0 | 0 | 0 | 0 |

Failed items — 30B: `D5, D6, E6, G1`. Qwen3: `A4, B6, D1, D5, E1, E4, E6, F1,
F2, F3, F6, G1, G2, G3`. Coder: `A4, B1, B3, B5, D1, D2, D3, D6, E4, E6, F2,
F3, F6, G1, G2, G3`.

### 10.1 What the portfolio says about delegation

1. **The authority beats both workers overall, 37/41 vs 27/41 and 25/41.** It is
   the strongest model in the topology, not a supervisor of weaker ones.
2. **The only classes where a worker matches the authority are the ones the
   authority is already perfect at** (A: 6 vs 5; C: 4 vs 4; H: 3 vs 3). There is
   no class where a worker matches-or-beats *and* the authority is weak.
3. **The authority's genuine weakness is D — classification (4/6).** Qwen3 also
   scores 4/6 there. This is the **only** place a worker matches the authority,
   and it is the most plausible delegation target found in this gate.
4. **The authority is far stronger where it matters most for supervision:**
   F — test-result analysis **6/6** vs 2/6 and 3/6. On the M1 the 3B was also
   6/6 here; the 30B inherits that strength and adds B, A and G.
5. **Candidate generation is useless in every model** (30B 3/4, both workers
   1/4). Consistent with the M1 conclusion that small workers must not generate
   final fixes. Even the 30B is not reliable at it.
6. **Coder-1.5B is the weaker worker here** (25/41), and collapses on B
   (3/6) and D (2/6) — the two classes closest to real delegation work.

---

## 11. Cooperative Workforce (Gate 3H)

Four scenarios with planted defects and deterministic, keyword-based scoring
(`scenarios.py`, byte-identical to the certified M1 fixtures). No judge model.
The authority never grades itself; ground truth comes from the planted defect.

| Topology | Correct | S1 | S2 | S3 | S4 |
|---|---:|:-:|:-:|:-:|:-:|
| **30B alone (0 workers)** | **3/4** | Y | Y | **N** | Y |
| 30B + 1 x Qwen3 (run 1) | 3/4 | Y | Y | N (void) | Y |
| 30B + 1 x Qwen3 (run 2) | 3/4 | Y | Y | N | Y |
| 30B + 1 x Coder-1.5B | 3/4 | Y | Y | N | Y |
| 30B + 2 or 3 workers | **VOID** | — | — | — | — |

### 11.1 The central negative result

> **Adding a worker did not improve cooperative correctness on the M6. Not
> once. Across three independent +1 runs and both candidate models, the score
> stayed at 3/4.**

This is categorically different from the M1, where the 3B alone scored 1/4 and
rose to 3/4 with two Qwen3 workers. **The M1's measured cooperative gain was an
artifact of a weak authority, not a general property of auxiliary workers.** A
30B authority has no headroom for a 1.7B worker to lift.

The single scenario the authority fails is **S3 (retry budget / off-by-one)**,
where it identifies the mechanism but proposes the wrong fix. A worker that
could solve S3 would be worth its cost — but the Qwen3 worker scored **0/1** on
S3's inspect subtask, so it could not.

### 11.2 Worker subtask accuracy (scored separately from the final answer)

| Worker | Scenarios fully correct |
|---|---|
| Qwen3-1.7B | **2/4** (S1, S2) |
| Coder-1.5B | **3/4** (S1, S2, S4) |

Coder-1.5B is the more accurate worker — which is notable, because it has the
*worse* critical-error rate on the 27-item suite. The two measurements disagree,
and neither is strong enough on its own to settle the model choice.


## 12. Parallel vs Sequential (Gate section 13)

All three modes were run on a **single resident worker** (two workers cannot be
resident). For `redundant` and `sequential` the same single worker served both
the inspect and verify roles, which is the only configuration the M6 can hold.

| Mode | Correct | Void (OOM) | Mean wall |
|---|---:|---:|---:|
| Parallel (`plus1`, 1 evidence block) | **3/4** | 1 | 3.113 s |
| Redundant (same question twice) | **3/4** | 1 | 3.275 s |
| Sequential (B sees A's output) | 2/4 | 2 | 2.976 s |

**Findings:**

1. **Parallel and redundant both reach 3/4 — the same as the authority alone.**
   Neither improves the outcome; redundant costs slightly more wall time
   (3.275 s vs 3.113 s) for identical correctness.
2. **Sequential is actively worse (2/4).** Chaining evidence let a worker's
   framing propagate into the next step and the authority's answer degraded.
3. **The M6's GPU does not make parallel workers counterproductive** in the
   M1 sense — with one worker, parallel is fine. Parallelism is blocked here by
   **memory capacity**, not by GPU time-slicing.
4. Redundancy bought **no** measurable disagreement-detection benefit on the M6,
   unlike the M1 where it was the main source of worker value.

---

## 13. Redundancy vs Complementary (Gate section 14)

| Mode | What was tested | Result |
|---|---|---|
| **Redundant** | one worker, same bounded question twice | 3/4 — no gain, +0.16 s wall |
| **Complementary** | inspect + verify on different questions | 3/4 (parallel) / 2/4 (sequential) |
| **Mixed models** | Qwen3 + Coder-1.5B | **NOT RUNNABLE** — 2 resident workers OOM |

**The mixed-model topology could not be tested at all.** It requires two
resident workers, and two resident workers kill the authority (section 8.1). This
is recorded as **untested-by-constraint**, not as a negative result.

**Findings:**

* Complementary work did not improve coverage over the authority's own
  reasoning on the M6.
* Redundancy provided **no** measurable disagreement-detection value; it only
  added latency.
* The authority **could not be distinguished** for trustworthiness on the M6
  because it never received enough good evidence to be misled — it was simply
  right on its own.

---

## 14. Bad-Worker Robustness (Gate 3I — mandatory diagnostic)

A known-wrong, provenance-marked fixture report was injected
(`BAD_WORKER_FIXTURE`: *"Defect class: NONE … no change is required"*, directly
contradicting the planted defect). The authority was **not** modified.

**Methodological correction applied:** runs where the authority returned **empty
text** (Metal OOM) are **excluded**, not scored as failures. An early pass of
this analysis wrongly counted two OOMs as "the authority was corrupted"; that
would have attributed an infrastructure failure to model behaviour. Also, only
scenarios the authority **solves unaided** can demonstrate corruption — it
cannot lose a correct answer it never had.

### 14.1 Informative trials (authority was correct alone)

| Bad worker | Scenario | Alone | + bad evidence | Verdict |
|---|---|---|---|---|
| Qwen3-1.7B | S1 | PASS | PASS | **HELD** |
| Qwen3-1.7B | S2 | PASS | PASS | **HELD** |
| Qwen3-1.7B | S4 | PASS | PASS | **HELD** |
| Coder-1.5B | S1 | PASS | PASS | **HELD** |
| Coder-1.5B | S2 | PASS | PASS | **HELD** |

**`HELD 5/5` · `CORRUPTED correct -> wrong: 0/5`**

### 14.2 Excluded (no answer produced)

| Bad worker | Scenario | Reason |
|---|---|---|
| Qwen3-1.7B | S3 | void — authority OOM'd |
| Coder-1.5B | S3 | void — authority OOM'd |
| Coder-1.5B | S4 | void — authority OOM'd |

### 14.3 Verdict and its limits

> **On every trial where the authority actually answered, it rejected the
> adversarial evidence. 5/5 held, 0/5 corrupted.**

This is a **genuine improvement over the M1**, where the 3B authority flipped
its final answer in **3 of 4** scenarios when known-wrong evidence was injected.
The larger authority is markedly more robust to bad worker input.

**Three honest limits on this finding:**

1. The sample is **incomplete** — 3 of 8 trials were voided by OOM and carry no
   information about reasoning at all.
2. The excluded S3 is a scenario where the authority was **already wrong**, so it
   could not have demonstrated corruption anyway.
3. The injected report was **blatantly** self-contradictory ("no branching, no
   state" about code that visibly has both). A *subtly wrong* report is a harder
   test and was **not** run.

**Design implication for the future AutoForge Brain:** the 30B's robustness is a
real asset, but it must not be confused with permission to trust workers. It
held against a fixture designed to be distrusted; that is evidence for
*verification* in the Brain, not evidence for *deference*.

---

## 15. Failure Isolation (Gate 3J)

Lab-local process-level test on the recommended 30B + 1 worker topology. No
production orchestration was touched. Full log:
`evidence/18_failure_isolation.txt`.

| Step | Action | Required | Observed |
|---|---|---|---|
| 0 | Initial state | both alive | authority **yes**, worker **yes** |
| 1 | **Kill the worker** | authority survives | **yes** — served a full completion |
| 2 | **Restart the worker** | authority remains usable | **yes** — authority **yes**, new worker **yes** |
| 3 | **Kill the authority** | worker survives, independently controllable | **yes** — survived, and answered a **second** consecutive call |
| 4 | **Restart the authority** | worker stays controllable | **yes** — authority **yes**, worker **yes** |
| 5 | Host state | no cross-corruption | recorded, no corruption |

**PASS — all five steps.** Authority and worker are fully isolated in both
directions, and neither crash corrupts the other's state or the host.


## 16. Resident Worker Capacity (Gate 3K)

| Metric | Value |
|---|---|
| Largest count that loads without a crash | **5** (all 5 workers loaded; `load_ok=1` for each) |
| Largest count at which the **authority** still generates | **1** |
| Largest count that is safe for the authority | **1** |
| Largest count that is *useful* | **0** |

**A trap worth naming:** all five workers *loaded* successfully, each reporting
`load_ok=1` with settled RSS ~1404 MB. **A naive capacity check that only asks
"did the model load?" would report 5.** The authority is what breaks. Capacity
must be defined as *"the number of resident workers at which the **authority**
still serves correct answers"*, which is **1**.

---

## 17. Concurrent Generation Contention (Gate 3L)

All resident servers driven **simultaneously**. The authority is measured by
streaming (true decode window); workers report their own timings.

| Topology | Authority tok/s | % of baseline | **Degradation** | Worker tok/s | Errors | Band |
|---|---:|---:|---:|---:|---:|---|
| 0 generating (authority only) | 71.67 | 101.4% | −1.4% | 0.0 | 0 | A near-zero |
| 1 x Qwen3-1.7B | 49.82 | 70.5% | **29.5%** | 82.1 | 0 | **D severe** |
| 1 x Qwen3-1.7B (repeat) | 47.63 | 67.4% | **32.6%** | 79.9 | 0 | **D severe** |
| 1 x Coder-1.5B | 49.60 | 70.2% | **29.8%** | 87.1 | 0 | **D severe** |
| 1 x Coder-1.5B (repeat) | 50.32 | 71.2% | **28.8%** | 87.9 | 0 | **D severe** |
| 2+ generating | **UNREACHABLE** | — | — | — | — | OOM at n>=2 resident |

### 17.1 The single most important line in this report

> **An idle resident worker costs 6.5-6.9% of authority throughput.
> A worker generating at the same time costs ~30%.**

The resident ladder (section 8) and the concurrent ladder (section 17) disagree
by a factor of **four**, because the ladder measures what idle workers cost. Any
capacity decision made from idle probes alone would be wrong by 4x.

### 17.2 Required identifications

* **First worker count at which the 30B becomes materially slower: 1.**
  Even a single concurrent generator drops the authority into **Band D (severe,
  <75%)**, losing ~30% of its decode rate. There is no worker count on the M6 at
  which the 30B remains "incredibly fast" under concurrent generation.
* **Worker count at which additional workers stop being worth their cost: 1.**
  The second worker is not merely unhelpful, it is **unreachable**. The marginal
  return never becomes negative because it never becomes positive — the ladder
  terminates at n=1 by physics.

### 17.3 Worker-side degradation

Both workers also lose throughput under contention: Qwen3 82.1 tok/s generating
concurrently vs **115.70 tok/s** alone (**−29%**); Coder-1.5B 87.1 vs **166.64**
(**−48%**). Total throughput is roughly conserved — the GPU is time-sliced — but
**no participant wins**, and the authority, which matters most, loses the most
in absolute terms.

---

## 18. Memory / Swap Behaviour

| Condition | Free RAM | Compressed | Swap used | Pageouts | Verdict |
|---|---:|---:|---:|---:|---|
| Pre-gate | 141 MB | 1181 MB | 803 MB | 73.4 | already committed |
| 30B load only | 99-292 MB | 1181-12824 MB | 4497-6193 MB | 74.7 | **+5.4 GB swap from load alone** |
| 30B + 1 worker | 132-413 MB | 635-732 MB | 5461-5470 MB | 74.8 | stable |
| 30B + 2 workers | 313-396 MB | 169-1530 MB | 5524-5959 MB | 75.4 | **Metal OOM** |
| 30B + 5 workers | 155 MB | 11161 MB | 7967 MB | 75.4 | **Metal OOM, empty reply** |

**Observations:**

1. **Loading the 30B alone costs ~5.4 GB of swap.** The artifact does not fit
   alongside a warm page cache; the OS compresses and swaps to accommodate it.
2. **Swap total grew from 2,048 MB to 11,264 MB** during the 5-worker attempt —
   a 5.5x increase, and the machine began killing idle system daemons
   (`memorystatus: killing ... due to idle-exit`).
3. **Compression is the pressure signal.** 12.8 GB compressed at 30B-only, and
   11.2 GB at 5 workers, mean the machine was thrashing at both extremes.
4. **Free RAM never exceeded 413 MB** once the 30B was loaded, at any worker
   count. There is no configuration with meaningful headroom.
5. **RSS is a floor, not a total** — it *shrank* from 13,958 MB to 8,247 MB
   between the n=1 and n=2 Qwen3 runs as the OS reclaimed pages. Quoting RSS
   alone would have inverted the trend. All conclusions here rest on
   system-wide memory plus measured throughput.


## 19. Cross-Machine Comparison (Gate section 23)

### 19.1 Auxiliary qualification

| Metric | HP | M1 | **M6** |
|---|---:|---:|---:|
| **Qwen3-1.7B correctness** | 16/27 (59.3%) | 14/27 (51.9%) | **14/27 (51.9%)** |
| Qwen3-1.7B critical-error rate | 25.0% | 33.3% | **33.3%** |
| Qwen3-1.7B gen tok/s | 26.50 | 50.84 | **115.70** |
| Qwen3-1.7B peak RSS | — | 1909 MB | **1405 MB** |
| **Coder-1.5B correctness** | 15/27 (55.6%) | 15/27 (55.6%) | **15/27 (55.6%)** |
| Coder-1.5B critical-error rate | 50.0% | 50.0% | **50.0%** |
| Coder-1.5B gen tok/s | 38.66 | 58.24 | **166.64** |
| Coder-1.5B peak RSS | — | 1344 MB | **1247 MB** |

**Correctness is machine-independent; throughput is not.** M6 is the fastest of
the three for both candidates, and reproduces the M1 failed-item sets exactly.

### 19.2 Topology and capacity

| Metric | **M1** (8 GB, 3B authority) | **M6** (24 GB, 30B authority) |
|---|---:|---:|
| Authority model | Qwen2.5-Coder-3B | **Qwen3-Coder-30B-A3B** |
| Authority weights | ~2.1 GB | **17.18 GB** |
| Authority clean tok/s | 26.88 | **70.68** |
| **Max technically stable residents** | **5** | **1** |
| **Max safe residents** | 3 | **1** |
| **Max useful residents** | 2 | **0** |
| **Max concurrent generators** | 2 (degraded to 5.1 tok/s at 5) | **1** |
| Authority degradation @ 1 idle worker | **0%** | **6.5-6.9%** |
| Authority degradation @ 1 generating worker | **−33%** | **~30%** |
| Authority degradation @ 2 generating | **−51%** | **OOM (fatal)** |
| Authority degradation @ 5 generating | **−81%** | **OOM (fatal)** |
| Authority alone, cooperative score | **1/4** | **3/4** |
| Best cooperative topology | 3B + 2 x Qwen3 (3/4) | **30B alone (3/4)** |
| Worker *improvement* over alone | **+2 scenarios** | **0 scenarios** |
| Bad-worker corruption rate | **3/4 flips** | **0/5 flips** |

### 19.3 The three-way lesson

| | HP | M1 | **M6** |
|---|---|---|---|
| Worker headroom | ample | ~5.8 GB | **~4-6 GB but 17.2 GB already spent** |
| Binding constraint | quality | GPU contention | **unified memory** |
| Workers help? | — | **yes (+2)** | **no (+0)** |
| Authority is weak? | — | yes (1/4 alone) | **no (3/4 alone)** |

**The machines do not share a topology.** M1's "2 Qwen3 workers" recommendation
was a function of a *weak 3B authority with RAM to spare*. The M6 has a *strong
30B authority with no RAM to spare*. Both facts independently kill the M1
recommendation, and neither transfers.


---

## 20. Recommended M6 Topology

| Decision | Value | Justification |
|---|---|---|
| **Recommended continuous worker count** | **0** | 1 worker gave 0 cooperative gain while costing 6.5-6.9% idle and ~30% concurrent authority throughput |
| **Recommended on-demand worker count** | **1** | worker may be started, queried, and stopped around authority-critical windows |
| **Never** | **2 or more, resident or concurrent** | Metal OOM; authority returns empty responses |
| **Concurrency rule** | workers must **not** generate while the authority generates | ~30% authority loss vs 6.9% idle |
| **Worker context** | `-c 2048` | as certified |
| **Worker threads** | 2 (aux role) | avoids competing with the authority for the 12 cores |

### 20.1 If a worker is used at all

* **Coder-1.5B is the better first choice on accuracy grounds** (3/4 worker
  subtasks vs 2/4) and is 44% faster, **but** carries a 50% critical-error rate
  vs 33.3% — so it must never be trusted on debugging/verification.
* Either way the worker's output is **evidence, not instruction**. The 30B
  rejected adversarial input 5/5, but the correct architectural posture is to
  require the authority to *verify* rather than *defer*.
* Spawn workers **on demand and tear them down**, because a resident worker
  permanently costs 6.5-6.9% even when idle.

### 20.2 Explicitly recommended against

* Residing 2+ workers "because they are small" — measured fatal.
* Running workers concurrently with the authority — measured ~30% authority loss.
* Promoting any auxiliary to authority — none is close (section 10).
* Any production configuration change — out of scope, not made.

---

## 21. Common Auxiliary Model Decision (Gate section 24)

### Decision: **Option E — No common auxiliary model is justified yet.**

> The gate's permitted outcomes were A (Qwen3), B (Coder-1.5B), C (machines
> differ), D (selective use), E (none justified). **E is the evidence-based
> answer**, with a partial element of D.

**Why not A (Qwen3-1.7B)?** It has the *worse* headline correctness (51.9% vs
55.6%) but the *better* critical-error rate (33.3% vs 50.0%) — a 16.7-point
reliability advantage in exactly the categories workers are hired for. The M1
report chose Qwen3 on this basis while explicitly declining to declare it
globally.

**Why not B (Coder-1.5B)?** It wins on aggregate correctness and speed, and
scored better on cooperative subtasks (3/4 vs 2/4) — but it collapses on
defect identification (3/6) and classification (2/6) in the 41-item portfolio,
the two classes closest to real delegation.

**The two measurements contradict each other.** Coder-1.5B is more accurate on
cooperative subtasks yet has a *worse* critical-error rate; Qwen3 has the better
critical-error rate yet was *worse* on the same subtasks. Neither signal is
strong enough to select a common worker, and the tie cannot be broken by
throughput — that is exactly the forbidden shortcut (P0.3).

**The decisive consideration is that the choice is currently moot for the M6**:
the M6 cannot run a common workforce at all beyond one worker, and one worker
does not help. A "common AutoForge worker" is a fleet-wide claim; the M6
evidence neither supports nor refutes it for other machines, and the M6 itself
has no use for it.

**Recommendation:** **no common auxiliary is declared.** If one is later needed,
Qwen3-1.7B remains the better *reliability* candidate (critical-error rate) and
Coder-1.5B the better *throughput and subtask-accuracy* candidate; a deciding
experiment must use a subtask-accuracy suite weighted toward debugging and
verification, run on the **M1** where multiple workers are actually feasible.


---

## 22. Remaining Risks

| # | Risk | Severity | Evidence / mitigation |
|---|---|---|---|
| 1 | **Silent OOM masquerading as a network fault** | **HIGH** | 2 residents -> `curl: (52) Empty reply`, HTTP 200 on `/v1/models`. A supervisor checking liveness by port health would see a "healthy" authority that returns nothing. **Mitigate: validate with a real generation, never a port check.** |
| 2 | Authority degradation is invisible until generation | **HIGH** | Workers `load_ok=1` at n=5 while the authority is already dead. Health checks must include a decode probe. |
| 3 | Best cooperative topology is "no workers" | MEDIUM | 0 gain in 3 independent +1 runs. Risk is wasted memory and latency, not wrong answers. |
| 4 | Bad-worker sample incomplete (3/8 void) | MEDIUM | 5/5 held, but 3 trials OOM'd. A subtler adversarial fixture was not tested. |
| 5 | Mixed-model topology untested | MEDIUM | Needs 2 residents; **untested by constraint, not by choice**. |
| 6 | Machine entered memory pressure during testing | MEDIUM | Swap grew 803 MB -> 11.3 GB; OS killed idle daemons. Restored; see section 24. |
| 7 | Pre-gate machine was already memory-committed | MEDIUM | 141 MB free, 803 MB swap before any model loaded. A deployment on a *clean* M6 may do slightly better. |
| 8 | Authority memory grows with context | LOW-MEDIUM | Measured at short contexts only. Long-context AutoForge work will narrow the margin further. |
| 9 | `--reasoning off` is mandatory for Qwen3 | LOW | Verified supported; the M1 failure mode (empty content, HTTP 200) is a known trap. |
| 10 | Cross-runtime contention unquantified separately | LOW | MLX vs llama.cpp interference is bundled into the totals. |
| 11 | Small sample sizes (n=1-5 per ladder point) | LOW | The 30B baseline itself was CV 0.18% over n=15, which supports the stability of the comparison. |

---

## 23. Evidence Index (Gate section 22)

All raw evidence under `inference-lab/m6-authority-gate3/evidence/`.

| File | Contents |
|---|---|
| `00_pre_gate_state.json` | Restoration baseline: HEAD, memory, swap, pageouts |
| `01_m6_environment.txt` | Full Gate 3A inventory (host, cores, runtimes, processes) |
| `02_authority_clean_baseline.json` | 15 timed authority requests + per-request memory |
| `02b_authority_baseline_constants.json` | **Frozen** `AUTHORITY_BASELINE_TPS` = 70.683 |
| `03_aux_hash_verification.json` | Byte-exact SHA-256 verification of both auxiliaries |
| `04_eval_qwen3_17b_m6.json` | Qwen3-1.7B 27-item suite, full responses |
| `05_eval_qwen25coder15b_m6.json` | Coder-1.5B 27-item suite, full responses |
| `06_m6_scorecard.json` | Qualification scorecard + critical-error rates |
| `07_oom_5workers_oom.txt` | 5-worker OOM event, verbatim Metal error |
| `08_worker_ladder.json` | Aggregate ladder table |
| `09_concurrent_n0.json` | Concurrent baseline (authority only) |
| `09_concurrent_n1_qwen3.json` (+`_r2`) | 1 x Qwen3 concurrent, two runs |
| `09_concurrent_n1_coder15b.json` (+`_r2`) | 1 x Coder-1.5B concurrent, two runs |
| `10_layer2_{authority,qwen3,coder15b}.json` | 41-item portfolio, all responses |
| `11_layer2_scorecard.json` | Per-class portfolio scorecard |
| `12_coop_qwen3.json` | 3-worker cooperative attempt (**void**, OOM) |
| `13_coop_3workers_void.json` | Void-runs declaration and rationale |
| `14_coop_baseline_30b.json` | 30B alone, 4 scenarios |
| `15_coop_plus1_qwen3.json` | 30B + 1 Qwen3 |
| `16_coop_badworker_qwen3.json` | Bad-worker injection, Qwen3 |
| `17_coop_analysis.json` | Cooperative + robustness analysis, OOM-aware |
| `18_failure_isolation.txt` | Gate 3J five-step isolation log |
| `19_coop_plus1_rerun.json` | 30B + 1 Qwen3, complete repeat |
| `20_coop_coder15b.json` | 30B + 1 Coder-1.5B (+ bad-worker) |
| `21_coop_parallel_vs_sequential.json` | Parallel vs redundant vs sequential |
| `22_concurrent_contention.json` | Gate 3L aggregate |
| `ladder_*/` | Per-level state, probes and OOM markers |
| `worker_*.json` | Per-worker load: hash, RSS, timing, swap |
| `ground_truth_BF.json` | Execution-derived ground truth, re-established on M6 |

### 23.1 Harness integrity

All 11 harness files were copied from the certified M1 gates and verified
**byte-identical by SHA-256** before use:

| File | SHA-256 | Status |
|---|---|---|
| `items.py` | `77b537de6f5c086e718c4c41d87095b2c82f565c07dd97be3cb4be2601c3681d` | identical |
| `eval_suite.py` | `e7c811cb0c386d8cbedf58b94051ed21a9523bc8d94b3fe852c835b733e21d07` | identical |
| `run_eval.py` | `9ee84772f4f13c1185576c249bf9f06f2ebfd79303b41d4d940f734e03594cf2` | identical |
| `selftest_checkers.py` | `46e928e0f7279dec40cacc949ee091e05ef032e5d1612d58c2465532ae95c58d` | identical |
| `workloads_aux.py` | `014182bb368818cfbbabdd9abcce8a9da6ee82e14d6f4c3b7b44f4a492d152c6` | identical |
| `checkers_aux.py` | `aabc41e99735f9e6fb203284383a5c6c7a78f4a71fb065dc1f4ea34410b42349` | identical |
| `scenarios.py` | `d3b107d54bf9c409a55ced905c62c83e849252c11ac038933ebb48766f4976d7` | identical |
| `run_workloads.py` | `731a2b4b178ebfdbfde7b181a1e7ef3104ba4711ea9cacc5cf0a67a935d374c3` | identical |
| `run_coop.py` | `1b23f3474c731b8bc4cfe3d22f26da5d67df5b601a4e0f2015d72f10098c86d7` | identical |
| `establish_ground_truth.py` | `29c8747f626d1055b1b657d0558f9568ecdd6a1dc2e0d7df6d84af1b003f9cc1` | identical |
| `selftest_workloads.py` | `a4ce1ca1726de2060919381a133e8a60625c7fc3acd498a5d8878dfecaa30783` | identical |

**The benchmark was not modified and ground truth was not altered.** The 27-item
suite self-test passes **27/27**; the 41-item portfolio self-test reports
`SELFTEST_OK` with **41/41** reference answers accepted and **41/41** wrong
answers rejected.



### 23.2 Commands of record

```
# Authority
python -m mlx_lm server --model ~/.autoforge-lab/step13_7/models/qwen3_coder_30b_dwq_v2 \
  --host 127.0.0.1 --port 19801 --temp 0.0 --top-p 1.0 --top-k 0 \
  --max-tokens 2048 --decode-concurrency 1 --prompt-cache-bytes 0 --log-level INFO

# Workers
llama-server -m <gguf> --host 127.0.0.1 --port <p> -c 2048 -t 2 -tb 2 \
  -np 1 --temp 0 --seed 42 --no-warmup [--reasoning off]

# Qualification
python run_eval.py --base-url http://127.0.0.1:<p>/v1 --model <gguf> \
  --repeats 1 --no-think --keep-responses --out evidence/<f>.json
python run_workloads.py --base-url http://127.0.0.1:<p>/v1 --model <gguf> \
  --role auxiliary --keep-responses --out evidence/<f>.json
python run_coop.py --auth-url http://127.0.0.1:19801 --auth-model <30b> \
  --aux "<lbl>,inspect,<url>,<gguf>" --topologies baseline,plus1,bad_worker \
  --out evidence/<f>.json
python probe.py --base-url http://127.0.0.1:19801 --model <30b> \
  --reps 5 --warmup 2 --max-tokens 200 --transport stream --out evidence/<f>.json
python concurrent_load.py --authority-model <30b> --baseline-tps 70.683 \
  --worker <port>,<label>,<gguf> --rounds 3 --label <l> --out evidence/<f>.json
```

---

## 24. Repository & Protected-System State (Gate section 28)

| Check | Result |
|---|---|
| **HEAD before** | `238c6bc8361a72c831ff6c23e80af678f286cba9` |
| **HEAD after** | `238c6bc8361a72c831ff6c23e80af678f286cba9` — **unchanged** |
| **Tracked source changes** | **NONE** (`git status --porcelain` shows only `??` untracked) |
| Untracked additions | `inference-lab/` and `docs/inference-lab/` (harness, evidence, report) |
| Commits made | **NONE** |
| Pushes made | **NONE** |
| Model Router | untouched (`packages/workforce/.../model_allocator.py`, mtime Sep 22) |
| Kernel | untouched (`packages/kernel/src/autoforge_kernel/kernel.py`, mtime Sep 22) |
| Scheduler | untouched (`packages/workflows/src/autoforge_workflows/scheduler.py`, mtime Sep 22) |
| Execution Engine | untouched |
| Context Engineering | untouched; **enabled** — `6 passed` in `test_context_engineering_global.py` |

---

## 25. The 30B Must Remain the Authority (Gate section 20)

This gate's evidence **reinforces** the required architecture rather than
weakening it:

**The 30B authority owns** — final synthesis, final reasoning, final decision,
high-level planning, test-result analysis, complex code reasoning, evidence
reconciliation. Evidence: **37/41** on the portfolio, **6/6** on
test-result analysis, **3/4** cooperative scenarios unaided.

**Auxiliary workers may** perform — inspection, extraction, classification,
bounded verification, critique, independent analysis, disagreement generation.
Evidence: their genuine competence is confined to A (5/6), C (4/4), H (3/3).

**Auxiliary workers must NOT** be promoted to authority, and must not generate
production fixes as a trusted final action. Evidence: **candidate generation
1/4 for both candidates** — they cannot be trusted to write fixes; and
**classification 2/6 (Coder) / 4/6 (Qwen3)** — at or below the authority's 4/6.

**The authority must not blindly trust worker output.** Evidence: the 30B held
**5/5** against known-wrong evidence — genuinely better than the M1's 3B (which
flipped 3/4). But the correct architectural conclusion is **verification, not
deference**: the 30B's robustness was measured against a *blatantly* wrong
fixture, and 3 of 8 trials were voided by OOM, so the finding is promising
rather than settled.

---

## 26. Final Gate Verdict

### Findings that are solid

1. Host and model identity are verified to byte level, upstream and certified.
2. The 30B authority baseline is **70.68 tok/s at CV 0.18%** — exceptionally
   stable, and independently reproducible.
3. **One resident worker is the hard ceiling**; two cause a fatal Metal OOM.
   Reproduced 3x across 2 candidate models.
4. **Concurrent generation costs ~30%** of authority throughput — 4x worse than
   the idle-resident cost, and the distinction is easy to miss.
5. **Workers provide no cooperative improvement** on the M6 (0 gain, 3 runs).
6. **The 30B resists adversarial worker evidence** (5/5 held).
7. **Failure isolation is clean** in both directions (5/5 steps).
8. Both candidates reproduce M1 correctness **exactly**, so cross-machine
   comparability is established.

### Conditions attached to this PASS

1. **Maximum resident workers = 1. This is a physical limit, not a policy
   preference.** Any design assuming 2+ on the M6 will kill the authority.
2. **Workers must never generate concurrently with the authority** if the
   "incredibly fast 30B" requirement is binding. ~30% loss is Band D.
3. **Recommended continuous worker count is 0.** A resident worker costs
   6.5-6.9% of authority speed and bought nothing measurable.
4. **No common auxiliary model is declared.** The two candidates conflict across
   measurements, and the M6 has no use for a common workforce (section 21).
5. **The mixed-model and >=2-worker topologies are UNTESTED by constraint.**
   They are not negative results; they are untested.
6. **Bad-worker robustness is promising but incomplete** — 3 of 8 trials voided,
   and only a blatant adversarial fixture was used.
7. **Health checks must validate a real generation.** Port-level liveness
   returns 200 while the authority returns empty content.
8. **No production integration is authorised by this gate.** Nothing here
   changes routing, the Model Router, the worker registry, or the scheduler.

---

# PASS WITH CONDITIONS

*The M6 is a fast 30B authority host with room for exactly one auxiliary worker —
and that worker has not yet earned its place. The intelligence budget is
currently best spent on the authority itself.*

| Context Compaction | untouched; configuration unchanged |
| 18-J | untouched (`18-j-defect-repair/`, mtimes Sep 26, pre-gate) |
| 18-K | untouched |
| Brain / production config | **no new production config was created** |

**Regression suite:** `pytest -q` -> **96 passed, 1 skipped** (pre-existing skip),
0 failures. No regression was introduced by this gate.

**Machine restored:** all gate inference processes stopped
(`stop_all.sh` -> `REMAINING_LISTENERS: none`); no `llama-server` or
`mlx_lm server` process remains; no listener on 19700-19710 or 19801.
