"""Regresjonstest: skjulte rader i #tf-table må ha display:none!important over display:grid!important (nav0612)."""
from signaltool import nav0612


def test_hidden_rowlink_overrides_grid_important():
    rule = f"{nav0612._R}[hidden]{{display:none!important}}"
    assert rule in nav0612.CSS
    assert nav0612.CSS.index(f"{nav0612._R}{{position:relative!important;display:grid!important") < nav0612.CSS.index(rule)
