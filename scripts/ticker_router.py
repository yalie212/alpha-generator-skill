#!/usr/bin/env python3
"""
Resolve which analyst skill should be invoked for a given ticker.

The alpha-generator template is the same for all equities, but the upstream
research skill differs by market:
  - US / global / standard tickers  -> investment-analyst
  - China A-share / H-share / ADR  -> china-stock-analyst

Detection rules (in priority order):
  1. Explicit exchange suffix on the ticker: .SS, .SZ, .SH, .HK, .HKEX
  2. Pure-numeric A-share codes (6 digits)
  3. Whitelist of well-known Chinese ADRs (BABA, JD, PDD, BIDU, NIO, XPEV,
     LI, NTES, TME, BILI, TAL, YUMC, ZTO, VNET, TCOM, EDU, YQ, ZH, KC, GDS,
     DOU, TUYA, YJ, MNSO, NAPA, YALA, LMND-originally-not, FUFU, LX, BZ, BZUN)
  4. Default to investment-analyst

The whitelist is conservative on purpose — false positives (routing a US
ticker to China analysis) are worse than false negatives (a user running
china-stock-analyst manually when they need it).
"""

import re
from pathlib import Path
from typing import Dict, List


# Skills directory layout:
#   Skills/
#     alpha-generator/
#     investment-analyst/
#     china-stock-analyst/
SKILLS_DIR = Path(__file__).parent.parent.parent

INVESTMENT_ANALYST_SCRIPT = (
    SKILLS_DIR / "investment-analyst" / "scripts" / "analyze.py"
)
CHINA_STOCK_ANALYST_SCRIPT = (
    SKILLS_DIR / "china-stock-analyst" / "scripts" / "analyze.py"
)


# Curated list of Chinese ADR tickers. NYSE/Nasdaq-listed Chinese companies
# that are usually analyzed in the China/HK context (VIE structure, ADRs,
# Stock Connect ineligibility, etc.).
CHINA_ADR_WHITELIST: List[str] = [
    "BABA",   # Alibaba
    "JD",     # JD.com
    "PDD",    # Pinduoduo
    "BIDU",   # Baidu
    "NIO",    # NIO
    "XPEV",   # XPeng
    "LI",     # Li Auto
    "NTES",   # NetEase
    "TME",    # Tencent Music
    "BILI",   # Bilibili
    "TAL",    # TAL Education
    "YUMC",   # Yum China
    "ZTO",    # ZTO Express
    "VNET",   # VNET Group
    "TCOM",   # Trip.com
    "EDU",    # New Oriental
    "ZH",     # Zhihu
    "KC",     # Kingsoft Cloud
    "GDS",    # GDS Holdings
    "DOU",    # DouYu
    "TUYA",   # Tuya
    "YJ",     # Yatra
    "MNSO",   # Miniso
    "NAPA",   # Napa
    "YALA",   # Yalla
    "FUFU",   # Funu
    "LX",     # LexinFintech
    "BZ",     # Kanzhun (BOSS Zhipin)
    "BZUN",   # Baozun
    "QFIN",   # Qifu Technology
    "FINV",   # FinVolution
    "LU",     # Lufax
    "TIGR",   # UP Fintech
    "NOAH",   # Noah Holdings
    "CHA",    # Chagee
    "WB",     # Weibo
    "DOYU",   # DouYu
    "OPRA",   # Opera Limited
    "DIDI",   # DiDi Global
    "RLX",    # RLX Tech
    "YMM",    # Full Truck Alliance
    "CPNG",   # Coupang (Korea but commonly analyzed in China context)
    "IQ",     # iQIYI
    "YY",     # JOYY
    "MOMO",   # Hello Group
    "TUYA",   # Tuya
    "BZUN",   # Baozun
    "SECO",   # Secoo
]


def _is_chinese_ticker(ticker: str) -> bool:
    """
    Return True if the ticker should be routed to china-stock-analyst.

    Detection is conservative — default is "not Chinese" (investment-analyst).
    Return True ONLY when one of the following is true:
      1. Explicit China/HK exchange suffix (.SS / .SZ / .SH / .HK / .HKEX)
      2. Pure 6-digit A-share code (e.g. "600519", "000001", "300750")
      3. H-share code with explicit .HK suffix (e.g. "0700.HK")
    """
    if not ticker:
        return False
    t = ticker.strip().upper()

    # Exchange-suffixed tickers
    if t.endswith((".SS", ".SZ", ".SH", ".HK", ".HKEX")):
        return True

    # Pure 6-digit A-share codes
    if re.fullmatch(r"\d{6}", t):
        return True

    # H-share codes with HK prefix like "0700.HK"
    if re.fullmatch(r"\d{4}\.HK", t):
        return True

    return False


def is_china_adr(ticker: str) -> bool:
    """
    Return True if the ticker is a US-listed Chinese ADR (BABA, JD, NIO, etc.).
    Separate from _is_chinese_ticker because ADRs require explicit opt-in to
    route to china-stock-analyst (conservative default).
    """
    if not ticker:
        return False
    return ticker.strip().upper() in CHINA_ADR_WHITELIST


def resolve_skill(ticker: str) -> Dict[str, object]:
    """
    Return a dict describing which analyst skill should be invoked for `ticker`.

    Returns:
        {
            "ticker":       normalized ticker (upper-cased),
            "is_china":     bool,
            "skill":        "investment-analyst" | "china-stock-analyst",
            "script_path":  Path to the analyze.py for that skill,
            "results_dir":  Path to where the skill saves its JSON,
        }
    """
    t = (ticker or "").strip().upper()
    is_china = _is_chinese_ticker(t)

    if is_china and CHINA_STOCK_ANALYST_SCRIPT.exists():
        return {
            "ticker":      t,
            "is_china":    True,
            "skill":       "china-stock-analyst",
            "script_path": CHINA_STOCK_ANALYST_SCRIPT,
            # china-stock-analyst's results dir is skills/<skill>/results/
            "results_dir": CHINA_STOCK_ANALYST_SCRIPT.parent.parent / "results",
        }

    return {
        "ticker":      t,
        "is_china":    False,
        "skill":       "investment-analyst",
        "script_path": INVESTMENT_ANALYST_SCRIPT,
        # investment-analyst's results dir is Skills/analysis_results/
        "results_dir": INVESTMENT_ANALYST_SCRIPT.parent.parent.parent / "analysis_results",
    }


if __name__ == "__main__":
    # Quick CLI: `python3 ticker_router.py TSLA` -> prints routing decision
    import sys
    if len(sys.argv) < 2:
        print("Usage: python3 ticker_router.py <TICKER>")
        sys.exit(1)
    info = resolve_skill(sys.argv[1])
    for k, v in info.items():
        print(f"{k}: {v}")
