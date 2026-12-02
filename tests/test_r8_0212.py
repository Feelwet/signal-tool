"""R8 02.12 (UxBot 12:06): .xbadge, small i .cat.kjop og .tk .fchip → 12 px fast.
Linjehøydene er de målte verdiene fra før endringen (låst i px)."""
from __future__ import annotations

import re

from signaltool import min12 as MIN12
from signaltool import site as S
from signaltool import site_layout as L
from signaltool import tickerlist as TL

# Målte computed line-height før r8 (live HTML + full_css 27ba0277bd, Playwright, 390 og 1280).
# .xbadge: 17.28 px på Metode/Temaer (arv 1.5 × 11.52). 22 px på Oslo (arv fra
# details.fold>summary h2, som har line-height:22px).
# .cat small / .cat.kjop small: 17.28 px (arv 1.5 × 11.52). Bare .cat.kjop har <small> i dag.
# .tk .fchip på Metode: used line-height 11 px (line-height:normal ved 9.6 px).
# .tk .fchip på Tickere (#tf-table) er allerede 12 px / 16 px via min12 og røres ikke.
LOCKED_LH = {
    ".xbadge": {"17.28px"},
    "summary .xbadge": {"22px"},
    ".cat small": {"17.28px"},
    ".tk .fchip": {"11px"},
}

SELECTOR_KEYS = {
    ".xbadge": (".xbadge",),
    "summary .xbadge": ("summary .xbadge",),
    ".cat small": (".cat small",),
    ".tk .fchip": (".tk .fchip",),
}


def _strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _iter_rules(css: str):
    """Yield (selector_text, decls) for each simple rule, including inside @media."""
    css = _strip_comments(css)
    i, n = 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            return
        sel = css[i:j].strip()
        if sel.startswith("}"):
            sel = sel.lstrip("} \n\t").strip()
        depth, k = 1, j + 1
        while k < n and depth:
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
            k += 1
        body = css[j + 1 : k - 1]
        if sel.startswith("@media") or sel.startswith("@supports"):
            yield from _iter_rules(body)
        elif sel.startswith("@"):
            pass
        else:
            yield sel, body
        i = k


def _sel_parts(sel: str) -> list[str]:
    return [p.strip() for p in sel.split(",") if p.strip()]


def _parse_decls(body: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in body.split(";"):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        out[k.strip()] = v.strip()
    if "font" in out and "font-size" not in out:
        m = re.search(r"(?:^|\s)((?:\d+(?:\.\d+)?|\.\d+)(?:px|rem|em))\s*(?:/\s*(\S+))?", out["font"])
        if m:
            out["font-size"] = m.group(1)
            if m.group(2) and "line-height" not in out:
                out["line-height"] = m.group(2)
    return out


def _px(value: str, root: float = 16.0) -> float:
    v = value.strip()
    if v.endswith("px"):
        return float(v[:-2])
    if v.endswith("rem"):
        return float(v[:-3]) * root
    if v.endswith("em"):
        return float(v[:-2]) * root
    raise AssertionError(f"ukjent font-size-enhet: {value!r}")


def _rules_for(css: str, keys: tuple[str, ...]) -> list[tuple[str, dict[str, str]]]:
    found = []
    for sel, body in _iter_rules(css):
        parts = _sel_parts(sel)
        decls = _parse_decls(body)
        if any(p in keys for p in parts) or any(p.startswith(k + "[") for k in keys for p in parts):
            found.append((sel, decls))
    return found


def test_source_strings_font_size_only_line_height_locked():
    assert (
        ".xbadge{display:inline-block;border:1px solid #8b949e;color:#c9d1d9;background:transparent;"
        "border-radius:2px;padding:0 6px;font-size:12px;line-height:17.28px;font-weight:600;"
        "vertical-align:middle;margin-left:6px;white-space:nowrap}"
    ) in L.CSS
    assert "summary .xbadge{line-height:22px}" in L.CSS
    assert "font-size:.72rem" not in L.CSS.split(".xbadge{", 1)[1].split("}", 1)[0]

    assert ".cat small{font-weight:400;font-size:12px;line-height:17.28px;margin-left:3px;opacity:.9}" in S.CSS
    assert "font-size:.72rem" not in S.CSS.split(".cat small{", 1)[1].split("}", 1)[0]

    assert ".tk .fchip{font-size:12px;line-height:11px}" in TL.CSS
    # grunnregelen .fchip (Mine m.fl., ikke i .tk) er uendret
    assert (
        ".fchip{display:inline-block;margin-left:6px;padding:0 6px;border-radius:9px;"
        "background:#3a1418;color:#ff7b72;border:1px solid #f8514966;font-size:.8em;white-space:nowrap}"
    ) in TL.CSS

    # Tickere (#tf-table) allerede 12 px / 16 px via min12 — uendret
    assert (
        "#tf-table tr.rowlink .tn .tk .fchip,#tf-table tr.rowlink .tn .tk .dchip"
        "{font-size:12px!important;line-height:16px}"
    ) in MIN12.CSS


def test_full_css_font_size_at_least_12_and_locked_line_height():
    css = S.full_css()
    for name, keys in SELECTOR_KEYS.items():
        rules = _rules_for(css, keys)
        sized = []
        for sel, decls in rules:
            parts = _sel_parts(sel)
            if not any(p in keys for p in parts):
                continue
            if "font-size" in decls or "font" in decls or "line-height" in decls:
                sized.append((sel, decls))
        assert sized, (name, "ingen regel", rules)
        locked = LOCKED_LH[name]
        got_lh = set()
        for sel, decls in sized:
            parts = _sel_parts(sel)
            # kun nøyaktig-nøkkel (ikke mer spesifikke lister uten font-size)
            if not any(p in keys for p in parts):
                continue
            if "font-size" in decls:
                px = _px(decls["font-size"])
                assert px >= 12, (name, sel, decls["font-size"], px)
            if "line-height" in decls:
                assert decls["line-height"] in locked, (name, sel, decls["line-height"], locked)
                got_lh.add(decls["line-height"])
        assert locked <= got_lh, (name, got_lh, locked)


def test_cat_kjop_still_only_cat_with_small():
    # UxBot målte small i .cat.kjop; bare den kategorien har <small> i CAT_LABEL.
    assert "Kjøp<small>kandidat</small>" in S.CAT_LABEL["kjop"]
    assert "<small>" not in S.CAT_LABEL["hold"]
    assert "<small>" not in S.CAT_LABEL["watch"]
