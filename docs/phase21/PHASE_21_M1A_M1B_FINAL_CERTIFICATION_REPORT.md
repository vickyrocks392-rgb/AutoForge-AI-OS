# PHASE 21 — M1a & M1b FINAL CERTIFICATION REPORT

**Date:** December 4, 2026 (Updated from November 29, 2026)  
**Campaign:** Phase 21 — M1a & M1b (Backend Event Truthfulness, Durable Journal & Real-Time API)  
**Verdict:** **`FAIL — LIVE INTEGRATION DEFECTS IDENTIFIED DURING MLX RECERTIFICATION`**  
**M2 Authorization:** **NOT GRANTED** (pending owner-authorized remediation of Defects 1–4 and live E2E re-verification)  
**Detailed Live Evidence:** [PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md](PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md) *(supersedes the November 29, 2026 offline-MLX closure audit in [PHASE_21_M1A_M1B_FINAL_CLOSURE_AUDIT.md](PHASE_21_M1A_M1B_FINAL_CLOSURE_AUDIT.md))*

---

## 1. Regression & Test Summary (Re-verified December 4, 2026)

| Package / Suite | Baseline | Post-M1a/M1b | Passed | Failed | Notes |
|---|---|---|---|---|---|
| `apps/api/tests/` | 69 | 84 (+15 new) | **84** | **0** | Includes 9 M1a, 6 M1b, and 6 Gate F tests |
| `packages/events/tests/` | 228 | 228 | **228** | **0** | Includes `PROJECT_CANCELLING` |
| `packages/kernel/tests/` | 160 | 160 | **160** | **0** | Zero regressions |
| `packages/event_platform/tests/` | 56 | 56 | **56** | **0** | Zero regressions |
| **Core Unique Total Verified** | **513** | **528** | **528** | **0** | **Zero new regressions** |

*(Additional suites run Dec 4, 2026: `packages/ai_infrastructure/tests/` 97 passed, 0 failed; `packages/execution/tests/` 254 passed, 18 skipped, 3 pre-existing failures referencing physically deleted O-1 `autoforge_orchestration.orchestrator`.)*

---

## 2. Live MLX Recertification Findings (December 4, 2026)

The owner manually restored the MLX-LM `0.31.3` server at `http://127.0.0.1:19801/v1` (`mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`). Live verification established:

1. **Direct Provider Abstraction & Live MLX (`PASS` for `execute()`, `FAIL` for `check_health()`):** `OpenAICompatibleProviderAdapter.execute()` and `LocalRuntimeProviderAdapter.execute()` succeeded against `127.0.0.1:19801/v1`, returning live token metrics and handling invalid models, timeouts, and unreachable endpoints fail-closed without unauthorized fallbacks. However, `list_installed_models()` / `check_health()` failed (`[]` / `False`) because `_sync_request()` sent `POST /models` instead of `GET /models` (**Defect 4**).
2. **Full API -> Kernel -> O-2 -> MLX Live Path (`FAIL`):** Every unmocked `POST /api/intent/execute` call crashes during project initialization serializing `CancellationToken` into `runtime_state.db` (**Defect 1**). Downstream `DefaultOrchestrationEngine` executed 24 real MLX calls when `CancellationToken` was omitted from `Request.configuration`, **but** emitted zero `mlx_inference` events to `CanonicalEventBus` / `UiEventStore` because `composition_root.py:657` reads `_adapters` instead of `_executors` (**Defect 2**) and `AIInfrastructureAdapter` omits correlation/cancellation parameters (**Defect 3**).

---

## 3. Scope & Git State

- Verification-only mode strictly observed: **zero production files modified**, MLX kept **ATTACH-ONLY**, nothing committed or pushed.
- Preserved all pre-existing working-tree modifications (`docs/reports/PHASE_20D_FINAL_INDEPENDENT_EVIDENCE_AUDIT.md`) and untracked files.
- Zero M2/M3/desktop implementation started.
