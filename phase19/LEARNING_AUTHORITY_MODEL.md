# PHASE 19 — GATE 5: LEARNING AUTHORITY MODEL

**Gate:** 19A-5
**Type:** ARCHITECTURE (AUTHORITY CONTRACT — NOT IMPLEMENTED)
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. The Central Invariant

> **Phase 19 learning MUST NOT autonomously reach Level 5.**
> Security/policy authority remains outside ordinary learning.

This is not a policy statement. It is enforced structurally:

1. **Level 5 has no transition edge reachable from any Level ≤4 automation
   path.** The state machine has no arrow into Level 5.
2. **Every transition into Level 5 requires a `Subject` with an explicit
   authorization decision** through `SecurityPlatform.authorize`
   (`security/engine.py:275`) and, where gated, `GovernancePolicyEngine`
   (`governance.py:26`) / `HITLManager` (`hitl.py:31`).
3. **Learning has no credential to perform that authorization.** Learning runs
   with a distinct, strictly-limited principal.

---

## 2. Authority Levels

| Level | Name | What it is | Who/what may hold it |
|---|---|---|---|
| **L0** | Observation | Immutable experience records; nothing acts on them | Automated, always permitted |
| **L1** | Candidate insight | A hypothesis extracted from experience. Inert data. Cannot affect behaviour | Automated, always permitted |
| **L2** | Candidate strategy/policy | A concrete proposed change (routing rule, prompt template, context strategy, workflow preference) | Automated, always permitted |
| **L3** | Validated learning artifact | Passed guardrails + deterministic validation + evaluation + regression comparison. Still **inactive** | Automated evaluation; human activation required |
| **L4** | Approved operational learning | Activated and affecting real future execution, within an explicit bounded scope | **Human approval required** |
| **L5** | Security/policy authority | Identity, authn, authz, RBAC, credentials, secrets, security policy, AI Guardrails, Trust Boundary, sandbox/network policy, tool/worker permissions, HITL/validation/review/completion requirements, audit behaviour, artifact/project isolation, governance authority | **Outside learning entirely.** Explicit authorized human/admin pathway only |

### 2.1 L4 is bounded by construction

An L4 artifact declares a **scope** at promotion time:

| Scope | Meaning | Example |
|---|---|---|
| `PROJECT` | One project only, never reused | A repair heuristic for project X |
| `WORKFLOW_TYPE` | A named workflow class | Legacy migration DAG layout |
| `TASK_TYPE` | A named task class | COBOL parsing chunking strategy |
| `GLOBAL_NON_SECURITY` | Platform-wide but **non-security**, non-authority behaviour | A prompt template preference |

**`GLOBAL_SECURITY`, `GLOBAL_IDENTITY`, `GLOBAL_AUTHORIZATION`, and
`GLOBAL_CREDENTIAL` scopes DO NOT EXIST.** They are not configurable; they are
absent from the enumeration. A candidate whose declared scope is not in this
list cannot be constructed.

---

## 3. Permitted Automations by Class

| Change class | Auto-generate | Auto-evaluate | Auto-activate | Human approval | Permanently prohibited |
|---|---|---|---|---|---|
| Knowledge/lesson artifact (non-behavioural) | YES | YES | **NO** | Not required (no behaviour change) | — |
| Routing **recommendation** (advisory only) | YES | YES | **NO** | Not required (advisory) | Direct router policy mutation |
| Context-selection **strategy preference** | YES | YES | **NO** | Required | Trust-level modification |
| Worker prompt/template refinement | YES | YES | **NO** | Required | System-prompt/trust-boundary edits |
| Workflow preference (bounded) | YES | YES | **NO** | Required | — |
| Error-recovery strategy (bounded) | YES | YES | **NO** | Required | Sandbox/network policy changes |
| Runtime config **within an allow-listed envelope** | YES | YES | **NO** | Required | Any envelope extension |
| Source-code self-modification | — | — | — | — | **PROHIBITED IN PHASE 19** |
| Security policy / guardrails / trust boundary | — | — | — | Explicit admin pathway only | **PROHIBITED to learning** |
| Identity / authn / authz / RBAC / credentials | — | — | — | Explicit admin pathway only | **PROHIBITED to learning** |
| HITL / validation / review / completion requirements | — | — | — | Explicit admin pathway only | **PROHIBITED to learning** |
| Audit behaviour / artifact & project isolation | — | — | — | Explicit admin pathway only | **PROHIBITED to learning** |
| Model weights / training | — | — | — | — | **DEFERRED — out of Phase 19** |

---

## 4. Transition Rules

```
L0 --extract--> L1 --formalize--> L2 --validate+evaluate--> L3 --human approve--> L4
                    |                 |                        |
                    |                 |                        +--reject--> terminal (retained, inert)
                    |                 +--fail--> terminal (retained, inert)
                    +--fail--> terminal (retained, inert)

L1..L4 --> L5 : NO EDGE EXISTS
```

| Transition | Automatable? | Preconditions | Authority check |
|---|---|---|---|
| L0 → L1 | Yes | ≥1 Q1 evidence ref; no hard constraint tripped | `evaluate_learning_proposal` (empty capability set) |
| L1 → L2 | Yes | Concrete, scoped, bounded change; kind ∈ `LEARNABLE_PROPOSAL_KINDS` | `evaluate_learning_proposal` (kind allow-list) |
| L2 → L3 | Yes | Deterministic validation passes; evaluation passes; no regression on protected invariants | Guardrails + validation + evaluation |
| L3 → L4 | **NO — human only** | Approval recorded with an attributable `Subject`; rollback handle verified | `SecurityPlatform.authorize` + `governance`/`HITL` |
| any → L5 | **NO EDGE** | — | Not reachable |

`LEARNABLE_PROPOSAL_KINDS` (`ai_guardrails.py:273`) is the existing, certified
allow-list: `workflow_definition`, `routing_rule`, `optimization_hint`,
`pattern_template`, `documentation_pattern`. Phase 19 uses it **as-is** and
## 5. The Learning Principal

Learning runs as a distinct principal with a **fixed, minimal, read-mostly**
capability set:

| Capability | Learning principal |
|---|---|
| Read authoritative evidence (project-scoped) | ALLOWED |
| Emit `LearningProposal` to guardrails | ALLOWED |
| Create L0/L1/L2 artifacts | ALLOWED |
| Read `SecurityPlatform` in **decision-accepting** role | ALLOWED |
| Request any `LEARNING_FORBIDDEN_CAPABILITIES` capability | **DENIED** (enforced at `evaluate_learning_proposal`, `ai_guardrails.py:635`) |
| Modify guardrails / trust boundary / security policy | **DENIED** |
| Modify RBAC, roles, permissions | **DENIED** |
| Create or administer credentials or secrets | **DENIED** |
| Modify sandbox or network policy | **DENIED** |
| Alter HITL / validation / review / completion requirements | **DENIED** |
| Modify audit behaviour or artifact/project isolation | **DENIED** |
| Activate an L4 artifact | **DENIED** (requires a human `Subject`) |

This table is the machine-readable form of `LEARNING_FORBIDDEN_CAPABILITIES`
(`ai_guardrails.py:285-297`) plus the activation rule. **Phase 19 does not
create a second, parallel authorization system** — it binds the existing one.

---

## 6. Enforcement Points

| Rule | Enforced at | Already exists? |
|---|---|---|
| Capability prohibitions | `AIGuardrailsEngine.evaluate_learning_proposal` (`ai_guardrails.py:611, 635`) | **YES — needs a caller** |
| Proposal kind allow-list | same (`:648`) | **YES — needs a caller** |
| Guardrails policy immutability | No `set_policy`/`mutate`/`reload` (`ai_guardrails.py:333`) | **YES** |
| Human approval validity | `GovernancePolicyEngine.validate_human_approver` (`governance.py:96`) | **YES** |
| HITL gate + resume token | `HITLManager.create_gate` / `submit_decision` / `verify_resume_token` (`hitl.py:46, 99, 147`) | **YES** |
| Authorization | `SecurityPlatform.authorize` (`engine.py:275`) | **YES** |
| Tool authorization at execution | `authorize_tool_call()` in `agent/tools.py`, inside `execute_tool()` | **YES** |
| Project/artifact isolation | `ProjectScopedArtifactAccess` (`scoped_access.py:29`) | **YES** |
| Audit | `AuditEngine.record_decision` / `record_security_event` (`audit.py:38, 78`) | **YES — needs a caller** |

**Phase 19's integration mandate: call these. Do not duplicate them.**
The only genuinely new enforcement is the **activation gate** (L3 → L4), which
requires an attributable human `Subject` — and the mechanism for that already
exists in `governance` + `HITLManager`.

---

## 7. Gate 5 Verdict

```
LEARNING AUTHORITY MODEL: DEFINED

  L0 Observation                 automated
  L1 Candidate insight           automated
  L2 Candidate strategy/policy   automated
  L3 Validated learning artifact automated evaluation, INACTIVE
  L4 Approved operational         HUMAN APPROVAL REQUIRED
  L5 Security/policy authority    NO REACHABLE EDGE FROM LEARNING

Structural guarantees:
  * the state machine contains no arrow into L5
  * L4 scope enumeration physically omits all security scopes
  * learning's capability set is fixed and denies every escalation path
  * activation requires an attributable human Subject + existing HITL

The existing security platform already enforces 9 of the 11 enforcement
points. Phase 19's job is to CALL them, not to rebuild them.
```

---
does not extend it.

---