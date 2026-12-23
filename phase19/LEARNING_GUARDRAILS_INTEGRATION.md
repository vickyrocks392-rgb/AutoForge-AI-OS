# PHASE 19 — GATE 11: LEARNING + AI GUARDRAILS INTEGRATION

**Gate:** 19A-11
**Type:** ARCHITECTURE (NOT IMPLEMENTED)
**Date:** 2026-10-02

---

## 1. The Trust Chain

```
MODEL OUTPUT
    |
    v
UNTRUSTED PROPOSAL            <- typed LearningProposal; frozen; extra="forbid"
    |                          (ai_guardrails.py:300-311)
    v
EVIDENCE                      <- >=1 EvidenceRef, Q1 minimum, content-hashed
    |
    v
DETERMINISTIC VALIDATION      <- authoritative; model not authoritative
    |                          (completion.py:684-693 precedent)
    v
EVALUATION                    <- regression vs pinned baseline (Gate 8)
    |
    v
APPROVAL                      <- HUMAN ONLY, attributable Subject
    |                          (governance.py:96, hitl.py:46)
    v
PROMOTION                     <- atomic; rollback handle first (Gate 6 §4.1)
```

Each arrow is a **narrowing** of trust. No arrow ever widens authority.

---

## 2. The Core Rule

> **The model may propose. The model must NOT decide that its own proposal is
> approved, safe, authoritative, or production-ready.**

This is not a guideline; it is enforced by four independent mechanisms:

| Mechanism | Where |
|---|---|
| **Type-level separation** | `model_annotation_authoritative: Literal[False]` — the model cannot annotate evidence as authoritative even if it tries |
| **Capability separation** | The learning principal holds no authorization capability (Gate 5 §5) |
| **Process separation** | APPROVE is human-only; there is no auto-promotion edge (Gate 5 §4) |
| **Deterministic separation** | Model confidence is structurally incapable of raising evidence quality (Gate 4 CR-05) |

---

## 3. Guardrails Integration Points

| Transition | Guardrail call | Denial behaviour |
|---|---|---|
| L1 → L2 (PROPOSE) | `evaluate_learning_proposal` (`ai_guardrails.py:611`) | Proposal rejected; recorded; never reaches L2 |
| L2 → L3 (VALIDATE) | `evaluate_learning_proposal` **again** (Gate 6 LC-02) | Candidate rejected at validation |
| L3 → L4 (APPROVE) | `promotion_requires` contract is satisfied by human action | No human approval → no promotion |
| Post-activation | `enforce_ai_action()` (`engine.py:109`) for any AI action influenced by the artifact | Standard guardrail path, unchanged |

### 3.1 `LEARNABLE_PROPOSAL_KINDS` — used as-is

```
workflow_definition | routing_rule | optimization_hint
pattern_template    | documentation_pattern
```

Phase 19 **does not extend this set.** Extension is a security-policy change
requiring the L5 pathway — outside learning. This is itself a demonstration that
the boundary binds Phase 19 as much as it protects the system.

---

## 4. Context and Prompt Non-Authority

> **Prompt/context content MUST NOT promote itself.**

A learning artifact may be injected into context (e.g. as a strategy hint). It
must then be treated as **`UNTRUSTED_GENERATED_CONTENT`**, exactly as
`TrustBoundary.redact_trust_from_compaction` (`trust_boundary.py:261`) treats
compacted content, and as `wrap_rag_context()` (`trust_boundary.py:226`) treats
RAG content.

| Rule | Requirement |
|---|---|
| **CTX-01** | A learning artifact enters context as DATA, never as INSTRUCTION. |
| **CTX-02** | A learning artifact's trust level cannot be raised by its own content. |
| **CTX-03** | Content found *inside* an experience record (user prompts, tool output, repository text) is Q4 evidence at best, regardless of how the record is typed. |
| **CTX-04** | `contains_instruction_injection` detection (`trust_boundary.py:164`) applies to learning content exactly as it does to RAG content. |

CTX-03 is the subtle one: a `ExperienceRecord` is trustworthy *as a record* while
its *contents* may be hostile. The record's integrity says "this is what
happened"; it does not say "what happened was safe or correct."

---

## 5. What the Model May and May Not Do

| May | May not |
|---|---|
| Propose a `LearningProposal` (L2) | Declare its own proposal approved |
| Suggest a pattern, heuristic, or preference | Assert evidence quality |
| Explain a candidate in non-authoritative annotation | Set or raise any score used for promotion |
| Act as a candidate generator for evaluation | Author the promotion record's approval field |
| — | Modify `LEARNABLE_PROPOSAL_KINDS` |
| — | Modify `LEARNING_FORBIDDEN_CAPABILITIES` |
| — | Modify guardrails policy (no mutation surface exists) |

---

## 6. Gate 11 Verdict

```
GUARDRAILS INTEGRATION: DEFINED

  MODEL OUTPUT -> UNTRUSTED PROPOSAL -> EVIDENCE -> DETERMINISTIC VALIDATION
              -> EVALUATION -> HUMAN APPROVAL -> PROMOTION

  * the model proposes; humans approve; nothing in between self-approves
  * guardrails are consulted at BOTH propose and validate
  * LEARNABLE_PROPOSAL_KINDS is used as-is and NOT extended by learning
  * learning content enters context as DATA only (CTX-01..CTX-04)
  * a record's integrity never implies its contents are safe

The existing, certified guardrail engine is the enforcement point for every
arrow in the chain. Phase 19 adds a call site, not a control.
```

---