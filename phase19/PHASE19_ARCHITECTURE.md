# PHASE 19 — GATE 15: PHASE 19 ARCHITECTURE

**Gate:** 19A-15
**Type:** ARCHITECTURE DECISION (NOT IMPLEMENTED)
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. Design Premise: Learning ≠ Source-Code Modification

The six adaptation classes are **not equivalent**, and Phase 19 treats them as
strictly ordered by risk:

| # | Class | Risk | Phase 19 position |
|---|---|---|---|
| 1 | **Knowledge adaptation** | LOWEST | Bounded knowledge artifact; inert until retrieved |
| 2 | **Strategy adaptation** | LOW | Routing recommendation, context strategy, repair strategy preference |
| 3 | **Policy adaptation** | MEDIUM | Only *operational, non-security* policy preferences, human-approved |
| 4 | **Model adaptation** | MEDIUM-HIGH | Model *recommendations* only (not router policy mutation) |
| 5 | **Runtime configuration adaptation** | MEDIUM | Only within a pre-declared, human-approved allow-list envelope |
| 6 | **Source-code self-modification** | HIGHEST | **PROHIBITED IN PHASE 19** |

**Conclusion of the audit: class 6 is not required.** Nothing in the roadmap
(`ROADMAP.md:1254-1302`) mandates source self-modification, and the certified
architecture already provides a legitimate, lower-risk adaptation surface:
strategy and knowledge artifacts consumed by existing engines under existing
governance. Implementing unrestricted self-modification would add maximum risk
for no roadmap-required benefit.

---

## 2. The 24 Architectural Questions

### Q1. What exactly is learned?

**Bounded, versioned, data-only artifacts of five kinds:**
`workflow_definition` · `routing_rule` · `optimization_hint` ·
`pattern_template` · `documentation_pattern`

These are exactly the five entries in the certified `LEARNABLE_PROPOSAL_KINDS`
allow-list (`ai_guardrails.py:273`). **Phase 19 does not add a sixth.** Each
artifact is inert data with a declared scope, version, origin, trust level,
validation state, approval state, and authority level (Gate 9 §3).

### Q2. Where is learning state stored?

| Store | Content | Mechanism |
|---|---|---|
| Experience records | Immutable L0 evidence snapshots | New durable store in `packages/learning` (§12) |
| Candidate artifacts | L1–L3, frozen data | Same store, separate record type |
| Versioned operational artifacts | L4 + rollback records | **Reuse `packages/artifacts`** (`ArtifactVersion`, `RollbackRecord`) |
| Audit trail | All transitions | **Reuse `AuditEngine`** |
| Lifecycle events | Stage transitions | **Reuse canonical event bus** |

**Not** in `packages/memory` (empty, GAP-01), **not** in Runtime State
(AMB-03), **not** in production source (ISO-01).

### Q3. What is immutable?

| Immutable | Enforced by |
|---|---|
| `ExperienceRecord` | `frozen=True` + append-only (Gate 3 §3) |
| Every artifact version | `ArtifactVersion` immutability (`artifacts/models.py:199-223`) |
| Every `EvidenceRef` | Frozen model + `content_hash` |
| Promotion records | Frozen + audit-recorded |
| Rollback targets | Recorded at promotion, never recomputed (RB-03) |
| Guardrails policy | No mutation API exists (probe-verified) |
| Audit records | Written by `AuditEngine`, never by learning |

### Q4. What can change automatically?

| Automatically | Never automatically |
|---|---|
| L0 record creation | L4 activation |
| L1 extraction | Any Level 5 change |
### Q6. What is permanently prohibited?

Source-code self-modification · security-policy modification · autonomous
credential creation · RBAC changes · AI Guardrails mutation · Trust Boundary
mutation · sandbox/network policy modification · HITL/validation/review/
completion requirement changes · audit behaviour modification · artifact/project
isolation modification · extending `LEARNABLE_PROPOSAL_KINDS` · extending
`LEARNING_FORBIDDEN_CAPABILITIES` · autonomous experimentation · using security
violations as signals.

### Q7. How are learning signals generated?

From `ExperienceRecord`s built from D1/D2 authoritative sources only (Gate 3
§1.1). Positive: deterministic validation pass, completion success, improved
deterministic quality, successful recovery, reduced cost/latency/retries.
Negative: validation failure, review rejection, execution failure, recovery
failure, repeated retry. **Security outcomes are disqualifying hard constraints
(HC-01..HC-12), never signals.**

### Q8. How are candidates evaluated?

Against a **pinned baseline** across all nine protected invariants (Gate 8), via
offline replay → shadow → offline test suites → human review. INCONCLUSIVE is a
valid outcome.

### Q9. How are candidates promoted?

`evaluate_learning_proposal` at L1→L2 and L2→L3 → deterministic validation →
evaluation + regression → **human approval** → atomic promotion with the
rollback handle created **before** activation → monitoring.

### Q10. How is rollback performed?

Deterministic pointer restore to a version id recorded at promotion time. No
model reasoning. Superseded versions are retained and timestamp-stamped, never
deleted. Rollback failure escalates to a human.

### Q11. How is learning isolated?

Seven boundaries (ISO-01..ISO-07): not in source, not in security policy, not in
credentials, not in runtime state, not in audit internals, project-scoped
ownership, project-scoped boundaries. Artifacts are data-only, never executable
(ISO-08..ISO-12).

### Q12. Integration with AI Guardrails?

Learning **submits** `LearningProposal` objects to `evaluate_learning_proposal`
at two lifecycle edges and consumes the decision verbatim. Guardrails decide;
learning never self-certifies (Gate 11).

### Q13. Integration with Memory?

Learning does **not** own memory and does not read through
`KernelMemoryEngineAdapter` (project-unfiltered and fail-open — AMB-01/AMB-02).
Where memory context is useful it is read **project-scoped** and is Q2/Q4
evidence. Memory continues to preserve and recall only (ADR-005).

### Q14. Integration with Knowledge?

Learning proposes knowledge artifacts; the Knowledge Platform's own trust and
contradiction machinery governs acceptance. Phase 19 does **not** bypass
`knowledge_platform` by writing to a list (GAP-08) — where the real platform is
available, Phase 19 uses it.

### Q15. Integration with Context Engineering?

Learning may **recommend** a context-selection strategy within a bounded scope.
The CE engine executes it. Trust classification is applied unconditionally and
cannot be modified by learning (CTX-01..04).
## 3. Component Architecture

```
                 EXISTING (unchanged, called by Phase 19)
  +---------------------------------------------------------------+
  | SecurityPlatform | AIGuardrailsEngine | TrustBoundary          |
  | GovernancePolicyEngine | HITLManager | Authorization           |
  | AuditEngine | CredentialManager | EgressPolicy              |
  | EvaluationEngine | CompletionModule | ReviewEngine             |
  | ProjectScopedArtifactAccess | ArtifactVersion/RollbackRecord  |
  | ContextBuilder | ModelRouterService | StrategicEngine          |
  +---------------------------------------------------------------+
         ^                    ^                    ^
         | all decisions       | all evidence        | all versioning
         | accepted as         | read from           | reused from
         | decisions           | (project-scoped)    | (no parallel system)
=========|=====================|=====================|========================
         |                     |                     |
   +-----+---------------------+---------------------+-----+
   |            NEW - Phase 19 (minimal)                  |
   |  +-----------------------------------------------+  |
   |  | packages/learning                              |  |
   |  |  * models: ExperienceRecord, EvidenceRef,      |  |
   |  |             Candidate, LearningVersion,        |  |
   |  |             PromotionRecord, ExperimentRecord  |  |
   |  |  * EvidenceCollector  (reads D1/D2, scoped)    |  |
   |  |  * SignalGenerator    (Gate 4, hard constraints)|  |
   |  |  * CandidateExtractor (deterministic patterns) |  |
   |  |  * ProposalGateway    -> evaluate_learning_     |  |
   |  |                         proposal   [KEY]       |  |
   |  |  * RegressionEvaluator (9 invariants, baseline) |  |
   |  |  * ExperimentHarness   (replay/shadow, read-only)| |
   |  |  * ApprovalCoordinator -> HITL + governance     |  |
   |  |  * PromotionResolver  (atomic, rollback first) |  |
   |  |  * LearningStore       (append-only, hashed)    |  |
   |  +-----------------------------------------------+  |
   +----------------------------------------------------+
```

**The single most important line** is `ProposalGateway -> evaluate_learning_proposal`.
It is the only new component that touches an existing security decision, and it
has **no independent logic** — it submits and accepts the verdict.

---

## 4. Security Invariants (Consolidated)

| ID | Invariant | Enforcement |
|---|---|---|
| SI-1 | Learning cannot grant itself authority | No L5 edge; fixed capability set; `LEARNING_FORBIDDEN_CAPABILITIES` |
| SI-2 | Learning cannot self-approve | No auto-promotion edge; `promotion_requires` always includes `human_authorization` |
| SI-3 | Security violations are never signals | HC-01..HC-12 checked before scoring |
| SI-4 | Learning artifacts are data, never code | ISO-08..ISO-10; frozen + `extra="forbid"` models |
| SI-5 | Learning never writes source, policy, credentials, or audit internals | ISO-01..ISO-05 |
| SI-6 | Learning never crosses a project boundary | HC-10; project scoping by construction |
| SI-7 | Learning never overrules deterministic validation | RV-01; PI-2 ABSOLUTE |
| SI-8 | Every promotion is atomic and reversible | LC-05; rollback handle created before activation |
| SI-9 | Rollback requires no model reasoning | RB-01/RB-03 |
| SI-10 | Every transition is audited and redacted | Gate 14; `redact_data` mandatory |

---

## 5. The First Genuine Learning Target

**`DefaultStrategicEngine`** (`strategic_engine.py`) is the recommended first
target: it is production-wired, has no external dependencies beyond its inputs,
produces deterministic output, and is currently a pure template emitter. A
learned `optimization_hint` or `pattern_template` can boundedly influence its
requirement decomposition and acceptance-criteria emphasis — **without touching
security, and with deterministic validation available as ground truth.**

`ModelRouterService` (`router.py:100`) is the recommended second target, as an
**advisory recommendation only** — never direct router policy mutation.

---

## 6. What This Architecture Deliberately Does Not Do

- No source-code self-modification (class 6 prohibited)
- No model training / weight updates
- No online A/B experimentation in Phase 19
- No autonomous/adaptive experimentation
- No distributed learning infrastructure
- No parallel audit, versioning, or security system
- No Brain
- No Phase 20 work
- No change to certified inference topology or Commercial Power Engines

---

## 7. Gate 15 Verdict

```
PHASE 19 ARCHITECTURE: DEFINED

  * learning = bounded, versioned, data-only artifacts of 5 certified kinds
  * state lives in packages/learning + REUSED artifacts/audit/event systems
  * L0-L3 inert; only human-approved L4 affects behaviour, within a bounded
    scope
  * source-code self-modification is PROVEN UNNECESSARY and PROHIBITED
  * the smallest architecture that creates genuine, measurable learning:
      evidence collection -> deterministic extraction -> guarded proposal
      -> validation -> regression evaluation -> human approval -> atomic
      promotion -> deterministic rollback

10 consolidated security invariants (SI-1..SI-10).
```

---

### Q16. Integration with Review?

Review evaluates candidate evidence (RE-04) and cannot be bypassed. Review
verdicts are evidence input (D2/Q3), never a promotion authority (RV-02).

### Q17. Integration with Validation?

Validation is **authoritative** and **outranks** both review and learning
(RV-01, Gate 8 PI-2 ABSOLUTE). Learning uses the existing deterministic
validation port; it does not create a parallel validator.

### Q18. Integration with Audit?

Every lifecycle transition emits an `AuditEngine` record (Gate 14). Redaction is
mandatory before writing. **No parallel audit architecture is created.**

### Q19. How is project isolation preserved?

Every `ExperienceRecord` carries a required `project_id`; every artifact read
goes through `ProjectScopedArtifactAccess`; cross-project access is HC-10; the
learning engine structurally never reads unfiltered memory.

### Q20. Preventing self-reinforcing bad learning?

Minimum sample size per signal class (CR-03); re-verification of prior artifacts
(CF-03); coverage non-shrink (CF-02); human approval at every cycle; baseline
pinned per candidate.

### Q21. Preventing reward hacking?

Hard constraints checked **before** scoring; no-trading rule (RM-01); all
invariants must be evaluated (RM-02); an unmeasurable invariant **blocks**
(RM-06); evidence must be Q1 with independent corroboration; security outcomes
are never scored.

### Q22. Preventing security-policy drift?

No reachable edge into Level 5; the allow-list is not extended by learning;
forbidden capabilities are fixed; policy has no mutation API; every promotion is
human-approved with an attributable subject.

### Q23. Preventing catastrophic regression?

Nine protected invariants with three ABSOLUTE; pre-registered tolerances;
baseline immutability; prior artifacts retained and re-verified; rollback is
automatic and deterministic.

### Q24. What is the minimum implementation required?

See §12 and `PHASE19_IMPLEMENTATION_SCOPE.md`.

---
| L2 proposal creation (after guardrails) | Security policy modification |
| Deterministic validation execution | RBAC / credential / identity changes |
| Evaluation + regression comparison | HITL / review / validation requirement changes |
| Audit record emission | Audit behaviour modification |
| **Rollback** (restores prior state; grants no authority, RB-08) | Source-code modification |

### Q5. What requires approval?

**Every L3 → L4 transition.** Human approval with an attributable `Subject`,
validated by `GovernancePolicyEngine.validate_human_approver`, recorded via
`HITLManager`. There is no auto-promotion edge. Rollback-failure escalation also
requires a human.

---