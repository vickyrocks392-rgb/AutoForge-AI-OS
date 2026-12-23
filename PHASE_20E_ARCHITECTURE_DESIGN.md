# PHASE 20-E: ARCHITECTURE DESIGN SPECIFICATION (REVISED)
## Code Migration & Refactoring Power Engine

**Date:** November 19, 2026  
**Document Status:** FORMAL SPECIFICATION — REVISED AFTER ARCHITECTURAL CHALLENGE  
**Architecture Authority:** Canonical AutoForge Operating System Architecture (Post Gate F / Phase 20 Suite)  

---

## 1. ARCHITECTURAL INVARIANTS & INTEGRATION TOPOLOGY

Phase 20-E integrates the Code Migration & Refactoring Power Engine into AutoForge AI-OS while preserving all existing architectural invariants:

1. **Single Production Orchestrator:** `DefaultOrchestrationEngine` (`packages/kernel/src/autoforge_kernel/orchestration.py:37`) remains the sole orchestrator.
2. **Single Commercial Capability Router:** `CommercialCapabilityRouter` (`packages/composition/src/autoforge_composition/capability_router.py:253`) remains the sole commercial router.
3. **Complete Canonical Execution Path:**
   $$\text{API} \longrightarrow \text{Kernel} \longrightarrow \text{DefaultOrchestrationEngine} \longrightarrow \text{KernelExecutionEngineAdapter} \longrightarrow \text{CommercialCapabilityRouter} \longrightarrow \text{CodeMigrationPowerEngine} \longrightarrow \text{ExecutionEngine} \longrightarrow \text{ExecutionOutcome} \longrightarrow \text{ReviewEngine} \longrightarrow \text{ArtifactManager} \longrightarrow \text{Delivery}$$
4. **Frozen Inference Topology:** Local-first MLX server running on Apple Silicon M6 Metal at `http://127.0.0.1:19801/v1` with authority model `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`. Zero Ollama, zero cloud fallback.
5. **No Parallel Execution Lifecycles:** Uses the established 11-stage `PowerEngine` lifecycle with baseline characterization integrated into Stage 2.

---

## 2. SYSTEM ARCHITECTURE & COMPONENT TOPOLOGY

```mermaid
flowchart TD
    subgraph ClientBoundary["1. Customer Ingress Boundary"]
        API["AutoForgeApiService\n(execute_intent_pipeline)"]
        Kernel["Kernel Core\n(submit_request)"]
    end

    subgraph CanonicalCore["2. Canonical Orchestration (O-2)"]
        DOE["DefaultOrchestrationEngine\n(execute_task / execute_loop)"]
        KEEA["KernelExecutionEngineAdapter\n(_execute_commercial_loop)"]
        CCR["CommercialCapabilityRouter\n(invoke: 'code_migration')"]
    end

    subgraph PowerEngineSubsystem["3. Code Migration Power Engine (11-Stage Lifecycle)"]
        CMPE["CodeMigrationPowerEngine\n(11-Stage State Machine)"]
        Inv["Stage 1: CodebaseInventoryEngine\n(LOC/NLOC, File Classifications)"]
        Base["Stage 2: BaselineCharacterizer\n(Golden Masters, Test Vectors)"]
        Plan["Stage 3: MigrationPlanner\n(Units, Topological Order, Risk)"]
        Trans["Stage 4: TransformationPipeline\n(Atomic Unit Transforms)"]
        Obs["Stage 5: Observe & Build\n(Compilation Readiness)"]
        Ver["Stage 6: VerificationEngine\n(Syntax, Compilation, Typecheck)"]
        Equiv["Stage 6: BehaviorEquivalenceEngine\n(Type-Specific Equivalence Policies)"]
        Diag["Stage 7: Failure Diagnoser\n(Compiler/Test Error Parsing)"]
        Rep["Stage 8: BoundedRepairEngine\n(Closed-Loop MLX Repair)"]
        ReVer["Stage 9: Re-Verification\n(Scorecard Reconciliation)"]
        Pack["Stage 10: StandaloneCustomerMigrationGenerator\n(Delivery Package Assembly)"]
        Deliv["Stage 11: CustomerDeliveryBuilder\n(Zero-Leakage Sanitization, Manifest, Tarball)"]
    end

    subgraph CanonicalOutcome["4. Canonical Review & Outcome"]
        ExecEngine["ExecutionEngine\n(Workforce Dispatcher)"]
        ExecOutcome["ExecutionOutcome\n(from_routed_execution)"]
        Review["ReviewEngine\n(Deterministic Scorecard Review)"]
        Artifacts["ArtifactManager\n(Durable Manifest Storage)"]
    end

    subgraph PlatformServices["5. Shared Platform Infrastructure"]
        MLX["GenericHTTPModelProvider\n(Port 19801: Qwen3-Coder-30B)"]
        Toolchains["ToolchainDiscoveryService\n(CPython 3.12, OpenJDK 27, Node/TypeScript)"]
    end

    API --> Kernel
    Kernel --> DOE
    DOE --> KEEA
    KEEA --> CCR
    CCR --> CMPE

    CMPE --> Inv
    CMPE --> Base
    CMPE --> Plan
    CMPE --> Trans
    Trans --> MLX
    CMPE --> Obs
    CMPE --> Ver
    Ver --> Toolchains
    CMPE --> Equiv
    CMPE --> Diag
    CMPE --> Rep
    Rep --> MLX
    CMPE --> ReVer
    CMPE --> Pack
    Pack --> Deliv

    CMPE --> ExecEngine
    ExecEngine --> ExecOutcome
    ExecOutcome --> Review
    Review --> DOE
    KEEA --> Artifacts
```

---

## 3. DETAILED 11-STAGE LIFECYCLE SEQUENCE & BASELINE PROTOCOL

```mermaid
sequenceDiagram
    autonumber
    participant K as AutoForge Kernel
    participant DOE as DefaultOrchestrationEngine
    participant KEEA as KernelExecutionEngineAdapter
    participant CCR as CommercialCapabilityRouter
    participant E as CodeMigrationPowerEngine
    participant B as Baseline Characterizer
    participant T as Transformation Pipeline
    participant V as Verification & Equivalence
    participant Rep as Bounded Repair Engine
    participant G as Delivery Packager
    participant AM as Artifact Manager

    K->>DOE: execute_task(task_id, configuration)
    DOE->>KEEA: execute_loop('coding', loop_input, context)
    KEEA->>CCR: invoke('code_migration', project_id, request_text, config)
    CCR->>E: execute_lifecycle(spec)
    activate E

    rect rgb(240, 248, 255)
    Note over E: Stage 1: INTAKE & INVENTORY
    E->>E: safe_extract_archive / validate_path_confinement
    E->>E: CodebaseInventory (LOC, NLOC, file mapping)
    end

    rect rgb(245, 245, 245)
    Note over E,B: Stage 2: UNDERSTAND, ANALYZE & BASELINE CHARACTERIZATION
    E->>B: discover_and_run_baseline_vectors()
    B-->>E: Store immutable outputs in workspace/baseline/ (chmod 444)
    E->>E: SourceAnalysisReport (Entities, dependencies, risk)
    end

    rect rgb(255, 250, 240)
    Note over E: Stage 3: PLAN & RISK ASSESSMENT
    E->>E: MigrationPlan (Units, Topological Order, Approval Gates)
    end

    rect rgb(240, 255, 240)
    Note over E,T: Stage 4: EXECUTE / TRANSFORM
    E->T: transform_units(plan, context)
    T-->>E: TransformationRecords (Before/After SHA-256)
    end

    rect rgb(255, 255, 240)
    Note over E,V: Stage 5 & 6: OBSERVE, COMPILE & VERIFY BEHAVIOR
    E->>V: check_compilation() [CPython, tsc, javac]
    E->>V: evaluate_equivalence_against_baseline(data_type_policies)
    V-->>E: UnitVerificationReports (PASS / FAIL / INCONCLUSIVE)
    end

    alt Has Failing Units (and iterations <= max_repair_iterations)
        rect rgb(255, 240, 245)
        Note over E,Rep: Stage 7, 8 & 9: DIAGNOSE, REPAIR & RE-VERIFY
        E->>Rep: execute_repair_loop(failing_units, diagnostics)
        Rep-->>E: BoundedRepairReport (repaired_status)
        E->>V: re_verify_scorecard()
        end
    end

    rect rgb(248, 248, 255)
    Note over E,G: Stage 10 & 11: PACKAGE & DELIVER
    E->>G: assemble_deliverable_and_tarball(reproducible=True)
    G-->>E: PackageResult (dist/{project}.tar.gz, manifest.json)
    end

    E-->>CCR: PowerEngineResult (success, delivery_dir, scorecard)
    deactivate E
    CCR-->>KEEA: RoutedExecution
    KEEA->>AM: store(routed_evidence, manifest, metrics)
    KEEA-->>DOE: loop_completion_dict (status, passed, scorecard)
```

---

## 4. BASELINE CHARACTERIZATION PROTOCOL (STAGE 2)

Baseline characterization is executed in Stage 2 prior to any source transformations:
1. **Fixture & Test Discovery:** Inspects customer input for existing test suites (`pytest`, `unittest`, `npm test`, JUnit), CLI examples, or sample data files.
2. **Sandbox Execution:** Runs the original code inside an isolated staging directory (`workspace/customer_input_baseline/`).
3. **Capture Outputs:** Captures stdout, stderr, exit codes, return data structures, and generated files.
4. **Immutable Storage:** Stores captured data in `workspace/baseline/` with immediate SHA-256 calculation and read-only permissions (`chmod 444`).
5. **Handling Missing Baseline:** If no tests or executable fixtures exist, the engine marks the project baseline as `UNKNOWN_BASELINE`. Missing tests are NEVER assumed to imply equivalence.

---

## 5. PLUGGABLE STRATEGY SUBSYSTEM (`MigrationStrategyRegistry`)

Transformations are strictly decoupled from the lifecycle state machine via language-specific strategies:

### 5.1 `PythonModernizationStrategy` (Customer A)
- **Scope:** In-place structural modernization of Python applications.
- **Transformations:**
  - Standard library `ast` parsing and AST rewriting for modern Python 3.12 syntax.
  - Adding PEP 484 type annotations (`from __future__ import annotations`, `typing`).
  - Modularizing god-scripts into internal domain models (`dataclasses`), service modules, and entrypoints.
  - Preserving exact CLI flags, argument parsing, public function names, and module imports.
  - Generating comprehensive `pytest` regression tests.
  - Creating modern `pyproject.toml` configuration.
  - **Prohibitions:** NO unsolicited FastAPI HTTP services, NO unsolicited Pydantic models.

### 5.2 `JavaScriptToTypeScriptStrategy` (Customer B)
- **Scope:** Type-safe migration of CommonJS/ES5 JavaScript to strict TypeScript.
- **Transformations:**
  - Generating strict `tsconfig.json` (`strict: true`, `noImplicitAny: true`, `esModuleInterop: true`).
  - Synthesizing strongly typed interfaces for domain objects.
  - Converting `.js` to `.ts` with explicit function parameters and return types.
  - Eliminating avoidable `any` usage.
  - Converting CommonJS `require`/`module.exports` to modern ES module `import`/`export`.
  - Packaging via `package.json` with npm build/test scripts.

### 5.3 `JavaModernizationStrategy` (Customer C)
- **Scope:** In-process modularization of monolithic legacy Java applications.
- **Transformations:**
  - Establishing in-process modular package boundaries (`domain`, `service`, `gateway`, `ledger`).
  - Extracting interfaces (`RatingEngineService`, `CDRParser`, `AccountLedgerService`).
  - Decoupling public static mutable state into dependency-injected service instances.
  - Preserving public method signatures and stream/batch processing contracts.
  - Creating standard Maven `pom.xml` configured for OpenJDK 17/27 without framework bloat.
  - Packaging as an in-process modular jar/classpath application.
  - **Prohibitions:** NO unsolicited microservice splitting, NO unrequested Spring Boot web servers.

---

## 6. TOOLCHAIN DISCOVERY & OFFLINE SECURITY BOUNDARY

1. **Toolchain Discovery Service:**
   - **Java:** Searches in order: `JAVA_HOME`, `/opt/homebrew/opt/openjdk/bin/javac`, `/opt/homebrew/opt/openjdk@21/bin/javac`, `/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/javac`, and system PATH. Validates by running `javac -version`.
   - **TypeScript:** Utilizes locally vendored or pre-installed host compiler (TypeScript 7.0.2). Network fetching via `npx --yes` is blocked during execution.
   - **Python:** Utilizes active virtual environment CPython 3.12 interpreter (`.venv/bin/python`).
2. **Offline Sandboxing:**
   - Transformation, compilation, and test execution run in isolated local subprocesses with outbound network access disabled.
3. **Boundary Sanitization:**
   - `CustomerDeliveryBuilder.sanitize_proprietary_boundary()` scans all files for `autoforge_` references, internal paths, and developer keys.
   - `CustomerDeliveryBuilder.create_archive(reproducible=True)` produces `dist/{project_name}.tar.gz` with deterministic file modes and timestamps.
