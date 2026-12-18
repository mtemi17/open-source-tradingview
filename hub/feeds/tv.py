"""TradingView guest feed (same unofficial socket the Project#30 gold watcher uses: wss://data.tradingview.com).
No login, no key. Each (symbol, timeframe) keeps one socket in a background thread; history() reads its cache,
so /api/bars and the 2 s live poll are cheap. Symbols match LABS/live names: OANDA:*, TVC:DXY, BITSTAMP:BTCUSD.
Unofficial API - TradingView can change or block it at any time."""
import json, os, random, string, threading, time
import websocket
from .base import bar

MANIFEST = {"id": "tv", "name": "TradingView (guest)", "short": "TVW", "needs": "none", "official": False,
            "default_on": True, "markets": "forex, metals, indices, crypto (TradingView guest feed)",
            "terms": "", "notice": "Unofficial TradingView socket - can break or be blocked without notice."}
URL = "wss://data.tradingview.com/socket.io/websocket"
RES = {"M1": "1", "M5": "5", "M15": "15", "M30": "30", "H1": "60", "H4": "240", "D1": "1D"}
COUNT = 5000
PAIRS = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD", "USDCAD", "EURGBP", "EURJPY", "GBPJPY",
         "AUDJPY", "EURCHF", "EURAUD", "EURCAD", "GBPAUD", "GBPCAD", "AUDCAD", "AUDNZD", "EURNZD", "GBPNZD",
         "CADJPY", "USDCHF"]
EXTRA = [("XAUUSD", "Gold spot", "commodity"), ("XAGUSD", "Silver spot", "commodity"),
         ("DE30EUR", "Germany 30 index", "index"), ("UK100GBP", "UK 100 index", "index")]
NAMES = {"EURUSD": "Euro / US Dollar", "GBPUSD": "Pound / US Dollar", "USDJPY": "US Dollar / Yen",
         "USDCHF": "US Dollar / Swiss Franc", "AUDUSD": "Aussie / US Dollar", "NZDUSD": "Kiwi / US Dollar",
         "USDCAD": "US Dollar / Loonie", "EURGBP": "Euro / Pound", "EURJPY": "Euro / Yen",
         "GBPJPY": "Pound / Yen", "AUDJPY": "Aussie / Yen", "EURCHF": "Euro / Franc",
         "EURAUD": "Euro / Aussie", "EURCAD": "Euro / Loonie", "GBPAUD": "Pound / Aussie",
         "GBPCAD": "Pound / Loonie", "AUDCAD": "Aussie / Loonie", "AUDNZD": "Aussie / Kiwi",
         "EURNZD": "Euro / Kiwi", "GBPNZD": "Pound / Kiwi", "CADJPY": "Loonie / Yen",
         "XAUUSD": "Gold spot", "XAGUSD": "Silver spot", "DE30EUR": "Germany 30 index",
         "UK100GBP": "UK 100 index", "DXY": "US Dollar Index", "BTCUSD": "Bitcoin / US Dollar"}


def _tvsym(ticker):
    t = ticker[3:] if ticker.startswith("TV_") else ticker
    if t == "DXY":
        return "TVC:DXY"
    if t == "BTCUSD":
        return "BITSTAMP:BTCUSD"
    return "OANDA:" + (t[6:] if t.startswith("OANDA_") else t)

def symbols():
    out = [{"ticker": f"TV_OANDA_{s}", "name": f"{NAMES.get(s, s)} (TradingView)", "group": "forex", "key": s}
           for s in PAIRS]
    out += [{"ticker": f"TV_OANDA_{s}", "name": f"{n} (TradingView)", "group": g, "key": s} for s, n, g in EXTRA]
    out += [{"ticker": "TV_DXY", "name": "US Dollar Index (TradingView)", "group": "index", "key": "DXY"},
            {"ticker": "TV_BTCUSD", "name": "Bitcoin / US Dollar (TradingView)", "group": "crypto", "key": "BTCUSD"}]
    return out

def _frame(func, args):
    m = json.dumps({"m": func, "p": args}, separators=(",", ":"))
    return f"~m~{len(m)}~m~{m}"

def _split(raw):
    out, i = [], 0
    while raw.startswith("~m~", i):
        j = raw.index("~m~", i + 3)
        n = int(raw[i + 3:j])
        out.append(raw[j + 3:j + 3 + n])
        i = j + 3 + n
    return out

def _rid(p):
    return p + "".join(random.choice(string.ascii_lowercase) for _ in range(12))

class _Feed:
    def __init__(self, tvsym, res):
        self.tvsym, self.res = tvsym, res
        self.bars, self.loaded, self.lock = {}, threading.Event(), threading.Lock()
        self.loaded.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        backoff = 2
        while True:
            try:
                self._session()
                backoff = 2
            except Exception:
                pass
            time.sleep(backoff)
            backoff = min(60, backoff * 2)

    def _session(self):
        ws = websocket.create_connection(URL, header=["Origin: https://www.tradingview.com"], timeout=90)
        cs = _rid("cs_")
        for f, a in (("set_auth_token", ["unauthorized_user_token"]), ("chart_create_session", [cs, ""]),
                     ("resolve_symbol", [cs, "sym1", "=" + json.dumps({"symbol": self.tvsym, "adjustment": "splits"})]),
                     ("create_series", [cs, "s1", "s1", "sym1", self.res, COUNT, ""])):
            ws.send(_frame(f, a))
        while True:
            try:
                raw = ws.recv()
            except websocket.WebSocketTimeoutException:
                continue
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8", "replace")
            for msg in _split(raw):
                if msg.startswith("~h~"):
                    ws.send(f"~m~{len(msg)}~m~{msg}")
                    continue
                try:
                    d = json.loads(msg)
                except ValueError:
                    continue
                m, p = d.get("m"), d.get("p")
                if m in ("symbol_error", "series_error", "critical_error", "protocol_error"):
                    raise RuntimeError(f"{m}: {p}")
                if m in ("timescale_update", "du") and isinstance(p, list) and len(p) > 1:
                    s = ((p[1] or {}).get("s1") or {}).get("s") or []
                    if s:
                        self._merge(s)
                if m == "series_completed":
                    self.loaded.set()

    def _merge(self, series):
        with self.lock:
            bars = self.bars
            for b in series:
                v = b.get("v") or []
                if len(v) < 5:
                    continue
                t = int(v[0])
                old = bars.get(t)
                bars[t] = bar(t, v[1], v[2], v[3], v[4], v[5] if len(v) > 5 else (old["volume"] if old else 0))
            if len(bars) > COUNT + 500:
                for k in sorted(bars)[:len(bars) - COUNT]:
                    del bars[k]

    def snapshot(self):
        with self.lock:
            return sorted(self.bars.values(), key=lambda x: x["time"])

_feeds = {}
_feeds_lock = threading.Lock()

def _feed(ticker, tf):
    key = (ticker, tf)
    f = _feeds.get(key)
    if f is None:
        with _feeds_lock:
            f = _feeds.get(key)
            if f is None:
                f = _Feed(_tvsym(ticker), RES[tf])
                _feeds[key] = f
    return f

def history(symbol, tf, limit=1000, to_ms=None):
    f = _feed(symbol, tf)
    f.loaded.wait(20)
    bars = f.snapshot()
    want = min(int(limit), COUNT)
    if to_ms is not None:
        to_s = int(to_ms) // 1000
        bars = [b for b in bars if b["time"] <= to_s]
    return bars[-want:]

def selftest():
    try:
        f = _feed("TV_OANDA_XAUUSD", "H1")
        f.loaded.wait(20)
        n = len(f.snapshot())
        return n > 0, f"{n} candles for OANDA:XAUUSD H1"
    except Exception as e:
        return False, f"{e.__class__.__name__}: {str(e)[:80]}"
