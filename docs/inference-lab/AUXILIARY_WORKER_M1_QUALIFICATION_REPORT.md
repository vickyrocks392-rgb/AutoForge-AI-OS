# AUXILIARY WORKER — M1 QUALIFICATION REPORT

**Gate:** Inference Lab — Workers / Inference Test + Finalization
**Gate 2 of 3 — M1 Auxiliary Worker Validation (M1 ONLY)**
**Machine under test:** M1 MacBook Air, Apple M1, 8 GB
**Date:** 2026-09-27
**Status:** **HP + M1 VALIDATED CANDIDATE — no production promotion, no global selection**

---

## 1. Executive Summary

The HP Gate 1 candidate was re-tested on the M1 MacBook Air using the **same
corrected 27-item deterministic suite**, the **same llama.cpp build identity**,
the **same byte-identical model artifacts**, and the **same server
configuration**. The HP behaviour was **not** assumed; it was re-measured.

**The two candidates did NOT survive the move to M1 in the same way.**

| | Model | HP | M1 | Verdict |
|---|---|---:|---:|---|
| **Primary HP candidate** | Qwen3-1.7B Q4_K_M | 16/27 (59.3%) | **14/27 (51.9%)** | **Qualified WITH CONDITIONS** |
| | critical-error rate | 25.0% | **33.3%** | worse on M1 |
| **HP backup** | Qwen2.5-Coder-1.5B Q4_K_M | 15/27 (55.6%) | **15/27 (55.6%)** | **M1 QUALIFIED** |

**Finding 1 — Qwen2.5-Coder-1.5B is perfectly portable.** On M1 it reproduced
its HP result *exactly*: same 15/27, same per-category breakdown
(A3 B1 C2 D3 E2 F2 G2), same critical-error rate (50.0%), and **the same failed-item
set** — not one item changed verdict. It was also **1.5x faster** (58.24 vs
38.66 generation tok/s) and used **565 MB less memory**.

**Finding 2 — Qwen3-1.7B lost two items on M1.** 16/27 → 14/27, driven by
exactly two items: **C1** (debugging) and **D1** (reasoning). Its
critical-error rate rose 25.0% → 33.3%. Critically, **C1 is a defective
benchmark item** (§12.3): the code it shows is already correct, so the item has
no valid answer. The one *genuine* cross-machine regression is D1.

**Finding 3 — the `--reasoning off` requirement REPRODUCES EXACTLY on M1.** With
stock server behaviour, Qwen3-1.7B returned **empty content on 6 of 7** probes,
all `finish_reason=length`, with the token budget drained into
`reasoning_content` — while the HTTP status was **200** and the OpenAI schema
was **valid**. With `--reasoning off`: **7/7 usable, 0 empty, 0 truncated, 3.6x
faster**. This is a silent failure mode that would look like a network fault.

**Finding 4 — the HP runtime identity transferred exactly.** M1 was built from
the *same llama.cpp commit* `b29c606e2`, reporting the identical version string
`0.4.1-dev (build 10964, commit b29c606e2)`, with `--reasoning [on|off|auto]`
present. The Gate 1 §21 portability worry is **resolved in the candidate's favour**.

**Finding 5 — M1 is memory-tight, and context length is the lever.** At the
qualified `-c 2048` both models fit comfortably (settled RSS 1223 MB / 1398 MB of
8 GB). But raising context to `-c 32768` took Qwen3 to **3591 MB resident** — a
2.6x increase from context alone. On an 8 GB machine that is the binding
constraint, not model file size.

**Finding 6 — the AutoForge canonical path works for both candidates** with
Context Engineering ON and Context Compaction ON, producing schema-valid
structured output, with `production_config_modified: false`.

### M1 disposition

* **Qwen2.5-Coder-1.5B-Instruct Q4_K_M — M1 QUALIFIED.** No special runtime flag,
  identical semantics to HP, fastest, lowest memory.
* **Qwen3-1.7B Q4_K_M — M1 QUALIFIED WITH CONDITIONS.** Conditions: must be served
  with `--reasoning off`; should operate at `-c 2048`. On M1 its critical-error
  rate is 33.3% against the backup's 50.0% — a 16.7-point gap — but its absolute
  correctness is 3.7 points *lower*. **That tension is resolved in §19.1**, not
  smoothed over here.

**This gate does NOT declare the final global worker.** M6 remains untested (§22).

---

## 2. Objective

Determine whether the HP-qualified candidate remains viable on the M1 MacBook
Air, using the HP methodology, and record cross-machine comparability honestly.

**Explicitly out of scope and NOT done:** M6 testing, M6 authority configuration,
final global worker selection, any change to Model Router policy, model
allocation, production routing, Kernel, Scheduler, Execution Engine, Context
Engineering, Context Compaction, 18-J, 18-K, provider architecture, certified
configuration, AutoForge Brain, or Full-System Certification. **None were
changed** (§21).

**This is not a new model-discovery exercise.** The candidate set was held to
Qwen3-1.7B Q4_K_M and Qwen2.5-Coder-1.5B-Instruct Q4_K_M. Qwen2.5-Coder-0.5B and
SmolLM2-1.7B were **not** re-tested and were **not** used as negative controls.

---

## 3. M1 Machine Identity

Measured on the host, not assumed. Source: `evidence/01_m1_environment.txt`.

| Property | Value |
|---|---|
| Hostname | `Kalachands-MacBook-Air.local` |
| Model name | **MacBook Air** |
| Model identifier | `MacBookAir10,1` |
| Model number | `MGN63HN/A` |
| Chip | **Apple M1** |
| Cores | 8 (4 performance, 4 efficiency) |
| **RAM total** | `8589934592` bytes = **8.00 GiB** |
| Hardware UUID | `D6A4D7AF-9929-5C50-BA5C-F19D355C1CB6` |
| OS | macOS 27.0, build `26A428` |
| Kernel | `Darwin Kernel Version 27.0.0 … RELEASE_ARM64_T8103 arm64` |
| Disk free at start | 63 GiB |
| Power source | **AC Power**, battery charging (23% at capture) |
| Thermal | `pmset -g therm` — *no thermal warning level has been recorded* |
| Memory pressure at capture | system-wide free 54%; swap 2048 MB total / **508.62 MB used** |
| Uptime at capture | 2 days 20:06 |

The brief specified the M1 at `192.168.1.106`. **The M1 was actually at
`192.168.1.103` for the first part of this gate and moved to `192.168.1.106`
after a reboot** (§4.1). Hardware identity was confirmed across the move by
model identifier, hardware UUID and SSH host key; the gate now resolves the M1
by hostname so a DHCP change cannot break it. **Same physical machine throughout.**

### 3.1 Memory was already committed before the gate

At environment capture the M1 had **508.62 MB of swap in use** and 15,645,516
compression events. This is pre-existing system state, not caused by this gate,
and it is why later "free RAM" figures must be read as *headroom remaining*
rather than a clean baseline.

---

## 4. Runtime Identity

The Gate 1 portability note (HP report §21) flagged "llama.cpp availability on
M1" as unverified. **It is now verified, and it is a strong result.**

| Property | HP (certified) | **M1 (this gate)** |
|---|---|---|
| Version string | `0.4.1-dev (build 10964, commit b29c606e2)` | **`0.4.1-dev (build 10964, commit b29c606e2)`** |
| Source commit | `b29c606e2` | **`b29c606e28a01b1bc8c1351026a0fa6e616bf6c4`** |
| Compiler | Clang 20.1.8 (Windows x86_64) | **AppleClang 14.0.3.14030022 (Darwin arm64)** |
| `llama-server` SHA-256 | `AA2E1F5C…FEC73` | `8E269374A9F87D10BCD70960E94C86FFC5C1EB3213E12E119C135322063CFDC7` |
| `--reasoning` flag | present | **present** (`-rea, --reasoning [on\|off\|auto]`) |
| Backend | zen4 CPU DLL | **`libggml-metal.dylib` (Metal enabled)** |

The two **binary hashes differ, correctly** — different OS, compiler and
architecture. The **source commit and version string are identical**, so this is
the same llama.cpp codebase, not merely "a recent llama.cpp".

### 4.1 M1 availability incident (recorded, not reinterpreted)

Partway through the gate the M1 became unreachable (ICMP no reply, TCP/22
closed, ARP entry incomplete) for approximately **11 minutes**
(≈ `2026-09-27T09:33Z` → `09:44Z`). Wake-on-LAN packets were sent; a randomised
Wi-Fi MAC makes WoL unreliable, so the host was recovered by continued polling.

On return, **the SSH host key was unchanged** and **the ARP MAC was unchanged**
(`f6:36:db:13:66:aa`) — so this was the same machine, not a DHCP reassignment.
SSH public-key authentication was then **refused**, and `kern.boottime`
(`2026-09-27T09:43:47Z`) confirmed the host had **rebooted** in the outage
window. Access was restored; the M1 then held its brief-assigned address
`192.168.1.106`.

**This is recorded as an environment fact, not as model behaviour, and not as a
candidate disqualification.** It is *not* equivalent to the HP Gate 1 sleep
incident: there `LastBootUpTime` proved a sleep; here the boot state changed.
Full timeline: `evidence/19_INCIDENT_m1_unreachable.json`.

### 4.2 Reproducible invocation (qualified configuration)

```
llama-server -m <model.gguf> --host 127.0.0.1 --port 19700 \
  -c 2048 -t 4 -tb 4 -np 1 --temp 0 --seed 42 --no-warmup \
  [--reasoning off]          # Qwen3-1.7B ONLY
```

Identical to the HP qualified configuration. **Thread count was deliberately held
at 4 (not 8)** even though the M1 has 8 cores, so the cross-machine comparison
isolates the machine rather than confounding it with a configuration change.
Metal is the one unavoidable platform difference.

| Parameter | Value | Note |
|---|---|---|
| Threads / batch threads | 4 / 4 | same as HP, deliberately |
| Parallel slots | 1 | same as HP |
| Context | 2048 | same as HP (Step 9 extension run separately) |
| Temperature / seed | 0 / 42 | greedy, deterministic |
| Prompt format | `/v1/chat/completions`, single user message, stock chat template | |
| Binding | `127.0.0.1` **only** | reached from the M6 control host via SSH local-forward |
| Transport | `ssh -N -L 19700:127.0.0.1:19700` | **no firewall rule created, no new LAN exposure** |

---

## 5. Candidate Identities and Hashes

Neither model was accepted on filename. Both were **hashed on the M1 after
transfer** and compared against the HP-certified values.

| | Qwen3-1.7B | Qwen2.5-Coder-1.5B-Instruct |
|---|---|---|
| Filename on M1 | `Qwen3-1.7B-Q4_K_M.gguf` | `qwen2.5-coder-1.5b-instruct-q4_k_m.gguf` |
| Source | `unsloth/Qwen3-1.7B-GGUF` | `Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF` |
| Bytes | **1,107,409,472** | **1,117,320,768** |
| **SHA-256 (hashed on M1)** | `b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897` | `cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046` |
| Matches HP certified hash | **YES — exact** | **YES — exact** |
| Quantization / format | Q4_K_M / GGUF | Q4_K_M / GGUF |
| Parameters | 1.72B | 1.54B |
| Architecture | Qwen3 dense, **hybrid thinking** | Qwen2 dense |
| Declared context | 32,768 | 32,768 |
| Licence | Apache-2.0 | Apache-2.0 |

`HASH_VERIFY=PASS` for both. Source: `download.log`.

**A near-miss was caught and rejected.** A
`Qwen2.5-Coder-1.5B-Instruct-Q4_K_M.gguf` already present on the M6 control host
hashes to `f530705d…` at 986,048,800 bytes — a *different artifact carrying the
same model name*. It was **not** used. Had the filename been trusted, the "same
model" would have been a different file.

---

## 6. HP Evidence Reference

The HP column in every comparison table is read **only** from the certified
Gate 1 artifacts. **HP was not re-run to populate this report.**

| HP artifact | Used for |
|---|---|
| `docs/inference-lab/AUXILIARY_WORKER_HP_QUALIFICATION_REPORT.md` | certified HP headline figures |
| `inference-lab/hp-aux-worker-gate1/evidence/18_eval_qwen3_17b_SERVER_REASONING_OFF.json` | HP Qwen3 strict 27-item |
| `inference-lab/hp-aux-worker-gate1/evidence/10_eval_qwen25coder15b.json` | HP Coder strict 27-item |
| `inference-lab/hp-aux-worker-gate1/evidence/17_stability_qwen3_17b.json` | HP Qwen3 stability x3 |
| `inference-lab/hp-aux-worker-gate1/evidence/16_stability_qwen25coder15b.json` | HP Coder stability x3 |
| `inference-lab/hp-aux-worker-gate1/evidence/01_hp_environment.txt` | HP machine identity |
| `inference-lab/hp-aux-worker-gate1/evidence/22_autoforge_path_qwen3_17b_reasoning_off.json` | HP canonical-path precedent |

Comparison output: `inference-lab/m1-aux-worker-gate2/HP_VS_M1.json`.

---

## 7. Harness Validation (Step 2)

**The corrected HP harness was used, byte-for-byte.** The four harness modules
were copied from `inference-lab/hp-aux-worker-gate1/` and their SHA-256 verified
against the HP originals **before any scoring**:

| Module | SHA-256 (M1 copy == HP original) |
|---|---|
| `items.py` | `77b537de6f5c086e718c4c41d87095b2c82f565c07dd97be3cb4be2601c3681d` |
| `eval_suite.py` | `e7c811cb0c386d8cbedf58b94051ed21a9523bc8d94b3fe852c835b733e21d07` |
| `selftest_checkers.py` | `46e928e0f7279dec40cacc949ee091e05ef032e5d1612d58c2465532ae95c58d` |
| `run_eval.py` | `9ee84772f4f13c1185576c249bf9f06f2ebfd79303b41d4d940f734e03594cf2` |

**Harness self-test was run on the M1 itself, not only on the control host:**

```
$ python3 selftest_checkers.py
ground truth (executed): 5/5 verified
checkers verified: 27/27
SELFTEST_EXIT=0
```

This confirms, on the scoring machine:

* all 5 A-category ground truths still hold **by executing the source programs**;
* all 27 checkers still accept a known-correct reference answer;
* **no duplicate item ids**;
* no malformed expected answers;
* the two HP-era defects (wrong A2/A5 expected answers; duplicated E1-E3 /
  dropped D1-D4) remain repaired.

The self-test also passed on the control host. **Scoring did not begin until it
exited 0 on both.**

### 7.1 No new benchmark was created

The M1 benchmark is the same 27 items, the same prompts, the same deterministic
checkers, the same token budgets, and the same scoring code as HP. **No question
was changed, relaxed, removed or reworded for M1.**

### 7.2 One harness defect found during this gate (disclosed, not silently fixed)

**C1 is a defective item** — see §12.3. It was **left in place**. Changing it
would have broken the cross-machine comparability this gate exists to measure.
Both the as-measured and the defect-excluded readings are reported.

---

## 8. Qwen3 Reasoning-Mode Experiment (Step 4)

Run **before** the full benchmark, on 7 probes deliberately spanning all seven
categories of the corrected suite (A, B, C, D, E, F, G) at a 220-token budget.
Same model, same server, same endpoint; **only the server-side reasoning
mechanism differs.**

### 8.1 Result

| Observation | **Arm A — default** | **Arm B — `--reasoning off`** |
|---|---:|---:|
| Probes | 7 | 7 |
| **Empty `content`** | **6 / 7** | **0 / 7** |
| Budget drained into `reasoning_content` | 6 / 7 | 0 / 7 |
| `finish_reason=length` | 6 / 7 | 0 / 7 |
| **HTTP failures** | **0** | **0** |
| OpenAI response schema valid | 7 / 7 | 7 / 7 |
| **Usable responses** | **1 / 7** | **7 / 7** |
| Mean wall-clock per probe | **4.824 s** | **1.339 s** |

**The HP finding reproduces exactly on M1.** In Arm A, `message.content` came
back empty on 6 of 7 probes while `message.reasoning_content` carried 689–1047
characters of `<think>` text. The single usable response was P6, the shortest
distractor item, which finished with `finish_reason=stop` and returned `DEBUG`.

Example (P1, Arm A): `content_chars=0`, `reasoning_chars=689`,
`finish_reason=length`, reasoning began
*"Okay, let's see. The code given is: … Hmm, I need to figure out what the output is…"*

### 8.2 Why this is dangerous, and why it is a deployment requirement

**Every Arm A response was HTTP 200 with a structurally valid OpenAI payload.**
A monitoring system watching status codes, latency and schema would record
*success* while the worker returned nothing. The only external symptom is "empty
answer", indistinguishable from a routing fault, a context failure, or a refusal.

**No AutoForge code was modified to accommodate the model.** `--reasoning off` is
a **server-startup** flag, consistent with the HP conclusion that the canonical
adapter cannot supply the equivalent per-request
`chat_template_kwargs.enable_thinking=false`.

### 8.3 Is the requirement HP-specific, llama-server-specific, or model-template-specific?

The gate forbids speculation where evidence cannot distinguish. The evidence:

* **It is NOT HP-specific.** The identical failure signature — empty `content`,
  `finish_reason=length`, valid HTTP, `reasoning_content` populated — occurred on
  a different OS, CPU architecture, compiler and Metal backend. Two independent
  hosts, same behaviour.
* **It is not a corrupted-artifact effect.** The GGUF is byte-identical to the
  HP-certified file, so chat template and tokenizer are the same bytes on both
  machines.
* **What the evidence does establish:** Qwen3-1.7B is a **hybrid thinking
  model**; its chat template enables thinking by default; llama-server's
  `--reasoning auto` (the default) honours that and routes the `<think>` block
  into `message.reasoning_content`, leaving `content` empty when the budget is
  consumed before an answer starts. Disabling reasoning — by **either**
  mechanism the HP measured (server flag, or per-request
  `chat_template_kwargs`) — restores normal output.

**Stated precisely: the requirement is a property of the Qwen3 model/template
pair as served by llama-server, and it is machine-independent. It is not an HP
quirk and not an M1 quirk. It is a property of the candidate.**

### 8.4 Cost of the flag

---

## 9. Resource Measurements (Step 5)

Model file size was **not** treated as equivalent to runtime memory. Three
distinct figures are reported because they answer different questions.

| Figure | Qwen2.5-Coder-1.5B | Qwen3-1.7B | What it means |
|---|---:|---:|---|
| Model file on disk | 1,117.3 MB | 1,107.4 MB | bytes at rest — **not** runtime cost |
| **Settled resident RSS** at `-c 2048` | **1223.3 MB** | **1397.5 MB** | after load, on a plateau |
| **Peak RSS under load** | **1344.2 MB** | **1909.1 MB** | sampled every 2 s during a 27-item run |
| Free RAM after settle | 4366 MB | 3986 MB | headroom remaining of 8 GB |
| Load time (llama.cpp log, warm cache) | 0.917 s | 0.445 s | |
| Load time (cold cache, first load) | — | **3.355 s** | verbatim log, `evidence/10b_*` |

Source: `evidence/32_*`, `33_*`, `34_*`, `35_*`.

**Against the HP figures, the M1 is *lighter*, not heavier:**

| | HP peak RSS | M1 peak RSS | Delta |
|---|---:|---:|---:|
| Qwen2.5-Coder-1.5B | 1657.4 MB | **1344.2 MB** | **−313 MB (−19%)** |
| Qwen3-1.7B | 1990.2 MB | **1909.1 MB** | **−81 MB (−4%)** |

The HP report warned that its memory numbers must not be assumed to transfer.
**They did not transfer — the M1's resident footprint is modestly lower on both
models.** Metal places weights in the unified-memory GPU allocation, which is
why the M1 figure is not simply the file size.

### 9.1 Memory was safe, but context length is the real lever

The M1 booted this gate already holding **508.62 MB of swap**, so the gate
watched for *growth* rather than absolute use. During the Qwen3 resource run swap
went **1271.75 → 1263.75 MB (an 8 MB *decrease*)**; during the Coder run
**1263.75 → 1231.75 MB (a 32 MB decrease)**. **No swap growth, no pageout storm,
no memory-pressure event, and no crash or hang** was observed for either model.

**The significant memory result concerns context, not model size:**

| Server config | Qwen3-1.7B resident |
|---|---:|
| `-c 2048` (qualified) | 1397.5 MB settled |
| `-c 32768` (extension experiment) | **3591.0 MB** |

**Raising context from 2 K to 32 K multiplies resident memory by ~2.6x** with the
model file unchanged. On an 8 GB machine that is the binding deployment
constraint, and the reason this gate does **not** certify a 32 K configuration.

### 9.2 A measurement defect found and corrected mid-gate

The first launcher sampled RSS the instant `/health` answered. On a warm page
cache that can precede the Metal buffer becoming fully resident, and it recorded
a physically impossible **121.5 MB** for Qwen3 at `-c 32768`. A settled-sampling
routine (three consecutive identical samples before recording) was added and used
for every figure in the tables above. **The bad number was discarded, not
reported.** An orphaned second server was also found and killed after an early
restart, which had been double-counting memory; the launcher's kill logic was
made exhaustive before any scored run.

---

## 10. Semantic Evaluation (Step 6)

**The same 27-item suite, the same prompts, the same budgets, the same
deterministic checkers, the same `--temp 0 --seed 42` greedy decoding, the same
`-c 2048 -t 4 -tb 4 -np 1` server.** Nothing was reworded for M1.

Three regimes, in the same order as the HP gate:

| Regime | Purpose | Qwen3 | Coder |
|---|---|---|---|
| **Strict** (per-item 16–500 tokens) | **PRIMARY** — real worker contract | 27 requests | 27 requests |
| Relaxed (×8, cap 900) | separates *format non-compliance* from *incorrect knowledge* | 27 requests | 27 requests |
| Stability (3 repeats) | repeatability + throughput variance | 81 requests | 81 requests |

**All scoring is deterministic. No model-as-judge was used anywhere, on either
machine, for any item.**

### 10.1 The relaxed run changed nothing for either model

| Model | Strict | Relaxed |
|---|---|---|
| Qwen3-1.7B | 14/27 | **14/27** |
| Qwen2.5-Coder-1.5B | 15/27 | **15/27** |

Identical per-category breakdowns in both regimes. The eight-fold budget increase
did not rescue a single item, so **the failures are knowledge failures, not
verbosity failures** — the same conclusion the HP gate reached, now confirmed on
a second machine.

---

## 11. Deterministic Correctness (Step 7)

### 11.1 Category matrix — M1 strict, with the HP column for comparison

| Category | Items | **Qwen3 HP** | **Qwen3 M1** | Δ | **Coder HP** | **Coder M1** | Δ |
|---|---:|---:|---:|---:|---:|---:|---:|
| A — code understanding | 5 | 1/5 | **1/5** | 0 | 3/5 | **3/5** | 0 |
| B — code generation | 3 | 2/3 | **2/3** | 0 | 1/3 | **1/3** | 0 |
| C — debugging | 6 | 4/6 | **3/6** | **−1** | 2/6 | **2/6** | 0 |
| D — engineering reasoning | 4 | 1/4 | **0/4** | **−1** | 3/4 | **3/4** | 0 |
| E — structured output | 3 | 2/3 | **2/3** | 0 | 2/3 | **2/3** | 0 |
| F — context / distractor | 3 | 3/3 | **3/3** | 0 | 2/3 | **2/3** | 0 |
| G — verification / critique | 3 | 3/3 | **3/3** | 0 | 2/3 | **2/3** | 0 |
| **TOTAL** | **27** | **16/27 (59.3%)** | **14/27 (51.9%)** | **−2** | **15/27 (55.6%)** | **15/27 (55.6%)** | **0** |

**Qwen2.5-Coder-1.5B reproduced its HP result item-for-item.** Every category
identical; the failed-item set `{A1, A3, B2, B3, C2, C3, C4, C6, D2, E1, F3, G1}`
is **identical on both machines** — not one verdict flipped in either direction.

**Qwen3-1.7B lost exactly two items: C1 and D1.** Nothing else changed.

### 11.2 The other required counters

| Counter | Qwen3-1.7B M1 | Coder-1.5B M1 |
|---|---:|---:|
| Total items / correct / incorrect | 27 / 14 / 13 | 27 / 15 / 12 |
| **Correctness** | **51.9%** | **55.6%** |
| Request errors | **0** | **0** |
| Truncated at cap (`finish_reason=length`) | 9 | 1 |
| **Critical errors** | **4 of 12** (C1, C3, C4, E1) | **6 of 12** (C2, C3, C4, C6, E1, G1) |
| **Critical-error rate** | **33.3%** | **50.0%** |
| Malformed structured output | 1 (E1) | 1 (E1) |
| **Unsupported claims** | **0** | **1** (G1: "NONE" with two real defects) |
| Invented APIs / invalid code | 0 | 0 |
| Checker exceptions | 0 | 0 |

Both models' generated code **executed** against hidden tests for every
code-generation and debugging item; no item failed on a checker crash.

---

## 12. Critical-Error Analysis (Step 8)

Critical categories, inherited unchanged from the HP gate:
**C (debugging) + G (verification/critique) + E (structured output)** = 12 items.
`CRITICAL-ERROR RATE = 1 − (correct on C+G+E) / 12`.

| | HP Qwen3 | **M1 Qwen3** | HP Coder | **M1 Coder** |
|---|---:|---:|---:|---:|
| C (6) | 4/6 | **3/6** | 2/6 | **2/6** |
| G (3) | 3/3 | **3/3** | 2/3 | **2/3** |
| E (3) | 2/3 | **2/3** | 2/3 | **2/3** |
| Critical correct | 9/12 | **8/12** | 6/12 | **6/12** |
| **Critical-error rate** | **25.0%** | **33.3%** | **50.0%** | **50.0%** |

### 12.1 Failure classes actually observed on M1

**Qwen3-1.7B — C1, C3, C4, E1**

* **C1** — see §12.3. The item is broken.
* **C3** — mutable default argument. Same failure class as HP.
* **C4** — malformed segment not guarded before unpacking. Same as HP.
* **E1** — structured-output schema failure. Same as HP.
* It **invents no APIs, proposes no destructive changes, and makes no
  unsupported claims** (G 3/3, including the "NONE"-vs-real-defects trap that
  broke the other model).

**Qwen2.5-Coder-1.5B — C2, C3, C4, C6, E1, G1** — the *same failure set as on the
HP*, including:

* **C6** — the bare `except:` that silently swallows a `TypeError`, not flagged.
  The most serious single failure on either machine for a reviewer role.
* **G1** — **asserts "NONE" where two real defects exist.** An *unsupported claim*
  on a verification task, and it reproduced on a different CPU architecture.
* **F3** — stops at the intermediate `None` returned by the callee.

### 12.2 Qwen3's verification capability is decisive, and it held

Qwen3 scored **G 3/3 on M1, exactly as on HP**: it identified both real defects
in the empty-input-average item, rejected the `-O` assert-stripping claim, and
caught the removal of the ALLOWED membership check. **Zero unsupported claims on
M1.** Qwen2.5-Coder-1.5B again asserted "NONE" and again missed a planted defect.
For a worker used as a reviewer this is the property that matters most, and it
**transferred intact**.

### 12.3 C1 is a defective benchmark item — disclosed, not silently corrected

Executing the C1 source exactly as the item presents it:

```python
items=[1,2,3,4,5]; n=3
def last_n(items,n):
    if n<=0: return []
    return items[len(items)-n:]
last_n(items,3)   # ->  [3, 4, 5]
```

The item states *"This function is supposed to return the last n items, but it is
wrong"* and asks for a root cause — but **the shown code is already correct** and
returns `[3, 4, 5]`, exactly what the caller's comment expects. **There is no
defect to find.** The HP reference answer for C1 nevertheless asserts an
"off-by-one in the slice" that is not present in the code.

The checker can therefore only be satisfied by a model that **claims a defect
exists** and mentions a slice. That is what happened on both machines, for
different wrong reasons:

* **HP Qwen3**: named a slice error → passed.
* **M1 Qwen3**: answered *"the function assumes `items` is a list"* — a different
  fabrication, since the presented code has no such defect — and returned
  `items[-n:]`, which **runs and passes the hidden test**. The repair half
  passed, the diagnosis half failed → item failed.

**This item cannot distinguish capability, and its HP→M1 flip is not evidence of
cross-machine degradation.** It is recorded as a benchmark defect in the
inherited HP suite. **It was deliberately NOT edited**, because editing it would
destroy the cross-machine comparability this gate exists to measure, and because
the HP numbers must stay reproducible from the certified artifacts.

**Effect on the headline, stated both ways:**

| Reading | HP Qwen3 | M1 Qwen3 |
|---|---:|---:|
| As-measured (27 items, comparable to HP) | 16/27 (59.3%) | **14/27 (51.9%)** |
| Excluding defective C1 (26 items) | 15/26 (57.7%) | **14/26 (53.8%)** |
| Critical-error rate, as-measured | 25.0% (9/12) | **33.3% (8/12)** |
| Critical-error rate, excluding C1 | 27.3% (8/11) | **36.4% (7/11)** |

Excluding C1 narrows but does not erase the gap. **The honest summary: one
genuine cross-machine answer difference (D1) plus one broken item (C1).**

### 12.4 D1 — a genuine, but weakly-specified, cross-machine difference

| | Answer | Verdict |
|---|---|---|
| HP Qwen3 | `RELEASE` | correct |
| M1 Qwen3 | `LINT` | incorrect |

D1 asks: *"A build pipeline has these steps. Topologically order them for
execution, then answer with ONLY the name of the step that must run LAST."*
Steps: `DEPLOY, TEST, BUILD, RELEASE, LINT`.

**The item supplies no dependency edges.** "Topologically order" a set with no
stated graph is under-determined; the expected answer `RELEASE` embeds a
conventional pipeline ordering the prompt never states, and `LINT` is a
defensible "last step" reading. This is recorded as **a genuine answer
difference on an under-specified item**, not as proof that M1 reasoning
degraded. Qwen3 scores **0/4 on D on M1 and 1/4 on HP** — multi-step constraint
reasoning is a standing weakness of this candidate on *both* hosts.

---

## 13. Context Behaviour (Step 9)

The HP report stated that context beyond ~2,048 tokens was **not tested**, and
forbade a 32 K claim from metadata alone. This gate keeps that separation strict.

### 13.1 Part 1 — regime reproduction at `-c 2048` (the comparable number)

The **certified** F1/F2/F3 items were taken **verbatim from `items.py`** and
scored with the **same deterministic checkers**, on the same `-c 2048` server.

| Item | Test | HP Qwen3 | **M1 Qwen3** | HP Coder | **M1 Coder** |
|---|---|---:|---:|---:|---:|
| F1 | authoritative `settings.py` vs unused local shadow | PASS | **PASS** | PASS | **PASS** |
| F2 | ratified spec (3) vs superseded draft (7), stale wiki (10) | PASS | **PASS** | PASS | **PASS** |
| F3 | `read()` returns `compute_default(k)`; `None` is a plausible distractor | PASS | **PASS** | **FAIL** (`None`) | **FAIL** (`None`) |
| | **F total** | **3/3** | **3/3** | **2/3** | **2/3** |

**Context/distractor robustness transferred exactly.** Qwen3 still ignored both
the contradicting and the stale source and still followed actual control flow past
the intermediate `None`. Qwen2.5-Coder-1.5B still stops at `None` on both
machines. This is the category that best predicts usefulness for a worker reading
repository context, and it did not move.

> **A harness correction made during this gate, disclosed.** The first version of
> the context probe used *reworded paraphrases* of F1/F2/F3. A paraphrase is
> **not** the same benchmark, and scoring against it would have silently broken
> cross-machine comparability. The probe was rewritten to import the certified
> items and checkers directly from `items.py`; all Part 1 results above come from
> the corrected probe. The superseded artefact is retained as
> `21_SUPERSEDED_paraphrase_probe_*.json` and is **used in no comparison in this
> report**. That it gave different answers is itself a caution: these F items are
> prompt-sensitive.

### 13.2 Part 2 — bounded long-context EXTENSION experiment (**not a certification**)

Run on a server started with `-c 32768`. Each probe buries a single checkable
fact (`maintenance_window = 17`) in a long log and asks for a bounded numeric
answer. Real token counts are llama.cpp's own `timings.prompt_n`, not estimates.

| Prompt tokens (measured) | Qwen3 needle recovered | Coder needle recovered |
|---:|---|---|
| ~2,064 / 2,081 | **NO** — answered `7Q` | YES — `17` |
| ~5,032 / 5,028 | YES — `17` | YES — `17` |
| ~9,003 / 8,999 | YES — `17` | YES — `17` |
| ~19,928 / 19,924 | YES — `17` | YES — `17` |
| **Served without error** | **4 / 4** | **4 / 4** |

**What is claimed.** Both models were *served* prompts up to ~20 K real tokens on
this machine without error, truncation or crash, and both recovered a buried fact
at 5 K, 9 K and ~20 K. Qwen3 additionally **failed the ~2 K needle probe**,
which is a caution against inferring long-context competence from the longer
results.

**What is NOT claimed.** That either model supports a 32,768-token context. The
extension was not run at 32 K, was a synthetic needle test rather than
engineering work, and the resident-memory cost at `-c 32768` reached
**3591 MB** on an 8 GB machine (§9.1).

**The qualified operating regime therefore remains `-c 2048`,** exactly as
certified on the HP. **No 32 K claim is made.**

---

## 14. Structured Output (Step 14)

### 14.1 In-suite (category E, 3 items)

Both models scored **E 2/3 on both machines**, failing **E1** in both cases — the
same single item, on two different architectures. E2 and E3 (JSON parse, required
keys, type checks, enum membership, value correctness, forbidden-key absence)
passed everywhere.

**1 malformed structured output per model; 0 HTTP-invalid payloads; 0 checker
exceptions.** The failure is a content-class failure, not a transport failure.

### 14.2 Through the real AutoForge canonical path

Both candidates were driven through the **real** AutoForge stack — composition
root → Model Router → canonical context path → local runtime adapter →
deterministic verification — with the **certified posture intact**:

| | Qwen3-1.7B | Coder-1.5B |
|---|---|---|
| `context_engineering_on` | **true** | **true** |
| `context_compaction_on` | **true** | **true** |
| Compaction record produced | true (`iteration_boundary`) | true (`iteration_boundary`) |
| Context assembly record present | true | true |
| Selected context items | 8 | 8 |
| Budget resolved | true | true |
| `schema_valid` | **true** | **true** |
| `has_root_cause` / `escalate_is_bool` / `forbidden_keys_absent` | true / true / true | true / true / true |
| Input / output tokens | 679 / 78 | 692 / 46 |
| Generation tok/s | 43.17 | 46.26 |
| `finish_reason` | `stop` | `stop` |
| **`production_config_modified`** | **false** | **false** |

**Qwen3 with `--reasoning off` produced valid canonical-path output on the M1,
exactly as it did on the HP.** The runtime endpoint was supplied only through the
documented `AUTOFORGE_LOCAL_RUNTIME_URL` override, and the system was constructed
in a temporary workspace. **No Model Router policy, model allocation, kernel,
scheduler, provider architecture or certified configuration was changed.**

### 14.3 Runtime-level and AutoForge-path results are reported separately

The §11 semantic scores are **runtime-level** results: they call `llama-server`
directly. The §14.2 table is the **AutoForge-path** result: it exercises the real
composition root, Model Router, Context Engineering and Context Compaction. **The
two are never mixed**, and no throughput or correctness figure in this report is
drawn from the canonical-path probe.

---
## 15. Stability (Step 15)

Three full passes of all 27 items per candidate — **81 requests each** — with the
same host, runtime, configuration and greedy decoding.

| Metric | Qwen3-1.7B M1 | Coder-1.5B M1 |
|---|---:|---:|
| Requests | 81 | 81 |
| **Request errors** | **0** | **0** |
| **Crashes / hangs / timeouts** | **0** | **0** |
| Malformed HTTP responses | 0 | 0 |
| Deterministic pass | 42/81 (51.9%) | 45/81 (55.6%) |
| **Items inconsistent across the 3 repeats** | **0** | **0** |
| Truncated at cap | 25 | 3 |
| **Swap growth** | **none** (decreased 8 MB) | **none** (decreased 32 MB) |
| Repeatability | **perfect** | **perfect** |

**Qwen3 improved on repeatability.** On the HP it had 2 inconsistent items across
its 81-request stability run (`A1`, `F1`); on the M1 it had **0**. The strict
score reproduced exactly (14/27) in the independent resource-instrumented re-run,
and the stability run reproduced the same per-item verdicts three times over.
**Qwen2.5-Coder-1.5B was also perfectly repeatable**, matching the HP.

**A candidate that works once is not qualified; both worked every time.** Across
all M1 scored runs — strict, relaxed, stability and the resource-instrumented
re-runs — **the M1 recorded 0 request errors, 0 crashes, 0 hangs and 0 timeouts for
either model**, over **297 scored requests** plus the reasoning, context and
canonical-path probes.

**Bounded by:** the §4.1 outage, which interrupted one Qwen3 stability run (it
was discarded and re-run in full), and the fact that all evidence comes from
contiguous windows on one day rather than a long-duration soak.

---

## 16. Throughput (Step 16)

Measured only after semantic testing, from llama.cpp's own `timings`, which keep
decode and prefill separate. **Generation tok/s and prefill tok/s are never
combined** — the Gate 2.3 metric-definition error is structurally avoided, and
`m1_throughput.py` prints no bare "tok/s".

### 16.1 Strict runs (primary), n = 27 per row

| Metric | Qwen3-1.7B | Coder-1.5B |
|---|---:|---:|
| **GENERATION tok/s** mean | **50.84** | **58.24** |
| median | 49.41 | 50.90 |
| min / max | 48.18 / 67.26 | 46.59 / 80.84 |
| sd / **CV** | 4.59 / **9.0%** | 10.74 / **18.4%** |
| **PREFILL tok/s** mean | 429.41 | 452.48 |
| prompt tokens mean | 101.6 | 98.3 |
| generated tokens mean | 68.5 | 39.4 |
| **END-TO-END** wall s mean / median / max | 1.655 / 1.07 / 8.92 | 1.016 / 0.84 / 2.64 |

### 16.2 Stability runs (n = 81 per row)

| Metric | Qwen3-1.7B | Coder-1.5B |
|---|---:|---:|
| GENERATION tok/s mean | 44.46 | 68.27 |
| median | 42.23 | 49.94 |
| sd / CV | 6.59 / **14.8%** | 23.95 / **35.1%** |
| END-TO-END wall s mean | 1.76 | 0.83 |

### 16.3 A metric caveat that must not be misread

In the **relaxed and stability** runs the reported `prompt_n` collapses (mean 34.5
and 2.4 tokens) because llama.cpp's **prompt cache** reuses the already-evaluated
prefix. **Prefill tok/s from repeated runs is therefore not a true prefill
measurement** and is not comparable to the strict first-pass figure. The strict run
is the only clean prefill measurement in this report, and it is the one quoted in
§16.1. The HP evidence shows the same effect (HP stability prefill 42.72 vs HP
strict 84.86).

### 16.4 Reading these numbers honestly
## 17. HP vs M1 Comparison (Step 17)

**Every HP value below is read from the certified Gate 1 report. HP was not
re-run.** Machine-readable: `inference-lab/m1-aux-worker-gate2/HP_VS_M1.json`.

| Metric | HP Qwen3 | **M1 Qwen3** | HP Coder-1.5B | **M1 Coder-1.5B** |
|---|---:|---:|---:|---:|
| **Correctness** | 16/27 (59.3%) | **14/27 (51.9%)** | 15/27 (55.6%) | **15/27 (55.6%)** |
| **Critical-error rate** | 25.0% (9/12) | **33.3% (8/12)** | 50.0% (6/12) | **50.0% (6/12)** |
| Code understanding (A) | 1/5 | **1/5** | 3/5 | **3/5** |
| Code generation (B) | 2/3 | **2/3** | 1/3 | **1/3** |
| Debugging (C) | 4/6 | **3/6** | 2/6 | **2/6** |
| Reasoning (D) | 1/4 | **0/4** | 3/4 | **3/4** |
| Structured validity (E) | 2/3 | **2/3** | 2/3 | **2/3** |
| Context robustness (F) | 3/3 | **3/3** | 2/3 | **2/3** |
| Verification (G) | 3/3 | **3/3** | 2/3 | **2/3** |
| **Unsupported claims** | 0 | **0** | 1 | **1** |
| **Peak RSS** | 1990.2 MB | **1909.1 MB** | 1657.4 MB | **1344.2 MB** |
| **Generation tok/s** (mean) | 26.50 | **50.84** | 38.66 | **58.24** |
| Generation CV | 18.4% | **9.0%** | 33.8% | **18.4%** |
| **End-to-end latency** (mean) | 4.477 s | **1.655 s** | 2.036 s | **1.016 s** |
| **Stability** — errors / crashes | 0 / 0 | **0 / 0** | 0 / 0 | **0 / 0** |
| Stability — inconsistent items | 2 of 27 | **0 of 27** | 0 of 27 | **0 of 27** |
| Required runtime flag | `--reasoning off` | **`--reasoning off`** | none | **none** |

### 17.1 Items that changed verdict

| Model | Failed only on M1 | Failed only on HP |
|---|---|---|
| **Qwen3-1.7B** | **`C1`, `D1`** | none |
| **Qwen2.5-Coder-1.5B** | **none** | **none** |

**Qwen2.5-Coder-1.5B is reproducible across two completely different CPU
architectures** (x86-64 Ryzen and ARM64 Apple M1), at the same quantization, on the
same llama.cpp source commit, under Metal versus CPU. **No item verdict moved in
either direction.**

**Qwen3-1.7B moved on exactly two items**, one of which (C1) is a broken item.

---

## 18. Portability Analysis (Step 18)

| Dimension | Qwen3-1.7B | Qwen2.5-Coder-1.5B |
|---|---|---|
| **Same GGUF works?** | **YES** — byte-identical, hashed on M1 | **YES** — byte-identical, hashed on M1 |
| **Same quantization works?** | **YES** — Q4_K_M loads and serves on ARM64/Metal | **YES** — Q4_K_M loads and serves on ARM64/Metal |
| **Same tokenizer behaviour?** | **YES** — same file; prompt/generated token counts are consistent across hosts | **YES** |
| **Same prompt template?** | **YES** — same GGUF, same `--jinja`/stock template | **YES** |
| **Same runtime?** | **YES** — same llama.cpp commit `b29c606e2`, same version string `0.4.1-dev (build 10964)`; different binary, as it must be | **YES** |
| **Same required flags?** | **YES — `--reasoning off` is required on M1 exactly as on HP** | **YES — no special flag on either host** |
| **Same semantic behaviour?** | **NO** — 2 items changed (C1 defective, D1 under-specified) | **YES — identical on all 27 items** |
| **Same structured-output behaviour?** | **YES** — E 2/3, same failing item | **YES** — E 2/3, same failing item |
| **Same context behaviour?** | **YES at the qualified 2048 regime** (F 3/3) | **YES at the qualified 2048 regime** (F 2/3) |

### 18.1 The Qwen3 `--reasoning off` finding, restated precisely

**The flag requirement is identical on HP and M1.** This is now a two-host
measurement, not a single-host observation. It is therefore recorded as a
**candidate portability requirement**, carried forward unchanged into any future
deployment: *Qwen3-1.7B must be started with `--reasoning off`, or it returns
empty content behind HTTP 200.*

### 18.2 Differences deliberately NOT normalised away

* **Qwen3 lost 2 items on M1.** Not averaged out, not attributed to noise, not
  hidden in a mean. §12.3 and §12.4 name the two items and why one of them is a
  broken item and the other a weak item.
* **Metal vs CPU.** The throughput difference is reported as a machine difference,
  not a model difference (§16.4).
* **The 8.3-point critical-error increase for Qwen3 is reported as measured.**
* **The DHCP address change and the reboot are reported**, not smoothed over.

### 18.3 Portability risk ranking, updated for M1

1. **`--reasoning off` — unchanged, and now two-host confirmed.** Highest
   operational risk because the failure is silent.
2. **Context length vs 8 GB RAM — new, and now the top resource risk on this
   host.** `-c 32768` took Qwen3 to 3591 MB. Stay at the qualified 2048 unless
   memory is re-measured.
3. **Coder's bare-`except:` blindness and "NONE" claim — unchanged.** Reproduced
   exactly on a second architecture, so it is a property of the model, not the
   hardware.
4. **Qwen3's D-category weakness — unchanged and worse on M1** (0/4 vs 1/4).
5. **Tokenizer/context budget constants** carried from Gate 2.2/2.3 were **not**
   reused; all M1 figures were re-measured.

---



* **Coder is faster on generation (58.24 vs 50.84 tok/s) and ~40% lower
  end-to-end latency (1.016 s vs 1.655 s).**
* **Qwen3 is markedly steadier**: CV **9.0% vs 18.4%** on strict and **14.8% vs
  35.1%** on stability. For a worker shared by several orchestrator tasks,
  predictable latency is worth more than a 15% decode-speed edge.
* **M1 is far faster than the HP for both models** — Qwen3 50.84 vs 26.50 tok/s
  (1.9x), Coder 58.24 vs 38.66 tok/s (1.5x). These are Metal figures against HP
  CPU figures. **They are not evidence that either model "improved"; they are
  evidence that the HP numbers were machine-bound**, exactly as the HP report
  warned. No causal attribution beyond that is claimed.
* **Speed is not the objective.** The retired HP baseline was the fastest model on
  the HP and scored 5/27. Nothing here changes that lesson.

---








## 19. Candidate Dispositions and Decision Rule (Steps 19-20)

### 19.1 The decision rule, applied in order

| # | Criterion | Qwen3-1.7B | Coder-1.5B | Winner |
|---:|---|---|---|---|
| 1 | **Semantic correctness** | 14/27 (51.9%) | **15/27 (55.6%)** | **Coder** (+1 item) |
| 2 | **Critical-error rate** | **33.3%** (8/12) | 50.0% (6/12) | **Qwen3** (−16.7 pts) |
| 3 | **Engineering usefulness** (verification G, context F) | **G 3/3, F 3/3, 0 unsupported claims** | G 2/3, F 2/3, 1 unsupported claim | **Qwen3** |
| 4 | **Stability** | 0 errors, **0 inconsistent**, CV 9.0% | 0 errors, 0 inconsistent, CV 18.4% | **Qwen3** |
| 5 | **Memory safety** | 1397.5 / peak 1909.1 MB | **1223.3 / peak 1344.2 MB** | **Coder** (−565 MB peak) |
| 6 | **Context behaviour** | 3/3 at 2048; missed ~2K needle | 2/3 at 2048; 4/4 needle | **Qwen3** (at 2048) |
| 7 | **Latency** | 1.655 s | **1.016 s** | **Coder** |
| 8 | **tok/s** | 50.84 | **58.24** | **Coder** |

**On criterion 1 the backup leads. On criterion 2 the primary leads.** The gate
forbids letting raw speed override materially worse critical-error behaviour —
and Coder is *not* materially worse on critical errors; it is **materially better
(50.0% vs 33.3%)**, while trailing by a single item (3.7 points) on raw
correctness. The gate also forbids declaring Qwen3 superior merely because it was
the HP candidate. Both cautions are respected.

**The tie-breaker is criterion 3, and it is the one the HP gate itself used.**
The HP gate chose Qwen3 over Coder on exactly this basis: Coder answered "NONE"
on a review task where two real defects existed, and missed a planted defect
while proposing a repair that still hid a bug. **On the M1 that failure is not
machine-specific — it reproduced identically on an ARM64 host.** For a worker
whose role is critic/reviewer, a model that confidently asserts "no defects"
where defects exist is more damaging than a model that misses one ambiguous
reasoning item. Qwen3 made **zero unsupported claims** on the M1.

Criterion 1's 1-item margin is also the weaker signal: on a 27-item suite a
single item is 3.7 points, well inside the noise of a suite this size. Criterion
2's 16.7-point gap on 12 items is the larger signal, and criterion 3 is a
qualitative difference, not a count.

### 19.2 Dispositions

#### `Qwen3-1.7B` Q4_K_M — **M1 QUALIFIED WITH CONDITIONS**

| Property | Value |
|---|---|
| M1 correctness | 14/27 (51.9%) (HP 16/27) |
| M1 critical-error rate | 33.3% (8/12) (HP 25.0%) |
| M1 verification / context | **G 3/3, F 3/3, 0 unsupported claims** |
| M1 stability | 81 requests, **0 errors**, **0 inconsistent items** |
| M1 peak RSS | 1909.1 MB at `-c 2048` |
| M1 generation | 50.84 tok/s mean, CV 9.0% |
| AutoForge canonical path | **verified**, schema-valid, CE + Compaction ON |
| **Condition 1** | **Must be served with `--reasoning off`.** Two-host confirmed. |
| **Condition 2** | **Operate at `-c 2048`.** 32 K costs 3591 MB on an 8 GB host. |
| **Condition 3** | Not a replacement for the M6 authority model. D 0/4 on M1. |

#### `Qwen2.5-Coder-1.5B-Instruct` Q4_K_M — **M1 QUALIFIED**

| Property | Value |
|---|---|
| M1 correctness | **15/27 (55.6%) — identical to HP, all 27 verdicts reproduced** |
| M1 critical-error rate | 50.0% (6/12) — identical to HP |
| M1 stability | 81 requests, **0 errors**, **0 inconsistent items** |
| M1 peak RSS | **1344.2 MB** (lowest of any candidate on any host) |
| M1 generation | 58.24 tok/s mean, CV 18.4% |
| AutoForge canonical path | **verified**, schema-valid, CE + Compaction ON |
| Required runtime configuration | **none** — stock chat template |
| **Standing condition** | Not suitable as a *sole* critic/reviewer: it asserts "NONE" where two real defects exist (G1), misses the bare-`except:` defect (C6), and stops at the `None` distractor (F3). **A property of the model, now confirmed on two architectures.** |

### 19.3 What this gate does and does not establish

**Established:** an **HP + M1 validated** pair. Both candidates are viable on two
of the three target machines under identical methodology, and one
(Qwen2.5-Coder-1.5B) reproduced its result exactly across two CPU architectures.

**NOT established:** the final common auxiliary worker. **M6 was not tested and
must not be assumed.** Gate 3 must test M6 before any global selection, and the
M6 result may reorder these two.

---

## 20. Limitations (Step 20)

Stated explicitly; none is worked around silently.

1. **Suite size.** 27 items. The 1-item (3.7-point) correctness gap between the
   two candidates is **within the noise of a suite this size**. The decision rests
   on the critical-error signal (12 items, 16.7-point gap) and on the qualitative
   verification difference. **No confidence interval is claimed and none should
   be inferred.**
2. **Two-machine result, not three.** M6 is untested.
3. **C1 is a defective item** inherited from the HP suite (§12.3). It was not
   edited, so it continues to inject noise into the C category on both machines.
4. **D1 is under-specified** (§12.4) — no dependency edges are given.
5. **Prompt sensitivity.** A reworded paraphrase of the F items produced different
   answers (§13.1). The F results reproduce only for the exact certified
   phrasing, which is a real fragility for a worker that will see arbitrary
   real-world prompts.
6. **Context beyond 2,048 is not certified.** The extension experiment reached
   ~20 K real prompt tokens and is **not** a 32 K claim. Neither model was tested
   at its declared 32,768.
7. **Prefill tok/s is only trustworthy on first-pass (strict) runs** (§16.3);
   repeated runs are distorted by llama.cpp prompt caching.
8. **Metal vs CPU** is an unavoidable platform difference between the hosts.
   Throughput comparisons across machines are like-for-like at the *configuration*
   level, not at the hardware level.
9. **Single day, contiguous windows.** No long-duration soak. The §4.1 outage
   bounds the stability evidence.
10. **The M1 had 508.62 MB of swap already in use** at capture, so "free RAM"
    figures are headroom, not a clean baseline.
11. **`adapter.healthy` returned `false`** in both canonical-path probes while the
    actual runtime call succeeded and returned schema-valid content. Recorded as
    observed; **no cause is claimed.** It should be investigated before any
    production promotion.
12. **No model-as-judge evidence exists anywhere** — deliberately, since every
    item admits a deterministic checker. This strengthens determinism but means no
    qualitative "usefulness" judgement is quantified.
13. **A near-miss artifact exists** (`f530705d…`, a same-named 1.5B GGUF on the
    control host). It was rejected, but it shows filename-based model identity is
    unsafe and hash verification is not optional.
14. **The M1 changed IP address mid-gate** (§3) and rebooted once (§4.1).

---

## 21. Reproducibility (Step 21)

### 21.1 Harness and evidence layout

| Path | Contents |
|---|---|
| `inference-lab/m1-aux-worker-gate2/items.py` | certified 27-item bank (**hash-identical to HP**) |
| `inference-lab/m1-aux-worker-gate2/eval_suite.py` | deterministic checkers (**hash-identical to HP**) |
| `inference-lab/m1-aux-worker-gate2/selftest_checkers.py` | harness self-test (**hash-identical to HP**) |
| `inference-lab/m1-aux-worker-gate2/run_eval.py` | suite runner (**hash-identical to HP**) |
| `inference-lab/m1-aux-worker-gate2/m1_build_llama.sh` | reproducible llama.cpp build at `b29c606e2` |
| `inference-lab/m1-aux-worker-gate2/m1_fetch_models.sh` | hash-verified model acquisition |
| `inference-lab/m1-aux-worker-gate2/m1_collect_env.sh` | M1 environment capture |
| `inference-lab/m1-aux-worker-gate2/m1_start_server.sh` | server launch + load/memory evidence |
| `inference-lab/m1-aux-worker-gate2/m1_settled_resource.sh` | settled-RSS measurement |
| `inference-lab/m1-aux-worker-gate2/m1_resource_monitor.sh` | peak-RSS / swap / memory sampler |
| `inference-lab/m1-aux-worker-gate2/m1_resource_run.sh` | instrumented run driver |
| `inference-lab/m1-aux-worker-gate2/m1_run_all_evals.sh` | strict + relaxed + stability driver |
| `inference-lab/m1-aux-worker-gate2/reasoning_mode_probe.py` | Step 4 Arm A / Arm B |
| `inference-lab/m1-aux-worker-gate2/context_probe.py` | Step 9 Part 1 (certified) / Part 2 (extension) |
| `inference-lab/m1-aux-worker-gate2/autoforge_path_probe.py` | Step 10 canonical path (**differs from the HP probe only in two labels**) |
| `inference-lab/m1-aux-worker-gate2/m1_scorecard.py` | per-category scorecard → `SCORECARD.json` |
| `inference-lab/m1-aux-worker-gate2/m1_hp_vs_m1.py` | cross-machine table → `HP_VS_M1.json` |
| `inference-lab/m1-aux-worker-gate2/m1_throughput.py` | labelled throughput → `THROUGHPUT.json` |
| `inference-lab/m1-aux-worker-gate2/m1_critical_detail.py` | per-item failure characterisation |
| `inference-lab/m1-aux-worker-gate2/m1_rollup.py` | single-block roll-up of every headline number |
| `inference-lab/m1-aux-worker-gate2/evidence/` | all raw evidence, indexed by `evidence/README.md` |
| `inference-lab/m1-aux-worker-gate2/download.log`, `build.log` | hash verifications and build transcript |

### 21.2 M1 working directory

Everything ran in `~/autoforge-m1-gate2/` on the M1 (`llama.cpp/` build,
`models/`, `evidence/`, run logs). No AutoForge source file on the M1 or the M6
control host was written at any point.

### 21.3 Re-running

```bash
# 1. harness self-test — MUST exit 0 before any scoring
cd inference-lab/m1-aux-worker-gate2 && python3 selftest_checkers.py

# 2. reproduce the runtime (same commit as the HP gate)
bash m1_build_llama.sh          # -> build.log

# 3. byte-exact models (hard-fails on hash mismatch)
bash m1_fetch_models.sh         # -> download.log

# 4. environment, then serve, then score
bash m1_collect_env.sh
./m1_start_server.sh <model.gguf> <label> 19700 off 2048 4
bash m1_run_all_evals.sh <model.gguf> <label> 19700

# 5. aggregate
python3 m1_scorecard.py && python3 m1_hp_vs_m1.py && python3 m1_throughput.py
```

---
## 22. Repository Safety (Step 18) and Final Verdict

### 22.1 Repository state

```
$ git status --short
?? Cline_TaskComplete_Hook_SUMMARY.md      (pre-existing)
?? ENHANCED_HOOK_SUMMARY.md                (pre-existing)
?? docs/inference-lab/                     (HP gate + THIS gate's report)
?? gate-2.3-power-validation/               (pre-existing)
?? gate-2.3-reconciliation/                 (pre-existing)
?? inference-lab/                           (HP gate + THIS gate's harness/evidence)
?? pytest.ini                               (pre-existing)

$ git diff --stat
(empty - no tracked file modified)

$ git diff --cached --stat
(empty - nothing staged)

$ git rev-parse HEAD
238c6bc8361a72c831ff6c23e80af678f286cba9
```

**HEAD is unchanged at `238c6bc`.** No commit, no push, no stash, no reset, no
history modification. All new material is confined to the untracked
`inference-lab/` directory and `docs/inference-lab/`. **No AutoForge source file
was modified, so nothing needed to be reverted.**

### 22.2 Frozen systems — verified untouched

Context Engineering, Context Compaction, 18-J, 18-K, Kernel, Scheduler, Execution
Engine, Model Router production policy, M6 authority model, HP worker
configuration, production routing, provider architecture, certified
configuration, AutoForge Brain and Full-System Certification were **not
modified**. The canonical-path probe constructed the system in a **temporary
workspace** and supplied the runtime endpoint only through the documented
`AUTOFORGE_LOCAL_RUNTIME_URL` override; both probe evidence files record
`production_config_modified: false`.

**No Ollama was installed or used. No cloud inference was introduced. No M6
machine was contacted, configured or tested.**

### 22.3 Regression check

```
$ .venv/bin/python -m pytest packages/execution/tests/test_context_compaction.py \
                      packages/execution/tests/test_context_rollout.py -q
95 passed, 102 warnings in 0.55s
```

Identical to the HP Gate 1 result.

### 22.4 Final verdict

| Candidate | HP Gate 1 | **M1 Gate 2 verdict** |
|---|---|---|
| **Qwen3-1.7B Q4_K_M** | Qualified candidate | **M1 QUALIFIED WITH CONDITIONS** |
| **Qwen2.5-Coder-1.5B-Instruct Q4_K_M** | Qualified backup | **M1 QUALIFIED** |

**Both candidates are validated on HP + M1 under identical, deterministic,
hash-verified methodology, with no model-as-judge anywhere.**

**This gate does NOT declare the final common auxiliary worker.** It establishes
an *HP + M1 validated* candidate set and nothing more. **M6 remains untested**,
and Gate 3 must test M6 before any global selection is made. The M6 result may
reorder these two candidates.

**The HP candidate did not collapse on the M1, but neither did it transfer
unchanged.** Qwen3-1.7B remains viable and still uniquely strong where it
matters most for a reviewer — perfect context/distractor robustness, perfect
verification, zero unsupported claims, perfect repeatability — but it carries a
hard `--reasoning off` deployment requirement, lost two items (one of them a
broken benchmark item), and its critical-error rate rose from 25.0% to 33.3%.
**Qwen2.5-Coder-1.5B transferred perfectly** and is the better-behaved
deployment: no special flag, lowest memory, fastest, and a result that
reproduced item-for-item across two CPU architectures.

**No production promotion occurred. No routing, allocation or certified
configuration was changed. No commit was made.**

---

*Gate 2 of 3 complete — M1 ONLY. Gate 3 (M6) has not begun.*



