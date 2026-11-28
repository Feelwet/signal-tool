"""AnalBot/UxBot 28.11 runde 2 (5c): «100 % kontanter» + grunn fra regelloggen; ingen grunn = ingen linje."""
from signaltool import testbooks_page as TB

NAV = "rules_version,date,nav,cash,n_open,usdnok,osebx,spx,w_ose,w_us,bench_index\nrules_v1,2026-11-28,1000000.0,1000000.0,0,9.8,2059.4,7297.4,0,0,100\n"
TCOLS = ",".join(__import__("signaltool.portfolio", fromlist=["T_COLS"]).T_COLS)


def test_ingen_grunn_ingen_linje(tmp_path):
    (tmp_path / "portfolio_nav.csv").write_text(NAV)
    assert TB.cash_line("rules_v1", tmp_path) == ""          # ingen handelslogg (som live 28.11)
    (tmp_path / "portfolio_trades.csv").write_text(TCOLS + "\n")
    assert TB.cash_line("rules_v1", tmp_path) == ""


def test_grunn_fra_loggen(tmp_path):
    from signaltool.portfolio import T_COLS
    (tmp_path / "portfolio_nav.csv").write_text(NAV)
    row = {c: "" for c in T_COLS}
    row.update(rules_version="rules_v1", event="fill", ticker="ABC.OL", side="sell", reason="stopp nådd")
    (tmp_path / "portfolio_trades.csv").write_text(TCOLS + "\n" + ",".join(row[c] for c in T_COLS) + "\n")
    h = TB.cash_line("rules_v1", tmp_path)
    assert "100 % kontanter: stopp nådd" in h and "font-size:13px;line-height:18px;color:var(--mut)" in h


def test_ikke_kontanter_ingen_linje(tmp_path):
    (tmp_path / "portfolio_nav.csv").write_text(NAV.replace("1000000.0,1000000.0", "1000000.0,500000.0"))
    assert TB.cash_line("rules_v1", tmp_path) == ""
