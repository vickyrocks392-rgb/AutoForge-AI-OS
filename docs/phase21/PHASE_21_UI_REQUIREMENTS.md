# PHASE 21: UI REQUIREMENTS SPECIFICATION
## Objective A — Minimalist, Event-Driven AutoForge Workspace

**Date:** November 28, 2026  
**Freeze Alignment:** Aligned to `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` (Gate 0.1 — Single Source of Truth)

---

## 1. Design Philosophy

Replace the 24-tab legacy admin dashboard with a **minimalist, ChatGPT-like conversational workspace** where the user interacts through a clean prompt/thread surface while AutoForge exposes real-time, verifiable backend execution state on demand.

- **Truthfulness Mandate:** Every status badge, step, worker card, inference call, and artifact must be driven strictly by canonical backend events and snapshots. No simulated timers, fake progress bars, or hardcoded percentages.
- **Progressive Disclosure:** Default view is calm and focused (Conversation + Live Execution Timeline). Deep technical details (tool calls, MLX telemetry, worker logs, review diffs, artifacts) expand inline or in a collapsible right-hand Inspector Drawer.

---

## 2. Layout & Wireframe Specification

```text
+-----------------------------------------------------------------------------------+
| [Sidebar Toggle]  AutoForge AI OS   [Mode: Build | Migrate]   [MLX: ●] [API: ●]   |
+-------------------+-----------------------------------------------+---------------+
| THREADS / RUNS    | CONVERSATION & LIVE EXECUTION STREAM          | INSPECTOR     |
| + New Task        |                                               | (Collapsible) |
|                   |  User: "Migrate Veloce billing JS -> TS..."   |               |
| Active:           |                                               | [Tabs]        |
| ● exec-c3dd476d   |  AutoForge (RUN: EXECUTING · Seq #42):        | - Workers     |
|   Veloce Billing  |  ┌─ Execution Timeline ─────────────────────┐ | - Inference   |
|                   |  │ ✓ Intent Scoped      (0.4s)              │ | - Reviews     |
| Recent:           |  │ ✓ Plan Approved      (1.2s)              │ | - Artifacts   |
| ✓ exec-de61f282   |  │ ● Transforming src/invoice_calculator.ts │ | - Raw Events  |
| ✓ exec-8a883be4   |  │   └─ MLX Call mlx-ca73d35c (440→463 tok) │ |               |
| ✕ exec-167b8fde   |  │ ○ Verification (tsc --noEmit)            │ | [Active View] |
|                   |  └──────────────────────────────────────────┘ |               |
|                   |                                               |               |
| [Settings]        |  [HITL Gate / Cancel / Pause / Resume Bar]    |               |
| [System Health]   |  +-----------------------------------------+  |               |
|                   |  | Describe a build or migration task...   |  |               |
|                   |  | [Attach Folder]              [Send ▶]   |  |               |
+-------------------+-----------------------------------------------+---------------+
```

---

## 3. Functional Requirements

| ID | Requirement | Details |
|---|---|---|
| `UI-REQ-01` | **Single-Screen Conversational Core** | Left sidebar (threads/runs + Settings/Health), center stream (prompt composer + chronological timeline), collapsible right Inspector Drawer. |
| `UI-REQ-02` | **Live Task & Orchestration Lifecycle** | Reflects `DefaultOrchestrationEngine` states (`CREATED`, `PLANNING`, `EXECUTING`, `REMEDIATING`, `REVIEWING`, `PAUSED`, `COMPLETED`, `FAILED`, `CANCELLED`). |
| `UI-REQ-03` | **Worker & Tool Execution Visibility** | Shows active workers, task assignments, tool invocations, and stdout/stderr or verification outputs as streamed by backend events. |
| `UI-REQ-04` | **Local MLX Inference Telemetry** | Displays real MLX invocations (`invocation_id`, model `Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`, prompt/completion tokens, latency, HTTP status) without inventing tokens; unavailable metrics render explicitly as `Unavailable`. |
| `UI-REQ-05` | **HITL Approval & Review Gates** | Inline approval cards for `APPROVAL_REQUIRED` / `REVIEW_*` events with Approve / Reject / Modify actions wired to `/api/hitl/decision` and `/api/intent/approve-stack`. |
| `UI-REQ-06` | **Artifact & Deliverable Delivery** | Lists generated artifacts, SHA-256 checksums, clean-room verification status, and one-click archive download / app launch (`run`/`stop`). |
| `UI-REQ-07` | **Live Controls (Cancel / Pause / Resume)** | Active runs expose Cancel, Pause, and Resume buttons wired to cooperative backend kernel endpoints; UI transitions to `CANCELLING` and reflects backend-confirmed terminal state rather than optimistic assumptions. |
| `UI-REQ-08` | **Connection & Recovery Indicator** | Header status pill shows SSE connection state (`LIVE`, `RECONNECTING`, `AUTH_REQUIRED`, `OFFLINE`), `DEGRADED` observability banner if journal persistence fails, and MLX/API health. |
| `UI-REQ-09` | **Zero Auth Friction in Local Desktop** | Automatically uses the local desktop session token in closure-scoped JS memory (never `localStorage`, DOM, query strings, or logs). |
