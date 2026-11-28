"""Gate 4 tests: Deterministic Multi-Level Verifier Matrix & Toolchain Discovery (AC-20E-08, AC-20E-09)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from autoforge_power_engines.migration.verifier import (
    ToolchainDiscoveryService,
    VerificationEngine,
    VerificationStatus,
)


def test_toolchain_discovery_finds_python_tsc_and_javac() -> None:
    info = ToolchainDiscoveryService.discover_all()
    assert info["python"]["path"] is not None
    assert "3.12" in (info["python"]["version"] or "")
    assert info["typescript"]["path"] is not None
    assert info["typescript"]["version"] is not None
    assert info["java"]["path"] is not None
    assert "27" in (info["java"]["version"] or "")


def test_python_verifier_pass_and_fail(tmp_path: Path) -> None:
    good = tmp_path / "good.py"
    good.write_text("from __future__ import annotations\ndef add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    rep_good = VerificationEngine.verify_unit("u1", "good.py", good, "python", tmp_path)
    assert rep_good.overall_status == VerificationStatus.PASS

    bad = tmp_path / "bad.py"
    bad.write_text("def broken(:\n    pass\n", encoding="utf-8")
    rep_bad = VerificationEngine.verify_unit("u2", "bad.py", bad, "python", tmp_path)
    assert rep_bad.overall_status == VerificationStatus.FAIL
    assert len(rep_bad.diagnostics) > 0


def test_typescript_verifier_pass_and_fail(tmp_path: Path) -> None:
    good = tmp_path / "good.ts"
    good.write_text("export function add(a: number, b: number): number {\n  return a + b;\n}\n", encoding="utf-8")
    rep_good = VerificationEngine.verify_unit("u3", "good.ts", good, "typescript", tmp_path)
    assert rep_good.overall_status == VerificationStatus.PASS

    bad = tmp_path / "bad.ts"
    bad.write_text("export function add(a: number, b: number): number {\n  return 'not-a-number';\n}\n", encoding="utf-8")
    rep_bad = VerificationEngine.verify_unit("u4", "bad.ts", bad, "typescript", tmp_path)
    assert rep_bad.overall_status == VerificationStatus.FAIL
    assert any("TS2322" in d or "not assignable" in d for d in rep_bad.diagnostics)


def test_java_verifier_pass_and_fail(tmp_path: Path) -> None:
    src_dir = tmp_path / "src" / "main" / "java" / "com" / "test"
    src_dir.mkdir(parents=True)
    good = src_dir / "Good.java"
    good.write_text("package com.test;\npublic class Good {\n    public int add(int a, int b) { return a + b; }\n}\n", encoding="utf-8")
    rep_good = VerificationEngine.verify_unit("u5", "Good.java", good, "java", tmp_path)
    assert rep_good.overall_status == VerificationStatus.PASS

    bad = src_dir / "Bad.java"
    bad.write_text("package com.test;\npublic class Bad {\n    public int broken() { return \"str\"; }\n}\n", encoding="utf-8")
    rep_bad = VerificationEngine.verify_unit("u6", "Bad.java", bad, "java", tmp_path)
    assert rep_bad.overall_status == VerificationStatus.FAIL
    assert len(rep_bad.diagnostics) > 0


def test_missing_compiler_returns_inconclusive_never_pass(tmp_path: Path) -> None:
    ts_file = tmp_path / "ok.ts"
    ts_file.write_text("export const x: number = 1;\n", encoding="utf-8")
    with patch.object(ToolchainDiscoveryService, "discover_tsc", return_value=None):
        chk = VerificationEngine.check_compilation(tmp_path, ts_file, "typescript")
        assert chk.status == VerificationStatus.INCONCLUSIVE

    java_file = tmp_path / "Ok.java"
    java_file.write_text("public class Ok {}\n", encoding="utf-8")
    with patch.object(ToolchainDiscoveryService, "discover_javac", return_value=None):
        chk = VerificationEngine.check_compilation(tmp_path, java_file, "java")
        assert chk.status == VerificationStatus.INCONCLUSIVE


def test_marker_and_forbidden_remnant_rejection() -> None:
    chk_todo = VerificationEngine.check_markers_and_forbidden("// TODO: MIGRATE\nexport const x = 1;", "typescript")
    assert chk_todo.status == VerificationStatus.FAIL

    chk_cjs = VerificationEngine.check_markers_and_forbidden("module.exports = { x: 1 };", "typescript")
    assert chk_cjs.status == VerificationStatus.FAIL

    chk_py2 = VerificationEngine.check_markers_and_forbidden("print 'hello'", "python")
    assert chk_py2.status == VerificationStatus.FAIL
