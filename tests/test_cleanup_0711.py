from html import escape
from html.parser import HTMLParser
from signaltool import site, trender, overview as OV, site_intro as I
from signaltool.names import has_ticker

class Visible(HTMLParser):
    def __init__(self):
        super().__init__(); self.depth=0; self.text=[]
    def handle_starttag(self, tag, attrs):
        if tag=='details': self.depth+=1
    def handle_endtag(self, tag):
        if tag=='details': self.depth-=1
    def handle_data(self, text):
        if not self.depth: self.text.append(text)

def sample():
    return {'date':'2026-11-07','tickers':[{'ticker':'EXAMPLE','score':2.4}],
            'oslo_universe_flags':[{'ticker':'A.OL','flags':{'weak_px':'x','high_vol':'y'}},
                                    {'ticker':'B.OL','flags':{'neg_ebit':'z'}}],
            'oslo_flags_meta':{'asof':'2026-11-06'},
            'themes':[{'key':'example','name':'Example','score':3}], 'calendar':[]}

def test_overview_has_one_flag_summary_and_preserved_count_date_and_link():
    h=site.overview_html(sample())
    assert 'Røde flagg (Oslo)' in h and 'href="tickere.html?filter=flagg"' in h
    assert 'av 2' in h
    assert not has_ticker(h, 'A.OL') and not has_ticker(h, 'B.OL')

def test_overview_order_compact_entries_and_untested_score():
    h=site.overview_html(sample())
    assert h.index('<h1>Oversikt</h1>') < h.index('class="kpi-grid"') < h.index('class="pulse"') < h.index('id="ov2-panel"') < h.index('class="below-grid"')
    assert 'rangering, ikke testet mot avkastning' in h
    assert 'id="temascore"' not in h and 'class="ov-bar"' not in h

def test_trend_evidence_and_counterevidence_remain_visible_once():
    d=trender.load();h=trender.html(d);p=Visible();p.feed(h);visible=' '.join(p.text)
    for t in d['trends']:
        claims=t['latest']+[q for c in t['companies'] for q in (c['exposure'],c['limits'])]
        for c in claims:
            assert c['text'] in visible and h.count(escape(c['text'], quote=True))==1
        for chain in t['chain']:
            for k in ('material','component','industry','sector','published','period'):
                assert chain[k] in visible
        for c in t['background']: assert c['text'] not in visible
    assert 'Mangelstatus: Mangler data' in visible
    assert 'Rapportert vekst fra denne utviklingen: Mangler data' in visible
    assert 'Verdsettelse og kursutvikling mot indeks: Mangler data' in visible
    assert 'Inngangskurs er ikke registrert' in visible
    assert 'Tilknytning betyr ikke at selskapet vil tjene mer eller aksjen stige.' in visible
    assert 'Råvareavhengighet dokumenterer ikke økt fortjeneste hos selskapet.' not in h
    assert h.count('<summary>Les dokumentasjonen</summary>')==3

def test_no_nested_usage_frames_and_responsive_constraints_preserved():
    assert '.tr-chain>div{padding:0;background:none;border:0;border-radius:0;' in trender.CSS
    assert '@container(min-width:1000px)' in trender.CSS
    assert 'minmax(0,620fr) minmax(0,356fr)' in trender.CSS
    assert 'gap:24px' in trender.CSS and 'align-items:start' in trender.CSS
    assert 'min-height:44px' in trender.CSS and 'min-height:44px' in OV.CSS
    assert 'margin:0 0 32px' in OV.CSS and 'margin-bottom:24px' in OV.CSS


def test_source_links_have_real_44_by_44_hit_area():
    assert '.tr-page .tr-source a,.tr-page .tr-source-short a,.tr-company h4>a{display:inline-flex;align-items:center;min-width:44px;min-height:44px;' in trender.CSS
    h=trender.html()
    assert 'class="tr-source-short"' in h and '>Kilde</a>' in h
    for t in trender.load()['trends']:
        for c in t['chain']:
            assert c['published'] in h and c['period'] in h


def test_deploy_check_accepts_new_overview_and_requires_themescore_on_themes(tmp_path, monkeypatch):
    import json
    from signaltool import sitecheck as C, theme_maps as TM
    for filename, needles in C.REQUIRED.items():
        (tmp_path/filename).write_text(' '.join(needles))
    actual=site.page('Oversikt',site.overview_html(sample()),0,sample())
    (tmp_path/'index.html').write_text(actual)
    snapf=tmp_path/'snap.json'; snapf.write_text(json.dumps({'date':'2026-11-07','themes':[{'key':'example'}]}))
    (tmp_path/'tema').mkdir()
    for m in TM.MAPS.values(): (tmp_path/'tema'/f"{m['file']}.html").write_text('example')
    (tmp_path/'ticker').mkdir();(tmp_path/'ticker'/'EXAMPLE.html').write_text('example')
    monkeypatch.setattr(C,'log_page_problems',lambda *a:[])
    assert 'Temascore' not in actual
    assert C.check(tmp_path, snapf)==[]
    (tmp_path/'temaer.html').write_text('Temaer')
    assert 'temaer.html: mangler «Temascore»' in C.check(tmp_path, snapf)
    (tmp_path/'temaer.html').write_text('Temaer Temascore')
    (tmp_path/'index.html').write_text(actual.replace('Toppkandidater i dag',''))
    assert 'index.html: mangler «Toppkandidater i dag»' in C.check(tmp_path, snapf)


def test_has_ticker_is_exact():
    assert has_ticker('chg-t">ATEA.OL</span>', "ATEA.OL")
    assert not has_ticker('chg-t">ATEA.OL</span>', "A.OL")
    assert not has_ticker("SCANA.OL", "A.OL") and not has_ticker("SNTIA.OL", "A.OL")
    assert has_ticker("flagg A.OL i teksten", "A.OL")
    from signaltool import ux2 as U
    assert "t.includes(v)" not in U.SEARCH_JS
    assert "tk===v||tk.startsWith(v)" in U.SEARCH_JS
