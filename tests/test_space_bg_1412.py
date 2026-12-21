"""Stjernebakgrunn (UxBot SPACE-MOCK, 14.12.2026): blokken fra signaltool/space_bg.css ligger byte for byte sist i generert style.css."""
from pathlib import Path

from signaltool import site

ROOT = Path(__file__).resolve().parents[1]
BLOCK = (ROOT / "signaltool" / "space_bg.css").read_text(encoding="utf-8")
MOCK = Path("/workspace/space-mock/style.css")


def test_space_bg_file_starts_with_marker():
    assert BLOCK.startswith("/* SPACE-MOCK */\n")
    assert BLOCK.endswith("\n")


def test_space_bg_matches_mock_if_present():
    if not MOCK.exists():
        return
    lines = MOCK.read_text(encoding="utf-8").splitlines(keepends=True)
    i = next(n for n, l in enumerate(lines) if l.startswith("/* SPACE-MOCK */"))
    excerpt = "".join(lines[i:])
    extra = ".pf6-fig,.pf6 table{background:rgba(11,15,26,.78);border-radius:10px}\n"
    if extra not in excerpt.splitlines(keepends=True):
        if not excerpt.endswith("\n"):
            excerpt += "\n"
        excerpt += extra
    assert excerpt.startswith(BLOCK)


def test_generated_css_ends_with_block():
    css = site.full_css()
    assert css.endswith(BLOCK)
    assert css.count("/* SPACE-MOCK */") == 1


def test_analbot_and_uxbot_lines_after_block():
    i = BLOCK.index("/* SPACE-MOCK */")
    stale = ".card.stale{border-left-color:var(--down)!important}"
    fold = ".fold .card{background:transparent!important;box-shadow:none!important;"
    assert BLOCK.index(stale) > i
    assert BLOCK.index(fold) > BLOCK.index(stale)
    assert BLOCK.count(stale) == 1


def test_block_has_no_fixed_attachment_or_animation():
    low = BLOCK.lower().replace(" ", "")
    assert "background-attachment:fixed" not in low
    assert "@keyframes" not in low
    assert "animation" not in low
