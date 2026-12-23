# PHASE 20-E: ARCHITECTURAL CHALLENGE & SPECIFICATION CORRECTION REPORT
## Code Migration & Refactoring Power Engine

**Date:** November 19, 2026  
**Document Status:** FORMAL ARCHITECTURAL CHALLENGE AUDIT  
**Review Level:** Principal Software Architect, Senior Autonomous Systems Engineer, & Independent Verification Lead  

---

## 1. EXECUTIVE SUMMARY & PURPOSE OF THIS CHALLENGE

Following the initial audit and draft specification of Phase 20-E, an independent architectural challenge was conducted. The challenge identified critical gaps, over-generalizations, and specification risks in the initial drafts.

This report documents every identified architectural issue, its concrete resolution, its cross-document impact, and the resulting specification updates.

---

## 2. DETAILED CHALLENGE FINDINGS & RESOLUTIONS

### 2.1 Issue 1: Git Status & Working-Tree Boundary Representation
- **Challenge:** The initial audit stated the working tree was "clean", ignoring untracked files and uncommitted trailing newlines.
- **Architectural Risk:** Inaccurate reporting of repository state compromises provenance and violates strict change accounting.
- **Resolution:**
  - The repository state is explicitly documented with complete transparency:
    - Active branch: `main`
    - HEAD commit: `f35b943` (`docs(audit): publish Phase 20-D final independent commercial evidence audit report`)
    - Remote tracking: Up to date with `origin/main`
    - Modified tracked files: `docs/reports/PHASE_20D_FINAL_INDEPENDENT_EVIDENCE_AUDIT.md` (trailing newline)
    - Untracked files: Historical benchmark outputs, prior phase documentation, and the seven Phase 20-E specification files.
  - Invariant enforced: No production source files have been or will be modified during the specification phase.

---

### 2.2 Issue 2: Canonical Execution-Path Traceability & Component Roles
- **Challenge:** The initial architecture diagram omitted key canonical execution components: `KernelExecutionEngineAdapter`, `ExecutionEngine`, `ExecutionOutcome`, workers, `ReviewEngine`, and `ArtifactManager`.
- **Architectural Risk:** Obscured how the engine integrates into AutoForge's shared execution, review, and recovery infrastructure, creating the impression of a disconnected execution path.
- **Resolution:**
  - Full canonical pipeline traced from actual source code without invented interfaces:
    $$\text{API} \to \text{Kernel} \to \text{DefaultOrchestrationEngine} \to \text{KernelExecutionEngineAdapter} \to \text{CommercialCapabilityRouter} \to \text{CodeMigrationPowerEngine} \to \text{ExecutionEngine} \to \text{ExecutionOutcome} \to \text{ReviewEngine} \to \text{ArtifactManager} \to \text{Delivery}$$
  - Specific source locations identified:
    - API Ingress: `apps/api/src/autoforge_api/service.py` (`AutoForgeApiService.execute_intent_pipeline`)
    - Kernel: `packages/kernel/src/autoforge_kernel/kernel.py` (`Kernel.submit_request`)
    - Canonical Orchestrator: `packages/kernel/src/autoforge_kernel/orchestration.py:37` (`DefaultOrchestrationEngine`)
    - Seam Adapter: `packages/composition/src/autoforge_composition/kernel_adapters.py:270` (`KernelExecutionEngineAdapter.execute_loop`)
    - Commercial Capability Router: `packages/composition/src/autoforge_composition/capability_router.py:253` (`CommercialCapabilityRouter`)
    - Power Engine: `packages/power_engines/src/autoforge_power_engines/migration/engine.py:36` (`CodeMigrationPowerEngine`)
    - Execution Engine: `packages/execution/src/autoforge_execution/engine.py` (`ExecutionEngine`)
    - Execution Outcome: `packages/composition/src/autoforge_composition/execution_outcome.py` (`ExecutionOutcome`)
    - Review & Validation: `packages/review/src/autoforge_review/` (`ReviewEngine`, `ReviewScorecard`)
    - Artifact Storage: `packages/artifacts/src/autoforge_artifacts/` (`ArtifactManager`)
    - Customer Packaging: `packages/power_engines/src/autoforge_power_engines/delivery/` (`CustomerDeliveryBuilder`)

---

### 2.3 Issue 3: Disambiguation of Existing Prototype vs. New Production Implementation
- **Challenge:** The initial audit created ambiguity regarding what code was already functional versus what was merely stubbed or unbuilt.
- **Architectural Risk:** Misleading assumptions that Phase 20-E was already partially complete.
- **Resolution:**
  - **What genuinely exists:**
    - Directory structure and Pydantic skeleton classes (`spec.py`, `inventory.py`, `analysis.py`, `plan.py`, `risk.py`, `approval.py`, `completeness.py`, `safety.py`, `telemetry.py`).
    - Basic routing registration in `CommercialCapabilityRouter` (`CAPABILITY_MIGRATION`).
    - Base `PowerEngine` 11-stage lifecycle structure in `packages/power_engines/src/autoforge_power_engines/base.py`.
  - **What is only a prototype / stub:**
    - `MigrationStrategyRegistry`: Only contains `CobolToJavaSpringStrategy` (reused from Phase 18-G/20-A) and a 30-line regex-based `PythonModernizationStrategy`.
    - `VerificationEngine`: Only does Python `ast.parse` and Java brace counts; lacks TypeScript validation; hardcodes `shutil.which("javac")`.
    - `BoundedRepairEngine`: Generic heuristic stub without language-specific diagnostic parsing.
    - `StandaloneCustomerMigrationGenerator`: Only copies target files; does not build reproducible `.tar.gz` distribution archives.
    - `_build_migration_spec` in `capability_router.py`: Drops all customer governance and build parameters.
  - **What is missing and must be developed:**
    - Real CPython AST-based `PythonModernizationStrategy`.
    - Real `JavaScriptToTypeScriptStrategy`.
    - Real in-process `JavaModernizationStrategy`.
    - Multi-toolchain discovery and offline verifier matrix.
    - Baseline characterization engine in Stage 2.
    - Data-type-specific behavioral equivalence comparison engine.
    - Distribution tarball packaging and boundary hardening.

---

### 2.4 Issue 4: Tightening Customer A — Preserving Behavior vs. Unsolicited New Features
- **Challenge:** The draft brief proposed introducing Pydantic domain models and an unsolicited FastAPI HTTP service for Customer A.
- **Architectural Risk:** Violates the foundational rule that migrations must not alter public contracts or invent unsolicited product capabilities. A customer wanting portfolio analytics refactored should not receive an unexpected web service or third-party schema library.
- **Resolution:**
  - Removed FastAPI and Pydantic from Customer A requirements.
  - Customer A is specified as preserving the exact existing CLI and module API contracts (`portfolio_engine.py` / `calculate_portfolio_risk`).
  - Structural changes are strictly limited to:
    1. Internal modular decomposition (e.g., `models.py` using standard library `dataclasses` and typed dicts, `analytics.py`, `portfolio.py`, `cli.py`).
    2. Python 3.12 syntax and PEP 484 type annotations (`from __future__ import annotations`, `typing`).
    3. `pyproject.toml` packaging.
    4. Migrated and synthesized `pytest` test suite verifying calculation invariance.

---

### 2.5 Issue 5: Tightening Customer C — In-Process Modularization vs. Microservices
- **Challenge:** The draft brief mentioned Spring Boot microservices and REST endpoints for Customer C without architectural justification.
- **Architectural Risk:** Introducing distributed systems complexities, network latency, and service boundary concerns into a legacy Java batch/telecom application where in-process modularization is appropriate.
- **Resolution:**
  - Explicitly scoped Customer C as an **in-process modular refactoring**:
    1. Package boundaries: `com.aerogrid.cdr.domain`, `com.aerogrid.cdr.service`, `com.aerogrid.cdr.gateway`, `com.aerogrid.cdr.ledger`.
    2. Extracted interfaces: `RatingEngineService`, `CDRParser`, `AccountLedgerService`.
    3. Dependency direction: Inward towards clean domain models; services depend on interfaces; zero cyclic dependencies.
    4. Public contracts: Strict preservation of existing method signatures and batch file streaming contracts.
    5. Build setup: Standard Maven `pom.xml` targeting OpenJDK 17/27 without heavyweight microservice frameworks.
    6. Deployment: In-process modular application executable via standard Java runtime (`java -cp` or `java -jar`).

---

### 2.6 Issue 6: Data-Type-Specific Behavioral Equivalence Policies
- **Challenge:** The draft specification relied on a single global float tolerance ($10^{-6}$) across all fields.
- **Architectural Risk:** False positives or silent regressions where monetary amounts or discrete identifiers are rounded, while scientific floats fail due to strictness.
- **Resolution:**
  - Replaced the single tolerance with explicit, data-type-specific comparison policies:
    1. **Identifiers (IDs, keys, UUIDs):** Exact match (case-sensitive string equality).
    2. **Monetary Values:** Exact decimal representation (using Python `Decimal`, Java `BigDecimal`, or integer cents). Zero floating-point drift permitted.
    3. **Statuses & Enums:** Exact string/enum value equality.
    4. **Schemas & Field Presence:** Exact key set and types matching baseline.
    5. **Strings & Text:** Exact byte/character equality unless whitespace normalization is explicitly requested.
    6. **Scientific / Statistical Floats:** Field-specific tolerance ($\epsilon = 10^{-5}$ for portfolio variance/volatility; documented per field).
    7. **Timestamps:** Exact UTC ISO-8601 representation; explicit millisecond/second precision handling.
    8. **Collections / Arrays:** Defined ordering if sequence-dependent; multiset equality if order-independent; exact duplicate preservation.
    9. **Non-Deterministic Behavior:** Explicitly isolated, mocked, or bounded (fixed PRNG seeds during verification runs).
    10. **Missing Baseline / Unexecutable Code:** Explicitly classified as `UNKNOWN_BASELINE`. Never treated as preserved behavior. Requires explicit human escalation.

---

### 2.7 Issue 7: Hardened Toolchains, Compiler Discovery & Offline Execution
- **Challenge:** The draft suggested dynamic `npx --yes typescript tsc` (which fetches over the public network at runtime) and hardcoded single-machine paths (`/opt/homebrew/opt/openjdk/bin/javac`).
- **Architectural Risk:** Network non-determinism, supply-chain vulnerabilities, and machine-specific build failures.
- **Resolution:**
  - **Toolchain Discovery & Pinning:**
    - Python: CPython 3.12 from active environment (`.venv/bin/python`).
    - TypeScript: Pinned local `node_modules` compiler or host Node.js runtime. Disallowed dynamic network fetching via `npx --yes` during customer execution.
    - Java: Dynamic discovery algorithm:
      1. Inspect `JAVA_HOME`.
      2. Probe `/opt/homebrew/opt/openjdk/bin/javac` and `/opt/homebrew/opt/openjdk@21/bin/javac`.
      3. Probe `/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/javac`.
      4. Fallback to `shutil.which("javac")`.
      5. Validate by executing `javac -version` and checking exit code 0.
  - **Air-Gapped / Offline Execution:** All transformations, builds, and verifications must execute strictly offline without fetching unverified external packages.
  - **Dependency Auditing:** Dependencies must be locked via `package-lock.json`, `poetry.lock`/`requirements.txt`, or Maven local cache, and checked for vulnerabilities and license compliance.

---

### 2.8 Issue 8: Pre-Transformation Baseline Characterization in the 11-Stage Lifecycle
- **Challenge:** The initial lifecycle lacked a dedicated stage or protocol for establishing pre-transformation baselines.
- **Architectural Risk:** Measuring equivalence without an immutable, recorded ground truth.
- **Resolution:**
  - Formalized **Baseline Characterization** as an explicit sub-stage of Stage 2 (`_stage_understand_analyze`):
    1. Automated discovery of existing test suites, input fixtures, and CLI entry points.
    2. Execution of original codebase in an isolated baseline sandbox (`customer_input_baseline`).
    3. Storage of golden-master outputs, exit codes, and test vector results in an immutable directory (`workspace/baseline/`) with SHA-256 hashes recorded immediately.
    4. Write-protecting baseline artifacts (chmod 444) to prevent tampering during transformation.
    5. Re-running the baseline outputs during Stage 6 (`_stage_verify`) against target outputs using the data-type-specific policies.

---

### 2.9 Issue 9: Refinement of the 18 Acceptance Criteria
- **Challenge:** Several acceptance criteria were vulnerable to being satisfied by successful compilation alone, or lacked explicit evidence artifacts.
- **Resolution:**
  - Revised all 18 criteria (`AC-20E-01` to `AC-20E-18`):
    - Added explicit distinction between syntax/compilation checks (`AC-20E-08`, `AC-20E-09`) and behavioral equivalence checks (`AC-20E-10`, `AC-20E-11`).
    - Added offline execution and toolchain discovery criterion (`AC-20E-03`).
    - Enforced monetary and scientific data-type policies in equivalence validation (`AC-20E-10`).
    - Added explicit evidence locations in all criteria.

---

### 2.10 Issue 10: Re-Evaluation of the Eight Implementation Gates
- **Challenge:** Gate definitions lacked explicit rollback considerations, commit boundaries, and platform regression triggers.
- **Resolution:**
  - Detailed each of the 8 gates with:
    - Exact scope and files to change.
    - Explicit prerequisites.
    - Specific tests and passing criteria.
    - Defined evidence artifacts.
    - Rollback and recovery actions.
    - Atomic commit boundaries.

---

## 3. SUMMARY OF SPECIFICATION UPDATES

All seven master specification files have been updated in-place to reflect these corrections:
1. `PHASE_20E_EXISTING_CAPABILITY_AUDIT.md`: Accurate Git state, detailed component inventory, clarified prototype vs. production status.
2. `PHASE_20E_COMMERCIAL_REQUIREMENTS.md`: Data-type comparison policies, hardened toolchains, scope tightening.
3. `PHASE_20E_ARCHITECTURE_DESIGN.md`: Complete canonical execution path diagram, baseline characterization protocol, toolchain discovery design.
4. `PHASE_20E_ACCEPTANCE_CONTRACTS.md`: 18 hardened, machine-verifiable criteria with data-type policies and unambiguous pass/fail conditions.
5. `PHASE_20E_CUSTOMER_CAMPAIGN_SPECIFICATION.md`: Corrected Customer A (modular Python, no FastAPI/Pydantic) and Customer C (in-process modular Java, no microservices).
6. `PHASE_20E_CERTIFICATION_PLAN.md`: Comprehensive gate evaluations including offline toolchain checks and immutable baseline verification.
7. `PHASE_20E_IMPLEMENTATION_ROADMAP.md`: Rigorous 8-gate sequential roadmap with prerequisites, rollback plans, and atomic commit discipline.

---

## 4. REMAINING DECISIONS AWAITING EXPLICIT APPROVAL

The following decisions are submitted for your explicit architectural approval:
1. **Approval of in-process modularization for Customer C:** Confirming the elimination of microservice/Spring Boot overhead in favor of pure in-process modular Java (OpenJDK 27 + Maven).
2. **Approval of strict behavior preservation for Customer A:** Confirming the elimination of unsolicited FastAPI and Pydantic in favor of standard library `dataclasses`, Python 3.12 syntax, and preserved CLI/module interfaces.
3. **Approval of the 8-Gate Implementation Roadmap:** Confirming the sequential gates and readiness to proceed with Gate 1 upon explicit authorization.
