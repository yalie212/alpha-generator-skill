#!/usr/bin/env python3
"""
Live market-data lookup for the alpha-generator template.

Pulls the 6 fields the template needs (current price, YTD return, 52w range,
market cap, P/E, dividend yield) from yfinance — free, no API key required.

Ticker normalization:
  - Pure 6-digit codes are treated as A-shares:
      Shanghai (6xxxxx) -> 600519.SS
      Shenzhen (0xxx, 3xxxx) -> 000001.SZ, 300418.SZ
  - Already-suffixed tickers (600519.SS, 0700.HK, etc.) pass through.
  - Anything else is passed to yfinance as-is (US, ETF, commodity, etc.).

Failure handling:
  - If yfinance raises or returns no data, every field is returned as "TBD"
    and the caller can fall back to single-pass output without crashing.
  - Field-level errors are isolated: if e.g. P/E is missing for an ETF,
    P/E returns "TBD" but the other fields are still populated.

Returned dict uses the template's exact placeholder names, so the output
of lookup_quote() can be merged directly into overrides.
"""

import re
import sys
from typing import Dict


# Map for the 6 fields the alpha-generator template needs.
TEMPLATE_FIELDS = [
    "CURRENT_PRICE",
    "YTD_RETURN",
    "52WK_RANGE",
    "MARKET_CAP",
    "PE_RATIO",
    "DIV_YIELD",
]


def _normalize_ticker(ticker: str) -> str:
    """
    Add an exchange suffix to bare Chinese ticker codes so yfinance routes
    them to the right market data source.
    """
    if not ticker:
        return ticker
    t = ticker.strip().upper()
    # If user already passed a suffix, respect it
    if re.search(r"\.(SS|SZ|SH|HK|HKEX|TO|AX|L|PA|VI|CRYPTO|CB|CFD)=?$", t):
        return t
    if "=" in t and t.endswith("=F"):  # futures
        return t
    # 6-digit A-share: leading 6 -> Shanghai, 0/3 -> Shenzhen
    if re.fullmatch(r"\d{6}", t):
        if t.startswith("6"):
            return f"{t}.SS"
        if t.startswith(("0", "3")):
            return f"{t}.SZ"
    return t


def _format_market_cap(value) -> str:
    """Convert a raw market-cap number into a human label ($1.23T / $456B / $7.8M)."""
    if value is None:
        return "TBD"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "TBD"
    if v >= 1e12:
        return f"${v/1e12:.2f}T"
    if v >= 1e9:
        return f"${v/1e9:.2f}B"
    if v >= 1e6:
        return f"${v/1e6:.2f}M"
    if v >= 1e3:
        return f"${v/1e3:.2f}K"
    return f"${v:.2f}"


def _format_price(value) -> str:
    if value is None:
        return "TBD"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "TBD"
    return f"${v:,.2f}"


def _format_ytd(value) -> str:
    if value is None:
        return "TBD"
    try:
        v = float(value) * 100
    except (TypeError, ValueError):
        return "TBD"
    sign = "+" if v >= 0 else ""
    return f"{sign}{v:.1f}%"


def _format_pct(value) -> str:
    """
    Format a number that's already expressed as a percentage.
    E.g. 4.06 -> "4.06%", 0.93 -> "0.93%".
    Some Yahoo fields (dividendYield) return percent; some (trailingPE,
    market cap) are raw numbers. Caller decides which to use.
    """
    if value is None:
        return "TBD"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "TBD"
    return f"{v:.2f}%"


def lookup_quote(ticker: str) -> Dict[str, str]:
    """
    Fetch live market data for `ticker` and return a dict keyed by template
    placeholder name. On any failure, all values are "TBD" and the function
    never raises — callers can merge the result safely.
    """
    out: Dict[str, str] = {f: "TBD" for f in TEMPLATE_FIELDS}
    if not ticker:
        return out

    normalized = _normalize_ticker(ticker)

    try:
        import yfinance as yf
    except ImportError:
        print("[quote_lookup] yfinance not installed; run `pip install yfinance`", file=sys.stderr)
        return out

    try:
        t = yf.Ticker(normalized)

        # yfinance 1.x exposes fast_info and .info
        info: Dict[str, object] = {}
        try:
            info = t.info or {}
        except Exception:
            info = {}

        fast: Dict[str, object] = {}
        try:
            fast = dict(t.fast_info or {})
        except Exception:
            fast = {}

        # Current price: prefer fast_info.last_price, fall back to info fields
        price = fast.get("last_price") or info.get("currentPrice") or info.get("regularMarketPrice")
        if price is not None:
            out["CURRENT_PRICE"] = _format_price(price)

        # 52-week range
        hi = info.get("fiftyTwoWeekHigh") or fast.get("year_high")
        lo = info.get("fiftyTwoWeekLow") or fast.get("year_low")
        if hi is not None and lo is not None:
            out["52WK_RANGE"] = f"${float(lo):,.2f} - ${float(hi):,.2f}"

        # Market cap
        mc = info.get("marketCap") or fast.get("market_cap")
        if mc is not None:
            out["MARKET_CAP"] = _format_market_cap(mc)

        # P/E ratio (trailing)
        pe = info.get("trailingPE")
        if pe is not None:
            try:
                out["PE_RATIO"] = f"{float(pe):.1f}"
            except (TypeError, ValueError):
                pass

        # Dividend yield
        dy = info.get("dividendYield")
        if dy is not None:
            out["DIV_YIELD"] = _format_pct(dy)

        # YTD return — derive from history. The first row from yfinance's
        # period="ytd" can be a few days before Jan 1 with NaN Close; drop
        # NaN rows before picking the start.
        try:
            hist = t.history(period="ytd", auto_adjust=False)
            if hist is not None and not hist.empty:
                hist = hist.dropna(subset=["Close"])
                if len(hist) >= 2:
                    start = float(hist["Close"].iloc[0])
                    end = float(hist["Close"].iloc[-1])
                    if start > 0 and end > 0:
                        out["YTD_RETURN"] = _format_ytd((end - start) / start)
        except Exception as e:
            print(f"[quote_lookup] YTD fetch failed for {normalized}: {e}", file=sys.stderr)

    except Exception as e:
        print(f"[quote_lookup] Lookup failed for {normalized}: {e}", file=sys.stderr)
        # out is already TBD-filled

    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 quote_lookup.py <TICKER>")
        sys.exit(1)
    import json
    print(json.dumps(lookup_quote(sys.argv[1]), indent=2))
