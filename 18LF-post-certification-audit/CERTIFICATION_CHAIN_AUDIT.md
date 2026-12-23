# 18-LF — CERTIFICATION CHAIN AUDIT

**Gate:** 18LF-post-certification-audit
**Type:** READ-ONLY post-certification audit
**Date:** 2026-09-30
**Audited commit:** `f5d0741c3ab1b1504bfaf59419c95c5af7df03e6`

---

## 1. Purpose

Independently determine whether the four historical Phase 18-L gates remain
**internally consistent with the committed source tree**. Certification is NOT
assumed correct merely because 18-LE reported CERTIFIED.

No historical report was modified, regenerated, or reconciled.

---

---

## 3. 18-LE Claimed Modifications — Independently Verified

| Claim | Verified | Evidence |
|---|---|---|
| NEW `capability_router.py` (routing seam) | ✅ | Present, 621 lines, `DEF-18LE-A` marker, 5 canonical constants + 8 aliases |
| NEW `validation_wiring.py` (D-8b) | ✅ | Present, 219 lines, `DEF-18LE-D8` marker |
| M `composition_root.py` (wire router + durable-config reader) | ✅ | `capability_router = build_default_router(...)`; `WorkspaceValidationPort` wired |
| M `kernel_adapters.py` (routing seam + verification transport) | ✅ | `DEF-18LE-A/B`; `_execute_commercial_loop`, `_publish_routed_evidence` |
| NEW `test_capability_routing.py` | ✅ | Present; **executed — passes** |
| NEW `test_d8b_validation_transport.py` | ✅ | Present; **executed — passes** |
| NEW `test_d8_safety_matrix.py` | ✅ | Present; **executed — passes (CASES A–E)** |
| NEW `18LE-canonical-integration/` harness + evidence | ✅ | 11 files, all tracked |

**No unexplained additional behaviour** was found in the three production files beyond
what the 18-LE reports describe.

---

## 4. Independent Test Reproduction

Suites executed read-only against the committed tree:

| Suite | 18-LE recorded | 18-LF observed | Match |
|---|---|---|---|
| `packages/power_engines/tests/` | 123 passed, 3 skipped, 1 environmental | **123 passed, 3 skipped, 1 failed (environmental)** | ✅ |
| `packages/kernel/tests/` | 161 passed | **161 passed** | ✅ |
| `packages/composition/tests/` | green | **146 passed, 0 failed, 0 collection errors** | ✅ |
| `packages/modernization/tests/` | 383 passed, 59 skipped | **383 passed, 59 skipped** | ✅ |
| `packages/execution/tests/` | — | **233 passed, 18 skipped** | ✅ |
| `packages/runtime/tests/` | — | **268 passed** | ✅ |
| `packages/review/tests/` | — | **114 passed** | ✅ |
| `packages/workflows/tests/` | — | **218 passed** | ✅ |
| `packages/artifacts/tests/` | — | **14 passed** | ✅ |
| D-8 safety + D-8b transport + capability routing | — | **48 passed** | ✅ |
| Kernel completion gates + review gate | — | **55 passed** | ✅ |

**Every recorded 18-LE test count is independently reproduced.**

### 4.1 The single power-engine failure is environmental — independently proven

`test_health_check_script_execution_and_exit_codes` fails. Root cause verified directly:

- The test asserts `--require-service` exits `1` **"when service is offline"**.
- `lsof -nP -iTCP:8080 -sTCP:LISTEN` → a `python3` process **is listening on 127.0.0.1:8080**.
- That is the operator's MLX inference server. The health check therefore correctly finds
  the service **online**, so the test's "must be offline" precondition is false.

This is a **local operator port collision**, not a product defect, exactly as 18-LE
documented. It does not occur in ordinary CI (`ubuntu-latest` has no service on 8080).
**Not fixed, per the read-only rule.**

### 4.2 Audit-harness note (NOT a product defect)

Running `pytest packages/kernel/tests/ packages/composition/tests/` **in one invocation**
produces ~22 collection errors (`ModuleNotFoundError: No module named 'tests.test_...'`).
This is a pytest rootdir / sibling-`tests`-package-name collision **caused by my combined
invocation**. `.github/workflows/ci.yml` runs each suite in a **separate** `pytest` step,
and every suite passes when run separately. **No product change required.**


## 2. Chain Integrity Table

---

## 5. Historical Contradiction Check

| Question | Finding |
|---|---|
| Does any 18-L report claim something now false? | **No.** 18-L §27 explicitly listed the pre-existing untracked artifacts (`inference-lab/`, `gate-2.3-*/`, `docs/inference-lab/`, `pytest.ini`, ADR-019) — all still present and unmodified. |
| Is 18-LD's "no engine import edge" claim now false? | **Yes, by design.** 18-LE implemented DECISION A and added that edge. 18-LD is a point-in-time decision record, not a permanent invariant. **No reconciliation required; correctly not rewritten.** |
| Does the 18-LE "0 collection errors" claim hold? | **Yes** — reproduced (146 passed, 0 collection errors) when run as CI runs it. |
| Were historical verdicts rewritten to look better? | **No.** 18-L, 18-LR, 18-LD all still record `NOT CERTIFIED`; only 18-LE records `CERTIFIED`. |

---

## 6. Verdict

**CERTIFICATION CHAIN: INTACT**

The chain 18-L → 18-LR → 18-LD → 18-LE is historically honest, internally consistent,
and each gate's verdict is preserved verbatim in the committed tree. No historical
report was rewritten. No report contradicts the committed source in a way that
invalidates certification.


| Gate | Report | Verdict (as recorded) | Report Present | Source Consistent? | Evidence |
|---|---|---|---|---|---|
| **18-L** | `18L-autonomous-certification/PHASE_18L_CERTIFICATION_REPORT.md` | `18-L = NOT CERTIFIED` (line 12) | ✅ Tracked in `f5d0741` | **PASS** | All six defect markers `DEF-18L-01`..`-06` present in committed source. Recorded defects genuinely repaired; recorded verdict remains historically accurate. |
| **18-LR** | `18LR-defect-repair/PHASE_18LR_DEFECT_REPAIR_REPORT.md` | `18-L = NOT CERTIFIED` (line 7) | ✅ Tracked | **PASS** | `DEF-18LR-B1` in `completion.py`; `DEF-18LR-B2` in `modernization/pipeline.py`; `DEF-18LR-D8` in `validation_wiring.py` + `completion.py`. All three repairs present as recorded. |
| **18-LD** | `18LD-architecture-decision/PHASE_18LD_ARCHITECTURE_DECISION_REPORT.md` | `ARCHITECTURE DECISION READY`; predecessor NOT CERTIFIED | ✅ Tracked | **PASS** | Its premise ("no production module imports `autoforge_power_engines`/`autoforge_modernization`"; `external_importing_packages == {}`) was true at 18-LD time and is now intentionally **false** — 18-LE added exactly that edge. Expected consequence of DECISION A, not a contradiction. |
| **18-LE** | `18LE-canonical-integration/PHASE_18LE_IMPLEMENTATION_REPORT.md` | `18-L = CERTIFIED` (lines 6, 343) | ✅ Tracked | **PASS** | All claimed modifications verified present (§3). All recorded test counts independently reproduced (§4). |
