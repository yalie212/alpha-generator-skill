#!/usr/bin/env python3
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
import json

NAVY=RGBColor(0x0B,0x16,0x28); DARK_NAVY=RGBColor(0x06,0x0D,0x1A)
GOLD=RGBColor(0xC9,0xA8,0x4C); LIGHT_GOLD=RGBColor(0xE8,0xC8,0x7A)
WHITE=RGBColor(0xFF,0xFF,0xFF); LIGHT_GRAY=RGBColor(0xCC,0xCC,0xCC)
MID_GRAY=RGBColor(0x88,0x88,0x88); TABLE_HDR=RGBColor(0x1A,0x2E,0x4A)
TABLE_ALT=RGBColor(0x11,0x1E,0x36); RED_BG=RGBColor(0x28,0x10,0x10)
RED_TEXT=RGBColor(0xFF,0xAA,0xAA); AMBER_BG=RGBColor(0x22,0x18,0x08)
SLIDE_W=Inches(13.33); SLIDE_H=Inches(7.5); TOTAL=9

def rect(sl,x,y,w,h,fill):
    sh=sl.shapes.add_shape(1,x,y,w,h); sh.fill.solid(); sh.fill.fore_color.rgb=fill; sh.line.fill.background()

def txt(sl,t,x,y,w,h,fn='Calibri',fs=Pt(14),bold=False,italic=False,color=WHITE,align=PP_ALIGN.LEFT,wrap=True):
    txb=sl.shapes.add_textbox(x,y,w,h); tf=txb.text_frame; tf.word_wrap=wrap
    p=tf.paragraphs[0]; p.alignment=align; r=p.add_run(); r.text=t; r.font.name=fn
    r.font.size=fs; r.font.bold=bold; r.font.italic=italic; r.font.color.rgb=color

def rtxt(sl,x,y,w,h,t,bg=NAVY,tc=WHITE,fn='Calibri',fs=Pt(14),bold=False,align=PP_ALIGN.LEFT):
    rect(sl,x,y,w,h,bg); txt(sl,t,x+Inches(0.1),y+Inches(0.08),w-Inches(0.2),h-Inches(0.16),fn,fs,bold,False,tc,align)

def gbar(sl,x,y,w,h=Pt(3)): rect(sl,x,y,w,h,GOLD)

def pgnum(sl,n):
    txt(sl,str(n)+' / '+str(TOTAL),SLIDE_W-Inches(1.2),SLIDE_H-Inches(0.4),Inches(1.1),Inches(0.3),fs=Pt(9),color=MID_GRAY,align=PP_ALIGN.RIGHT)

def hdr(sl,title,subtitle=None):
    rect(sl,0,0,SLIDE_W,SLIDE_H,DARK_NAVY); rect(sl,0,0,SLIDE_W,Inches(1.1),NAVY)
    gbar(sl,0,Inches(1.1),SLIDE_W,Pt(3))
    txt(sl,title,Inches(0.4),Inches(0.18),Inches(10),Inches(0.75),fs=Pt(28),bold=True,color=WHITE)
    if subtitle: txt(sl,subtitle,Inches(0.4),Inches(0.75),Inches(10),Inches(0.35),fs=Pt(13),color=LIGHT_GOLD,italic=True)

def mktbl(sl,hdrs,rows,x,y,w,h,cws,fs=Pt(12)):
    tbl=sl.shapes.add_table(1+len(rows),len(hdrs),x,y,w,h).table
    for ci,cw in enumerate(cws): tbl.columns[ci].width=cw
    for ci,h in enumerate(hdrs):
        c=tbl.cell(0,ci); c.fill.solid(); c.fill.fore_color.rgb=TABLE_HDR
        p=c.text_frame.paragraphs[0]; p.alignment=PP_ALIGN.CENTER; r=p.add_run()
        r.text=h; r.font.bold=True; r.font.size=fs; r.font.color.rgb=GOLD
    for ri,row in enumerate(rows):
        bg=TABLE_ALT if ri%2==0 else DARK_NAVY
        for ci,val in enumerate(row):
            c=tbl.cell(ri+1,ci); c.fill.solid(); c.fill.fore_color.rgb=bg
            p=c.text_frame.paragraphs[0]; p.alignment=PP_ALIGN.LEFT if ci==0 else PP_ALIGN.RIGHT
            r=p.add_run(); r.text=val; r.font.size=fs; r.font.color.rgb=WHITE

def colbox(sl,x,y,w,h,title,body,hcolor=TABLE_HDR):
    rect(sl,x,y,w,Pt(28),hcolor)
    txt(sl,title,x+Inches(0.1),y+Pt(4),w-Inches(0.2),Pt(22),fs=Pt(13),bold=True,color=GOLD)
    txb=sl.shapes.add_textbox(x,y+Pt(30),w,h-Pt(30)); tf=txb.text_frame; tf.word_wrap=True
    for line in body.split(chr(10)):
        p=tf.add_paragraph(); p.space_before=Pt(4); r=p.add_run(); r.text=line
        r.font.size=Pt(11.5); r.font.color.rgb=WHITE

def main():
    with open('/tmp/trading_data.json') as f:
        d=json.load(f)
    prs=Presentation(); prs.slide_width=SLIDE_W; prs.slide_height=SLIDE_H; BLANK=prs.slide_layouts[6]

    # SLIDE 1: COVER
    s=prs.slides.add_slide(BLANK)
    rect(s,0,0,SLIDE_W,SLIDE_H,DARK_NAVY); rect(s,0,0,Inches(0.12),SLIDE_H,GOLD)
    rect(s,0,SLIDE_H-Inches(1.2),SLIDE_W,Inches(1.2),NAVY)
    gbar(s,0,SLIDE_H-Inches(1.2),SLIDE_W,Pt(4))
    txt(s,'ALPHA GENERATOR',Inches(0.5),Inches(1.8),Inches(9),Inches(0.6),fs=Pt(14),bold=True,color=GOLD)
    txt(s,'Trading Pattern Analysis Report',Inches(0.5),Inches(2.35),Inches(9),Inches(2.4),fs=Pt(46),bold=True,color=WHITE)
    txt(s,d['account']+' | '+d['period'],Inches(0.5),Inches(5.2),Inches(9),Inches(0.5),fs=Pt(18),color=LIGHT_GOLD)
    txt(s,'Prepared by Alpha Generator on Zo Computer',Inches(0.5),SLIDE_H-Inches(0.85),Inches(9),Inches(0.4),fs=Pt(11),color=LIGHT_GRAY)
    pgnum(s,1)

    # SLIDE 2: PERFORMANCE SCORECARD
    s=prs.slides.add_slide(BLANK)
    hdr(s,'Performance Scorecard',d['account']+' - '+d['period'])
    mktbl(s,['Metric','March','YTD'],d['performance'],Inches(0.5),Inches(1.5),Inches(11.5),Inches(4.8),[Inches(4.5),Inches(3.5),Inches(3.5)],fs=Pt(13))
    txt(s,'Note: Values reflect end-of-day settle prices. Margin interest accrued monthly.',Inches(0.5),Inches(6.45),Inches(11.5),Inches(0.5),fs=Pt(9),color=MID_GRAY,italic=True)
    pgnum(s,2)

    # SLIDE 3: PORTFOLIO COMPOSITION
    s=prs.slides.add_slide(BLANK)
    hdr(s,'Portfolio Composition','End of '+d['period'])
    mktbl(s,['Asset Class','Value','Weight','YTD Change'],d['composition'],Inches(0.5),Inches(1.5),Inches(11.5),Inches(4.0),[Inches(4.0),Inches(2.5),Inches(2.0),Inches(3.0)],fs=Pt(13))
    pgnum(s,3)

    # SLIDE 4: OPTIONS ACTIVITY
    s=prs.slides.add_slide(BLANK)
    hdr(s,'Options Activity - Serial Rolling Pattern','Rolling OTM Calls Month-Over-Month')
    rtxt(s,Inches(0.5),Inches(1.4),Inches(5.4),Inches(2.9),
        'KEY OBSERVATIONS'+chr(10)+chr(10)+'Total ST losses from rolling: ~$10,295'+chr(10)+chr(10)+'Immediately re-entered April: $9,037'+chr(10)+chr(10)+'# Rolls executed: 9'+chr(10)+'Avg roll horizon: 30 DTE'+chr(10)+'Assignment events: 1 (BBAI)',
        bg=NAVY,tc=WHITE,fs=Pt(13))
    rtxt(s,Inches(6.1),Inches(1.4),Inches(6.4),Inches(2.9),
        'WARNING: SERIAL ROLLING PATTERN'+chr(10)+chr(10)+'OTM calls repeatedly rolled forward without closing. This is not a strategy. It compounds the cost of being wrong. If INTC cant reach $50 from $44 in one month, the answer is not to bet it will next month.'+chr(10)+chr(10)+'-> Recommendation: Close losing positions. Do not re-roll.',
        bg=RED_BG,tc=RED_TEXT,fs=Pt(12))
    mktbl(s,['Position','Type','Qty','Avg Cost','Current','P/L'],d['options_rolls'],Inches(0.5),Inches(4.55),Inches(12.0),Inches(1.7),[Inches(1.8),Inches(1.3),Inches(0.8),Inches(1.6),Inches(1.6),Inches(1.6)],fs=Pt(11))
    pgnum(s,4)

    # SLIDE 5: CONCENTRATION RISK
    s=prs.slides.add_slide(BLANK)
    hdr(s,'Concentration Risk','Top Holdings - Sector Exposure')
    txt(s,'TOP HOLDINGS',Inches(0.5),Inches(1.35),Inches(6),Inches(0.35),fs=Pt(11),bold=True,color=GOLD)
    mktbl(s,['Ticker','Value','Wt','Sector'],d['top_holdings'],Inches(0.5),Inches(1.72),Inches(6.2),Inches(2.6),[Inches(1.6),Inches(1.8),Inches(1.0),Inches(1.8)],fs=Pt(12))
    txt(s,'SECTOR EXPOSURE',Inches(7.0),Inches(1.35),Inches(6),Inches(0.35),fs=Pt(11),bold=True,color=GOLD)
    mktbl(s,['Sector','Weight'],d['sectors'],Inches(7.0),Inches(1.72),Inches(5.5),Inches(2.6),[Inches(3.2),Inches(2.3)],fs=Pt(12))
    rtxt(s,Inches(0.5),Inches(4.55),Inches(12.3),Inches(0.65),
        'WARNING: China ADR Concentration: 31% in correlated names | Margin Debt: 24% of Net Portfolio ($51,303)',
        bg=AMBER_BG,tc=LIGHT_GOLD,fs=Pt(12),bold=True)
    pgnum(s,5)

    # SLIDE 6: TRADING PATTERN REVIEW
    s=prs.slides.add_slide(BLANK)
    hdr(s,'Trading Pattern Review','What Worked - What Didnt - Key Pattern')
    colbox(s,Inches(0.4),Inches(1.4),Inches(3.85),Inches(4.9),
        'WHAT WORKED',
        'CVX Long Call: +$4,332 (17%)'+chr(10)+'Macro thesis (oil/energy) correct.'+chr(10)+'Clear catalyst, right structure.'+chr(10)+chr(10)+'BABA $165C Short: Premium capture.'+chr(10)+'INTC $57.5C Short: 30% OTM income.'+chr(10)+'USAR $28C Short: 87% OTM very safe.')
    colbox(s,Inches(4.5),Inches(1.4),Inches(3.85),Inches(4.9),
        'WHAT DIDNT',
        'Serial OTM Call Rolling: -$10,295'+chr(10)+'Same sequence every month:'+chr(10)+'Buy OTM -> go to near-zero ->'+chr(10)+'close at big loss -> re-buy next month.'+chr(10)+chr(10)+'BBAI Trap: Forced to buy 1,000 shares'+chr(10)+'at $3.00, cost basis $7.11.')
    colbox(s,Inches(8.65),Inches(1.4),Inches(4.3),Inches(4.9),
        'KEY PATTERN',
        'Serial OTM call rolling on speculative names.'+chr(10)+chr(10)+'Buying OTM calls on mid-cap China names and rolling them month-over-month is not a strategy. It compounds the cost of being wrong.'+chr(10)+chr(10)+'CVX playbook (macro thesis + right structure) is the template to replicate.')
    pgnum(s,6)

    # SLIDE 7: RISK ASSESSMENT
    s=prs.slides.add_slide(BLANK)
    hdr(s,'Risk Assessment','Probability - Impact - Severity')
    mktbl(s,['Risk Factor','Probability','Impact','Severity','Mitigation'],[
        ['Concentration (China ADR 31%)','High','High','Critical','Reduce to <=5% per name'],
        ['Serial rolling pattern','High','Medium','High','Stop rolling - close losers'],
        ['Margin utilization (24%)','Medium','High','High','Deleverage to <=10%'],
        ['BBAI equity trap','High','High','High','Exit position entirely'],
        ['China ADR regulatory risk','Medium','High','High','Consolidate top 3-5 convictions'],
        ['Liquidity risk (low-float)','Low','Medium','Medium','Set max position size'],
    ],Inches(0.5),Inches(1.5),Inches(12.2),Inches(3.8),[Inches(3.0),Inches(1.3),Inches(1.1),Inches(1.3),Inches(5.5)],fs=Pt(11))
    pgnum(s,7)

    # SLIDE 8: RECOMMENDATIONS
    s=prs.slides.add_slide(BLANK)
    hdr(s,'Recommendations','Priority - Action - Rationale - Timeline')
    mktbl(s,['Priority','Action','Rationale','Timeline'],[
        ['High','Stop rolling losing OTM calls. Set 60% stop-loss rule.','Serial rolling compounds cost of being wrong.','0-14 days'],
        ['High','Exit BBAI completely. Let 5C expire worthless.','1,000 shares at $7.11 cost basis vs $3.52 price. Recovery unlikely.','0-30 days'],
        ['High','Reduce margin from $51K to <=$25K.','24% of net portfolio at 5.75% APR. Forced-seller risk if drawdown continues.','0-30 days'],
        ['Medium','Replace long OTM calls with covered calls on core holdings.','GOOG ($31.5K), MSFT ($22.2K), TCEHY ($12.6K) can generate income.','30-60 days'],
        ['Medium','Consolidate China ADR lottery tickets. Pick top 3-5 convictions.','18+ sub-$1K positions create tax complexity and distract.','60-90 days'],
    ],Inches(0.5),Inches(1.5),Inches(12.2),Inches(3.2),[Inches(1.1),Inches(4.0),Inches(3.0),Inches(2.0)],fs=Pt(12))
    pgnum(s,8)

    # SLIDE 9: DISCLAIMER
    s=prs.slides.add_slide(BLANK)
    rect(s,0,0,SLIDE_W,SLIDE_H,DARK_NAVY); rect(s,0,0,Inches(0.12),SLIDE_H,GOLD)
    txt(s,'IMPORTANT DISCLOSURES',Inches(0.5),Inches(0.5),Inches(12),Inches(0.6),fs=Pt(13),bold=True,color=GOLD)
    disc=('This report is prepared by Alpha Generator, an automated analysis tool operating within the Zo Computer platform, '
        'and is intended for informational purposes only. It does not constitute personalized investment advice, a solicitation, '
        'or an offer to buy or sell any securities. All investment strategies involve risk, including the potential loss of principal.')
    txt(s,disc,Inches(0.5),Inches(1.2),Inches(12.3),Inches(5.0),fs=Pt(11),color=LIGHT_GRAY,wrap=True)
    txt(s,'Prepared by Alpha Generator on Zo Computer',Inches(0.5),SLIDE_H-Inches(0.7),Inches(12),Inches(0.4),fs=Pt(10),color=MID_GRAY)
    pgnum(s,9)

    out='/home/workspace/Skills/alpha-generator/templates/Yale_Trading_Pattern_March2026.pptx'
    prs.save(out)
    print('Saved:', out)

if __name__ == '__main__':
    main()
