"""Builds docs/AI_Trading_Assistant.pptx (16:9) with python-pptx.

Source of truth: the code, tests, eval/report.json and ARCHITECTURE.md in this repo. Unmeasured values are
[placeholders]. Run: py docs/build_deck.py
"""
import json
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "AI_Trading_Assistant.pptx"
REPORT = json.loads((ROOT / "eval" / "report.json").read_text(encoding="utf-8"))["summary"]
N_TESTS = sum(open(p, encoding="utf-8").read().count("\ndef test_") for p in (ROOT / "tests").glob("test_*.py"))

NAVY, BG, TEAL = "0F1E2E", "F6F7F4", "0B7A6E"
WHITE, GREY, LINE, TINT, MUTED = "FFFFFF", "5B6670", "D5D9D4", "E3F1EF", "8A949C"
FONT, MONO = "Calibri", "Courier New"
W, H = 13.333, 7.5
TOTAL = 9


def rgb(h):
    return RGBColor.from_string(h)


# ---------------------------------------------------------------- primitives
def _fill_tf(tf, paras, size, color, bold, align, anchor, margin, font):
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(0.04)
    for i, p in enumerate(paras):
        p = p if isinstance(p, dict) else {"t": p}
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = p.get("a", align)
        if p.get("sa") is not None:
            para.space_after = Pt(p["sa"])
        if p.get("sb") is not None:
            para.space_before = Pt(p["sb"])
        runs = p["t"] if isinstance(p["t"], list) else [(p["t"], {})]
        for text, o in runs:
            r = para.add_run()
            r.text = text
            f = r.font
            f.name = o.get("f", p.get("f", font))
            f.size = Pt(o.get("s", p.get("s", size)))
            f.bold = o.get("b", p.get("b", bold))
            f.italic = o.get("i", p.get("i", False))
            f.color.rgb = rgb(o.get("c", p.get("c", color)))


def text(slide, x, y, w, h, paras, size=14, color=NAVY, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, margin=0.0, font=FONT, name=None):
    s = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        s.name = name
    _fill_tf(s.text_frame, paras if isinstance(paras, list) else [paras], size, color, bold, align, anchor, margin, font)
    return s


def box(slide, x, y, w, h, fill=WHITE, line=None, paras=None, size=14, color=NAVY, bold=False,
        align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.MIDDLE, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.06,
        margin=0.12, font=FONT, name=None, line_w=1.0):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        s.name = name
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(line_w)
    else:
        s.line.fill.background()
    if paras:
        _fill_tf(s.text_frame, paras if isinstance(paras, list) else [paras], size, color, bold, align, anchor, margin, font)
    return s


def arrow(slide, x1, y1, x2, y2, color=MUTED, width=1.5, head=True):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    if head:
        ln = c.line._get_or_add_ln()
        t = etree.SubElement(ln, qn("a:tailEnd"))
        t.set("type", "triangle")
        t.set("w", "med")
        t.set("len", "med")
    return c


def table(slide, x, y, w, rows, col_w, row_h=0.42, size=13, header_fill=NAVY, first_col_bold=True):
    shp = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(row_h * len(rows)))
    tbl = shp.table
    tbl.first_row = True
    tbl.horz_banding = False
    for i, cw in enumerate(col_w):
        tbl.columns[i].width = Inches(cw)
    for r, row in enumerate(rows):
        tbl.rows[r].height = Inches(row_h)
        for c, val in enumerate(row):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(header_fill if r == 0 else (WHITE if r % 2 else BG))
            cell.margin_left = cell.margin_right = Inches(0.1)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            runs = val if isinstance(val, list) else [(val, {})]
            for t_, o in runs:
                rr = p.add_run()
                rr.text = t_
                rr.font.name = FONT
                rr.font.size = Pt(o.get("s", size))
                rr.font.bold = o.get("b", r == 0 or (c == 0 and first_col_bold))
                rr.font.color.rgb = rgb(o.get("c", WHITE if r == 0 else NAVY))
    return shp


def frame(prs, n, kicker, title, notes):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb(BG)
    text(s, 0.6, 0.3, 8, 0.28, kicker.upper(), size=11, color=TEAL, bold=True, name="kicker")
    text(s, 0.6, 0.6, 12.1, 1.0, title, size=28, color=NAVY, bold=True, anchor=MSO_ANCHOR.TOP, name="title")
    text(s, 0.6, 7.02, 8, 0.28, "AI Trading Assistant · interview demo", size=10, color=MUTED, name="footer")
    text(s, 11.73, 7.02, 1.0, 0.28, f"{n} / {TOTAL}", size=10, color=MUTED, align=PP_ALIGN.RIGHT, name="page")
    s.notes_slide.notes_text_frame.text = notes
    return s


def P(t, **k):
    return {"t": t, **k}


# ---------------------------------------------------------------- slides
def slide1(prs):
    s = frame(prs, 1, "Business case",
              "Trading decisions wait on data: the goal is a brief in minutes and answers in seconds",
              "The problem in one line is data-to-decision latency. This is a fashion e-commerce retailer with over three "
              "billion pounds of revenue across more than thirty markets, and about eighty trading managers. Every Monday each "
              "of them spends three to four hours building a weekly trading brief: opening dashboards, copying numbers, writing "
              "commentary and hunting for why categories moved. In the mid-week trade meeting, questions go to analysts and take "
              "around forty-eight hours to answer, so the decision has usually been forced by the time the answer lands. "
              "The data already exists in the trading warehouse, the on-site and in-app analytics, and the competitor feeds, so "
              "this is not a data problem, it is a latency problem. The goal is a brief in minutes, answers in seconds, and every "
              "number cited back to its source. On ROI, I deliberately left placeholders: hours saved per manager per week, "
              "times eighty managers, times a loaded hourly cost. I would fill those from a pilot rather than estimate them, "
              "because an invented ROI would undermine a product whose whole point is that it never invents numbers.")
    text(s, 0.6, 1.85, 6.4, 0.3, "The problem", size=12, color=TEAL, bold=True)
    text(s, 0.6, 2.15, 6.6, 0.72, "Data-to-decision latency", size=36, color=NAVY, bold=True)
    text(s, 0.6, 2.9, 6.4, 0.65, "Fashion e-commerce · £3bn+ revenue · 30+ markets. The data already exists: "
         "warehouse, analytics, competitor feeds.", size=14, color=GREY)
    box(s, 7.55, 1.85, 5.18, 1.65, fill=WHITE, line=LINE, anchor=MSO_ANCHOR.TOP, margin=0.2, paras=[
        P("Goal", s=12, c=TEAL, b=True, sa=6),
        P([("Brief in minutes", {"b": True})], s=16, sa=2),
        P([("Answers in seconds", {"b": True})], s=16, sa=2),
        P([("Every number cited", {"b": True})], s=16)])
    stats = [("80", "trading managers"), ("3–4 hrs", "per manager, every Monday, building the brief"),
             ("~48 hrs", "to answer a mid-week trade-meeting question")]
    cw = (12.13 - 2 * 0.3) / 3
    for i, (big, lab) in enumerate(stats):
        x = 0.6 + i * (cw + 0.3)
        box(s, x, 3.85, cw, 1.5, fill=WHITE, line=LINE, anchor=MSO_ANCHOR.TOP, margin=0.2, paras=[
            P(big, s=40, b=True, c=NAVY if i == 0 else TEAL), P(lab, s=14, c=GREY)])
    box(s, 0.6, 5.75, 12.13, 1.0, fill=NAVY, anchor=MSO_ANCHOR.MIDDLE, margin=0.3, paras=[
        P([("ROI per week  =  ", {"c": WHITE}), ("[__ hrs saved / manager]", {"c": "7FD3C8", "b": True}),
           ("  ×  80 managers  ×  ", {"c": WHITE}), ("[£__ / hr]", {"c": "7FD3C8", "b": True})], s=20),
        P("Placeholders are filled from pilot measurements, not estimated", s=12, c="B8C2CA")])


def slide2(prs):
    s = frame(prs, 2, "Solution & architecture",
              "One assistant over existing data: offline today, Azure by configuration, same code and tests",
              "This is the one-slide view. On the left, the surfaces: in production that's Teams and Outlook, in the demo "
              "Streamlit stands in. Power Automate fires the Monday brief run at six a.m. Everything goes through a FastAPI "
              "backend that does JWT authentication and role checks. The work happens in a LangGraph graph of agents: router, "
              "metrics, drivers, knowledge, writer and verifier, with interrupt-based approvals. On the right are the four "
              "things the agents touch, each behind an interface. Metric tools read the existing warehouse, analytics and "
              "competitor APIs, read-only, no new pipelines. Knowledge retrieval runs on Chroma with a deterministic embedder "
              "offline, and on Azure AI Search with text-embedding-3-small live. The language model is rules and templates "
              "offline and Azure OpenAI live. State is SQLite plus the LangGraph checkpointer now, and Cosmos DB in production. "
              "One environment variable, APP_MODE, switches offline to live; live mode refuses to start if any Azure variable "
              "is missing. The four decisions at the bottom are the ones I'd defend: deterministic first, one switch, "
              "swappable interfaces, and no new data pipelines.")
    top, hgt = 1.8, 3.7
    box(s, 0.6, top, 2.3, 1.75, fill=WHITE, line=LINE, paras=[
        P("Teams / Outlook", b=True, s=15), P("Streamlit in the demo", s=12, c=GREY)])
    box(s, 0.6, top + 1.95, 2.3, 1.75, fill=WHITE, line=LINE, paras=[
        P("Power Automate", b=True, s=15), P("Mon 06:00 → POST /briefs/run", s=12, c=GREY)])
    box(s, 3.3, top, 2.0, hgt, fill=WHITE, line=NAVY, line_w=1.5, paras=[
        P("FastAPI", b=True, s=16, sa=4), P("JWT · RBAC", s=13, c=GREY, sa=4),
        P("/chat /briefs /approvals /meeting /trace", s=12, c=GREY)])
    box(s, 5.7, top, 2.65, hgt, fill=TEAL, paras=[
        P("LangGraph agents", b=True, s=16, c=WHITE, sa=6),
        P("router · metrics · drivers · knowledge · writer · verifier", s=13, c=WHITE, sa=6),
        P("typed state · interrupt() approvals", s=12, c="CDEBE7")])
    rows = [("Metric tools → existing APIs", "warehouse · analytics · competitor", "seeded mocks", "real read-only APIs"),
            ("RAG (text only)", None, "Chroma + hash embedder", "AI Search + embed-3-small"),
            ("LLM", None, "rules + templates", "Azure OpenAI"),
            ("State", None, "SQLite + checkpointer", "Cosmos DB (prod)")]
    rh, gap, rx, rw = (hgt - 3 * 0.12) / 4, 0.12, 8.75, 3.98
    for i, (t1, sub, off, live) in enumerate(rows):
        y = top + i * (rh + gap)
        paras = [P(t1, b=True, s=14, sa=2)]
        if sub:
            paras.append(P(sub, s=11, c=GREY, sa=2))
        paras.append(P([("OFFLINE ", {"b": True, "c": GREY}), (off, {"c": GREY}),
                        ("   LIVE ", {"b": True, "c": TEAL}), (live, {"c": TEAL})], s=11))
        box(s, rx, y, rw, rh, fill=WHITE, line=LINE, paras=paras, margin=0.14)
        arrow(s, 8.35, top + hgt / 2, rx, y + rh / 2)
    arrow(s, 2.9, top + 0.875, 3.3, top + 0.875)
    arrow(s, 2.9, top + 2.825, 3.3, top + 2.825)
    arrow(s, 5.3, top + hgt / 2, 5.7, top + hgt / 2)
    calls = ["Deterministic first: maths, access and checks run in code",
             "One switch: APP_MODE offline | live, same code and tests",
             "Swappable interfaces: DataSource, VectorStore, Embedder, Repository",
             "Read-only over existing systems: no new data pipelines"]
    cw = (12.13 - 3 * 0.25) / 4
    for i, c in enumerate(calls):
        box(s, 0.6 + i * (cw + 0.25), 5.8, cw, 0.95, fill=TINT, paras=[P(c, s=13)], margin=0.15)


def slide3(prs):
    s = frame(prs, 3, "Agent flow",
              "Six agents share one typed state, with capped loops and a human gate before anything risky",
              "Here's the flow for a question. The router is rules first and only calls the model when it's unsure, under 0.7 "
              "confidence. Out-of-scope or unanswerable questions skip straight to the writer, which says so plainly. The "
              "metrics agent calls the metric tools, which is also where access control is enforced. For why-questions the "
              "drivers agent runs at most three tool rounds: traffic times conversion times order value, then stock and "
              "margin, then competitor price and promotions. Knowledge retrieves the top four text chunks. The writer drafts "
              "with placeholders and the verifier checks every number. If verification fails in live mode, the writer gets one "
              "retry, two attempts maximum. In the meeting surface, a low-confidence answer goes to a human gate: LangGraph "
              "interrupt pauses the graph and it resumes on approval. Underneath, every agent reads and writes one shared state, "
              "and each field has exactly one owner; a decorator raises if an agent writes a field it doesn't own. Each "
              "handoff is a pydantic model. The SQLite checkpointer means a paused approval survives a restart, and there's a "
              "test for that. Every loop is capped so nothing can spin.")
    nodes = [("router", "rules first, LLM if unsure", "RouteDecision"),
             ("metrics", "metric tools + RBAC", "MetricBundle"),
             ("drivers", "why it moved · ≤3 rounds", "DriverFindings"),
             ("knowledge", "RAG · top 4", "KnowledgeBundle"),
             ("writer", "{{m#}} placeholders", "Draft"),
             ("verifier", "numbers + citations", "VerifiedAnswer")]
    nw, gap, y, nh = 1.68, 0.41, 2.35, 0.95
    for i, (n, sub, model) in enumerate(nodes):
        x = 0.6 + i * (nw + gap)
        box(s, x, y, nw, nh, fill=NAVY if n != "verifier" else TEAL, align=PP_ALIGN.CENTER, margin=0.08, paras=[
            P(n, b=True, s=15, c=WHITE), P(sub, s=11, c="D7DEE4")])
        text(s, x, y + nh + 0.06, nw - 0.3, 0.28, P(f"→ {model}", i=True), size=11, color=GREY)
        if i < len(nodes) - 1:
            arrow(s, x + nw, y + nh / 2, x + nw + gap, y + nh / 2)
    wx = 0.6 + 4 * (nw + gap) + nw / 2
    vx = 0.6 + 5 * (nw + gap) + nw / 2
    arrow(s, vx, y, vx, y - 0.3, head=False, color=TEAL)
    arrow(s, vx, y - 0.3, wx, y - 0.3, head=False, color=TEAL)
    arrow(s, wx, y - 0.3, wx, y, color=TEAL)
    text(s, wx + 0.2, y - 0.6, 3.3, 0.28, "retry on fail · ≤2 attempts", size=11, color=TEAL, bold=True)
    gx = 0.6 + 5 * (nw + gap)
    arrow(s, gx + nw - 0.25, y + nh, gx + nw - 0.25, 3.85, color=TEAL)
    box(s, gx - 1.6, 3.85, nw + 1.6, 0.85, fill=WHITE, line=TEAL, line_w=1.5, margin=0.12, paras=[
        P("Human gate · interrupt()", b=True, s=13, c=TEAL), P("meeting answer, confidence < 0.7", s=11, c=GREY)])
    text(s, 0.6, 3.75, 7.0, 0.55, [P("Out of scope or unanswerable: router → writer, which says so plainly", s=12, c=GREY)])
    box(s, 0.6, 4.95, 12.13, 0.85, fill=TINT, margin=0.2, paras=[
        P([("Shared LangGraph state  ", {"b": True}),
           ("request · route · metrics · drivers · knowledge · draft · verified · approval", {}),
           ("   each field has one owner (@owned)", {"c": TEAL, "b": True})], s=13)])
    box(s, 0.6, 6.0, 5.95, 0.8, fill=WHITE, line=LINE, margin=0.15, paras=[
        P([("SQLite checkpointer  ", {"b": True}), ("paused approvals survive restart (tested)", {"c": GREY})], s=13)])
    box(s, 6.78, 6.0, 5.95, 0.8, fill=WHITE, line=LINE, margin=0.15, paras=[
        P([("Caps  ", {"b": True}), ("3 driver rounds · 2 writer attempts · 300 tool calls · recursion 25", {"c": GREY})], s=13)])


def slide4(prs):
    s = frame(prs, 4, "The grounding rule",
              "The LLM never writes numbers: every figure is computed, cited and verified",
              "This is the rule the whole design hangs on: the language model never writes a number. Step one, metric tools "
              "compute every value in code and attach a source record: system, endpoint, parameters, timestamp and link. "
              "Step two, the writer only ever emits placeholders like m1, m2. Step three, code fills each placeholder with "
              "the tool's display value and a citation tag. Step four, a code verifier extracts every number in the final "
              "text and matches it against the tool results. Anything that doesn't match is replaced with \"I can't confirm "
              "that figure\", and a brief that fails is held for an analyst instead of being sent. The two examples are real "
              "outputs from the demo. Top: the Germany Dresses answer, where the placeholder becomes minus eighteen percent "
              "with a citation. Bottom: the France brief quoted a competitor's press-release claim of forty percent. No tool "
              "produced that number, so the verifier removed it and the brief was held. Retrieved text is context, never a "
              "source of numbers.")
    steps = [("Tools compute", "Value + source: system, endpoint, params, timestamp, link"),
             ("Writer drafts", "Only {{m1}} placeholders, never digits"),
             ("Code fills", "Tool display value + [S#] citation"),
             ("Verifier checks", "Every number vs tool results; unmatched → removed, brief held")]
    cw, gap = (12.13 - 3 * 0.4) / 4, 0.4
    for i, (t1, t2) in enumerate(steps):
        x = 0.6 + i * (cw + gap)
        box(s, x, 1.8, cw, 1.8, fill=WHITE, line=LINE, anchor=MSO_ANCHOR.TOP, margin=0.18, paras=[
            P(str(i + 1), s=22, b=True, c=TEAL, sa=2), P(t1, s=16, b=True, sa=4), P(t2, s=13, c=GREY)])
        if i < 3:
            arrow(s, x + cw, 2.7, x + cw + gap, 2.7)
    text(s, 0.6, 3.9, 5.5, 0.3, "Writer draft", size=12, color=GREY, bold=True)
    text(s, 6.73, 3.9, 6.0, 0.3, "Final text after the verifier", size=12, color=GREY, bold=True)
    ex = [("Germany Dresses net sales moved {{m3}} week on week",
           [("Germany Dresses net sales moved ", {}), ("-18.0% [S1]", {"b": True, "c": TEAL}), (" week on week", {})],
           "PASS", TEAL),
          ("“RivalCo … claims its denim sales rose 40% during its promotion”",
           [("“RivalCo … claims its denim sales rose ", {}), ("I can't confirm that figure", {"b": True, "c": "B3261E"}),
            (" during its promotion”", {})], "HELD", "B3261E")]
    for i, (before, after, tag, col) in enumerate(ex):
        y = 4.25 + i * 1.3
        box(s, 0.6, y, 5.6, 1.1, fill=WHITE, line=LINE, margin=0.18, font=MONO, paras=[P(before, s=13, f=MONO)])
        arrow(s, 6.2, y + 0.55, 6.73, y + 0.55, color=NAVY)
        box(s, 6.73, y, 4.9, 1.1, fill=WHITE, line=col, line_w=1.5, margin=0.18, paras=[P(after, s=13, f=MONO)])
        box(s, 11.78, y + 0.3, 0.95, 0.5, fill=col, align=PP_ALIGN.CENTER, margin=0.04, paras=[P(tag, s=12, b=True, c=WHITE)])


def slide5(prs):
    s = frame(prs, 5, "Security, governance & human in the loop",
              "Access is enforced in code, and a human approves anything that leaves the system",
              "Security is in code, not in the prompt. Authentication is JWT; the token proves identity but roles and scopes "
              "are always re-read from the user store, so a tampered claim can't widen access. There are four roles. A trading "
              "manager sees only their own markets and categories. Head of trading sees everything and is the only role that "
              "can approve the Monday brief batch. An analyst sees everything and is the only role that can release a brief "
              "that failed verification. An auditor has no trading data at all, just the audit log. Row-level filtering lives "
              "inside the metric tools and is deny by default; the model never decides access. In the demo, the Germany manager "
              "asks about France Denim, gets a refusal with no numbers, and the refusal lands in the audit log. On the right, "
              "the four things that need a human: the brief batch, held briefs, low-confidence meeting answers and follow-up "
              "tasks. All four use LangGraph interrupt and resume. Finally, retrieved text is treated as data: there's a "
              "planted prompt injection in the Netherlands competitor note, and a test proves it's ignored.")
    rows = [["Role", "Data scope", "Approves"],
            ["trading_manager", "Own markets & categories", "—"],
            ["head_of_trading", "All markets", "Brief batch, meeting answers, tasks"],
            ["analyst", "All markets", "Held briefs, meeting answers, tasks"],
            ["auditor", "None: audit log only", "—"]]
    table(s, 0.6, 1.85, 7.1, rows, [2.0, 2.3, 2.8], row_h=0.68, size=13)
    text(s, 8.1, 1.8, 4.6, 0.3, "Human approval before…", size=12, color=TEAL, bold=True)
    hitl = [("Sending Monday briefs", "head_of_trading approves the batch"),
            ("A brief that failed verification", "held until an analyst reviews it"),
            ("A low-confidence meeting answer", "head_of_trading or analyst"),
            ("Creating a follow-up task", "head_of_trading or analyst")]
    for i, (a, b) in enumerate(hitl):
        y = 2.2 + i * 0.78
        box(s, 8.1, y, 0.42, 0.42, fill=TEAL, shape=MSO_SHAPE.OVAL, align=PP_ALIGN.CENTER, margin=0.0,
            paras=[P(str(i + 1), s=13, b=True, c=WHITE)])
        text(s, 8.65, y - 0.06, 4.08, 0.62, [P(a, s=14, b=True), P(b, s=12, c=GREY)])
    chips = ["JWT; roles re-read from the user store", "Row-level filter in metric tools, deny by default",
             "Refusals and approvals written to the audit log", "Retrieved text is data: planted injection ignored (tested)"]
    cw = (12.13 - 3 * 0.25) / 4
    for i, c in enumerate(chips):
        box(s, 0.6 + i * (cw + 0.25), 5.75, cw, 1.0, fill=TINT, margin=0.15, paras=[P(c, s=13)])


def slide6(prs):
    r = REPORT
    s = frame(prs, 6, "Evaluation & observability",
              f"Offline eval: zero hallucinated numbers across {r['numbers_checked']} checked figures",
              f"The eval runs a golden set of {r['questions']} questions with exact expected numbers. The expected values are "
              "computed straight from the raw seed rows, independently of the metric code. The set covers the three planted "
              "stories, three questions the data can't answer, two outside the user's permissions, and out-of-scope ones. "
              f"The headline: a hallucinated-number rate of zero across {r['numbers_checked']} figures, numeric exactness one, "
              "citation accuracy one, and every can't-answer or not-allowed question handled correctly. Retrieval finds the "
              f"right passage in the top four every time, with an MRR of {r['retrieval_mrr']}. There are {N_TESTS} pytest "
              "tests, all passing offline. Two honest caveats. First, this is synthetic data and offline mode, so rules and "
              "templates rather than a model; live Azure scores aren't measured yet, and that's a pilot gate. Second, the "
              f"latency numbers are offline: an average of {r['latency_ms_avg']} milliseconds, and the "
              f"{r['latency_ms_max']} millisecond maximum is the first query warming the vector index. At the bottom is "
              "a real trace: each agent step logs a JSON event with duration, tool calls and the verifier verdict, served at "
              "GET trace.")
    big = [(f"{r['hallucinated_number_rate']:.1f}", "hallucinated-number rate", f"{r['numbers_checked']} figures checked"),
           (f"{r['numeric_exactness']:.1f}", "numeric exactness", "expected values hit exactly"),
           (f"{r['citation_accuracy']:.1f}", "citation accuracy", "right source endpoints cited"),
           (f"{r['correct_idk_rate']:.1f}", "correct “I don't know”", "unanswerable, denied, off-topic")]
    cw, ch = 2.85, 1.45
    for i, (n, lab, sub) in enumerate(big):
        x, y = 0.6 + (i % 2) * (cw + 0.25), 1.8 + (i // 2) * (ch + 0.25)
        box(s, x, y, cw, ch, fill=WHITE if i else NAVY, line=None if i == 0 else LINE, anchor=MSO_ANCHOR.TOP,
            margin=0.18, paras=[P(n, s=36, b=True, c="7FD3C8" if i == 0 else TEAL),
                                P(lab, s=14, b=True, c=WHITE if i == 0 else NAVY), P(sub, s=11, c="B8C2CA" if i == 0 else GREY)])
    rows = [["Metric (eval/report.json)", "Result"],
            ["Route accuracy", f"{r['route_accuracy']:.1f}"],
            ["Driver accuracy (planted stories)", f"{r['driver_accuracy']:.1f}"],
            ["Retrieval hit@4 / MRR", f"{r['retrieval_hit_at_4']:.1f} / {r['retrieval_mrr']}"],
            ["Latency avg / max (offline)", f"{r['latency_ms_avg']} / {r['latency_ms_max']} ms"],
            ["pytest", f"{N_TESTS} passing"],
            ["Golden set", f"{r['questions']} questions + 10 RAG"]]
    table(s, 6.75, 1.8, 5.98, rows, [3.4, 2.58], row_h=0.45, size=13)
    text(s, 0.6, 5.2, 12.1, 0.3, [P([("Trace example  ", {"b": True, "c": TEAL}),
                                     ("“why did Denim drop in France last week?” · 41.1 ms end to end · GET /trace/{trace_id}", {"c": GREY})], s=12)])
    trace = [("router", "0.09"), ("metrics", "0.12"), ("drivers", "0.62"), ("knowledge", "1.81"), ("writer", "0.17"),
             ("verifier", "0.23")]
    tw, tg = (12.13 - 5 * 0.2) / 6, 0.2
    for i, (a, ms) in enumerate(trace):
        x = 0.6 + i * (tw + tg)
        box(s, x, 5.55, tw, 0.62, fill=TEAL if a == "verifier" else WHITE, line=None if a == "verifier" else LINE,
            align=PP_ALIGN.CENTER, margin=0.05, paras=[
                P([(a + "  ", {"b": True}), (ms + " ms" + (" · pass" if a == "verifier" else ""), {})], s=12, c=WHITE if a == "verifier" else NAVY)])
    text(s, 0.6, 6.3, 12.1, 0.55, [P("Synthetic golden set on seeded data, offline mode (rules + templates, no LLM calls). "
                                     "Live Azure scores: [not yet measured].", s=12, c=GREY, i=True)])


def slide7(prs):
    s = frame(prs, 7, "Production path & next steps",
              "Same code on Azure, proven first in a one-market-group pilot",
              "The production path is mostly configuration, because every dependency sits behind an interface. Containers "
              "go to Azure Container Apps; Azure OpenAI provides chat and embeddings in a UK or EU region for data "
              "residency; Azure AI Search replaces Chroma with hybrid search; Cosmos DB replaces SQLite for both the "
              "repository and the checkpoints; secrets move to Key Vault and traces to Application Insights. Power Automate "
              "already has a documented flow that posts the brief as an Adaptive Card in Teams. Beyond that, a Teams bot "
              "through the Microsoft 365 Agents SDK for chat, and for live meetings a .NET media bot with Azure AI Speech "
              "feeding the same meeting listener. I'd pilot with one market group and measure two things against today's "
              "baseline: hours saved per manager per week, and time-to-answer for trade-meeting questions. The gate to scale "
              "is the live eval holding a zero hallucinated-number rate. The trade-offs are deliberate: rules-first routing "
              "is cheap and predictable but less flexible; placeholder writing reads a little stiffer but can't invent "
              "numbers; holding failed briefs is safe but sometimes means a brief waits for an analyst.")
    tiles = [("Container Apps", "API + UI from the Dockerfile"), ("Azure OpenAI", "chat + embeddings, UK/EU region"),
             ("Azure AI Search", "hybrid RAG index"), ("Cosmos DB", "repository + checkpoints"),
             ("Key Vault", "secrets"), ("App Insights", "agent-step traces"),
             ("Power Automate", "Mon 06:00 → Teams card"), ("Teams bot", "Microsoft 365 Agents SDK"),
             ("Meeting agent", ".NET media bot + AI Speech")]
    tw, th, g = (7.3 - 2 * 0.2) / 3, 1.0, 0.2
    for i, (a, b) in enumerate(tiles):
        x, y = 0.6 + (i % 3) * (tw + g), 1.8 + (i // 3) * (th + g)
        box(s, x, y, tw, th, fill=WHITE, line=LINE, margin=0.15, paras=[P(a, s=14, b=True, sa=2), P(b, s=11, c=GREY)])
    box(s, 8.25, 1.8, 4.48, 1.65, fill=NAVY, anchor=MSO_ANCHOR.MIDDLE, margin=0.22, paras=[
        P("Pilot: one market group [__]", s=15, b=True, c=WHITE, sa=6),
        P("Measure vs today: hours saved per manager per week [__]; time-to-answer [__] vs ~48 hrs", s=12, c="D7DEE4", sa=6),
        P("Gate: live hallucinated-number rate = 0", s=12, b=True, c="7FD3C8")])
    text(s, 8.25, 3.75, 4.48, 0.3, "Next steps", size=12, color=TEAL, bold=True)
    for i, t1 in enumerate(["Fill .env, run check_env + live eval", "Cosmos repository + checkpointer",
                            "Teams bot + Power Automate card flow"]):
        y = 4.1 + i * 0.38
        text(s, 8.25, y, 4.48, 0.34, [P([(f"{i + 1}  ", {"b": True, "c": TEAL}), (t1, {})], s=13)])
    text(s, 0.6, 5.42, 6, 0.28, "Trade-offs", size=12, color=TEAL, bold=True)
    trade = [("Rules-first router", "cheap, predictable; LLM only when unsure"),
             ("Placeholder writing", "can't invent numbers; prose a little stiffer"),
             ("Hold on verify fail", "safe; some briefs wait for an analyst"),
             ("SQLite now, Cosmos later", "simple demo; needs a Cosmos checkpointer")]
    cw = (12.13 - 3 * 0.25) / 4
    for i, (a, b) in enumerate(trade):
        box(s, 0.6 + i * (cw + 0.25), 5.75, cw, 1.0, fill=TINT, margin=0.15, paras=[P(a, s=13, b=True, sa=2), P(b, s=12, c=GREY)])


def slide8(prs):
    s = frame(prs, 8, "Azure service mapping",
              "Every component maps to a managed Azure service; most switch over by configuration",
              "This is the component-by-component mapping from the demo to Azure. Read it left to right: what the "
              "component is, what runs offline today, what replaces it on Azure, and how ready that switch is. The top "
              "five are configuration only, because the code already has the live implementation behind the same "
              "interface: Azure OpenAI for chat and for text-embedding-3-small, Azure AI Search for hybrid retrieval, "
              "which the app indexes itself on startup, Container Apps plus Container Registry from the existing "
              "Dockerfile, and Key Vault for the secrets that sit in the env file today. Logs are nearly free: the agent "
              "trace events already go to stdout, which Container Apps ships to Log Analytics. The bottom rows are the "
              "honest gaps. State runs on SQLite; for a pilot that can sit on an Azure Files share with a single "
              "replica, but production needs a Cosmos DB repository and checkpointer, which the interface allows but "
              "isn't written. Sign-in is a demo login today and must move to Entra ID before anything is exposed. The "
              "Power Automate flow is documented, and the Teams bot and live meeting audio are still to build. Everything "
              "goes in one UK or EU region for data residency.")
    READY, BUILD, PART = ("Config ready", {"b": True, "c": TEAL}), ("To build", {"b": True, "c": NAVY}), \
        ("Partly ready", {"b": True, "c": GREY})
    rows = [["Component", "Demo (offline)", "Azure (live)", "Status"],
            ["Chat model", "Rules + templates", "Azure OpenAI chat deployment", [READY]],
            ["Embeddings", "Hash embedder", "Azure OpenAI text-embedding-3-small", [READY]],
            ["Knowledge search", "Chroma", "Azure AI Search (hybrid)", [READY]],
            ["API + UI hosting", "Local / Docker", "Container Apps + Container Registry", [READY]],
            ["Secrets", ".env", "Key Vault", [READY]],
            ["Logs + traces", "stdout + traces table", "Log Analytics + App Insights", [PART]],
            ["State + checkpoints", "SQLite", "Azure Files (pilot) → Cosmos DB", [BUILD]],
            ["Sign-in", "Demo JWT login", "Entra ID", [BUILD]],
            ["Monday delivery", "Streamlit brief page", "Power Automate → Teams cards", [PART]],
            ["Chat + meetings", "Streamlit", "Teams bot (Agents SDK) + AI Speech", [BUILD]]]
    table(s, 0.6, 1.8, 12.13, rows, [2.55, 2.8, 4.73, 2.05], row_h=0.43, size=13)
    text(s, 0.6, 6.6, 12.1, 0.32, [P("One UK/EU region for data residency · Partly ready = documented or emitted, not yet wired end to end",
                                     s=11, c=GREY, i=True)])


def slide9(prs):
    s = frame(prs, 9, "Path to production & scale",
              "Production in three gated stages: prove quality, pilot safely, then scale out",
              "Getting to production is three stages, and each one has a gate. Stage one needs no hosting at all: "
              "create Azure OpenAI and AI Search, point the env file at them, run check_env, then run the same golden "
              "eval in live mode. The gate is the hallucinated-number rate staying at zero with a real model. Stage two "
              "is an internal pilot: one image deployed as two Container Apps, the API internal-only, the UI behind "
              "Entra ID sign-in, a single replica because state is still SQLite on Azure Files. One market group, and we "
              "measure hours saved and time-to-answer against today's baseline. Stage three is scale to all eighty "
              "managers and thirty-plus markets. That needs the Cosmos DB repository and checkpointer, so the API "
              "becomes stateless and can autoscale; Entra token validation and managed identity instead of keys; API "
              "Management so Power Automate can reach the API; then the Teams bot and live meeting audio. The scale "
              "levers at the bottom are where I'd expect pressure: running briefs as a queue rather than one batch, "
              "caching metric reads so we don't load the warehouse, and keeping routing rules-first so model cost "
              "doesn't grow with every question. And one blocker before anything is public: the demo login.")
    stages = [("1", "Quality gate", "no hosting needed",
               ["Azure OpenAI + AI Search", "check_env, then live eval"], "Gate: live hallucinated-number rate = 0"),
              ("2", "Internal pilot", "one market group [__]",
               ["Container Apps, API internal", "UI behind Entra ID sign-in", "1 replica, SQLite on Azure Files"],
               "Gate: hours saved [__], time-to-answer [__]"),
              ("3", "Scale out", "80 managers, 30+ markets",
               ["Cosmos DB repository + checkpointer", "Managed identity, Entra tokens",
                "API Management for Power Automate", "Teams bot + meeting audio"], "Gate: SLOs + cost per brief [__]")]
    cw, gap = (12.13 - 2 * 0.4) / 3, 0.4
    for i, (num, name, sub, items, gate) in enumerate(stages):
        x = 0.6 + i * (cw + gap)
        paras = [P([(num + "  ", {"c": TEAL}), (name, {})], s=18, b=True, sa=0), P(sub, s=12, c=GREY, sa=8)]
        paras += [P([("•  ", {"c": TEAL, "b": True}), (it, {})], s=14, sa=4) for it in items]
        box(s, x, 1.8, cw, 2.35, fill=WHITE, line=LINE, anchor=MSO_ANCHOR.TOP, margin=0.2, paras=paras)
        box(s, x, 4.25, cw, 0.55, fill=NAVY if i < 2 else TEAL, margin=0.2, paras=[P(gate, s=12, b=True, c=WHITE)])
        if i < 2:
            arrow(s, x + cw, 2.95, x + cw + gap, 2.95, color=NAVY, width=2)
    text(s, 0.6, 5.1, 6, 0.28, "Scale levers", size=12, color=TEAL, bold=True)
    levers = ["Stateless API autoscales once state is in Cosmos DB",
              "Briefs fan out per manager via a queue, not one batch",
              "Cache metric reads to protect the warehouse",
              "Rules-first routing keeps model cost flat as usage grows"]
    lw = (12.13 - 3 * 0.25) / 4
    for i, lv in enumerate(levers):
        box(s, 0.6 + i * (lw + 0.25), 5.42, lw, 0.85, fill=TINT, margin=0.15, paras=[P(lv, s=13)])
    text(s, 0.6, 6.47, 12.1, 0.35, [P([("Blocker before anything is public: ", {"b": True, "c": "B3261E"}),
                                      ("the demo login issues a token for any user id; replace it with Entra ID.", {"c": GREY})], s=12)])


def main():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    for fn in (slide1, slide2, slide3, slide4, slide5, slide6, slide7, slide8, slide9):
        fn(prs)
    prs.core_properties.title = "AI Trading Assistant"
    OUT.parent.mkdir(exist_ok=True)
    prs.save(OUT)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
