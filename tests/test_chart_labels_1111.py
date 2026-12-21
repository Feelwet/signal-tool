"""UxBot 22.12: vertikale kant-etiketter fjernet fra kursgrafen; popover for bånd og papirhandler holder seg alltid innenfor [0, W]."""
import json
import shutil
import subprocess

import pytest

from signaltool import pricechart as PC
from tests.test_ov_changes_1111 import _write, _nvda_like
from signaltool import ov_changes as C

NODE = shutil.which("node")


def _nv_html(tmp_path):
    p = _write(tmp_path, [(d, "NV") for d in ("2026-09-27", "2026-09-28", "2026-10-13", "2026-10-27", "2026-11-06", "2026-11-10")]
               + [(d, "X") for d in ("2026-09-27", "2026-09-28", "2026-10-12", "2026-10-13", "2026-10-18", "2026-10-27", "2026-10-29",
                                    "2026-11-06", "2026-11-07", "2026-11-10")])
    ps = C.ticker_periods("NV", p, tmp_path / "x.csv", None)
    return PC.html("NV", _nvda_like(), None, "2026-11-10", ps), ps


def test_no_vertical_edge_labels_and_clean_right_axis(tmp_path):
    css = PC.CSS
    assert ".pcp{position:relative;overflow-x:clip}" in css
    assert "grid-template-columns:minmax(0,1fr) 60px" in css
    assert "grid-template-columns:minmax(0,1fr) 50px" in css
    assert ".pcmk" not in css and ".pcml" not in css
    h, _ = _nv_html(tmp_path)
    assert 'class="pcmk' not in h
    assert 'class="hi"' not in h and 'class="lo"' not in h
    assert 'class="pcy"' in h and 'class="pcx"' in h


def _tip_node(W, x, kind="pcpb", tw=260):
    """pcTip med falske DOM-objekter: grafboks [0, W], markør på x, tips med naturlig bredde tw."""
    ew = 24 if kind == "pcpb" else 80
    js = PC.TIP_JS + f"""
const P={{getBoundingClientRect:()=>({{left:0,width:{W}}})}};
const t={{style:{{}},getBoundingClientRect:()=>({{width:Math.min({tw},parseFloat(t.style.maxWidth)||{tw})}})}};
const el={{querySelector:()=>t,closest:()=>P,classList:{{contains:k=>k==="{kind}"}},getBoundingClientRect:()=>({{left:{x}-{ew/2},width:{ew}}})}};
pcTip({{currentTarget:el}});const L=({x}-{ew/2})+parseFloat(t.style.left),w=Math.min({tw},parseFloat(t.style.maxWidth));
process.stdout.write(JSON.stringify({{L:L,R:L+w,mw:t.style.maxWidth}}))"""
    return json.loads(subprocess.check_output([NODE, "-e", js], text=True))


@pytest.mark.skipif(not NODE, reason="node mangler")
@pytest.mark.parametrize("W", [320, 1156])
@pytest.mark.parametrize("frac", [0.0, 0.3, 0.85, 0.99, 1.0])
@pytest.mark.parametrize("kind", ["pcpb", "pcbd"])
def test_tooltip_never_outside_chart_box(W, frac, kind):
    """Popover maks 260 px (papirhandler) / 240 px (bånd); aldri utenfor grafboksen [0, W]."""
    lim = 260 if kind == "pcpb" else 240
    r = _tip_node(W, W * frac, kind, tw=lim)
    assert r["mw"] == f"{min(lim, W)}px"
    assert -1e-6 <= r["L"] and r["R"] <= W + 1e-6


def test_tooltip_css_and_hit_area(tmp_path):
    css = PC.CSS
    assert "max-width:240px;white-space:pre-line;overflow-wrap:anywhere" in css
    assert ".pcpb .tip{max-width:260px}" in css
    assert ".pcpb{width:44px;height:44px;margin:-22px 0 0 -22px}" in css
    assert "z-index:1" in css.split(".pcbd{")[1].split("}")[0]
    h, _ = _nv_html(tmp_path)
    assert 'addEventListener("pointerenter",pcTip)' in h and 'addEventListener("focus",pcTip)' in h
