# AutoForge AI

**Modular, Event-Driven Software Engineering & Legacy Modernization Platform (Active Development)**

---

## Overview

AutoForge AI (repository: [`AutoForge-AI-OS`](https://github.com/vickyrocks392-rgb/AutoForge-AI-OS)) is an actively developed Python monorepo implementing a kernel-coordinated software engineering and legacy modernization platform. It coordinates multi-step engineering workflows under explicit state machines, deterministic-first validation gates, durable SQLite state and event journaling, local-first model routing, bounded execution loops, context engineering/compaction, and domain-specific delivery engines.

**Active Implementation Stack:** Python 3.12+ (`FastAPI`, `Uvicorn`, `Pydantic`, `SQLite` WAL, `pytest`). Optional external components include local OpenAI-compatible inference servers (`mlx-lm`, `llama.cpp` `llama-server`), `Qdrant` + `Ollama` embeddings for RAG, `OpenJDK 21` / `GnuCOBOL` / `tsc` for modernization verification, and `Podman` / `Docker` for container sandboxing. Legacy Node.js/TypeScript scaffolding (`package.json`, `services/*`) and `docker-compose.yml` (`postgres`, `redis`) exist in the repository as unintegrated stubs or placeholders.

As documented in [`architecture/VISION.md`](architecture/VISION.md), [`architecture/PRINCIPLES.md`](architecture/PRINCIPLES.md), and [`architecture/ARCHITECTURE.md`](architecture/ARCHITECTURE.md), the design centers on:

1. **Single Authoritative Orchestration & Event Truth** — one canonical orchestrator (`DefaultOrchestrationEngine`), one internal domain event bus (`CanonicalEventBus`), and one authoritative runtime state engine (`RuntimeStateManager`).
2. **Deterministic-First Verification** — compiler, test, static-rule, and golden-master checks take precedence over LLM self-reporting.
3. **Strict Subsystem Boundaries** — domain interfaces in `packages/kernel` and `packages/persistence` are decoupled from concrete engines and storage backends via `packages/composition`.
4. **Local-First Inference & Sandboxed Execution** — provider-neutral routing defaulting to local OpenAI-compatible inference endpoints and process/container-isolated workload execution.
5. **Human-in-the-Loop (HITL) & Guardrails** — explicit approval gates, secret redaction, encrypted credential storage, and fail-closed security policies on learning proposals.

---

## Development Status

> **Active Development — Incomplete / Not Production-Ready**
>
> AutoForge AI is under active engineering development. While core backend subsystems, domain engines, and unit/component test suites are implemented, end-to-end live integration has verified blocking defects, several directories remain placeholder scaffolding, and the Phase 21 frontend and macOS desktop shell are not yet implemented. Do not treat this repository as production-ready or feature-complete.

*Verification Snapshot Basis:* Live M1a/M1b integration status reflects [`docs/phase21/PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md`](docs/phase21/PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md) (**December 4, 2026**, local `main` commit `617fc8589e025b9fe0053b7d36d44ccf2b7a931f`, ahead of `origin/main`). Local package test observations reflect checks executed on **December 6, 2026**.

| Area | Current State | Verification & Notes (Unit/Component vs. E2E) |
|---|---|---|
| **Kernel & Single Orchestrator (`O-2`)** | Implemented & unit/component verified | `Kernel` + `DefaultOrchestrationEngine` (`autoforge_kernel`); competing `O-1` and `O-3` orchestrators physically retired (`test_gate_f_single_orchestrator.py`; `packages/kernel/tests/` 160/160 passed on Dec 6, 2026). |
| **Runtime State & Artifact Store** | Implemented; artifacts unit-verified | `RuntimeStateManager` (`autoforge_runtime`) with SQLite WAL persistence, optimistic concurrency, checkpoints, idempotency, `DurableArtifactCatalog`, and `PhysicalArtifactStore`. `packages/artifacts/tests/` passed 30/30 on Dec 6, 2026; `packages/runtime/tests/` was not run in the Dec 6 pass. |
| **Events & Event Platform** | Implemented & unit/component verified | Canonical `BaseEvent` / `EventType` (`autoforge_events`, 228/228 passed on Dec 6, 2026) and `EventPlatform` + `CanonicalEventBus` (`autoforge_event_platform`, 56/56 passed on Dec 6, 2026). |
| **API Server & UI Event Journal (M1a/M1b)** | Implemented; **live E2E blocked** | FastAPI + Uvicorn ASGI server (`apps/api`), `UiEventStore` (SQLite WAL), `JournalWriterThread`, SSE `/api/events/stream`, `ExecutionSnapshotBuilder`, and `CancellationToken` pass mocked/unit API tests (`84/84` on Dec 6, 2026), **but** unmocked E2E `POST /api/intent/execute` -> `Kernel` fails due to 4 verified live integration defects (Dec 4, 2026; see [Known Limitations](#known-limitations-and-incomplete-work)). |
| **AI Infrastructure & Model Routing** | Implemented; **partial live defect** | `InMemoryCapabilityRegistry`, `ModelRouterService`, `ExecutionContinuityService`, and OpenAI-compatible/local/Anthropic/Gemini/Ollama adapters (`97/97` unit tests passed on Dec 6, 2026). Direct adapter `execute()` passes against local MLX, **but** `list_installed_models()`/`check_health()` fail with `404` (`POST` vs `GET`), and `composition_root.py` fails to attach telemetry sinks (`_adapters` vs `_executors`). |
| **Context Engineering & Compaction** | Implemented & unit-verified | `EngineeringContextBuilder` and deterministic CPU-only `ContextCompactor` (`autoforge_execution`) are wired and enabled by default in `composition_root.py`. |
| **Execution, Workforce, Review & Security** | Implemented; **partial test failures** | `ExecutionEngine`, sandbox providers (`LocalRestricted`, Podman, Docker), 23 `WorkforceWorker` definitions, `ReviewEngine`, `SecurityPlatform`, `AIGuardrailsEngine`. Observed 3 pre-existing failures in `packages/execution/tests/` (`TestR9OrchestratorScopedException`) and 8 failures in `packages/composition/tests/` (Dec 6, 2026). |
| **Power Engines & Legacy Modernization** | Implemented; **partially validated** | `ModernizationPipeline` (`autoforge_modernization`) and `CustomAIAgentPowerEngine`, `AIAutomationPowerEngine`, `CodeMigrationPowerEngine`, `RAGKnowledgePowerEngine` (`autoforge_power_engines`). `packages/modernization/tests/` was not run to completion on Dec 6, 2026. |
| **Knowledge Platform & Memory** | Partially implemented / boundary gap | `autoforge_knowledge_platform` (`KnowledgeEngine`, `rag18` with Qdrant + Ollama embeddings) is implemented, **but** `composition_root.py` passes `knowledge_platform=None` to `KernelKnowledgeEngineAdapter`. `packages/memory/` is placeholder-only; Kernel memory uses an in-memory/checkpoint adapter. |
| **Continuous Learning (`packages/learning`)** | Partially wired; **test failures** | `EngineeringLearningEngine`, `ProposalGateway`, `DurableLearningStore`, and `ActiveLearningResolver` are wired in `composition_root.py`; `AutonomousLearningSystem` is separately implemented in `autoforge_learning` and **not wired** into `composition_root.py`. 11 test failures observed in `packages/learning/tests/` (Dec 6, 2026). |
| **Web Frontend (`apps/web`)** | Legacy UI only; M2–M6 planned | Static 24-view HTML/JS dashboard in `apps/web/public/`. Phase 21 M2–M6 event-driven 3-region UI and shared JS projection store are **not yet implemented**. |
| **macOS Desktop Shell (`apps/desktop`)** | Planned / not yet implemented | Phase 21 M7–M10 (`PyWebView` / `WKWebView` + `DesktopSupervisor` + `.app`/`.dmg` packaging) does not exist in the repository yet. |
| **Legacy Workspaces & `services/*`** | Placeholder / not implemented | `services/*` (10 directories), `packages/{memory,shared,tools,prompts}/`, `Makefile`, `package.json` workspaces, and `docker-compose.yml` Postgres/Redis definitions are unimplemented stubs or placeholders. |

---

## Current Capabilities

### Implemented and Verified (Component / Unit Scope)

- **Kernel Request & Lifecycle Coordination** (`packages/kernel/src/autoforge_kernel/`):
  - `Kernel` (`kernel.py`) coordinates request validation/normalization (`request_intake.py`), intent analysis (`intent_analysis.py`), planning (`planning_coordination.py`, `strategic_engine.py`), orchestration (`orchestration.py`), approval coordination (`approval.py`), completion validation (`completion.py`), recovery (`recovery.py`), and post-run reflection (`learning_engine.py`).
- **Single Canonical Orchestrator & Capability Routing** (`packages/composition/src/autoforge_composition/`):
  - `build_autoforge_system()` (`composition_root.py`) constructs and dependency-injects all subsystems.
  - `CommercialCapabilityRouter` (`capability_router.py`) routes requests declaring `capability` in `Request.configuration` (or loop input) to `rag_knowledge`, `custom_ai_agent`, `ai_automation`, `code_migration`, or `legacy_modernization`, falling through to the generic `ExecutionEngine` when no capability is specified.
- **Durable Runtime State & Artifact Platform** (`packages/runtime/`, `packages/artifacts/`):
  - `RuntimeStateManager` backed by `PersistenceLayer` (`SQLiteStorage` with `journal_mode=WAL`, `synchronous=FULL`, optimistic version concurrency, transition audit history, idempotency records, and checkpoints).
  - `DurableArtifactCatalog`, `PhysicalArtifactStore`, `DurableArtifactStoreBridge`, `ArtifactManager`, and `ArtifactPackager`.
- **Canonical Events & Event Platform** (`packages/events/`, `packages/event_platform/`):
  - Strongly typed `EventCategory` and `EventType` enums (`autoforge_events.event_types`) and `BaseEvent` (`autoforge_events.base`).
  - `EventPlatform` and `CanonicalEventBus` (`autoforge_event_platform.adapter`) for in-process pub/sub, routing, and replay.
- **Workforce & Deterministic Review** (`packages/workforce/`, `packages/review/`):
  - `WORKER_REGISTRY` registers 23 `WorkforceWorker` classes (14 greenfield roles such as `ResearchEngineer`, `BackendEngineer`, `QAEngineer`, `SecurityEngineer`; 9 legacy roles such as `LegacyCodeArchaeologist`, `BusinessRulesAnalyst`, `ModernizationArchitect`, `MigrationEngineer`).
  - `ReviewEngine` combines deterministic `RuleCheck` validators (`checks.py`) with specialized reviewers and an optional `AIInfrastructureReviewAdapter`.
- **Security, Guardrails & Connectors** (`packages/security/`, `packages/connectors/`):
  - `SecurityPlatform` (`AuthenticationService`, `AuthorizationEngine`, `GovernancePolicyEngine`, `HITLManager`, `SecretsManager`, `AuditEngine`, `SandboxPolicyEngine`, `AIGuardrailsEngine`).
  - `LocalEncryptedStore` (`crypto.py`) with AES-GCM encryption and `EnvironmentKeyProvider` / `FileKeyProvider`.
  - `WorkspaceFilesystem`, `GitConnector`, and `GitHubConnector` (`autoforge_connectors`).
- **Supply-Chain Lockfile & SBOM Generation** (`scripts/generate_lock_and_sbom.py`):
  - Generates and drift-checks `requirements.lock` and CycloneDX `build/sbom.json`.

### Implemented, Partially Validated / With Known Live Defects

- **Async ASGI Server & Durable UI Event Journal** (`apps/api/src/autoforge_api/`):
  - FastAPI + Uvicorn ASGI app (`server.py`) with `ApiAuthenticator`, Host/Origin checks, 11-directive CSP, 10 MB body limit, secret redaction (`redaction.py`), `UiEventSequencer` + `JournalWriterThread` + SQLite WAL `UiEventStore` (`event_journal.py`), `ExecutionSnapshotBuilder` (`projection.py`), and dual-context `CancellationToken` (`cancellation.py`).
  - **Limitation**: Unit and mocked tests pass (`84 passed`), **but** live unmocked `POST /api/intent/execute` -> `Kernel.submit_request()` crashes serializing `CancellationToken`, and live MLX telemetry is not emitted onto `CanonicalEventBus` (see [Known Limitations](#known-limitations-and-incomplete-work)).
- **Legacy Modernization & Commercial Power Engines** (`packages/modernization/`, `packages/power_engines/`):
  - `ModernizationPipeline` supports multi-language legacy discovery, analysis (COBOL, copybook, BMS, JCL, SQL, etc.), planning gates, transformation strategies, repair cycles, and verification.
  - `autoforge_power_engines` provides 11-stage `PowerEngine` implementations for `rag`, `agent`, `automation`, and `migration` plus `delivery` packaging/sanitization.
- **Workload Sandboxing** (`packages/execution/src/autoforge_execution/sandbox/`):
  - `LocalRestrictedSandboxProvider` (process groups, resource limits, env sanitization), `PodmanSandboxProvider`, and `DockerSandboxProvider`. Container providers require Podman/Docker installed on the host.
- **Continuous Learning** (`packages/learning/`):
  - `EngineeringLearningEngine`, `ProposalGateway`, `DurableLearningStore`, and `ActiveLearningResolver` are wired into `composition_root.py`; `AutonomousLearningSystem` is separately implemented (gated capture -> signal extraction -> hypothesis -> bounded experiment -> regression check -> HITL promotion) and **not wired** into `composition_root.py`. Currently exhibits 11 failures in `packages/learning/tests/` (Dec 6, 2026).

### Planned / Not Yet Implemented

- **Phase 21 M2–M6 Frontend**: Fetch-based authenticated SSE client, JS `ExecutionProjectionStore` parity with `tests/fixtures/phase21_projection_fixtures.json`, 3-region workspace UI, live orchestration timeline, and inspector views.
- **Phase 21 M7–M10 Desktop App**: `apps/desktop/` (`PyWebView` / `WKWebView` wrapper, attach-only `DesktopSupervisor`, `.app` / `.dmg` macOS packaging).
- **Placeholder Packages & Services**: `packages/memory/`, `packages/shared/`, `packages/tools/`, `packages/prompts/`, and all 10 subdirectories under `services/` contain `README.md` design notes only.
- **Postgres / Redis Infrastructure**: `docker-compose.yml` defines `postgres:16-alpine` and `redis:7-alpine`, but no Python package connects to PostgreSQL or Redis.

---

## Architecture

AutoForge follows Clean Architecture / dependency-inversion boundaries:

- **Kernel (`autoforge_kernel`)** defines abstract service and engine ports (`interfaces.py`) and owns request intake, planning coordination, orchestration (`DefaultOrchestrationEngine`), and completion/final-review gating.
- **Composition Root (`autoforge_composition`)** is the single wiring layer (`build_autoforge_system()`) that adapts concrete subsystems (`RuntimeStateManager`, `EventPlatform`, `WorkflowEngine`, `ExecutionEngine`, `ReviewEngine`, `ModelRouterService`, `SecurityPlatform`, `DurableLearningStore`, `CommercialCapabilityRouter`) to the Kernel's ABCs.
- **Event Authority**: `CanonicalEventBus` (`autoforge_event_platform`) is the sole internal domain event authority. `UiEventStore` (`apps/api`) is a downstream SQLite WAL consumer/projector for UI snapshots and SSE replay.

### Current Implemented Architecture

```mermaid
flowchart TD
    WebUI["Legacy Web UI (apps/web/public)"] -->|HTTP + SSE| APIServer["FastAPI + Uvicorn (apps/api/server.py)"]
    APIServer --> ApiService["AutoForgeApiService (apps/api/service.py)"]

    ApiService -->|"POST /api/intent/execute (live path blocked by Defect 1)"| Kernel["Kernel (autoforge_kernel)"]
    ApiService --> UiSeq["UiEventSequencer -> JournalWriterThread -> SQLite WAL (ui_events.db)"]
    UiSeq -->|Post-commit fan-out| APIServer
    UiSeq -->|Reads snapshot at watermark W| SnapBuilder["ExecutionSnapshotBuilder"]

    CompRoot["Composition Root (autoforge_composition)"] -.->|Wires| Kernel
    CompRoot -.->|Wires| EventBus["CanonicalEventBus (autoforge_event_platform)"]
    EventBus -->|Observed events| UiSeq
    EventBus -->|Metrics / Traces / Logs| Obs["ObservabilityPlatform (autoforge_observability)"]

    Kernel --> O2["DefaultOrchestrationEngine (O-2)"]
    Kernel --> Runtime["RuntimeStateManager (autoforge_runtime / SQLite WAL)"]
    Kernel --> Learning["EngineeringLearningEngine -> ProposalGateway -> AIGuardrailsEngine"]

    O2 --> ExecAdapter["KernelExecutionEngineAdapter"]
    ExecAdapter -->|Capability set| CapRouter["CommercialCapabilityRouter"]
    ExecAdapter -->|No capability| ExecEngine["ExecutionEngine + Workforce (23 Workers)"]

    CapRouter --> PowerEngines["PowerEngines (rag, agent, automation, migration)"]
    CapRouter --> Modernization["ModernizationPipeline (autoforge_modernization)"]

    ExecEngine --> ContextEng["EngineeringContextBuilder + ContextCompactor"]
    ContextEng --> Artifacts["DurableArtifactCatalog + PhysicalArtifactStore"]

    ExecEngine --> AIInfra["AIInfrastructure (ModelRouterService + ExecutorRegistry)"]
    PowerEngines --> AIInfra
    AIInfra --> Adapters["Adapters: LocalRuntime / OpenAICompatible / Anthropic / Gemini / Optional Ollama"]
    Adapters -->|"/v1/chat/completions (telemetry sink unwired: Defect 2)"| LocalLLM["Local Runtime (llama-server / MLX) or Cloud API"]
```

### Planned / Target Architecture (Not Yet Implemented)

```mermaid
flowchart LR
    Desktop["apps/desktop (PyWebView / WKWebView + Attach-Only Supervisor - M7-M8)"] --> WebM2["Event-Driven 3-Region Web UI (M2-M6)"]
    WebM2 -->|Authenticated fetch SSE + Snapshot| API["apps/api FastAPI + Uvicorn"]
    API -->|After Defect 1-4 fixes| Kernel["Kernel -> O-2 -> MLX (:19801)"]
    FutureServices["services/* & PostgreSQL / Redis (docker-compose.yml)"] -.->|Unimplemented stubs| Kernel
```

---

## Execution Lifecycle

When a request enters the system through the canonical path (`AutoForgeApiService` -> `Kernel`), the implemented lifecycle proceeds as follows:

1. **API Ingress & Task Registration** (`apps/api/src/autoforge_api/server.py`, `service.py`):
   - Requests pass `Host`/`Origin` validation, `ApiAuthenticator`, and Pydantic request validation.
   - `POST /api/intent/execute` creates an `execution_id` (`exec-...`), registers a `CancellationToken` in `ExecutionTaskRegistry`, and returns `202 Accepted` (or waits if `?wait=true`).
2. **Request Intake & Project Initialization** (`packages/kernel/src/autoforge_kernel/request_intake.py`):
   - `DefaultRequestValidator`, `DefaultRequestNormalizer`, and `DefaultProjectInitializer` create the `Project` aggregate and register it with `RuntimeStateManager` via `KernelRuntimeFacade`.
   - *Current live defect*: `service.py` places the live `CancellationToken` object in `Request.configuration`, which causes `RuntimeStateManager` JSON serialization to fail during unmocked execution.
3. **Intent Analysis & Planning** (`intent_analysis.py`, `planning_coordination.py`, `strategic_engine.py`):
   - `DefaultIntentAnalyzer` classifies the request.
   - `DefaultPlanningCoordinator` invokes `DefaultStrategicEngine` to produce a `StrategicPlan` and `KernelWorkflowEngineAdapter` to build an `ExecutableWorkflow` (research, architecture, coding, QA, and review loops) and submit a DAG to `WorkflowEngine`.
4. **Orchestration (`O-2`) & Execution Dispatch** (`orchestration.py`, `kernel_adapters.py`):
   - `DefaultOrchestrationEngine` transitions project state to `running` and iterates through workflow loops.
   - `KernelExecutionEngineAdapter` checks `read_capability()`:
     - **Commercial / Modernization capability declared**: `CommercialCapabilityRouter` invokes either one of the 11-stage `PowerEngine`s (`INTAKE -> UNDERSTAND_ANALYZE -> PLAN -> EXECUTE -> OBSERVE -> VERIFY -> DIAGNOSE -> REPAIR -> RE_VERIFY -> PACKAGE -> DELIVER`) or `ModernizationPipeline`, then records its verification scorecard as a durable artifact.
     - **No capability declared**: dispatches through `ExecutionEngine` -> `WorkforceDispatcher` -> specialized `WorkforceWorker` -> `EngineeringLoop` (Plan -> Implement -> Verify -> Diagnose -> Repair).
5. **Completion Validation, Final Review & Learning** (`completion.py`, `learning_engine.py`):
   - `DefaultCompletionModule` validates deterministic evidence and invokes `KernelReviewEngineAdapter.review_project()`.
   - `EngineeringLearningEngine.reflect_and_learn()` extracts evidence-backed lessons and submits candidate proposals through `ProposalGateway` (`AIGuardrailsEngine`).
6. **Observability & Replay** (`event_journal.py`, `projection.py`):
   - `CanonicalEventBus` publishes domain events; `UiEventSequencer` redacts secrets and enqueues them onto `JournalWriterThread` (`maxsize=4096`, `410` reserved critical slots).
   - Events commit to `ui_events.db` (SQLite WAL) *before* SSE fan-out. `ExecutionSnapshotBuilder` folds committed envelopes into `ExecutionSnapshot`s.

---

## Repository Structure

```text
AutoForge-AI-OS/
├── apps/
│   ├── api/                    # FastAPI + Uvicorn ASGI server, auth, SSE, SQLite WAL UI event journal
│   └── web/                    # Static HTML/CSS/JS frontend (legacy 24-view dashboard)
├── packages/
│   ├── ai_infrastructure/      # Capability registry, ModelRouterService, continuity, provider adapters
│   ├── artifacts/              # ArtifactManager, versioning, lineage, provenance, ArtifactPackager
│   ├── composition/            # Composition root, Kernel adapters, capability router, wiring
│   ├── connectors/             # WorkspaceFilesystem, GitConnector, GitHubConnector
│   ├── event_platform/         # EventPlatform, CanonicalEventBus, delivery/routing/replay
│   ├── events/                 # Canonical EventType, EventCategory, BaseEvent models
│   ├── execution/              # ExecutionEngine, EngineeringLoop, Context Engineering, Compaction, Sandbox
│   ├── kernel/                 # Kernel orchestrator, DefaultOrchestrationEngine (O-2), intake, completion
│   ├── knowledge_platform/     # KnowledgeEngine, research fusion/trust, rag18 (Qdrant + Ollama embeddings)
│   ├── learning/               # AutonomousLearningSystem, ProposalGateway, DurableLearningStore, ActiveLearningResolver
│   ├── models/                 # Shared Pydantic domain models and enums
│   ├── modernization/          # Legacy analysis (COBOL/BMS/JCL/SQL), planning gate, transformation pipeline
│   ├── observability/          # MetricsRegistry, TraceTracker, StructuredLogger, DashboardManager
│   ├── orchestration/          # Workflow definitions, stage states, persistence, governance service
│   ├── persistence/            # Abstract Repository/UnitOfWork contracts (no concrete SQL/Redis drivers)
│   ├── power_engines/          # 11-stage commercial engines (rag, agent, automation, migration, delivery)
│   ├── review/                 # ReviewEngine, deterministic RuleChecks, specialized reviewers, QualityGate
│   ├── runtime/                # RuntimeStateManager, SQLite WAL PersistenceLayer, checkpoints, physical artifact store
│   ├── security/               # SecurityPlatform, RBAC, HITLManager, SecretsManager, AES-GCM crypto, AIGuardrailsEngine
│   ├── workflows/              # WorkflowEngine, DAG validation, TaskQueue, retry, approval, recovery
│   ├── workforce/              # 23 WorkforceWorker classes, ExpertiseModel, CapacityAwareRouter
│   ├── memory/                 # [Placeholder] README.md only
│   ├── prompts/                # [Placeholder] README.md only
│   ├── shared/                 # [Placeholder] README.md only
│   └── tools/                  # [Placeholder] README.md only
├── services/                   # [Placeholder] 10 SDLC service directories containing README.md only
├── architecture/               # Canonical architecture specs, glossary, principles, ADRs, roadmap
├── docs/
│   ├── adr/                    # Architecture Decision Records
│   ├── phase21/                # Phase 21 Gate 0.1 freeze, roadmap, and M1a/M1b verification reports
│   ├── reports/                # Phase 20B/20C/20D/20E audit and certification reports
│   ├── standards/              # Coding standards
│   └── subsystems/             # Subsystem specifications
├── scripts/                    # Test runner, lockfile/SBOM generator, Qdrant indexer, campaign scripts
├── tests/                      # Root domain model tests, migration tests, Phase 21 projection fixtures
├── benchmarks/                 # Archived Phase 20 benchmark JSON results and fixtures/workspaces
├── inference-lab/              # [Local-only / excluded from public repo] Hardware/runtime evaluation harnesses & raw logs
├── docker/                     # Docker documentation placeholder
├── docker-compose.yml          # Local Postgres 16 + Redis 7 compose file (not wired to Python packages)
├── Makefile                    # Placeholder targets (echo "not yet implemented")
├── package.json                # Node workspace stub (no JS build scripts or dependencies)
├── pytest.ini                  # Root pytest config (testpaths = tests, asyncio_mode = auto)
├── requirements.lock           # Pinned Python dependencies generated by scripts/generate_lock_and_sbom.py
└── .github/workflows/ci.yml    # GitHub Actions CI (Python 3.11 & 3.12, Java 21, per-package pytest)
```

---

## Model and Provider Architecture

Model selection and execution are strictly separated in `packages/ai_infrastructure/src/autoforge_ai_infrastructure/`:

- **Capability Registry** (`registry.py`, `metadata.py`): `InMemoryCapabilityRegistry` stores `ModelMetadata`, `ProviderMetadata`, capabilities (`text_generation`, `code_generation`, `reasoning`, `structured_output`, `tool_use`, `long_context_processing`), deployment modes (`local`, `lan`, `cloud`), context windows, and cost specs.
- **Model Router** (`router.py`, `policies.py`): `ModelRouterService` filters eligible models and ranks them using `LocalFirstRoutingPolicy` (or injected policies), returning a `RoutingDecision` with ordered fallback alternatives. `KernelModelRouterAdapter` fails closed on routing errors rather than substituting an arbitrary model.
- **Execution Continuity & Capacity** (`continuity.py`, `execution.py`, `workforce/model_allocator.py`): `ExecutionContinuityService` handles retries/failover across ranked alternatives; `CapacityAwareRouter` / `ModelCapacityManager` manages per-node concurrency.
- **Implemented Provider Adapters** (`adapters/`):

| Adapter Class | Provider / Protocol | Default Endpoint / Key Source | Current Notes |
|---|---|---|---|
| `OpenAICompatibleProviderAdapter` | Any OpenAI `/v1/chat/completions` endpoint (MLX, vLLM, `llama-server`, OpenAI, etc.) | `https://api.openai.com/v1` (overridable) | Direct `execute()` passes against MLX; `list_installed_models()`/`check_health()` currently fail (`POST /models` instead of `GET /models`). |
| `LocalRuntimeProviderAdapter` | Subclass of `OpenAICompatibleProviderAdapter` for `local-m1`, `local-hp`, and explicit LAN nodes | `AUTOFORGE_LOCAL_RUNTIME_URL` or `http://127.0.0.1:8080/v1` | Canonical default local path bound in `ai_infrastructure_wiring.py`. Maps local aliases to `AUTOFORGE_AUTHORITY_MODEL`. |
| `OllamaProviderAdapter` | Local Ollama daemon (`/api/chat`, `/api/generate`) | `AUTOFORGE_OLLAMA_URL` or `http://127.0.0.1:11434` | **Optional only**; bound only when `bind_optional_ollama=True` / `bind_optional_ollama_adapter()` is called. |
| `AnthropicProviderAdapter` | Anthropic Messages API (`/v1/messages`) | `https://api.anthropic.com/v1`; `SecretsManager` (`anthropic_api_key`) or explicit resolver/key | Implemented in `adapters/anthropic.py`. |
| `GeminiProviderAdapter` | Google Gemini API (`:generateContent`) | `https://generativelanguage.googleapis.com/v1beta`; `SecretsManager` (`gemini_api_key`) or explicit resolver/key | Implemented in `adapters/gemini.py`. |

- **Deterministic Fallback Flag**: `AIInfrastructureAdapter` (`packages/execution/src/autoforge_execution/ai_adapter.py`) refuses deterministic template fallback on AI-required worker roles unless `AUTOFORGE_ALLOW_DETERMINISTIC_FALLBACK=1` (used in CI).

---

## Context Engineering and Context Compaction

Implemented in `packages/execution/src/autoforge_execution/` and enabled by default in `composition_root.py`:

1. **Minimum-Sufficient-Context (MSC) Pipeline** (`context_builder.py`, `context_budget.py`, `context_selection.py`, `context_observability.py`):
   - `EngineeringContextBuilder` (`enable_context_engineering=True` by default; `False` provides single-flag rollback to additive assembly) collects provenance-tagged `ContextItem`s from workspace, git, memory, knowledge, and failure evidence.
   - **Two-Pass Model-Aware Budgeting**: Pass 1 estimates requirements; `RouterModelAllocationPort` (`ModelAllocationPort`) resolves the allocated model's `context_window_tokens` and `max_output_tokens`; Pass 2 constructs `ContextWindowBudget` (falling back to `CONSERVATIVE_DEFAULT_WINDOW_TOKENS = 8192` and `CONSERVATIVE_DEFAULT_OUTPUT_RESERVE_TOKENS = 1024` when unallocated, explicitly tagged via `BudgetSource`).
   - `select_context()` deduplicates, preserves critical errors, fits items to budget, and records a `ContextAssemblyRecord`.
   - *(Note: `autoforge_modernization.context_budget.ContextBudget` is a separate job/unit-scoped sibling abstraction for modernization jobs.)*
2. **Deterministic Context Compaction** (`compaction/`):
   - `ContextCompactor` (`compactor.py`) is **CPU-only and provider-neutral** (imports no model or runtime; `CompactionMethod.MODEL_MEDIATED` is reserved in schema for forward compatibility only).
   - `compaction_policy.py` classifies `ContextCategory` values into `IRREPLACEABLE_CATEGORIES` (`TASK`, `SYSTEM`, `PROJECT`, `DECISION` — never dropped or summarized) and `RECONSTRUCTABLE_CATEGORIES` (`EVIDENCE`, `VERIFICATION`, `EXECUTION`, `TOOL`, `TEST_OUTPUT`, `GIT`).
   - Superseded `LoopIterationRecord`s beyond `DEFAULT_RETENTION_WINDOW = 3` are deterministically projected into compact `ContextItem`s linked via `CatalogReferenceResolver` (`storage.py`) to `DurableArtifactCatalog` entries, and validated compact records are stored idempotently via `CompactionRecordStore` on `PhysicalArtifactStore`.

---

## Memory and Knowledge Architecture

The repository draws a clear boundary between **runtime memory**, **knowledge retrieval / RAG**, and **continuous learning**, with two important current gaps:

- **Memory**:
  - Authoritative design specification: [`docs/subsystems/MEMORY_PLATFORM_SPECIFICATION.md`](docs/subsystems/MEMORY_PLATFORM_SPECIFICATION.md) (Memory Platform Specification v1.0). The older [`docs/subsystems/MEMORY_ENGINE.md`](docs/subsystems/MEMORY_ENGINE.md) is a legacy, superseded-in-part reference.
  - `packages/memory/` is a placeholder (`README.md` only).
  - `packages/models` defines `MemoryEntry` / `MemoryType`, and `packages/persistence` defines the abstract `MemoryRepository` interface (no concrete SQL/Redis driver exists).
  - In `composition_root.py`, `KernelMemoryEngineAdapter` stores entries in a process-local dictionary (`_local_memories`), mirrors `MemoryEntry` objects onto `runtime.runtime_state.memory_entries` when present, and checkpoints state via `runtime.checkpoint_manager`.
  - `CustomAIAgentPowerEngine` maintains its own agent memory module (`packages/power_engines/src/autoforge_power_engines/agent/memory.py`).
- **Knowledge Platform & RAG** (`packages/knowledge_platform/src/autoforge_knowledge_platform/`):
  - Core `KnowledgeEngine` (`core/knowledge_engine.py`) orchestrates multi-source connectors (`connectors/`), retrieval ranking/filtering, trust scoring (`trust/`), fusion/conflict resolution (`fusion/`), validation (`validation/`), citations (`citation/`), and research briefs (`research/`).
  - `rag18` (`rag18/facade.py` — `KnowledgeRAGEngine`) provides repository chunking, local `OllamaEmbeddingService` (`nomic-embed-text`, 768-dim by default), SQLite index-state tracking, and `QdrantKnowledgeStore` with project isolation and localhost-only embedding guardrails.
  - **Current Wiring Gap**: `composition_root.py` instantiates `KernelKnowledgeEngineAdapter()` with `knowledge_platform=None`. Consequently, Kernel-level `research()` returns static placeholder findings and `query()` searches only in-memory `_promoted_learnings`. `KnowledgeRAGEngine` is used directly by `RAGKnowledgePowerEngine`, `ModernizationPipeline`, and `scripts/index_knowledge.py`.
- **Continuous Learning** (`packages/learning/`):
  - **Wired in `composition_root.py`:** `EngineeringLearningEngine`, `ProposalGateway` (enforcing `AIGuardrailsEngine.evaluate_learning_proposal()`), `DurableLearningStore`, and `ActiveLearningResolver`.
  - **Separately implemented (not wired into `composition_root.py` or runtime execution):** `AutonomousLearningSystem` (`learning_system.py`), which implements bounded experimentation, reward tracking, regression verification, and rollback-capable promotion; `packages/learning/tests/` currently has failing tests under active repair (11 failures on Dec 6, 2026).

---

## Installation and Configuration

### Prerequisites

- **Python**: `>= 3.12` (`apps/api` and 16 `packages/*` `pyproject.toml` files declare `requires-python = ">=3.12"`, while `event_platform`, `kernel`, `learning`, and `security` declare `>=3.11` and `knowledge_platform` declares `>=3.9`). Note that [`.github/workflows/ci.yml`](.github/workflows/ci.yml) configures a matrix for both Python `3.11` and `3.12` using `PYTHONPATH` rather than package installation; **Python 3.11 compatibility is not verified** in this workspace.
- **Optional External Toolchains & Services** (required only for specific workloads/modes):
  - **Local OpenAI-compatible inference server**: `mlx-lm` (macOS Apple Silicon, e.g. `mlx==0.32.2`, `mlx-lm==0.31.3` as pinned in `requirements.lock`) or `llama.cpp` `llama-server`.
  - **Ollama & Qdrant**: Required for `KnowledgeRAGEngine` (`rag18`) and `scripts/index_knowledge.py` when using live embeddings/vector DB (otherwise degrades or requires test doubles).
  - **Java 21 (OpenJDK)**, **TypeScript (`tsc`)**, and **GnuCOBOL**: Required by legacy modernization compilation/verification workloads.
  - **Podman or Docker**: Required only if selecting `PodmanSandboxProvider` or `DockerSandboxProvider` (`LocalRestrictedSandboxProvider` runs without a container daemon).

### Setup

Using a Python virtual environment from the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.lock
```

Install the local workspace packages in editable mode (or export `PYTHONPATH` as shown in [`.github/workflows/ci.yml`](.github/workflows/ci.yml)):

```bash
for pkg in packages/*/; do
  if [ -f "${pkg}pyproject.toml" ]; then
    pip install --no-deps -e "$pkg"
  fi
done
pip install --no-deps -e apps/api
```

> **Note:** Root [`Makefile`](Makefile) targets (`make install`, `make test`, etc.) and [`package.json`](package.json) workspaces are placeholders and do not install or build the Python packages.

### Environment Configuration

Configuration is driven by environment variables read directly by the Python packages (no `.env` loader is bundled):

| Variable | Subsystem | Default / Behavior |
|---|---|---|
| `AUTOFORGE_API_KEY` | `apps/api/auth.py` | Required static API key for HTTP Bearer auth unless `AUTOFORGE_API_AUTH_DISABLED=1` (server refuses to start with `500` if neither is set). |
| `AUTOFORGE_API_AUTH_DISABLED` | `apps/api/auth.py` | Set to `1`/`true` (or pass `--allow-insecure-dev-auth`) to disable API auth for local development/tests only. |
| `AUTOFORGE_DATA_DIR` | `apps/api/service.py` | Persistent root for `ui_events.db`, `builds/`, and `dist/`. Defaults to repository root when unset. |
| `AUTOFORGE_RUNTIME_STATE_DB` | `autoforge_runtime/persistence.py` | Path to SQLite `RuntimeStateManager` DB. Defaults to in-memory `:memory:` when unset. |
| `AUTOFORGE_HOME` | `autoforge_security/crypto.py` | Base directory for generated `credential_master.key` fallback (defaults to `.autoforge`). |
| `AUTOFORGE_CREDENTIAL_MASTER_KEY` | `autoforge_security/crypto.py` | 64-hex-character (32-byte) AES-GCM master key for `EnvironmentKeyProvider`. |
| `AUTOFORGE_LOCAL_RUNTIME_URL` | `autoforge_ai_infrastructure/adapters/local_runtime.py` | Base URL for local OpenAI-compatible runtime (`http://127.0.0.1:8080/v1` default; Phase 21 MLX setup uses `http://127.0.0.1:19801/v1`). |
| `AUTOFORGE_AUTHORITY_MODEL` | `autoforge_ai_infrastructure/adapters/local_runtime.py` | Target model ID mapped from local aliases (defaults to `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`). |
| `AUTOFORGE_OLLAMA_URL` | `local_runtime.py`, `rag18/config.py` | Optional Ollama endpoint (defaults to `http://127.0.0.1:11434`). |
| `AUTOFORGE_QDRANT_URL` | `rag18/config.py` | Qdrant vector DB URL (defaults to `http://127.0.0.1:6333`). |
| `AUTOFORGE_EMBEDDING_MODEL` | `rag18/config.py` | Embedding model for `rag18` (defaults to `nomic-embed-text`). |
| `AUTOFORGE_OUTPUT_ROOT` | `autoforge_power_engines/base.py` | Output root for commercial deliverables (defaults to `/tmp/autoforge_deliveries`). |
| `AUTOFORGE_ALLOW_DETERMINISTIC_FALLBACK` | `autoforge_execution/ai_adapter.py` | Set to `1` in CI/offline tests to allow deterministic template fallbacks when AI endpoints are unavailable. |
| `AUTOFORGE_NODE_ID` | `autoforge_observability/read_models.py` | Active node identifier for observability read models (defaults to `local-m1`). |
| `AUTOFORGE_JAVA_HOME` | `autoforge_modernization/capabilities/providers.py` | Explicit JDK path override for Java verification/compilation. |
| `AUTOFORGE_LLM_AVAILABLE` | `autoforge_modernization/benchmark_runner.py` | Set to `0` to force deterministic-only modernization benchmarking. |
| `AUTOFORGE_MAX_CONCURRENCY` | `autoforge_modernization/benchmark_runner.py` | Integer concurrency override for modernization benchmark runner (default `4`). |

---

## Running the Application

### 1. Start the API & Web Server

```bash
# With explicit API key
AUTOFORGE_API_KEY="replace-with-local-secret" \
AUTOFORGE_DATA_DIR="./.autoforge-data" \
.venv/bin/python -m autoforge_api.server --host 127.0.0.1 --port 8787

# Or local development without API auth (explicit opt-out)
.venv/bin/python -m autoforge_api.server --host 127.0.0.1 --port 8787 --allow-insecure-dev-auth
```

Key endpoints exposed by [`apps/api/src/autoforge_api/server.py`](apps/api/src/autoforge_api/server.py):
- `GET /` — serves `apps/web/public/index.html`
- `GET /api/system/status`, `GET /api/toolchains`, `GET /api/auth/me`
- `POST /api/intent/analyze`, `POST /api/intent/execute`, `POST /api/capabilities/execute`
- `GET /api/executions/{execution_id}/snapshot`, `GET /api/events/stream` (SSE with `cursor_mode=global|execution` and `Last-Event-ID`)
- `POST /api/executions/{execution_id}/{cancel,pause,resume}`
- `GET /api/projects`, `POST /api/projects`, `POST /api/projects/upload`, `GET /api/artifacts/{project_id}/content`
- `GET /api/hitl/approvals`, `POST /api/hitl/decision`
- `GET /api/models`, `POST /api/models`, `GET /api/nodes`, `POST /api/nodes`

### 2. Index a Workspace into Local RAG (Optional)

```bash
.venv/bin/python scripts/index_knowledge.py --workspace .
```

### 3. Verify Pinned Lockfile & SBOM Drift

```bash
.venv/bin/python scripts/generate_lock_and_sbom.py --check
```

---

## Testing

Because several package test directories include `packages/*/tests/__init__.py`, running multiple `packages/*/tests` targets in a single root `pytest` invocation causes Python module name collisions (`tests.*`). Run tests **per package directory** (as [`scripts/run_all_tests.py`](scripts/run_all_tests.py) does) or per suite as configured in [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

```bash
# Run individual package/app suites from their package roots
(cd apps/api && ../../.venv/bin/pytest tests/ -v --tb=short)
(cd packages/events && ../../.venv/bin/pytest tests/ -q)
(cd packages/event_platform && ../../.venv/bin/pytest tests/ -q)
(cd packages/kernel && ../../.venv/bin/pytest tests/ -q)
(cd packages/ai_infrastructure && ../../.venv/bin/pytest tests/ -q)

# Run root tests/ (configured by pytest.ini)
.venv/bin/pytest tests/ -v

# Run all 20 package/app test targets sequentially
.venv/bin/python scripts/run_all_tests.py
```

**Dated Verification Snapshot (December 6, 2026 — Local `main` Commit `617fc8589e025b9fe0053b7d36d44ccf2b7a931f`, Ahead of `origin/main`):**
Do not assume a 100% passing monorepo suite, and distinguish unit/mocked package tests from unmocked end-to-end live integration:
- **Direct per-package runs (unit/component scope):** `apps/api/tests` (84 passed), `packages/events/tests` (228 passed), and `packages/kernel/tests` (160 passed) passed cleanly.
- **Partial sequential run via `scripts/run_all_tests.py`:** Observed passes in `packages/ai_infrastructure/tests` (97 passed), `packages/artifacts/tests` (30 passed), `packages/connectors/tests` (93 passed), and `packages/event_platform/tests` (56 passed), **alongside active failures** in `packages/composition/tests` (8 failed, 321 passed), `packages/execution/tests` (3 failed, 254 passed, 18 skipped), and `packages/learning/tests` (11 failed, 681 passed) before stopping prior to `packages/modernization/tests` completion.
- **Unmocked live integration:** Per [`docs/phase21/PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md`](docs/phase21/PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md) (**December 4, 2026**), unmocked `POST /api/intent/execute` -> `Kernel` -> MLX integration is **not passing** due to Defects 1–4 below.

---

## Benchmarking

The repository contains two benchmarking/evaluation areas and archived result artifacts:

1. **Modernization Throughput Benchmark** (`packages/modernization/src/autoforge_modernization/benchmark_runner.py` and `scripts/run_phase20_a_performance_benchmark.py`):
   - Usage: `.venv/bin/python -m autoforge_modernization.benchmark_runner [workload_path]`
   - Archived outputs reside in `benchmarks/results/` (e.g., `phase20_a_end_to_end_performance.json`, `phase20_e_commercial_validation_campaign_*.json`).
2. **Local Inference Evaluation Harnesses (`inference-lab/`, local-only — intentionally excluded from the public repository):**
   - Local, machine-specific evaluation scripts, raw server logs, and scorecards across `hp-aux-worker-gate1`, `hp-qwen3-topology-gate`, `m1-aux-worker-gate2`, `m1-aux-worker-topology-gate`, and `m6-authority-gate3` (measuring latency, tokens/s, deterministic item pass rates, and concurrency ladders). Raw machine-specific logs and experimental artifacts under `inference-lab/` are intentionally excluded from public synchronization and are not hosted in the public repository.

**Scope & Limitations**:
- `scripts/run_phase20_a_performance_benchmark.py` depends on an external local COBOL playbook directory (`.autoforge-p20-workloads/playbook`, located outside the repository and not included in version control) and a running local MLX server.
- Archived metrics in `benchmarks/results/` and local `inference-lab/` runs were captured on specific test machines (e.g., Apple Mac mini M6 24 GB, Apple M1, Windows HP host) at historical commits and are **not** CI-verified or hardware-generalized benchmarks.

---

## Known Limitations and Incomplete Work

1. **Four Verified Live M1a/M1b Integration Defects** (Verification Snapshot: **December 4, 2026**, [`docs/phase21/PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md`](docs/phase21/PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md)):
   - **Defect 1 — `CancellationToken` serialization crash**: `AutoForgeApiService.execute_intent_pipeline_async()` inserts a live `CancellationToken` (containing locks/events) into `Request.configuration`, causing `RuntimeStateManager` Pydantic JSON serialization to fail on every unmocked `POST /api/intent/execute` -> `Kernel.submit_request()` call.
   - **Defect 2 — Missing provider telemetry sinks**: `composition_root.py` queries `getattr(ai_infra.executor_registry, "_adapters", {})` instead of `_executors` / `bound_providers()`, leaving `_telemetry_sink = None` on all bound adapters (`local-m1`, `local-hp`, `openai-compatible`), so live `mlx_inference` events never reach `CanonicalEventBus`.
   - **Defect 3 — Dropped correlation & cancellation context**: `AIInfrastructureAdapter` builds `ExecutionRequest` without forwarding `execution_id`, `project_id`, `correlation_id`, or `cancellation_token` from `ExecutionContext`.
   - **Defect 4 — Broken OpenAI-compatible health/model discovery**: `OpenAICompatibleProviderAdapter.list_installed_models()` sends `POST /models` instead of `GET /models`, causing `list_installed_models()` to return `[]` and `check_health()` to return `False` against `mlx-lm`.
2. **Pre-Existing Test Failures** (Observed **December 6, 2026**): `packages/composition/tests`, `packages/execution/tests` (`TestR9OrchestratorScopedException` referencing retired `autoforge_orchestration.orchestrator`), and `packages/learning/tests` currently have failing tests.
3. **Unwired Knowledge & Memory Boundaries**: `KernelKnowledgeEngineAdapter` in `composition_root.py` is constructed with `knowledge_platform=None`; `packages/memory/` is empty; `MemoryRepository` has no database backend implementation.
4. **Placeholder Directories & Tooling**: `services/*`, `packages/{memory,shared,tools,prompts}/`, `Makefile`, `package.json`, and `docker-compose.yml` (Postgres/Redis) are not implemented/wired into the Python runtime.
5. **Frontend & Desktop Gap**: `apps/web/public/` still serves the legacy 24-view dashboard; Phase 21 M2–M10 (event-driven UI + macOS `WKWebView` app) is unimplemented.

---

## Roadmap

Canonical phase names and dependency ordering are governed by [`architecture/ROADMAP.md`](architecture/ROADMAP.md), with Phase 21 execution tracked in [`docs/phase21/PHASE_21_IMPLEMENTATION_ROADMAP.md`](docs/phase21/PHASE_21_IMPLEMENTATION_ROADMAP.md). Implementation/campaign work below is distinguished from formal phase completion or authorization:

### Implemented Workstreams & Historical Milestones (with Current Caveats)
- **Phases 1–17** (Architecture Foundation through AI Runtime & Real Model Integration): Core domain models, Kernel, Runtime State Manager, Event Platform, Knowledge Platform, AI Infrastructure, Connectors, Workflows, Execution, Review, Artifacts, 23-worker Workforce, Observability, Security, Product Experience (legacy UI), and Provider Adapters.
- **Phase 18 — Autonomous Engineering & Modernization** (`18-A..18-F`, `18-G` Legacy Modernization, `18-H` AI Runtime / Heavy Optimization [frozen pending M6], `18-COMMERCIAL` `A`–`D`, `18-I` Sandboxing, `18-J` Durable Execution, `18-K` Runtime/Packaging/Delivery, `18-L` Full Autonomous Engineering Certification): `18-L` → `18-LR` → `18-LD` → `18-LE` implementation and checkpoint work was committed (`f5d0741`, `18L-COMMIT-PUSH/PHASE_18L_COMMIT_PUSH_REPORT.md`), **but formal Phase 18-L gate closure remains open/unreconciled while `packages/composition/tests` and `packages/execution/tests` exhibit local test failures (December 6, 2026)**.
- **Phase 19 — Continuous Learning & Self-Improvement** *(strictly gated after `18-L`)*: Phase 19B implementation work (`19B-1`/`19B-2`/`19B-3` and wiring closure commit `0d37ef5`, `PHASE-19-FINAL/POST_COMMIT_REPORT.md`) exists in the codebase (`ProposalGateway`, `DurableLearningStore`, `ActiveLearningResolver`, `AutonomousLearningSystem`). However, **formal Phase 19 authorization remains subject to formal Phase 18-L certification and gate closure** as required by `architecture/ROADMAP.md`, `AutonomousLearningSystem` is not wired into `composition_root.py`, and `packages/learning/tests/` currently has 11 local failures (December 6, 2026).
- **Phase 20 — Modernization Service MVP** (`20-A` through `20-E` tracks): Targets an internal service business model—delivering legacy modernization as a service using AutoForge internally rather than initially licensing AutoForge as an external product (`architecture/ROADMAP.md`). Individual implementation and commercial validation tracks (`20-A` modernization scope/performance, `20-B` RAG/NorthStar, `20-C` agent/deliverables, `20-D` commercial campaign, `20-E` clean-room multi-language migration audit in `docs/reports/PHASE_20E_FINAL_INDEPENDENT_CERTIFICATION_AUDIT.md`) have produced campaign and audit artifacts, distinct from formal overall Phase 20 MVP release sign-off.
- **Phase 21 — Desktop Application & Distribution (`Gate 0.1` & `M1a`/`M1b` Implementation)**: `Gate 0.1` architecture freeze (`docs/phase21/PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md`) and `M1a`/`M1b` backend components (`UiEventStore`, `JournalWriterThread`, FastAPI/Uvicorn SSE, watermarked snapshots, `CancellationToken`) are implemented, **but live M1a/M1b certification is `FAIL` and formal `M2` authorization is `NOT GRANTED`** pending remediation of Defects 1–4 ([`docs/phase21/PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md`](docs/phase21/PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md), December 4, 2026).

### Planned / Not Yet Authorized or Implemented
- **Phase 21 `M1a`/`M1b` Remediation & `M2` Authorization**: Resolve Defects 1–4 and pass live unmocked `API -> Kernel -> MLX` verification to unlock `M2`.
- **Phase 21 `M2`–`M6`**: Authenticated `fetch()` SSE client, JS `ExecutionProjectionStore` fixture parity, minimalist 3-region workspace, live timeline, and inspector/cancellation UX.
- **Phase 21 `M7`–`M10`**: macOS `PyWebView` / `WKWebView` desktop shell (`apps/desktop/`), attach-only MLX supervisor, `.app`/`.dmg` packaging, and final Phase 21 certification.
- **Phase 22 — Developer / Extension Platform**: Plugin, connector, and worker SDKs; marketplace foundation.
- **Phase 23 — Enterprise Platform**: Multi-tenant isolation, SSO, compliance, and enterprise governance.
- **Phase 24 — Distributed AI Operating System**: Multi-node cluster scheduling and distributed execution.
- **Phase 25 — Production Release**: Performance hardening, chaos/endurance testing, and `v1.0` release.

---

## Contributing

- Canonical repository: <https://github.com/vickyrocks392-rgb/AutoForge-AI-OS>
- Engineering principles and repository governance are documented in [`architecture/PRINCIPLES.md`](architecture/PRINCIPLES.md), [`architecture/REPOSITORY_STRUCTURE.md`](architecture/REPOSITORY_STRUCTURE.md), and [`docs/standards/CODING_STANDARDS.md`](docs/standards/CODING_STANDARDS.md).
- Architectural changes require an Architecture Decision Record under [`docs/adr/ADR.md`](docs/adr/ADR.md) / [`architecture/decisions/`](architecture/decisions/).
- Issue and PR templates are located in [`.github/ISSUE_TEMPLATE/`](.github/ISSUE_TEMPLATE/) and [`.github/PULL_REQUEST_TEMPLATE.md`](.github/PULL_REQUEST_TEMPLATE.md).

---

## License

This project is licensed under the **MIT License** — see [`LICENSE`](LICENSE) for details.
