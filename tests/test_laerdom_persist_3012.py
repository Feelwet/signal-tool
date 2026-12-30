"""Lærdomsloggen må være med når nattkjøringen lagrer logger til master."""
import re
from pathlib import Path


def test_nightly_commit_persists_laerdom():
    wf = Path(".github/workflows/nightly.yml").read_text(encoding="utf-8")
    commit = wf.split("- name: Commit forward log", 1)[1].split("\n  deploy:", 1)[0]
    lists = re.findall(r'^\s*FILES="([^"]+)"', commit, flags=re.MULTILINE)
    assert len(lists) == 1
    files = lists[0].split()
    assert files.count("logs/laerdom.csv") == 1
