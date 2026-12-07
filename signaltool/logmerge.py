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


def continues(ours: str, origin: str) -> bool:
    """Er `ours` en lovlig fortsettelse av `origin` for en bare-tillegg-logg? (AnalBot 07.12, bruk: papirbøkenes portfolio_*-filer)
    1) ours = origin + nye rader (byte-prefiks, som før), eller
    2) samme kolonner, minst like mange rader, og hver origin-rad er uendret, bortsett fra NAV-rader der origin hadde tom nav (eller manglende kurs, se under)
       (ventende sluttkurs/kurs, eller i nytt format manglende usdnok/osebx/spx/bench_index: raden markerer bare at kjøringen er gjort). Nattkjøringen fyller dem inn neste dag (portfolio._write_nav_row);
       uten denne regelen ble hver slik fylling et «ikke prefiks» og hele nattens rader ble kastet. Samme dato/nøkkel (kol 1-2) kreves.
    Rader med nav, fills og andre rader endres aldri."""
    import csv, io
    if ours.startswith(origin):
        return True
    a, b = list(csv.reader(io.StringIO(ours))), list(csv.reader(io.StringIO(origin)))
    if not a or not b or a[0] != b[0] or len(a) < len(b) or "nav" not in a[0]:
        return False
    i_nav = a[0].index("nav")
    # «ventende» origin-rad: tom nav, eller (nytt format med fx_kilde) manglende Norges Bank-kurs/sluttkurs/bench_index (portfolio.complete_row)
    need = [a[0].index(k) for k in ("usdnok", "osebx", "spx", "bench_index") if k in a[0]] if "fx_kilde" in a[0] else []
    pending = lambda r: len(r) == len(a[0]) and (r[i_nav] == "" or any(r[i] == "" for i in need))
    for ra, rb in zip(a[1:], b[1:]):
        if ra == rb:
            continue
        if not (pending(rb) and ra[:2] == rb[:2]):
            return False
    return True


if __name__ == "__main__":
    if sys.argv[1] == "--continues":      # exit 0 når <ours> er en lovlig fortsettelse av <origin> (brukes i nightly.yml)
        sys.exit(0 if continues(open(sys.argv[2], newline="").read(), open(sys.argv[3], newline="").read()) else 1)
    o, t, out = sys.argv[1:4]
    open(out, "w").write(merge(open(o).read(), open(t).read(), out))
