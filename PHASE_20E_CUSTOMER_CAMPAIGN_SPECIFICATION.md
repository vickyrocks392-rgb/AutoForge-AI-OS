# PHASE 20-E: CUSTOMER CAMPAIGN SPECIFICATION (REVISED)
## Three-Customer Commercial Validation Campaign

**Date:** November 19, 2026  
**Document Status:** FORMAL SPECIFICATION — REVISED AFTER ARCHITECTURAL CHALLENGE  
**Campaign Standard:** Strict Commercial Boundary & Autonomous Invariance  

---

## 1. CAMPAIGN DIVERSITY & COVERAGE MATRIX

The Phase 20-E Commercial Certification exercises three genuinely distinct customer migration profiles designed to validate distinct engineering capabilities:

| Dimension | Customer A (Python Modernization) | Customer B (JavaScript to TypeScript) | Customer C (Java In-Process Modularization) |
|---|---|---|---|
| **Customer Persona** | Apex Capital Analytics | Veloce Cloud SaaS | AeroGrid Telecom Services |
| **Domain** | Quantitative Portfolio Risk Analytics | B2B Subscription Billing Engine | Telecommunications CDR Batch Gateway |
| **Source Language** | Legacy Untyped Python (Python 3.8 style, monolithic) | Untyped CommonJS / ES5 JavaScript | Monolithic Legacy Java 8 God-Class |
| **Target Architecture** | In-Process Modular Python 3.12 Package | Strict TypeScript 5.x / 7.x Project | In-Process Modular Java (OpenJDK 27 + Maven) |
| **Scope Discipline** | **Zero unsolicited web frameworks / schemas** (NO FastAPI, NO Pydantic) | **Zero avoidable `any`**; Strict interfaces; ES modules | **Zero microservice overhead**; In-process modular decoupling; Clean interfaces |
| **Primary Interfaces** | CLI (`python -m src.cli`) and module API (`calculate_portfolio_risk`) | Module API (`calculateInvoice`) and CLI runner | Batch CLI (`processBatch`) and service API |
| **Toolchains** | CPython 3.12 AST, `py_compile`, `pytest` | Pinned Node.js / `tsc --noEmit` (TypeScript 7.0.2) | OpenJDK 27 (`javac`, `java`), Maven wrapper |
| **Equivalence Standard** | Exact monetary decimals, $\epsilon \le 10^{-5}$ on statistical floats | Exact schema match, exact decimal currency matching | Exact record-for-record CDR output parity |

---

## 2. CUSTOMER A: PYTHON STRUCTURAL MODERNIZATION

### 2.1 Customer Profile & Technical Context
- **Organization:** "Apex Capital Analytics"
- **Project Name:** `apex_portfolio_modernizer`
- **Migration ID:** `mig-apex-analytics-2026`
- **Original Codebase:**
  A 450+ line monolithic Python script (`portfolio_engine.py`) executing portfolio risk analysis, Value-at-Risk (VaR) calculations, and rebalancing recommendations. It relies on raw dictionary mutations, lacks type annotations, uses legacy exception handling, and mixes math logic with CLI argument parsing.

### 2.2 Original Application Behavior & Public Contracts
- **Module Interface:** `portfolio_engine.calculate_portfolio_risk(positions, market_data, confidence_level=0.95)` returning a dictionary with `total_value`, `var_amount`, and `rebalance_actions`.
- **CLI Interface:** `python -m src.cli --input positions.json --market market.json --confidence 0.95 --output report.json`
- **Output Contracts:** JSON report with exact decimal monetary totals (`total_value`, `fees`) and statistical floats (`var_95`, `portfolio_variance`).

### 2.3 Target Structural Modernization (Zero Scope Creep)
1. **Modular Packaging:** Decompose monolith into:
   - `src/domain/models.py`: Strongly typed data structures using standard library `dataclasses` (NO Pydantic).
   - `src/services/analytics.py`: Pure mathematical risk and VaR calculations.
   - `src/services/portfolio.py`: Position valuation and rebalancing logic.
   - `src/cli.py`: Preserved CLI entrypoint with identical argument parsing.
   - `src/__init__.py`: Backwards-compatible module export of `calculate_portfolio_risk`.
2. **Type Annotations:** PEP 484 type hints across 100% of functions (`from __future__ import annotations`, `typing`).
3. **Syntax Upgrade:** Modern Python 3.12 idioms (pattern matching where appropriate, union syntax `X | Y`).
4. **Configuration:** Modern `pyproject.toml` using `setuptools` build backend.
5. **Test Strategy:** Migrated test vectors into a standard `pytest` suite in `tests/`.

### 2.4 Data-Type Equivalence Criteria
- `total_value`, `cash_balance`, `fee_deductions`: **Exact decimal parity** (zero float rounding drift).
- `portfolio_variance`, `var_95`: Statistical floats matching baseline within $\epsilon \le 10^{-5}$.
- `rebalance_actions`: Exact sequence of asset tickers, actions (`BUY`/`SELL`), and integer share quantities.

---

## 3. CUSTOMER B: JAVASCRIPT TO TYPESCRIPT MIGRATION

### 3.1 Customer Profile & Technical Context
- **Organization:** "Veloce Cloud SaaS"
- **Project Name:** `veloce_billing_migration`
- **Migration ID:** `mig-veloce-billing-2026`
- **Original Codebase:**
  A CommonJS/ES5 JavaScript billing engine (`invoice_calculator.js`, `tax_engine.js`, `billing_service.js`, `index.js`). The codebase suffers from implicit `any` assumptions, untyped object literals, dynamic property injection, and string-keyed tax lookups.

### 3.2 Target Structural Modernization
1. **Configuration:** Generate strict `tsconfig.json`:
   ```json
   {
     "compilerOptions": {
       "target": "ES2022",
       "module": "NodeNext",
       "moduleResolution": "NodeNext",
       "strict": true,
       "noImplicitAny": true,
       "strictNullChecks": true,
       "esModuleInterop": true,
       "outDir": "./dist"
     }
   }
   ```
2. **Type Definitions:** Synthesize strongly typed TypeScript interfaces (`InvoiceItem`, `TaxRule`, `BillingAccount`, `InvoiceResult`).
3. **Source Conversion:** Migrate `.js` to `.ts` with modern ES module syntax (`import`/`export`). Eliminate avoidable `any` casts.
4. **Build & Test Setup:** `package.json` with reproducible `npm test` script and committed lockfile.

### 3.3 Data-Type Equivalence Criteria
- `subtotal`, `tax_amount`, `grand_total`: **Exact integer cents / exact decimal match**.
- `line_items`: Exact sequence matching baseline item IDs, unit prices, and quantities.
- `tax_breakdown`: Exact key-value mapping of jurisdiction tax codes to amounts.
- Typecheck: `tsc --noEmit` exits with 0 errors.

---

## 4. CUSTOMER C: JAVA IN-PROCESS MODULAR REFACTORING

### 4.1 Customer Profile & Technical Context
- **Organization:** "AeroGrid Telecom Services"
- **Project Name:** `aerogrid_cdr_gateway`
- **Migration ID:** `mig-aerogrid-gateway-2026`
- **Original Codebase:**
  A 500+ line monolithic Java 8 god-class (`CallDetailRecordProcessor.java`). It combines file parsing, tariff rating logic, customer balance mutation, and console logging. Static mutable maps maintain carrier rate tables, preventing unit testing and causing concurrency hazards.

### 4.2 In-Process Modularization (Zero Microservice Overhead)
1. **Package Boundaries:** Establish in-process modular package boundaries:
   - `com.aerogrid.cdr.domain`: Immutable record-style entities (`CallDetailRecord`, `RatingPlan`, `BillingLedger`).
   - `com.aerogrid.cdr.service`: Core business logic (`RatingService`, `LedgerService`).
   - `com.aerogrid.cdr.parser`: Streaming file parser (`CDRParser`).
   - `com.aerogrid.cdr.app`: In-process entrypoint orchestrating batch processing.
2. **Interface Extraction:** Decouple components via clean interfaces:
   - `IRatingService`: Rating calculation contract.
   - `ICDRParser`: Streaming record parser contract.
   - `IAccountLedger`: Balance management contract.
3. **Dependency Inversion:** Remove public static mutable state; pass dependencies explicitly into service constructors.
4. **Build Configuration:** Standard Maven `pom.xml` configured for OpenJDK 17/27:
   - Zero heavyweight web framework dependencies (NO Spring Boot, NO Netty).
   - Standard JUnit 5 for testing.
5. **Packaging:** Single standalone executable JAR built via Maven Shade/Assembly plugin.

### 4.3 Data-Type Equivalence Criteria
- **CDR Output Records:** Batch execution of 100 sample CDRs must produce exact record-for-record parity matching baseline golden master:
  - Account ID, Call ID: Exact string match.
  - Call Duration: Exact integer seconds.
  - Calculated Tariff Charges: Exact `BigDecimal` currency match to 4 decimal places.
  - Plan Code, Zone Code: Exact enum/string equality.
- Compilation: OpenJDK 27 (`javac`) compiles with 0 warnings/errors.
