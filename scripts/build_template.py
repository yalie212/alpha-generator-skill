from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

NAVY       = RGBColor(0x0B, 0x16, 0x28)
DARK_NAVY  = RGBColor(0x06, 0x0D, 0x1A)
GOLD       = RGBColor(0xC9, 0xA8, 0x4C)
LIGHT_GOLD = RGBColor(0xE8, 0xC8, 0x7A)
WHITE      = RGBColor(0xFF, 0xFF, 0xFF)
LIGHT_GRAY = RGBColor(0xCC, 0xCC, 0xCC)
MID_GRAY   = RGBColor(0x88, 0x88, 0x88)
TABLE_HDR  = RGBColor(0x1A, 0x2E, 0x4A)
TABLE_ALT  = RGBColor(0x11, 0x1E, 0x36)
RED_BG     = RGBColor(0x28, 0x10, 0x10)
RED_TEXT   = RGBColor(0xFF, 0xAA, 0xAA)
AMBER_BG   = RGBColor(0x22, 0x18, 0x08)

SLIDE_W = Inches(13.33)
SLIDE_H = Inches(7.5)
TOTAL   = 9

prs = Presentation()
prs.slide_width  = SLIDE_W
prs.slide_height = SLIDE_H
BLANK = prs.slide_layouts[6]

def rect(slide, x, y, w, h, fill):
    sh = slide.shapes.add_shape(1, x, y, w, h)
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.fill.background()
    return sh

def txt(slide, text, x, y, w, h, fn="Calibri", fs=Pt(14), bold=False,
        italic=False, color=WHITE, align=PP_ALIGN.LEFT, wrap=True):
    txb = slide.shapes.add_textbox(x, y, w, h)
    tf  = txb.text_frame
    tf.word_wrap = wrap
    p   = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.name  = fn
    run.font.size  = fs
    run.font.bold  = bold
    run.font.italic = italic
    run.font.color.rgb = color

def rtxt(slide, x, y, w, h, text, bg=NAVY, tc=WHITE, fn="Calibri",
         fs=Pt(14), bold=False, align=PP_ALIGN.LEFT):
    rect(slide, x, y, w, h, bg)
    txt(slide, text, x+Inches(0.1), y+Inches(0.08), w-Inches(0.2), h-Inches(0.16),
        fn, fs, bold, False, tc, align)

def gbar(slide, x, y, w, h=Pt(3)):
    rect(slide, x, y, w, h, GOLD)

def pgnum(slide, n):
    txt(slide, str(n) + " / " + str(TOTAL),
        SLIDE_W - Inches(1.2), SLIDE_H - Inches(0.4),
        Inches(1.1), Inches(0.3), fs=Pt(9), color=MID_GRAY, align=PP_ALIGN.RIGHT)

def hdr(slide, title, subtitle=None):
    rect(slide, 0, 0, SLIDE_W, SLIDE_H, DARK_NAVY)
    rect(slide, 0, 0, SLIDE_W, Inches(1.1), NAVY)
    gbar(slide, 0, Inches(1.1), SLIDE_W, Pt(3))
    txt(slide, title,
        Inches(0.4), Inches(0.18), Inches(10), Inches(0.75),
        fs=Pt(28), bold=True, color=WHITE)
    if subtitle:
        txt(slide, subtitle,
            Inches(0.4), Inches(0.75), Inches(10), Inches(0.35),
            fs=Pt(13), color=LIGHT_GOLD, italic=True)

def mktbl(slide, hdrs, rows, x, y, w, h, cws, fs=Pt(12)):
    tbl = slide.shapes.add_table(1+len(rows), len(hdrs), x, y, w, h).table
    for ci, cw in enumerate(cws):
        tbl.columns[ci].width = cw
    for ci, h_ in enumerate(hdrs):
        c = tbl.cell(0, ci)
        c.fill.solid()
        c.fill.fore_color.rgb = TABLE_HDR
        p = c.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = h_
        r.font.bold = True
        r.font.size = fs
        r.font.color.rgb = GOLD
    for ri, row in enumerate(rows):
        bg = TABLE_ALT if ri % 2 == 0 else DARK_NAVY
        for ci, val in enumerate(row):
            c = tbl.cell(ri+1, ci)
            c.fill.solid()
            c.fill.fore_color.rgb = bg
            p = c.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.RIGHT
            r = p.add_run()
            r.text = val
            r.font.size = fs
            r.font.color.rgb = WHITE


# ── SLIDE 1: COVER ──────────────────────────────────────────────
s = prs.slides.add_slide(BLANK)
rect(s, 0, 0, SLIDE_W, SLIDE_H, DARK_NAVY)
rect(s, 0, 0, Inches(0.12), SLIDE_H, GOLD)
rect(s, 0, SLIDE_H - Inches(1.2), SLIDE_W, Inches(1.2), NAVY)
gbar(s, 0, SLIDE_H - Inches(1.2), SLIDE_W, Pt(4))
txt(s, "ALPHA GENERATOR",
    Inches(0.5), Inches(1.8), Inches(9), Inches(0.6),
    fs=Pt(14), bold=True, color=GOLD)
txt(s, "Trading Pattern\nAnalysis Report",
    Inches(0.5), Inches(2.35), Inches(9), Inches(2.4),
    fs=Pt(46), bold=True, color=WHITE)
txt(s, "[Account Name]  |  [Month Year]",
    Inches(0.5), Inches(5.2), Inches(9), Inches(0.5),
    fs=Pt(18), color=LIGHT_GOLD)
txt(s, "Prepared by Alpha Generator  \u00b7  Zo Computer",
    Inches(0.5), SLIDE_H - Inches(0.85), Inches(9), Inches(0.4),
    fs=Pt(11), color=LIGHT_GRAY)
pgnum(s, 1)

# ── SLIDE 2: PERFORMANCE SCORECARD ──────────────────────────────
s = prs.slides.add_slide(BLANK)
hdr(s, "Performance Scorecard", "[Account Name] \u2014 [Month Year]")
mktbl(s,
    ["Metric", "This Month", "YTD"],
    [
        ["Beginning Value",        "$XXX,XXX.XX", "$XXX,XXX.XX"],
        ["Ending Value",           "$XXX,XXX.XX", "$XXX,XXX.XX"],
        ["Total Change",           "$XXX,XXX.XX", "$XXX,XXX.XX"],
        ["  % Change",             "[+/-XX.X%]",  "[+/-XX.X%]"],
        ["Market Depreciation",    "$XXX,XXX.XX", "$XXX,XXX.XX"],
        ["Dividends & Interest",   "+$XXX,XXX",   "+$XXX,XXX"],
        ["Expenses & Margin Int.", "($XXX,XXX)",  "($XXX,XXX)"],
        ["Realized ST Gains/Loss", "($XXX,XXX)",  "\u2014"],
        ["Realized LT Gains",      "+$XXX,XXX",   "\u2014"],
    ],
    Inches(0.5), Inches(1.5), Inches(11.5), Inches(4.8),
    [Inches(4.5), Inches(3.5), Inches(3.5)], fs=Pt(13))
txt(s, "Note: Values reflect end-of-day settle prices. Margin interest accrued monthly. Realized P/L is tax-year-to-date.",
    Inches(0.5), Inches(6.45), Inches(11.5), Inches(0.5),
    fs=Pt(9), color=MID_GRAY, italic=True)
pgnum(s, 2)

# ── SLIDE 3: PORTFOLIO COMPOSITION ──────────────────────────────
s = prs.slides.add_slide(BLANK)
hdr(s, "Portfolio Composition", "End of [Month Year]")
mktbl(s,
    ["Asset Class", "Value ($)", "Weight (%)", "YTD Change ($)"],
    [
        ["Equities",                  "$XXX,XXX", "XX.X%", "[+/-]"],
        ["ETFs",                     "$XXX,XXX", "XX.X%", "[+/-]"],
        ["Options (Market Value)",    "$XXX,XXX", "XX.X%", "[+/-]"],
        ["Cash / Money Market",      "$XXX,XXX", "XX.X%", "[+/-]"],
        ["Fixed Income",             "$XXX,XXX", "XX.X%", "[+/-]"],
        ["Alternatives / Other",      "$XXX,XXX", "XX.X%", "[+/-]"],
        ["TOTAL",                    "$XXX,XXX", "100%",  "\u2014"],
    ],
    Inches(0.5), Inches(1.5), Inches(11.5), Inches(4.0),
    [Inches(4.0), Inches(2.5), Inches(2.0), Inches(3.0)], fs=Pt(13))
pgnum(s, 3)


# ── SLIDE 4: OPTIONS ACTIVITY ───────────────────────────────────
s = prs.slides.add_slide(BLANK)
hdr(s, "Options Activity", "Rolling Patterns \u00b7 Expiration Management")
rtxt(s, Inches(0.5), Inches(1.4), Inches(5.4), Inches(2.9),
    "KEY OBSERVATIONS\n\n"
    "\u2022 Total premium paid:        $XXX\n"
    "\u2022 Total premium received:   $XXX\n"
    "\u2022 Net premium cost:         $XXX\n\n"
    "\u2022 # Rolls executed:         [X]\n"
    "\u2022 Avg roll horizon:         [X] DTE\n"
    "\u2022 Assignment events:        [X]",
    bg=NAVY, tc=WHITE, fs=Pt(13))
rtxt(s, Inches(6.1), Inches(1.4), Inches(6.4), Inches(2.9),
    "\u26a0\ufe0f  FLAG: SERIAL ROLLING PATTERN\n\n"
    "OTM calls repeatedly rolled forward without closing. "
    "This is not a strategy \u2014 it compounds the cost of being wrong "
    "and increases exposure to accelerated tail risk if the underlying "
    "moves aggressively against the position.\n\n"
    "\u2192 Recommendation: Review exit discipline.",
    bg=RED_BG, tc=RED_TEXT, fs=Pt(12))
mktbl(s,
    ["Position", "Type", "Qty", "Avg Cost", "Current", "P/L ($)"],
    [
        ["[Ticker]", "Call/Put", "X", "$XX.XX", "$XX.XX", "[+/-]"],
        ["[Ticker]", "Call/Put", "X", "$XX.XX", "$XX.XX", "[+/-]"],
        ["[Ticker]", "Call/Put", "X", "$XX.XX", "$XX.XX", "[+/-]"],
    ],
    Inches(0.5), Inches(4.55), Inches(12.0), Inches(1.7),
    [Inches(1.8), Inches(1.3), Inches(0.8), Inches(1.6), Inches(1.6), Inches(1.6)], fs=Pt(11))
pgnum(s, 4)

# ── SLIDE 5: CONCENTRATION RISK ─────────────────────────────────
s = prs.slides.add_slide(BLANK)
hdr(s, "Concentration Risk", "Top Holdings \u00b7 Sector Exposure")
txt(s, "TOP HOLDINGS", Inches(0.5), Inches(1.35), Inches(6), Inches(0.35),
    fs=Pt(11), bold=True, color=GOLD)
mktbl(s, ["Ticker", "Value ($)", "Wt %", "Sector"],
    [
        ["[TICKER]", "$XXX,XXX", "XX.X%", "[Sector]"],
        ["[TICKER]", "$XXX,XXX", "XX.X%", "[Sector]"],
        ["[TICKER]", "$XXX,XXX", "XX.X%", "[Sector]"],
        ["[TICKER]", "$XXX,XXX", "XX.X%", "[Sector]"],
        ["[TICKER]", "$XXX,XXX", "XX.X%", "[Sector]"],
    ],
    Inches(0.5), Inches(1.72), Inches(6.2), Inches(2.6),
    [Inches(1.6), Inches(1.8), Inches(1.0), Inches(1.8)], fs=Pt(12))
txt(s, "SECTOR EXPOSURE", Inches(7.0), Inches(1.35), Inches(6), Inches(0.35),
    fs=Pt(11), bold=True, color=GOLD)
mktbl(s, ["Sector", "Weight %"],
    [
        ["[Sector A]", "XX.X%"],
        ["[Sector B]", "XX.X%"],
        ["[Sector C]", "XX.X%"],
        ["[Sector D]", "XX.X%"],
        ["[Sector E]", "XX.X%"],
    ],
    Inches(7.0), Inches(1.72), Inches(5.5), Inches(2.6),
    [Inches(3.2), Inches(2.3)], fs=Pt(12))
rtxt(s, Inches(0.5), Inches(4.55), Inches(12.3), Inches(0.65),
    "\u26a0\ufe0f  Concentration Flag: [Top-5 concentration: XX.X%]  |  "
    "[Sector A: XX.X%]  |  [Recommend: reduce to \u2264X% per name]",
    bg=AMBER_BG, tc=LIGHT_GOLD, fs=Pt(12), bold=True)
pgnum(s, 5)

# ── SLIDE 6: TRADING PATTERN REVIEW ─────────────────────────────
s = prs.slides.add_slide(BLANK)
hdr(s, "Trading Pattern Review", "What Worked \u00b7 What Didn't \u00b7 Why")

def colbox(slide, x, y, w, h, title, body, hcolor=TABLE_HDR):
    rect(slide, x, y, w, Pt(28), hcolor)
    txt(slide, title, x+Inches(0.1), y+Pt(4), w-Inches(0.2), Pt(22),
        fs=Pt(13), bold=True, color=GOLD)
    txb = slide.shapes.add_textbox(x, y+Pt(30), w, h-Pt(30))
    tf = txb.text_frame; tf.word_wrap = True
    for line in body.split("\n"):
        p = tf.add_paragraph(); p.space_before = Pt(4)
        r = p.add_run(); r.text = line
        r.font.size = Pt(11.5); r.font.color.rgb = WHITE

colbox(s, Inches(0.4), Inches(1.4), Inches(3.85), Inches(4.9),
    "\u2713  WHAT WORKED",
    "[Trade A]: +$[X,XXX] ([X]%)\n"
    "Reason: [thesis confirmation]\n\n"
    "[Trade B]: +$[X,XXX] ([X]%)\n"
    "Reason: [momentum + catalysts]\n\n"
    "[Trade C]: +$[X,XXX] ([X]%)\n"
    "Reason: [sector rotation tailwind]")
colbox(s, Inches(4.5), Inches(1.4), Inches(3.85), Inches(4.9),
    "\u2717  WHAT DIDN'T",
    "[Trade D]: ($[X,XXX]) ([X]%)\n"
    "Reason: [timing / thesis gap]\n\n"
    "[Trade E]: ($[X,XXX]) ([X]%)\n"
    "Reason: [overstay on volatility]\n\n"
    "[Trade F]: ($[X,XXX]) ([X]%)\n"
    "Reason: [macro headwind]")
colbox(s, Inches(8.65), Inches(1.4), Inches(4.3), Inches(4.9),
    "\u26a1  KEY PATTERN",
    "[Describe the dominant pattern observed this period \u2014 e.g.,\n"
    "'Serial OTM call rolling into weak momentum names',\n"
    "'Premature stop-losses on high-beta names',\n"
    "'Over-concentration in mid-cap tech without hedges']\n\n"
    "Implication: [what this means for next period]")
pgnum(s, 6)


# ── SLIDE 7: RISK ASSESSMENT ────────────────────────────────────
s = prs.slides.add_slide(BLANK)
hdr(s, "Risk Assessment", "Probability \u00b7 Impact \u00b7 Severity")
mktbl(s,
    ["Risk Factor", "Probability", "Impact", "Severity", "Mitigation"],
    [
        ["Concentration (top-5 names)", "High",   "High",   "Critical", "Reduce to \u2264[X]% per name"],
        ["Options over-exposure",        "High",   "Medium", "High",      "Review roll discipline"],
        ["Margin utilization",          "Medium", "High",   "High",      "Deleverage to \u2264[X]%"],
        ["Sector concentration",       "Medium", "Medium", "Medium",    "Rotate into sectors X / Y"],
        ["Liquidity risk (low-float)",   "Low",    "High",   "Medium",    "Set max position size"],
        ["Macro tail risk (rates)",     "Medium", "High",   "High",      "Hedge with [instrument]"],
    ],
    Inches(0.5), Inches(1.5), Inches(12.2), Inches(3.8),
    [Inches(3.0), Inches(1.3), Inches(1.1), Inches(1.3), Inches(5.5)], fs=Pt(11))
pgnum(s, 7)

# ── SLIDE 8: RECOMMENDATIONS ────────────────────────────────────
s = prs.slides.add_slide(BLANK)
hdr(s, "Recommendations", "Priority \u00b7 Action \u00b7 Rationale \u00b7 Timeline")
mktbl(s,
    ["Priority", "Action", "Rationale", "Timeline"],
    [
        ["High",   "Reduce [Ticker] from XX% \u2192 \u2264[X]%",    "Concentration risk",         "0-30 days"],
        ["High",   "Review options roll discipline",                "Serial rolling pattern",     "0-14 days"],
        ["Medium", "Deleverage margin to \u2264[X]%",               "Margin utilization risk",     "30-60 days"],
        ["Medium", "Rotate [Sector A] into X / Y",                  "Sector concentration",        "30-60 days"],
        ["Low",    "Set liquidity screens for low-float names",     "Liquidity tail risk",        "Next quarter"],
    ],
    Inches(0.5), Inches(1.5), Inches(12.2), Inches(3.2),
    [Inches(1.1), Inches(4.0), Inches(3.0), Inches(2.0)], fs=Pt(12))
pgnum(s, 8)

# ── SLIDE 9: DISCLAIMER ─────────────────────────────────────────
s = prs.slides.add_slide(BLANK)
rect(s, 0, 0, SLIDE_W, SLIDE_H, DARK_NAVY)
rect(s, 0, 0, Inches(0.12), SLIDE_H, GOLD)
txt(s, "IMPORTANT DISCLOSURES",
    Inches(0.5), Inches(0.5), Inches(12), Inches(0.6),
    fs=Pt(13), bold=True, color=GOLD)
disclaimer = (
    "This report is prepared by Alpha Generator, an automated analysis tool operating within the Zo Computer platform, "
    "and is intended for informational purposes only. It does not constitute personalized investment advice, a solicitation, "
    "or an offer to buy or sell any securities. All investment strategies involve risk, including the potential loss of principal.\n\n"
    "Performance data shown reflects recorded account metrics. Past performance is not indicative of future results. "
    "All values are sourced from account statements and believed to be accurate; no independent verification has been performed.\n\n"
    "Realized gains and losses are reported on a tax-year basis. Consult a qualified financial advisor or tax professional "
    "before making investment decisions.\n\n"
    "Alpha Generator and Zo Computer assume no liability for investment decisions made based on this report."
)
txt(s, disclaimer,
    Inches(0.5), Inches(1.2), Inches(12.3), Inches(5.0),
    fs=Pt(11), color=LIGHT_GRAY, wrap=True)
txt(s, "Prepared by Alpha Generator on Zo Computer  \u00b7  yale.zo.computer",
    Inches(0.5), SLIDE_H - Inches(0.7), Inches(12), Inches(0.4),
    fs=Pt(10), color=MID_GRAY)
pgnum(s, 9)

# ── SAVE ────────────────────────────────────────────────────────
out = "/home/workspace/Skills/alpha-generator/templates/Alpha_Generator_Template.pptx"
prs.save(out)
print("Saved:", out)
