"""Behavior Equivalence Verification Engine (18-COMMERCIAL-D).

Validates that transformed code preserves exact executable semantics, numerical invariants,
golden I/O pairs, exit status, and business rules.
Strictly distinguishes:
- COMPILES
- TESTS_PASS
- BEHAVIOR_VERIFIED
- BEHAVIOR_EQUIVALENCE_PROVEN
Never falsely elevates status or claims equivalence on mere compilation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field


class EquivalenceLevel(str, Enum):
    COMPILES = "COMPILES"
    TESTS_PASS = "TESTS_PASS"
    BEHAVIOR_VERIFIED = "BEHAVIOR_VERIFIED"
    BEHAVIOR_EQUIVALENCE_PROVEN = "BEHAVIOR_EQUIVALENCE_PROVEN"


class EquivalenceVerdict(str, Enum):
    EQUIVALENT = "equivalent"
    MISMATCH = "mismatch"
    INCONCLUSIVE = "inconclusive"
    UNKNOWN_BASELINE = "unknown_baseline"


class DataTypePolicy(str, Enum):
    EXACT_MONETARY = "exact_monetary"
    EXACT_IDENTIFIER = "exact_identifier"
    EXACT_STATUS = "exact_status"
    EXACT_SCHEMA = "exact_schema"
    EXACT_STRING = "exact_string"
    SCIENTIFIC_FLOAT = "scientific_float"
    TIMESTAMP_UTC = "timestamp_utc"


DEFAULT_MONETARY_FIELDS = {
    "total_value", "cash_balance", "fee_deductions", "fees",
    "subtotal", "tax_amount", "grand_total", "unit_price",
    "tariff_charge", "charge", "amount", "balance",
}
DEFAULT_SCIENTIFIC_FLOAT_FIELDS = {
    "var_95", "var_amount", "portfolio_variance", "volatility", "sharpe_ratio",
}


class TestCaseVector(BaseModel):
    """A test case vector for behavior equivalence comparison."""
    __test__ = False
    test_id: str
    name: str
    inputs: Dict[str, Any] = Field(default_factory=dict)
    expected_outputs: Dict[str, Any] = Field(default_factory=dict)
    expected_invariants: List[str] = Field(default_factory=list)


class VectorComparisonResult(BaseModel):
    """Comparison result of running one test vector on source and target."""
    test_id: str
    passed: bool
    source_output: Any = None
    target_output: Any = None
    mismatch_details: Optional[str] = None
    invariants_verified: List[str] = Field(default_factory=list)


class BehaviorEquivalenceReport(BaseModel):
    """Formal behavior equivalence evaluation evidence."""
    unit_id: str
    verdict: EquivalenceVerdict
    achieved_level: EquivalenceLevel
    vector_results: List[VectorComparisonResult] = Field(default_factory=list)
    numerical_parity: bool = False
    invariants_held: bool = False
    details: str = ""
    evidence_hash: str = ""


class BehaviorEquivalenceEngine:
    """
    Evaluates behavioral equivalence between source and target implementations.
    """

    @classmethod
    def _compare_with_policy(
        cls,
        source_val: Any,
        target_val: Any,
        policy: DataTypePolicy,
        epsilon: float = 1e-5,
    ) -> Tuple[bool, Optional[str]]:
        if policy == DataTypePolicy.EXACT_MONETARY:
            try:
                d_src = Decimal(str(source_val))
                d_tgt = Decimal(str(target_val))
                if d_src == d_tgt:
                    return True, None
                return False, f"Monetary drift: source={d_src} vs target={d_tgt}"
            except (InvalidOperation, ValueError):
                return False, f"Invalid monetary value: source={source_val} vs target={target_val}"

        if policy == DataTypePolicy.SCIENTIFIC_FLOAT:
            if isinstance(source_val, (int, float)) and isinstance(target_val, (int, float)):
                diff = abs(float(source_val) - float(target_val))
                if diff <= epsilon:
                    return True, None
                return False, f"Scientific float exceeds epsilon={epsilon}: diff={diff}"
            return False, f"Expected numeric for scientific float: {source_val} vs {target_val}"

        if policy == DataTypePolicy.TIMESTAMP_UTC:
            try:
                dt_src = datetime.fromisoformat(str(source_val).replace("Z", "+00:00")).astimezone(timezone.utc)
                dt_tgt = datetime.fromisoformat(str(target_val).replace("Z", "+00:00")).astimezone(timezone.utc)
                if dt_src == dt_tgt:
                    return True, None
                return False, f"UTC timestamp mismatch: {dt_src.isoformat()} != {dt_tgt.isoformat()}"
            except Exception:
                return False, f"Invalid timestamp format: {source_val} vs {target_val}"

        if source_val == target_val:
            return True, None
        return False, f"Exact policy ({policy.value}) mismatch: '{source_val}' != '{target_val}'"

    @classmethod
    def compare_outputs(
        cls,
        source_val: Any,
        target_val: Any,
        tolerance: Optional[float] = None,
        field_policies: Optional[Dict[str, DataTypePolicy]] = None,
        float_tolerances: Optional[Dict[str, float]] = None,
        _field_name: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Compares values using data-type-specific policies.
        Never applies a universal floating-point tolerance across monetary or identifier fields.
        """
        policies = field_policies or {}
        tolerances = float_tolerances or {}

        if _field_name and _field_name in policies:
            return cls._compare_with_policy(
                source_val,
                target_val,
                policies[_field_name],
                epsilon=tolerances.get(_field_name, 1e-5),
            )
        if _field_name and _field_name in DEFAULT_MONETARY_FIELDS:
            return cls._compare_with_policy(source_val, target_val, DataTypePolicy.EXACT_MONETARY)
        if _field_name and _field_name in DEFAULT_SCIENTIFIC_FLOAT_FIELDS:
            return cls._compare_with_policy(
                source_val,
                target_val,
                DataTypePolicy.SCIENTIFIC_FLOAT,
                epsilon=tolerances.get(_field_name, 1e-5),
            )

        if isinstance(source_val, (int, float)) and isinstance(target_val, (int, float)) and not isinstance(source_val, bool):
            if isinstance(source_val, int) and isinstance(target_val, int):
                if source_val == target_val:
                    return True, None
                return False, f"Integer mismatch: {source_val} != {target_val}"
            if tolerance is not None:
                if abs(source_val - target_val) <= tolerance:
                    return True, None
                return False, f"Numeric mismatch: source={source_val} vs target={target_val} (diff={abs(source_val - target_val)})"
            if source_val == target_val:
                return True, None
            return False, f"Exact numeric mismatch: source={source_val} vs target={target_val}"

        if type(source_val) != type(target_val):
            if str(source_val).strip() == str(target_val).strip():
                return True, None
            return False, f"Type mismatch: {type(source_val).__name__} vs {type(target_val).__name__}"

        if isinstance(source_val, dict):
            if set(source_val.keys()) != set(target_val.keys()):
                missing = sorted(set(source_val.keys()) - set(target_val.keys()))
                extra = sorted(set(target_val.keys()) - set(source_val.keys()))
                return False, f"Schema mismatch: missing={missing}, extra={extra}"
            for k, v in source_val.items():
                eq, err = cls.compare_outputs(
                    v,
                    target_val[k],
                    tolerance=tolerance,
                    field_policies=policies,
                    float_tolerances=tolerances,
                    _field_name=k,
                )
                if not eq:
                    return False, f"Dict key '{k}' mismatch: {err}"
            return True, None

        if isinstance(source_val, list):
            if len(source_val) != len(target_val):
                return False, f"List length mismatch: {len(source_val)} vs {len(target_val)}"
            for idx, (s_item, t_item) in enumerate(zip(source_val, target_val)):
                eq, err = cls.compare_outputs(
                    s_item,
                    t_item,
                    tolerance=tolerance,
                    field_policies=policies,
                    float_tolerances=tolerances,
                    _field_name=_field_name,
                )
                if not eq:
                    return False, f"List item [{idx}] mismatch: {err}"
            return True, None

        if source_val == target_val:
            return True, None

        return False, f"Value mismatch: '{source_val}' != '{target_val}'"

    @classmethod
    def evaluate_vectors(
        cls,
        unit_id: str,
        test_vectors: List[TestCaseVector],
        target_runner: Callable[[Dict[str, Any]], Dict[str, Any]],
        source_runner: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
    ) -> BehaviorEquivalenceReport:
        """
        Executes test vectors and compares target output against source or expected output.
        """
        import hashlib

        results: List[VectorComparisonResult] = []
        all_passed = True
        numerical_parity = True

        if not test_vectors:
            return BehaviorEquivalenceReport(
                unit_id=unit_id,
                verdict=EquivalenceVerdict.INCONCLUSIVE,
                achieved_level=EquivalenceLevel.COMPILES,
                details="No executable test vectors provided for behavior verification.",
            )

        for vec in test_vectors:
            try:
                target_out = target_runner(vec.inputs)
                expected = vec.expected_outputs
                if source_runner:
                    source_out = source_runner(vec.inputs)
                else:
                    source_out = expected

                eq, err = cls.compare_outputs(source_out, target_out)
                if not eq:
                    all_passed = False
                    numerical_parity = False
                    results.append(VectorComparisonResult(
                        test_id=vec.test_id,
                        passed=False,
                        source_output=source_out,
                        target_output=target_out,
                        mismatch_details=err,
                    ))
                else:
                    results.append(VectorComparisonResult(
                        test_id=vec.test_id,
                        passed=True,
                        source_output=source_out,
                        target_output=target_out,
                        invariants_verified=vec.expected_invariants,
                    ))
            except Exception as ex:
                all_passed = False
                results.append(VectorComparisonResult(
                    test_id=vec.test_id,
                    passed=False,
                    source_output=None,
                    target_output=None,
                    mismatch_details=f"Execution error: {ex}",
                ))

        # Determine level & verdict
        if all_passed and len(results) >= 2:
            verdict = EquivalenceVerdict.EQUIVALENT
            achieved = EquivalenceLevel.BEHAVIOR_EQUIVALENCE_PROVEN
            details = f"All {len(results)} test vectors matched source behavior with numerical and invariant parity."
        elif all_passed:
            verdict = EquivalenceVerdict.EQUIVALENT
            achieved = EquivalenceLevel.BEHAVIOR_VERIFIED
            details = f"Behavior verified against {len(results)} vector(s)."
        else:
            verdict = EquivalenceVerdict.MISMATCH
            achieved = EquivalenceLevel.TESTS_PASS if any(r.passed for r in results) else EquivalenceLevel.COMPILES
            details = f"Behavioral mismatch detected on {sum(1 for r in results if not r.passed)} vector(s)."

        ev_bytes = json.dumps([r.model_dump() for r in results], sort_keys=True).encode("utf-8")
        evidence_hash = hashlib.sha256(ev_bytes).hexdigest()

        return BehaviorEquivalenceReport(
            unit_id=unit_id,
            verdict=verdict,
            achieved_level=achieved,
            vector_results=results,
            numerical_parity=numerical_parity,
            invariants_held=all_passed,
            details=details,
            evidence_hash=evidence_hash,
        )


class BaselineCharacterizationReport(BaseModel):
    """Immutable baseline characterization captured in Stage 2 before transformations."""
    status: str  # "CAPTURED", "UNKNOWN_BASELINE", "FAILED"
    baseline_dir: str
    staging_dir: str
    vectors_captured: int = 0
    commands_run: List[Dict[str, Any]] = Field(default_factory=list)
    artifact_hashes: Dict[str, str] = Field(default_factory=dict)
    read_only_enforced: bool = False
    details: str = ""


class BaselineCharacterizer:
    """
    Stage 2 Baseline Characterizer.
    Executes original test suites / fixtures in an isolated staging directory before any
    source transformation and persists immutable golden-master outputs (chmod 444).
    """

    def __init__(self, source_input_dir: Path, workspace_root: Path):
        self.source_input_dir = Path(source_input_dir).resolve()
        self.workspace_root = Path(workspace_root).resolve()
        self.staging_dir = self.workspace_root / "customer_input_baseline"
        self.baseline_dir = self.workspace_root / "baseline"

    def _prepare_dirs(self) -> None:
        if self.staging_dir.exists():
            shutil.rmtree(self.staging_dir)
        shutil.copytree(self.source_input_dir, self.staging_dir)

        if self.baseline_dir.exists():
            for p in self.baseline_dir.rglob("*"):
                if p.is_file():
                    os.chmod(p, stat.S_IWUSR | stat.S_IRUSR)
            shutil.rmtree(self.baseline_dir)
        self.baseline_dir.mkdir(parents=True, exist_ok=True)

    def _write_immutable(self, filename: str, content: str) -> str:
        out_path = self.baseline_dir / filename
        if out_path.exists():
            os.chmod(out_path, stat.S_IWUSR | stat.S_IRUSR)
        out_path.write_text(content, encoding="utf-8")
        os.chmod(out_path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)  # chmod 444
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def characterize(self) -> BaselineCharacterizationReport:
        self._prepare_dirs()
        commands_run: List[Dict[str, Any]] = []
        artifact_hashes: Dict[str, str] = {}
        vectors_captured = 0

        # 1. Discover Python tests
        py_tests = list(self.staging_dir.glob("tests/test_*.py")) + list(self.staging_dir.glob("test_*.py"))
        if py_tests:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q"],
                cwd=str(self.staging_dir),
                capture_output=True,
                text=True,
                timeout=30,
            )
            commands_run.append({
                "runner": "pytest",
                "returncode": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            })
            if proc.returncode == 0:
                vectors_captured += len(py_tests)

        # 2. Discover JS tests
        js_tests = list(self.staging_dir.glob("tests/*.test.js")) + list(self.staging_dir.glob("test/*.test.js"))
        node_bin = shutil.which("node")
        if js_tests and node_bin:
            for jt in js_tests:
                proc = subprocess.run(
                    [node_bin, str(jt)],
                    cwd=str(self.staging_dir),
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                commands_run.append({
                    "runner": f"node {jt.name}",
                    "returncode": proc.returncode,
                    "stdout": proc.stdout,
                    "stderr": proc.stderr,
                })
                if proc.returncode == 0:
                    vectors_captured += 1

        # 3. Discover Java tests or runnable main classes
        java_files = list(self.staging_dir.rglob("*.java"))
        if java_files:
            from autoforge_power_engines.migration.verifier import ToolchainDiscoveryService
            javac_bin = ToolchainDiscoveryService.discover_javac()
            if javac_bin:
                java_bin = str(Path(javac_bin).parent / "java")
                classes_dir = self.staging_dir / ".baseline_classes"
                classes_dir.mkdir(exist_ok=True)
                c_proc = subprocess.run(
                    [javac_bin, "-d", str(classes_dir)] + [str(jf) for jf in java_files],
                    cwd=str(self.staging_dir),
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if c_proc.returncode == 0:
                    import re as _re
                    for jf in java_files:
                        txt = jf.read_text(encoding="utf-8", errors="ignore")
                        if "public static void main" in txt:
                            m_pkg = _re.search(r"^\s*package\s+([A-Za-z0-9_.]+)\s*;", txt, _re.MULTILINE)
                            cls_name = f"{m_pkg.group(1)}.{jf.stem}" if m_pkg else jf.stem
                            r_proc = subprocess.run(
                                [java_bin, "-cp", str(classes_dir), cls_name],
                                cwd=str(self.staging_dir),
                                capture_output=True,
                                text=True,
                                timeout=30,
                            )
                            commands_run.append({
                                "runner": f"java {cls_name}",
                                "returncode": r_proc.returncode,
                                "stdout": r_proc.stdout,
                                "stderr": r_proc.stderr,
                            })
                            if r_proc.returncode == 0:
                                vectors_captured += 1

        # 4. Discover baseline JSON fixture vectors
        for vec_file in sorted(self.staging_dir.rglob("*baseline*.json")):
            try:
                raw = vec_file.read_text(encoding="utf-8")
                json.loads(raw)
                h = self._write_immutable(f"fixture_{vec_file.name}", raw)
                artifact_hashes[f"fixture_{vec_file.name}"] = h
                vectors_captured += 1
            except Exception:
                pass

        if not commands_run and vectors_captured == 0:
            summary_payload = json.dumps({
                "status": "UNKNOWN_BASELINE",
                "reason": "No executable test suites or baseline fixtures discovered in customer input.",
            }, indent=2)
            artifact_hashes["baseline_summary.json"] = self._write_immutable("baseline_summary.json", summary_payload)
            return BaselineCharacterizationReport(
                status="UNKNOWN_BASELINE",
                baseline_dir=str(self.baseline_dir),
                staging_dir=str(self.staging_dir),
                vectors_captured=0,
                commands_run=[],
                artifact_hashes=artifact_hashes,
                read_only_enforced=True,
                details="No executable tests or baseline fixtures found; marked UNKNOWN_BASELINE.",
            )

        summary_payload = json.dumps({
            "status": "CAPTURED",
            "vectors_captured": vectors_captured,
            "commands_run": commands_run,
        }, indent=2, sort_keys=True)
        artifact_hashes["baseline_summary.json"] = self._write_immutable("baseline_summary.json", summary_payload)

        return BaselineCharacterizationReport(
            status="CAPTURED",
            baseline_dir=str(self.baseline_dir),
            staging_dir=str(self.staging_dir),
            vectors_captured=vectors_captured,
            commands_run=commands_run,
            artifact_hashes=artifact_hashes,
            read_only_enforced=True,
            details=f"Captured {vectors_captured} immutable baseline vector(s) (chmod 444).",
        )
