"""The release command and CI must agree on what belongs in the PyPI listing."""

import subprocess
import sys
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "changelog.py"


def test_release_history(tmp_path):
    def run(*args):
        return subprocess.run([sys.executable, SCRIPT, *args], cwd=tmp_path).returncode

    readme = tmp_path / "README.md"
    log = tmp_path / "CHANGELOG.md"
    readme.write_text("# App\n\n## Release history\n")
    log.write_text("# Changes\n\n## Unreleased\n\n## 1.0 — 2026-01-01\n\n- First.\n")
    assert run("1.0", "--write") == 0
    assert run("1.1", "--release") != 0  # never publish empty notes
    log.write_text(log.read_text().replace("Unreleased", "Unreleased\n\n- New."))
    assert run("1.0") == 0
    assert "New." not in readme.read_text()
    assert run("1.0", "--release") != 0
    assert run("1.1", "--release") == 0
    assert run("1.1") == 0
    assert readme.read_text().startswith("# App\n\n## Release history\n\n### 1.1")
    assert readme.read_text().count("- New.") == 1
    assert "- First." in readme.read_text()
    assert "## Unreleased\n\n## 1.1" in log.read_text()
    assert run("1.0") != 0
    readme.write_text(readme.read_text().replace("New.", "Stale."))
    assert run("1.1") != 0
