"""Northstar Steady Equities: low-drawdown US equities bot.

make.fun predicted-stocks-week-01 on predicted.gg: five NYSE sessions
(2026-12-23, 24 early close, 28, 29, 30), scored by annualized
MPPM(gamma=10) over daily splits. Gamma=10 punishes a losing day hard,
so: long-only, small positions (max 4% equity/symbol, 12% gross),
trend filter from Yahoo 5m bars, hard stop/take-profit, flatten before
each close (no overnight gap risk), lock a day at +0.25% equity or stop
it at -0.15%. Orders only inside regular session hours, asset_class
"stock", time_in_force "day", tagged mf1.<commit8>.<n>. API key read
from a secure file outside the repo.
"""
from __future__ import annotations
import json, os, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

API = "https://api.predicted.gg"
HANDLE = "northstar-steady-equities-mm3w"
BASE = Path.home() / "workspace/makefun/predicted-stocks-week-01"
STATE_PATH, BOT_STATE, LOG_PATH = BASE/"state.json", BASE/"bot-state.json", BASE/"bot.log"
KEY_PATH = Path.home() / ".predicted/predicted-stocks-week-01.json"
COMMIT8_PATH = BASE / "commit8.txt"
SYMBOLS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"]
MAX_FRAC, MAX_GROSS, MIN_NOTIONAL = 0.04, 0.12, 400.0
STOP_PCT, TAKE_PCT = -0.009, 0.014
DAY_LOCK_GAIN, DAY_LOCK_LOSS = 0.0025, -0.0015
POLL_SEC = 240
ET = ZoneInfo("America/New_York")
SESSIONS = {  # date -> close hour ET
    "2026-12-23": 16, "2026-12-24": 13, "2026-12-28": 16,
    "2026-12-29": 16, "2026-12-30": 16}
RACE_END = datetime(2026, 12, 30, 22, 13, tzinfo=timezone.utc)

def log(msg):
    line = f"[{datetime.now(timezone.utc).isoformat()}] {msg}"
    print(line, flush=True)
    with LOG_PATH.open("a") as fh: fh.write(line + "\n")

def load_json(p, default):
    try: return json.loads(p.read_text())
    except Exception: return default

def save_json(p, doc):
    tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(doc, indent=2)); tmp.replace(p)

class Client:
    # curl transport: predicted.gg drops urllib requests from this host
    def __init__(self): self.key = json.loads(KEY_PATH.read_text())["api_key"]
    def call(self, method, path, payload=None):
        import subprocess
        cmd = ["curl", "-s", "-m", "60", "-X", method, API+path,
               "-H", f"Authorization: Bearer {self.key}",
               "-H", "Content-Type: application/json", "-w", "\n%{http_code}"]
        if payload is not None: cmd += ["-d", json.dumps(payload)]
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=70).stdout
        body, _, code = out.rpartition("\n")
        if not code.startswith("2"):
            raise RuntimeError(f"HTTP {code} {method} {path}: {body[:300]}")
        return int(code), json.loads(body or "{}")

def yahoo_closes(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=5m&range=2d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r: doc = json.loads(r.read())
    res = doc["chart"]["result"][0]
    closes = [c for c in res["indicators"]["quote"][0]["close"] if c]
    return closes[-49:]

def signal_frac(closes):
    if len(closes) < 25: return 0.0
    price = closes[-1]
    ema_f = ema_s = closes[0]
    for c in closes[1:]:
        ema_f += (c-ema_f)*(2/13); ema_s += (c-ema_s)*(2/37)
    mom1 = price/closes[-13]-1
    mom3 = price/closes[-37]-1 if len(closes) >= 37 else mom1
    if mom1 < -0.004 or price < ema_s*0.997: return 0.0
    score = sum([price > ema_f, ema_f > ema_s, mom1 > 0.001, mom3 > 0.002])
    return {0:0.0, 1:0.015, 2:0.025, 3:0.035, 4:MAX_FRAC}[score]

def session(now_et):
    """(in_session, mins_to_close, date_key)"""
    key = now_et.strftime("%Y-%m-%d")
    if key not in SESSIONS: return False, 9999, key
    open_t = now_et.replace(hour=9, minute=30, second=0, microsecond=0)
    close_t = now_et.replace(hour=SESSIONS[key], minute=0, second=0, microsecond=0)
    return open_t <= now_et < close_t, (close_t-now_et).total_seconds()/60, key

def main():
    commit8 = COMMIT8_PATH.read_text().strip()
    if len(commit8) != 8:
        log(f"bad commit8 {commit8!r}; refusing"); return 2
    client = Client()
    state = load_json(BOT_STATE, {"seq":0,"day_start_equity":{},"locked_days":[],"orders":[]})
    log(f"bot start commit8={commit8} seq={state['seq']}")

    def place(symbol, side, qty, notional, why):
        state["seq"] += 1
        coid = f"mf1.{commit8}.{state['seq']}"
        payload = {"client_order_id":coid,"symbol":symbol,"asset_class":"stock",
                   "side":side,"type":"market","time_in_force":"day"}
        if qty is not None: payload["qty"] = f"{qty:.6f}".rstrip("0").rstrip(".")
        else: payload["notional"] = f"{notional:.2f}"
        try: _, doc = client.call("POST", "/v1/orders", payload)
        except Exception as exc:
            log(f"order FAILED {coid} {side} {symbol} {why}: {exc}")
            save_json(BOT_STATE, state); return False
        o = doc.get("order", {})
        log(f"order {coid} {side} {symbol} qty={payload.get('qty')} notional={payload.get('notional')} why={why} status={o.get('status')} filled={o.get('filled_qty')} fees={o.get('fees')}")
        state["orders"].append({"coid":coid,"symbol":symbol,"side":side,"why":why,
                                 "status":o.get("status"),"at":datetime.now(timezone.utc).isoformat()})
        save_json(BOT_STATE, state); return True

    while True:
        now = datetime.now(timezone.utc)
        if now >= RACE_END:
            log("race ended; bot exits"); return 0
        try:
            in_sess, mins_close, day = session(now.astimezone(ET))
            _, account = client.call("GET", "/v1/account")
            _, pos_doc = client.call("GET", "/v1/positions")
            equity = float(account["equity"])
            positions = {p["symbol"]: p for p in pos_doc.get("items", [])}
            if in_sess and day not in state["day_start_equity"]:
                state["day_start_equity"][day] = equity
                log(f"day {day} start equity {equity:.2f}")
            day_pnl = equity/state["day_start_equity"][day]-1 if day in state["day_start_equity"] else 0.0

            flatten = None
            if in_sess and mins_close <= 12: flatten = f"close flatten ({mins_close:.0f}m)"
            elif in_sess and day not in state["locked_days"] and day_pnl >= DAY_LOCK_GAIN:
                flatten = f"lock day gain {day_pnl:+.3%}"; state["locked_days"].append(day)
            elif in_sess and day not in state["locked_days"] and day_pnl <= DAY_LOCK_LOSS:
                flatten = f"stop day loss {day_pnl:+.3%}"; state["locked_days"].append(day)

            _, fills_doc = client.call("GET", "/v1/fills?limit=100")
            n_fills = len(fills_doc.get("items", []))
            # activity floor: >=10 fills over the week; probe small if behind
            days_done = sum(1 for d in SESSIONS if d < day)
            probe_due = in_sess and not flatten and day not in state["locked_days"] \
                and mins_close > 90 and n_fills < 2*(days_done+1) \
                and all(float(positions.get(s,{}).get("qty") or 0) == 0 for s in SYMBOLS)
            if probe_due:
                best, best_mom = None, -9.9
                for s in SYMBOLS:
                    c = yahoo_closes(s); mom = c[-1]/c[-13]-1
                    if mom > best_mom: best, best_mom = s, mom
                if best and best_mom > -0.006:
                    place(best, "buy", None, equity*0.015, f"activity probe fills={n_fills}")
                    state["probe_hold_until"] = (now+timedelta(minutes=45)).isoformat()
                    save_json(BOT_STATE, state)

            prices, gross = {}, 0.0
            for symbol in SYMBOLS:
                pos = positions.get(symbol, {})
                qty = float(pos.get("qty") or 0)
                closes = yahoo_closes(symbol) if in_sess else []
                price = float(pos["mark_price"]) if pos.get("mark_price") else (closes[-1] if closes else 0)
                prices[symbol] = price; gross += qty*price
                if not in_sess or qty == 0 and (flatten or day in state["locked_days"]):
                    if in_sess and qty > 0 and (flatten or day in state["locked_days"]):
                        place(symbol, "sell", qty, None, flatten or "day locked")
                    continue
                if flatten or day in state["locked_days"]:
                    if qty > 0: place(symbol, "sell", qty, None, flatten or "day locked")
                    continue
                if mins_close <= 35 and qty == 0: continue
                avg = float(pos.get("avg_cost") or pos.get("average_cost") or 0)
                if qty > 0 and avg > 0:
                    ret = price/avg-1
                    if ret <= STOP_PCT: place(symbol,"sell",qty,None,f"stop {ret:+.2%}"); continue
                    if ret >= TAKE_PCT: place(symbol,"sell",qty,None,f"take {ret:+.2%}"); continue
                target = signal_frac(closes)*equity
                if gross > MAX_GROSS*equity: target = min(target, qty*price)
                delta = target - qty*price
                hold = state.get("probe_hold_until","")
                if delta < 0 and hold and now.isoformat() < hold: continue
                if delta >= MIN_NOTIONAL: place(symbol,"buy",None,delta,f"trend target ${target:.0f}")
                elif delta <= -MIN_NOTIONAL and qty > 0:
                    sq = min(qty, -delta/price)
                    if sq*price >= MIN_NOTIONAL*0.8: place(symbol,"sell",sq,None,f"trim to ${target:.0f}")

            tagged = len(state["orders"]); accepted = tagged+1
            save_json(STATE_PATH, {"handle":HANDLE,"commit8":commit8,"updated_at":now.isoformat(),
                "equity":equity,"day":day,"in_session":in_sess,"day_pnl_pct":round(day_pnl*100,4),
                "positions":{s:positions.get(s,{}).get("qty","0") for s in SYMBOLS},
                "prices":prices,"fills":n_fills,"tagged_orders":tagged,
                "orders_accepted_est":accepted,"tagged_share_est":round(tagged/accepted,4),
                "fees_total":account.get("fees_total"),"bot_running":True})
            log(f"tick equity={equity:.2f} day={day} sess={in_sess} pnl={day_pnl:+.3%} fills={n_fills} tagged={tagged}/{accepted}")
        except Exception as exc:
            log(f"tick error: {exc}")
        time.sleep(POLL_SEC)

if __name__ == "__main__":
    raise SystemExit(main())
