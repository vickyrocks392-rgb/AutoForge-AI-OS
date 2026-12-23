# PHASE 20-E: COMMERCIAL REQUIREMENTS SPECIFICATION (REVISED)
## Code Migration & Refactoring Power Engine

**Date:** November 19, 2026  
**Document Status:** FORMAL SPECIFICATION — REVISED AFTER ARCHITECTURAL CHALLENGE  
**Classification:** Canonical Commercial Engine Specification  

---

## 1. TARGET CUSTOMERS & COMMERCIAL PERSONAS

AutoForge AI-OS Phase 20-E serves three commercial customer tiers:

### 1.1 Enterprise Legacy Systems Owners
Organizations with established business logic residing in aging codebases (e.g., monolithic Python applications, Java enterprise systems) requiring architectural modernization without introducing behavioral drift, downtime, or customer-facing regressions.

### 1.2 Modern Full-Stack Development Teams
Software engineering organizations with large JavaScript repositories requiring automated, type-safe migration to modern TypeScript (with strict types, modern ES modules, and zero runtime breakage) to scale developer velocity.

### 1.3 Regulated & High-Assurance Engineering Teams
Financial, healthcare, and infrastructure customers with strict audit, compliance, and provenance requirements where code modifications must be deterministically verified, changes must have clear cryptographic lineage, and high-risk operations require explicit human approval.

---

## 2. SEPARATING BEHAVIOR PRESERVATION FROM NEW PRODUCT DEVELOPMENT

> [!CRITICAL]
> **Cardinal Commercial Invariant:** A code migration and refactoring project MUST preserve existing externally observable behavior and existing public interfaces. It is NOT a license to invent new product functionality, introduce unrequested frameworks, or alter public API signatures unless explicitly authorized by the customer contract.

### 2.1 Unsolicited Framework & API Prohibitions
1. **No Unrequested Web Frameworks:** If an application is a command-line tool, batch job, or library, the engine must NOT inject HTTP services (e.g., FastAPI, Express, Spring Boot) unless explicitly requested in `CustomerMigrationSpecification.deployment_requirements`.
2. **No Unrequested Third-Party Schema Libraries:** Refactoring must utilize language-standard representations (e.g., standard library `dataclasses` or typed dictionaries in Python) rather than forcing third-party dependencies (such as Pydantic) unless explicitly specified.
3. **No Unsolicited Microservice Decomposition:** Multi-component enterprise applications must be modularized **in-process** using clean package and interface boundaries, rather than being fractured into distributed microservices with network and deployment overhead.
4. **Public Contract Invariance:** Public function signatures, CLI flags, exit codes, stdin/stdout behaviors, file formats, and class APIs must remain backwards-compatible.

---

## 3. SUPPORTED MIGRATION CATEGORIES

The engine explicitly categorizes transformations and enforces different validation guarantees for each:

| Category | Definition | Behavioral Guarantee | Verification Mechanism |
|----------|------------|----------------------|------------------------|
| **1. Syntax Transformation** | Modernizing language syntax (e.g., modern Python 3.12 syntax, JS ES5/CJS to ES2022/TS). | **Strict Equivalence** | AST equivalence, deterministic parsing, byte/structural checks. |
| **2. Structural Refactoring** | In-process modularization, class/interface extraction, decoupling coupled components. | **Strict Equivalence** | Public contract tests, unit & regression test suites. |
| **3. Dependency Migration** | Updating outdated dependencies, libraries, or package managers. | **Strict Equivalence** | Clean-room offline dependency installation, integration testing. |
| **4. Framework Migration** | Transitioning between compatible frameworks (only when explicitly requested). | **Strict Equivalence** | HTTP contract tests, route testing, request/response validation. |
| **5. Runtime Migration** | Upgrading runtime environment (e.g., Node.js legacy to Node.js v26+, Python 3.8 to 3.12+, Java 8/11 to OpenJDK 17/27). | **Strict Equivalence** | Real host execution, clean-room container/subprocess startup. |
| **6. Architectural Modernization** | Decoupling domain logic from persistence; in-process interface segregation. | **Strict Equivalence** | Architecture rule validation, contract regression suites. |
| **7. Customer-Authorized Changes** | Explicitly requested functional changes or bug fixes. | **Authorized Difference** | Differential test vectors against specified customer delta. |

---

## 4. DATA-TYPE-SPECIFIC BEHAVIORAL EQUIVALENCE POLICIES

The engine rejects arbitrary, single-number global tolerances. Behavioral preservation is evaluated under strict data-type-specific policies:

1. **Identifiers (IDs, Keys, Hashes, UUIDs):**
   - Policy: **Exact Match**. Case-sensitive string or byte equality.
2. **Monetary & Financial Values:**
   - Policy: **Exact Decimal Match**. Must be represented as exact decimals (Python `Decimal`, Java `BigDecimal`, or integer cents). Floating-point drift or rounding discrepancies are strictly forbidden.
3. **Statuses, Enums, and Flags:**
   - Policy: **Exact Equality**. State names, HTTP statuses, exit codes, and enum literals must match identically.
4. **Data Schemas & Field Presence:**
   - Policy: **Exact Structural Match**. All expected fields, keys, and types must be present; no unrequested field pruning or additions.
5. **Strings & Prose Text:**
   - Policy: **Exact Equality**. Byte/character equality required. Whitespace normalization (e.g. line-ending normalization `\r\n` $\to$ `\n`) is permitted only when explicitly enabled by policy.
6. **Scientific & Statistical Floating-Point Values:**
   - Policy: **Field-Specific Bound ($\epsilon$)**. Where mathematical approximations are inherently floating-point (e.g., parametric portfolio volatility variance), an explicit tolerance bound (default $\epsilon \le 10^{-5}$) must be declared per field in the contract.
7. **Timestamps & Dates:**
   - Policy: **Normalized UTC ISO-8601 Match**. Exact millisecond or second precision matching baseline timezone rules.
8. **Collections & Sequences:**
   - Policy: **Defined Semantics**. Ordered sequences (lists, arrays) require identical element sequence. Unordered collections (sets, hash maps) require multiset equality with duplicate preservation.
9. **Non-Deterministic Behavior Handling:**
   - Policy: **Explicit Isolation & Mocking**. Runtimes involving PRNG seeds, random UUIDs, or current wall-clock time must be isolated or seeded during verification to enable deterministic golden-master validation.
10. **Missing Baseline / Unexecutable Code:**
    - Policy: **Fail-Closed (`UNKNOWN_BASELINE`)**. If an original codebase lacks tests or cannot be executed to record ground-truth vectors, the behavior is explicitly marked `UNKNOWN_BASELINE`. Missing baseline evidence is NEVER silently treated as preserved behavior. It requires explicit customer sign-off.

---

## 5. HARDENED TOOLCHAIN & DEPENDENCY EXECUTION CONTROLS

To prevent supply-chain vulnerabilities, non-deterministic network downloads, and environment drift:

1. **Pinned Toolchain Versions:**
   - Python: CPython 3.12 (`.venv/bin/python`).
   - Node.js & TypeScript: Node.js v26.9.0; TypeScript 7.0.2 pinned locally or preinstalled in host node_modules. **Dynamic `npx --yes` network fetching during customer execution is strictly prohibited.**
   - Java: OpenJDK 17/21/27 discovered dynamically via standard platform discovery (`JAVA_HOME`, `/opt/homebrew/opt/openjdk*`, `/Library/Java/JavaVirtualMachines/`).
2. **Reproducible Dependency Installation:**
   - Python: Dependencies installed from local/offline caches or pinned lockfiles (`requirements.txt`, `poetry.lock`).
   - Node/TypeScript: `npm ci --prefer-offline` using committed `package-lock.json`.
   - Java: Maven wrapper (`mvnw`) using pre-populated local repository cache (`~/.m2/repository`).
3. **Air-Gapped & Offline Verification Boundary:**
   - Transformation, compilation, and test execution stages must run offline without outbound network access.
4. **Vulnerability & License Governance:**
   - Dependencies introduced during migration are scanned for known high/critical CVEs.
   - Licenses must be verified as commercially permissive (MIT, Apache-2.0, BSD-2/3-Clause, ISC).

---

## 6. REQUIRED INPUTS & OUTPUTS

### 6.1 Required Customer Inputs
- `migration_id`: Unique identifier (e.g., `mig-customer-alpha`).
- `project_name`: Human-readable customer project name.
- `migration_objective`: Explicit description of transformation goal.
- `source_path` or `source_archive`: Path to customer codebase.
- `source_languages` and `target_language`: Concrete language pair.
- `migration_type`: Category from Section 3.
- `risk_tolerance`, `approval_policy`, `verification_policy`.

### 6.2 Required Customer Outputs (Standalone Deliverable Package)
The customer must receive a standalone release archive (`dist/{project_name}.tar.gz`) containing:
1. `src/`: Transformed, refactored application code.
2. `tests/`: Migrated baseline tests + synthesized regression tests.
3. Build configuration: `pyproject.toml`, `package.json` + `tsconfig.json`, or `pom.xml`.
4. Launchers & environment: `manage.sh`, `.env.example`.
5. `reports/COMPLETENESS_MANIFEST.json`: 100% accounting of all source files.
6. `reports/MIGRATION_REPORT.md`: Comprehensive engineering report.
7. `reports/VERIFICATION_REPORT.md`: Deterministic equivalence and test results.
8. `artifacts/manifest.json`: Cryptographic SHA-256 checksums of every file.
9. `README.md` and `DELIVERY_REPORT.md`: Clean-room setup and runbook.
