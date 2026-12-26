import subprocess
import sys

from tests.conftest import ROOT


def test_committed_fixtures_match_the_generator():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "fixtures" / "generate.py"), "--check"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
