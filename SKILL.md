---
name: alpha-generator
description: "Generate professional investment research reports in PDF format. Use when the user asks for an analysis report, investment recommendation explanation, ongoing position analysis, or any request that would benefit from a structured PDF report output. Triggers on requests like \"generate a report\", \"create a PDF analysis\", \"explain the recommendation\", \"why is this still a good buy\", or when saving report templates for reuse."
compatibility: Created for Zo Computer
metadata:
  author: yale.zo.computer
---
# Alpha Generator Skill

Generate polished, professional investment research PDF reports. Designed for explaining ongoing recommendations, analyzing positions, and producing institutional-quality output.

## Usage

When the user requests a report or analysis explanation, run:

```
python3 Skills/alpha-generator/scripts/generate_report.py --ticker <TICKER> --topic "<TOPIC>" [--output-dir <DIR>]
```

Or import the `generate_pdf_report` function in Python for programmatic use.

## Two ways to generate a report

This skill can run in **two modes**:

### 1. Single-pass (default)

The script writes the entire report in one model call. Cheap, fast, and
suitable when you already have the thesis and just need a clean deliverable.
Default behavior — no flag required.

```bash
python3 Scripts/alpha-generator/scripts/generate_report.py --ticker XLE --topic "XLE thesis update"
```

### 2. Wired research → PDF (multi-perspective)

When the user has *not* already done the research, run
`Skills/investment-analyst/` first to produce a 7-analyst JSON, then
feed that JSON into the template. This produces a more rigorous
report grounded in independent value/growth/macro/technical/risk/
sentiment/options perspectives, but costs more than single-pass mode.

Two ways to invoke the wired mode:

```bash
# A) One-step: investment-analyst runs internally, then PDF renders
python3 Scripts/alpha-generator/scripts/generate_report.py --ticker NVDA --mode research-to-pdf

# B) Two-step: use an existing analysis JSON
python3 Skills/investment-analyst/scripts/analyze.py NVDA --no-email
python3 Scripts/alpha-generator/scripts/generate_report.py --ticker NVDA --from-analysis Skills/analysis_results/NVDA_analysis.json
```

The mapper (`Scripts/alpha-generator/scripts/analysis_mapper.py`) converts
analyst output into template placeholders. For new runs, the analyst JSON is
schema v2 and the mapper reads it by dict access. Legacy prose JSONs on disk
still render through the regex fallback path. Fields the analyst does not
produce can still be filled via `--json-overrides` or by editing the generated
markdown.

## When to use which

- **Wired mode** for high-value outputs (partner updates, monthly position
  reviews, "give me a one-pager for my LP"). It is slower, but produces a
  report grounded in 7 independent research angles.
- **Single-pass** for quick drafts, internal-only notes, or when the
  thesis is already settled and you just need a clean PDF.

## Template Structure

Reports follow this sections:

1. **Executive Summary** — 1-paragraph verdict with key metrics. When the investment-analyst filings gate capped the result, the verdict badge says so ("Capped by filings gate (caution): STRONG BUY → BUY · max position 3% · trigger: …")
2. **Market Context** — Geopolitical/macro drivers
3. **Asset Overview** — Fundamental snapshot (price, YTD, valuation), plus a "Filing Metric" table from SEC XBRL when the Filings analyst ran: TTM FCF and margin, net debt, debt due in 12/24 months, YoY share change, stock-based comp % of revenue, receivables days now vs a year ago
4. **Bull Case / Bear Case**
5. **Scenario Analysis** — Base / Bear / Bull / Thesis Killer (4-box)
6. **SEC Filings Review** — the Filings analyst's summary and its Critical/High/Medium red flags (max 6), each linked to the sec.gov filing. Flags the code added without analyst review are marked "(code-detected)". Tickers without SEC filings get a one-line note; files that predate the Filings analyst omit the section
7. **Risk Matrix** — Probability × Impact table. With investment-analyst schema v3 it shows probability %, impact as % drawdown to equity value with its basis, and severity as expected loss, sorted worst first
8. **Position Sizing Guidance** — states the filings-gate maximum when a gate is active
9. **Catalysts & Timeline** — plus a "From filings" list of dated events disclosed in filings (maturities, lockups, convert windows, next 10-Q)
10. **Disclaimer** — names SEC EDGAR as the filing-data source and retrieval date

The SEC EDGAR contact address (`SEC_EDGAR_CONTACT`) never appears in a report: investment-analyst keeps it out of the JSON, and `generate_report.py`'s `redact_sec_contact()` strips it from the markdown before the PDF is built as a backstop.

## AI Model

**Default:** Claude Sonnet 4.6 (`claude-sonnet-4-6`) — balances analytical quality with cost efficiency.

When using wired mode (`--mode research-to-pdf`), the investment-analyst also defaults to Claude Sonnet 4.6. To use Opus 4.7 for maximum quality:

```bash
python3 Skills/alpha-generator/scripts/generate_report.py --ticker NVDA --mode research-to-pdf --analyst-model claude-opus-4-7
```

If you want the run to use your own Claude subscription rather than Zo's generic route, set `ZO_MODEL` to the exact provider-qualified model string that maps to your BYOK Claude provider before invoking the analyst skill.

## Output

- PDF saved to: `<output_dir>/<ticker>_Analysis_<YYYY-MM-DD>.pdf`
- Markdown source saved alongside for editing
- Automatically emailed to user unless `--no-email` flag is passed

## Examples

```bash
# Generate XLE analysis report
python3 Skills/alpha-generator/scripts/generate_report.py --ticker XLE --topic "Continuous buy recommendation rationale"

# Generate AAPL report without emailing
python3 Skills/alpha-generator/scripts/generate_report.py --ticker AAPL --topic "Q1 earnings analysis" --no-email
```

## Template Location

- Template: `Skills/alpha-generator/templates/report_template.md`
- Stylesheet: `Skills/alpha-generator/templates/report.css` (navy/gold institutional design system — see `AGENTS.md` "Report template redesign" for the full rationale)
- Fonts: `Skills/alpha-generator/assets/fonts/` (EB Garamond, Inter — referenced by absolute path in `report.css`; do not delete)
- Generator script: `Skills/alpha-generator/scripts/generate_report.py`
- Pre-event positioning check: `Skills/alpha-generator/scripts/positioning_check.py TICKER --event YYYY-MM-DD --pc X` (two-week price path, 3-month/YTD run, volume ratio; classifies the "buy the rumor, sell the news" quadrant). Run before any scenario table on a scheduled catalyst; rules and scorecards in `references/forecast-calibration-log.md`.
