"""The library must stay installable and importable without the sheet app's dependencies."""

from __future__ import annotations

import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_IMPORTS = ("dfs_common", "googleapiclient", "oauth2client", "selenium", "bs4", "dotenv")


def test_runtime_dependencies_are_requests_jellyfish_and_the_security_floors():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]

    names = {dep.split(">")[0].split("=")[0].strip() for dep in project["dependencies"]}

    # urllib3, certifi and idna are requests' own dependencies, pinned only for their security floors.
    assert names == {"requests", "jellyfish", "urllib3", "certifi", "idna"}
    floors = {"urllib3>=2.8.0", "certifi>=2026.10.18", "idna>=3.15"}
    assert floors <= set(project["dependencies"])


def test_app_group_is_installed_by_default():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())

    assert "app" in config["tool"]["uv"]["default-groups"]
    assert "dfs-common" in config["dependency-groups"]["app"]


def test_importing_live_pulls_in_no_app_dependency(tmp_path):
    code = (
        "import sys, read_datagolf.live; "
        f"bad = [m for m in {FORBIDDEN_IMPORTS!r} if m in sys.modules]; "
        "sys.exit(','.join(bad) if bad else 0)"
    )

    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,  # the repo root holds a read_datagolf.py wrapper that shadows the package
        env={"PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_name_corrections_file_is_declared_as_package_data():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())

    assert "name_corrections.json" in config["tool"]["setuptools"]["package-data"]["read_datagolf"]
    assert (ROOT / "src" / "read_datagolf" / "name_corrections.json").is_file()


def test_built_wheel_contains_the_name_corrections_file(tmp_path):
    result = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(ROOT)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    wheel = next(tmp_path.glob("read_datagolf-*.whl"))
    assert "read_datagolf/name_corrections.json" in zipfile.ZipFile(wheel).namelist()
