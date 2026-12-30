"""Slår sammen append-logger når en annen kjøring har pushet i mellomtiden (unngår rebase-konflikt i fremoverloggen).
Bruk: python -m signaltool.logmerge <vår_kopi> <origin_kopi> <ut> . CSV med date,ticker først: nøkkel (kol 1, kol 2), vår rad vinner
(nyeste kjøring). Annet (jsonl): union av linjer, origin-rekkefølge først. Ingen rader fjernes eller fylles inn."""
import sys


def merge(ours: str, theirs: str, path_hint: str) -> str:
    a, b = ours.splitlines(), theirs.splitlines()
    if path_hint.replace(chr(92), "/").split("/")[-1] == "flyt_varsel.csv":
        # Tilstandsfil: nyeste gyldige telling vinner. En feil her skal ikke stoppe lagring av de andre loggene.
        import csv as _csv, io as _io
        from datetime import datetime as _dt

        def _state(text):
            try:
                rows = list(_csv.DictReader(_io.StringIO(text)))
                if len(rows) == 1 and rows[0].get("key") == "flyt" and int(rows[0]["count"]) >= 0:
                    at = _dt.fromisoformat(rows[0]["checked_at"])
                    if at.tzinfo is not None:
                        return at
            except Exception:
                pass
            return None

        mine, other = _state(ours), _state(theirs)
        if mine is not None and (other is None or mine >= other):
            return ours
        if other is not None:
            return theirs
        return ""
    if path_hint.endswith("tema_match_sjekk.csv"):   # AnalBot 04.11: append-only, origin-radene endres aldri; bare nye linjer legges til
        have = set(b)
        return "\n".join(b + [l for l in a[1 if b else 0:] if l and l not in have and not have.add(l)]) + "\n"
    if path_hint.endswith("store_bevegelser.csv") or path_hint.endswith("spor_grunnrate.csv"):   # DEL A: append-only, nøkkel kol 1-3, origin-radene endres aldri
        if a and b and a[0] != b[0] and a[0].startswith(b[0] + ","):
            extra = "," * (a[0].count(",") - b[0].count(","))
            b = [a[0]] + [l + extra if l else l for l in b[1:]]
        key = lambda l: tuple(l.split(",")[:3])
        have = {key(l) for l in b[1:] if l}
        return "\n".join(b + [l for l in a[1 if b else 0:] if l and key(l) not in have and not have.add(key(l))]) + "\n"
    if path_hint.endswith("hypoteser.csv"):   # append-only, nøkkel id (kol 1); origin-radene endres aldri, bare nye id-er legges til
        import csv as _csv, io as _io
        def _rows(lines):
            return list(_csv.reader(_io.StringIO("\n".join(lines))))
        rb = _rows(b)
        have = {r[0] for r in rb[1:] if r}
        add = [r for r in _rows(a[1:] if a else []) if r and r[0] not in have and not have.add(r[0])]
        # origin-linjene beholdes byte for byte; nye rader legges til som de står i vår kopi
        ids = {r[0] for r in add}
        extra = [l for l in a[1:] if l and next(iter(_csv.reader([l])), [""])[0] in ids]
        base = b if b else a[:1]
        return "\n".join(base + extra) + "\n"
    if path_hint.endswith("laerdom.csv"):   # append-only, nøkkel (dato, bot, kilde); origin-radene endres aldri
        import csv as _csv
        def _k(line: str) -> tuple[str, str, str]:
            r = next(iter(_csv.reader([line])), [])
            return (r[0] if len(r) > 0 else "", r[1] if len(r) > 1 else "", r[3] if len(r) > 3 else "")
        have = {_k(l) for l in b[1:] if l}
        return "\n".join(b + [l for l in a[1 if b else 0:] if l and _k(l) not in have and not have.add(_k(l))]) + "\n"
    if any(path_hint.endswith(n) for n in ("spaadom.csv", "spaadom_utfall.csv")):   # append-only; origin-radene endres aldri
        if a and b and a[0] != b[0] and a[0].startswith(b[0] + ","):
            extra = "," * (a[0].count(",") - b[0].count(","))
            b = [a[0]] + [l + extra if l else l for l in b[1:]]
        key = lambda l: tuple(l.split(",")[:2])
        have = {key(l) for l in b[1:] if l}
        return "\n".join(b + [l for l in a[1 if b else 0:] if l and key(l) not in have and not have.add(key(l))]) + "\n"
    if path_hint.endswith("utvanning_fwd.csv"):   # H010 fremoverlogg: append-only, nøkkel (radtype, D, ticker); origin-radene endres aldri
        key = lambda l: tuple(l.split(",")[:3])
        have = {key(l) for l in b[1:] if l}
        return "\n".join(b + [l for l in a[1 if b else 0:] if l and key(l) not in have and not have.add(key(l))]) + "\n"
    if path_hint.endswith("merker_logg.csv"):   # AnalBot 02.12: append-only, origin-radene endres aldri (heller ikke ved lik date,ticker); bare nye (date,ticker) legges til
        key = lambda l: tuple(l.split(",")[:2])
        have = {key(l) for l in b[1:] if l}
        return "\n".join(b + [l for l in a[1 if b else 0:] if l and key(l) not in have and not have.add(key(l))]) + "\n"
    if path_hint.endswith(".csv") and a and b and a[0] != b[0] and "run_id" in a[0].split(","):
        return ours if ours.endswith("\n") else ours + "\n"   # første gang med nye kolonner: vår migrerte fil er et overmengde
    if path_hint.endswith(".csv") and a and b and a[0] != b[0] and a[0].startswith(b[0] + ","):
        # ny kolonne lagt til på slutten (f.eks. rangert 27.10): origin-radene får tomme felt, verdiene endres ikke
        extra = "," * (a[0].count(",") - b[0].count(","))
        b = [a[0]] + [l + extra if l else l for l in b[1:]]
    if path_hint.endswith(".csv") and a and b and a[0] == b[0]:
        head = a[0]
        if "run_id" in head.split(","):   # append-logger per kjøring: alle rader beholdes (union)
            have = set(b)
            return "\n".join(b + [l for l in a if l and l not in have and not have.add(l)]) + "\n"
        key = lambda l: tuple(l.split(",")[:2])
        mine = {key(l): l for l in a[1:] if l}
        out, seen = [head], set()
        for l in b[1:]:
            if not l:
                continue
            k = key(l)
            out.append(mine.get(k, l)); seen.add(k)
        out += [l for l in a[1:] if l and key(l) not in seen and not seen.add(key(l))]
        return "\n".join(out) + "\n"
    have = set(b)
    return "\n".join(b + [l for l in a if l not in have and not have.add(l)]) + "\n"


def _read_csv(text: str):
    import csv, io
    return list(csv.reader(io.StringIO(text)))


def continues(ours: str, origin: str, origin_trades: str | None = None) -> bool:
    """Er `ours` en lovlig fortsettelse av `origin` for en bare-tillegg-logg? (AnalBot 07.12, bruk: papirbøkenes portfolio_*-filer)
    1) ours = origin + nye rader (byte-prefiks, som før), eller
    2) samme kolonner, minst like mange rader, og hver origin-rad er uendret, bortsett fra NAV-rader som er ventende i origin:
       - origin hadde tom nav (eller i nytt format manglende usdnok/osebx/spx/bench_index: raden markerer bare at kjøringen er gjort), eller
       - (variant A) bokas origin-trades har en ufylt ordre med fylldato til og med raddatoen (`origin_trades`, bokas trades-logg).
    Endrede endelige rader (nav fylt og alle ordrer med fylldato <= raddato fylt) avvises. Filer uten nav-kolonne (trades) godtas
    bare som byte-prefiks. Samme dato/nøkkel (kol 1-2) kreves."""
    if ours.startswith(origin):
        return True
    a, b = _read_csv(ours), _read_csv(origin)
    if a and b and a[0] == b[0] == ["date", "book", "kind", "tickers", "n_open", "nav_v0"]:
        return True   # portfolio_nav_flags.csv: tilstandsfil for ventende/manglende NAV (flagg legges til ved tom nav og fjernes når raden fylles)
    if not a or not b or a[0] != b[0] or len(a) < len(b) or "nav" not in a[0]:
        return False
    i_nav = a[0].index("nav")
    # «ventende» origin-rad: tom nav, eller (nytt format med fx_kilde) manglende Norges Bank-kurs/sluttkurs/bench_index (portfolio.complete_row)
    need = [a[0].index(k) for k in ("usdnok", "osebx", "spx", "bench_index") if k in a[0]] if "fx_kilde" in a[0] else []
    pending = lambda r: len(r) == len(a[0]) and (r[i_nav] == "" or any(r[i] == "" for i in need))
    due_dates = _due_fill_dates(origin_trades) if origin_trades is not None else []
    i_date = a[0].index("date") if "date" in a[0] else 1
    for ra, rb in zip(a[1:], b[1:]):
        if ra == rb:
            continue
        orders_due = len(rb) > i_date and any(fd <= rb[i_date] for fd in due_dates)
        if not ((pending(rb) or orders_due) and ra[:2] == rb[:2]):
            return False
    return True


def _due_fill_dates(trades_text: str) -> list[str]:
    """Fylldatoer for ufylte ordrer i en trades-logg (portfolio.order_fill_date)."""
    import csv, io
    from . import portfolio as P
    rows = list(csv.DictReader(io.StringIO(trades_text)))
    return sorted(P.order_fill_date(o) for o in P.unfilled_orders(rows))


# Bok -> (trades, nav). rules_v1 (portfolio_trades.csv) finnes ikke i repoet; tas med bare hvis filen finnes.
BOOK_PAIRS = [("logs/portfolio_trades.csv", "logs/portfolio_nav.csv"),
              ("logs/portfolio_signal_stoploss_v1_trades.csv", "logs/portfolio_signal_stoploss_v1_nav.csv"),
              ("logs/portfolio_hypotese1_v1_trades.csv", "logs/portfolio_hypotese1_v1_nav.csv"),
              ("logs/portfolio_hoy_risiko_v1_trades.csv", "logs/portfolio_hoy_risiko_v1_nav.csv"),
              ("logs/portfolio_kontroll_tilfeldig_v1_trades.csv", "logs/portfolio_kontroll_tilfeldig_v1_nav.csv"),
              ("logs/portfolio_pead_us_v1_trades.csv", "logs/portfolio_pead_us_v1_nav.csv")]


def trades_continues(ours: bytes, origin: bytes) -> bool:
    """Trades-logg: lovlig fortsettelse når origin-headeren har fått kolonnen fx_kilde lagt til på slutten (AnalBot 14.12) og ellers bare nye
    rader er lagt til. Origin-radene skal være uendret (sammenlignet uten den nye kolonnen). Uten kolonneendring gjelder byte-prefiks."""
    o, g = ours.decode("utf-8").split("\n"), origin.decode("utf-8").split("\n")
    strip = lambda l: l[:-1] if l.endswith("\r") else l
    oh, gh = strip(o[0]), strip(g[0])
    if oh != gh + ",fx_kilde":
        return False
    g_rows = [strip(l) for l in g[1:] if strip(l)]
    o_rows = [strip(l) for l in o[1:] if strip(l)]
    if len(o_rows) < len(g_rows):
        return False
    # origin-rad uten ny kolonne: lik vår rad uten siste felt (fx_kilde)
    return all(a.rsplit(",", 1)[0] == b for a, b in zip(o_rows, g_rows))


CORR_LOG = "portfolio_fill_rettelser.csv"


def _csv_rows(data: bytes):
    import csv, io
    rows = list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))
    return (rows[0], rows[1:]) if rows else ([], [])


def _align(header: list[str], rows: list[list[str]], want: list[str]) -> list[list[str]] | None:
    """Rader med kolonnene `want` (manglende kolonner = tomme). None hvis header har kolonner som ikke finnes i `want`."""
    if any(h not in want for h in header):
        return None
    idx = [want.index(h) for h in header]
    out = []
    for r in rows:
        x = [""] * len(want)
        for i, j in enumerate(idx):
            if i < len(r):
                x[j] = r[i]
        out.append(x)
    return out


def apply_corrections(ours: bytes, origin: bytes, corr_rows: list[dict], fname: str, kind: str) -> bytes | None:
    """Overstyring etter rettelsesloggen (AnalBot 14.12): hvis nattkjøringen med gammel kode har skrevet origin før vår rettelse,
    skal de rettede radene (nav og trades 03.–11.12) vinne over origin-versjonen.
    En origin-rad overstyres bare når ALLE disse holder:
      - raden (nøkkel = order_id for trades, dato for nav) står i rettelsesloggen for denne fila,
      - origin-radens verdier i de rettede feltene er nøyaktig de gamle verdiene («old») i rettelsesloggen,
      - vår rad har nøyaktig de nye verdiene («new»),
      - alle andre felt er like i origin og hos oss.
    Alle andre origin-rader må være like våre (ellers ingen overstyring: None). Rader som bare finnes hos oss (nye) beholdes fra oss;
    rader som bare finnes i origin beholdes fra origin. Resultatet har vår header (fx_kilde-kolonnen)."""
    oh, orows = _csv_rows(ours)
    gh, grows = _csv_rows(origin)
    if not oh or not gh:
        return None
    g_al = _align(gh, grows, oh)
    if g_al is None:
        return None
    key_i = oh.index("order_id") if kind == "trades" else oh.index("date")
    ev_i = oh.index("event") if kind == "trades" and "event" in oh else None
    log = {}
    for c in corr_rows:
        if c.get("file") == fname:
            # kjede av rettelser: origin kan ha en hvilken som helst tidligere verdi («old»), vår rad skal ha siste «new»
            prev = log.setdefault(c["key"], {}).get(c["field"])
            log[c["key"]][c["field"]] = ((prev[0] if prev else set()) | {c["old"]}, c["new"])
    if not log:
        return None
    kname = lambda r: (r[key_i], r[ev_i] if ev_i is not None else "")
    omap = {kname(r): r for r in orows}
    out, overridden = [], 0
    seen = set()
    for g in g_al:
        k = kname(g)
        seen.add(k)
        o = omap.get(k)
        if o is None:
            out.append(g)                                   # bare i origin: beholdes
            continue
        if o == g:
            out.append(o)
            continue
        fields = dict(log.get(k[0]) or {})
        if ev_i is not None and k[1] != "fill":
            return None
        if kind == "nav" and "nav" in oh and g[oh.index("nav")] == "" and o[oh.index("nav")] != "":
            fields = None                                   # ventende origin-rad (tom nav): vår fylte rad vinner, som continues() alt tillater
        elif not fields:
            return None
        if fields is not None:
            for i, col in enumerate(oh):
                if col == "fx_kilde" and g[i] == "":
                    continue                                # kolonnen fantes ikke i origin (lagt til 14.12)
                if col in fields:
                    old, new = fields[col]
                    if (g[i] not in old and g[i] != o[i]) or o[i] != new:   # origin: en tidligere verdi, eller allerede vår (rettet) verdi
                        return None
                elif g[i] != o[i]:
                    return None
        out.append(o)
        overridden += 1
    if not overridden:
        return None
    import csv, io
    lt = "\r\n" if b"\r\n" in ours else "\n"
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator=lt)
    w.writerow(oh)
    w.writerows(out + [r for r in orows if kname(r) not in seen])
    return buf.getvalue().encode("utf-8")


def _corr_rows(dirs) -> list[dict]:
    import csv
    from pathlib import Path
    for d in dirs:
        p = Path(d) / CORR_LOG
        if p.exists():
            with p.open(newline="") as f:
                return list(csv.DictReader(f))
    return []


def _prefix_bytes(ours: bytes, origin: bytes) -> bool:
    return ours.startswith(origin)


def resolve_books(ours_dir, origin_dir, logs_dir) -> list[str]:
    """Nattkjøringens sammenslåing per bok (variant A): trades og nav for samme bok avgjøres sammen.
    For hver bok: nav godtas når den er en lovlig fortsettelse av origin-nav (ventende rader, også rader med ufylte ordrer i
    origin-trades, kan endres). Trades godtas bare som byte-prefiks av origin-trades. Avvises én av dem, beholdes origin for
    BEGGE (koblet), så trades aldri slipper gjennom uten sin nav og omvendt. Arbeidskopien i logs_dir skrives med resultatet."""
    from pathlib import Path
    ours_dir, origin_dir, logs_dir = Path(ours_dir), Path(origin_dir), Path(logs_dir)
    msgs = []
    corr_rows = _corr_rows([ours_dir, logs_dir, origin_dir])
    for tname, nname in BOOK_PAIRS:
        tn, nn = Path(tname).name, Path(nname).name
        ot, gt, wt = ours_dir / tn, origin_dir / tn, logs_dir / tn
        on, gn, wn = ours_dir / nn, origin_dir / nn, logs_dir / nn
        nav_ok = trades_ok = True
        if on.exists() and gn.exists():
            gtr = gt.read_bytes().decode("utf-8") if gt.exists() else ""
            nav_ok = continues(on.read_bytes().decode("utf-8"), gn.read_bytes().decode("utf-8"), origin_trades=gtr)
        if ot.exists() and gt.exists():
            trades_ok = ot.read_bytes().startswith(gt.read_bytes()) or trades_continues(ot.read_bytes(), gt.read_bytes())
        if not (nav_ok and trades_ok) and corr_rows and on.exists() and gn.exists() and ot.exists() and gt.exists():
            # rettede rader (rettelsesloggen) vinner over origin-versjonen fra en kjøring med gammel kode; ellers beholdes origin
            mt = apply_corrections(ot.read_bytes(), gt.read_bytes(), corr_rows, tn, "trades")
            mn = apply_corrections(on.read_bytes(), gn.read_bytes(), corr_rows, nn, "nav")
            t_same = ot.read_bytes() == gt.read_bytes() or gt.read_bytes().startswith(ot.read_bytes())
            n_same = on.read_bytes() == gn.read_bytes()
            if (mt is not None or trades_ok or t_same) and (mn is not None or nav_ok or n_same) and (mt is not None or mn is not None):
                wt.write_bytes(mt if mt is not None else (ot.read_bytes() if trades_ok else gt.read_bytes()))
                wn.write_bytes(mn if mn is not None else (on.read_bytes() if nav_ok else gn.read_bytes()))
                msgs.append(f"{nn} + {tn}: rettede rader fra rettelsesloggen overstyrer origin")
                continue
        if nav_ok and trades_ok:
            if on.exists():
                wn.write_bytes(on.read_bytes())
            if ot.exists():
                wt.write_bytes(ot.read_bytes())
            continue
        why = []
        if not nav_ok:
            why.append("nav endrer endelig origin-rad")
        if not trades_ok:
            why.append("trades er ikke et tillegg til origin")
        msgs.append(f"{nn} + {tn}: {', '.join(why)} – origin beholdes for begge (koblet)")
        if gn.exists():
            wn.write_bytes(gn.read_bytes())
        if gt.exists():
            wt.write_bytes(gt.read_bytes())
    return msgs


if __name__ == "__main__":
    if sys.argv[1] == "--continues":      # exit 0 når <ours> er en lovlig fortsettelse av <origin> (brukes i nightly.yml)
        # valgfritt 4. argument: bokas origin-trades (ufylte ordrer gjør NAV-rader ventende)
        otr = open(sys.argv[4], newline="").read() if len(sys.argv) > 4 else None
        sys.exit(0 if continues(open(sys.argv[2], newline="").read(), open(sys.argv[3], newline="").read(), origin_trades=otr) else 1)
    if sys.argv[1] == "--books":          # python -m signaltool.logmerge --books <vår_kopi_dir> <origin_dir> <logs_dir>
        for m in resolve_books(*sys.argv[2:5]):
            print("::warning::" + m)
        sys.exit(0)
    o, t, out = sys.argv[1:4]
    open(out, "w").write(merge(open(o).read(), open(t).read(), out))
