#!/usr/bin/env python3
"""Pre-event positioning check ("buy the rumor, sell the news" screen).

Run this before writing any scenario table for a scheduled catalyst (earnings,
FDA, product event). It measures how the stock traded into the event over the
prior two weeks and, combined with options positioning you supply, classifies
the setup into one of four quadrants defined in
references/forecast-calibration-log.md (Rule 11).

Price/volume comes from the Yahoo chart endpoint (no auth). Put/call ratio and
short interest must be supplied by hand (Yahoo's options endpoint needs a
session crumb; Barchart/Fintel/ORTEX/Unusual Whales are the usual sources).

Usage:
  python3 positioning_check.py GOOGL --event 2026-10-28 --pc 0.31
  python3 positioning_check.py NOW --event 2026-10-28 --pc 0.9 --si-trend down --flow up
  python3 positioning_check.py AMZN MSFT --event 2026-10-29 --json

Quadrants:
  A  run-up  + crowded long  (low P/C, call flow, falling SI)  -> sell-the-news risk
     (run-up = +5% in two weeks, OR +25% in three months, OR +60% YTD: the rumor can be bought over months)
  B  sell-off + crowded long (low P/C, dip-buying calls)       -> falling knife, worst
  C  sell-off + bearish book (high P/C, rising SI, defensive)  -> squeeze on acceleration
  D  flat    + balanced book                                   -> metric decides, inside implied
"""
import argparse, datetime as dt, json, sys, urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
RUN_UP_PCT = 5.0        # two-week move that counts as a run-up / sell-off
RUN_UP_3M_PCT = 25.0    # three-month gain that counts as a run-up even if the last two weeks were flat
RUN_UP_YTD_PCT = 60.0   # YTD gain that counts as a run-up (FTNT +142% YTD fell 26% on a beat)
LOW_PC = 0.55           # volume or front-expiry OI put/call below this = crowded calls
HIGH_PC = 0.90          # above this = bearish / hedged book


def fetch(ticker):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1y&interval=1d"
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read()
    j = json.loads(raw)["chart"]["result"][0]
    q = j["indicators"]["quote"][0]
    out = {}
    for t, c, v in zip(j["timestamp"], q["close"], q["volume"]):
        if c:
            out[dt.datetime.utcfromtimestamp(t).date()] = (c, v or 0)
    return out


def path(series, event, lookback=14):
    days = sorted(d for d in series if d < event)
    if len(days) < 12:
        raise ValueError("not enough history before event")
    last = days[-1]
    start = [d for d in days if d <= event - dt.timedelta(days=lookback)][-1]
    win = [d for d in days if start < d <= last]
    prior = [d for d in days if d <= start][-len(win):]
    p0, p1 = series[start][0], series[last][0]
    hi = max(series[d][0] for d in days if d >= event - dt.timedelta(days=45))
    d90 = [d for d in days if d <= event - dt.timedelta(days=90)]
    p90 = series[d90[-1]][0] if d90 else None
    dy = [d for d in days if d.year == event.year]
    pytd = series[dy[0]][0] if dy else None
    v_win = sum(series[d][1] for d in win) / len(win)
    v_prior = sum(series[d][1] for d in prior) / len(prior)
    return {
        "from": str(start), "to": str(last),
        "price_from": round(p0, 2), "price_to": round(p1, 2),
        "two_week_pct": round(100 * (p1 / p0 - 1), 1),
        "three_month_pct": round(100 * (p1 / p90 - 1), 1) if p90 else None,
        "ytd_pct": round(100 * (p1 / pytd - 1), 1) if pytd else None,
        "vs_6wk_high_pct": round(100 * (p1 / hi - 1), 1),
        "vol_ratio": round(v_win / v_prior, 2),
    }


def classify(two_week_pct, pc, si_trend, flow, three_month_pct=None, ytd_pct=None):
    trend = "run-up" if two_week_pct >= RUN_UP_PCT else "sell-off" if two_week_pct <= -RUN_UP_PCT else "flat"
    if trend != "sell-off" and ((three_month_pct or 0) >= RUN_UP_3M_PCT or (ytd_pct or 0) >= RUN_UP_YTD_PCT):
        trend = "run-up"
    book = "unknown"
    if pc is not None:
        book = "crowded-long" if pc < LOW_PC else "bearish" if pc > HIGH_PC else "balanced"
    if flow == "up" and book in ("balanced", "unknown"):
        book = "crowded-long"
    if si_trend == "up" and book == "unknown":
        book = "bearish"
    if trend == "run-up" and book == "crowded-long":
        return "A", trend, book, "sell-the-news risk: even a beat can be sold; hedge or trim before print"
    if trend == "sell-off" and book == "crowded-long":
        return "B", trend, book, "falling knife with crowded rebound calls: worst quadrant, downside runs 1.5-2x implied on a miss"
    if trend == "sell-off" and book == "bearish":
        return "C", trend, book, "de-risked and shorted: acceleration gets squeezed; favor upside structures"
    if trend == "run-up" and book == "unknown":
        return "A?", trend, book, "run-up with no positioning data: treat as sell-the-news risk until P/C and flow say otherwise"
    if trend == "sell-off" and book == "unknown":
        return "B/C?", trend, book, "sell-off with no positioning data: P/C decides between falling knife (B) and squeeze (C); fetch it before calling direction"
    if book == "balanced" or trend == "flat":
        return "D", trend, book, "no positioning edge: pre-registered metric decides, expect move inside implied"
    return "?", trend, book, "mixed signals: state explicitly that positioning gives no edge"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--event", required=True, help="event date YYYY-MM-DD (first session the news is tradeable)")
    ap.add_argument("--pc", type=float, help="put/call ratio (front-expiry OI or 5-day volume avg)")
    ap.add_argument("--si-trend", choices=["up", "down", "flat"], help="short-interest trend over prior month")
    ap.add_argument("--flow", choices=["up", "down", "neutral"], help="net options premium direction over prior week")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    event = dt.date.fromisoformat(a.event)
    results = []
    for t in a.tickers:
        try:
            p = path(fetch(t), event)
        except Exception as e:
            print(f"{t}: ERROR {e}", file=sys.stderr)
            continue
        quad, trend, book, note = classify(p["two_week_pct"], a.pc, a.si_trend, a.flow, p["three_month_pct"], p["ytd_pct"])
        r = {"ticker": t, **p, "put_call": a.pc, "trend": trend, "book": book, "quadrant": quad, "read": note}
        results.append(r)
        if not a.json:
            print(f"{t}: {p['from']}->{p['to']} {p['price_from']} -> {p['price_to']} ({p['two_week_pct']:+.1f}%), "
                  f"{p['vs_6wk_high_pct']:+.1f}% vs 6wk high, 3m {p['three_month_pct']:+.1f}%, YTD {p['ytd_pct']:+.1f}%, vol x{p['vol_ratio']} | P/C {a.pc} | "
                  f"trend={trend} book={book} => Quadrant {quad}: {note}")
    if a.json:
        print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
