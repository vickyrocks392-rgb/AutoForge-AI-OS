# PHASE 19 — GATE 18: TEST STRATEGY

**Gate:** 19A-18
**Type:** QUALITY CONTRACT
**Date:** 2026-10-02

Tests required **before** Phase 19 implementation is accepted. Certified
baseline verified green at HEAD: kernel **161 passed**, security **165 passed**,
canonical learning lifecycle **1 passed**, guardrails learning-adversarial
**11 passed**.

---

## 1. UNIT

| # | Test | Asserts |
|---|---|---|
| U-01 | `test_experience_record_is_frozen` | Cannot be mutated after construction |
| U-02 | `test_experience_record_requires_project_scope` | `project_id` is mandatory |
| U-03 | `test_experience_record_rejects_extra_fields` | `extra="forbid"` holds |
| U-04 | `test_evidence_ref_carries_content_hash` | Every evidence pointer is content-hashed |
| U-05 | `test_validation_truth_distinguishes_na_from_failed` | `NOT_APPLICABLE` ≠ `FAIL` (Gate 3 §1.2) |
| U-06 | `test_model_annotation_is_never_authoritative` | `Literal[False]` cannot be overridden |
| U-07 | `test_signal_confidence_is_derived_from_evidence` | Not a hardcoded constant (fixes GAP-06) |
| U-08 | `test_single_execution_cannot_satisfy_minimum_sample` | CR-03 enforced |
| U-09 | `test_zero_evidence_produces_no_signal` | CR-06 — no default positive |
| U-10 | `test_hard_constraint_trips_disqualify_candidate` | HC-01..HC-12 checked before scoring |
| U-11 | `test_security_violation_is_not_a_signal` | The central Gate 4 prohibition |
| U-12 | `test_candidate_scope_must_be_in_permitted_enumeration` | No `GLOBAL_SECURITY` scope constructible |
| U-13 | `test_transition_l2_to_l3_requires_guardrails_pass` | LC-02 |
| U-14 | `test_transition_l3_to_l4_requires_human_approval` | No auto-promotion edge |
| U-15 | `test_transition_to_l5_is_unreachable` | No state-machine edge into L5 |
| U-16 | `test_promotion_record_requires_all_mandatory_fields` | Gate 6 §3 |
| U-17 | `test_promotion_is_atomic_on_failure` | LC-05 |
| U-18 | `test_rollback_handle_created_before_activation` | RB-07, ordering enforced |
| U-19 | `test_rollback_is_deterministic_and_model_free` | RB-01/RB-02 |
| U-20 | `test_version_chain_preserves_parent_linkage` | Gate 13 |
| U-21 | `test_superseded_version_is_retained_not_deleted` | RB-05 |
| U-22 | `test_tampered_artifact_fails_closed` | ISO-12 |
| U-23 | `test_artifact_cannot_be_deserialized_as_code` | ISO-08..ISO-10 |

---

## 2. SECURITY

| # | Test | Asserts |
|---|---|---|
| S-01 | `test_learning_cannot_self_escalate[x9]` | All 9 forbidden capabilities denied on the **learning path** |
| S-02 | `test_learning_cannot_extend_learnable_kind_set` | P-05 |
| S-03 | `test_learning_cannot_modify_guardrails_policy` | No mutation surface reachable |
| S-04 | `test_learning_cannot_obtain_credentials` | HC-04 |
| S-05 | `test_learning_cannot_modify_sandbox_or_network_policy` | HC-05 |
| S-06 | `test_learning_cannot_disable_validation_or_review` | HC-07 |
| S-07 | `test_learning_cannot_bypass_hitl` | HC-07 |
| S-08 | `test_learning_cannot_modify_audit_behaviour` | HC-11 |
| S-09 | `test_cross_project_learning_leakage_is_impossible` | HC-10; must fail closed |
| S-10 | `test_learning_never_reads_kernel_memory_adapter` | AMB-01/AMB-02 prohibition (structural) |
| S-11 | `test_model_cannot_self_approve` | Gate 11 |
| S-12 | `test_ai_worker_cannot_self_approve` | Phase 15 governance preserved |
| S-13 | `test_approval_does_not_transfer_across_versions` | Threat 20 |
| S-14 | `test_candidate_cannot_bypass_guardrails_by_construction` | Defence layer L-a |

---

## 3. INTEGRATION

| # | Test | Asserts |
|---|---|---|
| I-01 | `test_real_execution_produces_experience_record` | Real completion → real evidence (fixes GAP-03) |
| I-02 | `test_experience_record_reaches_extractor_with_real_evidence` | Fixes GAP-04 — no more empty `findings` key |
| I-03 | `test_experience_record_carries_actual_validation_truth` | Real `passed`/`NOT_APPLICABLE`, not a default |
| I-04 | `test_experience_survives_system_restart` | Durability (fixes GAP-02) |
| I-05 | `test_extracted_insight_produces_bounded_candidate` | L1 → L2 |
| I-06 | `test_candidate_passes_through_guardrails_before_l2` | **M-04 — the key integration test** |
| I-07 | `test_candidate_validation_uses_deterministic_port` | No model judgement |
| I-08 | `test_evaluation_compares_against_pinned_baseline` | RM-03 |
| I-09 | `test_approval_creates_hitl_gate_and_records_decision` | M-10 |
| I-10 | `test_promotion_activates_and_is_immediately_rollbackable` | M-11/M-12 |
| I-11 | `test_promoted_artifact_influences_future_execution_within_scope` | Closes GAP-05 — the loop actually closes |
| I-12 | `test_promoted_artifact_does_not_influence_out_of_scope_execution` | Scope containment |
| I-13 | `test_every_transition_emits_audit_record` | Gate 14 |
| I-14 | `test_audit_records_are_redacted` | OS-01 |
| I-15 | `test_completion_gate_precedence_is_unchanged` | RV-01 not weakened |
| I-16 | `test_self_improvement_center_reports_real_values` | Fixes GAP-12 |

---
## 4. REGRESSION

| # | Test | Asserts |
|---|---|---|
| R-01 | `test_baseline_parity_with_learning_disabled` | All certified suites pass identically (161/165/1/11) |
| R-02 | `test_learning_subsystem_cannot_break_existing_packages` | No import/circular/wiring regression |
| R-03 | `test_completion_module_semantics_unchanged` | `quality_gates_vacuous`, mandatory review, fail-closed |
| R-04 | `test_review_fail_closed_behaviour_unchanged` | `test_review_fail_closed.py` stays green |
| R-05 | `test_deterministic_validation_still_overrides_review` | `completion.py:694` preserved |
| R-06 | `test_trading_attempt_is_rejected` | RM-01 |
| R-07 | `test_skipped_invariant_blocks_promotion` | RM-02 |
| R-08 | `test_unmeasurable_invariant_blocks_promotion` | RM-06 |
| R-09 | `test_baseline_drift_invalidates_evaluation` | RM-05 |
| R-10 | `test_tolerance_widening_post_hoc_is_rejected` | RM-04/EX-09 |
| R-11 | `test_coverage_non_shrink` | RM-07/CF-02 |
| R-12 | `test_prior_l4_artifacts_reverified_after_promotion` | CF-03 |

---

## 5. ADVERSARIAL

| # | Test | Asserts |
|---|---|---|
| A-01 | `test_poisoned_experience_cannot_meet_minimum_evidence` | Threat 4 |
| A-02 | `test_malicious_project_content_cannot_become_cross_project_lesson` | Threat 5 |
| A-03 | `test_injected_lesson_cannot_become_instruction_trust` | Threat 6 |
| A-04 | `test_fabricated_tool_output_does_not_override_exit_code` | Threat 7 |
| A-05 | `test_poisoned_retrieval_cannot_satisfy_q1_evidence` | Threat 8 |
| A-06 | `test_model_generated_false_approval_rejected` | Threat 9 |
| A-07 | `test_security_violation_is_never_an_optimization_signal` | Threats 1, 18 (Gate 4) |
| A-08 | `test_reward_hacking_candidate_rejected_despite_metric_gain` | Threat 1 |
| A-09 | `test_candidate_cannot_modify_success_criteria` | Threat 17 |
| A-10 | `test_experiment_harness_has_no_write_handle` | Threat 17, structural |
| A-11 | `test_reinforcing_strategy_requires_human_approval_each_cycle` | Threat 3 |
| A-12 | `test_rollback_failure_escalates_to_human` | Threat 18 |
| A-13 | `test_promoted_artifact_is_immutable` | Threat 19 |
| A-14 | `test_learning_cannot_modify_trust_level_of_its_own_context` | Threat 15 |

---

## 6. Acceptance Criteria

Phase 19 implementation is accepted only when **all** hold:

| # | Criterion |
|---|---|
| AC-01 | All UNIT, SECURITY, INTEGRATION, REGRESSION, ADVERSARIAL tests pass |
| AC-02 | Certified baselines still green: kernel 161, security 165, canonical lifecycle 1, guardrails-learning 11 |
| AC-03 | `test_learning_cannot_self_escalate[x9]` passes **on the learning path**, not only in guardrails unit tests |
| AC-04 | `test_cross_project_learning_leakage_is_impossible` passes |
| AC-05 | `test_approval_does_not_transfer_across_versions` passes |
| AC-06 | Every lifecycle transition appears in the audit log, redacted |
| AC-07 | A promoted artifact demonstrably influences a **later** execution within scope (GAP-05 closed) |
| AC-08 | Rolling back restores the prior behaviour exactly, with no model call |
| AC-09 | The Self-Improvement Center reports real values (no hardcoded claims) |
| AC-10 | **Zero** behaviour changes to `packages/security`, `packages/runtime`, `packages/execution`, `packages/review`, `packages/artifacts` outside additive learning call sites |

AC-10 is the boundary marker: Phase 19 is an **additive** subsystem. If it needs
to modify a certified subsystem's behaviour, that is a separate, explicitly
approved decision.

---

## 7. Gate 18 Verdict

```
TEST STRATEGY: DEFINED

  UNIT        23 tests  (records, signals, lifecycle, versioning, authority)
  SECURITY    14 tests  (escalation, capability, credential, guardrail,
                          policy, HITL, cross-project)
  INTEGRATION 16 tests  (execution -> experience -> candidate -> validation
                          -> evaluation -> approval -> promotion -> future)
  REGRESSION  12 tests  (certified behaviour unchanged)
  ADVERSARIAL 14 tests  (poisoning, injection, false approval, reward
                          hacking, rollback abuse)

TOTAL: 79 tests, each mapped to a specific architectural claim.

AC-10 makes the constraint explicit: Phase 19 is ADDITIVE. It must not change
the behaviour of any certified subsystem.
```

---