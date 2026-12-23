# PHASE 20-E: IMPLEMENTATION ROADMAP (REVISED)
## Sequential Dependency-Aware Implementation Gates

**Date:** November 19, 2026  
**Document Status:** FORMAL SPECIFICATION — REVISED AFTER ARCHITECTURAL CHALLENGE  
**Execution Authority:** Principal Software Architect & Verification Lead  

---

## 1. ROADMAP OVERVIEW & DEPENDENCY GRAPH

Phase 20-E is organized into eight sequential, dependency-aware implementation gates designed to systematically close all identified technical gaps, integrate the required capabilities, and execute the commercial validation campaign.

```mermaid
flowchart TD
    G1["Gate 1:\nPlatform Foundation & Router Parameter Forwarding"] --> G2["Gate 2:\nLocal MLX Inference Provider & Telemetry"]
    G2 --> G3["Gate 3:\nMulti-Language Strategies (Python, TS, Java)"]
    G3 --> G4["Gate 4:\nDeterministic Verifier Matrix & Toolchain Discovery"]
    G4 --> G5["Gate 5:\nBaseline Characterizer & Closed-Loop Repair"]
    G5 --> G6["Gate 6:\nPackaging Hardening & Standalone Delivery"]
    G6 --> G7["Gate 7:\nThree-Customer Commercial Validation Campaign"]
    G7 --> G8["Gate 8:\nPlatform Regression, Evidence Audit & Final Certification"]
```

---

## 2. GATE-BY-GATE SPECIFICATIONS

---

### GATE 1: Platform Foundation & Capability Router Parameter Forwarding
- **Scope:**
  Remediate the capability router parameter forwarding gap. Ensure `CommercialCapabilityRouter._build_migration_spec` preserves all 15 customer specification parameters (`target_framework`, `migration_type`, `compatibility_target`, `build_requirements`, `test_requirements`, `coding_standards`, `architecture_constraints`, `risk_tolerance`, `approval_policy`, `verification_policy`, `deployment_requirements`, `max_repair_iterations`).
- **Files Expected to Change:**
  - `packages/composition/src/autoforge_composition/capability_router.py`
  - `packages/composition/tests/test_capability_routing.py`
- **Prerequisites:** Audit approval.
- **Tests to Execute:**
  - `.venv/bin/pytest packages/composition/tests/test_capability_routing.py`
  - Unit tests verifying typed specification construction from requests.
- **Acceptance Criteria:**
  - `AC-20E-01` (Canonical orchestrator path confirmed)
  - `AC-20E-02` (Complete parameter fidelity in capability router)
- **Evidence:** Test execution logs confirming 100% parameter forwarding and zero routing regressions.
- **Rollback / Recovery:** Revert `capability_router.py` changes via `git checkout`.
- **Commit Boundary:** `feat(composition): expand CommercialCapabilityRouter migration specification builder`

---

### GATE 2: Local MLX Inference Provider & Telemetry Integration
- **Scope:**
  Integrate local MLX inference authority into `CodeMigrationPowerEngine`. Instantiate `GenericHTTPModelProvider` targeting `http://127.0.0.1:19801/v1` with authority model `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`. Enforce strict zero-Ollama, zero-cloud policy. Record token telemetry in execution traces.
- **Files Expected to Change:**
  - `packages/power_engines/src/autoforge_power_engines/migration/engine.py`
  - `packages/power_engines/src/autoforge_power_engines/migration/telemetry.py`
- **Prerequisites:** Gate 1.
- **Tests to Execute:**
  - Standalone MLX provider test verifying live token generation on port 19801.
  - Fail-closed test verifying unapproved endpoints or unreachable ports are rejected.
- **Acceptance Criteria:**
  - `AC-20E-03` (Local MLX Authority verified; zero Ollama/cloud usage)
- **Evidence:** Telemetry traces verifying tokens generated on Apple Silicon M6 Metal.
- **Rollback / Recovery:** Disconnect provider; fall back to deterministic AST templates.
- **Commit Boundary:** `feat(migration): integrate local MLX Qwen3-Coder-30B provider and telemetry`

---

### GATE 3: Multi-Language Transformation Strategies
- **Scope:**
  Implement and register all three required migration strategies in `MigrationStrategyRegistry`:
  1. `PythonModernizationStrategy`: Enhanced with CPython `ast` parsing, type annotation synthesis, modular class extraction, and pytest generation, while strictly preserving existing CLI and module API contracts (NO unsolicited FastAPI, NO unsolicited Pydantic).
  2. `JavaScriptToTypeScriptStrategy`: CommonJS/ES5 JS to strict TypeScript, interface generation, `tsconfig.json`, elimination of avoidable `any`.
  3. `JavaModernizationStrategy`: In-process Java class refactoring, interface extraction, modular packaging, OpenJDK 17/27 Maven setup (NO microservice overhead).
- **Files Expected to Change:**
  - `packages/power_engines/src/autoforge_power_engines/migration/strategy.py`
  - `packages/power_engines/src/autoforge_power_engines/migration/transformation.py`
  - `packages/power_engines/tests/test_migration_strategies.py`
- **Prerequisites:** Gate 2.
- **Tests to Execute:**
  - Strategy unit tests verifying AST parsing, typing, and transformations across Python, TypeScript, and Java.
- **Acceptance Criteria:**
  - `AC-20E-06` (100% source file accounting in manifest)
  - `AC-20E-07` (Zero unresolved markers or forbidden remnants)
- **Evidence:** Unit test suite passing across all three language strategies.
- **Rollback / Recovery:** Revert strategy implementations to previous stubs.
- **Commit Boundary:** `feat(migration): implement Python, TypeScript, and Java in-process modernization strategies`

---

### GATE 4: Deterministic Multi-Level Verifier Matrix & Toolchain Discovery
- **Scope:**
  Expand `VerificationEngine` in `verifier.py` to support full toolchain validation with dynamic discovery and offline sandboxing:
  1. Python: `ast.parse` + `py_compile` bytecode validation.
  2. TypeScript: `tsc --noEmit` via pinned local compiler without dynamic network fetches.
  3. Java: OpenJDK 27 (`javac`) compilation with automatic discovery of `/opt/homebrew/opt/openjdk/bin/javac` and `JAVA_HOME`.
- **Files Expected to Change:**
  - `packages/power_engines/src/autoforge_power_engines/migration/verifier.py`
  - `packages/power_engines/tests/test_migration_verifiers.py`
- **Prerequisites:** Gate 3.
- **Tests to Execute:**
  - Unit tests verifying syntax and compilation passes on clean code and failures on defective code.
- **Acceptance Criteria:**
  - `AC-20E-08` (Deterministic syntax validation pass)
  - `AC-20E-09` (Target compiler execution pass on clean code)
- **Evidence:** Verifier test suite confirming syntax and compilation verification on all 3 languages.
- **Rollback / Recovery:** Revert verifier changes.
- **Commit Boundary:** `feat(migration): expand multi-level verification with toolchain discovery`

---

### GATE 5: Baseline Characterization & Closed-Loop Repair
- **Scope:**
  Implement `BaselineCharacterizer` in Stage 2 to discover and execute original test vectors/fixtures before transformation, storing immutable outputs in `workspace/baseline/` (chmod 444). Upgrade `BehaviorEquivalenceEngine` with data-type-specific comparison policies (monetary exact, status exact, schema exact, scientific float bounds). Integrate diagnostic error parser into Stage 7 and closed-loop repair into Stage 8 with bounded retry budgets.
- **Files Expected to Change:**
  - `packages/power_engines/src/autoforge_power_engines/migration/engine.py`
  - `packages/power_engines/src/autoforge_power_engines/migration/equivalence.py`
  - `packages/power_engines/src/autoforge_power_engines/migration/repair.py`
  - `packages/power_engines/tests/test_migration_closed_loop_repair.py`
- **Prerequisites:** Gate 4.
- **Tests to Execute:**
  - Injected defect test: verify automated diagnosis, repair attempt, and re-verification.
  - Equivalence engine test: verify vector comparison and data-type-specific tolerance evaluation.
- **Acceptance Criteria:**
  - `AC-20E-10` (Data-type-specific behavioral equivalence)
  - `AC-20E-13` (Bounded repair loop succeeds within iteration budget)
- **Evidence:** Successful repair test report and equivalence verification logs.
- **Rollback / Recovery:** Revert baseline and repair additions.
- **Commit Boundary:** `feat(migration): integrate baseline characterization and closed-loop repair`

---

### GATE 6: Packaging Hardening, Manifests & Standalone Delivery
- **Scope:**
  Harden Stage 10 (`PACKAGE`) and Stage 11 (`DELIVER`). Ensure `StandaloneCustomerMigrationGenerator` calls `CustomerDeliveryBuilder.create_archive(reproducible=True)` to create `dist/{project_name}.tar.gz`. Generate `artifacts/manifest.json` with cryptographic SHA-256 checksums. Enforce zero proprietary leakage.
- **Files Expected to Change:**
  - `packages/power_engines/src/autoforge_power_engines/migration/engine.py`
  - `packages/power_engines/src/autoforge_power_engines/migration/generator.py`
  - `packages/power_engines/tests/test_migration_packaging.py`
- **Prerequisites:** Gate 5.
- **Tests to Execute:**
  - Package extraction test: verify tarball structure, clean extraction, and SHA-256 checksum match.
  - Proprietary boundary test: verify zero `autoforge_` references in output files.
- **Acceptance Criteria:**
  - `AC-20E-04` (Path confinement verified)
  - `AC-20E-05` (Zero proprietary boundary violations)
  - `AC-20E-14` (Standalone distribution archive created)
- **Evidence:** Verified package archive and cryptographic manifest matching 100% of files.
- **Rollback / Recovery:** Revert generator modifications.
- **Commit Boundary:** `feat(migration): harden distribution archive creation and boundary sanitization`

---

### GATE 7: Three-Customer Commercial Validation Campaign
- **Scope:**
  Freeze synthetic customer repositories with pre-execution SHA-256 hashes:
  - Customer A: Apex Portfolio Analytics (Python Modernization)
  - Customer B: Veloce Cloud SaaS (JavaScript to TypeScript)
  - Customer C: AeroGrid Telecom (Java In-Process Modularization)
  Execute all three customer requests end-to-end through canonical API ingress (`AutoForgeApiService.execute_intent_pipeline`). Perform clean-room temporary extraction, install dependencies, run primary customer workflows, and verify behavioral equivalence under data-type policies.
- **Files Expected to Change:**
  - `docs/contracts/phase20e_customer_a_python_contract.json`
  - `docs/contracts/phase20e_customer_b_typescript_contract.json`
  - `docs/contracts/phase20e_customer_c_java_contract.json`
  - `scripts/run_phase20_e_commercial_validation_campaign.py`
- **Prerequisites:** Gate 6.
- **Tests to Execute:**
  - Campaign script executing end-to-end ingress, transformations, and independent acceptance tests.
- **Acceptance Criteria:**
  - `AC-20E-15` (Clean-room execution)
  - `AC-20E-16` (Customer A acceptance pass)
  - `AC-20E-17` (Customer B acceptance pass)
  - `AC-20E-18` (Customer C acceptance pass)
- **Evidence:** Complete campaign JSON report at `benchmarks/results/phase20_e_commercial_validation_campaign_*.json`.
- **Rollback / Recovery:** Clean temporary scratch workspaces; isolate failed run telemetry for diagnosis.
- **Commit Boundary:** `feat(migration): certify Phase 20-E via 3-customer commercial campaign`

---

### GATE 8: Platform Regression, Evidence Audit & Final Certification
- **Scope:**
  Run full regression test suite across Phase 20-E, shared platform packages, capability routing, and regression suites for Engines 20-A, 20-B, 20-C, 20-D. Perform independent evidence audit. Publish final commercial certification report. Synchronize Git remote.
- **Files Expected to Change:**
  - `docs/reports/PHASE_20E_CODE_MIGRATION_COMMERCIAL_CERTIFICATION_REPORT.md`
  - `docs/reports/PHASE_20E_FINAL_INDEPENDENT_EVIDENCE_AUDIT.md`
- **Prerequisites:** Gate 7.
- **Tests to Execute:**
  - `.venv/bin/pytest packages/power_engines/tests/`
  - `.venv/bin/pytest packages/composition/tests/`
  - `.venv/bin/pytest packages/kernel/tests/`
- **Acceptance Criteria:**
  - 100% test pass rate across all platform and commercial engine suites.
  - Zero uncommitted files; Git remote up to date with origin/main.
- **Evidence:** Signed final certification report and clean Git status.
- **Commit Boundary:** `docs(audit): publish Phase 20-E final independent commercial evidence audit report`
