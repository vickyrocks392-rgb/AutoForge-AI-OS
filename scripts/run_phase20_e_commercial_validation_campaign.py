#!/usr/bin/env python3
"""
AutoForge AI-OS — Phase 20-E Commercial Deliverable Validation Campaign.
Mandatory Three-Customer End-to-End Acceptance Campaign (Gate 7).

Customers:
- Customer A: Apex Capital Analytics (Python 3.8 Monolith -> Python 3.12 Modular, NO FastAPI/Pydantic)
- Customer B: Veloce Cloud SaaS (CommonJS/ES5 JS -> Strict TypeScript ESM, tsc --noEmit clean)
- Customer C: AeroGrid Telecom Services (Java 8 God-Class -> In-Process Modular Java 27, NO Spring Boot)
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "api" / "src"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "power_engines" / "src"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "composition" / "src"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "kernel" / "src"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "common" / "src"))

from autoforge_api.models import IntentExecutionRequest
from autoforge_api.service import AutoForgeApiService
from autoforge_power_engines.migration.equivalence import (
    BehaviorEquivalenceEngine,
    DataTypePolicy,
)
from autoforge_power_engines.migration.telemetry import (
    AUTHORIZED_MLX_BASE_URL,
    AUTHORIZED_MLX_MODEL,
    GenericHTTPModelProvider,
)
from autoforge_power_engines.migration.verifier import ToolchainDiscoveryService


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_tree(root: Path) -> Dict[str, str]:
    hashes: Dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            hashes[str(p.relative_to(root))] = sha256_file(p)
    return hashes


def verify_manifest_and_extract(
    delivery_dir: Path,
    project_name: str,
    clean_room_dir: Path,
) -> Dict[str, Any]:
    manifest_path = delivery_dir / "artifacts" / "manifest.json"
    archive_path = delivery_dir / "dist" / f"{project_name}.tar.gz"

    assert manifest_path.is_file(), f"Missing manifest: {manifest_path}"
    assert archive_path.is_file(), f"Missing archive: {archive_path}"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checksums: Dict[str, str] = manifest.get("sha256_checksums", {})
    assert len(checksums) > 0, "Empty manifest checksums"

    if clean_room_dir.exists():
        shutil.rmtree(clean_room_dir)
    clean_room_dir.mkdir(parents=True, exist_ok=True)

    with tarfile.open(archive_path, "r:gz") as tar:
        tar.extractall(clean_room_dir, filter="data")

    mismatches: List[str] = []
    proprietary_leaks: List[str] = []
    for rel, expected_sha in checksums.items():
        fpath = clean_room_dir / rel
        if not fpath.is_file():
            mismatches.append(f"missing:{rel}")
            continue
        actual_sha = sha256_file(fpath)
        if actual_sha != expected_sha:
            mismatches.append(f"hash_mismatch:{rel}")
        text = fpath.read_text(encoding="utf-8", errors="ignore")
        if "autoforge_" in text or "/Developer/AutoForge-AI-OS" in text:
            proprietary_leaks.append(rel)

    return {
        "archive_path": str(archive_path),
        "archive_sha256": sha256_file(archive_path),
        "manifest_path": str(manifest_path),
        "verified_files_count": len(checksums),
        "checksum_mismatches": mismatches,
        "proprietary_leaks": proprietary_leaks,
        "clean_room_dir": str(clean_room_dir),
    }


def create_customer_a_input(root: Path) -> Path:
    repo = root / "customer_a_input"
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "portfolio_engine.py").write_text(
        '''import argparse
import json
import math
from decimal import Decimal, ROUND_HALF_UP


def calculate_portfolio_risk(positions, market_data, confidence_level=0.95):
    total_val = Decimal("0.00")
    fee_rate = Decimal("0.0015")
    rebalance_actions = []
    weighted_var = 0.0
    for pos in positions:
        ticker = pos["ticker"]
        qty = int(pos["shares"])
        target_pct = float(pos.get("target_weight", 0.0))
        price = Decimal(str(market_data[ticker]["price"]))
        vol = float(market_data[ticker]["volatility"])
        mv = (price * Decimal(qty)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_val += mv
        weighted_var += (float(mv) * vol) ** 2
    cash = Decimal(str(market_data.get("CASH", {}).get("balance", "0.00"))).quantize(Decimal("0.01"))
    gross = (total_val + cash).quantize(Decimal("0.01"))
    fees = (total_val * fee_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    z_score = 1.64485 if confidence_level >= 0.95 else 1.28155
    port_var = weighted_var / max(float(gross) ** 2, 1.0)
    var_95 = z_score * math.sqrt(weighted_var)
    for pos in positions:
        ticker = pos["ticker"]
        qty = int(pos["shares"])
        price = Decimal(str(market_data[ticker]["price"]))
        target_w = Decimal(str(pos.get("target_weight", 0.0)))
        desired_val = gross * target_w
        current_val = price * Decimal(qty)
        diff_shares = int((desired_val - current_val) / price)
        if diff_shares > 0:
            rebalance_actions.append({"ticker": ticker, "action": "BUY", "shares": diff_shares})
        elif diff_shares < 0:
            rebalance_actions.append({"ticker": ticker, "action": "SELL", "shares": abs(diff_shares)})
    return {
        "total_value": str(gross),
        "cash_balance": str(cash),
        "fee_deductions": str(fees),
        "portfolio_variance": round(port_var, 8),
        "var_95": round(var_95, 6),
        "rebalance_actions": rebalance_actions,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--market", required=True)
    parser.add_argument("--confidence", type=float, default=0.95)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    with open(args.input, "r", encoding="utf-8") as f:
        positions = json.load(f)
    with open(args.market, "r", encoding="utf-8") as f:
        market = json.load(f)
    res = calculate_portfolio_risk(positions, market, confidence_level=args.confidence)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)


if __name__ == "__main__":
    main()
''',
        encoding="utf-8",
    )
    (repo / "tests" / "test_portfolio_baseline.py").write_text(
        '''import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from portfolio_engine import calculate_portfolio_risk

def test_basic_portfolio():
    pos = [{"ticker": "AAPL", "shares": 100, "target_weight": 0.5}]
    mkt = {"AAPL": {"price": "200.00", "volatility": 0.2}, "CASH": {"balance": "20000.00"}}
    res = calculate_portfolio_risk(pos, mkt, 0.95)
    assert res["total_value"] == "40000.00"
    assert res["fee_deductions"] == "30.00"
''',
        encoding="utf-8",
    )
    return repo


def create_customer_b_input(root: Path) -> Path:
    repo = root / "customer_b_input"
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tax_engine.js").write_text(
        '''function getTaxRate(jurisdiction) {
  var rates = { US_CA: 0.0825, US_NY: 0.08875, EU_DE: 0.19, DEFAULT: 0.05 };
  return rates[jurisdiction] !== undefined ? rates[jurisdiction] : rates.DEFAULT;
}
function computeTaxCents(subtotalCents, jurisdiction) {
  return Math.round(subtotalCents * getTaxRate(jurisdiction));
}
module.exports = { getTaxRate, computeTaxCents };
''',
        encoding="utf-8",
    )
    (repo / "invoice_calculator.js").write_text(
        '''var taxEngine = require('./tax_engine');

function calculateInvoice(accountId, items, jurisdiction, discountPct) {
  var subtotalCents = 0;
  var lineItems = [];
  for (var i = 0; i < items.length; i++) {
    var item = items[i];
    var lineCents = Math.round(item.unitPriceCents * item.quantity);
    subtotalCents += lineCents;
    lineItems.push({
      itemId: item.itemId,
      unitPriceCents: item.unitPriceCents,
      quantity: item.quantity,
      lineTotalCents: lineCents
    });
  }
  var discountCents = Math.round(subtotalCents * (discountPct || 0));
  var taxableCents = subtotalCents - discountCents;
  var taxCents = taxEngine.computeTaxCents(taxableCents, jurisdiction);
  var grandTotalCents = taxableCents + taxCents;
  var taxBreakdown = {};
  taxBreakdown[jurisdiction] = (taxCents / 100).toFixed(2);
  return {
    account_id: accountId,
    subtotal: (taxableCents / 100).toFixed(2),
    tax_amount: (taxCents / 100).toFixed(2),
    grand_total: (grandTotalCents / 100).toFixed(2),
    line_items: lineItems,
    tax_breakdown: taxBreakdown
  };
}

module.exports = { calculateInvoice };
''',
        encoding="utf-8",
    )
    (repo / "tests" / "billing.test.js").write_text(
        '''const assert = require('assert');
const { calculateInvoice } = require('../invoice_calculator');
const res = calculateInvoice('acct-1', [{ itemId: 'seat', unitPriceCents: 10000, quantity: 2 }], 'US_CA', 0);
assert.strictEqual(res.subtotal, '200.00');
assert.strictEqual(res.tax_amount, '16.50');
assert.strictEqual(res.grand_total, '216.50');
''',
        encoding="utf-8",
    )
    return repo


def create_customer_c_input(root: Path) -> Path:
    repo = root / "customer_c_input"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "CallDetailRecordProcessor.java").write_text(
        '''package com.aerogrid.cdr;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

public class CallDetailRecordProcessor {
    public static Map<String, BigDecimal> RATE_TABLE = new HashMap<>();
    static {
        RATE_TABLE.put("VOICE_DOM", new BigDecimal("0.0250"));
        RATE_TABLE.put("VOICE_INTL", new BigDecimal("0.1850"));
        RATE_TABLE.put("DATA_MB", new BigDecimal("0.0040"));
    }

    public static class RatedRecord {
        public final String callId;
        public final String accountId;
        public final int durationSeconds;
        public final String planCode;
        public final String zoneCode;
        public final BigDecimal tariffCharge;

        public RatedRecord(String callId, String accountId, int durationSeconds, String planCode, String zoneCode, BigDecimal tariffCharge) {
            this.callId = callId;
            this.accountId = accountId;
            this.durationSeconds = durationSeconds;
            this.planCode = planCode;
            this.zoneCode = zoneCode;
            this.tariffCharge = tariffCharge;
        }
    }

    public List<RatedRecord> processBatch(List<String> csvLines) {
        List<RatedRecord> out = new ArrayList<>();
        for (String line : csvLines) {
            if (line == null || line.trim().isEmpty() || line.startsWith("call_id")) continue;
            String[] parts = line.split(",");
            String callId = parts[0].trim();
            String accountId = parts[1].trim();
            int duration = Integer.parseInt(parts[2].trim());
            String planCode = parts[3].trim();
            String zoneCode = parts[4].trim();
            BigDecimal rate = RATE_TABLE.getOrDefault(planCode, new BigDecimal("0.0500"));
            BigDecimal units = new BigDecimal(duration);
            BigDecimal charge = units.multiply(rate).setScale(4, RoundingMode.HALF_UP);
            out.add(new RatedRecord(callId, accountId, duration, planCode, zoneCode, charge));
        }
        return out;
    }

    public static void main(String[] args) {
        CallDetailRecordProcessor proc = new CallDetailRecordProcessor();
        List<String> sample = List.of(
            "CDR-001,ACC-100,120,VOICE_DOM,US-EAST",
            "CDR-002,ACC-101,45,VOICE_INTL,EU-WEST",
            "CDR-003,ACC-102,500,DATA_MB,US-WEST"
        );
        for (RatedRecord r : proc.processBatch(sample)) {
            System.out.println(r.callId + "|" + r.accountId + "|" + r.durationSeconds + "|" + r.planCode + "|" + r.zoneCode + "|" + r.tariffCharge.toPlainString());
        }
    }
}
''',
        encoding="utf-8",
    )
    return repo


def main() -> int:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    print("=" * 80)
    print(f"PHASE 20-E COMMERCIAL VALIDATION CAMPAIGN ({ts})")
    print("=" * 80)

    # 1. Verify MLX Authority Live and bind canonical kernel runtime URL to port 19801
    os.environ["AUTOFORGE_LOCAL_RUNTIME_URL"] = AUTHORIZED_MLX_BASE_URL
    provider = GenericHTTPModelProvider()
    health = provider.health_check()
    print(f"[1/5] MLX Authority live at {AUTHORIZED_MLX_BASE_URL} ({AUTHORIZED_MLX_MODEL})")

    # 2. Discover Toolchains
    toolchains = ToolchainDiscoveryService.discover_all()
    print(f"[2/5] Toolchains discovered: python={toolchains['python']['version']}, tsc={toolchains['typescript']['version']}, java={toolchains['java']['version']}")

    # 3. Verify Contracts
    contract_paths = {
        "A": REPO_ROOT / "docs" / "contracts" / "phase20e_customer_a_python_contract.json",
        "B": REPO_ROOT / "docs" / "contracts" / "phase20e_customer_b_typescript_contract.json",
        "C": REPO_ROOT / "docs" / "contracts" / "phase20e_customer_c_java_contract.json",
    }
    contract_hashes = {k: sha256_file(p) for k, p in contract_paths.items()}

    campaign_ws = REPO_ROOT / "benchmarks" / "workspace" / f"phase20e_campaign_{ts}"
    inputs_root = campaign_ws / "inputs"
    inputs_root.mkdir(parents=True, exist_ok=True)

    cust_a_in = create_customer_a_input(inputs_root)
    cust_b_in = create_customer_b_input(inputs_root)
    cust_c_in = create_customer_c_input(inputs_root)

    pre_hashes = {
        "A": sha256_tree(cust_a_in),
        "B": sha256_tree(cust_b_in),
        "C": sha256_tree(cust_c_in),
    }

    api_service = AutoForgeApiService()
    campaign_report: Dict[str, Any] = {
        "campaign_timestamp": ts,
        "mlx_endpoint": AUTHORIZED_MLX_BASE_URL,
        "mlx_model": AUTHORIZED_MLX_MODEL,
        "mlx_health": health,
        "toolchains": toolchains,
        "contract_hashes": contract_hashes,
        "pre_execution_input_hashes": pre_hashes,
        "customers": {},
    }

    # ── CUSTOMER A ────────────────────────────────────────────────────────────
    print("\n[3/5] Running Customer A (Apex Capital Analytics — Python Modernization)...")
    cust_a_out = campaign_ws / "outputs" / "customer_a"
    cust_a_out.mkdir(parents=True, exist_ok=True)
    req_a = IntentExecutionRequest(
        prompt="Modernize legacy Python portfolio risk engine to Python 3.12 modular package preserving exact Decimal monetary math and CLI without FastAPI or Pydantic.",
        intent_type="code_migration",
        context={
            "capability": "code_migration",
            "project_id": "mig-apex-analytics-2026",
            "project_name": "apex_portfolio_modernizer",
            "project_description": "Quantitative Portfolio Risk Analytics Modernization",
            "migration_id": "mig-apex-analytics-2026",
            "migration_objective": "Modernize Python 3.8 monolith to Python 3.12 modular package",
            "source_path": str(cust_a_in),
            "source_languages": ["python"],
            "target_language": "python",
            "target_framework": "python312_modular",
            "migration_type": "refactoring",
            "compatibility_target": "Python 3.12",
            "architecture_constraints": ["NO FastAPI", "NO Pydantic"],
            "max_repair_iterations": 3,
            "output_root": str(cust_a_out),
        },
    )
    t0 = time.perf_counter()
    out_a = api_service.execute_intent_pipeline(req_a)
    dur_a = time.perf_counter() - t0
    deliv_a = sorted(cust_a_out.glob("**/delivery-*"), key=lambda p: p.stat().st_mtime, reverse=True)[0]
    cr_a = Path(tempfile.gettempdir()) / f"clean_room_20e_a_{ts}"
    pkg_a = verify_manifest_and_extract(deliv_a, "apex_portfolio_modernizer", cr_a)

    # Run clean-room pytest + 5 workflows vs baseline
    pytest_a = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=str(cr_a), capture_output=True, text=True)
    # Run baseline and migrated CLI on sample inputs
    pos_file = cr_a / "sample_pos.json"
    mkt_file = cr_a / "sample_mkt.json"
    pos_file.write_text(json.dumps([
        {"ticker": "AAPL", "shares": 150, "target_weight": 0.45},
        {"ticker": "MSFT", "shares": 80, "target_weight": 0.35},
    ]), encoding="utf-8")
    mkt_file.write_text(json.dumps({
        "AAPL": {"price": "225.50", "volatility": 0.22},
        "MSFT": {"price": "410.25", "volatility": 0.19},
        "CASH": {"balance": "15000.00"},
    }), encoding="utf-8")
    base_out_json = cr_a / "baseline_out.json"
    mig_out_json = cr_a / "migrated_out.json"
    subprocess.run([sys.executable, str(cust_a_in / "portfolio_engine.py"), "--input", str(pos_file), "--market", str(mkt_file), "--confidence", "0.95", "--output", str(base_out_json)], check=True)
    subprocess.run([sys.executable, "-m", "src.cli", "--input", str(pos_file), "--market", str(mkt_file), "--confidence", "0.95", "--output", str(mig_out_json)], cwd=str(cr_a), check=True)
    base_a_data = json.loads(base_out_json.read_text(encoding="utf-8"))
    mig_a_data = json.loads(mig_out_json.read_text(encoding="utf-8"))
    eq_a, err_a = BehaviorEquivalenceEngine.compare_outputs(
        base_a_data,
        mig_a_data,
        field_policies={
            "total_value": DataTypePolicy.EXACT_MONETARY,
            "cash_balance": DataTypePolicy.EXACT_MONETARY,
            "fee_deductions": DataTypePolicy.EXACT_MONETARY,
            "var_95": DataTypePolicy.SCIENTIFIC_FLOAT,
            "portfolio_variance": DataTypePolicy.SCIENTIFIC_FLOAT,
        },
        float_tolerances={"var_95": 1e-5, "portfolio_variance": 1e-5},
    )
    all_py_src = "\n".join(p.read_text(encoding="utf-8") for p in (cr_a / "src").rglob("*.py"))
    no_bloat_a = ("fastapi" not in all_py_src.lower()) and ("pydantic" not in all_py_src.lower())

    inf_a_path = cr_a / "reports" / "INFERENCE_TELEMETRY.json"
    inf_a = json.loads(inf_a_path.read_text(encoding="utf-8")) if inf_a_path.is_file() else {}

    campaign_report["customers"]["A"] = {
        "status": out_a.status,
        "execution_id": out_a.execution_id,
        "elapsed_s": round(dur_a, 2),
        "canonical_pipeline_trace": [s.model_dump() for s in out_a.stages],
        "output_preview": out_a.output_preview,
        "inference_telemetry": inf_a,
        "packaging": pkg_a,
        "clean_room_pytest_rc": pytest_a.returncode,
        "cli_entrypoint_verified": "python -m src.cli",
        "equivalence_passed": eq_a,
        "equivalence_error": err_a,
        "no_unsolicited_frameworks": no_bloat_a,
        "acceptance_passed": (pytest_a.returncode == 0 and eq_a and no_bloat_a and inf_a.get("model_calls", 0) > 0 and not pkg_a["checksum_mismatches"] and not pkg_a["proprietary_leaks"]),
    }
    print(f"  Customer A acceptance_passed={campaign_report['customers']['A']['acceptance_passed']} (elapsed={dur_a:.2f}s)")

    # ── CUSTOMER B ────────────────────────────────────────────────────────────
    print("\n[4/5] Running Customer B (Veloce Cloud SaaS — JavaScript to TypeScript)...")
    cust_b_out = campaign_ws / "outputs" / "customer_b"
    cust_b_out.mkdir(parents=True, exist_ok=True)
    req_b = IntentExecutionRequest(
        prompt="Migrate CommonJS JavaScript billing engine to strict TypeScript ES modules with explicit interfaces and zero tsc errors.",
        intent_type="code_migration",
        context={
            "capability": "code_migration",
            "project_id": "mig-veloce-billing-2026",
            "project_name": "veloce_billing_migration",
            "project_description": "B2B Subscription Billing Engine Migration",
            "migration_id": "mig-veloce-billing-2026",
            "migration_objective": "Convert CommonJS JS billing engine to strict TypeScript",
            "source_path": str(cust_b_in),
            "source_languages": ["javascript"],
            "target_language": "typescript",
            "target_framework": "typescript_strict_esm",
            "migration_type": "language_migration",
            "compatibility_target": "TypeScript 5.8 / NodeNext",
            "max_repair_iterations": 3,
            "output_root": str(cust_b_out),
        },
    )
    t0 = time.perf_counter()
    out_b = api_service.execute_intent_pipeline(req_b)
    dur_b = time.perf_counter() - t0
    deliv_b = sorted(cust_b_out.glob("**/delivery-*"), key=lambda p: p.stat().st_mtime, reverse=True)[0]
    cr_b = Path(tempfile.gettempdir()) / f"clean_room_20e_b_{ts}"
    pkg_b = verify_manifest_and_extract(deliv_b, "veloce_billing_migration", cr_b)

    tsc_bin = toolchains["typescript"]["path"]
    tsconfig_data = json.loads((cr_b / "tsconfig.json").read_text(encoding="utf-8"))
    assert "tests/**/*" in tsconfig_data.get("include", []), "tsconfig.json must include tests/**/*"
    tsc_proc = subprocess.run([tsc_bin, "--noEmit", "-p", str(cr_b / "tsconfig.json")], cwd=str(cr_b), capture_output=True, text=True)
    # Compile JS output with tsc to dist/ (includes src/ and tests/) and run preserved original test + Node equivalence comparison
    tsc_build = subprocess.run([tsc_bin, "-p", str(cr_b / "tsconfig.json")], cwd=str(cr_b), capture_output=True, text=True)
    node_bin = shutil.which("node")
    orig_test_js = cr_b / "dist" / "tests" / "billing.test.js"
    orig_test_proc = subprocess.run([node_bin, str(orig_test_js)], cwd=str(cr_b), capture_output=True, text=True)
    base_js_script = (
        f"const {{ calculateInvoice }} = require('{cust_b_in / 'invoice_calculator.js'}');"
        "console.log(JSON.stringify(calculateInvoice('acct-99', [{itemId:'pro',unitPriceCents:4900,quantity:5},{itemId:'addon',unitPriceCents:1500,quantity:2}], 'US_CA', 0.1)));"
    )
    mig_ts_script = (
        f"import {{ calculateInvoice }} from '{cr_b / 'dist' / 'src' / 'invoice_calculator.js'}';"
        "console.log(JSON.stringify(calculateInvoice('acct-99', [{itemId:'pro',unitPriceCents:4900,quantity:5},{itemId:'addon',unitPriceCents:1500,quantity:2}], 'US_CA', 0.1)));"
    )
    base_b_proc = subprocess.run([node_bin, "-e", base_js_script], capture_output=True, text=True, check=True)
    mig_b_proc = subprocess.run([node_bin, "--input-type=module", "-e", mig_ts_script], cwd=str(cr_b), capture_output=True, text=True, check=True)
    base_b_data = json.loads(base_b_proc.stdout.strip())
    mig_b_data = json.loads(mig_b_proc.stdout.strip())
    eq_b, err_b = BehaviorEquivalenceEngine.compare_outputs(
        base_b_data,
        mig_b_data,
        field_policies={
            "subtotal": DataTypePolicy.EXACT_MONETARY,
            "tax_amount": DataTypePolicy.EXACT_MONETARY,
            "grand_total": DataTypePolicy.EXACT_MONETARY,
        },
    )

    inf_b_path = cr_b / "reports" / "INFERENCE_TELEMETRY.json"
    inf_b = json.loads(inf_b_path.read_text(encoding="utf-8")) if inf_b_path.is_file() else {}

    campaign_report["customers"]["B"] = {
        "status": out_b.status,
        "execution_id": out_b.execution_id,
        "elapsed_s": round(dur_b, 2),
        "canonical_pipeline_trace": [s.model_dump() for s in out_b.stages],
        "output_preview": out_b.output_preview,
        "inference_telemetry": inf_b,
        "packaging": pkg_b,
        "tsc_noemit_rc": tsc_proc.returncode,
        "tsc_noemit_stderr": tsc_proc.stderr,
        "tsc_build_rc": tsc_build.returncode,
        "original_test_rc": orig_test_proc.returncode,
        "original_test_stderr": orig_test_proc.stderr,
        "equivalence_passed": eq_b,
        "equivalence_error": err_b,
        "acceptance_passed": (tsc_proc.returncode == 0 and tsc_build.returncode == 0 and orig_test_proc.returncode == 0 and eq_b and inf_b.get("model_calls", 0) > 0 and not pkg_b["checksum_mismatches"] and not pkg_b["proprietary_leaks"]),
    }
    print(f"  Customer B acceptance_passed={campaign_report['customers']['B']['acceptance_passed']} (elapsed={dur_b:.2f}s)")

    # ── CUSTOMER C ────────────────────────────────────────────────────────────
    print("\n[5/5] Running Customer C (AeroGrid Telecom — Java In-Process Modularization)...")
    cust_c_out = campaign_ws / "outputs" / "customer_c"
    cust_c_out.mkdir(parents=True, exist_ok=True)
    req_c = IntentExecutionRequest(
        prompt="Refactor legacy Java 8 CDR processor into in-process modular Java for OpenJDK 27 preserving BigDecimal precision with zero Spring Boot or microservices.",
        intent_type="code_migration",
        context={
            "capability": "code_migration",
            "project_id": "mig-aerogrid-gateway-2026",
            "project_name": "aerogrid_cdr_gateway",
            "project_description": "Telecommunications CDR Batch Gateway Refactoring",
            "migration_id": "mig-aerogrid-gateway-2026",
            "migration_objective": "Refactor monolithic Java 8 CDR processor into in-process modular Java",
            "source_path": str(cust_c_in),
            "source_languages": ["java"],
            "target_language": "java",
            "target_framework": "java_in_process_modular",
            "migration_type": "refactoring",
            "compatibility_target": "OpenJDK 27",
            "architecture_constraints": ["NO Spring Boot", "NO microservices"],
            "max_repair_iterations": 3,
            "output_root": str(cust_c_out),
        },
    )
    t0 = time.perf_counter()
    out_c = api_service.execute_intent_pipeline(req_c)
    dur_c = time.perf_counter() - t0
    deliv_c = sorted(cust_c_out.glob("**/delivery-*"), key=lambda p: p.stat().st_mtime, reverse=True)[0]
    cr_c = Path(tempfile.gettempdir()) / f"clean_room_20e_c_{ts}"
    pkg_c = verify_manifest_and_extract(deliv_c, "aerogrid_cdr_gateway", cr_c)

    javac_bin = toolchains["java"]["path"]
    java_bin = str(Path(javac_bin).parent / "java")
    # Compile baseline and migrated Java in clean-room
    base_classes = cr_c / "base_classes"
    mig_classes = cr_c / "mig_classes"
    base_classes.mkdir(exist_ok=True)
    mig_classes.mkdir(exist_ok=True)
    subprocess.run([javac_bin, "-d", str(base_classes), str(cust_c_in / "CallDetailRecordProcessor.java")], check=True)
    mig_java_files = [str(p) for p in (cr_c / "src" / "main" / "java").rglob("*.java")]
    javac_mig = subprocess.run([javac_bin, "-d", str(mig_classes)] + mig_java_files, capture_output=True, text=True)
    base_java_out = subprocess.run([java_bin, "-cp", str(base_classes), "com.aerogrid.cdr.CallDetailRecordProcessor"], capture_output=True, text=True, check=True).stdout.strip().splitlines()
    # Find main class in mig_classes using actual package declaration
    import re as _re
    mig_main_cls = "com.aerogrid.cdr.CallDetailRecordProcessor"
    for jf in (cr_c / "src" / "main" / "java").rglob("*.java"):
        txt = jf.read_text(encoding="utf-8", errors="ignore")
        if "public static void main" in txt:
            m_pkg = _re.search(r"^\s*package\s+([A-Za-z0-9_.]+)\s*;", txt, _re.MULTILINE)
            cls_name = jf.stem
            mig_main_cls = f"{m_pkg.group(1)}.{cls_name}" if m_pkg else cls_name
            break
    mig_java_out = subprocess.run([java_bin, "-cp", str(mig_classes), mig_main_cls], capture_output=True, text=True, check=True).stdout.strip().splitlines()
    eq_c = (base_java_out == mig_java_out) and len(base_java_out) == 3
    all_java_src = "\n".join(Path(p).read_text(encoding="utf-8") for p in mig_java_files)
    no_spring_c = "org.springframework" not in all_java_src

    inf_c_path = cr_c / "reports" / "INFERENCE_TELEMETRY.json"
    inf_c = json.loads(inf_c_path.read_text(encoding="utf-8")) if inf_c_path.is_file() else {}

    campaign_report["customers"]["C"] = {
        "status": out_c.status,
        "execution_id": out_c.execution_id,
        "elapsed_s": round(dur_c, 2),
        "canonical_pipeline_trace": [s.model_dump() for s in out_c.stages],
        "output_preview": out_c.output_preview,
        "inference_telemetry": inf_c,
        "packaging": pkg_c,
        "javac_rc": javac_mig.returncode,
        "javac_stderr": javac_mig.stderr,
        "golden_master_parity": eq_c,
        "baseline_records": base_java_out,
        "migrated_records": mig_java_out,
        "no_unsolicited_spring": no_spring_c,
        "acceptance_passed": (javac_mig.returncode == 0 and eq_c and no_spring_c and inf_c.get("model_calls", 0) > 0 and not pkg_c["checksum_mismatches"] and not pkg_c["proprietary_leaks"]),
    }
    print(f"  Customer C acceptance_passed={campaign_report['customers']['C']['acceptance_passed']} (elapsed={dur_c:.2f}s)")

    # ── NEGATIVE CONTROL: UNKNOWN_BASELINE FAIL-CLOSED VIA CANONICAL PIPELINE ──
    print("\n[6/6] Running UNKNOWN_BASELINE fail-closed negative control via canonical API...")
    neg_in = inputs_root / "neg_unknown_baseline"
    neg_in.mkdir(parents=True, exist_ok=True)
    (neg_in / "orphan.py").write_text("def compute(x):\n    return x * 2\n", encoding="utf-8")
    neg_out = campaign_ws / "outputs" / "neg_unknown_baseline"
    neg_out.mkdir(parents=True, exist_ok=True)
    req_neg = IntentExecutionRequest(
        prompt="Modernize orphan.py without baseline tests.",
        intent_type="code_migration",
        context={
            "capability": "code_migration",
            "project_id": "mig-neg-unknown-baseline",
            "project_name": "neg_unknown_baseline",
            "project_description": "Negative control for UNKNOWN_BASELINE fail-closed",
            "migration_id": "mig-neg-unknown-baseline",
            "migration_objective": "Verify UNKNOWN_BASELINE blocks canonical pipeline",
            "source_path": str(neg_in),
            "source_languages": ["python"],
            "target_language": "python",
            "output_root": str(neg_out),
        },
    )
    out_neg = api_service.execute_intent_pipeline(req_neg)
    neg_blocked = out_neg.status.upper() != "COMPLETED"
    campaign_report["unknown_baseline_negative_control"] = {
        "execution_id": out_neg.execution_id,
        "status": out_neg.status,
        "blocked": neg_blocked,
    }
    print(f"  Negative Control status={out_neg.status}, blocked={neg_blocked}")

    all_passed = all(campaign_report["customers"][c]["acceptance_passed"] for c in ("A", "B", "C")) and neg_blocked
    campaign_report["overall_verdict"] = "PASS" if all_passed else "FAIL"

    results_dir = REPO_ROOT / "benchmarks" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    report_path = results_dir / f"phase20_e_commercial_validation_campaign_{ts}.json"
    report_path.write_text(json.dumps(campaign_report, indent=2, default=str), encoding="utf-8")
    print(f"\nCampaign Report saved to: {report_path}")
    print(f"OVERALL CAMPAIGN VERDICT: {campaign_report['overall_verdict']}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
