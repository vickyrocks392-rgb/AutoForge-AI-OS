# PHASE 19 — GATE 17: IMPLEMENTATION BOUNDARY

**Gate:** 19A-17
**Type:** SCOPE DECISION
**Date:** 2026-10-02

---

## 1. Scope Philosophy

> **Prefer the smallest architecture that creates genuine, measurable learning
> capability.**

Phase 19's success criterion is **not** "the most advanced learning system." It
is: *AutoForge demonstrably improves a real, deterministic metric on real
projects, through a gated pipeline that cannot become an escalation mechanism.*

Anything not required for that demonstration is deferred or prohibited.

---

## 2. MUST IMPLEMENT IN PHASE 19

| # | Item | Why it is mandatory | Gate ref |
|---|---|---|---|
| M-01 | `packages/learning` package with immutable data models (`ExperienceRecord`, `EvidenceRef`, `Candidate`, `PromotionRecord`, `ExperimentRecord`) | No learning state can exist without a typed, immutable contract | Gate 3, 9 |
| M-02 | **Durable, append-only, hashed learning store** | Fixes GAP-02 — all learning is currently lost on restart | Gate 1 |
| M-03 | `EvidenceCollector` reading **real** D1/D2 sources | Fixes GAP-03/GAP-04 — the engine currently receives no evidence at all | Gate 3 |
| M-04 | **`ProposalGateway` calling `evaluate_learning_proposal`** | **Highest priority.** The certified boundary has 0 production callers. Phase 19 is the first change that creates real candidates, so this is where the boundary must become load-bearing | **Gate 10 §5** |
| M-05 | Deterministic `SignalGenerator` with HC-01..HC-12 checked **before** scoring | Security outcomes must be disqualifiers, never signals | Gate 4 |
| M-06 | Evidence-derived confidence (replacing hardcoded constants) | Fixes GAP-06 — the current `>= 0.90` gate is a tautology | Gate 4 §3 |
| M-07 | `CandidateExtractor` (deterministic patterns over `ExperienceRecord`s) | Provides genuine learning content without a model dependency | Gate 6 §5.2 |
| M-08 | `RegressionEvaluator` over 9 protected invariants against a pinned baseline | Prevents catastrophic forgetting and regression masking | Gate 8 |
| M-09 | `ExperimentHarness` (replay/shadow only, read-only, pre-registered criteria) | EVALUATE requires a harness; offline-first per Gate 7 | Gate 7 |
| M-10 | `ApprovalCoordinator` via existing `HITLManager` + `GovernancePolicyEngine` | Human approval is the ONLY path to L4 | Gate 5, 6 |
| M-11 | `PromotionResolver`: atomic promotion, **rollback handle created before activation** | Atomicity and guaranteed recoverability | Gate 6 §4 |
| M-12 | Deterministic rollback (pointer restore, no model reasoning) | Guaranteed recovery | Gate 13 |
| M-13 | Versioning modelled on `packages/artifacts` primitives | No parallel versioning system | Gate 13 §2 |
| M-14 | Audit emission at every lifecycle transition + mandatory `redact_data` | Fixes GAP-10; makes learning auditable | Gate 14 |
| M-15 | Project-scoped reads only; **never through `KernelMemoryEngineAdapter`** | Fixes AMB-01/AMB-02 — cross-project leakage | Gate 2, 9 |
| M-16 | Replace hardcoded Self-Improvement Center / Engineering Experience data with real reads (or honest nulls) | Fixes GAP-09/GAP-12 — fabricated system claims | Gate 14 OS-06/07 |
| M-17 | First learning target wired to `DefaultStrategicEngine` (advisory, bounded) | Proves genuine measurable learning | Gate 15 §5 |
| M-18 | Full test suite per Gate 18 | No feature ships unproven | Gate 18 |

---

## 3. MAY IMPLEMENT IN PHASE 19 (optional; only if M-01..M-18 complete and green)

| # | Item | Constraint if implemented |
|---|---|---|
| O-01 | Model-assisted candidate *generation* (L1) | Output confined to `model_annotation`/L1; never L2+ without guardrails |
| O-02 | Model-assisted explanation of candidates | Non-authoritative annotation only |
| O-03 | Advisory model-routing recommendation (`ModelRouterService`) | **Advisory only.** Never direct router policy mutation |
| O-04 | Learning artifacts surfaced in the Product Experience UI | Only from real records; nulls where unavailable |
| O-05 | Additional learning targets (context strategy, repair strategy) | Each must independently satisfy M-08 regression |
| O-06 | Real Knowledge Platform integration instead of the adapter list | Must use the real trust/contradiction machinery (fixes GAP-08) |
| O-07 | Shadow execution of a candidate alongside baseline | Baseline result authoritative |

---

## 4. DEFER TO LATER PHASE

| # | Item | Reason for deferral |
|---|---|---|
| D-01 | Online A/B experimentation | No operational learning exists yet; needs proven shadow results first |
| D-02 | Customer-outcome signals | No instrumentation exists anywhere in the repo |
| D-03 | Multi-project / cross-tenant learning aggregation | Requires an isolation model beyond project scope |
| D-04 | Autonomous/adaptive experimentation | Prohibited in Phase 19 |
| D-05 | Distributed learning infrastructure | No justified requirement at current scale |
| D-06 | Real `packages/memory` platform implementation | Memory is not learning (ADR-005) |
| D-07 | Trajectory/experience graph materialization | ADR-004 requires a new ADR, not an implementation decision |
| D-08 | Long-horizon drift detection | Needs multi-week baselines |
| D-09 | Phase 20+ roadmap items | Out of scope by instruction |
## 5. PROHIBITED FOR PHASE 19

| # | Prohibited item | Rationale |
|---|---|---|
| P-01 | **Unrestricted source-code self-modification** | Highest-risk class; proven unnecessary (Gate 15 §1) |
| P-02 | **Autonomous security-policy modification** | Level 5; no reachable edge |
| P-03 | **Autonomous credential creation or administration** | Level 5 |
| P-04 | **Autonomous RBAC / permission changes** | Level 5 |
| P-05 | **Extending `LEARNABLE_PROPOSAL_KINDS` or `LEARNING_FORBIDDEN_CAPABILITIES`** | Phase 19 writing permission to widen its own permission |
| P-06 | **AI Guardrails / Trust Boundary modification** | Level 5 |
| P-07 | **Sandbox or network policy modification** | Level 5 |
| P-08 | **HITL / validation / review / completion requirement changes** | Level 5 |
| P-09 | **Audit behaviour or artifact/project isolation modification** | Level 5 |
| P-10 | **Autonomous experimentation / bandit allocation** | Unbounded loop over live behaviour |
| P-11 | **Distributed RL infrastructure** | Scope creep; unjustified |
| P-12 | **Speculative AGI architecture** | Out of scope |
| P-13 | **Brain implementation** | Separate project |
| P-14 | **Phase 20 start** | Out of scope by instruction |
| P-15 | **Commercial Power Engine modification** | No concrete Phase 19 dependency |
| P-16 | **Certified inference topology changes** | Frozen |
| P-17 | **Reopening Phase 18 / Security / ADR-019** | Closed; no regression found |
| P-18 | **Using security violations as optimization signals** | The central prohibition of Gate 4 |
| P-19 | **Auto-promotion without human approval** | Defeats the entire authority model |
| P-20 | **A parallel audit / versioning / security system** | Duplicates certified controls; second source of truth |

---

## 6. Scope Discipline Rules

| Rule | Requirement |
|---|---|
| **SD-01** | §2 items are all-or-nothing as a set; a partial M-list does not constitute Phase 19 completion. |
| **SD-02** | §3 items may only be added **after** §2 is complete and green. |
| **SD-03** | Adding any §3 item that would require touching a §5 prohibited item is itself prohibited. |
| **SD-04** | Any scope change requires a documented decision, not an implementation-time judgement call. |
| **SD-05** | **M-04 (`ProposalGateway`) is non-negotiable and first.** If it cannot be delivered, Phase 19 does not ship. A learning system whose candidates bypass the guardrails is worse than no learning system. |

---

## 7. Gate 17 Verdict

```
IMPLEMENTATION BOUNDARY: DEFINED

  MUST   18 items (M-01..M-18)
  MAY    7 items (O-01..O-07), only after MUST is complete and green
  DEFER  11 items (D-01..D-11)
  PROHIBITED 20 items (P-01..P-20)

NON-NEGOTIABLE: M-04 -- ProposalGateway -> evaluate_learning_proposal.
Without it, the certified self-improvement boundary remains decorative
precisely when Phase 19 makes it load-bearing.
```

---
| D-10 | Brain project | Separate project; does not exist |
| D-11 | Model training / fine-tuning / LoRA | ADR-005 assigns parameters to a separate future pipeline |

---