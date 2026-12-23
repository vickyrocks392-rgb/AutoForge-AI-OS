# PHASE 20-E: CERTIFICATION PLAN (REVISED)
## Commercial Power Engine Certification Protocol

**Date:** November 19, 2026  
**Document Status:** FORMAL SPECIFICATION — REVISED AFTER ARCHITECTURAL CHALLENGE  
**Audit Standard:** Strict Autonomous Commercial Verification  

---

## 1. PURPOSE AND CERTIFICATION GATES OVERVIEW

This document specifies the formal certification gates required to validate Phase 20-E: Code Migration & Refactoring Power Engine as commercially certified for production operations.

The protocol comprises nine gate families and sixteen formal gates:

```mermaid
flowchart LR
    G1["Gate 1:\nArchitecture & Routing"] --> G2["Gate 2:\nSecurity & Sandboxing"]
    G2 --> G3["Gate 3:\nStrategy & Engine Core"]
    G3 --> G4["Gate 4:\nMulti-Level Verifiers"]
    G4 --> G5["Gate 5:\nBounded Closed-Loop Repair"]
    G5 --> G6["Gate 6:\nPackaging & Delivery"]
    G6 --> G7["Gate 7:\nCampaign Customer A"]
    G7 --> G8["Gate 8:\nCampaign Customer B"]
    G8 --> G9["Gate 9:\nCampaign Customer C"]
    G9 --> G10["Gate 10:\nClean-Room & Invariance"]
    G10 --> G11["Gate 11:\nFull Regression"]
    G11 --> G12["Final Commercial\nCertification"]
```

---

## 2. DETAILED GATE DEFINITIONS

### 2.1 Gate Family 1: Architecture, Ingress & Routing Gates

#### `GATE-20E-ARCH-01`: Canonical Pipeline & Orchestrator Invariance
- **Evaluation:** Verify that customer migration jobs are processed strictly via:
  $$\text{AutoForgeApiService} \to \text{Kernel} \to \text{DefaultOrchestrationEngine} \to \text{KernelExecutionEngineAdapter} \to \text{CommercialCapabilityRouter} \to \text{CodeMigrationPowerEngine} \to \text{ExecutionEngine} \to \text{ExecutionOutcome} \to \text{ReviewEngine} \to \text{ArtifactManager}$$
- **Passing Condition:** Zero bypass of canonical O-2 orchestrator; no alternate or parallel routing engines.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-ARCH-02`: Commercial Capability Router Full Parameter Forwarding
- **Evaluation:** Inspect `CommercialCapabilityRouter._build_migration_spec`. Ensure all 15 customer migration configuration keys (`target_framework`, `migration_type`, `compatibility_target`, `build_requirements`, `test_requirements`, `coding_standards`, `architecture_constraints`, `risk_tolerance`, `approval_policy`, `verification_policy`, `deployment_requirements`, `max_repair_iterations`, etc.) are parsed and propagated without loss.
- **Passing Condition:** Specification unit tests confirm complete parameter fidelity.
- **Verdict Rule:** PASS or FAIL.

---

### 2.2 Gate Family 2: Security, Sandboxing & Toolchain Controls

#### `GATE-20E-SEC-01`: Safe Ingestion & Symlink Boundary Enforcement
- **Evaluation:** Subject the intake stage to malicious archive fixtures containing relative directory traversals (`../../`), absolute path escapes, and symlink loops pointing outside workspace roots.
- **Passing Condition:** 100% of path traversal attempts trigger `SecurityViolationError` before disk write.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-SEC-02`: Zero Proprietary Leakage & Offline Toolchain Boundary
- **Evaluation:** Run automated boundary scanner across all delivered files in `dist/`. Verify that compilation and verification run strictly offline without dynamic package downloads (e.g. no `npx --yes` network fetches).
- **Passing Condition:** Zero occurrences of `autoforge_`, internal absolute paths, or unapproved network requests.
- **Verdict Rule:** PASS or FAIL.

---

### 2.3 Gate Family 3: Strategy & Engine Core Gates

#### `GATE-20E-FUNC-01`: Three Pluggable Migration Strategies Operational
- **Evaluation:** Verify all three strategies are registered and discoverable in `MigrationStrategyRegistry`:
  1. `PythonModernizationStrategy` (Python -> Python 3.12+ modular; zero FastAPI/Pydantic bloat)
  2. `JavaScriptToTypeScriptStrategy` (JavaScript -> TypeScript strict; zero avoidable `any`)
  3. `JavaModernizationStrategy` (Java -> Decoupled in-process modular Java; zero microservice overhead)
- **Passing Condition:** Strategies instantiate, advertise correct source/target language capabilities, and execute transformations.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-FUNC-02`: Local MLX Authority & Telemetry Accounting
- **Evaluation:** Verify all AI semantic assists invoke local endpoint `http://127.0.0.1:19801/v1` with `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`.
- **Passing Condition:** Zero calls to port 11434 (Ollama) or external APIs. Prompt tokens, completion tokens, and duration recorded in execution telemetry.
- **Verdict Rule:** PASS or FAIL.

---

### 2.4 Gate Family 4: Multi-Level Verification Gates

#### `GATE-20E-VERIF-01`: Deterministic Multi-Level Verifier Matrix
- **Evaluation:** Test `VerificationEngine` against all three target languages using discovered platform toolchains:
  - Python: AST parse + `py_compile` bytecode validation.
  - TypeScript: `tsc --noEmit` via pinned local compiler.
  - Java: OpenJDK 27 (`javac`) compilation.
- **Passing Condition:** Valid files pass; deliberately invalid files fail with clear compiler diagnostic lines.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-VERIF-02`: Unresolved Markers & Forbidden Remnants
- **Evaluation:** Scan transformed files for `TODO: MIGRATE`, `FIXME: UNRESOLVED`, placeholder markers, or forbidden source constructs.
- **Passing Condition:** Zero unresolved markers or forbidden remnants allowed in verified deliverables.
- **Verdict Rule:** PASS or FAIL.

---

### 2.5 Gate Family 5: Behavioral Equivalence & Baseline Preservation Gates

#### `GATE-20E-EQUIV-01`: Baseline Characterization & Data-Type Equivalence Policies
- **Evaluation:** Verify Stage 2 establishes immutable baseline vectors in `workspace/baseline/` (chmod 444). Evaluate migrated code against baseline vectors under strict data-type policies (exact monetary decimal, exact identifier, exact status, scientific float $\epsilon \le 10^{-5}$, exact schema).
- **Passing Condition:** 100% of comparison vectors satisfy data-type policies. Missing baseline is marked `UNKNOWN_BASELINE` and fails closed without customer sign-off.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-EQUIV-02`: Existing Test Suite Migration & Execution
- **Evaluation:** Verify original unit/regression tests are preserved, migrated to the target test framework, and pass 100%.
- **Passing Condition:** Zero regressions in existing test cases.
- **Verdict Rule:** PASS or FAIL.

---

### 2.6 Gate Family 6: Bounded Repair & Fault Recovery Gates

#### `GATE-20E-REPAIR-01`: Closed-Loop Diagnostic Repair
- **Evaluation:** Inject intentional syntax/type defect into a transformation unit. Observe diagnostic collection, bounded repair invocation, and re-verification.
- **Passing Condition:** Defect repaired within bounded retry budget (`iterations <= max_repair_iterations`); final unit passes verification.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-REPAIR-02`: Strict Budget Enforcement & Fail-Closed Behavior
- **Evaluation:** Inject an unrepairable structural contradiction.
- **Passing Condition:** Engine exhausts budget, stops safely, reports `remediate`, logs diagnostics, and refuses to ship defective code.
- **Verdict Rule:** PASS or FAIL.

---

### 2.7 Gate Family 7: Packaging, Distribution & Clean-Room Deployment Gates

#### `GATE-20E-PKG-01`: Reproducible Distribution Tarball & Checksum Manifest
- **Evaluation:** Verify Stage 10 packaging generates `dist/{project_name}.tar.gz` and `artifacts/manifest.json`.
- **Passing Condition:** Release tarball exists; extracted members match cryptographic SHA-256 hashes in manifest.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-PKG-02`: Clean-Room Extraction & Execution
- **Evaluation:** Extract release tarball into an isolated directory (`/tmp/clean_room_*`) with no AutoForge source code in python/node/java classpaths. Install dependencies and run primary CLI/entrypoint.
- **Passing Condition:** Application runs independently, processes sample inputs, produces valid outputs, and exits with code 0.
- **Verdict Rule:** PASS or FAIL.

---

### 2.8 Gate Family 8: Independent Customer Acceptance Campaign Gates

#### `GATE-20E-CUST-01`: Customer A (Python Modernization) Certified
- **Evaluation:** End-to-end execution of Customer A through canonical API ingress; clean-room execution; exact monetary decimal match; all 5 portfolio analytics workflows passing (NO unsolicited FastAPI).
- **Passing Condition:** 100% acceptance criteria pass.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-CUST-02`: Customer B (JavaScript to TypeScript) Certified
- **Evaluation:** End-to-end execution of Customer B through canonical API ingress; `tsc --noEmit` clean; clean-room execution; all 5 billing workflows passing.
- **Passing Condition:** 100% acceptance criteria pass.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-CUST-03`: Customer C (Java In-Process Modularization) Certified
- **Evaluation:** End-to-end execution of Customer C through canonical API ingress; OpenJDK compilation clean; clean-room execution; all 5 CDR rating workflows passing with record-for-record golden-master parity (NO unsolicited microservices).
- **Passing Condition:** 100% acceptance criteria pass.
- **Verdict Rule:** PASS or FAIL.

---

### 2.9 Gate Family 9: Platform Regression & Final Commercial Certification

#### `GATE-20E-REGR-01`: Platform Regression & Cross-Engine Stability
- **Evaluation:** Run full test suite across shared platform components, capability router, and regression suites for Engines 20-A, 20-B, 20-C, 20-D.
- **Passing Condition:** Zero regressions across previously certified commercial engines.
- **Verdict Rule:** PASS or FAIL.

#### `GATE-20E-FINAL-01`: Final Commercial Certification Declaration
- **Evaluation:** Confirm that all gates (`ARCH-01` through `REGR-01`) have passed, artifacts are committed, git remote is synchronized, and working tree is clean.
- **Passing Condition:** Unanimous PASS across all certification conditions.
- **Verdict Rule:** COMMERCIALLY CERTIFIED.
