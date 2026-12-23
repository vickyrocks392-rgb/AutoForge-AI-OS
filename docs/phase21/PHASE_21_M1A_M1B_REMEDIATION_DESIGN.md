# PHASE 21 — M1a/M1b REMEDIATION DESIGN & CROSS-LAYER ARCHITECTURE REVIEW (REVISION 2)

**Date:** December 4, 2026  
**Repository:** `/Users/kalachanddash/Developer/AutoForge-AI-OS`  
**Verified Baseline HEAD:** `617fc8589e025b9fe0053b7d36d44ccf2b7a931f` (`main`, unchanged since Revision 1)  
**Mode:** Design-Only Architecture Review — **NO PRODUCTION CODE OR TESTS MODIFIED**  
**Canonical Orchestration Invariant:** `autoforge_kernel.orchestration.DefaultOrchestrationEngine`  
**Authoritative Inputs:**  
- [PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/docs/phase21/PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md)  
- [PHASE_21_ACCEPTANCE_CONTRACTS.md](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/docs/phase21/PHASE_21_ACCEPTANCE_CONTRACTS.md)  
- [PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/docs/phase21/PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md)  
- [PHASE_21_M1A_M1B_FINAL_CERTIFICATION_REPORT.md](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/docs/phase21/PHASE_21_M1A_M1B_FINAL_CERTIFICATION_REPORT.md)

> **Epistemic Classification Legend:**
> - **[Verified Fact]** — Directly observed in repository source code, tests, `pyproject.toml`, or Dec 4 live verification runs at HEAD `617fc8589e025b9fe0053b7d36d44ccf2b7a931f`.
> - **[Architectural Interpretation]** — Engineering consequence or cross-layer failure analysis derived strictly from verified facts.
> - **[Proposed Change]** — Minimal remediation contract requiring owner authorization before implementation.
> - **[Unresolved Question]** — Explicit design/policy choice requiring owner decision prior to implementation.

---

## 1. Executive Architectural Decision Summary

**[Verified Fact]** Repository state (`HEAD == 617fc8589e025b9fe0053b7d36d44ccf2b7a931f`) and all pre-existing tracked/untracked files are unchanged since Revision 1. The four original defects (**Defects 1–4**) and four newly discovered cross-layer defects (**New Findings A–D**) documented in Revision 1 all remain present in code.

**[Architectural Interpretation]** Revision 2 deepens source verification across `packages/events`, `packages/kernel`, `packages/execution`, `packages/workforce`, `packages/power_engines`, `packages/ai_infrastructure`, `packages/composition`, and `apps/api` and establishes five binding architectural decisions:

1. **Cancellation Ownership (Hybrid Dependency-Injected Transient Registry keyed by `execution_id`):** Reject storing live `CancellationToken`s in `Request.configuration` or `ExecutionRequest.parameters` AND reject pure `contextvars` or process-global singletons. `AutoForgeApiService` owns a bounded `ExecutionTaskRegistry` keyed by `execution_id`, injected downward at composition/service wiring as a read-only `CancellationLookup` port (`resolve_token(execution_id, project_id)`), with `contextvars` only as a secondary non-authoritative fallback.
2. **Continuous Identity Propagation:** Fix upstream identity drops (`DefaultOrchestrationEngine` -> `KernelExecutionEngineAdapter` -> `ExecutionEngine` -> `WorkforceDispatcher`/`WorkerDispatcher` -> `ExecutionContext` -> `AIInfrastructureAdapter` -> `OpenAICompatibleProviderAdapter`) so parent `execution_id`, `project_id`, `correlation_id`, `stage`, and `attempt_number` survive all 12 lifecycle boundaries while keeping `ExecutionEngine`'s internal `DurableExecutionStore` unit UUID separate.
3. **Public Registry Telemetry Attachment:** Attach `_publish_engine_event` exclusively via `ExecutorRegistry.bound_providers()` + `.get(provider_id)` in `composition_root.py` (never `_adapters`), AND wire `RAGKnowledgePowerEngine`'s local adapter with a sink (or route it through the composed executor).
4. **Truthful Async Terminal-State Mapping:** Fix `AutoForgeApiService.execute_intent_pipeline_async()` (`service.py:2221`) to evaluate `kernel_res["execution_status"]` and actual completion/validation evidence instead of `kernel_res["status"]` (`"created"`), eliminating false `PROJECT_FINISHED` / `COMPLETED` emissions.
5. **Standardized Provider Health & `GET /models`:** Update `_sync_request()` to support `GET`, execute `list_installed_models()` via `GET /models` on `asyncio.to_thread`, and standardize `check_health(self, timeout: float = 5.0) -> bool` on `OpenAICompatibleProviderAdapter` to match `OllamaProviderAdapter` and `RAGKnowledgePowerEngine`.

---

## 2. Cancellation Architecture Comparison (Required Review §2)

### 2.1 Mandatory Invariants [Architectural Freeze + Review §2]
- A live `CancellationToken` (`threading.Lock`, `threading.Event`, `asyncio.Event`, loop reference) **MUST NEVER** enter `Request.configuration`, `ExecutionRequest.parameters`, `Project.metadata`, `ProjectState.configuration`, `ui_events.db` journal payloads, serializable event payloads, artifacts, or any JSON-serialized structure. *(Wait: note in `openai_compatible.py:229`, `execute()` currently looks in `params.get("cancellation_token")` — if `ExecutionRequest` is ever serialized or logged, putting `CancellationToken` inside `ExecutionRequest.parameters` violates the mandatory invariant! Under Revision 2, `OpenAICompatibleProviderAdapter.execute()` MUST instead resolve the transient token via injected `CancellationLookup` using `execution_id`/`project_id` or `ExecutionRequest`'s transient lookup, keeping `ExecutionRequest.parameters` 100% JSON-serializable too!)*
- Do **not** work around serialization via custom Pydantic encoders that coerce or drop arbitrary runtime objects.
- Do **not** claim cancellation interrupts an in-flight synchronous `urllib.request.urlopen()` socket read inside `OpenAICompatibleProviderAdapter._sync_request()` (`openai_compatible.py:125`); that HTTP call runs to completion or `read_timeout` (`60s` / `300s` in `LocalRuntimeProviderAdapter`), after which the adapter checks `is_cancelled()`, discards the response, and emits `cancelled_in_flight`.

### 2.2 Evaluation of Architectural Alternatives (A–D)

| Criterion | A: Explicit DI of Cancellation Resolver (`CancellationLookup`) | B: Global Thread-Safe In-Process Registry (`execution_id` key) | C: Context-Local Propagation (`contextvars`) | D (Selected): Hybrid — Instance-Owned `ExecutionTaskRegistry` + Injected `CancellationLookup` (`execution_id` key) + `contextvars` Fallback |
|---|---|---|---|---|
| **Ownership & Lifecycle** | Clear: `AutoForgeApiService` owns token store; passes read-only lookup to `AutoForgeSystem` / engines. | Ambiguous: module-level singleton outlives services/tests. | Implicit: bound to execution frame; no explicit owner of active runs. | **Clear:** `AutoForgeApiService` owns `ExecutionTaskRegistry`; registers at accept (`202`), marks terminal + schedules bounded eviction on finish. |
| **Thread Safety** | Protected by `threading.Lock`; token `is_cancelled()` reads `threading.Event` (lock-free). | Same if backed by `threading.Lock`, but global state shared across concurrent services/tests. | Safe per thread, *but* mutable sharing requires `CancellationToken`'s `threading.Lock` anyway. | **Strong:** `ExecutionTaskRegistry._lock` protects entry table; `CancellationToken._thread_flag` (`threading.Event`) is safe across all threads. |
| **Async Task Propagation** | Explicit via `execution_id` carried across async calls. | Works if `execution_id` is propagated. | Works automatically across `await` / `create_task` in same loop. | **Strong:** `execution_id` lookup works across `create_task` regardless of task creation context; `contextvars` backs up nested calls. |
| **Thread Executor Propagation** | Works in `asyncio.to_thread` AND arbitrary `ThreadPoolExecutor` / `threading.Thread` if `execution_id` is passed. | Works across any thread if `execution_id` is passed. | **Fails** in pre-warmed `ThreadPoolExecutor` (`service.py:2489`) or spawned `threading.Thread` unless `copy_context()` is explicitly wrapped at every submission site. | **Strong:** Any thread with `execution_id` resolves the live token directly from injected `CancellationLookup`; zero `copy_context()` fragility. |
| **Worker Process / Multi-Process** | In-process only (owned child OS subprocesses reaped via PGID `SIGTERM -> 3s -> SIGKILL`). | In-process only. | In-process only (cannot cross OS processes). | **Honest Scope:** In-process Python workers use `CancellationLookup`; owned subprocesses use PGID reaping (`cancellation.py:210`). Multi-process worker pools (none exist today) would require IPC/DB signals. |
| **Cancellation Races** | Needs terminal state guard on registry entry (`ACTIVE -> CANCELLING -> CANCELLED` vs `FINISHED`/`FAILED`). | Same, plus cross-test pollution if IDs collide. | Cannot see terminal transition triggered from another task cleanly. | **Explicit:** Registry entry holds terminal state; `cancel()` transitions atomically under lock only if execution is still non-terminal. |
| **Retry & Remediation** | Same `execution_id` persists across continuity retries and C5 remediation -> lookup remains valid. | Same. | Breaks if retry/remediation runs on a new worker/executor context without propagation. | **Strong:** `execution_id` invariance guarantees retries and C5 remediation see cancellation immediately. |
| **Registry Cleanup & Leak Risk** | Easy to test and bound per service instance; service GC drops all entries. | **High leak risk** in long-lived servers/pytest if `finally:` missed anywhere. | Auto-freed when stack/task exits (zero leak), *but* unavailable for post-completion cancel idempotency. | **Bounded:** Live `asyncio.Task` cleared in `finally:`; terminal record kept in bounded `OrderedDict(maxlen=500)` for idempotent `/cancel` queries. |
| **Missing / Expired Token Behavior** | Returns `None`; non-API callers (`Kernel` CLI/tests) run unimpeded without cancellation token. | Returns `None`. | `get()` returns `None`. | **Fail-safe:** Missing or evicted ID returns `None` (no crash on direct Kernel tests); expired terminal entry returns immutable terminal state on `/cancel`. |
| **Testability** | **High:** Each test instantiates isolated service/system with zero shared global state. | **Poor:** Requires global reset fixtures between tests. | Moderate (harder to test cross-thread scenarios deterministically). | **High:** Isolated per `AutoForgeApiService` / `AutoForgeSystem`; fake `CancellationLookup` trivial in unit tests. |
| **Coupling & Package Deps** | Define 10-line `CancellationSignal` / `CancellationLookup` `Protocol` in `autoforge_events` (already depended on by all packages per `pyproject.toml`). Zero dependency on `autoforge_api`. | Tempts lower layers to import a concrete global registry module. | Minimal if defined in `autoforge_events`, but fragile across threads. | **Minimal Coupling:** `Protocol` in `autoforge_events`; concrete registry stays in `autoforge_api.cancellation`; wired at `AutoForgeApiService` / `composition_root`. |

---

## 3. Recommended Cancellation Ownership Model & 6-Stage Progression

**[Proposed Change]** Adopt **Option D (Hybrid)**:
1. **Protocol Placement (`autoforge_events`):** Because `autoforge-events` already sits at the base of the dependency graph for `kernel`, `execution`, `workforce`, `power_engines`, `ai_infrastructure`, `composition`, and `api` (`pyproject.toml` verified), define a small structural `Protocol` (e.g., `CancellationSignal` with `is_cancelled() -> bool`, `acknowledge() -> None`, `reason: str | None`, and `CancellationLookup = Callable[[Optional[str], Optional[str]], Optional[CancellationSignal]]`) in `autoforge_events`.
2. **Ingress Ownership (`AutoForgeApiService`):** `AutoForgeApiService` owns `ExecutionTaskRegistry` (`cancellation.py:163`). In `__init__` (`service.py:132`), it binds `self.task_registry.resolve_token` onto `self.system` (or passes it into `build_autoforge_system(..., cancellation_lookup=...)`, propagating to `Kernel`, `DefaultOrchestrationEngine`, `KernelExecutionEngineAdapter`, `CommercialCapabilityRouter`, `ExecutionEngine`, `AIInfrastructureAdapter`, and `ExecutorRegistry` / adapters).
3. **Strict Request Purity:** `service.py:2186` stops inserting `"cancellation_token": token` into `Request.configuration`. Both `AutoForgeApiService` and `DefaultRequestValidator` / `Kernel` enforce JSON-serializability on `Request.configuration` (`json.dumps` / strict primitive check), failing loudly (`ValueError`/`TypeError`) if a live object is passed.

### Authoritative Six-State Cancellation Progression [Architectural Freeze §9 + Review §2]

| Stage | Trigger & Owner | Observable Evidence |
|---|---|---|
| **1. Cancellation Requested** | `POST /api/executions/{id}/cancel` (`server.py:482`) -> `cancel_execution_async()` (`service.py:2289`) calls `token.cancel(reason)` (`ACTIVE -> CANCELLING`) and publishes `PROJECT_CANCELLING`. | `token.state == "CANCELLING"`, `_thread_flag` + `_async_flag` set, `project.cancelling` committed to `ui_events.db`. |
| **2. Cancellation Observed by Worker / Engine** | At next safe boundary, `Kernel`, `DefaultOrchestrationEngine`, `PowerEngine`, `EngineeringLoop`/`WorkforceWorker`, or `OpenAICompatibleProviderAdapter` polls `lookup(execution_id, project_id).is_cancelled()` (OR `get_active_cancellation_token()`). | Loop breaks (`LoopStatus.CANCELLED`) or stage aborts; provider avoids starting new HTTP requests or retries (`NON_RETRYABLE`). |
| **3. Cancellation Acknowledged** | Execution runner / `execute_intent_pipeline_async()` calls `token.acknowledge()` once it stops scheduling new work. | `token.ack_event.is_set() == True`. |
| **4. Provider / Subprocess Stopped** | (a) Owned subprocess PGIDs reaped (`SIGTERM -> 3s -> SIGKILL`, `cancellation.py:210`). (b) **In-flight MLX HTTP:** *Cannot* be aborted mid-socket-read by Python; stops on return or `read_timeout` (`60s`–`300s`), discards response, emits `mlx_inference(outcome="cancelled_in_flight")`. (c) Cooperative grace `10.0s` expires -> emergency `asyncio.Task.cancel()`. | Owned PGIDs exited (`poll() is not None`); late MLX responses never emit `completed` telemetry. |
| **5. Execution Marked Cancelled** | Only **after** `ack_event`/task exit + owned PGID cleanup + `.staging/` cleanup succeed with zero cleanup errors, `token.mark_cancelled()` transitions `CANCELLING -> CANCELLED`. (On cleanup failure -> `token.mark_cleanup_failed(err)`, state `"FAILED"`.) | `token.state == "CANCELLED"` (or `"FAILED"` with `cancellation_cleanup_failed=True`). |
| **6. Terminal State Persisted** | `service.py` publishes `PROJECT_CANCELLED` (or `PROJECT_FAILED` on cleanup error) onto `CanonicalEventBus` -> `JournalWriterThread` commits to SQLite WAL `ui_events.db` before SSE fan-out; `RuntimeStateManager` transitions project if wired. | Durable `project.cancelled` (or `project.failed`) envelope committed in `ui_events.db`; snapshot reads `CANCELLED` (or `FAILED`). |

---

## 4. Canonical Execution Metadata Propagation Matrix (Required Review §3)

### 4.1 Current Verified State (HEAD `617fc8589e025b9fe0053b7d36d44ccf2b7a931f`)

*(Classifications strictly per §3: `Preserved`, `Generated`, `Derived`, `Transformed`, `Dropped`, `Not applicable`, `Unknown`.)*

| Boundary | Source Location [Verified] | `execution_id` | `project_id` | `correlation_id` | `stage` | `attempt_number` |
|---|---|---|---|---|---|---|
| **API ingress** | `service.py:2092-2120` (async) | **Generated** (`exec-int-<8hex>`) | **Generated** (`uuid4()`) | **Generated** (`uuid4()`) | **Generated** (`analyze_intent` / `req.stages`) | **Not applicable** |
| **Request** | `service.py:2179-2202`, `interfaces.py` | **Preserved** (`configuration["execution_id"]`) | **Preserved** (`configuration["project_id"]`) | **Preserved** (`configuration["correlation_id"]`) | **Transformed** (`configuration["stages"]` dicts) | **Not applicable** |
| **Kernel** | `request_intake.py:145-197`, `kernel.py:337-530` | **Preserved** (`active_projects` + `metadata["configuration"]`) | **Preserved** (`DefaultProjectInitializer` honors UUID) | **Preserved** (`kernel.py:337-343`) | **Transformed** (`ExecutableWorkflow.loops`) | **Not applicable** |
| **Orchestration** | `orchestration.py:173-179, 473-485` | **Dropped** *(omitted from `loop_context`)* | **Preserved** (`loop_context["project_id"]`) | **Dropped** *(omitted from `loop_context` & `publish_event`)* | **Transformed** (`loop_type`: `architecture`/`coding`/etc.) | **Derived** *(`c5.attempts_so_far` in remediation only, not forwarded)* |
| **Composition adapter (Generic)** | `kernel_adapters.py:522, 604-620` | **Dropped** *(not read/passed to `TaskDefinition` or engine)* | **Dropped** *(used at `L525`, omitted from `L616`)* | **Dropped** *(not passed to `L616`)* | **Preserved** (`TaskDefinition.task_type = loop_type`) | **Dropped** *(defaults to `1`)* |
| **Composition adapter (PowerEngine)** | `kernel_adapters.py:383-388`, `capability_router.py:171-176` | **Preserved** *(via `custom_parameters`)* | **Preserved** *(via `custom_parameters`)* | **Preserved** *(via `custom_parameters`)* | **Generated** *(11 `PowerEngineLifecycleStage`s inside `PowerEngine`)* | **Not applicable** *(internal `repair_cycles`)* |
| **Execution engine** | `engine.py:213-286` | **Generated** *(fresh `uuid4()` / `DurableExecutionStore` unit ID; parent API ID absent)* | **Transformed** *(`L227`: `workflow_id or uuid4()` overwrites project identity)* | **Dropped** *(arg defaults to `None`)* | **Preserved** (`task_def.task_type`) | **Preserved** (`attempt_number=1` default) |
| **Dispatcher** | `dispatch.py:96-168`, `dispatcher.py:119-168` | **Dropped** *(no field/arg)* | **Dropped** *(`assemble_context` call omits `project_id`)* | **Dropped** *(already `None`)* | **Preserved** (`task_def.task_type`) | **Preserved** (`attempt_number` passed) |
| **ExecutionContext** | `context.py:22-106`, `context_builder.py:167-175` | **Not applicable** *(field missing on dataclass)* | **Dropped** *(`None`)* | **Dropped** *(`None`)* | **Preserved** (`context.task_type`) | **Preserved** (`context.attempt_number`) |
| **ExecutionRequest** | `ai_adapter.py:464-467, 534-537, 627-630, 713-716` | **Generated** *(new internal `ExecutionRequest.execution_id` UUID at `execution.py:46`; parent ID dropped from `parameters`)* | **Dropped** *(not passed in `parameters`)* | **Dropped** *(not passed in `parameters`)* | **Transformed** *(`payload["task"]`: `"plan"`/`"implementation"`/`"diagnose"`/`"repair"`; omitted from `parameters`)* | **Dropped** *(not passed in `parameters`)* |
| **Provider** | `openai_compatible.py:224-252` | **Dropped** *(`params.get("execution_id")` is `None`; mints local `invocation_id`)* | **Dropped** *(`None`)* | **Dropped** *(`None`)* | **Dropped** *(`None`)* | **Not applicable** |
| **Telemetry event** | `composition_root.py:643-660`, `openai_compatible.py:239-252, 356-375` | **Dropped** *(sink unattached due to Defect 2; even if wired, `None` from `AIInfrastructureAdapter`)* | **Dropped** | **Dropped** | **Dropped** | **Not applicable** *(carries `invocation_id`)* |
| **Journal** | `event_journal.py:900-928` | **Dropped / Derived** *(when `project_id` exists on Kernel/PowerEngine events, `resolve_execution_id(proj_id)` derives it; when both `None`, stays `None`)* | **Preserved** *(when present; `None` on AI telemetry)* | **Preserved / Derived** *(from event or `resolve_correlation_id(proj_id)`)* | **Preserved** *(in `payload_json`)* | **Not applicable** |

### 4.2 Target Propagation & Retry/Remediation Identity Semantics [Proposed Change]

1. **Preserve Parent Execution Identity vs. Child Attempt Semantics:**
   - **Parent UI/API `execution_id` (`exec-int-...`), `project_id`, and `correlation_id` MUST stay invariant** across all loops (`architecture`, `coding`, `qa`, `review`), `ExecutionContinuityService` retries, and C5 bounded remediation re-entries (`orchestration.py:355-491`), so `UiEventStore` and `ExecutionSnapshotBuilder` correlate every stage, tool call, and MLX invocation under one execution.
   - **Existing `DurableExecutionStore` Contract (`engine.py:225-251`):** `ExecutionEngine.execute_task_definition()` generates a **unit-level durable UUID** keyed by `(workflow_id, task_id, attempt_number)`. Preserve that UUID for `DurableExecutionStore` and `ExecutionEvents`, while carrying parent `ui_execution_id` (stored as `ExecutionContext.execution_id: str | None`) cleanly alongside it!
   - **Per-Call Attempt Identity:** Individual provider HTTP attempts keep `invocation_id = f"mlx-{uuid4.hex[:12]}"` (`openai_compatible.py:224`) plus `attempt_number` (`int`, incremented across C5 remediation and continuity attempts) in `ExecutionRequest.parameters` and `mlx_inference` telemetry metadata.
2. **Exact Propagation Fixes per Dropped Cell:**
   - `orchestration.py:136-179, 473-485`: Extract `execution_id` and `correlation_id` from `project_state["configuration"]` (and `c5.attempts_so_far`), attach `execution_id`, `correlation_id`, and `attempt_number` to `loop_context` (on both initial loop and remediation re-entry `L473`), and forward `correlation_id` to `publish_event()` calls in `orchestrate()`.
   - `kernel_adapters.py:604-620`: Pass `project_id=project_id` (UUID), `correlation_id=corr_uuid`, `execution_id=context.get("execution_id")`, and `attempt_number=attempt_num` via `execute_task_definition(...)` kwargs and `TaskDefinition.metadata`.
   - `engine.py:213-286`: Accept optional `project_id: uuid.UUID | None = None` and `execution_id: str | None = None` (parent API ID) on `execute_task_definition(...)`; only fall back `resolved_project_id = project_id or workflow_id or uuid.uuid4()` so existing unit tests keep passing while real runs preserve the Kernel `project_id`; forward `project_id`, `correlation_id`, and `parent_execution_id` to `_dispatcher.dispatch_task(...)` (or via `task_def.metadata`).
   - `dispatch.py:96-168` & `dispatcher.py:119-168`: Pass `project_id` to `assemble_context(...)`.
   - `context.py:22-106` & `context_builder.py:167-175`: Add optional `execution_id: str | None = None` to `ExecutionContext` (populated from `task_def.metadata.get("execution_id")` in `from_task_definition()`).
   - `ai_adapter.py`: Add `_build_execution_request(self, context, *, payload, parameters, stage)` used by all 4 methods (`generate_plan`, `generate_implementation`, `diagnose_failure`, `generate_repair`), setting **JSON-serializable** `parameters` (`execution_id`, `project_id`, `correlation_id`, `stage`, `attempt_number`) — **never** putting `CancellationToken` into `ExecutionRequest.parameters`!
   - `rag/engine.py:278`: Populate `execution_id=ctx.execution_id`, `project_id=ctx.project_id`, `correlation_id=ctx.correlation_id`, `stage="EXECUTE"` in `ExecutionRequest.parameters`.

---

## 5. Worker & Cross-Layer Cancellation Lifecycle (Required Review §4)

### 5.1 Current Audit Across All 8 Execution Layers [Verified in Source]

| Layer | Reaches API Cancel Today? | Actual Mechanism Verified in Source |
|---|---|---|
| **1. Kernel** (`kernel.py:508, 749`) | **Partial / Broken** | `submit_request()` checks `request.configuration.get("cancellation_token")` (`L508` — broken by Defect 1). `kernel.cancel()` (`L749`) calls `self.project_lifecycle_manager.cancel_project()`, which raises `RuntimeError` because `build_autoforge_system()` (`composition_root.py:743`) omits `project_lifecycle_manager`. |
| **2. Orchestration Engine** (`orchestration.py:166`) | **No (Blocked by Defect 1)** | Reads `_cfg.get("cancellation_token")` from persisted `project_state["configuration"]` (`L166`), which cannot store a live token; `_handle_remediation` (`L355-492`) does not check cancellation at all! |
| **3. Execution Engine** (`engine.py:213`) | **No** | Has zero cancellation parameter, zero token lookup, and never checks cancellation between `begin_execution` and `complete_attempt`. |
| **4. Dispatcher** (`dispatch.py`, `dispatcher.py`) | **No** | `WorkerDispatcher.cancel_worker` / `cancel_all` (`dispatcher.py:170-179`) exists, **but nothing in Kernel or API ever calls them!** |
| **5. Execution Worker** (`worker.py:134-179`) | **No** | `EngineeringLoop.run(..., is_cancelled=self.is_cancelled)` polls only `worker._cancellation_flag` (set only by uncalled `worker.cancel()`). |
| **6. Workforce Worker** (`workers.py:62-101`) | **No** | Identical isolated `self.is_cancelled` (`_cancellation_flag`); disconnected from `CancellationToken`. *(Separate `AgentRuntime._active_cancellation_token` exists inside `power_engines/agent/runtime.py:192`, disconnected from API `CancellationToken`!)* |
| **7. Provider Adapter** (`openai_compatible.py:229, 313`) | **Partial (Unreachable)** | Reads `params.get("cancellation_token")` (dropped by `ai_adapter.py` AND violates non-serialization invariant if put in `parameters`). `DefaultFailureClassifier` (`continuity.py:94`) retries `ExecutionFailedError` (including `"cancelled": True`) instead of stopping immediately! |
| **8. Underlying HTTP Request** (`openai_compatible.py:125`) | **No (Architectural Limit)** | Synchronous `urllib.request.urlopen(req, timeout=timeout)` cannot be interrupted mid-inference by Python thread/task cancellation; bounded only by socket `timeout` (`60s` / `300s`). |

### 5.2 Unified Worker & Lifecycle Cancellation Design [Proposed Change]

1. **Single Authoritative Cancellation Source:** `ExecutionTaskRegistry` (in `AutoForgeApiService`) owns the single `CancellationToken` per active `execution_id`, exposed via `CancellationLookup(execution_id, project_id)` to:
   - `Kernel.submit_request()` & `DefaultOrchestrationEngine.orchestrate()` (between loops **and** at `_handle_remediation` entry!)
   - `CommercialCapabilityRouter` & `PowerEngine._execute_lifecycle_stages()` (between all 11 stages)
   - `ExecutionEngine.execute_task_definition()` & `WorkforceDispatcher`/`WorkerDispatcher`: pass `is_cancelled = lambda: worker.is_cancelled() or bool((tok := resolve_token(...)) and tok.is_cancelled())` to `EngineeringLoop.run()`!
   - `OpenAICompatibleProviderAdapter` (resolved via injected `cancellation_lookup(exec_id, proj_id)` + `get_active_cancellation_token()`, **zero token object in `ExecutionRequest.parameters`**) and `DefaultFailureClassifier` (classify `ExecutionFailedError` with `details.get("cancelled") is True` as `NON_RETRYABLE` so retries stop immediately).
2. **Idempotency, Races, Cleanup & Non-Interruptible Provider Rules:**
   - **Idempotency & Terminal State Race:** Under `ExecutionTaskRegistry._lock` + `token._lock`, record `entry.terminal_status` (`"FINISHED"` / `"FAILED"` / `"CANCELLED"`) before `execute_intent_pipeline_async()` returns. If `/cancel` arrives after terminal completion, return `{execution_id, project_id, status: entry.terminal_status, already_terminated: True}` (HTTP `200`) **without** emitting `PROJECT_CANCELLING` or overwriting terminal status.
   - **Concurrent Duplicate `/cancel`:** `token.cancel()` returns `False` on 2nd call; 2nd caller awaits the same `entry.cancel_future` (or `entry.task`) and receives identical terminal `{status: "CANCELLED"|"FAILED"}` without duplicate `PROJECT_CANCELLING`/`PROJECT_CANCELLED` events.
   - **Cancel After Provider Return / Before Persistence:** If cancellation fires while `urlopen()` is in-flight or right after `urlopen()` returns before `ExecutionLoop` writes files / `UiEventStore` commits, `openai_compatible.py:313` discards the result, emits `cancelled_in_flight`, and `execute_intent_pipeline_async()` checks `token.is_cancelled()` at `service.py:2206` before emitting `PROJECT_FINISHED` (never claiming `FINISHED` when cancelled!).
   - **Cleanup Timing & Memory Safety:** In `finally:` of `execute_intent_pipeline_async()`, clear `entry.task = None` and `entry.owned_pgids.clear()` (after PGID reap), mark `terminal_status`, and retain lightweight metadata in a bounded `OrderedDict(maxlen=500)` while dropping stale entries above 500.
   - **Consistent `kernel.cancel()` / `pause()` / `resume()`:** Either wire `DefaultProjectLifecycleManager(event_bus=kernel_bus, runtime_state_manager=facade)` in `composition_root.py` (fixing `service.py:2404` `pause(pid, reason)` arity too!) OR have `service.py` publish `PROJECT_CANCELLED` deterministically and call `kernel.cancel()` only if `project_lifecycle_manager` is configured (passing `execution_id` and `correlation_id` in metadata). Recommendation: wire `DefaultProjectLifecycleManager` cleanly in `composition_root.py` **and** have `service.py` verify `PROJECT_CANCELLED` is published with `execution_id` + `correlation_id` exactly once.

---

## 6. Telemetry Attachment & Composition Lifecycle (Required Review §5)

### 6.1 Verified Topology & Ownership [Verified in Source]

- `ExecutorRegistry` (`execution.py:82-118`) stores adapters in `self._executors` and exposes `bound_providers() -> list[str]` and `get(provider_id) -> ModelExecutor`.
- `bind_default_provider_adapters()` (`ai_infrastructure_wiring.py:73-112`) binds `local-m1` (`LocalRuntimeProviderAdapter`), `local-hp` (`LocalRuntimeProviderAdapter`), and `openai-compatible` (`OpenAICompatibleProviderAdapter`), plus any `node_endpoints`. All three inherit `OpenAICompatibleProviderAdapter` (`local_runtime.py:49`) and implement `set_telemetry_sink()`.
- `ExecutionContinuityService` (`ai_infrastructure_wiring.py:181-188`) shares the **exact same `executor_registry` instance** as `AIInfrastructureAdapter`.
- **Bypass Found:** `RAGKnowledgePowerEngine._stage_execute()` (`rag/engine.py:272`) instantiates `LocalRuntimeProviderAdapter(provider_id=provider_id)` ad-hoc, outside `ExecutorRegistry`.

### 6.2 Assessment: Passing `telemetry_sink` to `RAGKnowledgePowerEngine`

- **Independent Need vs. Architecture:** Fixing `composition_root.py:657` covers `DefaultOrchestrationEngine -> ExecutionEngine -> AIInfrastructureAdapter` and `ExecutionContinuityService`, **but does NOT cover `RAGKnowledgePowerEngine`**, because `rag/engine.py:272` does not use `ai_infra.executor_registry`.
- **Critique of `rag/engine.py:272`:** Passing `telemetry_sink=self.event_sink` into `LocalRuntimeProviderAdapter` inside `rag/engine.py` is **valid and immediately consistent** with `CommercialCapabilityRouter` (which already injects `event_publisher=_publish_engine_event` into `RAGKnowledgePowerEngine(event_sink=...)` at `capability_router.py:775`) — **however**, the cleaner long-term contract is injecting `executor_registry` or `ai_adapter` via `build_default_router(..., ai_adapter=...)` (notice `capability_router.py:272` *already receives* `ai_adapter` and `model_router`!). Until `RAGKnowledgePowerEngine` is refactored to consume the shared `ai_adapter`, passing `telemetry_sink=self.event_sink` at `rag/engine.py:272` ensures zero uninstrumented MLX calls.
- **Note on `telemetry_sink` Timing:** Moving `_publish_engine_event` definition earlier OR passing `telemetry_sink=_publish_engine_event` both in `composition_root.py` via `bound_providers()`/`get()` AND optionally into `bind_default_provider_adapters(..., telemetry_sink=...)` guarantees both initial and late-bound adapters receive `_publish_engine_event`.

### 6.3 Strict Separation of Event & Telemetry Layers

| Layer | Producer | Event Vocabulary / Kind | Truthfulness Rule |
|---|---|---|---|
| **1. Provider-Generated Telemetry** | `OpenAICompatibleProviderAdapter.execute()` (`openai_compatible.py:239, 262, 289, 316, 356`) | `telemetry_kind="mlx_inference"`, lifted by `_lift_engine_or_telemetry_event` (`composition_root.py:253`) into `EXECUTION_STARTED` / `EXECUTION_COMPLETED` / `FAILURE_DETECTED`. | Emitted **only** around actual HTTP execution; carries `invocation_id`, `model`, `endpoint`, `http_status`, `prompt_tokens` (`None` if omitted), `completion_tokens`, `duration_ms`, `response_hash`; **zero raw prompts**. |
| **2. Execution-Layer & PowerEngine Events** | `ExecutionEvents` (`engine.py`), `PowerEngine._emit_event` (`base.py:124`), `AgentRuntime` (`runtime.py`) | `EXECUTION_*`, `TASK_*`, `ARTIFACT_*`, `telemetry_kind="tool_call"`, or lifted `STAGE_*` / `SYSTEM_EVENT(unmapped_engine_event)`. | Emitted only by actual stage/tool execution; preserved with `source_subsystem` and `original_event_type`. |
| **3. Kernel Lifecycle Events** | `Kernel`, `DefaultOrchestrationEngine`, `AutoForgeApiService` | `PROJECT_CREATED`, `PROJECT_PLANNING`, `PLAN_CREATED`, `PROJECT_RUNNING`, `LOOP_*`, `PROJECT_CANCELLING`, `PROJECT_CANCELLED`, `PROJECT_FINISHED`, `PROJECT_FAILED`. | `PROJECT_FINISHED` requires verified kernel completion; `PROJECT_CANCELLED` requires verified cleanup. |
| **4. Journal Projections** | `UiEventStore` -> `ExecutionSnapshotBuilder.fold()` (`projection.py:26`) | Derived read model (`ExecutionSnapshot`) from committed WAL rows `<= W`. | Read-only deterministic fold; never synthesizes `mlx_calls`, stages, or terminal outcomes not backed by committed envelopes. |
| **5. Synthetic / Diagnostic Events** | Legacy pre-Phase-21 `act_*` items | *(Forbidden on Phase 21 path — Decision E)* | Any test asserting `mlx_calls` MUST assert `telemetry_kind == "mlx_inference"`, `http_status == 200`, real `invocation_id` from `OpenAICompatibleProviderAdapter`, and real MLX `response_hash` + token counts; manually seeding `UiEventStore` cannot pass the E2E integration gate. |

---

## 7. Truthful Terminal-State Contract (Required Review §6)

### 7.1 Actual Contract Audit [Verified in Source]

1. **`Kernel.submit_request()` (`kernel.py:542-551`):**
   - If cancelled pre-execution (`L509-518`): returns `{"status": "cancelled", "execution_result": {"status": "cancelled", ...}}`.
   - Otherwise: **ALWAYS sets `ret["status"] = "created"`** (`L544`, meaning *project creation succeeded*, NOT execution!) and attaches `ret["execution_result"] = exec_res` and `ret["execution_status"] = exec_res.get("status")` when `should_execute` is True (`L548-550`).
2. **`Kernel.execute_project()` (`kernel.py:604-690`):**
   - Sets `execution_status = "finished"` **only if** `validation_result["valid"]` AND `finalize_result["success"]` AND no loop result has `status in ("failed", "remediate", "escalate")`. Otherwise sets `execution_status` to `"failed"` / `"remediate"` / `"escalate"` — **and does NOT emit `PROJECT_FAILED` onto `event_bus` when validation or finalization fails (`L658-661`)!**
3. **`execute_intent_pipeline_async()` (`service.py:2220-2247` — New Finding D):**
   - Reads `k_status = str((kernel_res or {}).get("status") or "completed").upper()`, sees `"CREATED"`, evaluates `"CREATED" != "FAILED"`, and **falsely publishes `EventType.PROJECT_FINISHED` and returns `status="COMPLETED"` even when `execution_status == "failed"`!**
4. **Other API Routes Audited [Verified in Source]:**
   - `execute_intent_pipeline()` (sync, `service.py:2560-2725`): Checks `kernel_res.get("execution_status") or kernel_res.get("status", "")` at `L2602`, **but** at `L2566-2571` (`is_canonical` gate), if `canonical_outcome` is `None` and `kernel_res["status"] == "created"`, it can silently fall through to legacy synthetic `generate_default_app()` (`L2722`)! *(Preserved for existing `test_intent_and_path_api.py` compatibility when unrouted, but should be flagged if `execution_status` explicitly says `"failed"`.)*
   - `cancel_execution_async()` (`service.py:2289-2398`): Correctly separates `CANCELLING` from `CANCELLED`/`FAILED`, except when racing already-finished runs (§5.2).
   - `execute_capability()` (`service.py:1487`): Pre-existing capability showcase route (hardcoded strings/activities), separate from `/api/intent/execute`.

### 7.2 Single Truthful Terminal-State Mapping [Proposed Change]

| State | Meaning | Required Authoritative Evidence | Journal Event / API Status |
|---|---|---|---|
| **Accepted** | Request validated & queued asynchronously | `start_intent_execution_async()` registered `execution_id`, `project_uuid`, `token`, `initial_seq`. | HTTP `202` (`status="ACCEPTED"`). |
| **Created** | Project persisted in `RuntimeStateManager` | `DefaultProjectInitializer.initialize()` + `runtime_state_manager.create_project()`. | `project.created` (`Snapshot: CREATED`). |
| **Running** | Orchestration actively executing | `DefaultOrchestrationEngine.orchestrate()` entered. | `project.running` (`Snapshot: RUNNING`). |
| **Completed (`FINISHED`)** | Verified successful completion | **ALL required:** `token` not cancelled/failed; `kernel_res` has no exception; `exec_status in {"FINISHED", "COMPLETED"}`; if `completion_module` ran, `validation_result["valid"] is True` and `finalize_result["success"] is True`; no loop `"failed"`/`"remediate"`/`"escalate"`; **and** `UiEventStore` has NOT suffered an unpersisted critical failure (`not observability_degraded` from critical loss, Freeze §5.3). | `project.finished` -> `Snapshot: FINISHED`, async return `COMPLETED`. |
| **Failed** | Execution, validation, or cleanup failure | Kernel exception, `exec_status == "FAILED"` / `"REMEDIATE"`, `validation_result["valid"] is False`, or `cancellation_cleanup_failed=True`. | `project.failed` -> `Snapshot: FAILED`, async return `FAILED`. |
| **Cancelled** | Verified cooperative stop + cleanup | `token.ack_event` set + task exited + owned PGID cleanup returned `None` + `.staging` clean. | `project.cancelling` ... -> `project.cancelled` -> `Snapshot: CANCELLED`. |
| **Timed out** | Bounded wall-clock / provider timeout | `ExecutionTimeoutError` or `LoopStatus.TIMED_OUT` -> propagates failure (`FAILED` with timeout reason unless retried and succeeded). | `failure.detected` -> `project.failed` (`reason="timeout"`). |

*(Note on `ESCALATED` / `WAITING_APPROVAL`: if `execution_status == "escalate"`, do NOT emit `PROJECT_FINISHED`; transition/emit `PROJECT_REVIEWING` / pause awaiting HITL rather than claiming terminal completion.)*

---

## 8. Provider Health-Check & `GET /models` Decision (Required Review §7)

**[Verified in Source]**
- `OpenAICompatibleProviderAdapter` (`openai_compatible.py:155-187`) implements `check_health(self) -> bool` (no `timeout` parameter) calling `list_installed_models(self)` -> `self._sync_request("/models", {}, timeout=10.0)` -> `method="POST"` (`L123`).
- `OllamaProviderAdapter` (`ollama.py:236-244`) implements `async def check_health(self, timeout: float = 5.0) -> bool` and `async def list_installed_models(self, timeout: float = 5.0) -> list[str]`.
- `RAGKnowledgePowerEngine._stage_execute()` (`rag/engine.py:273`) calls `await adapter.check_health(timeout=3.0)`.
- `ModelExecutor` protocol (`interfaces.py:170`) defines only `execute()`; `check_health` / `list_installed_models` are optional adapter capabilities.

**[Proposed Change]**
1. **Standardize `check_health(self, timeout: float = 5.0) -> bool` and `list_installed_models(self, timeout: float = 10.0) -> list[str]`** on `OpenAICompatibleProviderAdapter` so it matches `OllamaProviderAdapter` and satisfies `rag/engine.py:273` without requiring callers to drop timeouts.
2. **Method-Aware `_sync_request`:** Add `method: str = "POST"` to `_sync_request(self, endpoint: str, payload: Optional[dict[str, Any]] = None, timeout: float = 60.0, *, method: str = "POST")`:
   - When `method.upper() == "GET"`, build `urllib.request.Request(url, data=None, headers=headers, method="GET")` (no JSON body, no `Content-Type` header; keep `Authorization` if API key set).
   - Preserve `POST` + JSON payload untouched for `/chat/completions`.
   - Preserve 3-argument `self._http_client(endpoint, payload or {}, timeout)` compatibility (inspect signature for optional `method` kwarg; omit `method` for 3-arg test doubles).
   - Run `list_installed_models()` via `await asyncio.to_thread(self._sync_request, "/models", None, timeout, method="GET")` so health probes never block Uvicorn's event loop.
3. **Endpoint & Default Port Strategy (`:8080/v1` vs `:19801/v1`):**
   - Do **not** silently alter `DEFAULT_LOCAL_RUNTIME_BASE_URL = "http://127.0.0.1:8080/v1"` (`local_runtime.py:41`), because Gate 4 (`test_node_endpoints_wiring.py`) expects `:8080/v1` fallback when `AUTOFORGE_LOCAL_RUNTIME_URL` is unset.
   - Instead, keep `AUTOFORGE_LOCAL_RUNTIME_URL=http://127.0.0.1:19801/v1` as the explicit deployment/runtime configuration (to be defaulted/injected by Phase 21 `DesktopSupervisor` / API launch config — see Unresolved Question 1 in §14).

---

## 9. Authoritative End-to-End Target Execution Lifecycle (Required Review §9)

| Step | Transition | Owner | Inputs -> Outputs | Required Identifiers | Error / Cancel / Persistence |
|---|---|---|---|---|---|
| **1** | API Ingress (`POST /api/intent/execute`) -> Async Task | `AutoForgeApiService` | HTTP JSON -> `202` `{execution_id, project_id, correlation_id, initial_seq, status:"ACCEPTED"}` + spawned asyncio task | Generates `execution_id`, `project_uuid`, `correlation_uuid` | Serializes nothing invalid into `Request.configuration`. Creates `CancellationToken`, registers in `ExecutionTaskRegistry`. |
| **2** | Serializable Request -> Kernel Intake | `AutoForgeApiService` -> `Kernel.submit_request()` -> `DefaultProjectInitializer` | Clean JSON `Request` -> persisted `Project` + `ProjectState` | Preserves `{execution_id, project_id, correlation_id}` | Strict JSON check rejects non-serializable config. Transient cancel checked via `cancellation_lookup(execution_id, project_id)`. Persists `runtime_state.db` + `project.created` (`ui_events.db`). |
| **3** | Kernel Planning -> `DefaultOrchestrationEngine` | `Kernel` / `DefaultOrchestrationEngine` | `StrategicPlan` + `ExecutableWorkflow` -> `loop_context` per loop | Carries `{execution_id, project_id, correlation_id, workflow_id, attempt_number}` | Checks `cancellation_lookup` before each loop and inside `_handle_remediation`; publishes `project.planning`, `plan.created`, `project.running`, `loop.*` with `correlation_id`. |
| **4** | Composition Routing (`KernelExecutionEngineAdapter`) | `KernelExecutionEngineAdapter` | `loop_context` -> either `CommercialCapabilityRouter.invoke()` OR `ExecutionEngine.execute_task_definition()` | Forwards `execution_id`, `project_id`, `correlation_id`, `attempt_number` | Commercial path sets `custom_parameters`; generic path sets `TaskDefinition.metadata` + args. |
| **5** | Execution Engine -> Dispatcher -> Worker | `ExecutionEngine` -> `WorkforceDispatcher` -> `WorkforceWorker` / `EngineeringLoop` | `TaskDefinition` -> `ExecutionContext` -> worker loop iterations | Keeps internal `durable_exec_id` for `DurableExecutionStore`, plus parent `ExecutionContext.execution_id`, `project_id`, `correlation_id`, `stage`, `attempt_number` | `is_cancelled` combines `worker._cancellation_flag` and `cancellation_lookup(execution_id, project_id)`. Durable checkpoints commit first (`18-J.2`). |
| **6** | `AIInfrastructureAdapter` -> Provider Execution | `AIInfrastructureAdapter` -> `ExecutorRegistry` -> `LocalRuntimeProviderAdapter` | `ExecutionContext` -> JSON-safe `ExecutionRequest` -> MLX HTTP `POST /chat/completions` | `parameters` carries `{execution_id, project_id, correlation_id, stage, attempt_number}` (**no token**); adapter mints `invocation_id` | Provider checks `cancellation_lookup` pre-flight & post-`urlopen()`; `DefaultFailureClassifier` stops retries on `cancelled=True`; `timeout` emits `ExecutionTimeoutError`. |
| **7** | Telemetry -> `CanonicalEventBus` -> `UiEventStore` | `OpenAICompatibleProviderAdapter` -> `_publish_engine_event` -> `UiEventSequencer` -> `JournalWriterThread` | Raw telemetry dict -> `BaseEvent` -> redacted `UiEventEnvelope` -> WAL SQLite + SSE fan-out | Preserves `{execution_id, project_id, correlation_id, invocation_id}` end-to-end | Telemetry sink attached at composition via `bound_providers()`/`.get()`; `JournalWriterThread` commits `ui_events.db` *before* `_SseBroker` fan-out. |
| **8** | Completion / Cancel Terminalization & Cleanup | `Kernel.execute_project()` -> `execute_intent_pipeline_async()` -> `ExecutionTaskRegistry` | `kernel_res` (`execution_status`, `validation_result`, `finalize_result`, `loop_results`) -> `PROJECT_FINISHED` / `PROJECT_FAILED` / `PROJECT_CANCELLED` | Same `{execution_id, project_id, correlation_id}` | `execute_intent_pipeline_async()` inspects `execution_status` & `token.is_cancelled()`, never falsely emits `PROJECT_FINISHED`, records terminal status on `ExecutionEntry`, clears `task`, and evicts beyond LRU bound. |

---

## 10. Atomicity & Dependency Graph (Required Review §8)

Critically reassessing the earlier 3-step plan reveals that **false terminal status (New Finding D) and provider health (`Defect 4 + New Finding B`) are cleanly separable**, whereas **Cancellation Ownership (`Defect 1`), Upstream Metadata Propagation (`New Finding A + Defect 3`), Worker Cancellation (`New Finding C`), and Continuity `NON_RETRYABLE` (`continuity.py`) form an atomic core**.

```text
[Batch 1: Independent]   openai_compatible.py (GET /models + check_health(timeout))
                                  │
                                  ▼ (unblocks RAG health probe)
[Batch 2: Independent]   composition_root.py (bound_providers/get) + rag/engine.py (telemetry_sink)
                                  │
                                  ▼ (telemetry arrives once metadata flows)
[Batch 3: Independent]   service.py:2221 + kernel completion check (Truthful execution_status)
                                  │
                                  ▼
[Batch 4: MUST BE ATOMIC — Single Commit / Coherent Unit]
  ├── autoforge_events: CancellationSignal / CancellationLookup Protocol
  ├── cancellation.py: ExecutionTaskRegistry resolve_token + terminal state + bounded cleanup
  ├── service.py: remove token from Request.configuration, strict JSON check, bind lookup, cancel cleanup
  ├── kernel.py + orchestration.py + base.py: resolve token via lookup + propagate execution_id/correlation_id
  ├── kernel_adapters.py + engine.py + dispatch/dispatcher + context/context_builder: preserve parent IDs + hook worker is_cancelled
  └── ai_adapter.py + continuity.py + openai_compatible.py: _build_execution_request (JSON-only params) + lookup cancel + NON_RETRYABLE cancel
```

### Dangerous Intermediate States Prevented by This Sequencing
- **If `CancellationToken` is removed from `Request.configuration` BEFORE `CancellationLookup` + `execution_id` propagation land:** Cooperative cancellation across `Kernel`, `Orchestration`, `PowerEngine`, `WorkforceWorker`, and `OpenAICompatibleProviderAdapter` would silently stop working (no error, tests mocked, silent regression!). Hence **Batch 4 MUST be atomic**.
- **If `Defect 2` (telemetry sink) lands BEFORE `Batch 4` (upstream metadata propagation):** `mlx_inference` events from `ExecutionEngine` would enter `ui_events.db` with `execution_id=None`, `project_id=None`, `correlation_id=None` and fail to appear in `GET /api/executions/{id}/snapshot`! Wait: deploying Batch 2 before Batch 4 is harmless while no live execution succeeds (`Defect 1` still blocks), **provided** Batch 4 is completed before M1a/M1b recertification.

---

## 11. Revised Implementation Sequence (After Owner Authorization)

1. **Batch 1 (Independently Testable):** `openai_compatible.py` (`GET /models` via `asyncio.to_thread`, `_sync_request(method=...)` preserving 3-arg test hook, `check_health(timeout=5.0)`). Verify with `ai_infrastructure/tests/` + live `:19801` health check.
2. **Batch 2 (Independently Testable):** `composition_root.py:657` (`bound_providers()`/`.get()`), plus `rag/engine.py:272` (`telemetry_sink=self.event_sink` + `ExecutionRequest` parameters). Verify adapters have non-`None` `_telemetry_sink`.
3. **Batch 3 (Independently Testable):** `service.py:2221` truthful terminal status (`execution_status` + validation/finalization checks, preventing false `PROJECT_FINISHED` on failure/escalation). Verify with failed/valid kernel tests.
4. **Batch 4 (Atomic Unit):** Cancellation protocol (`autoforge_events`), `ExecutionTaskRegistry` lookup/terminal-guard/bounded-eviction (`cancellation.py`), strict JSON `Request.configuration` (`service.py`), upstream `{execution_id, project_id, correlation_id, stage, attempt_number}` + transient `CancellationLookup` wiring (`kernel.py`, `orchestration.py`, `base.py`, `kernel_adapters.py`, `engine.py`, `dispatch.py`, `dispatcher.py`, `context.py`, `context_builder.py`, `worker.py`, `workers.py`, `ai_adapter.py`, `continuity.py`, `openai_compatible.py`).
5. **Batch 5 (Verification & Certification Gate):** Run full unit, integration, regression suites, and the unmocked live MLX E2E acceptance test (§12).

---

## 12. Detailed End-to-End Acceptance Matrix (Required Review §10)

### 12.1 Single Unmocked Live E2E Acceptance Test Specification
- **Preconditions:** External MLX-LM `0.31.3` running at `http://127.0.0.1:19801/v1` serving `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`; `AUTOFORGE_LOCAL_RUNTIME_URL=http://127.0.0.1:19801/v1`; live Uvicorn server (`create_server(host="127.0.0.1", port=0)`) with real `AutoForgeApiService(data_dir=tmp_dir)` and real `ApiAuthenticator`. **Zero mocks anywhere in API, Kernel, O-2, ExecutionEngine, Workers, or Provider.**
- **Mandatory 15 Evidence Assertions:**
  1. Real API ingress: `POST /api/intent/execute` returns `202 Accepted` (`< 200ms`) with `{execution_id, project_id, correlation_id, initial_seq}`.
  2. Real kernel submission: `RuntimeStateManager` persists clean `ProjectState.configuration` (no `CancellationToken` in DB JSON).
  3. Canonical orchestration: `DefaultOrchestrationEngine` drives loops (asserted via `loop.started`/`loop.executing` envelopes & Gate F).
  4. Real provider invocation: `LocalRuntimeProviderAdapter` hits `http://127.0.0.1:19801/v1/chat/completions`.
  5. Actual MLX inference: response comes from `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2` with real `system_fingerprint`, `prompt_tokens`, `completion_tokens`, `http_status=200`.
  6. Real provider-generated telemetry: `ui_events.db` contains `mlx_inference` (`started` and `completed`) rows emitted through `OpenAICompatibleProviderAdapter._emit_telemetry` -> `_publish_engine_event` -> `CanonicalEventBus`.
  7. Consistent identities: all Kernel, Loop, Worker, and `mlx_inference` envelopes share the **exact** `{execution_id, project_id, correlation_id}` returned by `202 Accepted`.
  8. Zero serialization errors: `0` exceptions in `ProjectState` persistence.
  9. Cancellation propagation verified independently (see Scenario matrix below).
  10. Correct terminal execution status: if prompt/workspace has passing validation -> `FINISHED`; if validation fails -> `FAILED` (matches actual `execution_status`, never false `FINISHED`).
  11. Journal/SSE consistency: live `GET /api/executions/{id}/snapshot` at `W` + `GET /api/events/stream?cursor_mode=execution` replay after `W` folds identically to full `ui_events.db` history.
  12. Zero synthetic inference events: `0` `act_understand`/`act_plan`, `0` hardcoded `qwen2.5-coder-7b` execution rows in `ui_events.db`.
  13. Zero unauthorized fallback: no Ollama or cloud provider invoked; provider IDs strictly local (`local-m1`).
  14. Single orchestrator preserved: Gate F AST & runtime checks pass (`6/6`).
  15. Persistence & API security intact: `401` unauth, `403` Host/Origin/traversal, 11-directive CSP, secret redaction verified.

### 12.2 Scenario Verification Matrix & Environment Classification

| Scenario | Test Target / Environment | Rationale & Honest Hardware/Network Constraints |
|---|---|---|
| **1. Successful Completion (Unmocked Live E2E)** | **Live MLX `:19801`** (`POST /api/intent/execute` with deterministic verification-passable task/workspace) | Exercises full unmocked stack end-to-end against real `Qwen3-Coder-30B-A3B`. |
| **2. Provider Timeout** | **Live MLX `:19801`** (short per-request `timeout_seconds=0.01` at provider / controlled slow endpoint in E2E) | Provokes real `asyncio.wait_for` timeout -> `ExecutionTimeoutError` + `mlx_inference(outcome="timeout")` -> `FAILED`. |
| **3. Provider Unavailable** | **Unreachable loopback port** (`127.0.0.1:19999/v1` — **no changes to live `:19801`**) | Verifies `ProviderUnavailableError` (`Connection refused`), `mlx_inference(outcome="failed")`, and zero deterministic fallback. |
| **4. Cancellation Before Provider Invocation** | **Controlled test provider** (synchronization barrier before MLX call) & **Live API** | Deterministic timing before HTTP dispatch: verifies `CANCELLING -> CANCELLED`, `ack_event`, zero MLX HTTP call emitted. |
| **5. Cancellation During Provider Execution** | **Controlled slow HTTP test provider** (synchronization barrier inside fake server; `http_client` / local stub server) | Deterministic in-flight window: verifies `CANCELLING` while HTTP blocked, socket returns -> response discarded -> `cancelled_in_flight` emitted -> `PROJECT_CANCELLED` persisted. *(Honest limitation: cannot abort MLX server generation mid-stream.)* |
| **6. Failure During Persistence** | **Controlled fault injection** (`sqlite3.OperationalError` / dead writer thread / `QueueFull` on `UiEventStore`) | Verifies `journal_degraded.json`, `observability_degraded=True`, `on_critical_failure` cancellation halt, and startup reconciliation. |
| **7. Retry / Remediation** | **Controlled test provider** (1st call invalid JSON or failing test, 2nd succeeds) + **Live MLX `:19801`** (observe C5 loop re-entry) | Verifies invariant parent `{execution_id, project_id, correlation_id}`, incrementing `attempt_number`, distinct `invocation_id` per MLX call. |
| **8. Cancellation During Retry / Remediation** | **Controlled test provider** (cancel triggered during backoff or between attempt 1 and attempt 2) | Verifies `DefaultFailureClassifier` `NON_RETRYABLE` cancel handling + `_handle_remediation` exit + `PROJECT_CANCELLED`. |

---

## 13. Remaining Risks & Unresolved Questions

- **Risk 1 (Generic `coding` Loop Reliability Under Live 30B MLX):** In Dec 4's downstream probe, the generic `coding` loop exhausted its 2-attempt remediation budget (`generate_plan` uses `max_tokens=350`, `ai_adapter.py:447`, producing truncated plans, and `coding` had no explicit `verification_commands`). Fixing observability and terminal-status truthfulness will expose real `FAILED` vs `FINISHED` outcomes rather than masking them.
- **Risk 2 (Synchronous `urllib.request.urlopen` Bounded Only by Socket Timeout):** Because `OpenAICompatibleProviderAdapter` uses `asyncio.to_thread(urllib.request.urlopen, ...)` (`60s`–`300s`), cooperative cancellation during an active slow MLX call waits up to the socket timeout (or `10.0s` cooperative API cancel grace -> emergency task cancel, while the OS thread finishes on socket close/timeout). True streaming HTTP abort (`httpx.AsyncClient` stream close) is outside minimal M1a/M1b scope.
- **Risk 3 (Pre-Existing Stale O-1 Execution Tests):** `packages/execution/tests/test_context_compaction.py:703,718,725` still import deleted `autoforge_orchestration.orchestrator` (3 pre-existing failures). Regression reporting must continue classifying those honestly rather than masking them.

---

## 14. Explicit Owner Decisions Required Before Implementation

1. **Default Local Endpoint Configuration (`local_runtime.py:41` vs Phase 21 Startup Config):**  
   Should `DEFAULT_LOCAL_RUNTIME_BASE_URL` remain `"http://127.0.0.1:8080/v1"` (preserving Gate 4 tests) with Phase 21 API/Desktop explicitly defaulting `AUTOFORGE_LOCAL_RUNTIME_URL` to `"http://127.0.0.1:19801/v1"`, OR should `DEFAULT_LOCAL_RUNTIME_BASE_URL` itself be frozen to `"http://127.0.0.1:19801/v1"`?
2. **Protocol Location for Transient Cancellation Lookup:**  
   Approve placing the minimal `CancellationSignal` / `CancellationLookup` structural `Protocol` in `autoforge_events` (zero new package edges, imported by every affected package) while keeping `ExecutionTaskRegistry` owned inside `autoforge_api.cancellation`?
3. **Sync `execute_intent_pipeline()` Unrouted Fallback (`service.py:2560-2725`):**  
   Keep sync `execute_intent_pipeline()`'s unrouted greenfield fallback (`generate_default_app()`) untouched for legacy test compatibility (`test_intent_and_path_api.py`), OR fail closed if `execution_status == "failed"` even when `canonical_outcome` is `None`?
4. **Remediation Scope Authorization:**  
   Approve proceeding with **Batches 1 -> 2 -> 3 -> 4 -> 5** as one authorized Phase 21 M1a/M1b remediation & recertification campaign (M2 remains **NOT AUTHORIZED** until live E2E recertification passes)?
