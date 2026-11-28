"""Gate 5 tests: Baseline Characterization & Closed-Loop Repair (AC-20E-10, AC-20E-13)."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from autoforge_power_engines.migration.equivalence import (
    BaselineCharacterizer,
    BehaviorEquivalenceEngine,
    DataTypePolicy,
)
from autoforge_power_engines.migration.repair import BoundedRepairEngine
from autoforge_power_engines.migration.verifier import VerificationEngine, VerificationStatus


def test_baseline_characterizer_captures_immutable_chmod_444(tmp_path: Path) -> None:
    src = tmp_path / "src_repo"
    (src / "tests").mkdir(parents=True)
    (src / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (src / "tests" / "test_calc.py").write_text(
        "from calc import add\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )

    ws = tmp_path / "workspace"
    report = BaselineCharacterizer(source_input_dir=src, workspace_root=ws).characterize()
    assert report.status == "CAPTURED"
    assert report.vectors_captured >= 1
    assert report.read_only_enforced is True

    summary_file = ws / "baseline" / "baseline_summary.json"
    assert summary_file.exists()
    mode = stat.S_IMODE(os.stat(summary_file).st_mode)
    assert mode == 0o444


def test_baseline_characterizer_marks_unknown_baseline_when_empty(tmp_path: Path) -> None:
    src = tmp_path / "empty_repo"
    src.mkdir()
    (src / "orphan.py").write_text("x = 1\n", encoding="utf-8")

    ws = tmp_path / "workspace"
    report = BaselineCharacterizer(source_input_dir=src, workspace_root=ws).characterize()
    assert report.status == "UNKNOWN_BASELINE"
    assert report.vectors_captured == 0


def test_data_type_specific_equivalence_policies() -> None:
    # Monetary exact: 0.0001 drift must FAIL
    eq_money_ok, _ = BehaviorEquivalenceEngine.compare_outputs(
        {"total_value": "1250.50", "var_95": 0.041230},
        {"total_value": "1250.50", "var_95": 0.041234},
    )
    assert eq_money_ok is True

    eq_money_bad, err = BehaviorEquivalenceEngine.compare_outputs(
        {"total_value": "1250.50"},
        {"total_value": "1250.5001"},
    )
    assert eq_money_bad is False
    assert "Monetary drift" in (err or "")

    # Scientific float outside epsilon=1e-5 must FAIL
    eq_float_bad, err_f = BehaviorEquivalenceEngine.compare_outputs(
        {"var_95": 0.04123},
        {"var_95": 0.04150},
    )
    assert eq_float_bad is False
    assert "exceeds epsilon" in (err_f or "")

    # UTC timestamp normalization
    eq_ts, _ = BehaviorEquivalenceEngine.compare_outputs(
        {"ts": "2026-11-28T10:00:00Z"},
        {"ts": "2026-11-28T10:00:00+00:00"},
        field_policies={"ts": DataTypePolicy.TIMESTAMP_UTC},
    )
    assert eq_ts is True


def test_bounded_repair_fixes_injected_defect_within_budget(tmp_path: Path) -> None:
    target = tmp_path / "broken.py"
    target.write_text("def calc(a, b:\n    return a + b\n", encoding="utf-8")

    def verify_fn(p: Path):
        return VerificationEngine.verify_unit("u-rep", "broken.py", p, "python", tmp_path)

    initial = verify_fn(target)
    assert initial.overall_status == VerificationStatus.FAIL

    def mock_ai_repair(code: str, diagnostics: list[str]) -> str:
        return "from __future__ import annotations\ndef calc(a: int, b: int) -> int:\n    return a + b\n"

    engine = BoundedRepairEngine(max_iterations=3)
    res = engine.execute_repair_loop(
        unit_id="u-rep",
        target_path=target,
        target_lang="python",
        initial_verification=initial,
        verify_fn=verify_fn,
        ai_repair_fn=mock_ai_repair,
    )
    assert res.repaired is True
    assert res.iterations_used <= 3
    assert res.final_status == VerificationStatus.PASS


def test_bounded_repair_exhausts_budget_and_fails_closed(tmp_path: Path) -> None:
    target = tmp_path / "unrepairable.py"
    target.write_text("def broken(:\n", encoding="utf-8")

    def verify_fn(p: Path):
        return VerificationEngine.verify_unit("u-fail", "unrepairable.py", p, "python", tmp_path)

    initial = verify_fn(target)
    engine = BoundedRepairEngine(max_iterations=2)
    res = engine.execute_repair_loop(
        unit_id="u-fail",
        target_path=target,
        target_lang="python",
        initial_verification=initial,
        verify_fn=verify_fn,
        ai_repair_fn=lambda c, d: "def still_broken(:\n",
    )
    assert res.repaired is False
    assert res.iterations_used == 2
    assert res.final_status == VerificationStatus.FAIL


def test_engine_blocks_unknown_baseline_fail_closed(tmp_path: Path) -> None:
    import asyncio
    from autoforge_power_engines.migration.engine import CodeMigrationPowerEngine
    from autoforge_power_engines.migration.spec import CustomerMigrationSpecification

    src = tmp_path / "untested_src"
    src.mkdir()
    (src / "orphan.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")

    spec = CustomerMigrationSpecification(
        project_name="Blocked Unknown Baseline",
        project_description="Verify fail-closed on UNKNOWN_BASELINE",
        migration_id="mig-blocked-01",
        source_path=str(src),
        source_languages=["python"],
        target_language="python",
        output_root=str(tmp_path / "out"),
        migration_objective="Should block on missing baseline",
    )
    engine = CodeMigrationPowerEngine()
    res = asyncio.run(engine.execute_lifecycle(spec, auto_approve_safe_risks=True))
    assert res.success is False
    assert "BLOCKED: UNKNOWN_BASELINE" in (res.error_message or "")

