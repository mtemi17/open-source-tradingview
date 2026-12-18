"""Project#30 local history: MT5-exported OHLC CSVs (forex, metals, indices).
No network, no key — reads CSV files from a local folder:
  P30_DATA_DIR=/path/to/data   (default ~/Desktop/nazz/Project#30/data)
Files are <SYMBOL><minutes>.csv, e.g. EURUSD60.csv = H1, XAUUSD1440.csv = D1.
Static history only: live polling returns the same last bars (no tick feed)."""
import calendar, os
from bisect import bisect_right
from collections import deque, OrderedDict
from .base import bar

MANIFEST = {"id": "p30", "name": "Project#30 (local)", "short": "P30", "needs": "none", "official": False,
            "default_on": True, "markets": "forex, metals, indices (local CSV history)",
            "terms": "", "notice": "Reads MT5 CSV exports from P30_DATA_DIR (default ~/Desktop/nazz/Project#30/data)."}
DIR = os.environ.get("P30_DATA_DIR") or os.path.expanduser("~/Desktop/nazz/Project#30/data")
TF = {"M5": "5", "M15": "15", "M30": "30", "H1": "60", "H4": "240", "D1": "1440"}   # no M1 export
TAIL = 5000
NAMES = {"EURUSD": "Euro / US Dollar", "GBPUSD": "Pound / US Dollar", "USDJPY": "US Dollar / Yen",
         "USDCHF": "US Dollar / Swiss Franc", "AUDUSD": "Aussie / US Dollar", "NZDUSD": "Kiwi / US Dollar",
         "USDCAD": "US Dollar / Loonie", "EURGBP": "Euro / Pound", "EURJPY": "Euro / Yen",
         "GBPJPY": "Pound / Yen", "AUDJPY": "Aussie / Yen", "EURCHF": "Euro / Franc",
         "EURAUD": "Euro / Aussie", "EURCAD": "Euro / Loonie", "GBPAUD": "Pound / Aussie",
         "GBPCAD": "Pound / Loonie", "AUDCAD": "Aussie / Loonie", "AUDNZD": "Aussie / Kiwi",
         "EURNZD": "Euro / Kiwi", "GBPNZD": "Pound / Kiwi", "CADJPY": "Loonie / Yen",
         "XAUUSD": "Gold spot", "XAGUSD": "Silver spot", "DE40": "Germany 40 index", "UK100": "UK 100 index"}
GROUP = {"XAUUSD": "commodity", "XAGUSD": "commodity", "DE40": "index", "UK100": "index"}
_cache = OrderedDict()

def _epoch(day, hm):
    y, mo, d = (int(x) for x in day.split("."))
    hh, mm = (int(x) for x in hm.split(":"))
    return calendar.timegm((y, mo, d, hh, mm, 0, 0, 0, 0))

def _tail(sym, tfmin):
    key = (sym, tfmin)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    path = os.path.join(DIR, f"{sym}{tfmin}.csv")
    if not os.path.exists(path):
        return None
    dq = deque(maxlen=TAIL)
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            p = line.split(",")
            if len(p) < 7:
                continue
            try:
                dq.append((_epoch(p[0], p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[5]), float(p[6])))
            except ValueError:
                continue
    out = list(dq)
    _cache[key] = out
    while len(_cache) > 12:
        _cache.popitem(last=False)
    return out

def _deep(sym, tfmin, want, to_s):
    path = os.path.join(DIR, f"{sym}{tfmin}.csv")
    dq = deque(maxlen=want)
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            p = line.split(",")
            if len(p) < 7:
                continue
            try:
                t = _epoch(p[0], p[1])
            except ValueError:
                continue
            if t > to_s:
                break
            try:
                dq.append((t, float(p[2]), float(p[3]), float(p[4]), float(p[5]), float(p[6])))
            except ValueError:
                continue
    return list(dq)

MINUTES = ("1440", "240", "60", "30", "15", "5")

def symbols():
    syms = set()
    for fn in os.listdir(DIR):
        for m in MINUTES:
            if fn.endswith(m + ".csv"):
                syms.add(fn[:-(len(m) + 4)])
                break
    if not syms:
        raise RuntimeError(f"no CSV files in {DIR} (set P30_DATA_DIR)")
    return [{"ticker": f"P30_{s}", "name": f"{NAMES.get(s, s)} (Project#30)", "group": GROUP.get(s, "forex"),
             "key": s} for s in sorted(syms)]

def history(symbol, tf, limit=1000, to_ms=None):
    sym = symbol[4:] if symbol.startswith("P30_") else symbol
    tfmin = TF.get(tf)
    if not tfmin:
        return []
    want = min(int(limit), TAIL)
    bars = _tail(sym, tfmin)
    if bars is None:
        return []
    if to_ms is None:
        sel = bars
    else:
        to_s = int(to_ms) // 1000
        if to_s < bars[0][0]:
            rows = _deep(sym, tfmin, want, to_s)
            return [bar(t, o, h, l, c, v) for t, o, h, l, c, v in rows]
        sel = bars[:bisect_right([b[0] for b in bars], to_s)]
    return [bar(t, o, h, l, c, v) for t, o, h, l, c, v in sel[-want:]]

def selftest():
    try:
        b = history("P30_EURUSD", "H1", 3)
        return bool(b), f"{len(b)} candles, last close {b[-1]['close'] if b else '-'} ({DIR})"
    except Exception as e:
        return False, str(e)[:120]
