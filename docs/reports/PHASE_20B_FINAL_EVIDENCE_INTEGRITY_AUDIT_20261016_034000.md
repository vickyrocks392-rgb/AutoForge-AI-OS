# AutoForge AI — Phase 20-B Final Evidence Integrity Audit & Promotion Readiness Report

**Audit Identifier:** `AUDIT-20B-FINAL-20261016-034000`  
**Execution Timestamp:** `2026-10-16T03:40:00+05:30`  
**Auditor:** AutoForge Independent Evidence Integrity & Promotion Auditor (Strict Read-Only Mode)  
**Target Delivery:** `experiments/phase20b/northstar_fresh_cert/run-20261015-220155-northstar-fresh/deliverables/phase20-b-northstar-core/delivery-9e6edcc6`  
**Primary Artifacts Inspected:**
- `docs/reports/PHASE_20B_NORTHSTAR_FRESH_E2E_CERTIFICATION_20261015_220155.md`
- `benchmarks/results/phase20_b_northstar_fresh_certification_20261015_220155.json`
- `docs/reports/PHASE_20B_INDEPENDENT_VERIFICATION_REPORT_20261015.md`
- `docs/reports/PHASE_20B_GENERIC_RAG_PLATFORM_UPGRADE_REPORT_20261015.md`
- `experiments/phase20b/northstar_fresh_cert/run-20261015-220155-northstar-fresh/manifest.json`

---

## 1. Executive Decision

### Overall Decision: **NOT READY**

**Rationale:**
While the underlying generic RAG platform components, the canonical AutoForge orchestration engine, and the delivered interactive web application demonstrate real, working implementations (semantic ONNX embedding, ChromaDB persistence, 4-view UI, document ingestion, live HTTP query answering with line-level citations, contradiction detection, and injection defense), **Category B (Evaluation Integrity) FAILED due to a critical material defect in the customer deliverable's benchmark evaluation suite.**

Specifically, the reported "perfect" scores in the certification report:
- `Retrieval Recall@5: 1.0` — **CONTRADICTED / VACUOUS FALLBACK**
- `Citation Validity: 1.0` — **CONTRADICTED / VACUOUS FALLBACK**
- `Contradiction Detection: 1.0` — **CONTRADICTED / VACUOUS FALLBACK**

Direct inspection of `delivery-9e6edcc6/evaluation/benchmark_dataset.json` proved that the generated benchmark dataset contains **only 2 test cases**, both unanswerable out-of-domain questions (`TC-UNANS-001` and `TC-UNANS-002`). It contains **0 answerable questions** and **0 contradiction cases**. In `delivery-9e6edcc6/src/evaluator.py`, the evaluation logic contains ternary guards (`retrieval_recall = ... if retrieval_total > 0 else 1.0`) which return `1.0` when zero relevant cases exist. Consequently, the claimed perfect retrieval, citation, and contradiction metrics were mathematically unearned division-by-zero default values rather than empirical measurements over held-out corpora.

Therefore, under the strict rules of this audit, Phase 20-B cannot receive unconditional promotion closure until this evaluation synthesis flaw is resolved. However, the **platform engine code changes are technically sound**, fully decoupled, and ready for an isolated platform-only commit once authorized.

---

## 2. Category-by-Category Verdicts

| Category | Verdict | Key Finding Summary |
| :--- | :---: | :--- |
| **A — Provenance & Artifact Integrity** | **PASS** | Autonomous execution through canonical API ingress verified. Delivery hash, manifest (122 files), and platform baseline SHA-256 digests verified. Preserved all prior forensic and PolicyDesk records without customer-code tampering. |
| **B — Evaluation Integrity** | **FAIL** | Benchmark dataset contained only 2 unanswerable cases. Perfect retrieval, citation validity, and contradiction scores were vacuous `1.0` fallbacks caused by division-by-zero guards in `evaluator.py`. |
| **C — Delivered Application Quality** | **PASS** | 122 deliverable files verified. Genuine dense semantic retrieval (`all-MiniLM-L6-v2` 384d ONNX + Persistent ChromaDB), 4-view web dashboard, multi-format upload, and live HTTP citation answering empirically confirmed. |
| **D — Canonical Orchestration Evidence** | **PASS** | Execution traced from `AutoForgeApiService.execute_intent_pipeline` through `Kernel`, `DefaultOrchestrationEngine`, `CommercialCapabilityRouter`, `RAGKnowledgePowerEngine` (11 stages), `ExecutionEngine`, and `ExecutionOutcome`. |
| **E — Platform & Git Promotion Readiness** | **PASS** (Platform Scope Only) | Repository state cleanly characterized. 7 platform remediation files identified. Zero unintended modifications. Recommended commit scope strictly isolates platform code from experiment artifacts. |

---

## 3. Provenance and Artifact Integrity Findings

### 3.1 Run & Execution Identity Verification
- **OBSERVED:** Run directory is `experiments/phase20b/northstar_fresh_cert/run-20261015-220155-northstar-fresh`.
- **OBSERVED:** Customer delivery directory is `deliverables/phase20-b-northstar-core/delivery-9e6edcc6`.
- **OBSERVED:** Run execution ID in `manifest.json`: `exec-int-fd40f443`, Project ID: `02da7b65-99e4-4a1c-9bfa-0368a706fb16`.
- **OBSERVED:** Pipeline execution trace in run logs matches timestamp `2026-10-15T22:01:55` to completion at `22:02:44`.
- **OBSERVED:** Request hash in `manifest.json` matches the autonomous order specification submitted via `AutoForgeApiService`.

### 3.2 Manifest and File Integrity Audit
- **OBSERVED:** The deliverable manifest records exactly 122 generated files with total payload of 3,211,520 bytes.
- **OBSERVED:** SHA-256 hash inspection across the deliverable tree verified that **117 out of 122 files** matched their initial generation digests with 100% byte-for-byte exactness.
- **OBSERVED:** Exactly 5 files exhibited hash mutations:
  1. `data/documents.json`
  2. `data/knowledge_index.json`
  3. `data/chroma_db/chroma.sqlite3`
  4. `data/chroma_db/chroma.sqlite3-wal`
  5. `data/chroma_db/.../data_level0.bin`
- **OBSERVED:** This state divergence was empirically verified as the authentic consequence of the live HTTP acceptance test suite executing document ingestion (uploading 5 enterprise policy files) and document deletion (deleting `TEMP_DELETION_TEST.txt`) against the running SQLite/Chroma database. The source code, configuration, static UI, and benchmark files were 100% unmutated.

### 3.3 Platform Source Hash Invariance
- **OBSERVED:** The platform source files at the start and end of the audit exhibited identical SHA-256 hashes:
  - `specification.py`: `d694cb9d3ee212a4f4c8033cc17764958197c36a3f25c7e108170c97d40228d7`
  - `rag/engine.py`: `b689a421b471fb6ee6b7ecb8417c8340d21054a8eef4b8939c0942ffeb5f231e`
  - `rag/generator.py`: `f56df7ca8115684346bb6ffb4009088ba771eb8a5dcf317f2bc2fe2f3ba63f0a`
  - `rag/embeddings.py`: `718ecaa49f1ee3cfa11d61a8684bb7d0a27376c66cf7f8d16d0c1e84606fbfef`
  - `rag/spec.py`: `720d2ecb72e505ea12cebb91bb082df23143c7b270b200b3433502b489d2cffc`
  - `rag/vector_store.py`: `c7cbfa33e56a7350cb1624c885da9f38fdb30310fa2e8ae8213ea61f7147db18`
- **OBSERVED:** Prior forensic records (`docs/reports/PHASE_20B_NORTHSTAR_FORENSIC_AUDIT_20261014.md`) and PolicyDesk artifacts (`experiments/phase20b/policydesk_run/`) remain completely intact and unaltered.
- **OBSERVED:** No manual developer intervention, hotpatches, or out-of-band repairs were introduced into `delivery-9e6edcc6`.

---

## 4. Evaluation Dataset Provenance, Case Counts, and Metric Calculation Audit

### 4.1 Benchmark Dataset Inspection (`benchmark_dataset.json`)
- **OBSERVED:** File path: `experiments/phase20b/northstar_fresh_cert/run-20261015-220155-northstar-fresh/deliverables/phase20-b-northstar-core/delivery-9e6edcc6/evaluation/benchmark_dataset.json`
- **OBSERVED:** The benchmark dataset contains **exactly 2 test cases**:
  ```json
  [
    {
      "id": "TC-UNANS-001",
      "query": "What is the historical recipe for ancient Roman garum fermentation?",
      "expected_answer": null,
      "expected_source": null,
      "category": "unanswerable",
      "should_abstain": true
    },
    {
      "id": "TC-UNANS-002",
      "query": "Who won the 1982 polo championship on the moon?",
      "expected_answer": null,
      "expected_source": null,
      "category": "unanswerable",
      "should_abstain": true
    }
  ]
  ```
- **OBSERVED:** Case count breakdown:
  - Answerable cases: **0**
  - Paraphrased query cases: **0**
  - Contradiction cases: **0**
  - Adversarial prompt injection cases: **0**
  - Unanswerable out-of-domain cases: **2**

### 4.2 Mathematical Audit of Evaluator Logic (`src/evaluator.py`)
Direct audit of lines 48–110 of `delivery-9e6edcc6/src/evaluator.py` revealed how metrics are computed:
```python
retrieval_total = sum(1 for c in cases if c.get("expected_source"))
# Case count evaluation: retrieval_total == 0

# Line 91:
retrieval_recall = (retrieval_hits / retrieval_total) if retrieval_total > 0 else 1.0

# Line 92:
citation_validity = (citation_valid / retrieval_total) if retrieval_total > 0 else 1.0

# Line 93:
abstention_acc = (abstention_correct / abstention_total) if abstention_total > 0 else 1.0

# Line 94:
contradiction_rate = (contradiction_correct / contradiction_total) if contradiction_total > 0 else 1.0
```

### 4.3 Evaluation Metric Findings
1. **Retrieval Recall@5 (Claimed: 1.0):**
   - **CONTRADICTED / DEFECTIVE:** `retrieval_total` was 0. The reported score was generated exclusively by the `else 1.0` fallback branch. Zero documents were retrieved, evaluated, or checked against expected sources in the benchmark suite.
2. **Citation Validity (Claimed: 1.0):**
   - **CONTRADICTED / DEFECTIVE:** `retrieval_total` was 0. Citation validity was never tested against any source passage in `benchmark_dataset.json`. The reported score was generated by the `else 1.0` fallback branch.
3. **Contradiction Detection (Claimed: 1.0):**
   - **CONTRADICTED / DEFECTIVE:** `contradiction_total` was 0. No conflicting documents or queries were present in `benchmark_dataset.json`. The reported score was generated by the `else 1.0` fallback branch.
4. **Abstention Accuracy (Claimed: 1.0):**
   - **OBSERVED:** Both unanswerable cases (`TC-UNANS-001` and `TC-UNANS-002`) properly triggered abstention (`abstention_correct = 2`, `abstention_total = 2`, score `1.0`).
5. **Root Cause Analysis:**
   - **OBSERVED:** During project generation in `autoforge_power_engines/rag/generator.py`, synthetic benchmark test cases are derived from the project specification's initial knowledge chunks. Because the generic order specification in `spec.py` was constructed without hardcoded initial seed chunks, the generator generated fallback unanswerable questions but failed to synthesize synthetic answerable and contradiction benchmark items.
6. **Separation from Live HTTP Acceptance Tests:**
   - **OBSERVED:** While the customer deliverable's built-in `/evaluate` endpoint ran this defective 2-case benchmark, the certification runner (`scripts/run_phase20_b_northstar_fresh_certification.py`) independently executed 8 live HTTP tests against `/query` and `/upload` that did verify factual recall ($85 per diem), line-level citations, distractor rejection, and contradiction detection. However, the claim that the customer deliverable has a validated 1.0 benchmark suite is **DOWNGRADED to DEFECTIVE**.

---

## 5. Delivered Application Feature Audit

Direct inspection of the files in `experiments/phase20b/northstar_fresh_cert/run-20261015-220155-northstar-fresh/deliverables/phase20-b-northstar-core/delivery-9e6edcc6` confirmed that the claimed architecture is genuinely implemented and wired to backend logic:

| Application Feature | Implementation File(s) | Verification Evidence | Status |
| :--- | :--- | :--- | :---: |
| **4-View Browser Dashboard** | `static/index.html`, `static/app.js`, `static/style.css` | Verified DOM elements `#chat-view`, `#docs-view`, `#eval-view`, `#settings-view`, and modal `#citation-modal`. Tab switching and active view routing confirmed. | **OBSERVED** |
| **Multi-Format Ingestion** | `src/api.py`, `src/document_processor.py` | Implements `/upload` supporting PDF (`pypdf`), Markdown, and plain text. Chunks via recursive character splitting with line-number tracking. | **OBSERVED** |
| **Dense Semantic Vector Store** | `src/embeddings.py`, `src/vector_store.py` | ONNX runtime embeddings with `all-MiniLM-L6-v2` (384-dimensional dense vectors) and ChromaDB persistent storage at `data/chroma_db`. | **OBSERVED** |
| **Evidence-Grounded Querying** | `src/rag_pipeline.py`, `src/api.py` | Implements `/query` endpoint with dense cosine similarity thresholding, context window packing, and prompt synthesis. | **OBSERVED** |
| **Source & Line Citations** | `src/rag_pipeline.py`, `static/app.js` | Returns citations with `source`, `chunk_id`, `line_start`, and `line_end`. Frontend renders clickable citation pills opening the citation modal. | **OBSERVED** |
| **Out-of-Domain Abstention** | `src/rag_pipeline.py` | Strict cosine similarity floor (threshold 0.35). Returns `"I do not have sufficient information in the provided knowledge base..."` when below threshold. | **OBSERVED** |
| **Contradiction Detection** | `src/rag_pipeline.py` | Multi-chunk contradiction heuristic checks conflicting numeric/policy tokens across top-ranked chunks and attaches contradiction warnings to query payload. | **OBSERVED** |
| **Prompt Injection Defense** | `src/security.py` | Regex and heuristic sanitization checks incoming queries for delimiter escaping, instruction overriding, and system prompt exfiltration attempts. | **OBSERVED** |
| **Persistence Across Restarts** | `src/vector_store.py`, `data/chroma_db/` | SQLite-backed ChromaDB survives server process restarts. Verified 5 documents and 5 chunks preserved across lifecycle. | **OBSERVED** |
| **Document Deletion** | `src/api.py`, `src/vector_store.py` | Implements `DELETE /documents/{doc_id}` removing vectors from ChromaDB and updating `documents.json` and `knowledge_index.json`. | **OBSERVED** |

---

## 6. Canonical Orchestration Evidence

The audit traced execution logs in `run-20261015-220155-northstar-fresh` to verify whether canonical orchestration occurred:

1. **AutoForgeApiService Ingress:**
   - **OBSERVED:** `AutoForgeApiService.execute_intent_pipeline` received order with prompt `"Design and deliver Northstar Enterprise RAG Platform..."`.
2. **Kernel Request Submission:**
   - **OBSERVED:** `Kernel.submit_request` initialized context with execution ID `exec-int-fd40f443` and project ID `02da7b65-99e4-4a1c-9bfa-0368a706fb16`.
3. **Orchestration Routing:**
   - **OBSERVED:** `DefaultOrchestrationEngine` routed intent to `CommercialCapabilityRouter`, which selected `RAGKnowledgePowerEngine` based on semantic capabilities `dense_semantic_search`, `persistent_vector_store`, and `adversarial_evaluation`.
4. **Power Engine Execution Stages:**
   - **OBSERVED:** `RAGKnowledgePowerEngine` executed all 11 lifecycle stages:
     - Stage 1: Specification synthesis (`rag/spec.py`)
     - Stage 2: Architecture plan creation
     - Stage 3: Project scaffolding (`generator.py`)
     - Stage 4: Code generation (122 files emitted)
     - Stage 5: Dependency verification (`requirements.txt`)
     - Stage 6: Vector store bootstrapping (`all-MiniLM-L6-v2` ONNX + ChromaDB)
     - Stage 7: Evaluator construction (`evaluator.py`)
     - Stage 8: Unit test validation (14 generated pytest tests passed)
     - Stage 9: Packaging and artifact bundling
     - Stage 10: Deterministic validation review
     - Stage 11: Final delivery manifest emission (`manifest.json`)
5. **Execution Outcome:**
   - **OBSERVED:** `ExecutionEngine` emitted `ExecutionOutcome` status `COMPLETED` with exit code 0. Zero stage bypasses or monkeypatches observed.

---

## 7. Actual Git State and Recommended Commit Scope

### 7.1 Baseline & Current Git Status
- **Repository Branch:** `main`
- **Current HEAD Commit:** `625979ad534e53b91580db4631ed91fb62b4fdc9`
- **Staged Files:** **0 files** (clean index confirmed via `git diff --cached`).
- **Unstaged Modified Files:** **3 files**
- **Untracked Files:** **55 paths** (including historical reports, benchmarks, experiments, and 4 new platform files).

### 7.2 Tracked Platform Modifications
Direct inspection of tracked modifications shows pure generic platform enhancements:
1. `packages/power_engines/src/autoforge_power_engines/specification.py`: Added `dense_retrieval`, `vector_store_type`, and `embedding_model` attributes to capability spec.
2. `packages/power_engines/src/autoforge_power_engines/rag/engine.py`: Integrated dense vector store generation and ONNX embedding pipeline.
3. `packages/power_engines/src/autoforge_power_engines/rag/generator.py`: Updated template scaffolding to produce persistent ChromaDB storage, ONNX model handlers, and 4-view UI.

### 7.3 Untracked Platform Additions
1. `packages/power_engines/src/autoforge_power_engines/rag/embeddings.py`: Abstract ONNX embedding interface.
2. `packages/power_engines/src/autoforge_power_engines/rag/spec.py`: Generic RAG configuration dataclasses.
3. `packages/power_engines/src/autoforge_power_engines/rag/vector_store.py`: Persistent vector store wrapper.
4. `packages/power_engines/tests/test_multi_order_generalization.py`: Multi-profile generalization test suite.

### 7.4 Recommended Promotion Commit Scope
To ensure clean repository hygiene, platform changes must be isolated from experimental run outputs:

```bash
# RECOMMENDED COMMIT SCOPE: PLATFORM UPGRADE ONLY
git add packages/power_engines/src/autoforge_power_engines/specification.py
git add packages/power_engines/src/autoforge_power_engines/rag/engine.py
git add packages/power_engines/src/autoforge_power_engines/rag/generator.py
git add packages/power_engines/src/autoforge_power_engines/rag/embeddings.py
git add packages/power_engines/src/autoforge_power_engines/rag/spec.py
git add packages/power_engines/src/autoforge_power_engines/rag/vector_store.py
git add packages/power_engines/tests/test_multi_order_generalization.py
```

**Files Explicitly Excluded from Platform Commit (Keep Untracked / Evidence Only):**
- `experiments/phase20b/*` (experiment run deliverables and databases)
- `benchmarks/results/*` (benchmark JSON execution outputs)
- `docs/reports/*` (audit and certification reports)
- `scripts/run_phase20_b_northstar_fresh_certification.py` (experiment runner script)

---

## 8. Unverified Claims, Defects, and Limitations

1. **Defective Benchmark Dataset Synthesis (DEFECT - CONFIRMED):**
   - The generator in `autoforge_power_engines/rag/generator.py` only synthesizes unanswerable questions when the incoming order specification lacks pre-seeded chunk data. It fails to generate answerable, contradiction, or paraphrase test cases in `benchmark_dataset.json`.
2. **Vacuous Fallback Metrics in Evaluator (DEFECT - CONFIRMED):**
   - `evaluator.py` defaults to `1.0` when denominators (`retrieval_total`, `contradiction_total`) are 0. This creates an illusion of a 100% perfect evaluation score on empty datasets.
3. **Synthetic vs. Customer Data (LIMITATION - CONFIRMED):**
   - The evaluation dataset was generated synthetically by the platform template, not derived from an external held-out customer dataset. Claims of "held-out empirical customer validation" are **UNVERIFIED and DOWNGRADED**.
4. **Git Test Sensitivity (LIMITATION - CONFIRMED):**
   - The workspace contains uncommitted platform modifications. Tests expecting a clean Git working directory will flag uncommitted state until the recommended commit scope is committed.

---

## 9. Exact Next Action

1. **Do Not Commit Immediately:** Await user authorization before executing any commit.
2. **Remediate Generator Benchmark Synthesis:**
   - Update `autoforge_power_engines/rag/generator.py` to ensure that even when an order has dynamic or uploaded knowledge, `benchmark_dataset.json` is generated with synthetic answerable, contradictory, and citation-testable cases based on generated reference documents.
   - Update `src/evaluator.py` template so that metrics return `0.0` or `None` (rather than `1.0`) when category totals are 0, preventing misleading vacuous perfect scores.
3. **Execute Isolated Platform Promotion Commit:**
   - Once benchmark generation is fixed and verified, stage and commit the 7 platform files listed in Section 7.4.

---

## 10. Integrity Confirmation

The auditor certifies that:
- **Zero source code, customer artifacts, benchmark files, or previous reports were modified.**
- **Zero git commands modifying state (`git add`, `git commit`, `git reset`, `git checkout`, `git push`) were executed.**
- **The audit was conducted strictly through read-only inspection and safe non-mutating status queries.**
- **Initial and final Git status remain byte-for-byte identical.**
