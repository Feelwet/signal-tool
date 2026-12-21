"""R7 02.12 (UxBot 11:10): 11/11,5 px → minst 12 px på tickersidens kildelinje, prisgraf, .info, ⓘ i .ri og .evb.
Linjehøydene er de målte verdiene fra før endringen (låst i px der de tidligere fulgte font-size)."""
from __future__ import annotations

import re

from signaltool import evidens as EV
from signaltool import nokkeltall as NK
from signaltool import pricechart as PC
from signaltool import site as S
from signaltool import site_layout as L
from signaltool import site_sources as SS
from signaltool import since as SN

# Målte computed line-height før r7 (VAR.OL, Playwright, 6867b92).
# .pcs: 16.5 px ved 1280 (arv 1.5), 13.2 px ved 390 (media line-height:1.2).
# .spk .ri arver 24 px fra nøkkeltallverdien; ikke satt i egen regel.
LOCKED_LH = {
    ".src-line": {"14px"},
    ".pcy-tk": {"16px"},
    ".pcx-tk": {"16px"},
    ".pcs": {"16.5px", "13.2px"},
    ".info": {"11px"},
    ".spk .ri": set(),  # ingen egen line-height; arver 24 px
    ".evb": {"17.28px"},
}

# Selektor-nøkkel i regelen (kan stå i en kommaseparert liste).
SELECTOR_KEYS = {
    ".src-line": (".src-line",),
    ".pcy-tk": (".pcy-tk",),
    ".pcx-tk": (".pcx-tk",),
    ".pcs": (".pcs",),
    ".info": (".info",),
    ".spk .ri": (".spk .ri",),
    ".evb": (".evb",),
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
        # skip leftover close braces / whitespace from previous @media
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
        # font: 600 12px/11px system-ui   or  16px/1.5 system-ui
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
        if any(k in parts for k in keys):
            # hopp over mer spesifikke varianter som .pcml[hidden] eller .src-line.src-bad
            # hvis nøkkelen selv er i listen (f.eks. ".pcml" i ".pcml[hidden]" er en annen part)
            decls = _parse_decls(body)
            if any(k == p or p.startswith(k + ".") or p.startswith(k + ":") or p.startswith(k + "[") for k in keys for p in parts):
                # bare ta med når selektordelen er nøyaktig nøkkelen (ikke .src-line.src-bad som egen part uten font-size)
                if any(p in keys for p in parts) or any(p.startswith(k + "[") for k in keys for p in parts):
                    found.append((sel, decls))
    return found


def test_source_strings_font_size_only_line_height_locked():
    assert ".src-line{margin:0 0 4px;font-size:12px;line-height:14px;color:#8b949e}" in SS.CSS
    assert "font-size:11px" not in SS.CSS or ".src-line{margin:0 0 4px;font-size:11px" not in SS.CSS
    assert ".src-line{margin:0 0 4px;font-size:11px" not in SS.CSS

    assert ".pcy-tk{position:absolute;right:4px;transform:translateY(-50%);font-size:12px;line-height:16px;color:#94a3b8;font-variant-numeric:tabular-nums;white-space:nowrap}" in PC.CSS
    assert ".pcx-tk{position:absolute;top:4px;transform:translateX(-50%);font-size:12px;line-height:16px;color:#94a3b8;font-variant-numeric:tabular-nums;white-space:nowrap}" in PC.CSS
    assert ".pcs{font-size:12px;margin:4px 0 0;line-height:16.5px;text-align:right}" in PC.CSS
    assert ".pcs{font-size:12px;margin:4px 0 0;line-height:13.2px}" in PC.CSS
    assert "font-size:11px" not in PC.CSS

    assert "font:600 12px/11px system-ui" in L.CSS
    assert ".info{" in L.CSS and "font:600 11px/1 system-ui" not in L.CSS.split(".info{", 1)[1].split("}", 1)[0]
    # trykkflate: 16 px boks + inset -15 px uendret
    assert ".info::after{content:\"\";position:absolute;inset:-15px}" in L.CSS
    assert "width:16px;height:16px" in L.CSS.split(".info{", 1)[1].split("}", 1)[0]

    evb = EV.CSS.split(".evb{", 1)[1].split("}", 1)[0]
    assert "font-size:12px" in evb and "line-height:17.28px" in evb
    assert "font-size:.72rem" not in evb

    assert ".spk .ri{font-size:12px}" in NK.CSS
    assert ".spk .ri{font-size:11px}" not in NK.CSS

    # .ri trykkflate 44 px uendret
    assert ".ri{min-width:44px;min-height:44px;" in SN.CSS


def test_full_css_font_size_at_least_12_and_locked_line_height():
    css = S.full_css()
    for name, keys in SELECTOR_KEYS.items():
        rules = _rules_for(css, keys)
        # minst én regel med font-size for selve selektoren (ikke bare [hidden] / .src-bad)
        sized = []
        for sel, decls in rules:
            parts = _sel_parts(sel)
            if not any(p in keys for p in parts):
                continue
            if "font-size" in decls or "font" in decls:
                sized.append((sel, decls))
        assert sized, (name, "ingen font-size-regel", rules)
        for sel, decls in sized:
            assert "font-size" in decls, (name, sel, decls)
            px = _px(decls["font-size"])
            assert px >= 12, (name, sel, decls["font-size"], px)
            locked = LOCKED_LH[name]
            if locked:
                assert "line-height" in decls, (name, sel, "mangler låst line-height", decls)
                assert decls["line-height"] in locked, (name, sel, decls["line-height"], locked)
            elif "line-height" in decls:
                raise AssertionError(f"{name} skulle ikke sette line-height, fikk {decls['line-height']}")
        # alle line-height-verdier som er satt på nøyaktig-nøkkel-regler må være i locked-settet
        if locked:
            got = {decls["line-height"] for sel, decls in sized if "line-height" in decls}
            assert got == locked, (name, got, locked)
