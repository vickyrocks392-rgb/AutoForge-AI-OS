"""Gate 3 tests: Multi-Language Transformation Strategies (AC-20E-06, AC-20E-07)."""

from __future__ import annotations

import ast
from pathlib import Path

from autoforge_power_engines.migration.inventory import CodebaseInventoryEngine
from autoforge_power_engines.migration.analysis import SourceAnalyzer
from autoforge_power_engines.migration.plan import MigrationPlanner, TransformationUnit, TransformationUnitType
from autoforge_power_engines.migration.spec import CustomerMigrationSpecification
from autoforge_power_engines.migration.strategy import (
    JavaModernizationStrategy,
    JavaScriptToTypeScriptStrategy,
    MigrationStrategyRegistry,
    PythonModernizationStrategy,
)


def test_registry_discovers_all_three_strategies() -> None:
    py_s = MigrationStrategyRegistry.find_strategy("python", "python")
    ts_s = MigrationStrategyRegistry.find_strategy("javascript", "typescript")
    java_s = MigrationStrategyRegistry.find_strategy("java", "java")

    assert isinstance(py_s, PythonModernizationStrategy)
    assert isinstance(ts_s, JavaScriptToTypeScriptStrategy)
    assert isinstance(java_s, JavaModernizationStrategy)


def test_python_strategy_ast_and_no_unsolicited_frameworks() -> None:
    strategy = PythonModernizationStrategy()
    unit = TransformationUnit(
        source_path="portfolio_engine.py",
        target_path="src/portfolio_engine.py",
        transformation_type=TransformationUnitType.REFACTOR_MODULARIZE,
        source_language="python",
        target_language="python",
    )
    src = "def calculate_portfolio_risk(positions, market_data):\n    return {'total_value': 100}\n"

    # Simulate an AI response that tries to inject FastAPI -> strategy must reject and fall back safely
    def bad_ai(prompt: str, system: str = "") -> str:
        return "from fastapi import FastAPI\napp = FastAPI()\n"

    out = strategy.transform(unit, src, {"ai_inference_fn": bad_ai})
    assert "fastapi" not in out.lower()
    assert "pydantic" not in out.lower()
    assert "calculate_portfolio_risk" in out
    ast.parse(out)


def test_js_to_ts_strategy_converts_commonjs_to_esm() -> None:
    strategy = JavaScriptToTypeScriptStrategy()
    unit = TransformationUnit(
        source_path="invoice_calculator.js",
        target_path="src/invoice_calculator.ts",
        transformation_type=TransformationUnitType.DIRECT_TRANSPILATION,
        source_language="javascript",
        target_language="typescript",
    )
    src = (
        "const { calcTax } = require('./tax_engine');\n"
        "function calculateInvoice(items, rate) {\n"
        "  return { total: calcTax(items, rate) };\n"
        "}\n"
        "module.exports = { calculateInvoice };\n"
    )
    out = strategy.transform(unit, src, {})
    assert "import { calcTax } from './tax_engine.js';" in out
    assert "export { calculateInvoice };" in out
    assert "module.exports" not in out
    assert "TODO: MIGRATE" not in out
    assert "FIXME: UNRESOLVED" not in out


def test_java_strategy_prohibits_spring_boot() -> None:
    strategy = JavaModernizationStrategy()
    unit = TransformationUnit(
        source_path="CallDetailRecordProcessor.java",
        target_path="src/main/java/com/migrated/CallDetailRecordProcessor.java",
        transformation_type=TransformationUnitType.REFACTOR_MODULARIZE,
        source_language="java",
        target_language="java",
    )
    src = "public class CallDetailRecordProcessor {\n    public int processBatch() { return 0; }\n}\n"

    def bad_ai(prompt: str, system: str = "") -> str:
        return "import org.springframework.boot.SpringApplication;\npublic class CallDetailRecordProcessor {}\n"

    out = strategy.transform(unit, src, {"ai_inference_fn": bad_ai})
    assert "org.springframework" not in out
    assert "class CallDetailRecordProcessor" in out
    assert "TODO: MIGRATE" not in out


def test_planner_accounts_for_data_and_config_files_as_copy_as_is(tmp_path: Path) -> None:
    (tmp_path / "app.js").write_text("function run() { return 1; }\nmodule.exports = { run };\n", encoding="utf-8")
    (tmp_path / "fixtures.json").write_text('{"items": []}\n', encoding="utf-8")
    (tmp_path / "README.md").write_text("# Sample\n", encoding="utf-8")

    inv = CodebaseInventoryEngine(root_dir=tmp_path).analyze()
    analysis = SourceAnalyzer(inv).analyze()
    spec = CustomerMigrationSpecification(
        project_name="test_js_ts",
        project_description="Test JS to TS migration",
        migration_id="mig-test-js",
        migration_objective="Migrate JS billing module to strict TypeScript",
        source_path=str(tmp_path),
        source_languages=["javascript"],
        target_language="typescript",
    )
    plan = MigrationPlanner(spec).build_plan(inv, analysis)

    by_src = {u.source_path: u for u in plan.units}
    assert by_src["app.js"].transformation_type == TransformationUnitType.DIRECT_TRANSPILATION
    assert by_src["app.js"].target_path == "src/app.ts"
    assert by_src["fixtures.json"].transformation_type == TransformationUnitType.COPY_AS_IS
    assert by_src["fixtures.json"].target_path == "fixtures.json"
    assert by_src["README.md"].transformation_type == TransformationUnitType.COPY_AS_IS
