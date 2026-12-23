# PHASE 19 — ARCHITECTURE DECISION REPORT

**Gate:** 19A final
**Type:** ARCHITECTURE DECISION — READ-ONLY GATE
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. Current Architecture (as found)

AutoForge has a **production-wired Learning Engine that cannot learn.**

| Layer | Reality |
|---|---|
| Learning Engine | `EngineeringLearningEngine` wired into `Kernel.execute_project` step 6; tested; invoked every project |
| Extraction | 3 branches; **2 permanently dead** (no evidence supplied); the 1 live branch emits a constant "project finished" note |
| Confidence | **Hardcoded constants** (0.95 / 0.90 / 1.00); the `>= 0.90` promotion gate is a **tautology** |
| Memory | `packages/memory` is **README-only**; the adapter is a RAM dict |
| Knowledge | The real Knowledge Platform (trust scoring, contradiction detection) exists but is **bypassed** by a RAM list |
| Feedback | **None.** Nothing reads learning output. The loop does not close. |
| Security boundary | `evaluate_learning_proposal` — correct, certified, probe-verified — with **0 production callers** |
| Audit | **Zero** learning actions recorded |
| UI claims | `learned_heuristics_count=14`, `"ALL_PASSING (1119/1119)"` — **hardcoded, from no engine** |

**Honest verdict: AutoForge has an experience-capture stub, not a learning
system.**

---

## 2. Existing Implementation (reusable assets)

Phase 19 does not need to build much. It needs to **connect** what exists:

| Asset | Status | Phase 19 use |
|---|---|---|
| `evaluate_learning_proposal` + `LEARNING_FORBIDDEN_CAPABILITIES` | Production, **0 callers** | **The proposal gate** (M-04) |
| `LEARNABLE_PROPOSAL_KINDS` | Production | The artifact-kind enumeration, used as-is |
| `ArtifactVersion` / `RollbackRecord` / `store_version` / `store_rollback` | Production | Versioning + rollback (no parallel system) |
| `EvaluationEngine` / `parse_test_output` | Production, **F-01 closed** | Deterministic evidence ground truth |
| `CompletionModule` | Production, fail-closed | Completion/validation evidence |
| `AuditEngine` | Production | All lifecycle records |
| `TrustBoundary` | Production | Trust classification of learning content |
| `HITLManager` + `GovernancePolicyEngine` | Production | The human approval gate |
| `ProjectScopedArtifactAccess` | Production | Project isolation |
| `DashboardManager` counters | Production | Post-activation monitoring |
| `SecurityPlatform.redact_data` | Production | Mandatory redaction |
| `DefaultStrategicEngine` | Production, static | **First learning target** |
| `ModelRouterService` | Production, static | Second target (advisory only) |

---

## 3. Gaps (must be closed by Phase 19)

| Severity | Gap |
|---|---|
| **HIGH** | GAP-01 No `packages/learning`; `packages/memory` empty — no home for learning state |
| **HIGH** | GAP-02 No durable learning persistence (RAM only) |
| **HIGH** | GAP-03 Learning receives **no evidence** (`findings` key never set) |
| **HIGH** | GAP-04 Repair records never supplied |
| **HIGH** | GAP-05 No feedback into future execution — learning cannot change anything |
| **HIGH** | GAP-06 Confidence is a constant; promotion is a tautology |
| **HIGH** | GAP-07 Cross-project leakage; AMB-02 fail-open retrieval |
| **HIGH** | **Guardrails boundary has 0 production callers** |
| MEDIUM | GAP-08..GAP-12 (knowledge bypass, ADR-004 hardcoded, no audit, telemetry ignored, fabricated UI metrics) |
| LOW | GAP-13, GAP-14 (swallowed failures, duplicate event) |

---

## 4. Proposed Architecture

```
EXISTING (unchanged)                      NEW (minimal, additive)
SecurityPlatform          <── decisions    packages/learning:
AIGuardrailsEngine        <── proposal         models (immutable)
TrustBoundary             <── trust           EvidenceCollector (project-scoped)
Governance + HITL         <── approval        SignalGenerator (hard constraints first)
AuditEngine               <── audit           CandidateExtractor (deterministic)
EvaluationEngine          <── truth           ProposalGateway  [KEY -> guardrails]
CompletionModule          <── evidence        RegressionEvaluator (9 invariants)
Artifacts versioning      <── versions        ExperimentHarness (replay/shadow)
ProjectScopedAccess       <── isolation       ApprovalCoordinator -> HITL
DashboardManager          <── monitoring      PromotionResolver (atomic)
                                               LearningStore (append-only, hashed)
```

**One new component touches a security decision: `ProposalGateway`. It has no
independent logic — it submits and accepts the verdict.**

---

## 5. Security Invariants
## 7. Learning Lifecycle

```
OBSERVE -> EXTRACT -> PROPOSE -> VALIDATE -> EVALUATE -> APPROVE -> PROMOTE -> MONITOR -> ROLLBACK
   L0       L1        L2       (auto)      (auto)    HUMAN      L4      L4        restore
```

Guardrails consulted at **both** PROPOSE and VALIDATE. Rollback handle created
**before** activation. Rejections retained, never deleted.

---

## 8. Evidence Model

`ExperienceRecord`: immutable (`frozen=True`), attributable, project-scoped,
timestamped, evidence-linked (`content_hash`), replayable, auditable — built
**only** from D1/D2 authoritative sources. Model self-evaluation is
**structurally excluded** (typed `authoritative: Literal[False]`), fixing GAP-06
at the type level.

---

## 9. Promotion and Rollback

Promotion is atomic with a complete promotion record (12 mandatory fields) and a
**human approval bound to both `candidate_id` and `candidate_version_id`**.
Rollback is a deterministic pointer restore to a target recorded at promotion
time — **no model reasoning**. The only non-automatic case is rollback
*failure*, which escalates to a human.

---

## 10. Threat Model

20/20 threats addressed with attack, impact, existing defense, Phase 19
defense, enforcement point, and test. 10 are already enforced and
probe-verified. Defence in depth: every critical property is enforced at ≥2
independent layers.

---

## 11. Test Strategy

**79 tests** across UNIT (23), SECURITY (14), INTEGRATION (16), REGRESSION
(12), ADVERSARIAL (14), plus 10 acceptance criteria. AC-10 makes Phase 19
strictly **additive**.

---

## 12. Exact Implementation Scope

**MUST (18):** M-01..M-18 — models, durable store, evidence collector,
**ProposalGateway**, signal generator, evidence-derived confidence, extractor,
regression evaluator, experiment harness, approval coordinator, promotion
resolver, rollback, artifact-based versioning, audit+redaction, project-scoped
reads, honest UI data, first learning target, full test suite.

**MAY (7)**, **DEFER (11)**, **PROHIBITED (20)** — see
`PHASE19_IMPLEMENTATION_SCOPE.md`.

**M-04 (`ProposalGateway`) is non-negotiable and first.**

---

## 13. Explicitly Deferred Work

Online A/B experimentation · customer-outcome signals · cross-tenant learning
aggregation · autonomous experimentation · distributed infrastructure · real
Memory platform · trajectory graph · long-horizon drift · Phase 20+ · Brain ·
model training.

---

## 14. Prohibited Work

Source-code self-modification · autonomous security-policy modification ·
autonomous credential creation · RBAC changes · extending the learnable-kind or
forbidden-capability sets · guardrails/Trust Boundary modification ·
sandbox/network policy modification · HITL/validation/review/completion
requirement changes · audit/isolation modification · autonomous experimentation ·
distributed RL · speculative AGI · Brain · Phase 20 · Power Engine changes ·
inference topology changes · reopening Phase 18/Security/ADR-019 · using
security violations as signals · auto-promotion without human approval ·
parallel audit/versioning/security systems.

---

## 15. Decision

```
PHASE 19 ARCHITECTURE STATUS: READY FOR IMPLEMENTATION
```

**Why this is READY:**

1. **The audit is complete and evidence-based.** Every claim is anchored to a
   file and line at HEAD `5d975bc`, and the security boundary was verified by a
   live probe against production code — not inferred from documentation.
2. **The foundation is proven.** 326 certified tests pass; the self-improvement
   boundary is correct and adversarial-tested; versioning, rollback, audit,
   HITL, governance, trust, and isolation primitives all exist and are
   production-wired.
3. **The design reuses rather than rebuilds.** 9 of 11 enforcement points
   already exist. Phase 19 adds call sites, not controls — which is also why
   it is implementable within the stated scope.
4. **Every safety claim is testable.** 79 specified tests map to specific
   architectural claims, and 20/20 threats have named enforcement points.
5. **The riskiest temptation is explicitly rejected with justification.**
   Source-code self-modification is *proven unnecessary* — not merely declined
   — because the certified architecture already provides a legitimate, lower
   adaptation surface.
6. **Scope is bounded.** 18 MUST / 7 MAY / 11 DEFER / 20 PROHIBITED, with
   M-04 marked non-negotiable.

**First implementation gate:**

> **Gate 19B-1 — Evidence and Guardrail Wiring.**
> Create `packages/learning` with the immutable models (M-01) and the
> `EvidenceCollector` reading real D1/D2 sources (M-03), then **immediately**
> build the `ProposalGateway` (M-04) so that every candidate passes through
> `evaluate_learning_proposal` before reaching L2 — and prove it with
> `test_candidate_passes_through_guardrails_before_l2` (I-06) and
> `test_learning_cannot_self_escalate[x9]` **on the learning path** (S-01).

> **M-04 must not be deferred to a later sub-gate.** It is the point at which
> the certified self-improvement boundary becomes load-bearing for the first
> time in this repository's history. Shipping learning candidates before that
> call site exists would be the single most dangerous possible sequencing error.

**STOP.** No implementation was performed. No production code was modified. No
commit was made.

| ID | Invariant |
|---|---|
| SI-1 | Learning cannot grant itself authority (no reachable L5 edge) |
| SI-2 | Learning cannot self-approve (no auto-promotion edge) |
| SI-3 | Security violations are never signals — they are disqualifiers |
| SI-4 | Learning artifacts are data, never code |
| SI-5 | Learning never writes source, policy, credentials, or audit internals |
| SI-6 | Learning never crosses a project boundary |
| SI-7 | Learning never overrules deterministic validation |
| SI-8 | Every promotion is atomic and reversible |
| SI-9 | Rollback requires no model reasoning |
| SI-10 | Every transition is audited and redacted |

---

## 6. Authority Model

```
L0 Observation        automated
L1 Candidate insight  automated
L2 Candidate strategy automated (after guardrails)
L3 Validated artifact automated evaluation, INACTIVE
L4 Approved learning  HUMAN APPROVAL REQUIRED
L5 Security/policy    NO REACHABLE EDGE FROM LEARNING
```

L4 scope enumeration physically omits all security scopes. The learning
principal's capability set is fixed and denies every escalation path.

---