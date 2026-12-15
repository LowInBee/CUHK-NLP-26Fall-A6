"""Build an editable A2 (42 cm x 59.4 cm) CUHK-SZ NLP Course Poster PPTX.

Uses the official CUHK-SZ Poster_LLM.pptx template package as base, preserving
its exact slide dimensions, theme, masters, and CUHK-SZ branding while populating
concise, visually balanced content and verified high-DPI charts.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
import zipfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTER_DIR = Path(__file__).resolve().parent
TEMPLATE_PPTX = POSTER_DIR / "template" / "Poster_LLM.pptx"
ASSETS_DIR = POSTER_DIR / "assets"
METRICS_PATH = ROOT / "artifacts" / "repro" / "main-hmmt2026-v2-20261214-verified" / "metrics.json"
OUT_PPTX = POSTER_DIR / "A6_Poster_TestTimeScaling.pptx"

EMU_PER_CM = 360_000
EMU_PER_PT = 12_700

# Palette (matching CUHK-SZ Poster_LLM template + cohesive accents)
PURPLE = "7030A0"
PURPLE_DARK = "4A1D6E"
PURPLE_SOFT = "FAF5FF"
PURPLE_MID = "F3EBF9"
PURPLE_BORDER = "C4A5DE"

GOLD = "E6A40F"
GOLD_HDR_BG = "F3E8AA"
GOLD_HDR_TXT = "D46A08"
GOLD_SOFT = "FFFBEB"
GOLD_HIGHLIGHT = "FEF3C7"

BLUE = "2563EB"
BLUE_SOFT = "EFF6FF"
TEAL = "0F766E"
TEAL_SOFT = "F0FDFA"
GREEN = "15803D"
GREEN_SOFT = "ECFDF5"
RED = "B91C1C"
RED_SOFT = "FEF2F2"

SLATE_DARK = "1E293B"
SLATE = "334155"
MUTED = "475569"
GRAY_BG = "F8FAFC"
GRAY_BORDER = "CBD5E1"
GRAY_FOOTER = "7F7F7F"
GRAY_RULE = "BFBFBF"
WHITE = "FFFFFF"


def cm(val: float) -> int:
    return int(round(val * EMU_PER_CM))


def pt(val: float) -> int:
    return int(round(val * 100))


def ln_pt(val: float) -> int:
    return int(round(val * EMU_PER_PT))


class SlideBuilder:
    def __init__(self) -> None:
        self._id = 100
        self.shapes: list[str] = []

    def next_id(self) -> int:
        self._id += 1
        return self._id

    def _run_xml(
        self,
        text: str,
        size_pt: float,
        color: str = SLATE_DARK,
        bold: bool = False,
        italic: bool = False,
        font: str = "Segoe UI",
    ) -> str:
        attrs = [f'lang="en-US"', f'sz="{pt(size_pt)}"', 'dirty="0"']
        if bold:
            attrs.append('b="1"')
        if italic:
            attrs.append('i="1"')
        return (
            f'<a:r><a:rPr {" ".join(attrs)}>'
            f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:latin typeface="{font}"/>'
            f'<a:ea typeface="{font}"/>'
            f'<a:cs typeface="{font}"/>'
            f'</a:rPr><a:t>{escape(text)}</a:t></a:r>'
        )

    def _para_xml(
        self,
        runs: list[tuple],
        align: str = "l",
        space_before_pt: float = 0.0,
        space_after_pt: float = 0.0,
        line_pct: int = 115,
    ) -> str:
        ppr_parts = [f'<a:lnSpc><a:spcPct val="{line_pct * 1000}"/></a:lnSpc>']
        if space_before_pt > 0:
            ppr_parts.append(f'<a:spcBef><a:spcPts val="{pt(space_before_pt)}"/></a:spcBef>')
        if space_after_pt > 0:
            ppr_parts.append(f'<a:spcAft><a:spcPts val="{pt(space_after_pt)}"/></a:spcAft>')
        ppr_parts.append("<a:buNone/>")
        r_xml = "".join(self._run_xml(*r) for r in runs)
        return f'<a:p><a:pPr algn="{align}">{"".join(ppr_parts)}</a:pPr>{r_xml}</a:p>'

    def add_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str | None = WHITE,
        border: str | None = None,
        border_pt: float = 1.25,
        rounded: bool = False,
        round_adj: int = 6000,
        paragraphs: list[str] | None = None,
        anchor: str = "t",
        pad_lr_cm: float = 0.25,
        pad_tb_cm: float = 0.14,
        name: str = "Box",
    ) -> None:
        sid = self.next_id()
        if rounded:
            geom = f'<a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" fmla="val {round_adj}"/></a:avLst></a:prstGeom>'
        else:
            geom = '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'

        fill_xml = (
            f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>'
            if fill is not None
            else "<a:noFill/>"
        )
        ln_xml = (
            f'<a:ln w="{ln_pt(border_pt)}"><a:solidFill><a:srgbClr val="{border}"/></a:solidFill></a:ln>'
            if border is not None
            else "<a:ln><a:noFill/></a:ln>"
        )

        body_paras = "".join(paragraphs) if paragraphs else '<a:p><a:endParaRPr lang="en-US" sz="1200"/></a:p>'
        l_ins = cm(pad_lr_cm)
        t_ins = cm(pad_tb_cm)
        self.shapes.append(
            f'<p:sp>'
            f'<p:nvSpPr><p:cNvPr id="{sid}" name="{escape(name)}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr>'
            f'<a:xfrm><a:off x="{cm(x)}" y="{cm(y)}"/><a:ext cx="{cm(w)}" cy="{cm(h)}"/></a:xfrm>'
            f'{geom}{fill_xml}{ln_xml}'
            f'</p:spPr>'
            f'<p:txBody>'
            f'<a:bodyPr wrap="square" lIns="{l_ins}" tIns="{t_ins}" rIns="{l_ins}" bIns="{t_ins}" anchor="{anchor}"><a:noAutofit/></a:bodyPr>'
            f'<a:lstStyle/>{body_paras}'
            f'</p:txBody>'
            f'</p:sp>'
        )

    def add_textbox(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        paragraphs: list[str],
        anchor: str = "t",
        pad_lr_cm: float = 0.08,
        pad_tb_cm: float = 0.04,
        name: str = "TextBox",
    ) -> None:
        self.add_rect(
            x, y, w, h, fill=None, border=None, paragraphs=paragraphs,
            anchor=anchor, pad_lr_cm=pad_lr_cm, pad_tb_cm=pad_tb_cm, name=name
        )

    def add_section_header(self, x: float, y: float, w: float, h: float, title: str) -> None:
        p = self._para_xml([(title, 18.0, GOLD_HDR_TXT, True, False, "Segoe UI")], align="ctr", line_pct=105)
        self.add_rect(
            x, y, w, h,
            fill=GOLD_HDR_BG,
            border=None,
            paragraphs=[p],
            anchor="ctr",
            pad_lr_cm=0.25,
            pad_tb_cm=0.05,
            name=f"Header: {title}",
        )

    def add_section_box(self, x: float, y: float, w: float, h: float, name: str) -> None:
        self.add_rect(
            x, y, w, h,
            fill=WHITE,
            border=GOLD,
            border_pt=1.75,
            paragraphs=None,
            name=name,
        )

    def add_accent_card(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        accent_color: str,
        bg_color: str,
        title: str,
        runs_body: list[tuple],
        title_pt: float = 13.5,
        line_pct: int = 114,
    ) -> None:
        # Background card
        self.add_rect(
            x, y, w, h, fill=bg_color, border=GRAY_BORDER, border_pt=0.75,
            rounded=False, name=f"Card: {title}"
        )
        # Left colored accent stripe
        self.add_rect(
            x, y, 0.22, h, fill=accent_color, border=None, name="AccentStripe"
        )
        p1 = self._para_xml(
            [(title, title_pt, accent_color, True, False, "Segoe UI")],
            align="l", space_after_pt=2.5, line_pct=108
        )
        p2 = self._para_xml(runs_body, align="l", line_pct=line_pct)
        self.add_textbox(
            x + 0.38, y + 0.12, w - 0.56, h - 0.22,
            paragraphs=[p1, p2], anchor="ctr", pad_lr_cm=0.04, pad_tb_cm=0.02,
            name=f"CardText: {title}"
        )

    def add_kpi_pill(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        accent: str,
        bg: str,
        big_num: str,
        caption: str,
    ) -> None:
        self.add_rect(
            x, y, w, h, fill=bg, border=accent, border_pt=1.1,
            rounded=True, round_adj=12000, name=f"KPI: {big_num}"
        )
        p1 = self._para_xml([(big_num, 18.0, accent, True, False, "Segoe UI")], align="ctr", line_pct=100)
        p2 = self._para_xml([(caption, 10.6, SLATE_DARK, False, False, "Segoe UI")], align="ctr", space_before_pt=1.5, line_pct=105)
        self.add_textbox(
            x + 0.12, y + 0.06, w - 0.24, h - 0.12,
            paragraphs=[p1, p2], anchor="ctr", pad_lr_cm=0.04, pad_tb_cm=0.02,
            name=f"KPIText: {big_num}"
        )

    def add_picture(self, x: float, y: float, w: float, h: float, r_id: str, name: str) -> None:
        sid = self.next_id()
        self.shapes.append(
            f'<p:pic>'
            f'<p:nvPicPr>'
            f'<p:cNvPr id="{sid}" name="{escape(name)}"/>'
            f'<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr>'
            f'<p:nvPr/>'
            f'</p:nvPicPr>'
            f'<p:blipFill>'
            f'<a:blip r:embed="{r_id}"/>'
            f'<a:stretch><a:fillRect/></a:stretch>'
            f'</p:blipFill>'
            f'<p:spPr>'
            f'<a:xfrm><a:off x="{cm(x)}" y="{cm(y)}"/><a:ext cx="{cm(w)}" cy="{cm(h)}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            f'</p:spPr>'
            f'</p:pic>'
        )

    def add_table(
        self,
        x: float,
        y: float,
        col_widths_cm: list[float],
        row_heights_cm: list[float],
        rows_data: list[dict],
        name: str = "MainTable",
    ) -> None:
        """Add a crisp native PowerPoint table."""
        sid = self.next_id()
        total_w = sum(col_widths_cm)
        total_h = sum(row_heights_cm)

        grid_cols = "".join(f'<a:gridCol w="{cm(cw)}"/>' for cw in col_widths_cm)
        tr_list = []
        for r_idx, row in enumerate(rows_data):
            rh = cm(row_heights_cm[r_idx])
            bg = row["bg"]
            is_hdr = row.get("header", False)
            border_b = row.get("border_b", "D8DEE9")
            border_b_w = ln_pt(row.get("border_b_pt", 0.75))
            tcs = []
            for c_idx, cell in enumerate(row["cells"]):
                txt, color, bold, align = cell
                sz = 11.4 if is_hdr else 11.2
                p = self._para_xml(
                    [(txt, sz, color, bold, False, "Segoe UI")],
                    align=align, line_pct=105
                )
                l_pad = cm(0.14 if align == "l" else 0.06)
                t_pad = cm(0.05)
                ln_t = (
                    f'<a:lnT w="{ln_pt(1.25)}"><a:solidFill><a:srgbClr val="{PURPLE}"/></a:solidFill></a:lnT>'
                    if is_hdr
                    else '<a:lnT w="0"><a:noFill/></a:lnT>'
                )
                ln_b = f'<a:lnB w="{border_b_w}"><a:solidFill><a:srgbClr val="{border_b}"/></a:solidFill></a:lnB>'
                tcs.append(
                    f'<a:tc>'
                    f'<a:txBody><a:bodyPr/><a:lstStyle/>{p}</a:txBody>'
                    f'<a:tcPr marL="{l_pad}" marR="{l_pad}" marT="{t_pad}" marB="{t_pad}" anchor="ctr">'
                    f'<a:lnL w="0"><a:noFill/></a:lnL>'
                    f'<a:lnR w="0"><a:noFill/></a:lnR>'
                    f'{ln_t}{ln_b}'
                    f'<a:solidFill><a:srgbClr val="{bg}"/></a:solidFill>'
                    f'</a:tcPr>'
                    f'</a:tc>'
                )
            tr_list.append(f'<a:tr h="{rh}">{"".join(tcs)}</a:tr>')

        self.shapes.append(
            f'<p:graphicFrame>'
            f'<p:nvGraphicFramePr>'
            f'<p:cNvPr id="{sid}" name="{escape(name)}"/>'
            f'<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr>'
            f'<p:nvPr/>'
            f'</p:nvGraphicFramePr>'
            f'<p:xfrm><a:off x="{cm(x)}" y="{cm(y)}"/><a:ext cx="{cm(total_w)}" cy="{cm(total_h)}"/></p:xfrm>'
            f'<a:graphic>'
            f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
            f'<a:tbl>'
            f'<a:tblPr firstRow="1" bandRow="0"/>'
            f'<a:tblGrid>{grid_cols}</a:tblGrid>'
            f'{"".join(tr_list)}'
            f'</a:tbl>'
            f'</a:graphicData>'
            f'</a:graphic>'
            f'</p:graphicFrame>'
        )

    def build_slide_xml(self) -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            '<p:cSld>'
            '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
            '<p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            + "".join(self.shapes)
            + "</p:spTree></p:cSld>"
            "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
            "</p:sld>"
        )


def build_poster() -> Path:
    with open(METRICS_PATH, "r", encoding="utf-8") as f:
        metrics = json.load(f)
    methods = metrics["methods"]

    sb = SlideBuilder()

    # Media map (rId -> filename in poster/assets/)
    media_files = {
        "rId4": ("cuhksz_logo.png", "image1.png"),
        "rId5": ("fig1_regimes.png", "image2.png"),
        "rId6": ("fig2_pipeline.png", "image3.png"),
        "rId7": ("fig3_frontier.png", "image4.png"),
        "rId8": ("fig4_passk_efficiency.png", "image5.png"),
        "rId9": ("github_qr.png", "image6.png"),
    }

    # =========================================================================
    # HEADER (y = 0.00 to 7.47 cm)
    # =========================================================================
    # Official CUHK-SZ Logo (exact aspect 4.4619: w=8.20 -> h=1.84)
    sb.add_picture(0.70, 0.04, 8.20, 1.84, "rId4", "CUHK-SZ Logo")

    # Top-right royal purple course banner (template style)
    p_course = sb._para_xml(
        [("CSC5051 / CSC6052 / MDS5110   Natural Language Processing", 19.5, WHITE, True, True, "Segoe UI")],
        align="ctr", line_pct=100
    )
    sb.add_rect(9.60, 0.34, 32.40, 1.08, fill=PURPLE, border=None, paragraphs=[p_course], anchor="ctr", name="CourseBanner")

    # Title
    p_t1 = sb._para_xml(
        [("Test-Time Scaling on the Quality–Latency–Cost Frontier:", 25.5, "1E1B4B", True, False, "Segoe UI")],
        align="ctr", line_pct=106
    )
    p_t2 = sb._para_xml(
        [("Thinking Effort vs. Independent Verification in Competition Math", 23.0, PURPLE, True, False, "Segoe UI")],
        align="ctr", space_before_pt=2.0, line_pct=106
    )
    sb.add_textbox(1.00, 1.95, 40.00, 2.25, [p_t1, p_t2], anchor="ctr", name="Title")

    # Author / Student ID / Affiliation / Email
    p_a1 = sb._para_xml([
        ("Author: ", 15.0, SLATE_DARK, True),
        ("Yunshan Tan     |     ", 15.0, SLATE_DARK, False),
        ("Student ID: ", 15.0, SLATE_DARK, True),
        ("226040575     |     ", 15.0, SLATE_DARK, False),
        ("Email: ", 15.0, SLATE_DARK, True),
        ("226040575@link.cuhk.edu.cn", 15.0, PURPLE_DARK, False),
    ], align="ctr", line_pct=112)
    p_a2 = sb._para_xml([
        ("School of Data Science / Artificial Intelligence and Robotics, The Chinese University of Hong Kong, Shenzhen   ·   ", 13.5, MUTED, False),
        ("Track A6: Test-Time Scaling", 13.5, PURPLE_DARK, True),
    ], align="ctr", space_before_pt=2.5, line_pct=112)
    sb.add_textbox(1.00, 4.22, 40.00, 1.32, [p_a1, p_a2], anchor="ctr", name="Authors")

    # 4 Executive KPI Pills (y = 5.68 to 7.08 cm)
    kpi_y, kpi_h, kpi_w, kpi_gap = 5.68, 1.40, 9.85, 0.466
    sb.add_kpi_pill(0.60, kpi_y, kpi_w, kpi_h, PURPLE, PURPLE_SOFT,
                    "+75.0 pp Accuracy", "low thinking jumps 15% → 90% on HMMT26")
    sb.add_kpi_pill(0.60 + (kpi_w + kpi_gap), kpi_y, kpi_w, kpi_h, GOLD_HDR_TXT, GOLD_SOFT,
                    "−46.8% Cost / Correct", "$0.0856 → $0.0455 best efficiency (low__none)")
    sb.add_kpi_pill(0.60 + 2 * (kpi_w + kpi_gap), kpi_y, kpi_w, kpi_h, BLUE, BLUE_SOFT,
                    "95.0% Peak Accuracy", "high effort reaches 95% (P50 latency 89.6s)")
    sb.add_kpi_pill(0.60 + 3 * (kpi_w + kpi_gap), kpi_y, kpi_w, kpi_h, TEAL, TEAL_SOFT,
                    "CNY 55.72 ($8.31) Total", "6 runs · 1,663 API calls · 1-cmd offline replay")

    # Template Two-Tone Divider Rule (y = 7.30 cm)
    sb.add_rect(0.00, 7.30, 35.19, 0.17, fill=GRAY_RULE, border=None, name="DividerLeft")
    sb.add_rect(35.19, 7.30, 6.81, 0.17, fill=PURPLE, border=None, name="DividerRight")

    # =========================================================================
    # LEFT COLUMN (x = 0.60 cm, w = 20.16 cm)
    # =========================================================================
    LX, LW = 0.60, 20.16

    # --- L1: Research Question & Motivation (7.75 .. 23.35) ---
    sb.add_section_header(LX, 7.75, LW, 1.32, "1. Research Question & Motivation")
    sb.add_section_box(LX, 9.22, LW, 14.13, "Box_L1")

    l1_paras = [
        sb._para_xml([
            ("• Core Question: ", 13.0, PURPLE_DARK, True),
            ("Under a fixed CNY 100 API budget, should we spend tokens on ", 13.0, SLATE_DARK, False),
            ("deeper internal reasoning", 13.0, SLATE_DARK, True),
            (" (thinking effort) or on ", 13.0, SLATE_DARK, False),
            ("prompt-based verification", 13.0, SLATE_DARK, True),
            (" over multiple candidates?", 13.0, SLATE_DARK, False),
        ], space_after_pt=3.5, line_pct=113),
        sb._para_xml([
            ("• Benchmark Saturation Trap: ", 13.0, GOLD_HDR_TXT, True),
            ("Thinking-enabled ", 13.0, SLATE_DARK, False),
            ("deepseek-flash", 12.4, PURPLE_DARK, True, False, "Consolas"),
            (" saturates MATH-500 L4–5 & AIMO 3 Ref (", 13.0, SLATE_DARK, False),
            ("96.7%–100%", 13.0, SLATE_DARK, True),
            (", ≤1.1% diverse pools). Even with thinking disabled, MATH-500 L5 hits ", 13.0, SLATE_DARK, False),
            ("98.3% pass@1", 13.0, SLATE_DARK, True),
            (" (0% diversity)—making verifier evaluation vacuous.", 13.0, SLATE_DARK, False),
        ], space_after_pt=3.5, line_pct=113),
        sb._para_xml([
            ("• Fresh 2026 Escape: ", 13.0, BLUE, True),
            ("We pre-screen (6 disjoint Qs) and freeze a hard 10-problem split from ", 13.0, SLATE_DARK, False),
            ("MathArena HMMT Feb 2026", 13.0, SLATE_DARK, True),
            (" (13.3% pass@1, 90% diversity at none) to map both axes.", 13.0, SLATE_DARK, False),
        ], space_after_pt=1.0, line_pct=113),
    ]
    sb.add_textbox(LX + 0.35, 9.38, LW - 0.70, 5.45, l1_paras, anchor="t", name="L1_Bullets")

    # Fig 1 (exact aspect 2.5305: w=18.80 -> h=7.43)
    sb.add_picture(LX + 0.68, 15.05, 18.80, 7.43, "rId5", "Fig1_Regimes")
    sb.add_textbox(
        LX + 0.35, 22.58, LW - 0.70, 0.62,
        [sb._para_xml([
            ("Fig 1. ", 10.8, PURPLE_DARK, True, True),
            ("Accuracy vs. pool diversity across regimes: fresh 2026 problems escape benchmark saturation.", 10.8, MUTED, False, True),
        ], align="ctr", line_pct=106)],
        anchor="ctr", name="Fig1_Caption"
    )

    # --- L2: Evaluation Protocol (23.80 .. 41.35) ---
    sb.add_section_header(LX, 23.80, LW, 1.32, "2. Evaluation Protocol (Protocol v2)")
    sb.add_section_box(LX, 25.27, LW, 16.08, "Box_L2")

    # Fig 2 (exact aspect 2.3978: w=18.50 -> h=7.72)
    sb.add_picture(LX + 0.83, 25.44, 18.50, 7.72, "rId6", "Fig2_Pipeline")
    sb.add_textbox(
        LX + 0.35, 33.20, LW - 0.70, 0.50,
        [sb._para_xml([
            ("Fig 2. ", 10.8, PURPLE_DARK, True, True),
            ("Protocol v2: shared k=3 solver pool per (q, e, r) scored independently by three isolated selectors.", 10.8, MUTED, False, True),
        ], align="ctr", line_pct=106)],
        anchor="ctr", name="Fig2_Caption"
    )

    # 3 Compact Protocol Pillar Cards (y = 33.86 .. 41.10)
    sb.add_accent_card(
        LX + 0.38, 33.86, LW - 0.76, 2.24, BLUE, BLUE_SOFT,
        "Paired 3 × 3 Experimental Matrix (180 Trials, k = 3)",
        [
            ("3 solver efforts (", 12.2, SLATE_DARK, False),
            ("none / low / high", 12.2, BLUE, True),
            (") × 3 selectors (", 12.2, SLATE_DARK, False),
            ("vote / outcome / step", 12.2, BLUE, True),
            (") × 2 reps. Shared pools cut solver spend by ", 12.2, SLATE_DARK, False),
            ("66.7%", 12.2, SLATE_DARK, True),
            (" and remove cross-verifier noise.", 12.2, SLATE_DARK, False),
        ],
        title_pt=13.0, line_pct=112
    )
    sb.add_accent_card(
        LX + 0.38, 36.28, LW - 0.76, 2.24, PURPLE, PURPLE_SOFT,
        "Strict Isolation & Zero-Leakage Failure Accounting",
        [
            ("Verifiers score each candidate in a separate serial call—never seeing gold labels or sibling candidates. Truncations (", 12.2, SLATE_DARK, False),
            ("finish_reason=length", 11.5, PURPLE_DARK, True, False, "Consolas"),
            (") or invalid JSON strictly count as ", 12.2, SLATE_DARK, False),
            ("a = 0", 12.2, RED, True),
            (".", 12.2, SLATE_DARK, False),
        ],
        title_pt=13.0, line_pct=112
    )
    sb.add_accent_card(
        LX + 0.38, 38.70, LW - 0.76, 2.34, GREEN, GREEN_SOFT,
        "Budget Circuit Breakers & Full Provenance Logging",
        [
            ("Official ", 12.2, SLATE_DARK, False),
            ("deepseek-flash", 11.5, GREEN, True, False, "Consolas"),
            (" API (no ", 12.2, SLATE_DARK, False),
            ("max_tokens", 11.5, SLATE_DARK, True, False, "Consolas"),
            (" cap), peak CNY rates (2 / 0.04 / 8 per 1M; FX 0.1491), auto-pause @ CNY 80 / hard cap CNY 100, JSONL + per-call ", 12.2, SLATE_DARK, False),
            ("system_fingerprint", 11.5, SLATE_DARK, True, False, "Consolas"),
            (".", 12.2, SLATE_DARK, False),
        ],
        title_pt=13.0, line_pct=111
    )

    # --- L3: Qualitative Audit & Reproducibility (41.80 .. 58.10) ---
    sb.add_section_header(LX, 41.80, LW, 1.32, "3. Qualitative Audit & Reproducibility")
    sb.add_section_box(LX, 43.27, LW, 14.83, "Box_L3")

    # Visual Case Study Box (hmmt2026-30 win)
    sb.add_rect(LX + 0.38, 43.52, LW - 0.76, 4.55, fill=PURPLE_SOFT, border=PURPLE_BORDER, border_pt=1.0, name="CaseStudyBox")
    sb.add_textbox(
        LX + 0.56, 43.62, LW - 1.12, 1.48,
        [
            sb._para_xml([
                ("Concrete Verifier Win — ", 13.0, PURPLE_DARK, True),
                ("hmmt2026-30", 12.5, PURPLE_DARK, True, False, "Consolas"),
                (" (effort=none, rep=2, Gold = 2√435 / 3 ≈ 13.90)", 12.8, SLATE_DARK, True),
            ], line_pct=108),
            sb._para_xml([
                ("Shared Pool (k=3):   ", 12.2, MUTED, True),
                ("c₁ = 2√435 / 3 (correct)    |    c₂ = 10    |    c₃ = 20", 12.2, SLATE_DARK, False),
            ], space_before_pt=2.0, line_pct=108),
        ],
        anchor="t", name="CaseStudyHeader"
    )
    # 3 outcome mini-badges inside Case Study Box
    bw, bgap, by, bh = 6.08, 0.28, 45.22, 2.62
    bx0 = LX + 0.58
    for idx, (title, body, col, fill_c, tag, tag_col) in enumerate([
        ("Majority Vote", "All 3 answers differ;\ntie-break picks c₃ = 20", RED, RED_SOFT, "WRONG", RED),
        ("Outcome Verifier", "Calls 2√435/3 \"impossible\"\n(0.0); picks c₃ = 20 (0.5)", RED, RED_SOFT, "WRONG", RED),
        ("Step Verifier (v2)", "Flags c₃ abandoned eqs\n(0.32); picks c₁ (0.62)", GREEN, GREEN_SOFT, "CORRECT", GREEN),
    ]):
        bx = bx0 + idx * (bw + bgap)
        sb.add_rect(bx, by, bw, bh, fill=fill_c, border=col, border_pt=0.9, rounded=True, round_adj=8000, name=f"CaseBadge_{idx}")
        sb.add_textbox(
            bx + 0.12, by + 0.08, bw - 0.24, bh - 0.16,
            [
                sb._para_xml([(title, 12.0, col, True), (f"  [{tag}]", 11.2, tag_col, True)], align="ctr", line_pct=106),
                sb._para_xml([(body, 11.2, SLATE_DARK, False)], align="ctr", space_before_pt=3.0, line_pct=114),
            ],
            anchor="ctr", name=f"CaseBadgeTxt_{idx}"
        )

    # Audit findings (2 concise bullets, y = 48.28 .. 53.35)
    audit_paras = [
        sb._para_xml([
            ("• Verifier Cost Blow-Up Discovery: ", 13.0, GOLD_HDR_TXT, True),
            ("Initial probe with ", 13.0, SLATE_DARK, False),
            ("verifier_effort=low", 12.2, GOLD_HDR_TXT, True, False, "Consolas"),
            (" made verifiers re-solve olympiad problems from scratch (", 13.0, SLATE_DARK, False),
            ("22,448 out tok / 134.8s / ¥0.18", 13.0, RED, True),
            (" per single call!). Halted at ¥2.56 and switched to ", 13.0, SLATE_DARK, False),
            ("verifier_effort=none", 12.2, PURPLE_DARK, True, False, "Consolas"),
            (" (0.9–3.9s, ", 13.0, SLATE_DARK, False),
            ("359/360 = 99.7%", 13.0, GREEN, True),
            (" valid JSON).", 13.0, SLATE_DARK, False),
        ], space_after_pt=4.5, line_pct=114),
        sb._para_xml([
            ("• Transparent Grading Audit: ", 13.0, BLUE, True),
            ("Fixed Unicode ", 13.0, SLATE_DARK, False),
            ("√", 13.0, SLATE_DARK, True),
            (" / ", 13.0, SLATE_DARK, False),
            ("°", 13.0, SLATE_DARK, True),
            (" mismatches generically in ", 13.0, SLATE_DARK, False),
            ("parsing.py", 12.2, BLUE, True, False, "Consolas"),
            ("; transparently documented 1 ", 13.0, SLATE_DARK, False),
            ("math-verify 0.9.0", 12.2, SLATE_DARK, True, False, "Consolas"),
            (" limitation on an unsimplified Cardano complex radical (", 13.0, SLATE_DARK, False),
            ("hmmt2026-07", 12.2, SLATE_DARK, True, False, "Consolas"),
            (", exact to 16 digits) without hand-editing automated scores.", 13.0, SLATE_DARK, False),
        ], line_pct=114),
    ]
    sb.add_textbox(LX + 0.38, 48.28, LW - 0.76, 5.05, audit_paras, anchor="t", name="AuditBullets")

    # Bottom QR + Reproducibility Strip (y = 53.55 .. 57.75)
    sb.add_rect(LX + 0.38, 53.55, LW - 0.76, 4.22, fill=GRAY_BG, border=GRAY_BORDER, border_pt=0.9, name="ReproBox")
    sb.add_picture(LX + 0.60, 53.76, 3.80, 3.80, "rId9", "GitHubQR")
    sb.add_textbox(
        LX + 4.65, 53.70, LW - 5.20, 3.92,
        [
            sb._para_xml([("Scan for Code, Frozen Logs & 1-Command Replay", 13.6, PURPLE_DARK, True)], space_after_pt=3.0, line_pct=108),
            sb._para_xml([("Repo: ", 12.2, SLATE_DARK, True), ("github.com/LowInBee/CUHK-NLP-26Fall-A6", 12.0, BLUE, True)], space_after_pt=2.5, line_pct=110),
            sb._para_xml([("Verified: ", 12.2, SLATE_DARK, True), ("86/86 unit tests · 6 logged runs (914 trials, 1,663 calls) · CNY 55.72 ($8.31) peak", 12.0, SLATE, False)], space_after_pt=3.0, line_pct=112),
            sb._para_xml([("python -m a6_scaling.cli reproduce --run-dir artifacts/runs/main-hmmt2026-v2-20261214", 9.4, PURPLE_DARK, True, False, "Consolas")], line_pct=108),
        ],
        anchor="ctr", name="ReproText"
    )

    # =========================================================================
    # RIGHT COLUMN (x = 21.40 cm, w = 20.00 cm)
    # =========================================================================
    RX, RW = 21.40, 20.00

    # --- R1: Main Results: Quality-Cost-Latency Frontier (7.75 .. 39.20) ---
    sb.add_section_header(RX, 7.75, RW, 1.32, "4. Main Results: Quality–Cost–Latency Frontier")
    sb.add_section_box(RX, 9.22, RW, 29.98, "Box_R1")

    # Fig 3 (exact aspect 2.1577: w=19.00 -> h=8.81)
    sb.add_picture(RX + 0.50, 9.45, 19.00, 8.81, "rId7", "Fig3_Frontier")
    sb.add_textbox(
        RX + 0.40, 18.28, RW - 0.80, 0.52,
        [sb._para_xml([
            ("Fig 3. ", 11.2, PURPLE_DARK, True, True),
            ("Quality–cost and quality–latency frontiers on HMMT Feb 2026 (180 trials, 10k cluster-bootstrap 95% CIs).", 11.2, MUTED, False, True),
        ], align="ctr", line_pct=108)],
        anchor="ctr", name="Fig3_Caption"
    )

    # Native 3x3 Results Table (y = 18.96 .. 30.86, h = 11.90)
    col_ws = [3.85, 2.15, 2.95, 2.45, 2.85, 2.25, 2.50]  # sum = 19.00 cm
    row_hs = [1.18] + [1.19] * 9  # sum = 11.89 cm

    ordered_keys = [
        ("none__none", "none × vote", False),
        ("none__outcome", "none × outcome", False),
        ("none__step", "none × step", False),
        ("low__none", "low × vote", True),
        ("low__outcome", "low × outcome", False),
        ("low__step", "low × step", False),
        ("high__none", "high × vote", False),
        ("high__outcome", "high × outcome", False),
        ("high__step", "high × step", False),
    ]

    table_rows = [{
        "header": True,
        "bg": PURPLE,
        "border_b": PURPLE_DARK,
        "border_b_pt": 1.25,
        "cells": [
            ("Effort × Selector", WHITE, True, "l"),
            ("Acc (%)", WHITE, True, "ctr"),
            ("p@1 / p@3", WHITE, True, "ctr"),
            ("USD / Q", WHITE, True, "ctr"),
            ("USD / Corr", WHITE, True, "ctr"),
            ("P50 (s)", WHITE, True, "ctr"),
            ("Pareto", WHITE, True, "ctr"),
        ],
    }]

    for idx, (cid, label, is_sweet) in enumerate(ordered_keys):
        m = methods[cid]
        acc_s = f"{m['accuracy']*100:.1f}%"
        p13_s = f"{m['pass_at_k']['1']*100:.1f} / {m['pass_at_k']['3']*100:.1f}"
        usd_q = f"${m['cost_usd_per_question']:.4f}"
        usd_c = f"${m['cost_usd_per_correct']:.4f}"
        p50_s = f"{m['latency_p50_seconds']:.1f}s"
        is_pareto = m["pareto_frontier"]

        if cid == "low__none":
            bg = GOLD_HIGHLIGHT
            pareto_txt, pareto_col = "★ Best $/C", PURPLE_DARK
        elif cid == "high__none":
            bg = PURPLE_MID
            pareto_txt, pareto_col = "★ Peak Acc", PURPLE_DARK
        elif cid == "none__step":
            bg = GREEN_SOFT
            pareto_txt, pareto_col = "★ +5 pp", GREEN
        elif cid == "none__none":
            bg = WHITE
            pareto_txt, pareto_col = "★ Min Cost", SLATE
        else:
            bg = GRAY_BG if idx % 2 == 1 else WHITE
            pareto_txt, pareto_col = "—", MUTED

        is_group_end = idx in (2, 5, 8)
        bold_row = cid in ("low__none", "high__none")
        table_rows.append({
            "header": False,
            "bg": bg,
            "border_b": PURPLE_BORDER if is_group_end else "E2E8F0",
            "border_b_pt": 1.1 if is_group_end else 0.5,
            "cells": [
                (label, PURPLE_DARK if bold_row else SLATE_DARK, bold_row or cid == "none__step", "l"),
                (acc_s, PURPLE_DARK if bold_row else (GREEN if cid == "none__step" else SLATE_DARK), bold_row or cid == "none__step", "ctr"),
                (p13_s, SLATE, False, "ctr"),
                (usd_q, SLATE_DARK, bold_row, "ctr"),
                (usd_c, PURPLE_DARK if cid == "low__none" else SLATE_DARK, cid == "low__none", "ctr"),
                (p50_s, SLATE, False, "ctr"),
                (pareto_txt, pareto_col, is_pareto, "ctr"),
            ],
        })

    sb.add_table(RX + 0.50, 18.96, col_ws, row_hs, table_rows, name="MainMatrixTable")

    # Fig 4 (exact aspect 2.9041: w=19.00 -> h=6.54)
    sb.add_picture(RX + 0.50, 31.14, 19.00, 6.54, "rId8", "Fig4_PassK_Efficiency")
    sb.add_textbox(
        RX + 0.40, 37.78, RW - 0.80, 1.24,
        [sb._para_xml([
            ("Fig 4. ", 10.8, PURPLE_DARK, True, True),
            ("(a) Oracle pass@k shows +16.7 pp headroom under none effort (step recovers +5 pp); under low/high, majority vote already equals oracle pass@3. (b) low__none cuts cost per correct answer by 46.8%.", 10.8, MUTED, False, True),
        ], align="ctr", line_pct=112)],
        anchor="ctr", name="Fig4_Caption"
    )

    # --- R2: Key Takeaways & Limitations (39.65 .. 58.10) ---
    sb.add_section_header(RX, 39.65, RW, 1.32, "5. Key Takeaways & Limitations")
    sb.add_section_box(RX, 41.12, RW, 16.98, "Box_R2")

    # 3 Visual Takeaway Callout Cards (y = 41.40 .. 53.05)
    sb.add_accent_card(
        RX + 0.40, 41.40, RW - 0.80, 3.65, PURPLE, PURPLE_SOFT,
        "1. Internal Thinking Effort Dominates Prompt Verification",
        [
            ("Turning on ", 13.4, SLATE_DARK, False),
            ("low thinking", 13.4, PURPLE_DARK, True),
            (" boosts accuracy by ", 13.4, SLATE_DARK, False),
            ("+75.0 pp (15% → 90%)", 13.4, PURPLE_DARK, True),
            (" while ", 13.4, SLATE_DARK, False),
            ("halving cost per correct answer", 13.4, SLATE_DARK, True),
            (" ($0.0856 → $0.0455). Escalating to ", 13.4, SLATE_DARK, False),
            ("high", 13.4, BLUE, True),
            (" adds +5.0 pp (95.0%) at +32.4% cost and +22.1s P50 latency.", 13.4, SLATE_DARK, False),
        ],
        title_pt=14.0, line_pct=115
    )

    sb.add_accent_card(
        RX + 0.40, 45.32, RW - 0.80, 3.65, GOLD_HDR_TXT, GOLD_SOFT,
        "2. Step Verification Pays Off Only Under High Candidate Diversity",
        [
            ("Under ", 13.4, SLATE_DARK, False),
            ("none effort (90% diverse pools)", 13.4, GOLD_HDR_TXT, True),
            (", step verification reaches ", 13.4, SLATE_DARK, False),
            ("20.0%", 13.4, GREEN, True),
            (" (beating vote & outcome at 15%) and joins the Pareto frontier. Once thinking is strong (30% diversity), voting already saturates oracle pass@3, so prompt verifiers only add +3–9s latency and JSON risk (", 13.4, SLATE_DARK, False),
            ("low__step → 85%", 13.4, RED, True),
            (").", 13.4, SLATE_DARK, False),
        ],
        title_pt=14.0, line_pct=115
    )

    sb.add_accent_card(
        RX + 0.40, 49.24, RW - 0.80, 3.65, TEAL, TEAL_SOFT,
        "3. Practical Compute Allocation Rule for Reasoning APIs",
        [
            ("Spend budget on ", 13.4, SLATE_DARK, False),
            ("solver thinking tokens first", 13.4, TEAL, True),
            ("—", 13.4, SLATE_DARK, False),
            ("low thinking + majority vote", 13.4, PURPLE_DARK, True),
            (" is the cost-efficiency sweet spot. Reserve prompt-based step verifiers strictly for weak/non-thinking regimes, and avoid thinking-enabled verifiers whose re-solving cost blows up budget.", 13.4, SLATE_DARK, False),
        ],
        title_pt=14.0, line_pct=115
    )

    # Limitations & Future Work Card (y = 53.20 .. 57.75)
    sb.add_rect(RX + 0.40, 53.20, RW - 0.80, 4.55, fill=GRAY_BG, border=GRAY_BORDER, border_pt=0.9, name="LimitationsBox")
    sb.add_textbox(
        RX + 0.60, 53.32, RW - 1.20, 4.30,
        [
            sb._para_xml([("Limitations & Future Work", 13.8, SLATE_DARK, True)], space_after_pt=3.5, line_pct=108),
            sb._para_xml([
                ("• Limitations: ", 12.6, RED, True),
                ("Modest held-out size (n = 10 × 2 reps) yields wide CIs for small verifier deltas; mutable API alias (2 logged ", 12.6, SLATE_DARK, False),
                ("system_fingerprint", 11.8, SLATE_DARK, True, False, "Consolas"),
                ("s); same-model prompt verifiers instead of trained PRMs; non-thinking control rather than a separate small open-weight checkpoint.", 12.6, SLATE_DARK, False),
            ], space_after_pt=3.5, line_pct=114),
            sb._para_xml([
                ("• Future Work: ", 12.6, BLUE, True),
                ("Benchmark trained open-weight PRMs and pinned small models across larger 2026 contest suites (AIME / HMMT).", 12.6, SLATE_DARK, False),
            ], line_pct=114),
        ],
        anchor="ctr", name="LimitationsText"
    )

    # =========================================================================
    # FOOTER (y = 58.51 to 59.40 cm — exact template style)
    # =========================================================================
    sb.add_rect(0.00, 58.51, 15.59, 0.90, fill=GRAY_FOOTER, border=None, name="FooterLeft")
    p_footer = sb._para_xml(
        [("NLP Course of CUHK-SZ   ·   Track A6: Test-Time Scaling", 18.0, WHITE, True, False, "Segoe UI")],
        align="ctr", line_pct=100
    )
    sb.add_rect(15.59, 58.51, 26.41, 0.90, fill=PURPLE, border=None, paragraphs=[p_footer], anchor="ctr", name="FooterRight")

    # =========================================================================
    # WRITE CLEAN PPTX PACKAGE BASED ON OFFICIAL TEMPLATE
    # =========================================================================
    slide_xml = sb.build_slide_xml().encode("utf-8")

    rels_items = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>',
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide1.xml"/>',
    ]
    for r_id, (_, media_name) in media_files.items():
        rels_items.append(
            f'<Relationship Id="{r_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/{media_name}"/>'
        )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(rels_items)
        + "</Relationships>"
    ).encode("utf-8")

    with zipfile.ZipFile(TEMPLATE_PPTX, "r") as zin, zipfile.ZipFile(OUT_PPTX, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename.startswith("ppt/media/"):
                continue
            if item.filename == "ppt/slides/slide1.xml":
                zout.writestr(item, slide_xml)
            elif item.filename == "ppt/slides/_rels/slide1.xml.rels":
                zout.writestr(item, rels_xml)
            else:
                zout.writestr(item, zin.read(item.filename))

        for _, (src_name, media_name) in media_files.items():
            zout.write(ASSETS_DIR / src_name, f"ppt/media/{media_name}")

    # Validate XML parses cleanly
    with zipfile.ZipFile(OUT_PPTX, "r") as zcheck:
        ET.fromstring(zcheck.read("ppt/slides/slide1.xml"))
        ET.fromstring(zcheck.read("ppt/slides/_rels/slide1.xml.rels"))

    print(f"Built poster PPTX: {OUT_PPTX.relative_to(ROOT)} ({OUT_PPTX.stat().st_size:,} bytes)")
    return OUT_PPTX


if __name__ == "__main__":
    build_poster()
