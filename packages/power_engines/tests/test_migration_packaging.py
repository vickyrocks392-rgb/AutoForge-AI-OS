"""Gate 6 tests: Packaging Hardening, Manifests & Standalone Delivery (AC-20E-04, AC-20E-05, AC-20E-14)."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest

from autoforge_power_engines.migration.generator import StandaloneCustomerMigrationGenerator
from autoforge_power_engines.migration.safety import SecurityViolationError, safe_extract_archive
from autoforge_power_engines.migration.spec import CustomerMigrationSpecification


def test_safe_extract_rejects_path_traversal_and_symlinks(tmp_path: Path) -> None:
    malicious_tar = tmp_path / "evil.tar.gz"
    with tarfile.open(malicious_tar, "w:gz") as tar:
        info = tarfile.TarInfo(name="../../etc/evil.txt")
        data = b"pwned"
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))

    extract_dir = tmp_path / "out"
    extract_dir.mkdir()
    with pytest.raises(SecurityViolationError):
        safe_extract_archive(malicious_tar, extract_dir)

    symlink_tar = tmp_path / "symlink_evil.tar.gz"
    with tarfile.open(symlink_tar, "w:gz") as tar:
        info = tarfile.TarInfo(name="leak")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tar.addfile(info)

    with pytest.raises(SecurityViolationError):
        safe_extract_archive(symlink_tar, extract_dir)


def test_standalone_package_creates_reproducible_tarball_and_manifest(tmp_path: Path) -> None:
    target_dir = tmp_path / "target"
    (target_dir / "src").mkdir(parents=True)
    (target_dir / "src" / "cli.py").write_text(
        "def main() -> int:\n    return 0\n",
        encoding="utf-8",
    )

    delivery_dir = tmp_path / "delivery"
    spec = CustomerMigrationSpecification(
        project_name="apex_pkg_test",
        project_description="Packaging verification test",
        migration_id="mig-pkg-01",
        migration_objective="Verify reproducible tarball and manifest",
        source_path=str(tmp_path),
        source_languages=["python"],
        target_language="python",
    )

    gen = StandaloneCustomerMigrationGenerator(delivery_dir)
    res = gen.generate_customer_package(spec=spec, target_dir=target_dir)

    assert res["proprietary_violations_count"] == 0
    archive_path = Path(res["archive_path"])
    manifest_path = Path(res["manifest_path"])
    assert archive_path.is_file()
    assert archive_path.name == "apex_pkg_test.tar.gz"
    assert manifest_path.is_file()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checksums = manifest["sha256_checksums"]
    assert len(checksums) > 0

    clean_extract = tmp_path / "clean_room"
    clean_extract.mkdir()
    with tarfile.open(archive_path, "r:gz") as tar:
        tar.extractall(clean_extract, filter="data")

    for rel_path, expected_sha in checksums.items():
        extracted_file = clean_extract / rel_path
        assert extracted_file.is_file(), f"Missing extracted file: {rel_path}"
        actual_sha = hashlib.sha256(extracted_file.read_bytes()).hexdigest()
        assert actual_sha == expected_sha
        text = extracted_file.read_text(encoding="utf-8", errors="ignore")
        assert "autoforge_" not in text
