#!/usr/bin/env python3
"""
Alpha Generator — PDF Report Generator

Usage:
    # Single-pass (default; unchanged behavior): a single model pass writes the report
    python3 generate_report.py --ticker TICKER --topic "TOPIC" [--output-dir DIR] [--no-email]

    # Wire mode A: feed an existing investment-analyst JSON into the template
    python3 generate_report.py --ticker TSLA --topic "..." --from-analysis /path/to/TSLA_analysis.json

    # Wire mode B: run investment-analyst first, then render the PDF in one step
    python3 generate_report.py --ticker TSLA --topic "..." --mode research-to-pdf [--analyst-model MODEL]
"""

import argparse
import datetime
import json
import os
import subprocess
import sys
import re
from pathlib import Path
from typing import Optional

TEMPLATE_PATH = Path(__file__).parent.parent / "templates" / "report_template.md"

# Output directory resolution order (Fix #1, 2026-06-30):
#   1. --output-dir flag (explicit)
#   2. ALPHA_GENERATOR_OUTPUT_DIR env var (workspace override)
#   3. Current conversation's workspace (the right place for ephemeral files)
#   4. /home/workspace/Documents/Reports/Stock Analysis/ (per-ticker reports; AGENTS.md convention)
#   5. cwd (last resort)
#
# The previous DEFAULT_OUTPUT_DIR was hardcoded to a specific conversation ID
# ("con_Vsc6ELpDkvwYGB1I"), which meant reports were written into stale
# conversation workspaces. That bug is the reason alpha-generator ↔
# investment-analyst result-handoff fixes weren't surfacing to the user.
def _resolve_default_output_dir() -> Path:
    env = os.environ.get("ALPHA_GENERATOR_OUTPUT_DIR", "").strip()
    if env:
        return Path(env)
    # Current conversation workspace: /home/.z/workspaces/<con_id>
    # Detect via env or fall back to convention.
    con_id = os.environ.get("CONVERSATION_ID", "").strip()
    if con_id:
        candidate = Path("/home/.z/workspaces") / con_id
        if candidate.exists():
            return candidate
    # AGENTS.md convention: single-ticker reports live in Documents/Reports/Stock Analysis/
    canonical = Path("/home/workspace/Documents/Reports/Stock Analysis")
    if canonical.exists():
        return canonical
    return Path.cwd()


DEFAULT_OUTPUT_DIR = _resolve_default_output_dir()

# investment-analyst skill location (for --mode research-to-pdf)
INVESTMENT_ANALYST_SCRIPT = (
    Path(__file__).parent.parent.parent / "investment-analyst" / "scripts" / "analyze.py"
)

def verdict_class(verdict: str) -> str:
    """Map a free-text verdict (BUY / STRONG SELL / HOLD / TBD / ...) to the
    CSS class that colors the verdict badge in report.css."""
    v = (verdict or "").upper()
    if "BUY" in v:
        return "is-buy"
    if "SELL" in v:
        return "is-sell"
    return "is-hold"


_CONFIDENCE_WORD = re.compile(r"(?i)^\s*(very high|very low|high|medium|low)\b")


def normalize_confidence(raw: str) -> str:
    """The verdict badge has room for a short label (High / Medium / Low).
    Some mapper paths (esp. v1 prose regex extraction) occasionally capture
    a whole trailing sentence into the confidence field -- clip it down so
    the badge doesn't wrap into a two-line paragraph."""
    text = (raw or "").strip()
    if not text:
        return "Medium"
    m = _CONFIDENCE_WORD.match(text)
    if m:
        return m.group(1).title()
    first_clause = re.split(r"[—\-–.:;\n]", text)[0].strip()
    return (first_clause[:24] or "Medium")


def load_template():
    return Path(TEMPLATE_PATH).read_text()

def get_placeholders(content):
    return set(re.findall(r"\{\{(\w+)\}\}", content))

def fill_template(ticker, topic, overrides=None):
    overrides = overrides or {}
    content = load_template()
    today = datetime.date.today().strftime("%B %d, %Y")

    risk_matrix_default = (
        "| Risk | Probability | Impact | Severity |\n"
        "|------|-------------|--------|----------|\n"
        "| TBD | TBD | TBD | TBD |"
    )

    verdict = overrides.get("VERDICT", "TBD")
    data = {
        "TICKER": ticker.upper(),
        "TOPIC": topic,
        "DATE": today,
        "VERDICT": verdict,
        "CONFIDENCE": normalize_confidence(overrides.get("CONFIDENCE", "Medium")),
        "VERDICT_CLASS": verdict_class(verdict),
        "EXECUTIVE_SUMMARY": overrides.get(
            "EXECUTIVE_SUMMARY",
            f"Analysis of {ticker} -- {topic}. This report provides a comprehensive "
            "examination of the investment thesis, key risks, and scenario-based price "
            "targets to inform portfolio positioning."
        ),
        "MARKET_CONTEXT": overrides.get(
            "MARKET_CONTEXT",
            "Current macroeconomic and geopolitical context. This section should be "
            "populated with relevant market events, policy developments, and "
            "sector-specific dynamics driving the investment thesis."
        ),
        "CURRENT_PRICE": overrides.get("CURRENT_PRICE", "TBD"),
        "YTD_RETURN": overrides.get("YTD_RETURN", "TBD"),
        "52WK_RANGE": overrides.get("52WK_RANGE", "TBD"),
        "MARKET_CAP": overrides.get("MARKET_CAP", "TBD"),
        "PE_RATIO": overrides.get("PE_RATIO", "TBD"),
        "DIV_YIELD": overrides.get("DIV_YIELD", "TBD"),
        "FUNDAMENTAL_SNAPSHOT": overrides.get("FUNDAMENTAL_SNAPSHOT", ""),
        "BULL_CASE": overrides.get(
            "BULL_CASE",
            "Positive factors and upside drivers including growth catalysts, "
            "valuation support, and favorable market conditions."
        ),
        "BEAR_CASE": overrides.get(
            "BEAR_CASE",
            "Negative factors and downside risks including headwinds, "
            "valuation concerns, and potential negative scenarios."
        ),
        "BASE_PROB": overrides.get("BASE_PROB", "40"),
        "BASE_PRICE": overrides.get("BASE_PRICE", "TBD"),
        "BASE_ASSUMPTIONS": overrides.get("BASE_ASSUMPTIONS", "Moderate assumptions based on current conditions."),
        "BEAR_PROB": overrides.get("BEAR_PROB", "25"),
        "BEAR_PRICE": overrides.get("BEAR_PRICE", "TBD"),
        "BEAR_ASSUMPTIONS": overrides.get("BEAR_ASSUMPTIONS", "Adverse but plausible downside scenario."),
        "BULL_PROB": overrides.get("BULL_PROB", "25"),
        "BULL_PRICE": overrides.get("BULL_PRICE", "TBD"),
        "BULL_ASSUMPTIONS": overrides.get("BULL_ASSUMPTIONS", "Favorable upside scenario with positive catalysts."),
        "KILLER_PROB": overrides.get("KILLER_PROB", "10"),
        "KILLER_PRICE": overrides.get("KILLER_PRICE", "TBD"),
        "KILLER_ASSUMPTIONS": overrides.get("KILLER_ASSUMPTIONS", "Low-probability, high-impact thesis killer."),
        "RISK_MATRIX_ROWS": overrides.get("RISK_MATRIX_ROWS", risk_matrix_default),
        "OPTIONS_OVERLAY_SECTION": overrides.get("OPTIONS_OVERLAY_SECTION", ""),
        # Filings analyst slots (2026-12-01). Empty for files that predate it.
        "VERDICT_GATE_NOTE": overrides.get("VERDICT_GATE_NOTE", ""),
        "FILINGS_SECTION": overrides.get("FILINGS_SECTION", ""),
        "FILINGS_CATALYSTS": overrides.get("FILINGS_CATALYSTS", ""),
        "DATA_SOURCES_NOTE": overrides.get("DATA_SOURCES_NOTE", ""),
        "POSITION_SIZING": overrides.get(
            "POSITION_SIZING",
            "Based on the risk profile and scenario analysis, a weighting of 5-15% "
            "of a diversified portfolio is recommended. Adjust based on individual "
            "risk tolerance and existing allocations."
        ),
        "SHORT_TERM_CATALYST": overrides.get("SHORT_TERM_CATALYST", "Upcoming catalysts within 0-3 months."),
        "MEDIUM_TERM_CATALYST": overrides.get("MEDIUM_TERM_CATALYST", "Upcoming catalysts within 3-12 months."),
        "LONG_TERM_CATALYST": overrides.get("LONG_TERM_CATALYST", "Long-term drivers beyond 12 months."),
    }
    data.update(overrides)
    # Re-derive the badge-facing fields after the override merge: they must
    # stay short/consistent regardless of what a raw upstream VERDICT/
    # CONFIDENCE value looked like (mapper regex extraction can occasionally
    # over-capture a trailing sentence -- see normalize_confidence docstring).
    data["CONFIDENCE"] = normalize_confidence(data.get("CONFIDENCE"))
    data["VERDICT_CLASS"] = verdict_class(data.get("VERDICT"))

    for key, val in data.items():
        content = content.replace(f"{{{{{key}}}}}", str(val))

    remaining = get_placeholders(content)
    if remaining:
        print(f"Warning: unfilled placeholders: {remaining}", file=sys.stderr)
        for p in remaining:
            content = content.replace(f"{{{{{p}}}}}", "TBD")

    return content

REPORT_CSS_PATH = Path(__file__).parent.parent / "templates" / "report.css"


def redact_sec_contact(md_content: str) -> str:
    """Strip the SEC EDGAR contact address from the report if it ever leaks in.

    investment-analyst sends SEC_EDGAR_CONTACT only in request headers and
    redacts it from its JSON, so this should never fire. It protects reports
    rendered from older or hand-edited analysis files.
    """
    contact = os.environ.get("SEC_EDGAR_CONTACT", "").strip()
    if not contact or contact.lower() not in md_content.lower():
        return md_content
    print("Warning: SEC contact address found in report content; redacted.", file=sys.stderr)
    return re.sub(re.escape(contact), "[redacted]", md_content, flags=re.IGNORECASE)


def render_markdown_to_pdf(md_content, output_pdf_path):
    md_content = redact_sec_contact(md_content)
    md_path = output_pdf_path.with_suffix(".md")
    md_path.write_text(md_content)

    # Page geometry, fonts, and color come entirely from report.css (CSS
    # @page rules) -- the old `-V geometry:margin=1in` was a LaTeX variable
    # that pandoc's weasyprint/HTML pipeline silently ignored, and the
    # `--metadata title=...` line injected a redundant plain-text title
    # above the template's own masthead. Neither is used anymore.
    cmd = [
        "pandoc", str(md_path),
        "-o", str(output_pdf_path),
        "--pdf-engine=weasyprint",
        "--css", str(REPORT_CSS_PATH),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"pandoc stderr: {result.stderr}", file=sys.stderr)
        raise RuntimeError(f"pandoc failed: {result.stderr}")
    return output_pdf_path


def load_analysis_overrides(analysis_path: str, ticker: str) -> dict:
    """Load an investment-analyst JSON and convert it to template overrides."""
    from analysis_mapper import map_analysis_to_overrides  # local import to keep fallback clean
    with open(analysis_path) as f:
        data = json.load(f)
    return map_analysis_to_overrides(data, ticker)


_CANDIDATE_PATHS_FOR = lambda ticker, analyst_script: [
    analyst_script.parent.parent / "analysis_results" / f"{ticker.upper()}_analysis.json",
    analyst_script.parent.parent.parent / "analysis_results" / f"{ticker.upper()}_analysis.json",
    Path("/home/workspace/Skills/analysis_results") / f"{ticker.upper()}_analysis.json",
    Path("/home/workspace/Documents/Reports/Stock Analysis/investment-analyses") / f"{ticker.upper()}_analysis.json",
]


def _age_days(p: Path) -> float:
    return (datetime.datetime.now() - datetime.datetime.fromtimestamp(p.stat().st_mtime)).total_seconds() / 86400


def _find_fresh_candidate(ticker: str, analyst_script: Path, max_cache_age_days: int) -> Optional[Path]:
    """Return the path of the freshest candidate for the given ticker, or None if none exists."""
    candidates: list[Path] = []
    now = datetime.datetime.now()

    def _is_fresh(p: Path) -> bool:
        age = _age_days(p)
        if age > max_cache_age_days:
            return False
        return True

    # 1. Handoff marker emitted by analyze.py on stderr.
    # (We can't use this here because we haven't spawned the analyst yet.)

    # 2. Well-known locations — covers historical path conventions and
    #    workspace-specific ANALYSIS_RESULTS_DIR overrides.
    candidates.extend(_CANDIDATE_PATHS_FOR(ticker, analyst_script))
    seen: set[Path] = set()
    for c in candidates:
        if c in seen:
            continue
        seen.add(c)
        if c.exists() and _is_fresh(c):
            return c

    return None


def run_investment_analyst(
    ticker: str,
    model: str | None = None,
    timeout: int = 900,
    max_cache_age_days: int = 5,
    force_refresh: bool = False,
) -> str:
    """
    Spawn investment-analyst as a subprocess, return the path to the JSON result.
    Returns the freshly-written JSON path. Any cached JSON older than
    `max_cache_age_days` is ignored (or any cached JSON at all if `force_refresh`).
    """
    if not INVESTMENT_ANALYST_SCRIPT.exists():
        raise FileNotFoundError(
            f"investment-analyst script not found at {INVESTMENT_ANALYST_SCRIPT}. "
            "Install it under Skills/investment-analyst/ or use --from-analysis instead."
        )

    # Fast-path: if a fresh cached JSON exists for this ticker, return it without
    # re-running the 5-analyst pipeline (~5-8 minutes). The freshness check
    # prevents silent use of multi-week-old data.
    if not force_refresh:
        fresh = _find_fresh_candidate(ticker, INVESTMENT_ANALYST_SCRIPT, max_cache_age_days)
        if fresh:
            print(
                f"[alpha-generator] Using fresh cached analysis: {fresh} "
                f"(age {_age_days(fresh):.1f}d).",
                file=sys.stderr,
            )
            return str(fresh)

    # NOTE: investment-analyst's analyze.py writes the JSON to disk and emits a
    # handoff marker regardless of email delivery (the JSON is the handoff,
    # email is for human pickup). We control email from here via --no-email on
    # the alpha-generator side. analyze.py does NOT accept --no-email.
    cmd = ["python3", str(INVESTMENT_ANALYST_SCRIPT), ticker.upper()]
    if model:
        cmd += ["--model", model]

    print(f"[alpha-generator] Spawning investment-analyst for {ticker}...", file=sys.stderr)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

    # Resolution order for the result file:
    #   1. INVESTMENT_ANALYST_RESULT_PATH= handoff marker in stderr (preferred)
    #   2. Well-known candidate locations (handles historical path drift)
    #   3. Parse stdout as a single clean JSON object (last resort)
    json_path = _resolve_analysis_path(
        proc,
        ticker,
        INVESTMENT_ANALYST_SCRIPT,
        max_cache_age_days=max_cache_age_days,
        force_refresh=force_refresh,
    )
    return str(json_path)


def _resolve_analysis_path(
    proc: "subprocess.CompletedProcess[str]",
    ticker: str,
    analyst_script: Path,
    max_cache_age_days: int = 5,
    force_refresh: bool = False,
) -> Path:
    """Locate the JSON written by investment-analyst via handoff marker, known
    candidate locations, or stdout fallback."""
    candidates: list[Path] = []
    now = datetime.datetime.now()

    def _age_days(p: Path) -> float:
        return (now - datetime.datetime.fromtimestamp(p.stat().st_mtime)).total_seconds() / 86400.0

    def _is_fresh(p: Path) -> bool:
        if force_refresh:
            print(
                f"[alpha-generator] --force-refresh set; ignoring cached result {p} "
                f"(age {_age_days(p):.1f}d).",
                file=sys.stderr,
            )
            return False
        age = _age_days(p)
        if age > max_cache_age_days:
            print(
                f"[alpha-generator] Skipping stale cache: {p} "
                f"(age {age:.1f}d > {max_cache_age_days}d). Re-running analyst.",
                file=sys.stderr,
            )
            return False
        return True

    # 1. Handoff marker emitted by analyze.py on stderr.
    for line in (proc.stderr or "").splitlines():
        if line.startswith("INVESTMENT_ANALYST_RESULT_PATH="):
            p = Path(line.split("=", 1)[1].strip())
            if p.exists() and _is_fresh(p):
                return p
            candidates.insert(0, p)  # remember it for the error message

    # 2. Well-known locations — covers historical path conventions and
    #    workspace-specific ANALYSIS_RESULTS_DIR overrides.
    candidates.extend(_CANDIDATE_PATHS_FOR(ticker, analyst_script))
    seen: set[Path] = set()
    for c in candidates:
        if c in seen:
            continue
        seen.add(c)
        if c.exists() and _is_fresh(c):
            return c

    # 3. Last resort — only if stdout is a single, well-formed JSON object.
    #    (Earlier versions used rfind("{") which broke when stdout had multiple
    #    JSON-shaped segments, raising "Extra data" JSONDecodeErrors.)
    out = (proc.stdout or "").strip()
    if out.startswith("{") and out.endswith("}"):
        try:
            data = json.loads(out)
        except json.JSONDecodeError as e:
            print(
                f"investment-analyst stderr: {proc.stderr[-2000:]}",
                file=sys.stderr,
            )
            raise RuntimeError(
                f"investment-analyst did not produce a locatable result file "
                f"and stdout was not a single clean JSON object: {e}. "
                f"Checked: {[str(c) for c in candidates]}"
            ) from e
        target = analyst_script.parent.parent / "analysis_results" / f"{ticker.upper()}_analysis.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, indent=2))
        return target

    print(
        f"investment-analyst stderr: {proc.stderr[-2000:]}",
        file=sys.stderr,
    )
    raise RuntimeError(
        f"investment-analyst did not produce a locatable result file. "
        f"Checked: {[str(c) for c in candidates]}"
    )


def main():
    parser = argparse.ArgumentParser(description="Alpha Generator -- PDF Report Generator")
    parser.add_argument("--ticker", required=True, help="Ticker symbol (e.g., XLE, AAPL)")
    parser.add_argument("--topic", required=True, help="Report topic/headline")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Output directory")
    parser.add_argument("--no-email", action="store_true", help="Skip email delivery")
    parser.add_argument("--json-overrides", default="{}", help="JSON string of placeholder overrides")

    # --- Wired mode flags (opt-in; default behavior unchanged) ---
    parser.add_argument("--from-analysis", default=None,
                        help="Path to an existing investment-analyst JSON result. "
                             "When provided, the analyst output is mapped into the "
                             "template instead of running a single-pass write.")
    parser.add_argument("--mode", default=None,
                        choices=["research-to-pdf"],
                        help="One-step wired mode. 'research-to-pdf' runs "
                             "investment-analyst and then renders the PDF in a "
                             "single command.")
    parser.add_argument("--analyst-model", default=None,
                        help="Model override for investment-analyst (used with --mode research-to-pdf).")
    parser.add_argument("--max-cache-age-days", type=int, default=5,
                        help="Maximum age in days for cached analysis JSON files.")
    parser.add_argument("--force-refresh", action="store_true",
                        help="Force refresh of cached analysis JSON files.")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Resolve which analysis source to use.
    analysis_path = None
    if args.mode == "research-to-pdf":
        analysis_path = run_investment_analyst(
            args.ticker,
            model=args.analyst_model,
            max_cache_age_days=args.max_cache_age_days,
            force_refresh=args.force_refresh,
        )
    elif args.from_analysis:
        # The user passed an explicit path — still warn (but don't override) if
        # it's older than the freshness threshold, so they know what they're
        # getting. Use --force-refresh to bypass.
        p = Path(args.from_analysis)
        if p.exists():
            age_days = (
                datetime.datetime.now()
                - datetime.datetime.fromtimestamp(p.stat().st_mtime)
            ).total_seconds() / 86400.0
            if args.force_refresh or age_days > args.max_cache_age_days:
                print(
                    f"[alpha-generator] WARNING: --from-analysis points to a stale "
                    f"file: {p} (age {age_days:.1f}d > {args.max_cache_age_days}d). "
                    f"Pass --force-refresh to ignore, or omit --from-analysis to "
                    f"trigger a fresh analyst run.",
                    file=sys.stderr,
                )
                if args.force_refresh:
                    print(
                        f"[alpha-generator] --force-refresh set; proceeding with stale {p} anyway.",
                        file=sys.stderr,
                    )
        analysis_path = args.from_analysis

    # Start from CLI overrides, then layer in analysis-derived overrides on top
    # (so a user's manual --json-overrides take precedence if both are set).
    overrides = {}
    try:
        overrides = json.loads(args.json_overrides)
    except Exception:
        pass

    if analysis_path:
        try:
            mapped = load_analysis_overrides(analysis_path, args.ticker)
            # Analysis fills defaults; explicit --json-overrides win.
            for k, v in mapped.items():
                overrides.setdefault(k, v)
            print(f"[alpha-generator] Mapped {len(mapped)} fields from {analysis_path}", file=sys.stderr)
        except Exception as e:
            print(f"[alpha-generator] WARN: failed to map analysis JSON ({e}); falling back to single-pass.", file=sys.stderr)

    md_content = fill_template(args.ticker, args.topic, overrides)
    output_pdf = output_dir / f"{args.ticker.upper()}_Analysis_{datetime.date.today().strftime('%Y-%m-%d')}.pdf"
    pdf_path = render_markdown_to_pdf(md_content, output_pdf)

    print(f"PDF: {pdf_path}")
    print(f"Markdown: {pdf_path.with_suffix('.md')}")
    if not args.no_email:
        print("EMAIL_PENDING")
    return 0

if __name__ == "__main__":
    sys.exit(main())
