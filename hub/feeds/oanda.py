"""OANDA v20 market data (forex + metals). Needs a free practice API token in .env:
  OANDA_API_TOKEN=<token>        (oanda.com -> Practice -> Manage API Access)
  OANDA_ENV=live                 optional; default is the free practice server
Candles use mid prices; live updates come from the default 2 s poll."""
import os, time, urllib.parse
from datetime import datetime, timezone
from .base import get_json, bar

MANIFEST = {"id": "oanda", "name": "OANDA", "short": "OANDA", "needs": "key", "official": True, "default_on": True,
            "markets": "forex + metals (OANDA practice or live account)",
            "terms": "https://www.oanda.com/", "notice": "Needs OANDA_API_TOKEN in .env (free token from a practice account)."}
HOSTS = {"practice": "https://api-fxpractice.oanda.com", "live": "https://api-fxtrade.oanda.com"}
GRAN = {"M1": "M1", "M5": "M5", "M15": "M15", "M30": "M30", "H1": "H1", "H4": "H4", "D1": "D"}
PAIRS = [("EUR_USD", "Euro / US Dollar"), ("GBP_USD", "Pound / US Dollar"), ("USD_JPY", "US Dollar / Yen"),
         ("USD_CHF", "US Dollar / Swiss Franc"), ("AUD_USD", "Aussie / US Dollar"), ("NZD_USD", "Kiwi / US Dollar"),
         ("USD_CAD", "US Dollar / Canadian Dollar"), ("EUR_GBP", "Euro / Pound"), ("EUR_JPY", "Euro / Yen"),
         ("GBP_JPY", "Pound / Yen"), ("AUD_JPY", "Aussie / Yen"), ("EUR_CHF", "Euro / Franc"),
         ("EUR_AUD", "Euro / Aussie"), ("EUR_CAD", "Euro / Loonie"), ("GBP_AUD", "Pound / Aussie"),
         ("GBP_CAD", "Pound / Loonie"), ("AUD_CAD", "Aussie / Loonie"), ("NZD_JPY", "Kiwi / Yen"),
         ("CHF_JPY", "Franc / Yen"), ("CAD_JPY", "Loonie / Yen"), ("USD_MXN", "US Dollar / Peso"),
         ("USD_ZAR", "US Dollar / Rand"), ("USD_SGD", "US Dollar / Sing dollar"), ("USD_HKD", "US Dollar / HK dollar"),
         ("USD_SEK", "US Dollar / Krona"), ("USD_NOK", "US Dollar / Krone"), ("EUR_SEK", "Euro / Krona"),
         ("EUR_NOK", "Euro / Krone")]
METALS = [("XAU_USD", "Gold spot"), ("XAG_USD", "Silver spot")]

def _token():
    t = os.environ.get("OANDA_API_TOKEN", "").strip()
    if not t:
        raise RuntimeError("OANDA_API_TOKEN is not set (add it to .env)")
    return t

def _host():
    return HOSTS.get(os.environ.get("OANDA_ENV", "practice"), HOSTS["practice"])

def symbols():
    _token()
    out = [{"ticker": f"OANDA_{i}", "name": f"{n} (OANDA)", "group": "forex", "key": i.replace("_", "")}
           for i, n in PAIRS]
    out += [{"ticker": f"OANDA_{i}", "name": f"{n} (OANDA)", "group": "commodity", "key": i.replace("_", "")}
            for i, n in METALS]
    return out

def _rfc3339(ms):
    return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def _epoch(rfc):
    return int(datetime.strptime(rfc[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp())

def _page(inst, tf, count, to_ms, tok):
    q = {"price": "M", "granularity": GRAN[tf], "count": min(int(count), 5000)}
    if to_ms:
        q["to"] = _rfc3339(to_ms)
    d = get_json(f"{_host()}/v3/instruments/{inst}/candles?{urllib.parse.urlencode(q)}",
                 headers={"Authorization": f"Bearer {tok}"})
    if "candles" not in d:
        raise RuntimeError(f"OANDA: {d.get('errorMessage') or d}")
    return d["candles"]

def history(symbol, tf, limit=1000, to_ms=None):
    inst = symbol.split("_", 1)[1] if symbol.startswith("OANDA_") else symbol
    tok, want = _token(), min(int(limit), 5000)
    # `to` is exclusive upstream, so aim one bar past the wanted newest open and trim below.
    span = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}[tf]
    seen, to, prev_oldest, pages = {}, to_ms + span * 1000 if to_ms else None, None, 0
    while len(seen) < want and pages < 10:
        pages += 1
        ask = min(want - len(seen) + 10, 5000)
        rows = _page(inst, tf, ask, to, tok)
        if not rows:
            break
        for c in rows:
            m = c.get("mid") or {}
            if m:
                t = _epoch(c["time"])
                seen[t] = bar(t, m["o"], m["h"], m["l"], m["c"], c.get("volume", 0))
        oldest = min(seen)
        if prev_oldest is not None and oldest >= prev_oldest:
            break
        prev_oldest, to = oldest, oldest * 1000
    out = [seen[t] for t in sorted(seen) if to_ms is None or t <= to_ms // 1000]
    return out[-want:]

def selftest():
    try:
        b = history("OANDA_EUR_USD", "H1", 3)
        return bool(b), f"{len(b)} candles, last close {b[-1]['close'] if b else '-'}"
    except Exception as e:
        return False, str(e)[:120]
