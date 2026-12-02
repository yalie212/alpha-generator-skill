#!/usr/bin/env python3
"""
Map investment-analyst JSON output into alpha-generator template placeholders.

The investment-analyst emits free-form prose following a template (not strict JSON),
so this module uses lightweight pattern matching rather than strict field access.
When a section is missing or ambiguous, the mapper falls back to a clear placeholder
that the template engine will mark as TBD, preserving alpha-generator's existing
fill-or-warn behavior.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# Each section in the synthesis block is anchored on a markdown heading and
# captures everything until the next same-level heading. We carry one set of
# patterns per supported language so the same mapper works for both
# investment-analyst (English) and china-stock-analyst (Simplified Chinese).
# The optional `(?:#+\s+)?` prefix tolerates either bare "**Bull Case**" or
# "### **Bull Case**" (some runs add heading levels in front of bolded labels).
SECTION_PATTERNS_EN = {
    "verdict":        re.compile(r"^\s*(?:#+\s+)?\*\*VERDICT\*\*\s*:\s*(.+?)(?:\n|$)", re.IGNORECASE | re.MULTILINE),
    "confidence":     re.compile(r"^\s*(?:#+\s+)?\*\*Confidence\*\*\s*:\s*(.+?)(?:\n|$)", re.IGNORECASE | re.MULTILINE),
    "one_line":       re.compile(r"^\s*(?:#+\s+)?\*\*One-Line Summary\*\*\s*:\s*(.+?)(?:\n|$)", re.IGNORECASE | re.MULTILINE),
    # Tolerate a parenthetical on the same line: "**Bull Case** (3 bullets — ...)" or "### **Bull Case**"
    "bull_case":      re.compile(r"^\s*(?:#+\s+)?\*\*Bull Case\*\*[^\n]*\n+(?:(?!- )[^\n]*\n+)?(.*?)(?=^\s*(?:#+\s+)?\*\*Bear Case\*\*|\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL),
    "bear_case":      re.compile(r"^\s*(?:#+\s+)?\*\*Bear Case\*\*[^\n]*\n+(?:(?!- )[^\n]*\n+)?(.*?)(?=^\s*(?:#+\s+)?\*\*Suggested Action\*\*|\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL),
    "suggested_action": re.compile(r"^\s*(?:#+\s+)?\*\*Suggested Action\*\*[^\n]*\n+(.*?)(?=^\s*(?:#+\s+)?\*\*Key Metric|\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL),
    "key_metric":     re.compile(r"^\s*(?:#+\s+)?\*\*Key Metric to Watch\*\*\s*:\s*(.+?)(?:\n|$)", re.IGNORECASE | re.MULTILINE),
}

SECTION_PATTERNS_ZH = {
    "verdict":        re.compile(r"^\s*(?:#+\s+)?\*\*投资建议\*\*\s*[:：]\s*(.+?)(?:\n|$)", re.MULTILINE),
    "confidence":     re.compile(r"^\s*(?:#+\s+)?\*\*信心等级\*\*\s*[:：]\s*(.+?)(?:\n|$)", re.MULTILINE),
    "one_line":       re.compile(r"^\s*(?:#+\s+)?\*\*一句话总结\*\*\s*[:：]\s*(.+?)(?:\n|$)", re.MULTILINE),
    "bull_case":      re.compile(r"^\s*(?:#+\s+)?\*\*看涨理由\*\*\s*\n+(.*?)(?=^\s*(?:#+\s+)?\*\*看跌理由\*\*|\Z)", re.MULTILINE | re.DOTALL),
    "bear_case":      re.compile(r"^\s*(?:#+\s+)?\*\*看跌理由\*\*\s*\n+(.*?)(?=^\s*(?:#+\s+)?\*\*操作建议\*\*|\Z)", re.MULTILINE | re.DOTALL),
    "suggested_action": re.compile(r"^\s*(?:#+\s+)?\*\*操作建议\*\*[:：\s]*\n+(.*?)(?=^\s*(?:#+\s+)?\*\*(?:关键催化剂|中国风险警示)|\Z)", re.MULTILINE | re.DOTALL),
    "key_metric":     re.compile(r"^\s*(?:#+\s+)?\*\*关键催化剂\*\*\s*(.+?)(?:\n|$)", re.MULTILINE),
}

# Per-analyst block fields. English uses "**Conviction**:" / "**Strengths**" sections;
# Chinese uses "**信念评级**:" / "**优势**" or "**担忧**" sections. We list both per-language.
ANALYST_PATTERNS_EN = {
    "conviction":  re.compile(r"^\s*#+\s*\*\*Conviction\*\*\s*:\s*(.+?)(?:\n|$)", re.IGNORECASE | re.MULTILINE),
    "position":    re.compile(r"^\s*#+\s*\*\*Position\*\*\s*:\s*(.+?)(?:\n|$)", re.IGNORECASE | re.MULTILINE),
    "strengths":   re.compile(r"^\s*#*\s*\*\*(?:Strengths|Tailwinds)\*\*\s*\n+(.*?)(?=^\s*#*\s*\*\*(?:Concerns|Headwinds|Risks|Tail Risks)|^\s*---|^\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL),
    "concerns":    re.compile(r"^\s*#*\s*\*\*(?:Concerns|Headwinds|Risks|Key Risks|Tail Risks)\*\*\s*\n+(.*?)(?=^\s*#*\s*---|\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL),
}

# Chinese analyst fields vary by role (Policy, Value, Growth, Technical, Risk) and
# the model may use any of these synonyms. We list a small set of common bold
# section names and let the downstream code fall back gracefully.
ANALYST_PATTERNS_ZH = {
    # 信念评级 / 风险评级 — conviction
    "conviction":  re.compile(r"\*\*信念评级\*\*\s*[:：]?\s*(.+?)(?:\n|$)"),
    "position":    re.compile(r"\*\*建议仓位\*\*\s*[:：]?\s*(.+?)(?:\n|$)"),
    # Strengths synonyms
    "strengths":   re.compile(r"\*\*(?:优势|利好|政策利好|看涨信号|对冲建议)\*\*\s*\n+(.*?)(?=\n\*\*|\Z)", re.DOTALL),
    # Concerns synonyms
    "concerns":    re.compile(r"\*\*(?:担忧|看跌信号|关键风险|风险)\*\*\s*\n+(.*?)(?=\n\*\*|\Z)", re.DOTALL),
}

# Verdict translations — keep the final output in English so VERDICT_SIZING
# downstream can look up against a single canonical set of keys.
VERDICT_TRANSLATION = {
    # Chinese -> English
    "强烈买入": "STRONG BUY",
    "买入": "BUY",
    "持有": "HOLD",
    "卖出": "SELL",
    "强烈卖出": "STRONG SELL",
    "减持": "SELL",
    "清仓": "STRONG SELL",
    "回避": "SELL",
    # English -> English (no-op)
    "STRONG BUY": "STRONG BUY",
    "BUY": "BUY",
    "HOLD": "HOLD",
    "SELL": "SELL",
    "STRONG SELL": "STRONG SELL",
}

# Suggested-action sub-field name translations.
ACTION_KEY_TRANSLATION = {
    # Chinese -> English
    "建议仓位": "position size",
    "入场策略": "entry strategy",
    "止损位": "stop-loss",
    "投资周期": "time horizon",
    # English -> English
    "position size": "position size",
    "entry strategy": "entry strategy",
    "stop-loss": "stop-loss",
    "time horizon": "time horizon",
}

SECTION_PATTERNS = SECTION_PATTERNS_EN  # backward-compatible alias
ANALYST_PATTERNS = ANALYST_PATTERNS_EN  # backward-compatible alias

# Map verdict text to a friendly position-sizing band.
VERDICT_SIZING = {
    "STRONG BUY":   ("5-10%", "High conviction; consider a full starter position."),
    "BUY":          ("3-5%",  "Constructive; consider scaling in over 2-3 tranches."),
    "HOLD":         ("0%",    "Wait for a clearer setup; no new capital at this time."),
    "SELL":         ("0%",    "Reduce or exit; thesis is breaking down."),
    "STRONG SELL":  ("0%",    "Exit fully; thesis has failed."),
}

# Shared numeric fragment: matches plain numbers as well as thousands-separated
# ones (e.g. "1,005.68"). Using \d{1,5} alone silently fails on any price/cap
# above 999 that the analyst wrote with a comma, which is the common case.
NUM = r"\d{1,3}(?:,\d{3})*(?:\.\d+)?"

# Common "metric: value" patterns found in analyst prose.
METRIC_PATTERNS = {
    "PE_RATIO":   re.compile(r"\bP/?E\b[^\n.]*?(\d{1,3}(?:\.\d+)?)", re.IGNORECASE),
    "PRICE":      re.compile(rf"\$\s?({NUM})"),
    "YTD_RETURN": re.compile(r"YTD[^\n.]*?([+\-]?\d{1,3}\s?%)", re.IGNORECASE),
    "52WK_HIGH":  re.compile(rf"52[- ]?(?:week|w|wk)[^\n.]*?high[^\n.]*?\$?\s?({NUM})", re.IGNORECASE),
    "52WK_LOW":   re.compile(rf"52[- ]?(?:week|w|wk)[^\n.]*?low[^\n.]*?\$?\s?({NUM})", re.IGNORECASE),
}


def _scrape_first(text: str, pattern: str, default: str = "TBD", prefix: str = "", suffix: str = "") -> str:
    """Run a regex; if it matches, return prefix+group+suffix, else default."""
    m = re.search(pattern, text, re.IGNORECASE)
    if not m:
        return default
    return f"{prefix}{m.group(1)}{suffix}"


def _scrape_china_range(text: str) -> str:
    """Extract a 52-week or recent-trading range from Chinese analyst prose."""
    # Common Chinese phrasings: "价格区间: 50-60元", "波动区间: ¥48–51", "区间 40-42元"
    m = re.search(r"(?:价格区间|波动区间|区间|支持区间|入场区间)[:：]?\s*[¥￥]?\s*(\d{1,4}(?:\.\d+)?)\s*[\-–~至]\s*[¥￥]?\s*(\d{1,4}(?:\.\d+)?)\s*元?", text)
    if m:
        return f"¥{m.group(1)} - ¥{m.group(2)}"
    return "TBD"


def detect_language(analysis: dict) -> str:
    """
    Return 'zh' if the synthesis block contains Chinese section headers
    (china-stock-analyst output), otherwise 'en' (investment-analyst).
    Falls back to 'en' if the synthesis is empty or ambiguous.
    """
    synthesis = (analysis or {}).get("synthesis", "") or ""
    if not synthesis:
        # No synthesis to inspect; assume English (investment-analyst default).
        return "en"
    zh_markers = ("投资建议", "信心等级", "一句话总结", "看涨理由", "看跌理由", "操作建议")
    if any(m in synthesis for m in zh_markers):
        return "zh"
    return "en"


def _bullets_to_prose(bullets: str) -> str:
    """Convert a list of bullets into a flowing prose paragraph for natural PDF output."""
    if not bullets:
        return ""
    items = []
    for line in bullets.splitlines():
        stripped = line.strip()
        # Recognize bullet prefix only when followed by a space, and not when it's a
        # bolded label like "**Rates**:" (the bold markers would otherwise be eaten).
        if stripped.startswith("- "):
            stripped = stripped[2:].strip()
        elif re.match(r"^\*\s", stripped) or stripped.startswith("\u2022 "):
            stripped = re.sub(r"^[\*\u2022]\s*", "", stripped)
        if stripped and not re.match(r"^[-]{2,}\s*$", stripped) and stripped != "--":
            items.append(stripped)
    if not items:
        return ""
    # Each bullet is already a full sentence ending in its own period; strip it
    # before rejoining so the prose ends in exactly one period, not "., ".
    items = [it.rstrip(".") for it in items]
    if len(items) == 1:
        return items[0] + "."
    if len(items) == 2:
        return f"{items[0]}, and {items[1]}."
    return ", ".join(items[:-1]) + f", and {items[-1]}."


def _bullets_to_prose_zh(bullets: str) -> str:
    """Chinese variant: join bullets with semicolons for a natural Chinese read."""
    if not bullets:
        return ""
    items = []
    for line in bullets.splitlines():
        line = re.sub(r"^[\-\*\u2022\d\.]+\s*", "", line.strip())
        if line:
            items.append(line)
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]}；{items[1]}。"
    return "；".join(items[:-1]) + f"；{items[-1]}。"


def _extract_section(text: str, key: str, language: str = "en") -> str:
    """Run a SECTION_PATTERNS regex against text and return the captured group, trimmed."""
    if not text:
        return ""
    table = SECTION_PATTERNS_ZH if language == "zh" else SECTION_PATTERNS_EN
    pat = table.get(key)
    if pat is None:
        return ""
    m = pat.search(text)
    if not m:
        return ""
    return m.group(1).strip()


def _extract_analyst_block(analysis: str, language: str = "en") -> dict:
    """Parse a single analyst's free-form prose into structured fields."""
    out = {}
    table = ANALYST_PATTERNS_ZH if language == "zh" else ANALYST_PATTERNS_EN
    for key, pat in table.items():
        m = pat.search(analysis or "")
        out[key] = m.group(1).strip() if m else ""
    return out


def _parse_suggested_action(action_text: str, language: str = "en") -> dict:
    """
    Pull position-size / entry / stop-loss / time-horizon from the action block.

    Handles two layouts:
      * Linear: "Position size: 3-5%"  /  "建议仓位：3-5%"
      * Table:  "| **建议仓位** | 3-5% (cell) |"
    """
    fields = {}
    if not action_text:
        return fields
    for line in action_text.splitlines():
        line = line.strip()
        if not line:
            continue
        # Strip bullet prefix
        line = re.sub(r"^[-\u2022*]\s*", "", line)
        # Table-cell layout: | **建议仓位** | value |
        cells = [c.strip() for c in line.strip("|").split("|") if c.strip()]
        if len(cells) >= 2:
            for i, c in enumerate(cells):
                key = c.lower().replace("**", "").strip()
                translated = ACTION_KEY_TRANSLATION.get(key, key)
                # If the cell is a known key, pair it with the next cell
                if translated in ACTION_KEY_TRANSLATION.values() and i + 1 < len(cells):
                    value = re.sub(r"^\*+|\*+$", "", cells[i + 1]).strip()
                    if value and translated not in fields:
                        fields[translated] = value
            continue
        # Linear layout: "建议仓位: 3-5%" or "Position size: 3-5%"
        if ":" in line or "：" in line:
            sep = ":" if ":" in line else "："
            k, v = line.split(sep, 1)
            k = k.strip().lower().replace("**", "")
            translated = ACTION_KEY_TRANSLATION.get(k, k)
            v = v.strip().replace("**", "")
            if translated in ACTION_KEY_TRANSLATION.values():
                fields[translated] = v
    return fields


def _translate_verdict(verdict: str) -> str:
    """Map a verdict (English or Chinese) to the canonical English verdict key."""
    if not verdict:
        return ""
    v = verdict.strip()
    # First try direct match.
    if v.upper() in VERDICT_SIZING:
        return v.upper()
    # Then try a Chinese keyword match (handles "买入 / 加仓" style variants).
    for zh, en in VERDICT_TRANSLATION.items():
        if zh in v:
            return en
    return v.upper() if v.upper() in VERDICT_SIZING else v


def _collect_strengths_concerns(perspectives: dict, language: str = "en") -> Tuple[List[str], List[str]]:
    """Gather all strengths and concerns across the 5 analysts; dedupe roughly."""
    strengths, concerns = [], []
    for name, analysis in (perspectives or {}).items():
        block = _extract_analyst_block(analysis or "")
        for s in (block.get("strengths") or "").splitlines():
            s = s.strip()
            if not s:
                continue
            s = re.sub(r"^[\-\*\u2022]\s*", "", s)
            if s and s not in strengths:
                strengths.append(s)
        for c in (block.get("concerns") or "").splitlines():
            c = c.strip()
            if not c:
                continue
            c = re.sub(r"^[\-\*\u2022]\s*", "", c)
            if c and c not in concerns:
                concerns.append(c)
    return strengths, concerns


def _format_risk_matrix(perspectives: dict, language: str = "en") -> str:
    """Build a Risk Matrix table from the Risk analyst's concerns."""
    risk_name = "Risk" if language == "en" else "风险"
    risk_text = (perspectives or {}).get(risk_name, "") or ""
    if not risk_text and language == "zh":
        # Some Chinese analyses file the risk block under 风险 or 关键风险
        risk_text = (perspectives or {}).get("Risk", "") or ""
    block = _extract_analyst_block(risk_text, language=language)
    concerns_raw = block.get("concerns", "")
    concerns = []
    for line in concerns_raw.splitlines():
        line = re.sub(r"^[\-\*\u2022\d\.]+\s*", "", line.strip())
        if line and line not in concerns:
            concerns.append(line)

    rows = []
    severity_words_zh = ("极高", "高")
    for i, c in enumerate(concerns[:3]):
        # Strip leading "1. " / "2. " numbering.
        body = re.sub(r"^\d+\.\s*", "", c)
        # Title = first **bolded** phrase (e.g. "Capex / Dilution Risk").
        title_match = re.match(r"\*\*(.+?)\*\*", body)
        title = title_match.group(1) if title_match else body.split("—")[0].strip(" *")
        # Probability = the bold word right after the em-dash (Likely / Possible / Rare / etc.).
        prob_match = re.search(r"—\s*\*\*(Likely|Probable|Possible|Unlikely|Rare|Certain)\.?\*\*", body)
        prob_word = prob_match.group(1) if prob_match else ""
        prob_map_en = {"Likely": "High", "Probable": "High", "Possible": "Medium", "Unlikely": "Low", "Rare": "Low", "Certain": "High"}
        probability = prob_map_en.get(prob_word, "Medium")
        if language == "zh" and any(w in title for w in severity_words_zh):
            probability = "High"
        # Escape any pipe chars so the markdown table renders cleanly.
        title = title.replace("|", "/")
        # Severity: top-row risks (capex/dilution) get High; otherwise Medium.
        severity = "High" if i == 0 or prob_word in ("Likely", "Probable", "Certain") else "Medium"
        rows.append(f"| {title} | {probability} | High | {severity} |")

    killer = ""
    for name, analysis in (perspectives or {}).items():
        text = (analysis or "").lower()
        if any(kw in text for kw in ("thesis killer", "tail risk", "catastrophic")):
            killer = f"{name} flagged a tail scenario"
            break
    if not killer:
        killer = "Macro shock or sudden multiple compression" if language == "en" else "宏观冲击或估值急剧压缩"
    killer_escaped = killer.replace("|", "\\|")
    rows.append(f"| {killer_escaped} | Low | High | High |")

    header = (
        "| Risk | Prob. | Impact | Severity |\n"
        "| --- | --- | --- | --- |"
    )
    return "\n".join([header, *rows]) if rows else f"{header}\n| TBD | TBD | TBD | TBD |"


def _format_catalysts(perspectives: dict, key_metric: str, language: str = "en") -> Tuple[str, str, str]:
    """Pull short/medium/long-term catalysts from analysts and key metric from synthesis."""
    if language == "zh":
        short = key_metric or "季报与近期执行里程碑"
        med = "板块轮动、政策落地、2-3 个季度盈利趋势。"
        long = "结构性行业趋势、监管演进与多年资本开支周期。"
        return short, med, long
    short = key_metric or "Quarterly earnings and near-term execution milestones"
    med = "Sector rotation, policy decisions, and 2-3 quarter earnings trajectory."
    long = "Structural industry trends, regulatory evolution, and multi-year capex cycle."
    return short, med, long





def _format_executive_summary(verdict: str, confidence: str, one_line: str, language: str = "en", num_analysts: int | None = None) -> str:
    """Build the executive summary block, prefixing the source attribution."""
    # Normalize the verdict to the canonical English key for downstream sizing.
    canonical = _translate_verdict(verdict) or "BUY"
    confidence = (confidence or "Medium").strip()
    if language == "zh":
        zh_verdict_map = {
            "STRONG BUY": "强烈买入",
            "BUY": "买入",
            "HOLD": "持有",
            "SELL": "卖出",
            "STRONG SELL": "强烈卖出",
        }
        zh_verdict = zh_verdict_map.get(canonical, canonical)
        prefix = f"_数据来源：{num_analysts} 位中国分析师研究综合（{zh_verdict}）。_"
        body = f"我们评级：{zh_verdict}。信心等级为{confidence}。"
        if one_line:
            body += f" {one_line}"
        return f"{prefix}\n\n{body}"
    prefix = f"_Source: {num_analysts or 'N'}-analyst investment research synthesis ({canonical})._"
    body = f"We rate {canonical}. Confidence is {confidence}."
    if one_line:
        body += f" {one_line}"
    return f"{prefix}\n\n{body}"




def _count_analyst_perspectives(perspectives):
    """Count genuine analyst perspectives in the perspectives dict.

    The investment-analyst skill defines 7 analysts (Value, Growth, Macro,
    Technical, Risk, Sentiment, Options). However, older JSONs and some
    experimental runs may also include a \"Base\" key containing the
    shared prompt framework output rather than a standalone analyst.

    This helper returns the count of analyst perspectives that look like
    genuine analyst output (i.e. NOT the shared Base framework). When the
    Base key is present, it is excluded from the count because the Base
    prompt is a shared template, not a unique analyst perspective.
    """
    if not perspectives:
        return 0
    count = len(perspectives)
    # The "Base" key in perspectives is the shared prompt framework output
    # (see Skills/investment-analyst/analysts/Base/SKILL.md). It is a
    # template, not a standalone analyst perspective, so we exclude it
    # from the headline count. The Base key may be present in any run
    # because the framework prompt is loaded by every analyst; the actual
    # analyst output goes under the role-specific keys (Value, Growth,
    # Macro, Technical, Risk, Sentiment, Options).
    if "Base" in perspectives:
        count -= 1
    return count


def _format_market_context(perspectives: dict, language: str = "en") -> str:
    """
    Pull the Macro analyst's block and condense it into market context prose.
    For Chinese synthesis, the Macro analyst is replaced by the Policy analyst
    (the closest equivalent for China market context).
    """
    if language == "zh":
        primary = (perspectives or {}).get("Policy", "") or ""
        # If Policy is empty, fall back to Value (often has the macro read in China)
        if not primary:
            primary = (perspectives or {}).get("Value", "") or ""
    else:
        primary = (perspectives or {}).get("Macro", "") or ""
    block = _extract_analyst_block(primary, language=language)
    pieces = []
    for c in (block.get("strengths") or "").splitlines():
        c = c.strip()
        if c:
            pieces.append(re.sub(r"^[\-\*\u2022]\s*", "", c))
    if not pieces:
        return ""
    if language == "zh":
        return _bullets_to_prose_zh("\n".join(pieces[:3]))
    return _bullets_to_prose("\n".join(pieces[:3]))


def _format_asset_overview(perspectives: dict, language: str = "en", context: str = "") -> dict:
    """Scrape common metrics (price, P/E, 52w range, YTD, market cap) from analyst prose.

    Fix #2 (2026-06-30): Also scan the `context` block. The investment-analyst
    dumps its raw research output (current price, market cap, 52w range, YTD,
    etc.) into the top-level `context` field. The original mapper only scanned
    `perspectives`, so the asset-overview table came up blank whenever the
    analyst prose didn't restate those figures verbatim. We now union the two
    sources, preferring structured lookups (e.g. "**Last close:** $X") from
    the context block over noisy regex matches in perspectives.
    """
    out = {
        "CURRENT_PRICE": "TBD",
        "PE_RATIO":      "TBD",
        "YTD_RETURN":    "TBD",
        "52WK_RANGE":    "TBD",
        "MARKET_CAP":    "TBD",
        "DIV_YIELD":     "TBD",
    }

    # Pull perspective prose and prepend the context block. The context is
    # usually the richest source for the headline numbers; perspectives are
    # useful as a fallback (and for P/E which often only appears there).
    perspective_blob = "\n".join((p or "") for p in (perspectives or {}).values())
    blob = (context or "") + "\n" + perspective_blob

    if language == "zh":
        # Chinese analysts use 元 instead of $ and talk about 估值 (valuation) /
        # 市盈率 (P/E) / 涨幅 (YTD gain) / 价格区间 (price range). Patterns:
        out["CURRENT_PRICE"] = _scrape_first(blob, r"价格\s*[:：]?\s*¥?\s*(\d{1,5}(?:\.\d+)?)\s*元?", default="TBD", prefix="¥", suffix="元")
        out["PE_RATIO"]      = _scrape_first(blob, r"市盈率\s*[:：]?\s*(?:约)?\s*(\d{1,3}(?:\.\d+)?)", default="TBD")
        out["YTD_RETURN"]    = _scrape_first(blob, r"年内(?:涨幅|回报|表现)\s*[:：]?\s*([+\-]?\d{1,3}(?:\.\d+)?)\s*%", default="TBD", suffix="%")
        out["52WK_RANGE"]    = _scrape_china_range(blob)
        return out

    # 1. Structured lookups from the context block first. The investment-analyst
    #    output uses patterns like:
    #      **Last close:** $2.68 (Jun 29, 2026)
    #      **52-week range:** $1.54 – $11.49
    #      **Market cap:** $365.6M
    #      **YTD ...** -19.76%
    #    These are far more reliable than the generic METRIC_PATTERNS regexes.
    structured_patterns = [
        # NOTE: The investment-analyst context block uses lines like
        #   - **Last close:** $2.68 (Jun 29, 2026)
        #   - **52-week range:** $1.54 – $11.49
        #   - **Market cap:** $365.6M
        #   - **P/E (TTM):** N/M (net losses)
        # i.e. the label and the colon are INSIDE the bold, and the value is OUTSIDE.
        # Patterns below are written to match this format.
        ("CURRENT_PRICE", rf"\*\*\s*(?:Last\s+)?(?:close|price|spot)\s*(?:\([^)]*\))?\s*:?\*\*\s*(?:\([^)]*\))?\s*[:：]?\s*~?\s*\$?\s*({NUM})", "PRICE_CTX"),
        ("MARKET_CAP",    rf"\*\*\s*market\s*cap\s*:?\*\*\s*[:；]?\s*~?\s*\$?\s*({NUM})\s*([BMK])?", "MKT_CAP_CTX"),
        ("52WK_RANGE",    rf"\*\*\s*52[-\s]?week\s*range\s*:?\*\*\s*[:：]?\s*~?\s*\$?\s*({NUM})\s*[–\-~—]\s*\$?\s*({NUM})", "52W_RANGE_CTX"),
        # YTD return — two common formats:
        #   (a) "**YTD -19.76%**" (label and value both inside the bold)
        #   (b) "**YTD Return:** -19.76%"
        #   (c) "**YTD:** -19.76%" or "YTD return -19.76%"
        # We accept any of these by looking for a signed percentage within ~40 chars
        # after the YTD token, regardless of whether the asterisks have already
        # closed. This is more forgiving than the original strict pattern.
        ("YTD_RETURN",    r"YTD[^\.\n]{0,40}?([+\-]\d{1,3}(?:\.\d+)?)\s*%", "YTD_CTX"),
        # P/E — accept:
        #   "**P/E (TTM):** N/M"           (label+colon inside bold, value outside)
        #   "**P/E:** 21.5"                (no parenthetical)
        #   "**Trailing P/E** | 21.5x"     (table-cell format with `**` then `|`)
        #   "**P/E** 21.5"                 (no colon)
        # We capture up to next "**" / newline / `,` / `;` / `|` to allow table
        # like "P/E: 21.5x (forward)".
        ("PE_RATIO",      r"\*\*\s*(?:Trailing\s+)?P/?E\s*(?:\(TTM\))?\s*:?\*\*\s*\|?\s*[:：]?\s*([^\n,;|(]+?)(?=\s*\*\*|\s*[,\n;|(]|\s*$)", "PE_CTX"),
    ]
    for key, pat, _ in structured_patterns:
        m = re.search(pat, blob, re.IGNORECASE)
        if not m:
            continue
        if key == "CURRENT_PRICE":
            out["CURRENT_PRICE"] = f"${m.group(1)}"
        elif key == "MARKET_CAP":
            unit = m.group(2) or "M"
            out["MARKET_CAP"] = f"${m.group(1)}{unit}"
        elif key == "52WK_RANGE":
            out["52WK_RANGE"] = f"${m.group(1)} - ${m.group(2)}"
        elif key == "YTD_RETURN":
            out["YTD_RETURN"] = f"{m.group(1)}%"
        elif key == "PE_RATIO":
            val = m.group(1).strip()
            # Strip trailing table artifacts (pipes, brackets, footnote markers)
            # that may survive the capture.
            val = re.sub(r"\s+\\[\^[0-9]+\\]\s*", "", val)
            # Normalize common "N/M" or "N/A" sentinels
            if val.upper().rstrip() in ("N/M", "N/A", "NM", "NA", "NEGATIVE", "—"):  # noqa: RUF001
                val = "N/M (net losses)" if val.upper() in ("N/M", "NM") else "N/A"
            out["PE_RATIO"] = val

    # 2. Table-format fallback. Some investment-analyst runs emit a markdown
    #    table in the context block:
    #      | Last price | **$36.67** (–4.80% on the day) |
    #      | 52-week range | **$19.66 – $47.18** |
    #      | Market cap | $14.09B |
    #    The structured pass above misses this format because the label isn't
    #    bolded. We scan for the well-known table labels next.
    table_label_map = [
        ("CURRENT_PRICE", rf"\|\s*(?:Last\s+)?(?:price|close|spot)\s*\|[^\n]*?\$?({NUM})", "${}"),
        ("MARKET_CAP",    rf"\|\s*Market\s*cap\s*\|[^\n]*?\$?({NUM})\s*([BMK])?", "${}{}"),
        ("52WK_RANGE",    rf"\|\s*52[-\s]?week\s*range\s*\|[^\n]*?\$?({NUM})\s*[–\-~—]\s*\$?({NUM})", "${} - ${}"),
        ("PE_RATIO",      r"\|\s*(?:Trailing\s+)?P/E(?:\s+Ratio)?\s*\|[^\n]*?(\d{1,3}(?:\.\d+)?)", "${}"),
    ]
    for key, pat, fmt in table_label_map:
        if out[key] != "TBD":
            continue
        m = re.search(pat, context, re.IGNORECASE)
        if not m:
            continue
        if key == "MARKET_CAP":
            unit = m.group(2) or "M"
            out[key] = fmt.format(m.group(1), unit)
        elif key == "52WK_RANGE":
            out[key] = fmt.format(m.group(1), m.group(2))
        else:
            out[key] = fmt.format(m.group(1))

    # 3. Conservative fallback to the generic METRIC_PATTERNS for fields the
    #    structured and table passes missed. We only use this on the
    #    context block (not perspectives) to avoid catching unrelated
    #    numbers in analyst prose (e.g. "Anthropic's ~$350–380B valuation"
    #    being picked up as the stock price).
    if out["PE_RATIO"] == "TBD":
        # Require the digit NOT to be followed by another digit (so we capture
        # "21" not "2" from "21x") and NOT preceded by an opening bracket
        # (which would be a footnote marker like [^1]) and not in an
        # "Nx" or "xx" multiplier form.
        m = re.search(r"(?<![\w/.])P/?E\b[\s*|:(：~]*(?:Ratio|\([^)]*\))?[\s*|:(：~]*?(-?\d{1,3}(?:\.\d+)?)(?=[xX\s*|)\n,;.\-]|$)", context, re.IGNORECASE)
        if m:
            out["PE_RATIO"] = m.group(1)
    if out["CURRENT_PRICE"] == "TBD":
        m = METRIC_PATTERNS["PRICE"].search(context)
        if m:
            out["CURRENT_PRICE"] = f"${m.group(1)}"
    if out["YTD_RETURN"] == "TBD":
        m = METRIC_PATTERNS["YTD_RETURN"].search(context)
        if m:
            out["YTD_RETURN"] = m.group(1).replace(" ", "")
    if out["52WK_RANGE"] == "TBD":
        hi = METRIC_PATTERNS["52WK_HIGH"].search(context)
        lo = METRIC_PATTERNS["52WK_LOW"].search(context)
        if hi and lo:
            out["52WK_RANGE"] = f"${lo.group(1)} - ${hi.group(1)}"

    # 4. Post-extraction validation + N/M auto-detection.
    #    The investment-analyst often reports "P/E: 21x" but ALSO notes
    #    "trailing P/E: N/M (net losses)" earlier in the same line. We
    #    don't want to surface a single-digit P/E (1, 2) when the
    #    underlying company is unprofitable — that's almost always a
    #    stray footnote digit or a multiplier being misread.
    #    Same logic for implausible market caps and inverted 52w ranges.
    if out["PE_RATIO"] not in ("TBD",) and re.match(r"^\d+(\.\d+)?$", out["PE_RATIO"]):
        pe_num = float(out["PE_RATIO"])
        # Reject P/E ≤ 2 — usually a footnote digit or a "Nx" multiplier fragment
        if pe_num <= 2:
            out["PE_RATIO"] = "N/M" if re.search(r"loss|deficit|N/M|N/?A", context, re.IGNORECASE) else "TBD"

    # Look for an explicit "Trailing P/E: N/M" or "P/E (TTM): N/M" override
    # that the structured pass might have missed. This wins over any
    # numeric value we picked up.
    # IMPORTANT: anchor the N/M token to be IMMEDIATELY after the P/E label
    # (within ~5 chars, only allowing parenthetical, colon, space, period).
    # The previous version allowed 40 chars of arbitrary text between P/E
    # and N/M, which matched noise like "P/E" inside URL slugs
    # ("/alibaba-pentagon-china") and incorrectly clobbered valid P/Es.
    if re.search(
        r"(?:Trailing\s+)?P/?E\s*(?:\([^)]*\))?\s*[:：]?\s*(N/?M|N/?A|net\s+losses?)\b",
        context,
        re.IGNORECASE,
    ):
        out["PE_RATIO"] = "N/M (net losses)"

    # 52w range sanity: low must be < high
    if out["52WK_RANGE"] != "TBD":
        m = re.match(rf"\$({NUM})\s*-\s*\$({NUM})", out["52WK_RANGE"])
        if m and float(m.group(1).replace(",", "")) >= float(m.group(2).replace(",", "")):
            out["52WK_RANGE"] = "TBD"  # inverted range — discard and let the conservative pass retry

    return out


def _format_scenarios(synthesis: str, perspectives: dict = None, language: str = "en", current_price: str = None, context: str = "") -> dict:
    """Build 4-box scenario block.

    Fix #3 (2026-06-30): Pull scenario price targets from the synthesis and
    analyst prose instead of returning TBD. Common patterns the investment-
    analyst uses:
      * Bull:    "Average price target is $6.50" / "implying ~140% upside"
      * Bear:    "retest of $2.00" / "$1.48 52-week low" / "could fall to $X"
      * Base:    "fair value ~$X" / "trading toward $X"
      * Killer:  "$0.50 if permit denied" / "go to zero"
    Each scenario's price field is best-effort: it picks the first clean
    dollar amount in the matched narrative. We capture the surrounding
    context for the "assumptions" column so the table still tells a story
    even if the dollar amount is a coin-flip.
    """
    perspectives = perspectives or {}
    if language == "zh":
        return {
            "BASE_PROB":   "40",
            "BASE_PRICE":  "TBD",
            "BASE_ASSUMPTIONS": "基于当前条件的中性假设。",
            "BEAR_PROB":   "25",
            "BEAR_PRICE":  "TBD",
            "BEAR_ASSUMPTIONS": "不利但合理的下行情景。",
            "BULL_PROB":   "25",
            "BULL_PRICE":  "TBD",
            "BULL_ASSUMPTIONS": "有利上行情景与正向催化剂。",
            "KILLER_PROB": "10",
            "KILLER_PRICE": "TBD",
            "KILLER_ASSUMPTIONS": "低概率高影响的投资逻辑杀手。",
        }

    def _to_float(price_str):
        try:
            return float(price_str.lstrip("$").replace(",", ""))
        except (ValueError, AttributeError):
            return None

    cur_val = _to_float(current_price) if current_price else None

    # 1. Extract explicit analyst price targets first (highest-quality source).
    #    The synthesis usually lists sell-side targets, but the investment-
    #    analyst's raw `context` block often carries the actual consensus
    #    figure (e.g. "**Consensus 12-month price target:** $941.17") since
    #    that's where the initial research dump lands. Search both.
    #    Also search analyst perspectives (Sentiment often quotes the
    #    "mean 12-month price target" figure, e.g. COST 2026-07-01 had
    #    "$1,058 (~13% upside)" inside the Sentiment block).
    combined = synthesis + "\n" + (context or "")
    perspective_text = ""
    if isinstance(perspectives, dict):
        perspective_text = "\n".join(str(v) for v in perspectives.values() if v)
    combined_with_persp = combined + "\n" + perspective_text
    avg_target = None
    target_range = None
    # Accept: "average/consensus/mean" prefix OR a bare "12-month price target"
    # so the Sentiment analyst's "mean 12-month price target of ~$1,058" matches.
    NUM = r"\d{1,3}(?:,\d{3})*(?:\.\d+)?"
    m = re.search(
        r"(?:average|consensus|mean|median)\s+(?:\d{1,2}[-\s]?(?:month|mo|year|yr)s?\s+)?(?:price\s+)?target[^.\n]*?\$?\s*(" + NUM + r")",
        combined_with_persp, re.IGNORECASE,
    )
    if m:
        avg_target = f"${m.group(1)}"
    if avg_target is None:
        m = re.search(
            r"(?:\d{1,2}[-\s]?(?:month|mo|year|yr)s?\s+)?price\s+target(?:\s+of)?\s+(?:is|of|=|at|~)?\s*\$?(" + NUM + r")",
            combined_with_persp, re.IGNORECASE,
        )
        if m:
            avg_target = f"${m.group(1)}"
    m = re.search(
        r"price\s+target[^.\n]*?(?:range\s*)?\$?\s*(" + NUM + r")\s*[–\-~—]\s*\$?\s*(" + NUM + r")",
        combined_with_persp, re.IGNORECASE,
    )
    if m:
        target_range = (m.group(1), m.group(2))

    # 2. Bull-case extraction: prefer the explicit target over implied upside.
    bull_price = "TBD"
    bull_assumptions = "Favorable upside scenario with positive catalysts."
    if avg_target:
        bull_price = avg_target
        bull_assumptions = "Sell-side targets are being raised into the drawdown; market re-rates toward consensus."
    elif target_range:
        bull_price = f"${target_range[1]}"

    # 3. Bear-case extraction: look for explicit downside levels.
    #    The NUM pattern tolerates thousands-separator commas so "retest of
    #    $1,000" no longer gets truncated to "$1" (COST 2026-07-01 bug).
    #    Highest-priority source: the Value analyst's "Fair Value Estimate"
    #    when it implies 5-25% downside (the canonical bear anchor in HOLD
    #    verdicts). Falls back to literal "retest of $X" / "fall to $X"
    #    phrasing in the synthesis.
    bear_price = "TBD"
    bear_assumptions = "Adverse but plausible downside scenario."
    value_persp = (perspectives.get("Value", "") or "") if isinstance(perspectives, dict) else ""
    if value_persp and cur_val:
        # Find "Fair Value Estimate" with surrounding $X.YY in the Value
        # perspective. Only accept if it implies 5-25% downside vs current
        # (a real bear anchor, not just a soft-pullback target).
        m = re.search(
            r"fair\s+value\s+estimate[^.\n]*?\$?\s*(" + NUM + r")",
            value_persp, re.IGNORECASE,
        )
        if m:
            fv = float(m.group(1).replace(",", ""))
            if cur_val and 0.65 * cur_val <= fv <= 0.95 * cur_val:
                bear_price = f"${m.group(1)}"
                bear_assumptions = "Multiple compresses to a normalized-EPS multiple; deceleration confirms thesis."
    if bear_price == "TBD":
        bear_patterns = [
            # "bear case $X" / "bear $X" / "bear scenario $X"
            r"bear\s+(?:case|scenario)\s+\$?\s*(" + NUM + r")",
            # "retest of $2.00" / "retest of $1,000" / "retest of $1.48 52-w low"
            r"retest\s+of\s+\$?\s*(" + NUM + r")",
            # "could fall to $X" / "tumble to $X"
            r"(?:fall|tumble|drop|plunge|slip)\s+(?:to|toward|back to)\s+\$?\s*(" + NUM + r")",
            # "$X downside target" / "downside of $X"
            r"downside\s+(?:target|of)\s+\$?\s*(" + NUM + r")",
        ]
        for pat in bear_patterns:
            m = re.search(pat, synthesis, re.IGNORECASE)
            if m:
                bear_price = f"${m.group(1)}"
                bear_assumptions = "Technical support breaks; downside target realized."
                break

    # 4. Base-case extraction.
    #    Two sources, in priority order:
    #    (a) explicit "stabilize / range / consolidate / trading at" anchor
    #        in the synthesis or Value perspective
    #    (b) the confirmed current price — a HOLD verdict's natural base
    #        case is "range-bound near current", and the analyst usually
    #        does not state this explicitly. Defaulting Base to current
    #        price is more useful than TBD for a HOLD conviction.
    base_price = "TBD"
    base_assumptions = "Range-bound near current; modest multiple compression offset by mid-single-digit top-line CAGR."
    base_patterns = [
        r"stabilize[sd]?\s+(?:around|near|at)\s+\$?\s*(" + NUM + r")",
        r"consolidate\s+(?:around|near|at)\s+\$?\s*(" + NUM + r")",
        r"range-?bound\s+(?:around|near|at)\s+\$?\s*(" + NUM + r")",
        r"trading\s+(?:at|toward|back\s+to)\s+\$?\s*(" + NUM + r")",
        r"fair\s+value[^.\n]*?\$?\s*(" + NUM + r")",
    ]
    for pat in base_patterns:
        m = re.search(pat, value_persp + "\n" + synthesis, re.IGNORECASE)
        if m:
            extracted = float(m.group(1).replace(",", ""))
            if cur_val and 0.85 * cur_val <= extracted <= 1.15 * cur_val:
                base_price = f"${m.group(1)}"
                base_assumptions = "Stabilization around current levels; thesis consolidation without major re-rating."
                break
            # else: this was a bear-anchored fair value — keep searching
    # Fallback: for HOLD verdicts with no clean "consolidate" anchor, use
    # the current price as the natural range-bound base case. This is more
    # useful than TBD because the reader can see the asymmetry around spot.
    if base_price == "TBD" and cur_val:
        base_price = f"${cur_val:,.2f}" if current_price and "." in current_price else f"${int(cur_val)}"
        base_assumptions = "Range-bound near current; modest multiple compression offset by mid-single-digit top-line CAGR."

    # Pullback/entry-zone fallback: only if Base is still TBD AND the
    # entry price is broadly near current (within 0.85x-1.0x). Deep pullback
    # floors (e.g. COST $720 lower bound) are bear targets, not base.
    if base_price == "TBD" and cur_val:
        m = re.search(
            r"(?:pullback|entry|re-?entry|accumulate|buy the dip)\s+(?:to|at|near|toward)?\s*\$?(" + NUM + r")",
            synthesis + "\n" + value_persp, re.IGNORECASE,
        )
        if m:
            extracted = float(m.group(1).replace(",", ""))
            if 0.85 * cur_val <= extracted <= 1.0 * cur_val:
                base_price = f"${m.group(1)}"
                base_assumptions = "Pullback/entry zone reached; thesis re-rates from a healthier multiple."

    # 5. Killer-case extraction.
    #    Highest-priority source: the analyst's deep-pullback / "below $X"
    #    floor — the lower bound of an entry zone, or an explicit "below"
    #    / "stop-loss" / "thesis-weakener" level. The killer is rarely
    #    stated as a "thesis killer" header; it usually lives inside the
    #    pullback/trap phrasing.
    killer_price = "TBD"
    killer_assumptions = "Low-probability, high-impact thesis killer."
    full_text = synthesis + "\n" + value_persp + "\n" + (
        (perspectives.get("Risk", "") or "") if isinstance(perspectives, dict) else ""
    )
    if full_text and cur_val:
        # 5a. Lower bound of a pullback range: "pullback to $700-$780"
        m = re.search(
            r"(?:pullback|entry|re-?entry|fall|drop)\s+(?:to|of)\s+\$?(" + NUM + r")\s*[–\-~—]\s*\$?(" + NUM + r")",
            full_text, re.IGNORECASE,
        )
        if m:
            lower = float(m.group(1).replace(",", ""))
            upper = float(m.group(2).replace(",", ""))
            if cur_val and 0.55 * cur_val <= lower <= 0.95 * cur_val and lower < upper:
                killer_price = f"${m.group(1)}"
                killer_assumptions = "Sustained compression / structural deceleration; lower bound of pullback zone."
        # 5b. "below $X" / "trim below $X" / "stop-loss $X" floor
        if killer_price == "TBD":
            m = re.search(
                r"(?:below|trim\s+below|cut\s+below|stop-?loss\s+(?:at|of)?|thesis-?weakener|break(?:s|ing)?\s+below)\s+\$?(" + NUM + r")",
                full_text, re.IGNORECASE,
            )
            if m:
                floor_val = float(m.group(1).replace(",", ""))
                if cur_val and 0.55 * cur_val <= floor_val <= 0.95 * cur_val:
                    killer_price = f"${m.group(1)}"
                    killer_assumptions = "Stop-loss / thesis-weakener level triggers a structural de-rate."
        # 5c. "thesis killer" header (rare, but match if present)
        if killer_price == "TBD":
            m = re.search(
                r"thesis\s+killer[^.\n]*?\$?\s*(" + NUM + r")",
                full_text, re.IGNORECASE,
            )
            if m:
                kv = float(m.group(1).replace(",", ""))
                if cur_val and kv <= cur_val:
                    killer_price = f"${m.group(1)}"
                    killer_assumptions = "Permit/regulatory denial, dilutive restructuring, or asset impairment."

    # 6. Plausibility guard: analyst prose sometimes mixes in stale/hallucinated
    #    price levels (e.g. a Value analyst quoting a "fair value" from an old
    #    training cutoff that's 2-3x off the actual current price, likely from
    #    a stock split or just wrong training data). A directionally-wrong or
    #    wildly-off scenario price is worse than TBD, so validate each against
    #    the confirmed current price before returning.
    if cur_val:
        base_val = _to_float(base_price)
        if base_val is not None and not (0.7 * cur_val <= base_val <= 1.3 * cur_val):
            base_price = "TBD"
            base_assumptions = "Moderate assumptions based on current conditions."
        bull_val = _to_float(bull_price)
        if bull_val is not None and bull_val < 0.95 * cur_val:
            bull_price = "TBD"
            bull_assumptions = "Favorable upside scenario with positive catalysts."
        bear_val = _to_float(bear_price)
        if bear_val is not None and bear_val > 1.05 * cur_val:
            bear_price = "TBD"
            bear_assumptions = "Adverse but plausible downside scenario."
        killer_val = _to_float(killer_price)
        if killer_val is not None and killer_val > cur_val:
            killer_price = "TBD"
            killer_assumptions = "Low-probability, high-impact thesis killer."
        if killer_price == bear_price:
            killer_price = "TBD"

    return {
        "BASE_PROB":   "40",
        "BASE_PRICE":  base_price,
        "BASE_ASSUMPTIONS": base_assumptions,
        "BEAR_PROB":   "25",
        "BEAR_PRICE":  bear_price,
        "BEAR_ASSUMPTIONS": bear_assumptions,
        "BULL_PROB":   "25",
        "BULL_PRICE":  bull_price,
        "BULL_ASSUMPTIONS": bull_assumptions,
        "KILLER_PROB": "10",
        "KILLER_PRICE": killer_price,
        "KILLER_ASSUMPTIONS": killer_assumptions,
    }


def _format_position_sizing(verdict: str, action: dict, language: str = "en") -> str:
    """Build the position-sizing paragraph from synthesis + verdict."""
    canonical = _translate_verdict(verdict)
    pos = action.get("position size") or action.get("position") or ""
    if not pos:
        pos = VERDICT_SIZING.get(canonical, ("3-5%", ""))[0]
    entry  = action.get("entry strategy", "TBD")
    stop   = action.get("stop-loss", "TBD")
    horizon = action.get("time horizon", "TBD")
    _, guidance = VERDICT_SIZING.get(canonical, ("", ""))
    # Source values are already full sentences ending in their own period; strip
    # it so the fixed ". " separator below doesn't produce "..".
    pos, entry, stop, horizon = (v.rstrip(".") if isinstance(v, str) else v for v in (pos, entry, stop, horizon))
    if language == "zh":
        return (
            f"建议仓位：**{pos}**。"
            f"入场策略：{entry}。"
            f"止损位：{stop}。"
            f"投资周期：{horizon}。"
            f"一般指引：{guidance}"
        ).strip()
    return (
        f"Suggested position size: **{pos}**. "
        f"Entry strategy: {entry}. "
        f"Stop-loss: {stop}. "
        f"Time horizon: {horizon}. "
        f"General guidance: {guidance}"
    ).strip()


# ---------------------------------------------------------------------------
# Schema-v2 fast path
# ---------------------------------------------------------------------------
#
# The v2 investment-analyst JSON (see Skills/investment-analyst/scripts/schemas.py)
# has explicit fields for everything the template needs. This path is dict access,
# not regex.

def _fmt_price(v, currency="$"):
    if v is None or v == "":
        return "TBD"
    try:
        return f"{currency}{float(v):,.2f}"
    except (TypeError, ValueError):
        return str(v)


def _fmt_pct(v, digits=2, default="TBD"):
    if v is None or v == "":
        return default
    try:
        return f"{float(v):+.{digits}f}%".replace("+-", "-")
    except (TypeError, ValueError):
        return str(v)


def _fmt_pe(v):
    if v is None:
        return "N/M (net losses)"
    try:
        return f"{float(v):.2f}"
    except (TypeError, ValueError):
        return str(v)


def _fmt_range(lo, hi, currency="$"):
    if lo is None or hi is None:
        return "TBD"
    try:
        return f"{currency}{float(lo):,.2f} - {currency}{float(hi):,.2f}"
    except (TypeError, ValueError):
        return "TBD"


def _fmt_mcap(v):
    if v is None:
        return "TBD"
    try:
        n = float(v)
    except (TypeError, ValueError):
        return str(v)
    if abs(n) >= 1e12: return f"${n/1e12:.2f}T"
    if abs(n) >= 1e9:  return f"${n/1e9:.2f}B"
    if abs(n) >= 1e6:  return f"${n/1e6:.1f}M"
    return f"${n:,.0f}"


def _bullets(lines):
    """Turn a list into a flowing prose paragraph."""
    items = [str(x).strip().rstrip(".") for x in (lines or []) if str(x).strip()]
    if not items:
        return ""
    if len(items) == 1:
        return items[0] + "."
    return "; ".join(items[:-1]) + "; and " + items[-1] + "."


def _lead_sentences(text: str, n: int = 3) -> str:
    """First n sentences of a summary, for the report headline (BN-style length)."""
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z$])", (text or "").strip())
    return " ".join(parts[:n]).strip()


def _first_sentence(text: str, max_len: int = 180) -> str:
    """Extract a short lead sentence from a longer narrative paragraph, for use
    in headings/topic lines where the full paragraph would be too long."""
    text = (text or "").strip()
    if not text:
        return ""
    m = re.search(r"^(.*?[.!?])(\s|$)", text)
    sentence = m.group(1).strip() if m else text
    if len(sentence) > max_len:
        sentence = sentence[:max_len].rsplit(" ", 1)[0].rstrip(",;: ") + "..."
    return sentence


# v3 risk-matrix bucket thresholds. Keep in sync with RISK_*_BUCKETS in
# Skills/investment-analyst/scripts/schemas.py (not imported: the skills are
# deployed independently and a cross-skill import would make one break the other).
_IMPACT_BUCKETS = ((25, "High"), (10, "Medium"), (0, "Low"))
_SEVERITY_BUCKETS = ((8, "High"), (3, "Medium"), (0, "Low"))


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _abs_bucket(value, thresholds):
    for floor, label in thresholds:
        if abs(value) >= floor:
            return label
    return thresholds[-1][1]


def _fmt_risk_pct(value, signed=False):
    """-18.0 -> '−18%', -7.25 -> '−7.3%'. Uses a true minus sign for print."""
    text = f"{abs(value):.0f}" if float(value).is_integer() else f"{abs(value):.1f}"
    if signed and value < 0:
        return f"\u2212{text}%"
    return f"{text}%"


def _cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def _format_v3_risk_rows(risks: list) -> list[str] | None:
    """Render schema v3 numeric risks, or None if the list isn't v3-shaped.

    v3 items carry probability_pct, impact_pct (negative % drawdown to equity
    value) and impact_basis. Buckets and expected_loss_pct are normally
    derived by investment-analyst; they are re-derived here when missing so a
    hand-edited or partially validated file still renders. Rows are sorted
    worst expected loss first.
    """
    items = [r for r in risks if isinstance(r, dict)]
    if not items or not any(_num(r.get("impact_pct")) is not None for r in items):
        return None

    rows = []
    for r in items:
        prob = _num(r.get("probability_pct"))
        impact = _num(r.get("impact_pct"))
        if prob is None or impact is None:
            continue
        impact = -abs(impact)
        el = _num(r.get("expected_loss_pct"))
        if el is None:
            el = prob * impact / 100
        rows.append((el, r, prob, impact))
    rows.sort(key=lambda x: x[0])

    out = []
    for el, r, prob, impact in rows[:5]:
        prob_b = r.get("probability") or _pct_to_bucket(prob)
        impact_b = r.get("impact") or _abs_bucket(impact, _IMPACT_BUCKETS)
        sev_b = r.get("severity") or _abs_bucket(el, _SEVERITY_BUCKETS)
        basis = _cell(r.get("impact_basis") or "")
        impact_cell = f"**{impact_b} ({_fmt_risk_pct(impact, signed=True)})**"
        if basis:
            impact_cell += f"<br>{basis}"
        out.append(
            f"| {_cell(r.get('risk', 'TBD'))} "
            f"| {prob_b}<br>{_fmt_risk_pct(prob)} "
            f"| {impact_cell} "
            f"| {sev_b}<br>{_fmt_risk_pct(el, signed=True)} |"
        )
    return out


RISK_MATRIX_V3_NOTE = (
    "*Impact is the estimated drawdown to equity value if the risk occurs. "
    "Severity ranks expected loss (probability × impact); rows are sorted worst first.*"
)


# ---------------------------------------------------------------------------
# SEC filings (investment-analyst Filings analyst, 2026-12-01)
# ---------------------------------------------------------------------------
#
# Inputs, all optional (older files have none of them):
#   context.filings          digest: metrics, debt_maturities, red_flags, upcoming, gate
#   perspectives["Filings"]  full analyst output; red_flags carry source="edgar.py"
#                            when code added a flag the analyst didn't review
#   synthesis.filings_gate   level, reasons, max_position_pct, verdict_cap, changes
#   filings_data             raw EDGAR pull; only fetched_at is used here
# The SEC contact address is never read from any of these.

FILINGS_SEVERITY_SHOWN = ("Critical", "High", "Medium")
FILINGS_MAX_FLAG_ROWS = 6
FILINGS_DETAIL_CHARS = 240
_LEVEL_TO_SEVERITY = {"block": "Critical", "caution": "High"}


def _fmt_usd_short(v) -> str | None:
    n = _num(v)
    if n is None:
        return None
    sign = "−" if n < 0 else ""
    a = abs(n)
    if a >= 1e12:
        body = f"${a/1e12:.2f}T"
    elif a >= 1e9:
        body = f"${a/1e9:.2f}B"
    elif a >= 1e6:
        body = f"${a/1e6:.1f}M"
    else:
        body = f"${a:,.0f}"
    return sign + body


def _fmt_signed_pct(v, digits=1) -> str | None:
    n = _num(v)
    if n is None:
        return None
    return f"{'+' if n > 0 else '−' if n < 0 else ''}{abs(n):.{digits}f}%"


def _truncate_words(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:—-")
    return cut + "…"


def _filings_flags(ctx_filings: dict, filings_persp: dict | None) -> tuple[list[dict], bool]:
    """Red flags to render, worst first. Returns (flags, analyst_ran)."""
    analyst_ran = isinstance(filings_persp, dict) and "error" not in filings_persp \
        and isinstance(filings_persp.get("red_flags"), list)
    raw = filings_persp["red_flags"] if analyst_ran else (ctx_filings.get("red_flags") or [])
    flags = []
    for f in raw:
        if not isinstance(f, dict):
            continue
        sev = f.get("severity") or _LEVEL_TO_SEVERITY.get(f.get("level"), "Medium")
        flags.append({
            "severity": sev,
            "flag": f.get("flag") or "Unnamed flag",
            "detail": f.get("detail") or (
                f"Detected by code from the {f.get('form') or 'filing'} filing index; "
                "open the filing for details."),
            "form": f.get("form") or "Filing",
            "filing_date": f.get("filing_date") or "",
            "url": f.get("url") or "",
            "code_only": (not analyst_ran) or f.get("source") == "edgar.py",
        })
    order = {s: i for i, s in enumerate(("Critical", "High", "Medium", "Low"))}
    flags.sort(key=lambda x: order.get(x["severity"], 9))
    return flags, analyst_ran


def _format_filings_section(ctx_filings: dict | None, filings_persp: dict | None) -> str:
    """'SEC Filings Review' section, or '' when the file predates the Filings analyst."""
    if not isinstance(ctx_filings, dict):
        return ""
    if not ctx_filings.get("available"):
        reason = ctx_filings.get("reason") or "no SEC filings found for this ticker"
        return ("## SEC Filings Review\n\n"
                f"*No SEC filings were reviewed: {_truncate_words(reason, 200)}*\n\n")

    flags, analyst_ran = _filings_flags(ctx_filings, filings_persp)
    shown = [f for f in flags if f["severity"] in FILINGS_SEVERITY_SHOWN][:FILINGS_MAX_FLAG_ROWS]
    omitted = len(flags) - len(shown)

    parts = ["## SEC Filings Review", ""]
    summary = (filings_persp or {}).get("filing_summary") if analyst_ran else None
    if summary:
        parts += [str(summary).strip(), ""]
    elif not analyst_ran:
        parts += ["*The Filings analyst did not run; the flags below were detected by code "
                  "from the EDGAR filing index and document text, without analyst review.*", ""]

    if shown:
        rows = ["| Severity | Flag | Detail | Source |", "| --- | --- | --- | --- |"]
        for f in shown:
            flag = _cell(f["flag"]) + (" *(code-detected)*" if f["code_only"] else "")
            source = _cell(f"{f['form']} {f['filing_date']}".strip())
            if f["url"].startswith("http"):
                source = f"[{source}]({f['url']})"
            sev = f"**{f['severity']}**" if f["severity"] == "Critical" else f["severity"]
            rows.append(f"| {sev} | {flag} | {_cell(_truncate_words(f['detail'], FILINGS_DETAIL_CHARS))} | {source} |")
        parts += ["::: {.filings-review}", *rows, ":::", ""]
    else:
        parts += ["*No Critical, High or Medium red flags in the reviewed filings.*", ""]

    if omitted > 0:
        parts += [f"*{omitted} lower-severity or additional flag(s) omitted; "
                  "the full list is in the analysis JSON.*", ""]
    return "\n".join(parts) + "\n"


def _format_filings_snapshot(ctx_filings: dict | None, filings_data: dict | None) -> str:
    """XBRL fundamentals table for the Asset Overview's FUNDAMENTAL_SNAPSHOT slot."""
    if not isinstance(ctx_filings, dict) or not ctx_filings.get("available"):
        return ""
    m = ctx_filings.get("metrics") or {}
    rows = []

    fcf = _fmt_usd_short(m.get("fcf_ttm_usd"))
    if fcf:
        margin = _fmt_signed_pct(m.get("fcf_margin_pct"))
        rows.append(("TTM free cash flow", f"{fcf} ({margin} margin)" if margin else fcf))
    nd = _fmt_usd_short(m.get("net_debt_usd"))
    if nd:
        rows.append(("Net debt" if not nd.startswith("−") else "Net cash", nd.lstrip("−")))
    mat = ctx_filings.get("debt_maturities") or {}
    n12, y2 = _num(mat.get("next_12m")), _num(mat.get("year_2"))
    if n12 is not None:
        due24 = n12 + (y2 or 0)
        rows.append(("Debt due next 12 / 24 months",
                     f"{_fmt_usd_short(n12)} / {_fmt_usd_short(due24)}"))
    sc = _fmt_signed_pct(m.get("share_change_yoy_pct"))
    if sc:
        rows.append(("Share count change (YoY)", sc))
    sbc = _num(m.get("sbc_pct_revenue"))
    if sbc is not None:
        rows.append(("Stock-based comp", f"{sbc:.1f}% of revenue"))
    dso, dso_1y = _num(m.get("dso_days")), _num(m.get("dso_days_1y_ago"))
    if dso is not None:
        rows.append(("Receivables days (DSO)",
                     f"{dso:.0f} ({dso_1y:.0f} a year ago)" if dso_1y is not None else f"{dso:.0f}"))
    if not rows:
        return ""

    period = None
    rev = ((filings_data or {}).get("metrics") or {}).get("revenue_ttm")
    if isinstance(rev, dict):
        period = rev.get("period_end")
    source = "Source: SEC XBRL" + (f", TTM to {period}" if period else "")
    table = ["| Filing Metric | Value |", "| --- | --- |",
             *[f"| {_cell(k)} | {_cell(v)} |" for k, v in rows]]
    return "\n".join(["::: {.filings-snapshot}", *table, ":::", "",
                      f"<span class=\"table-source\">{source}</span>", ""])


def _format_gate_note(gate: dict | None) -> str:
    """Line inside the verdict badge explaining a filings-gate cap, or ''."""
    if not isinstance(gate, dict) or gate.get("level") in (None, "none"):
        return ""
    level = gate["level"]
    reasons = gate.get("reasons") or []
    trig = "; ".join(
        f"{r.get('flag')} ({' '.join(x for x in (r.get('form'), r.get('filing_date')) if x)})"
        for r in reasons[:2] if isinstance(r, dict))
    changes = gate.get("changes") or []
    verdict_change = next((c for c in changes if c.startswith("verdict ")), None)
    head = (f"Capped by filings gate ({level}): {verdict_change[len('verdict '):]}"
            if verdict_change else f"Filings gate: {level}")
    cap = gate.get("max_position_pct")
    tail = f" · max position {cap:g}%" if isinstance(cap, (int, float)) else ""
    trig_txt = f" · trigger: {_cell(trig)}" if trig else ""
    return f"<span class=\"gate-note\">{head.replace('->', '→')}{tail}{trig_txt}</span>"


def _format_filing_catalysts(ctx_filings: dict | None, limit: int = 5) -> str:
    """'From filings' list under Catalysts & Timeline, or ''."""
    if not isinstance(ctx_filings, dict):
        return ""
    items = [u for u in (ctx_filings.get("upcoming") or [])
             if isinstance(u, dict) and u.get("date") and u.get("event")]
    if not items:
        return ""
    items.sort(key=lambda u: str(u["date"]))
    lines = [f"- **{_cell(u['date'])}** — {_cell(_truncate_words(u['event'], 170))}"
             for u in items[:limit]]
    return "\n".join(["::: {.filing-catalysts}", "**From filings**", "", *lines, ":::", ""])


def _format_data_sources_note(filings_data: dict | None) -> str:
    if not isinstance(filings_data, dict) or not filings_data.get("available"):
        return ""
    fetched = str(filings_data.get("fetched_at") or "")[:10]
    when = f", retrieved {fetched}" if fetched else ""
    return ("Filing data and filing-derived metrics come from SEC EDGAR (XBRL company facts "
            f"and filing documents){when}; red flags cite the filing they came from.")


_CONTRACT_DIR = Path(__file__).resolve().parents[2] / "investment-analyst" / "scripts"
try:
    if str(_CONTRACT_DIR) not in sys.path:
        sys.path.append(str(_CONTRACT_DIR))
    import synthesis_contract as _contract
except ImportError:  # investment-analyst not installed; the local normalizers still run
    _contract = None

_DATED_ITEM = re.compile(r"(?:^|;\s+)((?:\d{4}(?:-[\dQq]{1,2}){0,2}|ongoing|early|mid|late)[\w -]{0,12}?):\s+")


def _format_catalyst_cell(text) -> str:
    """'2026-12-10: event; 2027-Q1: event' -> one '**date** — event' line per item."""
    text = str(text or "").strip()
    if len(_DATED_ITEM.findall(text)) < 2:
        return text
    return _DATED_ITEM.sub(lambda m: ("" if m.start() == 0 else "<br>") + f"**{m.group(1)}** — ", text)


def _pct_to_bucket(pct):
    """Map a numeric probability_pct onto the Low/Medium/High enum the risk table expects."""
    try:
        pct = float(pct)
    except (TypeError, ValueError):
        return "Medium"
    if pct >= 40:
        return "High"
    if pct >= 20:
        return "Medium"
    return "Low"


def _normalize_v2_shape(syn: dict) -> dict:
    """Coerce known alternate real-world synthesis shapes onto the schemas.py contract.

    Observed drift (2026-08-01, IONQ_analysis.json — schema_version=2 but not
    schemas.py-conformant): scenarios came through as a list of
    {name, probability_pct, price_target, rationale} instead of a dict keyed
    by base/bear/bull/killer with a "thesis" field, and "action" was absent
    in favor of a differently-shaped "suggested_action" (entry_strategy
    instead of entry; key_metric_to_watch lives at the top level of
    synthesis instead of nested inside action). Without this, _map_v2_structured
    raises AttributeError on list.get() and silently falls back to a
    single-pass report that discards the real multi-analyst synthesis.
    """
    syn = dict(syn)

    # A malformed structured response observed on ALM (2026-08-12) put the
    # synthesis fields inside one_line_summary as XML-like tags, despite the
    # outer response itself being valid JSON. Recover those fields here so a
    # report retains the actual CIO work rather than silently rendering a
    # generic/partial template. This is deliberately tolerant of the stray
    # quote the model sometimes places before a closing angle bracket.
    embedded = syn.get("one_line_summary")
    if isinstance(embedded, str) and "<" in embedded and "</" in embedded:
        summary, _, _ = embedded.partition("</one_line_summary>")
        if summary:
            syn["one_line_summary"] = summary.strip()
        for key in (
            "bull_case", "bear_case", "scenarios", "risks", "action",
            "disagreements", "conviction_distribution", "catalysts",
            "options_overlay",
        ):
            if key in syn:
                continue
            match = re.search(rf'<{key}"?>(.*?)</{key}>', embedded, re.DOTALL)
            if not match:
                continue
            try:
                syn[key] = json.loads(match.group(1))
            except json.JSONDecodeError:
                continue
        if "probability_weighted_target" not in syn:
            match = re.search(
                r'<probability_weighted_target"?>(.*?)</probability_weighted_target>',
                embedded,
                re.DOTALL,
            )
            if match:
                try:
                    syn["probability_weighted_target"] = float(match.group(1).strip())
                except ValueError:
                    pass

    scenarios = syn.get("scenarios")
    if isinstance(scenarios, list):
        by_name = {}
        for s in scenarios:
            if not isinstance(s, dict):
                continue
            name = str(s.get("name", "")).strip().lower()
            if name not in ("base", "bear", "bull", "killer"):
                continue
            by_name[name] = {
                "probability_pct": s.get("probability_pct", s.get("prob_pct")),
                "price_target": s.get("price_target"),
                "thesis": s.get("rationale") or s.get("thesis") or s.get("drivers") or s.get("description"),
            }
        syn["scenarios"] = by_name
    elif isinstance(scenarios, dict):
        # Key-shape drift (2026-08-13, NBIS): scenarios is already a dict keyed by
        # base/bear/bull/killer (matching schemas.py), but each entry uses
        # "description" instead of "thesis" for the assumptions text.
        for s in scenarios.values():
            if isinstance(s, dict) and not s.get("thesis") and s.get("description"):
                s["thesis"] = s["description"]

    if not isinstance(syn.get("action"), dict):
        sact = syn.get("suggested_action")
        if isinstance(sact, dict):
            syn["action"] = {
                "position_size_pct": sact.get("position_size_pct"),
                "entry": sact.get("entry") or sact.get("entry_strategy"),
                "stop_loss": sact.get("stop_loss"),
                "time_horizon": sact.get("time_horizon"),
                "key_metric_to_watch": sact.get("key_metric_to_watch") or syn.get("key_metric_to_watch"),
            }
        elif isinstance(sact, str) and sact.strip():
            syn["action"] = {"entry": sact.strip()}
        elif isinstance(syn.get("action"), str) and syn["action"].strip():
            # Free-form prose in the "action" field itself (e.g. NEE_analysis.json) —
            # surface it as the entry strategy rather than losing it entirely.
            syn["action"] = {"entry": syn["action"].strip()}
        elif isinstance(syn.get("position_sizing"), dict):
            # IREN variant (2026-12-01): "position_sizing" dict (recommended_pct/max_pct/
            # scale_in_plan) plus an "entry_exit" dict (entry_zone_low/high, stop_loss,
            # take_profit_1/2) instead of "action".
            ps = syn["position_sizing"]
            ee = syn.get("entry_exit") if isinstance(syn.get("entry_exit"), dict) else {}
            size = ps.get("recommended_pct")
            if size is not None and ps.get("max_pct") is not None:
                size = f"{size}% (max {ps['max_pct']}%)"
            entry_bits = []
            if ee.get("entry_zone_low") is not None and ee.get("entry_zone_high") is not None:
                entry_bits.append(f"${ee['entry_zone_low']}-${ee['entry_zone_high']} zone")
            if ps.get("scale_in_plan"):
                entry_bits.append(str(ps["scale_in_plan"]).strip())
            stop = None
            if ee.get("stop_loss") is not None:
                stop = f"${ee['stop_loss']}" + (f" ({ee['stop_note']})" if ee.get("stop_note") else "")
            tps = [f"${ee[k]}" for k in ("take_profit_1", "take_profit_2") if ee.get(k) is not None]
            if tps:
                stop = (stop + "; " if stop else "") + "take-profit " + " / ".join(tps)
            pc = syn.get("positioning_check") if isinstance(syn.get("positioning_check"), dict) else {}
            lines = pc.get("pre_registered_lines_for_feb_2027_print") or next(
                (v for k, v in pc.items() if k.startswith("pre_registered") and isinstance(v, dict)), {})
            metric = syn.get("key_metric_to_watch") or "; ".join(str(v) for v in lines.values()) or None
            candidate_action = {
                "position_size_pct": size,
                "entry": "; ".join(entry_bits) or None,
                "stop_loss": stop,
                "time_horizon": "12 months (scenario horizon)",
                "key_metric_to_watch": metric,
            }
            syn["action"] = {k: v for k, v in candidate_action.items() if v is not None}
        elif "recommended_position_pct" in syn or isinstance(syn.get("entry_guidance"), dict):
            # Neither "action" nor "suggested_action" present at all (e.g.
            # NBIS_analysis.json, 2026-08-12) — position sizing lives in flat
            # top-level "recommended_position_pct" + an "entry_guidance" dict
            # (preferred_entry_zone/stretch_entry/stop_loss_reference) instead.
            eg = syn.get("entry_guidance") or {}
            entry_bits = []
            zone = eg.get("preferred_entry_zone")
            if isinstance(zone, list) and len(zone) == 2:
                entry_bits.append(f"${zone[0]}-${zone[1]} preferred zone")
            stretch = eg.get("stretch_entry")
            if stretch is not None:
                entry_bits.append(f"${stretch} stretch entry")
            stop_ref = eg.get("stop_loss_reference")
            candidate_action = {
                "position_size_pct": syn.get("recommended_position_pct"),
                "entry": ", ".join(entry_bits) if entry_bits else None,
                "stop_loss": f"${stop_ref}" if stop_ref is not None else None,
            }
            syn["action"] = {k: v for k, v in candidate_action.items() if v is not None}
        elif "position_pct" in syn or isinstance(syn.get("entry_guidance"), str):
            # Second NBIS variant (2026-08-13, later same-day re-run): position
            # sizing lives in flat "position_pct" (not "recommended_position_pct"),
            # and "entry_guidance" is free-form prose (not a preferred_entry_zone/
            # stretch_entry dict) that already reads as a complete entry strategy.
            candidate_action = {
                "position_size_pct": syn.get("position_pct"),
                "entry": (syn.get("entry_guidance") or "").strip() or None,
            }
            syn["action"] = {k: v for k, v in candidate_action.items() if v is not None}
        elif isinstance(syn.get("target_position_pct"), dict) or syn.get("tactical_bias"):
            # Third NBIS-style variant (2026-08-16, SNDK): no "action"/"suggested_action"/
            # "recommended_position_pct"/"position_pct" at all. Position sizing lives in a
            # "target_position_pct" dict (low/high/max_cap_pct/rationale) and the entry
            # strategy is a free-form "tactical_bias" string that already reads as one.
            # No stop_loss/time_horizon field exists in this shape — leave those as TBD
            # rather than fabricate them (see AGENTS.md: fabrication is worse than TBD).
            tp = syn.get("target_position_pct") or {}
            low, high, cap = tp.get("low"), tp.get("high"), tp.get("max_cap_pct")
            if low is not None and high is not None:
                pos_pct = f"{low:g}-{high:g}%" + (f" (hard cap {cap:g}%)" if cap is not None else "")
            elif cap is not None:
                pos_pct = f"up to {cap:g}%"
            else:
                pos_pct = None
            candidate_action = {
                "position_size_pct": pos_pct,
                "entry": syn.get("tactical_bias"),
            }
            syn["action"] = {k: v for k, v in candidate_action.items() if v is not None}
        else:
            syn["action"] = {}

    risks = syn.get("risks")
    if isinstance(risks, list):
        norm_risks = []
        for r in risks:
            if not isinstance(r, dict) or "risk" in r:
                norm_risks.append(r)
                continue
            norm_risks.append({
                "risk": r.get("description", "TBD"),
                "probability": _pct_to_bucket(r.get("probability_pct")),
                "impact": r.get("impact", "Medium"),
                "severity": r.get("severity", "Medium"),
            })
        syn["risks"] = norm_risks

    catalysts = syn.get("catalysts")
    if isinstance(catalysts, dict):
        syn["catalysts"] = {
            k: ("; ".join(str(x).rstrip(".;") for x in v) if isinstance(v, list) else v)
            for k, v in catalysts.items()
        }

    overlay = syn.get("options_overlay")
    if isinstance(overlay, dict):
        syn["options_overlay"] = [
            {"strategy": label.replace("_", " ").title(), "structure": text, "when_to_use": "", "risk_warning": ""}
            for label, text in overlay.items() if text
        ]
    elif isinstance(overlay, list):
        # Alternate item shape (IONQ_analysis.json): "name"/"rationale" instead of
        # "strategy"/"when_to_use". Normalize per-item, keep already-conformant items as-is.
        syn["options_overlay"] = [
            o if (isinstance(o, dict) and "strategy" in o) else {
                "strategy": o.get("name", "Options overlay"),
                "structure": o.get("structure", ""),
                "when_to_use": o.get("when_to_use") or o.get("rationale", ""),
                "risk_warning": o.get("risk_warning", "Standard options risk"),
            }
            for o in overlay if isinstance(o, dict)
        ]

    return syn


def _normalize_context_shape(ctx: dict) -> dict:
    """Flatten a known alternate real-world context shape (IONQ_analysis.json,
    2026-08-01): "price" and "valuation" came through as nested objects
    ({"price": {"current_price": ..., "ytd_return_pct": ..., "52_week_low": ...,
    "52_week_high": ...}}) instead of the flat context.price / context.ytd_return_pct
    / context.week52_low / context.week52_high fields _map_v2_structured expects.

    Key-name drift (2026-08-09, WDC): the same nested "price" object shows up with
    spelled-out keys ("fifty_two_week_low" / "fifty_two_week_high") instead of
    "52_week_low" / "52_week_high" -- check both variants, since upstream JSON key
    names drift per-run even when schema_version doesn't change.

    Flat-shape key-name drift (2026-08-12, TLN): context.price is already a flat
    number (not nested), but the 52-week fields are flat top-level keys named
    "week_52_low" / "week_52_high" (underscore between "week" and "52") instead
    of the "week52_low" / "week52_high" _map_v2_structured expects. This is
    independent of the nested-price case above, so check it unconditionally.

    Missing "price" key entirely (2026-08-13, NBIS): context.price is absent/None
    (not a dict, not a usable number), and the current-price value instead lives
    in a flat top-level "current_price" key. setdefault() alone can't fix this --
    "price" key is present with value None, not absent -- so this needs an
    explicit None-check, not setdefault.
    """
    ctx = dict(ctx)
    # Yet another nested-price container name (2026-08-13, NBIS later same-day
    # re-run): "price_data" instead of "price", with "fifty_two_week_low/high"
    # spelled-out keys (same spelling already handled below for the "price" dict
    # case) instead of "52_week_low/high".
    price_data = ctx.get("price_data")
    if isinstance(price_data, dict) and not isinstance(ctx.get("price"), dict):
        ctx.setdefault("ytd_return_pct", price_data.get("ytd_return_pct"))
        ctx.setdefault("week52_low", price_data.get("fifty_two_week_low"))
        ctx.setdefault("week52_high", price_data.get("fifty_two_week_high"))
        if ctx.get("price") is None:
            ctx["price"] = price_data.get("current_price")
    # Nested 52-week keys drift per run (2026-12-01, NVDA: "week52_low" nested
    # inside "price"). Accept every spelling seen so far, first non-None wins.
    def _first(d: dict, *keys):
        return next((d[k] for k in keys if d.get(k) is not None), None)

    low_keys = ("week52_low", "52_week_low", "fifty_two_week_low", "week_52_low")
    high_keys = ("week52_high", "52_week_high", "fifty_two_week_high", "week_52_high")
    price = ctx.get("price")
    if isinstance(price, dict):
        if ctx.get("ytd_return_pct") is None:
            ctx["ytd_return_pct"] = price.get("ytd_return_pct")
        if ctx.get("week52_low") is None:
            ctx["week52_low"] = _first(price, *low_keys)
        if ctx.get("week52_high") is None:
            ctx["week52_high"] = _first(price, *high_keys)
        ctx["price"] = _first(price, "current_price", "price", "last_close")
    if ctx.get("price") is None:
        ctx["price"] = ctx.get("current_price")
    ctx.setdefault("week52_low", ctx.get("week_52_low"))
    ctx.setdefault("week52_high", ctx.get("week_52_high"))
    valuation = ctx.get("valuation")
    if isinstance(valuation, dict):
        ctx.setdefault("market_cap_usd", valuation.get("market_cap_usd"))
        ctx.setdefault("pe_ttm", valuation.get("pe_ttm"))
    return ctx


def _map_v2_structured(analysis: dict, ticker: str) -> Dict[str, Any]:
    """Fast dict-access path for schema_version >= 2."""
    ctx = analysis.get("context") or {}
    if not isinstance(ctx, dict):
        ctx = {}
    if _contract is not None:
        ctx, _ = _contract.coerce_context(ctx)
    ctx = _normalize_context_shape(ctx)
    syn = analysis.get("synthesis") or {}
    if not isinstance(syn, dict):
        syn = {}
    if _contract is not None:
        # The producer's own coercion (investment-analyst/scripts/synthesis_contract.py)
        # runs first, so JSON saved before analyze.py coerced on write renders the same.
        syn, _ = _contract.coerce_synthesis(syn)
    syn = _normalize_v2_shape(syn)
    persp = analysis.get("perspectives") or {}
    ctx_filings = ctx.get("filings") if isinstance(ctx.get("filings"), dict) else None
    filings_persp = persp.get("Filings") if isinstance(persp.get("Filings"), dict) else None
    filings_data = analysis.get("filings_data") if isinstance(analysis.get("filings_data"), dict) else None
    gate = syn.get("filings_gate") if isinstance(syn.get("filings_gate"), dict) else None

    scenarios = syn.get("scenarios") or {}
    action    = syn.get("action") or {}
    catalysts = syn.get("catalysts") or {}
    risks     = syn.get("risks") or []
    verdict   = (syn.get("verdict") or "").strip()
    # "conviction" is an alternate field name for confidence seen on some
    # synthesis shapes (WDC/TLN analysis JSONs, 2026-08-12) where "confidence"
    # is absent entirely.
    # "overall_conviction" is a third confidence field name (NBIS, 2026-08-13,
    # later same-day re-run) alongside "confidence" and "conviction".
    confidence = (syn.get("confidence") or syn.get("conviction") or syn.get("overall_conviction") or "Medium").strip()
    one_line  = (syn.get("one_line_summary") or "").strip()
    # Some synthesis shapes (WDC/TLN, 2026-08-12) omit one_line_summary but carry
    # the same narrative under "bottom_line" or "thesis" instead. Without this,
    # TOPIC/EXECUTIVE_SUMMARY silently fall back to generic boilerplate even
    # though a real synthesis narrative exists. NBIS (2026-08-13) uses
    # "verdict_note" for the same purpose.
    narrative_fallback = ""
    if not one_line:
        narrative_fallback = str(
            syn.get("bottom_line") or syn.get("thesis") or syn.get("verdict_note") or ""
        ).strip()
    num_analysts = sum(
        1 for v in persp.values()
        if isinstance(v, dict) and "error" not in v
    )

    # Executive summary — mention scenarios + conviction distribution when we have them.
    exec_lines = [
        f"_Source: {num_analysts}-analyst investment research synthesis ({verdict or 'HOLD'})._",
        "",
        f"We rate **{verdict or 'HOLD'}**. Confidence is {confidence}.",
    ]
    if one_line:
        exec_lines.append(one_line)
    elif narrative_fallback:
        exec_lines.append(narrative_fallback)
    conv_dist = syn.get("conviction_distribution") or {}
    if conv_dist:
        def _cd(k):
            return conv_dist.get(k, conv_dist.get(k.lower(), 0))
        exec_lines.append(
            f"Conviction distribution: {_cd('High')} High / "
            f"{_cd('Medium')} Medium / {_cd('Low')} Low."
        )
    pwt = syn.get("probability_weighted_target")
    if pwt is not None:
        exec_lines.append(f"Probability-weighted 12-month target: {_fmt_price(pwt)}.")
    exec_summary = "\n\n".join(l for l in exec_lines if l is not None)

    # Market context — from Macro analyst's strengths + concerns, plus narrative fallback.
    macro = persp.get("Macro") or {}
    market_bits = []
    if isinstance(macro, dict):
        market_bits.extend(macro.get("strengths") or [])
        market_bits.extend(macro.get("concerns") or [])
    market_context = _bullets(market_bits[:4]) or (ctx.get("narrative") or "")

    # Risk matrix. Schema v3 risks are numeric; v2 risks are bucket words.
    risk_header = (
        "| Risk | Prob. | Impact | Severity |\n"
        "| --- | --- | --- | --- |"
    )
    v3_rows = _format_v3_risk_rows(risks)
    if v3_rows:
        risk_matrix_rows = "\n".join([risk_header, *v3_rows]) + "\n\n" + RISK_MATRIX_V3_NOTE
    else:
        risk_rows = []
        for r in risks[:5]:
            if not isinstance(r, dict):
                continue
            risk_rows.append(
                f"| {r.get('risk', 'TBD')} | {r.get('probability', 'Medium')} "
                f"| {r.get('impact', 'Medium')} | {r.get('severity', 'Medium')} |"
            )
        risk_matrix_rows = "\n".join([risk_header, *risk_rows]) if risk_rows else f"{risk_header}\n| TBD | TBD | TBD | TBD |"

    # Position sizing paragraph.
    pos_pct = action.get("position_size_pct")
    gate_cap = gate.get("max_position_pct") if gate and gate.get("level") not in (None, "none") else None
    if pos_pct is None and gate_cap is not None and verdict.upper() not in ("SELL", "STRONG SELL"):
        pos_str = f"up to {gate_cap:g}% (filings-gate cap)"
    elif pos_pct is None:
        pos_str = "0%" if verdict.upper() in ("SELL", "STRONG SELL") else "TBD"
    elif isinstance(pos_pct, (int, float)):
        pos_str = f"{pos_pct}%"
    else:
        # Some synthesis runs put a full prose description here instead of a number
        # (e.g. IONQ_analysis.json's "2-3% speculative sleeve..."); don't glue a stray "%" on.
        pos_str = str(pos_pct)
    entry_str = str(action.get("entry", "TBD")).rstrip(".")
    stop_loss_str = str(action.get("stop_loss", "TBD")).rstrip(".")
    horizon_str = str(action.get("time_horizon", "TBD")).rstrip(".")
    key_metric_str = str(action.get("key_metric_to_watch", "TBD")).rstrip(".")
    position_sizing = (
        f"Suggested position size: **{pos_str}**. "
        f"Entry strategy: {entry_str}. "
        f"Stop-loss: {stop_loss_str}. "
        f"Time horizon: {horizon_str}. "
        f"Key metric to watch: {key_metric_str}."
    )
    if gate_cap is not None:
        position_sizing += (
            f" Filings gate ({gate['level']}): maximum {gate_cap:g}% of portfolio until the "
            "flagged filing issue is resolved; see SEC Filings Review."
        )

    # Catalysts row.
    short_cat  = catalysts.get("short_term")  or action.get("key_metric_to_watch") or "Upcoming earnings and near-term execution."
    medium_cat = catalysts.get("medium_term") or "Sector rotation and 2-3 quarter earnings trajectory."
    long_cat   = catalysts.get("long_term")   or "Structural industry trends and multi-year capex cycle."
    short_cat, medium_cat, long_cat = (_format_catalyst_cell(c) for c in (short_cat, medium_cat, long_cat))

    # Options overlay - append to Bear/Bull cases if present.
    bull_case = _bullets(syn.get("bull_case") or [])
    bear_case = _bullets(syn.get("bear_case") or [])

    # Fall back to context.shared_research bull/bear points when synthesis omits
    # bull_case/bear_case entirely (observed on IONQ_analysis.json, 2026-08-01 —
    # that run used thesis_drivers/tactical_overlays instead, which don't map to
    # bullet arguments, but shared_research carries the same information).
    # Capped at 5 items (matching schemas.py's bull_case/bear_case maxItems) so this
    # fallback stays in the same length range as normal synthesis output — the
    # case-grid's two-column layout does not paginate cleanly across pages.
    shared_research = ctx.get("shared_research") or {}
    if not bull_case and isinstance(shared_research, dict):
        bull_case = _bullets((shared_research.get("bull_points") or [])[:5])
    if not bear_case and isinstance(shared_research, dict):
        bear_case = _bullets((shared_research.get("bear_points") or [])[:5])

    # Options overlay - its own section (below Position Sizing), not folded into
    # the Bear Case narrative. Previously appended to bear_case, which mixed a
    # tactical hedging note into the thesis-level bear argument.
    overlay = syn.get("options_overlay") or []
    options_overlay_section = ""
    if overlay:
        overlay_blocks = []
        for o in overlay[:2]:
            if not isinstance(o, dict):
                continue
            structure = str(o.get("structure", "")).rstrip(".")
            when_to_use = str(o.get("when_to_use", "")).rstrip(".")
            risk_warning = str(o.get("risk_warning", "Standard options risk")).rstrip(".")
            overlay_blocks.append(
                f"**{o.get('strategy', 'Options overlay')}** — {structure}. "
                f"When to use: {when_to_use}. "
                f"Risk: {risk_warning}."
            )
        if overlay_blocks:
            options_overlay_section = (
                "## Options Overlay\n\n"
                "::: {.callout}\n"
                + "\n\n".join(overlay_blocks) +
                "\n:::\n\n"
            )

    # Scenarios (base / bear / bull / killer).
    def _sc(name, prob_default):
        s = scenarios.get(name) or {}
        prob = s.get("probability_pct")
        prob = prob_default if prob is None else prob
        return (
            str(int(round(float(prob)))),
            _fmt_price(s.get("price_target")),
            s.get("thesis") or "Assumptions TBD.",
        )
    base_prob, base_price, base_ass = _sc("base", 40)
    bear_prob, bear_price, bear_ass = _sc("bear", 25)
    bull_prob, bull_price, bull_ass = _sc("bull", 25)
    killer_prob, killer_price, killer_ass = _sc("killer", 10)

    overrides = {
        "TICKER":              ticker.upper(),
        "TOPIC":               _lead_sentences(one_line) or _first_sentence(narrative_fallback) or f"Multi-analyst research synthesis on {ticker}",
        "VERDICT":             verdict or "HOLD",
        "CONFIDENCE":          confidence,
        "EXECUTIVE_SUMMARY":   exec_summary,
        "MARKET_CONTEXT":      market_context,
        "CURRENT_PRICE":       _fmt_price(ctx.get("price")),
        "PE_RATIO":            _fmt_pe(ctx.get("pe_ttm")),
        "YTD_RETURN":          _fmt_pct(ctx.get("ytd_return_pct")),
        "52WK_RANGE":          _fmt_range(ctx.get("week52_low"), ctx.get("week52_high")),
        "MARKET_CAP":          _fmt_mcap(ctx.get("market_cap_usd")),
        "DIV_YIELD":           _fmt_pct(ctx.get("dividend_yield_pct"), default="N/A"),
        "BULL_CASE":           bull_case or "Positive factors and upside drivers.",
        "BEAR_CASE":           bear_case or "Negative factors and downside risks.",
        "BASE_PROB":           base_prob,
        "BASE_PRICE":          base_price,
        "BASE_ASSUMPTIONS":    base_ass,
        "BEAR_PROB":           bear_prob,
        "BEAR_PRICE":          bear_price,
        "BEAR_ASSUMPTIONS":    bear_ass,
        "BULL_PROB":           bull_prob,
        "BULL_PRICE":          bull_price,
        "BULL_ASSUMPTIONS":    bull_ass,
        "KILLER_PROB":         killer_prob,
        "KILLER_PRICE":        killer_price,
        "KILLER_ASSUMPTIONS":  killer_ass,
        "RISK_MATRIX_ROWS":    risk_matrix_rows,
        "OPTIONS_OVERLAY_SECTION": options_overlay_section,
        "FILINGS_SECTION":     _format_filings_section(ctx_filings, filings_persp),
        "FUNDAMENTAL_SNAPSHOT": _format_filings_snapshot(ctx_filings, filings_data),
        "VERDICT_GATE_NOTE":   _format_gate_note(gate),
        "FILINGS_CATALYSTS":   _format_filing_catalysts(ctx_filings),
        "DATA_SOURCES_NOTE":   _format_data_sources_note(filings_data),
        "POSITION_SIZING":     position_sizing,
        "SHORT_TERM_CATALYST": short_cat,
        "MEDIUM_TERM_CATALYST": medium_cat,
        "LONG_TERM_CATALYST":  long_cat,
    }
    return overrides


def map_analysis_to_overrides(analysis: dict, ticker: str, language: str | None = None) -> Dict[str, Any]:
    """
    Main entry point. Dispatches by schema version:
      - schema_version >= 2 -> `_map_v2_structured` (fast, ~50 lines of dict access)
      - anything else       -> `_map_v1_prose` (regex-scrape prose blocks)

    Language is auto-detected from the synthesis block if not supplied.
    """
    if not isinstance(analysis, dict):
        return {}
    if analysis.get("schema_version", 0) >= 2 and isinstance(analysis.get("synthesis"), dict):
        return _map_v2_structured(analysis, ticker)
    return _map_v1_prose(analysis, ticker, language)


def _map_v1_prose(analysis: dict, ticker: str, language: str | None = None) -> Dict[str, Any]:
    """
    Legacy v1 path: investment-analyst returned prose. Kept for backward
    compatibility with pre-2026-07-03 JSONs and any consumer that still emits
    unstructured synthesis.
    """
    perspectives = analysis.get("perspectives", {}) or {}
    synthesis    = analysis.get("synthesis", "") or ""
    context      = analysis.get("context", "") or ""  # Fix #2: scrape metrics from context too
    # If someone passes a v2-shape JSON without the schema_version marker,
    # context can be a dict. The regex pipeline expects a string.
    if isinstance(context, dict):
        context = context.get("narrative", "") or json.dumps(context)
    if isinstance(synthesis, dict):
        synthesis = ""

    if language is None:
        language = detect_language(analysis)

    verdict      = _extract_section(synthesis, "verdict", language)
    confidence   = _extract_section(synthesis, "confidence", language)
    one_line     = _extract_section(synthesis, "one_line", language)
    bull_raw     = _extract_section(synthesis, "bull_case", language)
    bear_raw     = _extract_section(synthesis, "bear_case", language)
    action_raw   = _extract_section(synthesis, "suggested_action", language)
    key_metric   = _extract_section(synthesis, "key_metric", language)
    action       = _parse_suggested_action(action_raw, language)

    # If synthesis didn't produce a bull/bear case, fall back to top-3 from analysts.
    if not bull_raw or not bear_raw:
        strengths, concerns = _collect_strengths_concerns(perspectives, language)
        if not bull_raw:
            bull_raw = "\n".join(f"- {s}" for s in strengths[:3])
        if not bear_raw:
            bear_raw = "\n".join(f"- {c}" for c in concerns[:3])

    if language == "zh":
        bull_prose = _bullets_to_prose_zh(bull_raw)
        bear_prose = _bullets_to_prose_zh(bear_raw)
    else:
        bull_prose = _bullets_to_prose(bull_raw)
        bear_prose = _bullets_to_prose(bear_raw)
    short_cat, med_cat, long_cat = _format_catalysts(perspectives, key_metric, language)
    asset     = _format_asset_overview(perspectives, language, context=context)  # Fix #2
    scenarios = _format_scenarios(synthesis, perspectives=perspectives, language=language, current_price=asset.get("CURRENT_PRICE"), context=context)  # Fix #3
    num_analysts = _count_analyst_perspectives(perspectives)
    exec_sum  = _format_executive_summary(verdict, confidence, one_line, language, num_analysts)
    market    = _format_market_context(perspectives, language)
    pos_size  = _format_position_sizing(verdict, action, language)
    risk_rows = _format_risk_matrix(perspectives, language)

    overrides = {
        "TICKER":              ticker.upper(),
        "TOPIC":               one_line or f"Multi-analyst research synthesis on {ticker}",
        "VERDICT":             _translate_verdict(verdict) or "HOLD",
        "CONFIDENCE":          confidence or "Medium",
        "EXECUTIVE_SUMMARY":   exec_sum,
        "MARKET_CONTEXT":      market,
        "BULL_CASE":           bull_prose or ("Positive factors and upside drivers." if language == "en" else "正向因素与上行动力。"),
        "BEAR_CASE":           bear_prose or ("Negative factors and downside risks." if language == "en" else "负面因素与下行风险。"),
        "POSITION_SIZING":     pos_size,
        "RISK_MATRIX_ROWS":    risk_rows,
        "SHORT_TERM_CATALYST": short_cat,
        "MEDIUM_TERM_CATALYST": med_cat,
        "LONG_TERM_CATALYST":  long_cat,
        **asset,
        **scenarios,
    }
    return overrides
