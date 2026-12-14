"""Slår sammen append-logger når en annen kjøring har pushet i mellomtiden (unngår rebase-konflikt i fremoverloggen).
Bruk: python -m signaltool.logmerge <vår_kopi> <origin_kopi> <ut> . CSV med date,ticker først: nøkkel (kol 1, kol 2), vår rad vinner
(nyeste kjøring). Annet (jsonl): union av linjer, origin-rekkefølge først. Ingen rader fjernes eller fylles inn."""
import sys


def merge(ours: str, theirs: str, path_hint: str) -> str:
    a, b = ours.splitlines(), theirs.splitlines()
    if path_hint.endswith("tema_match_sjekk.csv"):   # AnalBot 04.11: append-only, origin-radene endres aldri; bare nye linjer legges til
        have = set(b)
        return "\n".join(b + [l for l in a[1 if b else 0:] if l and l not in have and not have.add(l)]) + "\n"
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
              ("logs/portfolio_hoy_risiko_v1_trades.csv", "logs/portfolio_hoy_risiko_v1_nav.csv"),
              ("logs/portfolio_kontroll_tilfeldig_v1_trades.csv", "logs/portfolio_kontroll_tilfeldig_v1_nav.csv")]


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
