# PHASE 20-E: ACCEPTANCE CONTRACTS SPECIFICATION (REVISED)
## Code Migration & Refactoring Power Engine

**Date:** November 19, 2026  
**Document Status:** FORMAL SPECIFICATION — REVISED AFTER ARCHITECTURAL CHALLENGE  
**Verification Level:** Deterministic, Machine-Verifiable & Independent  

---

## 1. ACCEPTANCE CONTRACT MATRIX OVERVIEW

The acceptance framework defines 18 measurable, machine-verifiable criteria categorized across Architecture, Ingestion, Transformation, Multi-Level Verification, Behavioral Equivalence, Repair, Packaging, and Campaign Acceptance.

> [!CRITICAL]
> **Compilation Is Not Equivalence:** Successful compilation or parsing alone NEVER satisfies a behavioral preservation contract. Behavioral equivalence must be proven through data-type-specific comparisons against immutable pre-transformation baselines.

---

## 2. DETAILED ACCEPTANCE CONTRACTS

### 2.1 Architecture & Pipeline Convergence Contracts

#### `AC-20E-01`: Canonical Production Orchestrator Invariance
- **Requirement:** Customer migration requests must be orchestrated exclusively by `DefaultOrchestrationEngine` without bypassing the canonical execution path.
- **Test Method:** Inspect execution trace and call stack during canonical API ingress (`AutoForgeApiService.execute_intent_pipeline`).
- **Expected Result:** `DefaultOrchestrationEngine` manages task state, dispatches to `KernelExecutionEngineAdapter`, records `ExecutionOutcome`, and stores routed evidence in `ArtifactManager`.
- **Failure Condition:** Any alternate orchestrator or direct engine execution outside the canonical pipeline.
- **Evidence Location:** `benchmarks/results/phase20_e_commercial_validation_campaign_*.json` (`canonical_pipeline_trace`).

#### `AC-20E-02`: Commercial Capability Router Full Parameter Forwarding
- **Requirement:** `CommercialCapabilityRouter` must recognize `"code_migration"` (and aliases `"migration"`, `"code_migration_refactoring"`) and resolve it to `CodeMigrationPowerEngine`, while forwarding all 15 customer specification parameters without loss.
- **Test Method:** Automated routing unit tests verifying router dispatch, parameter extraction, and spec construction.
- **Expected Result:** Router constructs `CustomerMigrationSpecification` with 100% parameter fidelity and returns `RoutedExecution` on completion.
- **Failure Condition:** `UnknownCapabilityError`, fallback to generic execution, or discarded parameters.
- **Evidence Location:** Unit tests `packages/composition/tests/test_capability_routing.py` and campaign telemetry.

#### `AC-20E-03`: Local MLX Authority & Offline Toolchain Execution
- **Requirement:** All AI-assisted operations must invoke the approved local MLX server (`http://127.0.0.1:19801/v1`) running `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`. Zero Ollama, zero cloud fallback. Compilers and tools must execute offline without dynamic package fetching (e.g. no `npx --yes` downloads).
- **Test Method:** Audit HTTP request telemetry during migration runs; check model name, port 19801, token generation metrics, and verify offline process execution.
- **Expected Result:** 100% of LLM calls resolve to `http://127.0.0.1:19801/v1` with token generation > 0; all toolchain operations succeed offline.
- **Failure Condition:** Calls to port 11434, external cloud APIs, or outbound network calls during compilation.
- **Evidence Location:** Campaign JSON report `inference_telemetry` and process audit logs.

---

### 2.2 Ingestion & Safety Contracts

#### `AC-20E-04`: Safe Ingestion & Path Confinement
- **Requirement:** Codebase ingestion must prevent path traversal, symlink escapes, and unauthorized file access.
- **Test Method:** Attempt extraction of malicious tarball with `../` path traversal and symlinks pointing to `/etc/passwd`.
- **Expected Result:** `SecurityViolationError` raised; extraction halted; zero files written outside the designated scratch directory.
- **Failure Condition:** Any file written outside workspace boundaries or path escape permitted.
- **Evidence Location:** Unit test `packages/power_engines/tests/test_migration_security_sandboxing.py`.

#### `AC-20E-05`: Proprietary Boundary Sanitization
- **Requirement:** Packaged deliverables must contain zero AutoForge internal package imports, proprietary paths, or leaked developer keys.
- **Test Method:** Automated grep across all extracted files in the final deliverable for `autoforge_`, `/Developer/AutoForge-AI-OS`, and internal tokens.
- **Expected Result:** Zero proprietary matches found (`violations_count == 0`).
- **Failure Condition:** Any proprietary import or internal path leaked into customer source files.
- **Evidence Location:** Deliverable report `DELIVERY_REPORT.md` and campaign manifest audit.

---

### 2.3 Transformation & Strategy Contracts

#### `AC-20E-06`: Completeness Accounting (100% Source File Traceability)
- **Requirement:** Every single source file from the customer input must be accounted for in the migration manifest as TRANSFORMED, COPY_AS_IS, or EXCLUDED.
- **Test Method:** Compare customer input file inventory against `COMPLETENESS_MANIFEST.json`.
- **Expected Result:** Total source files == Transformed + Copied + Excluded (`unsupported_count == 0`, `is_complete == True`).
- **Failure Condition:** Any original file dropped without an explicit, recorded reason.
- **Evidence Location:** `reports/COMPLETENESS_MANIFEST.json` in deliverable.

#### `AC-20E-07`: Unresolved Marker & Forbidden Remnant Rejection
- **Requirement:** Transformed source files must contain no unresolved markers (`TODO: MIGRATE`, `FIXME: UNRESOLVED`, `<<<...>>>`) or forbidden legacy constructs.
- **Test Method:** Automated regex scan in `VerificationEngine.check_markers_and_forbidden`.
- **Expected Result:** Status `PASS` with zero unresolved markers or forbidden remnants.
- **Failure Condition:** Code emitted with placeholder comments or legacy syntax remnants.
- **Evidence Location:** `reports/VERIFICATION_REPORT.md`.

---

### 2.4 Compilation & Syntax Verification Contracts

#### `AC-20E-08`: Deterministic Syntax & Parsing Verification
- **Requirement:** All transformed files must be syntactically valid according to the target language parser.
- **Test Method:** CPython `ast.parse` for Python, TypeScript compiler AST for TypeScript, structural validation for Java.
- **Expected Result:** 100% of target files pass syntax checks.
- **Failure Condition:** Any syntax error or malformed code generated.
- **Evidence Location:** `reports/VERIFICATION_REPORT.md` (`syntax_check`).

#### `AC-20E-09`: Compilation & Type Checking Verification
- **Requirement:** Applications must compile cleanly under the appropriate target compiler without errors.
  - Python: Bytecode compiles via `py_compile.compile`.
  - TypeScript: `tsc --noEmit` exits with code 0 (zero type errors) using pinned local compiler.
  - Java: OpenJDK 27 (`javac`) exits with code 0 via dynamic platform discovery.
- **Test Method:** Execute compilation check via `VerificationEngine.check_compilation` using discovered toolchains.
- **Expected Result:** Compilation status `PASS` across all target units.
- **Failure Condition:** Any compilation error or unhandled compiler diagnostic.
- **Evidence Location:** Unit verification reports in `reports/VERIFICATION_REPORT.md`.

---

### 2.5 Behavioral Preservation & Equivalence Contracts (Non-Compilation)

#### `AC-20E-10`: Data-Type-Specific Behavioral Equivalence
- **Requirement:** The migrated application must produce identical outputs to baseline vectors under strict data-type policies:
  - Identifiers: Exact match.
  - Monetary values: Exact decimal match (zero drift).
  - Statuses/Enums: Exact equality.
  - Schemas: Exact structural match.
  - Strings: Exact byte/character equality.
  - Scientific floats: Documented field-specific bound ($\epsilon \le 10^{-5}$).
  - Timestamps: Normalized UTC ISO-8601 equality.
- **Test Method:** Execute baseline vectors on original codebase; capture golden masters in Stage 2; execute identical vectors on migrated codebase in Stage 6; evaluate diffs per data-type policy.
- **Expected Result:** 100% of comparison vectors satisfy their respective data-type policy.
- **Failure Condition:** Any drift in monetary values, altered identifiers, or float error exceeding $\epsilon$.
- **Evidence Location:** `reports/VERIFICATION_REPORT.md` (`behavior_equivalence`).

#### `AC-20E-11`: Existing Test Suite Preservation & Migration
- **Requirement:** Existing automated test suites present in the original codebase must be migrated to the target framework and pass 100%.
- **Test Method:** Run migrated test suite using the target test runner (`pytest` for Python, `npm test` for TypeScript, `mvn test` for Java).
- **Expected Result:** 100% of migrated original tests pass cleanly.
- **Failure Condition:** Test failures or silent deletion of existing test cases.
- **Evidence Location:** Test execution results in campaign report.

#### `AC-20E-12`: Generated Regression Test Suite Execution
- **Requirement:** The engine must synthesize complementary regression tests exercising public functions and interfaces.
- **Test Method:** Execute generated tests in `tests/` directory during verification.
- **Expected Result:** All generated tests pass, verifying module imports, boundary conditions, and primary logic.
- **Failure Condition:** Generated tests fail or fail to cover transformed modules.
- **Evidence Location:** `tests/` directory in customer package and test execution logs.

---

### 2.6 Repair & Fault Recovery Contracts

#### `AC-20E-13`: Bounded Closed-Loop Failure Repair
- **Requirement:** When a unit fails syntax, compilation, or tests, the engine must diagnose the defect, attempt targeted repair, and re-verify.
- **Test Method:** Inject an intentional syntax/type defect into a unit and verify repair loop activation.
- **Expected Result:** Defect diagnosed; targeted repair applied; repaired unit passes verification within `max_repair_iterations` budget.
- **Failure Condition:** Infinite retry loop, exceeding iteration budget, or declaring success on unverified code.
- **Evidence Location:** Campaign JSON report `repair_cycle_evidence`.

---

### 2.7 Packaging, Distribution & Deployment Contracts

#### `AC-20E-14`: Standalone Distribution Archive Creation
- **Requirement:** The deliverable package must include a compressed release archive `dist/{project_name}.tar.gz` and cryptographic checksum manifest `artifacts/manifest.json`.
- **Test Method:** Verify existence of `.tar.gz` archive; verify all extracted files match the SHA-256 hashes in `manifest.json`.
- **Expected Result:** Archive exists, extracts cleanly without error, and 100% of file checksums match.
- **Failure Condition:** Missing archive, corrupt tar headers, or checksum mismatch.
- **Evidence Location:** Extracted archive directory and manifest audit.

#### `AC-20E-15`: Clean-Room Independent Deployment & Execution
- **Requirement:** The deliverable must execute independently in a clean temporary directory without relying on AutoForge's internal repo or workspace.
- **Test Method:** Extract archive into isolated directory (`/tmp/clean_room_*`); install dependencies; run primary CLI command / entrypoint.
- **Expected Result:** Application executes cleanly, processes sample inputs, produces valid outputs, and terminates with exit code 0.
- **Failure Condition:** `ModuleNotFoundError`, missing local file dependency, or crash on startup.
- **Evidence Location:** Subprocess logs and clean-room acceptance test output.

---

### 2.8 Customer Campaign Acceptance Contracts

#### `AC-20E-16`: Customer A (Python Modernization) Acceptance
- **Requirement:** Legacy monolithic Python application modernized to Python 3.12 modular architecture with typing and pytest, preserving exact CLI and public module interfaces (NO unsolicited FastAPI, NO unsolicited Pydantic).
- **Test Method:** Execute canonical job via API; verify AST validity; run pytest; execute CLI workflow with sample portfolio; check clean-room execution.
- **Expected Result:** All 5 primary workflows produce exact financial calculations; tests pass; clean-room execution succeeds.
- **Failure Condition:** Type/syntax errors, monetary calculation drift, or altered CLI flags.
- **Evidence Location:** `benchmarks/results/phase20_e_commercial_validation_campaign_*.json` (Customer A block).

#### `AC-20E-17`: Customer B (JavaScript to TypeScript) Acceptance
- **Requirement:** CommonJS/ES5 JavaScript application converted to strict TypeScript with `tsconfig.json`, strict interfaces, and zero compilation errors.
- **Test Method:** Execute canonical job via API; run `tsc --noEmit`; run test suite on Node.js; execute billing calculation workflow; check clean-room execution.
- **Expected Result:** Zero TypeScript type errors; identical JSON outputs to baseline; tests pass.
- **Failure Condition:** Any `tsc` compilation error, runtime `TypeError`, or broken module export.
- **Evidence Location:** `benchmarks/results/phase20_e_commercial_validation_campaign_*.json` (Customer B block).

#### `AC-20E-18`: Customer C (Java In-Process Modularization) Acceptance
- **Requirement:** Legacy monolithic Java application refactored into decoupled in-process modular services with clean Maven project structure and OpenJDK compilation (NO unsolicited microservices).
- **Test Method:** Execute canonical job via API; compile with OpenJDK 27 `javac`; run golden-master CDR batch vectors; verify record parity; check clean-room execution.
- **Expected Result:** 100% OpenJDK compilation pass; golden-master CDR vectors match baseline record-for-record; clean-room execution succeeds.
- **Failure Condition:** Compilation failure, broken package structure, or behavioral divergence.
- **Evidence Location:** `benchmarks/results/phase20_e_commercial_validation_campaign_*.json` (Customer C block).
