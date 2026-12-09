"""Build the five illustrated US Letter manuals; PDF libraries are build-time dependencies."""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import html
import json
from pathlib import Path
import re
import sys
import tempfile
import textwrap

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, Image, KeepTogether,
                                LongTable, NextPageTemplate, PageBreak, PageTemplate,
                                Paragraph, Preformatted, Spacer, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quantlab import __version__
from quantlab.service import Service

# Executive Liquid Glass Aurora PDF Palette (US Letter Portrait)
INDIGO = colors.HexColor("#4F46E5")
INDIGO_DARK = colors.HexColor("#312E81")
CYAN = colors.HexColor("#06B6D4")
CYAN_LIGHT = colors.HexColor("#67E8F9")
VIOLET = colors.HexColor("#7C3AED")
INK = colors.HexColor("#0F172A")
BODY_INK = colors.HexColor("#1E293B")
MUTED = colors.HexColor("#64748B")
PALE = colors.HexColor("#F1F5FE")
ZEBRA = colors.HexColor("#F8FAFC")
BORDER = colors.HexColor("#CBD5E1")
DARK_BG = colors.HexColor("#070B18")

# Backward-compatible aliases used by companion scripts
ORANGE = INDIGO

PAGE_W, PAGE_H = letter  # 612 x 792 pt (8.5 x 11 inches, US Letter Portrait)
MARGIN_X = 50
MARGIN_TOP = 64
MARGIN_BOTTOM = 54
WIDTH = PAGE_W - 2 * MARGIN_X

PDF_NAMES = {
    "USER_MANUAL.md": "USER_MANUAL.pdf",
    "RESEARCH_MANUAL.md": "RESEARCH_MANUAL.pdf",
    "REFERENCE_MANUAL.md": "REFERENCE_MANUAL.pdf",
    "LIMITATIONS.md": "LIMITATIONS.pdf",
    "TUTORIAL_WORKBOOK.md": "TUTORIAL_WORKBOOK.pdf",
}

COVER_MAP = {
    "USER_MANUAL": ("cover-user-manual.jpg", "Desktop Workstation, Signal Listeners & Hardware Compute Guide"),
    "RESEARCH_MANUAL": ("cover-research-manual.jpg", "Empirical Hypothesis Design, Alternative Data & Out-of-Sample Validation"),
    "REFERENCE_MANUAL": ("cover-reference-manual.jpg", "Complete Numerical Contracts, 140 Data Sources, CLI & Tour Registry"),
    "LIMITATIONS": ("cover-limitations.jpg", "System Scope, Data Vintages, Statistical Rigor & Risk Boundaries"),
    "TUTORIAL_WORKBOOK": ("cover-tutorial-workbook.jpg", "Hands-On Node Workflows, Proven Real-Data Studies & Live Alerts"),
    "CUSTOM_NODES_GUIDE": ("cover-custom-nodes.jpg", "Python-to-C++20 Compilation, Typed Graph Sockets & Isolated Execution"),
}


def fonts():
    folder = Path("C:/Windows/Fonts")
    for name, filename in (("Body", "segoeui.ttf"), ("Body-Bold", "segoeuib.ttf"),
                           ("Body-Italic", "segoeuii.ttf"), ("Display", "georgia.ttf"),
                           ("Display-Bold", "georgiab.ttf"), ("Mono", "consola.ttf")):
        pdfmetrics.registerFont(TTFont(name, str(folder / filename)))
    pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body-Italic", boldItalic="Body-Bold")
    pdfmetrics.registerFontFamily("Display", normal="Display", bold="Display-Bold", italic="Display", boldItalic="Display-Bold")


def plain(value):
    return str(value).translate(str.maketrans({
        "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-",
        "\u2212": "-", "\u00a0": " ", "\u2192": "->", "\u2190": "<-", "\u2194": "<->",
    }))


def inline(text, source):
    result = html.escape(plain(text))

    def link(match):
        label, target = match.groups()
        target = html.unescape(target)
        if not re.match(r"https?://", target):
            path = (source.parent / target.split("#", 1)[0]).resolve()
            if path.name in PDF_NAMES:
                target = PDF_NAMES[path.name]
            elif path.is_relative_to(ROOT):
                target = "https://github.com/arkonique/quantlab2/blob/main/" + path.relative_to(ROOT).as_posix()
            else:
                return label
        return '<link href="' + html.escape(target, quote=True) + '" color="#4338CA">' + label + '</link>'

    result = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, result)
    result = re.sub(r"`([^`]+)`", r'<font name="Mono" size="8.4" color="#312E81">\1</font>', result)
    result = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", result)
    result = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", result)
    return result


def styles():
    return {
        "body": ParagraphStyle("Body", fontName="Body", fontSize=9.6, leading=14.4,
                               textColor=BODY_INK, spaceAfter=7, splitLongWords=True),
        "bullet": ParagraphStyle("Bullet", fontName="Body", fontSize=9.5, leading=14.0,
                                 textColor=BODY_INK, leftIndent=14, firstLineIndent=-10, spaceAfter=5, splitLongWords=True),
        "small": ParagraphStyle("Small", fontName="Body", fontSize=8.4, leading=11.8,
                                textColor=MUTED, spaceAfter=7),
        "quote": ParagraphStyle("Quote", fontName="Body-Italic", fontSize=9.3, leading=13.8,
                                textColor=INDIGO_DARK, leftIndent=12, rightIndent=8, spaceAfter=8),
        "h1": ParagraphStyle("H1", fontName="Display-Bold", fontSize=22, leading=27,
                             textColor=INK, spaceBefore=10, spaceAfter=12, keepWithNext=True),
        "h2": ParagraphStyle("H2", fontName="Display-Bold", fontSize=15.5, leading=20.5,
                             textColor=INK, spaceBefore=16, spaceAfter=8, keepWithNext=True),
        "h3": ParagraphStyle("H3", fontName="Display-Bold", fontSize=11.8, leading=16,
                             textColor=INDIGO_DARK, spaceBefore=12, spaceAfter=6, keepWithNext=True),
        "code": ParagraphStyle("Code", fontName="Mono", fontSize=7.7, leading=10.8,
                               textColor=INK, spaceBefore=4, spaceAfter=8),
        "cell": ParagraphStyle("Cell", fontName="Body", fontSize=8.2, leading=11.4, textColor=BODY_INK),
        "cellhead": ParagraphStyle("CellHead", fontName="Body-Bold", fontSize=8.3, leading=11.4, textColor=colors.white),
        "caption": ParagraphStyle("Caption", fontName="Body-Italic", fontSize=8.2, leading=11.4,
                                  textColor=MUTED, alignment=TA_CENTER, spaceBefore=4, spaceAfter=12),
        "cover": ParagraphStyle("Cover", fontName="Display-Bold", fontSize=34, leading=40,
                                textColor=colors.white, spaceAfter=12),
        "cover_sub": ParagraphStyle("CoverSub", fontName="Body", fontSize=12.5, leading=18,
                                    textColor=colors.HexColor("#CBD5E1"), spaceAfter=12),
    }


class SectionRule(Flowable):
    def __init__(self, width=WIDTH):
        super().__init__()
        self.width, self.height = width, 5

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFillColor(INDIGO)
        c.rect(0, 2, 42, 2.2, fill=1, stroke=0)
        c.setFillColor(CYAN)
        c.rect(42, 2, 20, 2.2, fill=1, stroke=0)
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.5)
        c.line(64, 3, self.width, 3)
        c.restoreState()


class CodeBlock(Preformatted):
    def wrap(self, available_width, available_height):
        _, height = super().wrap(available_width - 22, available_height)
        self.width = available_width - 8
        return self.width, height + 10

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFillColor(PALE)
        c.setStrokeColor(colors.HexColor("#D8E2F8"))
        c.setLineWidth(0.6)
        c.roundRect(-8, -4, self.width + 12, self.height + 6, 6, fill=1, stroke=1)
        c.setFillColor(INDIGO)
        c.roundRect(-8, -4, 3.2, self.height + 6, 1.5, fill=1, stroke=0)
        c.restoreState()
        super().draw()


class CalloutBox(Flowable):
    def __init__(self, paragraph):
        super().__init__()
        self.paragraph = paragraph
        self.width = WIDTH
        self.height = 0

    def wrap(self, avail_w, avail_h):
        w, h = self.paragraph.wrap(avail_w - 28, avail_h)
        self.width = avail_w
        self.height = h + 16
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFillColor(PALE)
        c.setStrokeColor(colors.HexColor("#C7D2FE"))
        c.setLineWidth(0.6)
        c.roundRect(0, 2, self.width, self.height - 4, 7, fill=1, stroke=1)
        c.setFillColor(CYAN)
        c.roundRect(0, 2, 3.5, self.height - 4, 1.5, fill=1, stroke=0)
        c.restoreState()
        self.paragraph.drawOn(c, 14, 8)


class FramedImage(Flowable):
    def __init__(self, path, max_width=WIDTH, max_height=315):
        super().__init__()
        self.img = Image(str(path))
        pad = 6
        factor = min((max_width - 2 * pad) / self.img.imageWidth, (max_height - 2 * pad) / self.img.imageHeight)
        self.img.drawWidth = self.img.imageWidth * factor
        self.img.drawHeight = self.img.imageHeight * factor
        self.pad = pad
        self.box_w = self.img.drawWidth + 2 * pad
        self.box_h = self.img.drawHeight + 2 * pad
        self.width = max_width
        self.height = self.box_h + 4
        self.keepWithNext = True

    def draw(self):
        c = self.canv
        x = (self.width - self.box_w) / 2.0
        c.saveState()
        # Soft elevation shadow
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.roundRect(x + 2, 0, self.box_w, self.box_h, 8, fill=1, stroke=0)
        # Clean frosted frame
        c.setFillColor(colors.white)
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.75)
        c.roundRect(x, 2, self.box_w, self.box_h, 8, fill=1, stroke=1)
        c.restoreState()
        self.img.drawOn(c, x + self.pad, 2 + self.pad)


class Workflow(Flowable):
    def __init__(self):
        super().__init__()
        self.width, self.height = WIDTH, 82

    def draw(self):
        labels = [("Source", "Record origin"), ("Clock", "Know it first"), ("Hypothesis", "Fix the rule"),
                  ("Validate", "Hold out / replay"), ("Signal", "Alerts / paper")]
        accents = [CYAN, INDIGO, VIOLET, colors.HexColor("#10B981"), colors.HexColor("#F43F5E")]
        gap = 10
        w = (self.width - 4 * gap) / 5.0
        c = self.canv
        for i, (title, subtitle) in enumerate(labels):
            x = i * (w + gap)
            c.setFillColor(PALE)
            c.setStrokeColor(BORDER)
            c.setLineWidth(0.8)
            c.roundRect(x, 12, w, 58, 8, fill=1, stroke=1)
            c.setFillColor(accents[i])
            c.roundRect(x + 8, 65, w - 16, 3.2, 1.5, fill=1, stroke=0)
            c.setFillColor(INK)
            c.setFont("Display-Bold", 10.5)
            c.drawCentredString(x + w / 2, 44, title)
            c.setFillColor(MUTED)
            c.setFont("Body", 7.6)
            c.drawCentredString(x + w / 2, 26, subtitle)
            if i < 4:
                c.setStrokeColor(INDIGO)
                c.setLineWidth(1.1)
                c.line(x + w + 2, 41, x + w + gap - 2, 41)
                c.line(x + w + gap - 5, 44, x + w + gap - 2, 41)
                c.line(x + w + gap - 5, 38, x + w + gap - 2, 41)


class PortChart(Flowable):
    def __init__(self, rows):
        super().__init__()
        self.rows = rows
        self.width, self.height = WIDTH, 162

    def draw(self):
        canvas = self.canv
        left, bottom, chart_w, chart_h = 42, 32, self.width - 58, 110
        maximum = max([row["value"] for row in self.rows] + [1])
        canvas.setFont("Body", 8.2)
        for index in range(5):
            y = bottom + chart_h * index / 4
            canvas.setStrokeColor(colors.HexColor("#E2E8F0"))
            canvas.line(left, y, left + chart_w, y)
            canvas.setFillColor(MUTED)
            canvas.drawRightString(left - 8, y - 3, str(round(maximum * index / 4, 1)))
        step = chart_w / len(self.rows)
        for index, row in enumerate(self.rows):
            x = left + step * index
            height = chart_h * row["value"] / maximum
            canvas.setFillColor(INDIGO)
            canvas.roundRect(x + step * .24, bottom, step * .52, height, 3, fill=1, stroke=0)
            canvas.setFillColor(INK)
            canvas.drawCentredString(x + step / 2, bottom + height + 5, str(row["value"]))
            canvas.drawCentredString(x + step / 2, bottom - 17, row["date"][5:])
        canvas.setFillColor(MUTED)
        canvas.setFont("Body", 7.8)
        canvas.drawString(left, 4, "Observed UTC date; source release time remains unknown")


class ManualDocument(BaseDocTemplate):
    def __init__(self, path, title, build_date, *, cover_image=None, subtitle="", metadata_line=""):
        self.label = title
        self.build_date = build_date
        self.cover_image = Path(cover_image) if cover_image else None
        self.subtitle = subtitle
        self.metadata_line = metadata_line
        super().__init__(
            str(path),
            pagesize=(PAGE_W, PAGE_H),
            leftMargin=MARGIN_X,
            rightMargin=MARGIN_X,
            topMargin=MARGIN_TOP,
            bottomMargin=MARGIN_BOTTOM,
            title="QuantLab2 - " + title,
            author="QuantLab2",
        )
        cover_frame = Frame(MARGIN_X, 54, WIDTH, PAGE_H - 108, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        body_frame = Frame(MARGIN_X, MARGIN_BOTTOM, WIDTH, PAGE_H - MARGIN_TOP - MARGIN_BOTTOM,
                           leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([
            PageTemplate(id="cover", frames=[cover_frame], onPage=self.cover_frame),
            PageTemplate(id="manual", frames=[body_frame], onPage=self.page_frame),
        ])

    def cover_frame(self, canvas, doc):
        canvas.saveState()
        # Deep obsidian canvas background
        canvas.setFillColor(DARK_BG)
        canvas.rect(0, 0, PAGE_W, PAGE_H, fill=1, stroke=0)
        # Full-bleed bespoke Liquid Glass Aurora cover artwork (aspect-preserving cover fill)
        if self.cover_image and self.cover_image.is_file():
            ir = ImageReader(str(self.cover_image))
            iw, ih = ir.getSize()
            scale = max(PAGE_W / iw, PAGE_H / ih)
            dw, dh = iw * scale, ih * scale
            dx = (PAGE_W - dw) / 2.0
            dy = (PAGE_H - dh) / 2.0
            canvas.drawImage(ir, dx, dy, width=dw, height=dh, mask="auto")

        # Smooth vertical alpha-gradient top & bottom scrims (zero seam) for crisp cover typography
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#060A18"))
        top_h, top_steps = 330.0, 36
        step_h = top_h / top_steps
        for i in range(top_steps):
            t = (i + 1) / top_steps  # 0 at bottom edge -> 1 at top of page
            canvas.setFillAlpha(0.76 * (t ** 1.45))
            y0 = PAGE_H - top_h + i * step_h
            canvas.rect(0, y0, PAGE_W, step_h + 0.6, fill=1, stroke=0)
        bot_h, bot_steps = 185.0, 28
        step_b = bot_h / bot_steps
        for i in range(bot_steps):
            t = 1.0 - (i / bot_steps)  # 1 at bottom of page -> 0 at top of scrim
            canvas.setFillAlpha(0.80 * (t ** 1.45))
            y0 = i * step_b
            canvas.rect(0, y0, PAGE_W, step_b + 0.6, fill=1, stroke=0)
        canvas.restoreState()

        # Luminous multi-color aurora top edge stripe
        seg = PAGE_W / 3.0
        canvas.setFillColor(CYAN)
        canvas.rect(0, PAGE_H - 5, seg, 5, fill=1, stroke=0)
        canvas.setFillColor(INDIGO)
        canvas.rect(seg, PAGE_H - 5, seg, 5, fill=1, stroke=0)
        canvas.setFillColor(VIOLET)
        canvas.rect(2 * seg, PAGE_H - 5, seg, 5, fill=1, stroke=0)

        # Top editorial badge bar
        canvas.setFillColor(CYAN_LIGHT)
        canvas.setFont("Body-Bold", 9.5)
        canvas.drawString(MARGIN_X, PAGE_H - 58, "QUANTLAB2  ·  QUANTITATIVE RESEARCH WORKSTATION")
        canvas.setFillColor(colors.HexColor("#94A3B8"))
        canvas.setFont("Mono", 9)
        canvas.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 58, f"VERSION {__version__}")

        # Crisp hairline divider under header badge
        canvas.setStrokeColor(colors.HexColor("#334155"))
        canvas.setLineWidth(0.7)
        canvas.line(MARGIN_X, PAGE_H - 72, PAGE_W - MARGIN_X, PAGE_H - 72)

        # Large crisp cover title & subtitle
        title_lines = textwrap.wrap(plain(self.label), width=22)
        y = PAGE_H - 130
        canvas.setFillColor(colors.white)
        canvas.setFont("Display-Bold", 38)
        for line in title_lines:
            canvas.drawString(MARGIN_X, y, line)
            y -= 44

        # Glowing cyan/indigo accent bar below title
        canvas.setFillColor(CYAN)
        canvas.roundRect(MARGIN_X, y + 18, 72, 4, 2, fill=1, stroke=0)
        canvas.setFillColor(INDIGO)
        canvas.roundRect(MARGIN_X + 76, y + 18, 36, 4, 2, fill=1, stroke=0)

        # Subtitle
        if self.subtitle:
            sub_lines = textwrap.wrap(plain(self.subtitle), width=62)
            sy = y - 10
            canvas.setFillColor(colors.HexColor("#E2E8F0"))
            canvas.setFont("Body", 12.2)
            for sline in sub_lines:
                canvas.drawString(MARGIN_X, sy, sline)
                sy -= 18

        # Bottom glass footer metadata panel
        canvas.setStrokeColor(colors.HexColor("#334155"))
        canvas.setLineWidth(0.75)
        canvas.line(MARGIN_X, 118, PAGE_W - MARGIN_X, 118)
        canvas.setFillColor(colors.white)
        canvas.setFont("Body-Bold", 9.5)
        canvas.drawString(MARGIN_X, 94, plain(self.metadata_line or f"Version {__version__}  ·  {self.build_date}  ·  US Letter Edition"))
        canvas.setFillColor(colors.HexColor("#94A3B8"))
        canvas.setFont("Body", 8.5)
        canvas.drawString(MARGIN_X, 74, "C++20 OpenMP + DirectCompute GPU Engine  ·  Windows Desktop & Signal Listeners")
        canvas.drawString(MARGIN_X, 58, "Isolated local research state  ·  Simulated examples and retained public data are labelled explicitly.")
        canvas.setFillColor(CYAN_LIGHT)
        canvas.setFont("Mono", 8.5)
        canvas.drawRightString(PAGE_W - MARGIN_X, 94, "8.5 x 11 IN  ·  US LETTER")
        canvas.restoreState()

    def page_frame(self, canvas, doc):
        canvas.saveState()
        # Sleek dual-tone top rule
        canvas.setFillColor(INDIGO)
        canvas.rect(MARGIN_X, PAGE_H - 42, 68, 2.2, fill=1, stroke=0)
        canvas.setFillColor(CYAN)
        canvas.rect(MARGIN_X + 68, PAGE_H - 42, 34, 2.2, fill=1, stroke=0)
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(MARGIN_X + 104, PAGE_H - 41, PAGE_W - MARGIN_X, PAGE_H - 41)

        # Running header
        canvas.setFillColor(INDIGO_DARK)
        canvas.setFont("Body-Bold", 8.2)
        canvas.drawString(MARGIN_X, PAGE_H - 33, "QUANTLAB2")
        canvas.setFillColor(MUTED)
        canvas.setFont("Body", 8.2)
        canvas.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 33, plain(self.label))

        # Subtle bottom hairline & footer
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(MARGIN_X, 38, PAGE_W - MARGIN_X, 38)
        canvas.setFillColor(MUTED)
        canvas.setFont("Body", 8)
        canvas.drawString(MARGIN_X, 24, f"QuantLab2 v{__version__}  ·  {self.build_date}  ·  US Letter")

        # Indigo pill badge for page number
        pnum = str(doc.page)
        pw = max(24, len(pnum) * 6.5 + 14)
        canvas.setFillColor(PALE)
        canvas.roundRect(PAGE_W - MARGIN_X - pw, 19, pw, 15, 7.5, fill=1, stroke=0)
        canvas.setFillColor(INDIGO_DARK)
        canvas.setFont("Body-Bold", 8.2)
        canvas.drawCentredString(PAGE_W - MARGIN_X - pw / 2.0, 23.5, pnum)
        canvas.restoreState()

    def afterFlowable(self, flowable):
        if hasattr(flowable, "heading_key"):
            self.canv.bookmarkPage(flowable.heading_key)
            self.canv.addOutlineEntry(flowable.getPlainText(), flowable.heading_key, flowable.outline_level, False)
            if flowable.outline_level < (1 if self.label == "Method and source reference" else 2):
                self.notify("TOCEntry", (flowable.outline_level, flowable.getPlainText(), self.page, flowable.heading_key))


def heading(text, level, key, style):
    paragraph = Paragraph(html.escape(plain(text)), style)
    paragraph.heading_key = key
    paragraph.outline_level = min(level - 2, 2)
    return paragraph


def table(lines, source, sheet):
    cells = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    cells = [row for row in cells if not all(re.fullmatch(r":?-+:?", cell.replace(" ", "")) for cell in row)]
    count = len(cells[0])
    widths = {2: [.29, .71], 3: [.24, .46, .30], 4: [.20, .28, .28, .24]}.get(count, [1 / count] * count)
    data = []
    for index, row in enumerate(cells):
        row = row[:count - 1] + [" | ".join(row[count - 1:])] if len(row) > count else row + [""] * (count - len(row))
        data.append([Paragraph(inline(cell, source), sheet["cellhead" if index == 0 else "cell"]) for cell in row])
    result = LongTable(data, colWidths=[WIDTH * value for value in widths], repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6.5),
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("LINEABOVE", (0, 0), (-1, 0), 2.2, INDIGO),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]),
        ("LINEBELOW", (0, 1), (-1, -2), 0.35, colors.HexColor("#E2E8F0")),
        ("LINEBELOW", (0, -1), (-1, -1), 0.8, BORDER),
    ]))
    return result


def screenshot(path, caption, sheet):
    return [FramedImage(path, max_width=WIDTH, max_height=315), Paragraph(caption, sheet["caption"]), Spacer(1, 6)]


def markdown_story(markdown, source, sheet, images):
    lines = markdown.splitlines()
    result, index, number = [], 0, 0
    picture_rules = [
        ("First-run source wizard", "setup-ibkr-off.jpg"),
        ("Workspace and navigation", "workspace-current.png"),
        ("Research projects: preparation, code and saved-data tests", "research-project.png"),
        ("One project from frozen inputs", "research-project.png"),
        ("Optional custom code with selected inputs", "research-code.png"),
        ("Optional custom code with selected inputs", "research-code-inputs.png"),
        ("Charts, maps and imagery", "explorer-globe.png"),
        ("Run, inspect and reproduce", "models.jpg"),
        ("Complete method contracts", "models.jpg"),
        ("Options", "options-result.jpg"),
        ("Obtain actual free port activity", "shipping-source.jpg"),
    ]
    used = set()
    while index < len(lines):
        line = lines[index].strip()
        if not line or line.startswith("<!--"):
            index += 1
            continue
        picture = re.fullmatch(r"!\[([^\]]*)\]\(([^)]+)\)", line)
        if picture:
            caption, target = picture.groups()
            image_path = (source.parent / target).resolve()
            if not image_path.is_relative_to(images.resolve()) or not image_path.is_file():
                raise ValueError("Manual screenshot must be an existing file in the manual image directory")
            result += screenshot(image_path, html.escape(caption), sheet)
            used.add(image_path.name)
            index += 1
            continue
        if line.startswith("```"):
            index += 1
            code = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                raw = plain(lines[index]).expandtabs(4)
                indent = " " * min(len(raw) - len(raw.lstrip()), 10)
                code.extend(textwrap.wrap(raw, 88, subsequent_indent=indent + "    ",
                                          replace_whitespace=False, drop_whitespace=False) or [""])
                index += 1
            result.append(CodeBlock("\n".join(code), sheet["code"]))
            result.append(Spacer(1, 4))
            index += 1
            continue
        if line.startswith(">"):
            q_lines = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                q_lines.append(lines[index].strip().lstrip(">").strip())
                index += 1
            result.append(CalloutBox(Paragraph(inline(" ".join(q_lines), source), sheet["quote"])))
            result.append(Spacer(1, 6))
            continue
        if line.startswith("|"):
            rows = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                rows.append(lines[index])
                index += 1
            result.extend([table(rows, source, sheet), Spacer(1, 9)])
            continue
        match = re.match(r"(#{1,6})\s+(.+)", line)
        if match:
            level, text = len(match[1]), match[2]
            if level == 1:
                index += 1
                continue
            number += 1
            h = heading(text, min(level, 4), source.stem + "-" + str(number), sheet["h2" if level == 2 else "h3"])
            matched_shots = []
            for phrase, filename in picture_rules:
                path = images / filename
                if phrase.lower() in text.lower() and filename not in used and path.is_file():
                    matched_shots.append(
                        screenshot(path, "QuantLab2 Liquid Glass Desktop workstation screen. Capture counts are illustrative; the live registry appendix is authoritative.", sheet)
                    )
                    used.add(filename)
            if level == 2:
                header_items = [h, SectionRule(), Spacer(1, 4)]
                if matched_shots:
                    result.append(KeepTogether(header_items + matched_shots[0]))
                    for extra_shot in matched_shots[1:]:
                        result.append(KeepTogether(extra_shot))
                else:
                    block = KeepTogether(header_items)
                    block.keepWithNext = True
                    result.append(block)
            else:
                if matched_shots:
                    result.append(KeepTogether([h] + matched_shots[0]))
                    for extra_shot in matched_shots[1:]:
                        result.append(KeepTogether(extra_shot))
                else:
                    result.append(h)
            index += 1
            continue
        if re.match(r"^(?:[-*]|\d+\.)\s+", line):
            prefix, text = re.match(r"^([-*]|\d+\.)\s+(.+)", line).groups()
            index += 1
            while index < len(lines) and lines[index].startswith("  ") and lines[index].strip() and not lines[index].strip().startswith(("```", "|")):
                text += " " + lines[index].strip()
                index += 1
            bullet = '<font color="#4F46E5"><b>•</b></font> ' if prefix in {"-", "*"} else f'<font color="#4F46E5"><b>{prefix}</b></font> '
            result.append(Paragraph(bullet + inline(text, source), sheet["bullet"]))
            continue
        paragraph = [line]
        index += 1
        while index < len(lines) and lines[index].strip() and not re.match(r"^(?:#|```|\||>|[-*]\s|\d+\.\s|<!--)", lines[index].strip()):
            paragraph.append(lines[index].strip())
            index += 1
        result.append(Paragraph(inline(" ".join(paragraph), source), sheet["body"]))
    return result


def tour_appendix(tour):
    lines = ["## Complete offline tour", "", "Each step is guided inspection. It never fetches data, runs a model or places an order by itself.", ""]
    for chapter in tour["chapters"]:
        lines += ["### " + chapter["title"], ""]
        for index, step in enumerate(chapter["steps"], 1):
            lines += ["**" + str(index) + ". " + step["title"] + "**", ""]
            if step.get("route"):
                lines += ["View: `" + step["route"] + "`.", ""]
            body = step["body"]
            if step["id"].startswith("command-") and "\n\n" in body:
                text, command = body.split("\n\n", 1)
                lines += [text, "", "```text", command, "```", ""]
            else:
                lines += [body, ""]
    return "\n".join(lines)


def refresh_counts(markdown, coverage, estimate):
    result = markdown
    for number, key, nouns in ((263, "steps", ["steps", "-step"]), (98, "sources", ["catalog entries", "source entries"]),
                               (63, "commands", ["terminal commands"])):
        for noun in nouns:
            result = result.replace(str(number) + ("" if noun.startswith("-") else " ") + noun,
                                    str(coverage[key]) + ("" if noun.startswith("-") else " ") + noun)
    result = result.replace("all 98 are connected feeds", "all " + str(coverage["sources"]) + " are connected feeds")
    result = re.sub(r"58\s+methods and 98 catalog entries", str(coverage["methods"]) + " methods and " + str(coverage["sources"]) + " catalog entries", result)
    result = re.sub(r"120[-\u2013\u2014]160", str(estimate["min"]) + "-" + str(estimate["max"]), result)
    return result


def build(path, title, markdown, source, sheet, args, coverage, extra=None):
    cover_file, subtitle = COVER_MAP.get(path.stem, ("cover-user-manual.jpg", "Quantitative Research Workstation"))
    cover_path = args.images / "covers" / cover_file
    meta_line = f"Version {__version__}  ·  {args.date}  ·  {coverage['methods']} C++20 Methods  ·  {coverage['sources']} Data Sources"

    # Page 1 is pure full-bleed cover art drawn by cover_frame; switch immediately to manual template on Page 2
    story = [
        NextPageTemplate("manual"),
        Spacer(1, 1),
        PageBreak(),
        Paragraph("Contents", sheet["h1"]),
        SectionRule(),
        Spacer(1, 6),
        Paragraph("PDF bookmarks include every major section, numerical model, data source, and terminal command.", sheet["small"]),
        Workflow(),
        Spacer(1, 10),
    ]
    toc = TableOfContents()
    toc_gap = 4 if path.stem == "TUTORIAL_WORKBOOK" else 6
    toc.levelStyles = [
        ParagraphStyle("TOC0", fontName="Body-Bold", fontSize=9.6, leading=13.5, textColor=INK, spaceBefore=toc_gap),
        ParagraphStyle("TOC1", fontName="Body", fontSize=8.5, leading=11.8, textColor=MUTED, leftIndent=14, spaceBefore=2),
    ]
    story += [toc, PageBreak()]
    story += screenshot(
        args.images / "study-tlt-workflow.jpg",
        "QuantLab2 Liquid Glass Aurora Desktop: populated multi-source workflow canvas with frosted glass nodes, luminous wires, and retained research datasets.",
        sheet,
    )
    story += markdown_story(refresh_counts(markdown, coverage, args.estimate), source, sheet, args.images)
    if extra:
        story += extra

    document = ManualDocument(path, title, args.date, cover_image=cover_path, subtitle=subtitle, metadata_line=meta_line)
    document.multiBuild(story)
    reader = PdfReader(path)
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    mb = reader.pages[0].mediabox
    return {
        "filename": path.name,
        "pages": len(reader.pages),
        "page_size_pt": [round(float(mb.width), 1), round(float(mb.height), 1)],
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "extracted_characters": len(extracted),
        "source_markdown_sha256": hashlib.sha256(markdown.encode()).hexdigest(),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/manuals/pdf")
    parser.add_argument("--images", type=Path, default=ROOT / "docs/manuals/images")
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--proof", type=Path, default=ROOT / "build/manual-pdf-validation.json")
    args = parser.parse_args(argv)
    date.fromisoformat(args.date)
    fonts()
    sheet = styles()
    args.output.mkdir(parents=True, exist_ok=True)
    required = [
        "workspace.jpg", "setup-ibkr-off.jpg", "models.jpg", "options-result.jpg", "shipping-source.jpg",
        "workspace-current.png", "research-project.png", "research-code.png", "research-code-inputs.png", "explorer-globe.png",
        "workflow-overview.png", "workflow-native-mapping.png", "workflow-text-review.png", "workflow-raster-join.png", "workflow-failure.png",
        "study-tlt-workflow.jpg", "study-tlt-news.jpg", "study-shipping-workflow.jpg", "study-shipping-holdout.jpg",
    ]
    if not all((args.images / name).is_file() for name in required):
        raise RuntimeError("Capture all required credential-free application screenshots before building final manuals")
    with tempfile.TemporaryDirectory(prefix="quantlab-manuals-") as temporary:
        service = Service(temporary)
        tour = service.learning()
        coverage = tour["coverage"]
        args.estimate = tour["estimated_minutes"]
        records = []
        for identifier, filename, title in (
            ("user", "USER_MANUAL", "User Manual"),
            ("research", "RESEARCH_MANUAL", "Research Manual"),
            ("reference", "REFERENCE_MANUAL", "Method & Source Reference"),
            ("limitations", "LIMITATIONS", "Scope & Limitations"),
        ):
            markdown = service.learning_manual(identifier)["markdown"]
            if identifier == "reference":
                markdown += "\n\n" + tour_appendix(tour)
            source = ROOT / "docs/manuals" / (filename + ".md")
            records.append(build(args.output / (filename + ".pdf"), title, markdown, source, sheet, args, coverage))
        workbook = ROOT / "docs/manuals/TUTORIAL_WORKBOOK.md"
        markdown = workbook.read_text(encoding="utf-8") + "\n\n" + (ROOT / "examples/shipping/README.md").read_text(encoding="utf-8")
        extra = []
        shipping_proof = ROOT / "build/shipping-live-validation.json"
        if shipping_proof.is_file():
            proof = json.loads(shipping_proof.read_text(encoding="utf-8"))
            rows = proof.get("records", [])
            if len(rows) == 8 and all(row.get("metric") == "portcalls_cargo" for row in rows):
                extra = [
                    KeepTogether([
                        Paragraph("Actual bounded Vancouver query", sheet["h2"]),
                        SectionRule(),
                        Spacer(1, 4),
                        PortChart(rows),
                        Paragraph("Source: International Monetary Fund, PortWatch. Eight cargo-call observations, 2026-11-20 through 2026-11-27. Retrieved " + html.escape(proof["fetched_at"]) + ". These are current historical values, not historical publication vintages.", sheet["caption"]),
                    ]),
                ]
        records.append(build(args.output / "TUTORIAL_WORKBOOK.pdf", "Tutorial Workbook", markdown, workbook, sheet, args, coverage, extra))
    for item in records:
        if item["pages"] < 2 or item["extracted_characters"] < 1000:
            raise RuntimeError("A generated manual is unexpectedly incomplete")
    proof = {
        "status": "text_and_structure_checked_visual_review_pending",
        "version": __version__,
        "page_format": "US Letter (8.5 x 11 in)",
        "build_date": args.date,
        "coverage": coverage,
        "estimated_minutes": args.estimate,
        "actual_app_screenshots": required,
        "reference_includes_current_registry_and_full_offline_tour": True,
        "runtime_pdf_dependency_added": False,
        "files": records,
    }
    args.proof.parent.mkdir(parents=True, exist_ok=True)
    args.proof.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": proof["status"], "page_format": proof["page_format"], "coverage": coverage, "files": records}, indent=2))


if __name__ == "__main__":
    main()
