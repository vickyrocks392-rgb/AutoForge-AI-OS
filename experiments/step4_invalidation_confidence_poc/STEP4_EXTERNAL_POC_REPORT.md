# AutoForge Step 4: Reproducible Invalidation and Confidence POC Report

## 1. Experiment Overview and Executive Summary

This report summarizes three independent end-to-end runs of AutoForge's dependency-invalidation, cooperative-replanning, and evidence-grounded diagnosis capabilities.

### 1.1 Configuration
- **Authority Model:** `mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B`
- **Logical Alias Mapping:** Both logical worker model aliases (`ornith-9b` and `qwen2.5-coder-7b`) were mapped to the same underlying `mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B` model for all inference calls in this experiment.
- **Concurrency:** `ModelCapacityManager(max_concurrency=2)`, `WorkforceDispatcher(max_concurrent_workers=4)`, `LoopConfig(max_iterations=3, stop_on_first_pass=True)`.

### 1.2 Executive Summary
- **Inference Volume and Reliability:** Across three independent runs, the system executed `95` live model inference calls (`93` successful, `2` failed; `2.1%` failure rate).
- **Targeted Dependency Scope:** All `23` registered worker profiles were exercised sequentially/in batches rather than simultaneously. Invalidating `assumption:auth_protocol_v1` targeted `8` affected tasks (`6` direct dependencies + `2` additional transitive dependencies = `8` total affected tasks). The remaining `15` tasks were unaffected and received `0` invalidation notices across all three runs (`0/45`). The unaffected dependency entities included `assumption:logging_format_v1` and `config:metrics_interval_60s`.
- **Active-Handle vs. Completed-Task Separation:** At invalidation time in each run, `19` tasks had already completed and unregistered, and `4` workers held active in-flight handles. Of those `4` active handles, only the `2` affected handles received appended `TargetedInvalidationNotice` objects, while the `2` unaffected active handles received `0` notices. Separately, `8` subscriber callbacks fired per run (`2` active/`reconsider` and `6` completed/`continue`).
- **Cooperative Replanning and Safe Halting:** With replacement evidence (`auth_protocol_v2`), the security worker replanned and passed in `3/3` runs, while the frontend worker replanned and passed in Run 2 only (Runs 1 and 3 failed JSON edit extraction during initial implementation). Without replacement evidence (`task_halt_probe`), the affected worker failed closed, committed `0` artifacts, and unregistered cleanly in `3/3` runs.
- **Second-Wave Invalidation:** Adopting a replacement assumption registered the new dependency edge while preserving the historical edge, and a second-wave invalidation reached both the replanned worker and its transitive downstream dependent while leaving unrelated work untouched (`3/3` runs).

---

## 2. Three-Run Aggregate and Per-Run Results

| Metric | Run 1 | Run 2 | Run 3 | Aggregate |
|---|---|---|---|---|
| **Run Duration** | `161.87s` | `188.20s` | `202.63s` | `184.23s` avg |
| **Inference Calls (ok / fail)** | `31` (`30` / `1`) | `33` (`33` / `0`) | `31` (`30` / `1`) | `95` (`93` ok, `2` fail, `2.1%`) |
| **Diagnosis Latency** | `8506.28 ms` | `7759.36 ms` | `10853.99 ms` | `9039.88 ms` avg |
| **Implementation Latency (avg)** | `10436.42 ms` | `11436.53 ms` | `18961.17 ms` | `13611.37 ms` avg |
| **Inference Latency Range** | `1955.88`–`39242.34 ms` | `2159.53`–`38511.31 ms` | `2701.92`–`56256.76 ms` | `1955.88`–`56256.76 ms` |
| **Total Graph Edges** | `90` | `91` | `92` | `90`–`92` |
| **Affected Tasks** | `6` direct + `2` transitive = `8` | `6` direct + `2` transitive = `8` | `6` direct + `2` transitive = `8` | `100%` consistent |
| **Unaffected Tasks / Notices** | `15` tasks / `0` notices | `15` tasks / `0` notices | `15` tasks / `0` notices | `0/45` notices |
| **Duplicate / Stale Events Rejected** | `True` / `True` | `True` / `True` | `True` / `True` | `3/3` |
| **Halt-Without-Replacement Probe** | Halted, `0` artifacts | Halted, `0` artifacts | Halted, `0` artifacts | `3/3` |
| **Second-Wave Invalidation** | Verified & halted | Verified & halted | Verified & halted | `3/3` |
| **Cleanup Failures** | `0` | `0` | `0` | `0` |

---

## 3. Live Cooperative Worker Response and Safe Halting

### 3.1 Handle Notices vs. Subscriber Callbacks
In each run, `19` tasks completed and unregistered before invalidation. Of the `4` active handles present at invalidation:
- `task_20_security_engineer` and `task_21_frontend_engineer` each received `1` appended `TargetedInvalidationNotice` on their active handle.
- `task_22_documentation_engineer` and `task_23_ui_designer` received `0` appended handle notices and continued uninterrupted.
- Separately from handle notices, `8` subscriber callbacks fired per run: `2` for active workers (`recommended_action="reconsider"`) and `6` for already-completed affected workers (`recommended_action="continue"`).

### 3.2 Worker Replanning Outcomes
- **Security Worker (`task_20_security_engineer`):** In all three runs, consumed its in-flight notice, discarded stale `v1` output, adopted `auth_protocol_v2`, issued a second planning call, and completed successfully (`1` artifact committed per run).
- **Frontend Worker (`task_21_frontend_engineer`):**
  - **Run 2:** Consumed its in-flight notice, discarded stale output, adopted `auth_protocol_v2`, replanned, and implemented successfully (`8` artifacts committed).
  - **Runs 1 and 3:** Initial implementation output failed JSON edit extraction, raising an implementation-generation `RuntimeError` before reaching the post-implementation checkpoint (`0` artifacts committed; in-flight handle cleaned up). Frontend replanning did not occur in Runs 1 and 3.

### 3.3 Halt Without Replacement (`task_halt_probe`)
In all three runs, `task_halt_probe` received an in-flight invalidation without replacement evidence, consumed the notice at a checkpoint, failed closed during context reconciliation, discarded stale implementation output, committed `0` artifacts, and unregistered cleanly.

---

## 4. Second-Wave Invalidation and Evidence Provenance

### 4.1 Replacement Edge Registration and Second-Wave Invalidation (Live Model)
Across all three runs, the following sequence completed end-to-end:
1. Wave 1 invalidated `assumption:replan_auth_v1` with replacement `replan_auth_v2`.
2. `task_replan_probe` adopted `replan_auth_v2` and entered its next planning iteration.
3. The dependency graph registered the new edge `assumption:replan_auth_v2 -> task:task_replan_probe` while preserving the historical edge `assumption:replan_auth_v1 -> task:task_replan_probe`.
4. Wave 2 invalidated `assumption:replan_auth_v2` without replacement.
5. `task_replan_probe` received the second invalidation notice, its transitive downstream dependent (`task_replan_downstream`) was invalidated, an unrelated worker (`task_replan_unrelated`) received `0` notices, and `task_replan_probe` halted safely with `0` artifacts committed and clean unregistration.

### 4.2 Evidence Provenance Matrix (Deterministic Integrated Validation)
The six provenance checks below were executed as deterministic integrated validation against the dependency graph and invalidation coordinator (not six independent live LLM decisions). Results were identical across all three runs:
1. Current-version valid provenance: safe continuation permitted.
2. Stale upstream version: failed closed.
3. Mismatched upstream entity: failed closed.
4. Missing provenance: failed closed.
5. Root replacement without derived-output evidence: failed closed.
6. Evidence superseded by a subsequent version change: failed closed.

---

## 5. Live Failure Diagnosis and Deterministic Repair Gating

- **Live `FailureDiagnoser` Execution:** Analyzed an actual `ZeroDivisionError` in `calc.py` in all three runs and returned `SUPPORTED`, heuristic score `0.95`, `repair_blocked=false`, and `affected_files=["calc.py"]`.
- **Controlled Repair Gating:** Evaluated deterministic gating rules (scores are heuristic/evidence-derived, not calibrated probabilities):
  - `SUPPORTED` (`0.90`): repair permitted.
  - `CONTRADICTED` (`0.25`): repair blocked.
  - `INSUFFICIENT_EVIDENCE` (`0.30`): repair blocked.
  - `REPEATED_FAILURE` (`PARTIALLY_SUPPORTED`, `0.45`): identical edit blocked by repair-safety checks.

---

## 6. Regression Results and Automated-Test-Only Coverage

- **Regression Suite:** `157 passed, 20 skipped, 0 failed` across `19` test suites (`10` workforce suites, `8` execution suites, `1` composition integration suite). The `20` skipped tests are environment-gated for external services (local Ollama daemon), container sandbox images (Podman), and symlink or work-in-progress markers.
- **Automated-Test-Only Capabilities:** Selective file-context refresh with path-containment traversal and symlink rejection, mid-repair invalidation, verification-phase invalidation, bounded replan-loop termination, and atomic lock ordering under concurrent invalidation were verified in the automated test suite rather than live POC runs.

---

## 7. Known Limitations

1. **Cooperative Checkpoint Boundary:** Mid-HTTP-stream token preemption is not implemented. Invalidation is cooperative at execution checkpoints; an already-dispatched model request completes before the worker reaches the next checkpoint.
2. **Model JSON Extraction Failures:** `2` of `95` calls (`2.1%`) were recorded as failed during frontend implementation because JSON edit extraction failed in Runs 1 and 3.
3. **Homogeneous Underlying Authority Model:** Both logical worker aliases (`ornith-9b` and `qwen2.5-coder-7b`) mapped to `KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B` rather than distinct model weights.
