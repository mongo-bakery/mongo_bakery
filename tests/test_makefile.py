import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
MAKEFILE = ROOT / "Makefile"
CHECKS = ["lint", "typecheck", "coverage", "test-oldest", "docs-build"]

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="make is not installed")


def make(*args, cwd=ROOT):
    """Run `make` without the options of an outer one, since `make check` also runs these tests."""
    command = ["env", "-u", "MAKEFLAGS", "-u", "MAKELEVEL", "-u", "MFLAGS", "make", "--no-print-directory", *args]
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=30)


def test_make_alone_describes_every_target():
    """
    Test the default target (issue #116).

    Asserts:
    - Every public target is listed with a description.
    """
    phony = re.search(r"^\.PHONY: (.+)$", MAKEFILE.read_text(), re.MULTILINE)
    assert phony
    result = make()
    assert result.returncode == 0, result.stderr
    described = dict(line.split(maxsplit=1) for line in result.stdout.splitlines() if line.startswith("  "))
    assert set(described) == set(phony[1].split())


@pytest.mark.parametrize("failing", CHECKS)
def test_check_fails_if_any_check_fails(tmp_path, failing):
    """
    Test `make check`, with each check replaced by a command that only records its name (issue #116).

    Asserts:
    - Every check runs, also in parallel, and a single failure makes the whole command fail.
    """
    rules = [f"{name}:\n\t@echo ran-{name}{'; exit 1' if name == failing else ''}\n" for name in CHECKS]
    (tmp_path / "Makefile").write_text(f"include {MAKEFILE}\n" + "\n".join(rules))
    result = make("--keep-going", "-j4", "check", cwd=tmp_path)
    assert result.returncode != 0
    assert sorted(re.findall(r"ran-(\S+)", result.stdout)) == sorted(CHECKS)


def test_test_accepts_arguments():
    """
    Test `ARGS` (issue #116).

    Asserts:
    - The arguments are passed to `pytest`.
    """
    assert "pytest -k regex" in make("--dry-run", "test", "ARGS=-k regex").stdout


def test_clean_only_removes_generated_files(tmp_path):
    """
    Test `make clean` in a copy of the layout of the project (issue #116).

    Asserts:
    - Caches, reports and builds are removed; the code, the virtual environment and local settings are kept.
    """
    generated = [".pytest_cache/a", ".ruff_cache/a", ".mypy_cache/a", "htmlcov/a", "site/a", "dist/a", ".coverage"]
    generated += ["mongo_bakery/__pycache__/a.pyc", "tests/__pycache__/a.pyc"]
    kept = ["mongo_bakery/bakery.py", "docs/index.md", ".venv/lib/__pycache__/a.pyc", ".claude/release.md", ".coveragerc"]
    for name in [*generated, *kept]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    for _ in range(2):
        result = make("-f", str(MAKEFILE), "clean", cwd=tmp_path)
        assert result.returncode == 0, result.stderr
    assert sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file()) == sorted(kept)
