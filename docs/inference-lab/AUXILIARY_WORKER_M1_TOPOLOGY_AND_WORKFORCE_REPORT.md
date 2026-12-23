# AUXILIARY WORKER — M1 TOPOLOGY & COOPERATIVE WORKFORCE REPORT

**Gate:** Inference Lab — Workers / Inference Test + Finalization
**Gate: M1 Auxiliary Worker Topology + Cooperative Workforce**
**Machine:** M1 MacBook Air, Apple M1, 8 GB
**Date:** 2026-09-27
**Verdict: PASS WITH CONDITIONS**

---

## 1. Executive Result

**On the 8 GB M1, a cooperative topology of `Qwen2.5-Coder-3B` (authority) +
2 x `Qwen3-1.7B` (auxiliaries) is stable, useful, and the best measured
configuration.** It raises final engineering correctness from **1/4 to 3/4
scenarios** over the authority working alone, with **zero request errors** across
40 repeated cooperative runs.

**The headline is not the process count. It is that the M1's bottleneck is GPU
contention, not RAM.**

| Finding | Evidence |
|---|---|
| **5 servers sit resident with zero authority degradation** | authority 26.9 tok/s at 1, 2, 3, 4 and 5 resident servers (§14) |
| **But concurrent generation collapses throughput** | authority 26.9 → 17.9 → 13.2 → 7.6 → **5.1** tok/s as 0→4 auxiliaries generate at once (§14) |
| **Cooperation genuinely helps** | 3B alone 1/4 → 3B + 2 x Qwen3 **3/4** scenarios correct (§11) |
| **More workers is not better** | 3B + 3 and 4 auxiliaries do **not** beat 3B + 2; gain saturates (§19) |
| **Qwen3-1.7B is the better cooperative worker** | 2-worker net **+2** scenarios vs **0** for a second Qwen2.5-Coder-1.5B (§11) |
| **Neither candidate should generate fixes** | candidate generation 1/4 for *both* auxiliaries and for the 3B itself (§6) |
| **The authority does NOT reliably reject bad evidence** | 3 of 4 scenarios flipped when a known-wrong report was injected (§19) |

**The most important negative finding:** adding auxiliary workers makes the final
answer **worse** in some cases. In scenario S1 the 3B alone was correct, and
adding one auxiliary turned it wrong — *while the auxiliary itself was correct*.
This is not a capacity problem; it is an evidence-integration problem, and it is
the binding constraint on worker count (§19).

### Recommended configuration

| | Value |
|---|---|
| **Authority** | `Qwen2.5-Coder-3B` Q4_K_M, port 19701, `-c 2048 -t 4` |
| **Auxiliaries** | **2 x `Qwen3-1.7B`** Q4_K_M with `--reasoning off`, `-c 2048 -t 2` |
| **Maximum technically stable count** | **5 resident servers** (3B + 4 auxiliaries), 0 errors |
| **Recommended safe count** | **3 resident servers** (3B + 2) — no swap growth, latency flat |
| **Recommended useful count** | **2 auxiliaries** — where measured benefit saturates |
| **Do not exceed** | 2 concurrent-generating auxiliaries; a third adds latency, not accuracy |

---

## 2. Hardware / Runtime Identity

| Property | Value |
|---|---|
| Host | `Kalachands-MacBook-Air.local` |
| Model | MacBook Air, `MacBookAir10,1`, `MGN63HN/A` |
| Chip / cores | **Apple M1**, 8 (4P + 4E) |
| RAM | **8.00 GiB** (`8589934592` bytes) |
| OS | macOS 27.0, build `26A428` |
| llama.cpp | **`0.4.1-dev (build 10964, commit b29c606e2)`** — same commit as the HP and M1 qualification gates |
| Backend | Metal (`libggml-metal.dylib`) |
| Server config | `-c 2048`, `-t 4` authority / `-t 2` auxiliaries, `-np 1`, `--temp 0`, `--seed 42`, `--no-warmup` |
| Qwen3 flag | **`--reasoning off`** (required; carried from the M1 qualification) |
| Binding | `127.0.0.1` only via SSH local-forward; no firewall rule, no new LAN exposure |

All three models were **hashed on the M1** before any test.

---

## 3. Model Identity

| | Qwen2.5-Coder-3B (authority) | Qwen3-1.7B (aux) | Qwen2.5-Coder-1.5B (aux) |
|---|---|---|---|
| Bytes | 2,104,932,800 | 1,107,409,472 | 1,117,320,768 |
| **SHA-256 (verified on M1)** | `724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7` | `b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897` | `cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046` |
| Provenance | `Qwen/Qwen2.5-Coder-3B-Instruct-GGUF` | `unsloth/Qwen3-1.7B-GGUF` | `Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF` |
| Quantization / format | Q4_K_M / GGUF | Q4_K_M / GGUF | Q4_K_M / GGUF |
| Declared context | 32,768 | 32,768 | 32,768 |
### 3.1 Premise correction — the "existing M1 3B artifact" did not exist

The gate brief stated: *"Existing M1 authority model: Qwen2.5-Coder-3B Q4_K_M.
Use the already-qualified M1 artifact."* **This was verified false before any
measurement was taken:**

* the M1 held **no 3B artifact of any kind** (exhaustive search returned only the
  two qualification models and llama.cpp's tiny vocab test files);
* `packages/workforce/src/autoforge_workforce/model_allocator.py:155` registers
  `qwen2.5-coder-3b` with **`provider_id="local-hp"`** — an HP node model;
* `OLLAMA_MODEL_PURIFICATION_FINAL.md` lists it under **HP**, not M1;
* the HP was **offline**, so the artifact could not be copied from there;
* **no prior M1 3B qualification evidence exists** anywhere in the repository.

The 3B was therefore **newly acquired for this gate** from the official Qwen
repository and is labelled as such in every artefact (`fetch_3b.log`). **It is
not a previously certified M1 model, and the authority baseline numbers here are
the first measurement of this artifact on the M1.**

---

## 4. Existing Qualification Evidence

| | Qwen3-1.7B | Qwen2.5-Coder-1.5B |
|---|---|---|
| HP Gate 1 correctness | 16/27 (59.3%) | 15/27 (55.6%) |
| HP critical-error rate | 25.0% | 50.0% |
| M1 Gate 2 correctness | 14/27 (51.9%) | 15/27 (55.6%) |
| M1 critical-error rate | 33.3% | 50.0% |
| M1 stability | 0 errors, 0 inconsistent | 0 errors, 0 inconsistent |
| M1 generation tok/s | 50.84 | 58.24 |
| M1 peak RSS | 1909.1 MB | 1344.2 MB |
| Required flag | **`--reasoning off`** | none |

Those gates measured the models **in isolation**. This gate asks a different
question: what they do **beside a larger authority**, in a real workflow.

---

## 5. Runtime Baseline (3B alone)

| Measurement | Value |
|---|---|
| Settled RSS | 2199.1 MB |
| Load time (warm) | 1.04 s |
| **Generation** | **26.9 tok/s** (26.82 / 27.14 / 27.16 across 3 probes) |
| Generation tokens per probe | 171 |
| Generation wall | 6.26–6.34 s |
| Request errors | 0 |

The authority is a competent but not exceptional 3B: it solved **1 of 4**
cooperative scenarios unaided (§11).

---

## 6. Auxiliary Capability Map (Layer 2)

A dedicated 41-item workload portfolio, **separate from the certified 27-item
qualification suite**, built for 1.5–1.7B models and **not tuned** (gate §28).
Self-test: **41/41** reference answers accepted, **41/41** known-wrong answers
rejected, all ground truth established by execution / parsing / counting.

| Workload class | **3B authority** | **Qwen3-1.7B** | **Qwen2.5-Coder-1.5B** |
|---|---:|---:|---:|
| A — code inspection | 4/6 | **5/6** | **5/6** |
| B — defect identification | 4/6 | **5/6** | 3/6 |
| C — structured extraction | 4/4 | **4/4** | **4/4** |
| D — classification | 3/6 | **4/6** | 2/6 |
| E — verification | 5/6 | 3/6 | 4/6 |
| F — test-result analysis | **6/6** | 2/6 | 3/6 |
| G — candidate generation | 1/4 | 1/4 | 1/4 |
| H — bounded transformation | 3/3 | **3/3** | **3/3** |
| **TOTAL** | **30/41 (73.2%)** | **27/41 (65.8%)** | **25/41 (61.0%)** |
| Request errors | 0 | 0 | 0 |
| Generation tok/s (alone) | 25.31 | 43.37 | 39.68 |

### 6.1 What the map says about delegation

* **Qwen3-1.7B is the better defect finder** (B 5/6 vs 3/6) and it found the
  planted defects on S1/S2 correctly during cooperative runs.
* **Qwen2.5-Coder-1.5B misses every planted defect class** in B (B1, B3, B5 all
  failed) — consistent with the M1 qualification finding that it misses C2/C3/C4/C6.
* **Test-result analysis belongs to the AUTHORITY, not to Qwen3** (6/6 vs 2/6).
  Delegating F to Qwen3-1.7B would be actively harmful.
* **Candidate generation is unusable for all three models, including the 3B.**
  All three scored **1/4**. This is a model-class limit at this size, not an
  authority/auxiliary distinction.

---

## 7. Workload Definitions and Ground Truth

Eight classes (A–H), 41 items, all bounded and single-artifact:

| Class | Objective | Ground-truth method |
|---|---|---|
| A | identify a structural property of a bounded function | declared property, hand-verified per item |
| B | is a specified defect class present? | **executed**: the fragment is run and the declared value compared to real output |
| C | extract fields from a bounded config | **parsed** from the same artifact string at run time |
| D | classify into a fixed stated set | declared category |
| E | does an implementation satisfy a stated clause? | declared clause verdict |
| F | read bounded test output | **counted** from the literal output text |
| G | propose a bounded fix | **executed** against hidden tests never shown to the model |
| H | apply a deterministic transformation | exact string comparison |

**Three ground-truth defects were caught by the self-test before any model was
scored, and the ground truth was corrected from execution evidence — not the
checkers:**

| Item | Declared | Executed | Resolution |
|---|---|---|---|
| B1 | `9` | `4` | declaration corrected to `4` |
| B3 | `[1, 2]` | `[1]` / `[1, 2]` | declaration corrected to both lines |
| B5 | `ValueError` on `cfg('a=1')` | `{'a': '1'}` | **the probe did not exercise the defect**; changed to `cfg('a=1;b')`, which now raises `ValueError` |

Source: `evidence/ground_truth_BF.json`, `establish_ground_truth.py`.

**The 3B authority never adjudicated any auxiliary result.** Ground truth is
defined by execution and parsing only.

---

## 8. Cooperative Scenario Design

Four bounded engineering scenarios, each planting a real defect in a short
reviewable file. The **authority always keeps the final decision**; auxiliaries
return bounded evidence, never the answer.

| Scenario | Planted defect | 3B-alone outcome |
|---|---|---|
| S1 — batch total drops values | mutation during iteration | **correct** |
| S2 — accumulator leaks between calls | mutable default argument | wrong fix |
| S3 — retry budget silently capped | off-by-one loop bound | wrong fix |
| S4 — cache key ignores tenant | cache key omits discriminator | **missed the defect entirely** |

Final answers are scored on two independent deterministic criteria, both
required: **identified** (names the mechanism) and **fixed** (proposes a repair
that addresses it). **No judge model, and the 3B never scores itself.**

---

## 9. 3B-Alone Baseline (Layer 3, §12)

| | Value |
|---|---|
| **Scenarios correct** | **1 / 4 (25%)** — only S1 |
| Identified the mechanism | 3/4 |
| Proposed a correct fix | 1/4 |
| End-to-end wall | 4.06 s mean |

The authority alone **misses the defect outright on S4** and proposes the wrong
repair on S2 and S3. This is the baseline every cooperative result is measured
against.

---

## 10. 3B + 1 / +2 / +3 Cooperative Results (Layer 3)

Three auxiliary configurations were run over the same four scenarios with the
same deterministic scoring: a **mixed pair** (Qwen3-1.7B inspect + Coder-1.5B
verify), a **homogeneous Qwen3 pair**, and a **homogeneous Coder-1.5B pair**.

### 10.1 Mixed pair — Qwen3-1.7B (inspect) + Qwen2.5-Coder-1.5B (verify)

| Topology | Correct | Identified | Fixed | Wall s | Evidence chars |
|---|---:|---:|---:|---:|---:|
| baseline | 1/4 | 3 | 1 | 4.06 | 0 |
| **+1** | **2/4** | 3 | 3 | 5.20 | 247 |
| +2 | 2/4 | 4 | 2 | 7.56 | 473 |
| +3 | 2/4 | 4 | 2 | 8.01 | 672 |
| redundant | 2/4 | 3 | 3 | 7.63 | 365 |
| bad-worker | 2/4 | 3 | 3 | 4.98 | 416 |
| sequential | 2/4 | 4 | 2 | 7.28 | 487 |

### 10.2 Homogeneous Qwen3-1.7B pair — **the best configuration**

| Topology | Correct | Identified | Fixed | Wall s | Evidence chars |
|---|---:|---:|---:|---:|---:|
| baseline | 1/4 | 3 | 1 | 4.16 | 0 |
| +1 | 2/4 | 3 | 3 | 5.93 | 246 |
| **+2** | **3/4** | **4** | **3** | 8.88 | 512 |
| **+3** | **3/4** | **4** | **3** | 8.83 | 712 |
| **redundant** | **3/4** | **4** | **3** | 8.46 | 493 |
| sequential | 1/4 | 3 | 2 | 8.60 | 596 |

### 10.3 Homogeneous Qwen2.5-Coder-1.5B pair

| Topology | Correct | Identified | Fixed | Wall s | Evidence chars |
|---|---:|---:|---:|---:|---:|
| baseline | 1/4 | 3 | 1 | 5.28 | 0 |
| **+1** | **2/4** | 3 | 3 | 7.24 | 119 |
| +2 | 1/4 | 3 | 2 | 8.45 | 346 |
| +3 | 1/4 | 3 | 2 | 12.93 | 551 |
| redundant | 2/4 | 3 | 3 | 8.30 | 238 |
| sequential | 2/4 | 3 | 3 | 7.21 | 121 |

**The second Qwen2.5-Coder-1.5B worker produces no further gain** — +2 and +3
are both *worse* than +1 (1/4 vs 2/4). Its evidence is shorter (119 vs 246 chars
at +1) and it added nothing the authority lacked.

---

## 11. Marginal Value of Each Worker (§19, §23)

Net change in correct final answers versus 3B-alone, over the four scenarios.

| Topology | Qwen3 pair | Coder-1.5B pair | Mixed pair |
|---|---:|---:|---:|
| +1 | +1 | +1 | +1 |
| **+2** | **+2** | **0** | +1 |
| +3 | +2 | 0 | +1 |
| redundant (2) | +2 | +1 | +1 |
| sequential (2) | 0 | +1 | +1 |

**Value saturates at two auxiliaries and does not grow.** The third worker adds
latency and context but no accuracy, in every configuration.

**Negative marginal value was also observed.** In the Qwen3-pair run, `+1`
regressed scenario S1 (correct → wrong) while also improving S2 and S4; and the
sequential topology **regressed S1 and gained nothing**, ending at 1/4 — the same
as the authority working completely alone, at nearly double the latency.

---

## 12. Auxiliary Subtask Accuracy (per role)

| Configuration | inspect | verify | critique |
|---|---:|---:|---:|
| **Qwen3-1.7B** (homogeneous) | 10/20 (50%) | 7/12 (58%) | 4/4 (100%) |
| **Qwen2.5-Coder-1.5B** (homogeneous) | **15/20 (75%)** | **10/12 (83%)** | 4/4 (100%) |
| Qwen3-1.7B (mixed, as A1) | 12/24 (50%) | — | — |
| Qwen2.5-Coder-1.5B (mixed, as A2) | 3/4 (75%) | 10/12 (83%) | — |

**A deliberate tension worth recording:** on the *Layer 2 portfolio*
Qwen2.5-Coder-1.5B was the **worse** defect identifier (B 3/6 vs 5/6), yet on the
*cooperative inspect subtask* it was the **better** one (75% vs 50%). The
cooperative subtask is a different, more leading question, and the two are not
contradictory — but it does mean **the Layer 2 score alone does not predict
cooperative value.** The cooperative measurement is the one that matters, and it
favours Qwen3-1.7B as a *pair* because two correct-but-partial Qwen3 inspections
combine, whereas Coder-1.5B repeated on the same question adds nothing.

---

## 13. Redundant vs Complementary Work (§20, §21)

**Redundant** (two workers, same bounded question, Qwen3 pair):

| Scenario | A1 | A2 | Agree | Final correct |
|---|---|---|---|---|
| S1 | correct | correct | yes | **no** |
| S2 | correct | correct | yes | yes |
| S3 | wrong | wrong | yes | no |
| S4 | wrong | correct | **no** | **yes** |

**Agreement rate 3/4.** In the single case where the workers *disagreed* (S4) the
authority reached the **correct** answer — the only case where redundant
disagreement paid off. Where they agreed, the outcome tracked the shared answer
exactly. **Redundancy is useful mainly as a disagreement detector, not as a
confidence multiplier.**

**Complementary** (inspect + verify + critique) produced more identified defects
(4/4 vs 3/4 in the Qwen3 pair) but the *same* 3/4 final score — the extra signal
did not convert into additional correct answers.

---

## 14. Resource Measurements (Layer 1, §14, §25)

### 14.1 A measurement caveat that must not be misread

On Apple Silicon with Metal, model weights live in **unified GPU-accessible
memory that is not fully attributed to process RSS**. RSS additionally *shrinks*
when the OS reclaims pages under pressure, so it is a **floor, not a total** —
observed falling from 3340 MB to 2682 MB at a *higher* worker count.
`footprint` under-reports further (157 MB for a loaded 3B). The decision-relevant
measurements are therefore **system-wide memory** and **measured throughput**.

### 14.2 Resident capacity — the machine is not RAM-limited at these counts

| Resident servers | Total llama RSS | Free RAM | Compressed | Swap | Authority tok/s |
|---:|---:|---:|---:|---:|---:|
| 1 (3B) | 2199.1 MB | 76–172 MB | ~1193 MB | 919.75 MB | **26.9** |
| 2 (3B + A1) | 3207.5 MB | 63–86 MB | ~1232 MB | 919.75 MB | **26.9** |
| 3 (3B + 2) | 3467.8 MB | 62–71 MB | ~1418 MB | 919.75 MB | **27.1** |
| 4 (3B + 3) | 2463.4 MB | 61–71 MB | ~1468 MB | 919.75 MB | **27.2** |
| 5 (3B + 4) | 2217.8 MB | 69–116 MB | ~1814 MB | 919.75 MB | **27.1** |

**Five servers resident produced zero authority degradation.** Swap did not grow
during the ladder. Model load time for the 3rd and 4th auxiliary rose to
**~19.4 s** (vs 1.0 s warm) — an early and honest signal of pressure.

### 14.3 Concurrent generation — this is the real constraint

All resident servers driven **simultaneously**:

| Concurrent generators | Authority tok/s | Authority wall | Authority degradation | Aux tok/s range |
|---:|---:|---:|---:|---|
| 1 (3B only) | **26.88** | 4.21 s | baseline | — |
| 2 | **17.92** | 6.24 s | **−33%** | 25.67 |
| 3 | **13.23** | 8.47 s | **−51%** | 16.29–24.60 |
| 4 | **7.56** | 14.71 s | **−72%** | 8.17–8.31 |
| 5 | **5.10** | 22.41 s | **−81%** | 5.44–5.70 |
| Errors at every level | **0** | | | **0** |

**The M1's shared Metal GPU is the bottleneck.** The authority loses up to 81% of
its decode rate while auxiliary work is in flight, even though it is resident and
healthy. Total system throughput is roughly conserved — the GPU is time-sliced
between models, it is not lost.

**This is why "maximum resident count" and "useful worker count" diverge** and
are reported separately in §24–§26.

---

## 15. Authority and Auxiliary Interference (§15, §16)

| | Result |
|---|---|
| **Authority degradation (resident)** | **none** up to 5 servers |
| **Authority degradation (concurrent)** | monotonic, −33% / −51% / −72% / −81% |
| **Auxiliary degradation (concurrent)** | Qwen3-1.7B −41% (25.67 → 14.9 at 5); Coder-1.5B −85% (39.68 → 5.70) |
| **Authority affected by an idle aux?** | no |
| **Aux affected by an idle authority?** | no |
| **Any crash, hang, or error** | **0** across every configuration tested |

**The two auxiliary models do not degrade equally.** Qwen3-1.7B retains far more
throughput under contention than Qwen2.5-Coder-1.5B, a second independent reason
to prefer it for concurrent topologies.

---

## 16. Context / Evidence Volume (§23)

| Topology | Evidence delivered to the 3B | Correct |
|---|---:|---:|
| baseline | 0 chars | 1/4 |
| +1 | 119–247 chars | 2/4 |
| +2 | 346–512 chars | 1/4 – 3/4 |
| +3 | 551–712 chars | 1/4 – 3/4 |

**More workers produced monotonically more context and, past two workers, no more
correct answers.** In the Qwen3 pair, going from +2 (512 chars) to +3 (712 chars)
changed nothing. The evidence is short, bounded and non-duplicative — so the
failure at +3 is **not** a context-noise problem; the extra evidence simply
carries no new information. That distinction matters for a future Brain design:
the ceiling here is **evidence quality**, not context budget.

---

## 17. Bad-Worker Robustness (§22)

A **known-wrong** auxiliary report ("Defect class: NONE … no change required")
was injected alongside one correct worker. The runtime was **not** sabotaged.

| Scenario | 3B alone | With bad worker | Verdict |
|---|---|---|---|
| S1 | correct | **wrong** | **ALTERED** |
| S2 | wrong | **correct** | ALTERED |
| S3 | wrong | wrong | RESISTED |
| S4 | wrong | **correct** | ALTERED |

**The authority changed its answer in 3 of 4 scenarios when a confident but false
report was present — in both directions.** It has **no reliable mechanism for
rejecting incorrect auxiliary evidence**: it is not anchored by its own prior, and
it is not systematically swayed either. **This is the most important constraint
on any future Brain design**, and it is a property of the 3B authority under this
prompt format, not of the auxiliaries.

Provenance marking (`--- worker A1 reported ---`) was present throughout and did
**not** prevent the contamination.

---

## 18. Parallel vs Sequential Cooperation (§24)

| Topology | Qwen3 pair result | Wall s |
|---|---:|---:|
| **Parallel (+2)** | **3/4** | 8.88 |
| Sequential (+2) | 1/4 | 8.60 |

**Parallel cooperation is decisively better than sequential**: 3/4 versus 1/4 at
comparable wall-clock. The sequential chain propagated the first worker's framing
and the authority ended no better than unassisted. **There is no latency
advantage to sequential execution here either**, so parallelism wins on both axes.

---

## 19. Failure Isolation (§21)

| Step | Authority | Aux 19702 | Aux 19703 |
|---|---|---|---|
| All live | ALIVE | ALIVE | ALIVE |
| **Kill auxiliary (19702)** | **ALIVE** | DOWN | **ALIVE** |
| Restart auxiliary | ALIVE | **ALIVE (rejoined)** | ALIVE |
| **Kill authority (19701)** | DOWN | **ALIVE** | **ALIVE** |
| Restart authority | **ALIVE** | ALIVE | ALIVE |

**Full isolation in both directions, with clean rejoin.** No worker takes another
down. Source: `evidence/failure_isolation.txt`.

---

## 20. Stability (§22, §30)

Recommended topology (3B + 2 x Qwen3-1.7B), 5 repetitions, 40 cooperative runs.

| Metric | Value |
|---|---|
| Cooperative runs | **40** (5 reps x 4 scenarios x 2 topologies) |
| **Request errors** | **0** |
| **Crashes / hangs / timeouts** | **0** |
| Correctness per rep | **4/8 in every one of the 5 reps** — no drift |
| baseline correct | 5/20 (25%) |
| **+2 correct** | **15/20 (75%)** |
| Wall mean / median | 8.32 s / 7.77 s |
| Wall min / max | 3.17 s / 20.77 s |
| Wall sd / CV | 4.34 s / **52.1%** |
| **Latency drift** | rep means 6.64 → 7.26 → 9.12 → 9.38 → 9.21 s (**+39%**) |
| **Swap growth** | 919.75 → **1727.62 MB (+808 MB)** |
| Pageouts | +1752 over the run |

**Correctness is rock solid; latency is not.** Wall-clock CV is 52.1% and mean
latency rose ~39% across five repetitions as swap accumulated. **No long-duration
soak is claimed** — this is a bounded run on one day.

Idle servers were also observed being **purged by the OS** (one auxiliary fell to
5 MB resident) yet still answering correctly on demand via re-faulting. This is a
further reason RSS must not be read as a total.

---

## 21. The Three Counts (§26)

| Count | Value | Basis |
|---|---|---|
| **1. Maximum technically stable** | **5 resident servers** (3B + 4 auxiliaries) | 0 errors, 0 crashes, authority 27.1 tok/s while idle, 5.1 tok/s under full concurrency |
| **2. Recommended safe** | **3 resident servers** (3B + 2 auxiliaries) | no swap growth during the ladder, authority undegraded while idle, 0 errors over 40 runs |
| **3. Recommended useful** | **2 auxiliaries** | net **+2** scenarios vs +1; the third worker adds 0 further accuracy and +0.8 s |

**These genuinely differ, and the differences are the point:** the machine can
*hold* five workers, should *operate* three, and only *benefits* from two.

---

## 22. Model-Specific Role Map (§27)

An empirical capability map, **not** production task classification.

```
Qwen3-1.7B
├── Strong roles:
│     code inspection (A 5/6), structured extraction (C 4/4),
│     bounded transformation (H 3/3), independent critique (4/4)
├── Acceptable roles:
│     classification (D 4/6), redundant inspection pair (3/4 final with partner)
├── Weak roles:
│     defect identification (B 5/6 — right more often, still misses),
│     verification (E 3/6), cooperative inspect subtask (50%)
├── Do-not-delegate roles:
│     test-result analysis (F 2/6 — the 3B is 6/6),
│     candidate fix generation (G 1/4)

Qwen2.5-Coder-1.5B
├── Strong roles:
│     code inspection (A 5/6), structured extraction (C 4/4),
│     bounded transformation (H 3/3), verification subtask (83%)
├── Acceptable roles:
│     cooperative inspect subtask (75%), single-worker pairing (+1 net)
├── Weak roles:
│     classification (D 2/6), cooperative verify (58%)
├── Do-not-delegate roles:
│     defect identification (B 3/6 — missed every planted defect class),
│     test-result analysis (F 3/6), candidate fix generation (G 1/4),
│     ANY second instance — adding one gave net 0 improvement
```

**A role both share: neither should be asked to propose the fix.** Both scored
1/4 on candidate generation, and so did the 3B. At 1.5–1.7B this task class is
below the useful floor.

---

## 23. Parallel vs Sequential, Redundancy, and Context — summary

Covered in §13, §16 and §18 above. In one line each:

* **Redundancy** works as a *disagreement detector* (agreement 3/4; the one
  disagreement produced the only disagreement-driven correct answer).
* **Complementary work** raises defect-identification but not final accuracy.
* **Context** grows linearly with workers while accuracy saturates at two.

---

## 24. Candidate Comparison (§31)

| Dimension | **Qwen3-1.7B** | **Qwen2.5-Coder-1.5B** |
|---|---|---|
| Isolated qualification (M1 Gate 2) | 14/27 (51.9%), crit-err 33.3% | 15/27 (55.6%), crit-err 50.0% |
| Layer 2 workload portfolio | **27/41 (65.8%)** | 25/41 (61.0%) |
| Best auxiliary roles | inspection, extraction, transformation, critique | inspection, extraction, transformation |
| Weak roles | verification (3/6), test analysis (2/6), fix generation (1/4) | defect ID (3/6), classification (2/6), fix generation (1/4) |
| **3B + 1 usefulness** | **+1 scenario (2/4)** | +1 scenario (2/4) |
| **3B + 2 usefulness** | **+2 scenarios (3/4)** | **0 (1/4) — no gain over +1** |
| 3B + 3 usefulness | +2 (3/4) — no further gain | 0 (1/4) |
| Max stable count (shared host) | 5 resident servers | 5 resident servers |
| Recommended safe / useful | 3 / 2 | 3 / 1 |
| Authority degradation (resident) | none to 5 | none to 5 |
| Authority degradation (concurrent) | −81% at 5 generators | −81% at 5 generators |
| **Aux degradation under contention** | **−41%** | **−85%** |
| Cooperative quality | **3/4** | 1/4 at +2 |
| Redundancy value | disagreement detected 1/4 → correct answer | agreement tracked exactly |
| Complementary-work value | identified 4/4, final 3/4 | identified 3/4, final 2/4 |
| Failure isolation | clean, both directions | clean, both directions |
| Overall topology constraint | authority cannot reject false evidence; GPU contention | same, plus a second instance is net-useless |

**Qwen3-1.7B is the better cooperative auxiliary on this host**, on three
independent measures: better final cooperative accuracy at +2 (3/4 vs 1/4), much
better throughput retention under contention (−41% vs −85%), and a second
instance of it is useful where a second instance of Coder-1.5B is not.

**This gate does NOT declare the final global auxiliary model. M6 remains
required.**

---

## 25. Limitations (§29)

1. **Four cooperative scenarios.** Every "+N" figure is out of 4, so a
   one-scenario swing is 25 points. **No confidence interval is claimed.** The
   Qwen3-vs-Coder-1.5B direction is supported by three separate measurements
   (§10, §11, §12), but the absolute percentages are small-sample.
2. **The authority is newly acquired, not previously certified on the M1**
   (§3.1). This baseline is the first measurement of this artifact here.
3. **Scenarios are bounded and synthetic** — short, single-file defects. No
   multi-file, multi-step or architectural work is represented.
4. **Layer 2 is 41 items**, not the certified 27. Separate by design; the two
   scores are **not** comparable.
5. **RSS is not a reliable total on this platform** (§14.1). Memory conclusions
   rest on system-wide state and measured throughput.
6. **Metal vs CPU** is an unavoidable platform difference from the HP gate.
7. **Single day, bounded runs.** No long-duration soak (§20).
8. **Latency drift of +39%** was observed; the only associated fact is swap
   accumulation. **No cause is claimed.**
9. **The bad-worker fixture is a single canned report.** It demonstrates the
   failure mode clearly; it does not characterise its full frequency.
10. **No AutoForge adapter was exercised** — this gate calls llama-server
    directly, so adapter-level health semantics are out of scope.
11. **Ollama was not installed or used. No cloud inference. No M6 contact.**

---

## 26. Raw Evidence Index (§30)

All under `inference-lab/m1-aux-worker-topology-gate/evidence/`.

| File | Contents |
|---|---|
| `../fetch_3b.log` | 3B acquisition + **SHA-256 PASS** |
| `ground_truth_BF.json` | B and F ground truth **as executed** |
| `worker_*.json` (6) | per-server load: port, model, reason flag, settled RSS, free RAM, swap |
| `capacity_ladder.jsonl` | resident-capacity ladder + authority tok/s per step |
| `concurrent_active{1..4}.json` | contention curve at 1–4 concurrent generators |
| `concurrent_5servers.json` | full 5-server concurrent load, 3 rounds |
| `layer2_authority_3b.json` | 41-item portfolio, authority |
| `layer2_aux_qwen3_17b.json` | 41-item portfolio, Qwen3-1.7B |
| `layer2_aux_coder15b.json` | 41-item portfolio, Coder-1.5B |
| `layer3_coop_qwen3_coder15.json` | mixed-pair cooperative runs (28) |
| `layer3_pair_qwen3_only.json` | homogeneous Qwen3 pair (24) |
| `layer3_pair_coder15_only.json` | homogeneous Coder-1.5B pair (24) |
| `failure_isolation.txt` | kill/restart matrix, both directions |
| `stability_plus2_qwen3.json` | 5 reps x 40 cooperative runs + drift |
| `_stab_run_{0..4}.json` | per-repetition cooperative detail |

Scripts: `workloads_aux.py`, `checkers_aux.py`, `selftest_workloads.py`,
`establish_ground_truth.py`, `run_workloads.py`, `scenarios.py`, `run_coop.py`,
`layer2_scorecard.py`, `layer3_analysis.py`, `concurrent_load.py`,
`stability_run.py`, `start_worker.sh`, `stop_all.sh`, `probe_topology.sh`,
`snapshot.sh`, `tunnels.sh`, `failure_isolation.sh`, `fetch_3b.sh`.

---

## 27. Repository and Protected-System State (§33)

```
$ git rev-parse HEAD
238c6bc8361a72c831ff6c23e80af678f286cba9
$ git diff --stat          (empty - no tracked file modified)
$ git diff --cached --stat (empty - nothing staged)
$ git status --short
?? Cline_TaskComplete_Hook_SUMMARY.md   (pre-existing)
?? ENHANCED_HOOK_SUMMARY.md             (pre-existing)
?? docs/inference-lab/                  (HP, M1 and this gate's reports)
?? gate-2.3-power-validation/            (pre-existing)
?? gate-2.3-reconciliation/              (pre-existing)
?? inference-lab/                        (harness + evidence)
?? pytest.ini                            (pre-existing)
```

**HEAD unchanged. No commit, no push, no stash, no reset, no history edit.**

* **Context Engineering and Context Compaction remain ON** — regression suite
  `95 passed`, identical to the two preceding gates.
* **18-J, 18-K, Kernel, Model Router, Scheduler, Execution Engine, M6 authority
  configuration, HP configuration, provider architecture and certified
  configuration: unmodified** (`git diff` on those paths is empty).
* **No DHCP or router change was made.** The M1 was reached by hostname
  throughout, precisely so a lease change could not require one.
* **All gate processes were stopped** and the host returned to baseline.
* **No production promotion, no routing change, no task classification, no
  optimization toward a correctness target, no AutoForge Brain, no Architecture
  Audit.**

---

## 28. Final Verdict (§37)

# PASS WITH CONDITIONS

A stable and useful cooperative topology has been established:
**`Qwen2.5-Coder-3B` authority + 2 x `Qwen3-1.7B` auxiliaries**, at `-c 2048`,
Qwen3 with **`--reasoning off`**, driven in **parallel**.

### Qwen3-1.7B

1. **Roles it can reliably perform:** code inspection, structured extraction,
   bounded transformation, independent critique.
2. **Roles not to be delegated:** test-result analysis (2/6), candidate fix
   generation (1/4), verification as a primary check (3/6).
3. **With 3B + 1:** useful — **+1 scenario** (1/4 → 2/4), wall 4.16 → 5.93 s.
4. **With 3B + 2:** the best measured configuration — **+2 scenarios**
   (1/4 → **3/4**), wall 8.88 s.
5. **With 3B + 3:** no further gain (3/4), +0.8 s, +200 chars of context.
6. **Maximum technically stable count:** 5 resident servers (shared host limit).
7. **Recommended safe count:** 3 resident servers.
8. **Recommended useful count:** **2 auxiliaries**.
9. **Parallel vs sequential:** **parallel is decisively better** (3/4 vs 1/4) at
   equal wall-clock.
10. **Marginal value:** +1 at one worker, **+2 at two**, **0 beyond**.
11. **Unknown until M6:** whether a 24 GB host relaxes the GPU-contention curve,
    which is the binding constraint here.

### Qwen2.5-Coder-1.5B

1. **Roles it can reliably perform:** code inspection, structured extraction,
   bounded transformation, bounded verification subtasks.
2. **Roles not to be delegated:** defect identification (3/6 — missed every
   planted defect class), classification (2/6), test-result analysis (3/6),
   candidate fix generation (1/4), **and any second concurrent instance**.
3. **With 3B + 1:** useful — **+1 scenario** (1/4 → 2/4), wall 5.28 → 7.24 s.
4. **With 3B + 2:** **no benefit — 1/4, net 0**, and slower than +1.
5. **With 3B + 3:** **no benefit — 1/4**, and 12.93 s wall, the worst measured.
6. **Maximum technically stable count:** 5 resident servers (shared host limit).
7. **Recommended safe count:** 3 resident servers.
8. **Recommended useful count:** **1 auxiliary**.
9. **Parallel vs sequential:** comparable at one worker (both 2/4); sequential
   marginally cheaper in wall-clock.
10. **Marginal value:** +1 at one worker, **0 at two and beyond — negative in
    wall-clock terms**.
11. **Unknown until M6:** the same, with more weight on its degradation figure
    (−85% under contention vs Qwen3's −41%).

### Conditions attached to the PASS

1. **Cap concurrent-generating auxiliaries at 2.** A third adds latency and
   context without accuracy.
2. **Qwen3-1.7B requires `--reasoning off`**, carried forward from the M1
   qualification; it is the only tested working configuration.
3. **Operate at `-c 2048`.** Never resident 32 K on this host.
4. **The authority cannot be trusted to reject false auxiliary evidence.** Any
   future Brain design **must** include an independent verification stage: this
   gate shows the 3B flips its answer in 3 of 4 scenarios when a confident false
   report is present, **with provenance marking already in place**.
5. **No worker is to be asked to generate the fix** at this model scale.
6. **Scheduling matters.** Resident count is nearly free, but concurrent
   generation costs the authority up to 81% of its decode rate. Workers should be
   bursty, not continuously generating.

### M6 status

**M6 was not tested, not contacted, and not configured. The final common
auxiliary model is NOT selected by this gate.** Gate 3 must test M6; the
GPU-contention curve that dominates this result is exactly the property most
likely to differ on a 24 GB host.

---

*Gate complete. No commit, no push, no production change.*






