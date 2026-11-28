"""Oslo Børs Newsweb announcements via the public JSON API behind newsweb.oslobors.no (no key).
The list endpoint caps results (~600), so we query in 5-day windows. Rate: 1 req/s."""
from __future__ import annotations
import re
from datetime import date, timedelta
import pandas as pd
from .. import http

API = "https://api3.oslo.oslobors.no/v1/newsreader/list"
MSG_URL = "https://newsweb.oslobors.no/message/{}"
# same exclusions as the contract backtest (signaltool/backtest/oslo_events.py): share awards, legal disputes, calendars ...
NOT_CONTRACT = re.compile(r"share related|share award|aksje|option|opsjon|incentive|legal|proceeding|terminat|cancel|dispute|arbitrat|lawsuit|søksmål|"
                          r"financial calendar|presentation|webcast|invitation|buy-?back", re.I)
CONTRACT_WORDS = ["contract", "kontrakt", "order", "award", "framework agreement", "rammeavtale", "letter of intent"]
# AnalBot 28.11 (1a): kontantbud, tilbud, tvangsinnløsning og pliktig tilbud er «Bud/oppkjøp», ikke kontrakt (0 poeng),
# både for budgiver og målselskap. Gjelder titler som ellers ville vært «Kontrakter».
BID = re.compile(r"purchase order for (all )?(the )?shares|cash purchase order|\boffer\b|tender offer|takeover|kontantbud|\bbud\b|"
                 r"\btilbud\b|tilbudet|compulsory acquisition|tvangsinnl|mandatory offer|pliktig tilbud|squeeze-?out", re.I)
BID_LABEL = "Bud/oppkjøp"


# AnalBot 28.11 runde 3 (1): disse titlene er IKKE «Kontrakter» (selskapet er selv kjøper, eller det er en kvartalsrapport).
SELF_BUYER = re.compile(r"\bplaces? (an |a )?order with\b|\bplaced (an |a )?order with\b|\bnewbuildings? ordered\b|"
                        r"\b(vessels?|ships?|rigs?|units?) ordered\b|\bordered (a |an |new |two |three |four |five |six )?(\w+ ){0,3}(vessels?|ships?|newbuild\w*|rigs?|plants?|facilit\w+)\b|"
                        r"\bplasserer ordre hos\b|\bbestiller\b", re.I)
QUARTERLY = re.compile(r"\bQ[1-4]\s*20\d\d\b", re.I)
REASON_SELF = "selskapet er selv kjøper (egen bestilling)"
REASON_Q = "kvartalsrapport (Q[1-4] 20xx)"
REASON_TWIN = "norsk/engelsk utgave av samme melding (telles én gang)"
TWIN_SECONDS = 300


def _nums(text: str) -> list[str]:
    return sorted(re.findall(r"\d+(?:[.,]\d+)?", text or ""))


def same_content(a: str, b: str, min_numbers: int = 3, min_share: float = 0.8) -> bool:
    """Norsk og engelsk utgave av samme melding har de samme tallene (beløp, MW, år, datoer); minst 80 % av den korteste tallmengden
    må finnes i begge (en utgave kan ha ekstra kontakttall). Uten tekst eller for få tall: ikke samme."""
    na, nb = _nums(a), _nums(b)
    if len(na) < min_numbers or len(nb) < min_numbers:
        return False
    # tallformat skiller seg mellom språk (1.5 / 1,5): sammenlign sifferstrenger
    sa, sb = {x.replace(",", ".") for x in na}, {x.replace(",", ".") for x in nb}
    return len(sa & sb) / max(min(len(sa), len(sb)), 1) >= min_share   # den ene utgaven kan ha ekstra kontakttall


def mark_contracts(df: pd.DataFrame, body_fn=None) -> pd.DataFrame:
    """Rydder kontraktsflagget: tar ut egne bestillinger og kvartalsrapporter, slår sammen språktvillinger (samme utsteder, samme dag,
    publisert innen 5 min, samme innhold). Setter kolonnene `excluded_reason` og `twin_of`. Idempotent (regner fra grunnflagget)."""
    if df is None or df.empty or "title" not in df.columns:
        return df
    if "contract" not in df.columns:
        df = mark_bids(df)
    base = df["contract"].copy()
    if "contract_raw" in df.columns:
        base = df["contract_raw"].copy()
    df["contract_raw"] = base
    t = df["title"].fillna("")
    self_b = t.apply(lambda x: bool(SELF_BUYER.search(x)))
    qrep = t.apply(lambda x: bool(QUARTERLY.search(x)))
    df["excluded_reason"] = ""
    df.loc[base & self_b, "excluded_reason"] = REASON_SELF
    df.loc[base & ~self_b & qrep, "excluded_reason"] = REASON_Q
    df["twin_of"] = None
    live = base & (df["excluded_reason"] == "")
    if body_fn is not None and live.any():
        d = df[live].sort_values(["issuer", "published", "id"])
        kept: list = []   # (index, row)
        for i, r in d.iterrows():
            twin = None
            for j, k in kept:
                if k.issuer == r.issuer and k.published.tz_convert("Europe/Oslo").date() == r.published.tz_convert("Europe/Oslo").date() \
                        and abs((r.published - k.published).total_seconds()) <= TWIN_SECONDS and same_content(body_fn(int(k.id)), body_fn(int(r.id))):
                    twin = j
                    break
            if twin is None:
                kept.append((i, r))
            else:
                df.loc[i, "excluded_reason"] = REASON_TWIN
                df.loc[i, "twin_of"] = int(df.loc[twin, "id"])
    df["contract"] = base & (df["excluded_reason"] == "")
    return df


def mark_bids(df: pd.DataFrame) -> pd.DataFrame:
    """Setter bid=True og contract=False for bud-/oppkjøpsmeldinger. Idempotent; tom DataFrame uendret."""
    if df is None or df.empty or "title" not in df.columns:
        return df
    t = df["title"].fillna("").str.lower()
    old = df["contract"] if "contract" in df.columns else t.apply(lambda x: any(w in x for w in CONTRACT_WORDS) and not NOT_CONTRACT.search(x))
    df["bid"] = t.apply(lambda x: bool(BID.search(x)))
    df["contract"] = old & ~df["bid"]
    return df


def _finish(df: pd.DataFrame) -> pd.DataFrame:
    """Bud/oppkjøp, deretter egne bestillinger/kvartalsrapporter/språktvillinger. Tekst hentes bare for kontraktsmeldinger
    fra samme utsteder og dag (≥ 2 treff)."""
    df = mark_bids(df)
    if df is None or df.empty:
        return df
    from . import newsweb_insider as NWI
    cand = df[df["contract"]].copy()
    cand["_d"] = cand["published"].dt.tz_convert("Europe/Oslo").dt.date
    need = set(cand[cand.duplicated(["issuer", "_d"], keep=False)]["id"].astype(int))
    def body(mid: int):
        return NWI.body(mid) if mid in need else None
    return mark_contracts(df, body)


def _collect(days=60) -> tuple[pd.DataFrame, str]:
    rows, end = [], date.today()
    try:
        s = end - timedelta(days=days)
        while s <= end:
            e = min(s + timedelta(days=4), end)
            j = http.get_json(API, params={"category": "", "issuer": "", "fromDate": s.isoformat(), "toDate": e.isoformat(),
                                           "market": "", "messageTitle": ""}, cache_hours=(0.5 if e >= end - timedelta(days=2) else 24 * 30))   # ingen ny historikkhenting: eldre vinduer fra cache
            for m in j["data"]["messages"]:
                rows.append({"id": m["messageId"], "published": m["publishedTime"], "issuer": m.get("issuerSign"),
                             "issuer_name": m.get("issuerName"), "title": m.get("title"),
                             "category": (m.get("category") or [{}])[0].get("category_en", ""),
                             "url": MSG_URL.format(m["messageId"])})
            s = e + timedelta(days=1)
    except Exception as ex:
        if not rows:
            return pd.DataFrame(), f"FAILED: {ex}"
    df = pd.DataFrame(rows).drop_duplicates("id")
    df["published"] = pd.to_datetime(df["published"], utc=True)
    df["insider_trade"] = df["category"].str.contains("MANAGERS", case=False)
    t = df["title"].str.lower()
    df["contract"] = t.apply(lambda x: any(w in x for w in CONTRACT_WORDS) and not NOT_CONTRACT.search(x))
    df = _finish(df)
    return df, f"ok ({len(df)} announcements in {days}d)"


def collect(days=60) -> tuple[pd.DataFrame, str]:
    """AnalBot 25.10: høyst én nettverkskjøring per natt (dato i Europe/Oslo); senere kjøringer samme dag gjenbruker resultatet."""
    from ..config import CACHE as _C
    p = _C / f"nw_run_{date.today().isoformat()}.pkl"
    if p.exists():
        try:
            df, st = pd.read_pickle(p)
            return _finish(df), f"{st} – gjenbrukt fra dagens første kjøring"
        except Exception:
            pass
    df, st = _collect(days)
    if str(st).startswith("ok"):
        try:
            for old in _C.glob("nw_run_*.pkl"):
                old.unlink()
            pd.to_pickle((df, st), p)
        except OSError:
            pass
    return df, st
