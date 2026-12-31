"""Generate the architecture diagrams (docs/images/*.drawio.svg) from a small Python DSL.

01–07 follow the infra/ Terraform units; 08–12 are sequence diagrams of the use-case communication flows, drawn
from the application code (src/factory) with the Seq helper; 13–14 span all Terraform files (creation order and
dependencies, and a connectivity map with a connection table).

The output is an editable draw.io diagram embedded in an SVG, so the same file renders in GitHub/Markdown and opens
in draw.io (desktop or the VS Code extension). Icons are the Microsoft Azure architecture icons (via msicons.com),
stored under docs/images/icons and embedded as data URIs so the SVGs have no external references.

Every label is written as tr("English", "日本語"). English is the default (NN-<slug>.drawio.svg) and Japanese is
written beside it as NN-<slug>.ja.drawio.svg for the *.ja.md documents.

Usage:
    uv run python tools/gen_diagrams.py            # writes docs/images/*.drawio.svg in both languages (needs the draw.io CLI)
    uv run python tools/gen_diagrams.py --lang en  # English only (or --lang ja)
    uv run python tools/gen_diagrams.py --xml-only # writes the uncompressed .drawio sources to build/diagrams
"""

from __future__ import annotations

import argparse
import base64
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from html import escape as h
from pathlib import Path
from xml.sax.saxutils import quoteattr

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "docs" / "images"
ICONS = IMAGES / "icons"
LANGS = ("en", "ja")
_lang = "en"


def tr(en: str, ja: str) -> str:
    return ja if _lang == "ja" else en


def set_lang(lang: str) -> None:
    global _lang
    _lang = lang


# zone themes: (fill, stroke). Stroke doubles as the accent / font colour.
THEMES: dict[str, tuple[str, str]] = {
    "github": ("#F6F8FA", "#24292F"),
    "entra": ("#F5EEFC", "#7A3DB8"),
    "bank_a": ("#EAF3FC", "#0078D4"),
    "bank_b": ("#E6F6F7", "#00838F"),
    "fed": ("#FFF3E6", "#D86613"),
    "shared": ("#EDF7ED", "#2E7D32"),
    "obs": ("#FFF8E1", "#B7791F"),
    "ai": ("#FCEBF6", "#B4009E"),
    "net": ("#F1F4F8", "#5A6B7F"),
    "deny": ("#FDECEC", "#C62828"),
    "azure": ("#FAFCFF", "#0063B1"),
    "plain": ("#FFFFFF", "#8A8886"),
}
THEME_LABELS: dict[str, tuple[str, str]] = {
    "github": ("GitHub", "GitHub"),
    "entra": ("Entra ID / people", "Entra ID・人"),
    "bank_a": ("Bank-A scope", "Bank-A 銀行スコープ"),
    "bank_b": ("Bank-B scope", "Bank-B 銀行スコープ"),
    "fed": ("Federation scope", "連合スコープ"),
    "shared": ("Shared platform / ID", "共有基盤・ID"),
    "obs": ("Monitoring / eval", "監視・評価"),
    "ai": ("AI (APAC or in-country)", "AI（APAC または国内）"),
    "net": ("Networking", "ネットワーク"),
    "deny": ("Guardrail / denied", "ガードレール・禁止"),
}

EDGE_BASE = "edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;html=1;fontSize=10;fontStyle=1;labelBackgroundColor=#FFFFFF;endArrow=block;endFill=1;strokeWidth=1.6;"
EDGES: dict[str, tuple[str, str, str]] = {
    "flow": ("strokeColor=#3B3B3B;fontColor=#3B3B3B;", "Process flow", "処理の流れ"),
    "data": ("strokeColor=#0078D4;fontColor=#0078D4;", "Data read/write (MI, private)", "データ読み書き（MI・閉域）"),
    "receipt": ("strokeColor=#D86613;fontColor=#D86613;strokeWidth=2.6;", "Receipts/metrics (bank→fed)", "レシート・指標（銀行→連合）"),
    "auth": ("strokeColor=#7A3DB8;fontColor=#7A3DB8;dashed=1;", "Authentication / roles", "認証・ロール"),
    "ai": ("strokeColor=#B4009E;fontColor=#B4009E;dashed=1;dashPattern=2 3;", "AI inference (APAC or in-country)", "AI 推論（APAC または国内）"),
    "telemetry": ("strokeColor=#B7791F;fontColor=#B7791F;dashed=1;dashPattern=6 4;", "Telemetry / logs", "テレメトリ・ログ"),
    "deploy": ("strokeColor=#24292F;fontColor=#24292F;dashed=1;dashPattern=10 4;", "Deployment / CI/CD", "デプロイ・CI/CD"),
    "rbac": ("strokeColor=#2E7D32;fontColor=#2E7D32;dashed=1;", "Azure RBAC / policy", "Azure RBAC・ポリシー適用"),
    "deny": ("strokeColor=#C62828;fontColor=#C62828;dashed=1;endArrow=cross;endFill=0;strokeWidth=2;", "Absent / denied path", "存在しない／拒否される経路"),
    "reply": ("strokeColor=#605E5C;fontColor=#605E5C;dashed=1;endArrow=open;endFill=0;strokeWidth=1.2;", "Response", "応答"),
    "dep": ("strokeColor=#1B1B1B;fontColor=#1B1B1B;strokeWidth=2.4;", "Explicit depends_on / wait", "明示的な depends_on・待機"),
    "ref": ("strokeColor=#8A8886;fontColor=#605E5C;strokeWidth=1.4;", "Implicit reference (input value)", "暗黙の参照（入力値）"),
    "optin": ("strokeColor=#8A8886;fontColor=#605E5C;dashed=1;dashPattern=6 4;strokeWidth=1.4;", "Opt-in only (off by default)", "オプトイン時のみ（既定は無効）"),
}

FONT = "fontFamily=Helvetica;"


def icon_uri(name: str) -> str:
    data = (ICONS / f"{name}.svg").read_bytes()
    # draw.io expects "data:image/svg+xml,<base64>" (no ';base64' because ';' separates style entries)
    return "data:image/svg+xml," + base64.b64encode(data).decode()


@dataclass
class Diagram:
    slug: str
    title: str
    subtitle: str
    width: int
    height: int
    cells: list[str] = field(default_factory=list)
    _n: int = 0

    # ------------------------------------------------------------------ primitives
    def _id(self, prefix: str = "c") -> str:
        self._n += 1
        return f"{prefix}{self._n}"

    def vertex(self, cid: str, x: float, y: float, w: float, h_: float, value: str, style: str) -> str:
        self.cells.append(f'<mxCell id="{cid}" value={quoteattr(value)} style={quoteattr(style)} vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h_}" as="geometry"/></mxCell>')
        return cid

    def icon(self, name: str, x: float, y: float, size: float = 36) -> str:
        style = f"shape=image;verticalLabelPosition=bottom;aspect=fixed;imageAspect=0;image={icon_uri(name)};"
        return self.vertex(self._id("i"), x, y, size, size, "", style)

    # ------------------------------------------------------------------ building blocks
    def header(self) -> None:
        self.vertex(self._id("h"), 20, 16, 8, 44, "", "rounded=0;fillColor=#0078D4;strokeColor=none;")
        self.vertex(
            self._id("h"),
            38,
            10,
            self.width - 60,
            30,
            h(self.title),
            f"text;html=1;align=left;verticalAlign=middle;fontSize=22;fontStyle=1;fontColor=#1B1B1B;{FONT}",
        )
        self.vertex(
            self._id("h"),
            38,
            40,
            self.width - 60,
            22,
            h(self.subtitle),
            f"text;html=1;align=left;verticalAlign=middle;fontSize=12;fontColor=#605E5C;{FONT}",
        )

    def zone(self, cid: str, x: float, y: float, w: float, h_: float, label: str, theme: str, icon: str | None = None, dashed: bool = False) -> str:
        fill, stroke = THEMES[theme]
        style = (
            f"rounded=1;absoluteArcSize=1;arcSize=16;whiteSpace=wrap;html=1;verticalAlign=top;align=left;"
            f"spacingLeft={38 if icon else 12};spacingTop=4;fontSize=13;fontStyle=1;fillColor={fill};"
            f"strokeColor={stroke};fontColor={stroke};strokeWidth=1.6;{'dashed=1;' if dashed else ''}{FONT}"
        )
        self.vertex(cid, x, y, w, h_, h(label), style)
        if icon:
            self.icon(icon, x + 10, y + 5, 22)
        return cid

    def card(self, cid: str, x: float, y: float, title: str, sub: str = "", icon: str | None = None, theme: str = "plain", w: float = 150, h_: float = 92) -> str:
        _, stroke = THEMES[theme]
        label = f"<b>{title}</b>" + (f'<br><font style="font-size:10px" color="#4A4A4A">{sub}</font>' if sub else "")
        valign = "bottom;spacingBottom=6" if icon else "middle"
        style = (
            f"rounded=1;absoluteArcSize=1;arcSize=12;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor={stroke};"
            f"strokeWidth=1.3;fontSize=12;fontColor=#1B1B1B;verticalAlign={valign};align=center;spacingLeft=4;"
            f"spacingRight=4;shadow=0;{FONT}"
        )
        self.vertex(cid, x, y, w, h_, label, style)
        if icon:
            self.icon(icon, x + w / 2 - 17, y + 7, 34)
        return cid

    def chip(self, cid: str, x: float, y: float, title: str, sub: str = "", icon: str | None = None, theme: str = "plain", w: float = 260, h_: float = 52, dashed: bool = False) -> str:
        """Horizontal card: icon on the left, text on the right. Dashed = opt-in component, off by default."""
        _, stroke = THEMES[theme]
        label = f"<b>{title}</b>" + (f'<br><font style="font-size:10px" color="#4A4A4A">{sub}</font>' if sub else "")
        style = (
            f"rounded=1;absoluteArcSize=1;arcSize=10;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor={stroke};"
            f"strokeWidth=1.2;{'dashed=1;dashPattern=6 4;' if dashed else ''}fontSize=11;fontColor=#1B1B1B;verticalAlign=middle;align=left;"
            f"spacingLeft={44 if icon else 10};spacingRight=6;{FONT}"
        )
        self.vertex(cid, x, y, w, h_, label, style)
        if icon:
            size = min(30, h_ - 12)
            self.icon(icon, x + 8, y + (h_ - size) / 2, size)
        return cid

    def textbox(self, cid: str, x: float, y: float, w: float, h_: float, html: str, theme: str = "plain", fill: str | None = None) -> str:
        f, stroke = THEMES[theme]
        style = (
            f"rounded=1;absoluteArcSize=1;arcSize=10;whiteSpace=wrap;html=1;fillColor={fill or f};"
            f"strokeColor={stroke};strokeWidth=1.2;fontSize=11;fontColor=#1B1B1B;verticalAlign=top;align=left;"
            f"spacingLeft=10;spacingRight=8;spacingTop=6;{FONT}"
        )
        return self.vertex(cid, x, y, w, h_, html, style)

    def table(self, cid: str, x: float, y: float, w: float, h_: float, caption: str, head: list[str], rows: list[list[str]], theme: str) -> str:
        _, stroke = THEMES[theme]
        th = "".join(f'<td style="background:{stroke};color:#FFFFFF;font-weight:bold;padding:2px 6px;">{c}</td>' for c in head)
        trs = "".join(
            "<tr>" + "".join(f'<td style="padding:1px 6px;border-bottom:1px solid #E1DFDD;{"background:#F7F7F7;" if i % 2 else ""}">{c}</td>' for c in r) + "</tr>" for i, r in enumerate(rows)
        )
        html = f'<b style="color:{stroke};font-size:12px;">{caption}</b><table style="width:{w - 22}px;border-collapse:collapse;font-size:10px;margin-top:4px;"><tr>{th}</tr>{trs}</table>'
        return self.textbox(cid, x, y, w, h_, html, theme, fill="#FFFFFF")

    def badge(self, n: int, x: float, y: float, theme: str) -> str:
        _, stroke = THEMES[theme]
        style = f"ellipse;whiteSpace=wrap;html=1;fillColor={stroke};strokeColor=#FFFFFF;strokeWidth=2;fontColor=#FFFFFF;fontStyle=1;fontSize=12;{FONT}"
        return self.vertex(self._id("b"), x, y, 26, 26, str(n), style)

    def note(self, n: int, x: float, y: float, w: float, h_: float, title: str, text: str, theme: str) -> str:
        fill, stroke = THEMES[theme]
        html = f'<b style="color:{stroke};font-size:12px;">{title}</b><br>{text}'
        style = (
            f"rounded=1;absoluteArcSize=1;arcSize=12;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};"
            f"strokeWidth=1.2;fontSize=11;fontColor=#1B1B1B;verticalAlign=top;align=left;spacingLeft=40;"
            f"spacingTop=6;spacingRight=8;{FONT}"
        )
        cid = self.vertex(self._id("n"), x, y, w, h_, html, style)
        self.badge(n, x + 8, y + 8, theme)
        return cid

    def edge(
        self,
        src: str,
        dst: str,
        label: str = "",
        kind: str = "flow",
        *,
        exit: tuple[float, float] | None = None,
        entry: tuple[float, float] | None = None,
        points: list[tuple[float, float]] | None = None,
        both: bool = False,
    ) -> str:
        style = EDGE_BASE + EDGES[kind][0]
        if exit:
            style += f"exitX={exit[0]};exitY={exit[1]};exitDx=0;exitDy=0;"
        if entry:
            style += f"entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;"
        if both:
            style += "startArrow=block;startFill=1;"
        pts = "".join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in points or [])
        arr = f'<Array as="points">{pts}</Array>' if pts else ""
        geo = f'<mxGeometry relative="1" as="geometry">{arr}</mxGeometry>'
        cid = self._id("e")
        self.cells.append(f'<mxCell id="{cid}" value={quoteattr(label)} style={quoteattr(style)} edge="1" parent="1" source="{src}" target="{dst}">{geo}</mxCell>')
        return cid

    def _free_edge(self, x1: float, y1: float, x2: float, y2: float, kind: str) -> None:
        style = EDGE_BASE + EDGES[kind][0]
        self.cells.append(
            f'<mxCell id="{self._id("le")}" value="" style={quoteattr(style)} edge="1" parent="1">'
            f'<mxGeometry relative="1" as="geometry"><mxPoint x="{x1}" y="{y1}" as="sourcePoint"/>'
            f'<mxPoint x="{x2}" y="{y2}" as="targetPoint"/></mxGeometry></mxCell>'
        )

    def legend(self, y: float, edges: list[str], themes: list[str]) -> None:
        x0, w = 20, self.width - 40
        self.height = int(y + 104 + 34)
        self.zone(self._id("lg"), x0, y, w, 104, tr("Legend", "凡例"), "plain")
        col = min(240, (w - 90) // max(len(edges), 1))
        for i, kind in enumerate(edges):
            cx = x0 + 70 + i * col
            self._free_edge(cx, y + 42, cx + 50, y + 42, kind)
            self.vertex(self._id("lt"), cx + 56, y + 33, col - 60, 18, h(tr(*EDGES[kind][1:])), f"text;html=1;align=left;verticalAlign=middle;fontSize=11;fontColor=#323130;{FONT}")
        col = 160
        for i, theme in enumerate(themes):
            fill, stroke = THEMES[theme]
            cx = x0 + 70 + i * col
            self.vertex(self._id("lz"), cx, y + 68, 26, 18, "", f"rounded=1;fillColor={fill};strokeColor={stroke};strokeWidth=1.6;")
            self.vertex(self._id("lt"), cx + 32, y + 68, col - 36, 18, h(tr(*THEME_LABELS[theme])), f"text;html=1;align=left;verticalAlign=middle;fontSize=11;fontColor=#323130;{FONT}")

    def footer(self, text: str | None = None) -> None:
        text = text or tr(
            "Source: infra/*.tf, infra/modules/bank_stamp / Icons: Microsoft Azure Architecture Icons (msicons.com) / Generated by tools/gen_diagrams.py",
            "出典：infra/*.tf, infra/modules/bank_stamp ／ アイコン：Microsoft Azure Architecture Icons（msicons.com）／ 生成：tools/gen_diagrams.py",
        )
        self.vertex(self._id("f"), 20, self.height - 26, self.width - 40, 18, h(text), f"text;html=1;align=right;verticalAlign=middle;fontSize=10;fontColor=#8A8886;{FONT}")

    # ------------------------------------------------------------------ output
    def xml(self) -> str:
        body = "".join(self.cells)
        return (
            f'<mxfile host="gen_diagrams.py"><diagram id="{self.slug}" name={quoteattr(self.title)}>'
            f'<mxGraphModel dx="{self.width}" dy="{self.height}" grid="1" gridSize="10" guides="1" tooltips="1" '
            f'connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{self.width}" '
            f'pageHeight="{self.height}" background="#FFFFFF" math="0" shadow="0"><root><mxCell id="0"/>'
            f'<mxCell id="1" parent="0"/>{body}</root></mxGraphModel></diagram></mxfile>'
        )


def notes_grid(d: Diagram, y: float, items: list[tuple[str, str, str]], cols: int = 3, h_: float = 74) -> float:
    gap = 16
    w = (d.width - 40 - gap * (cols - 1)) / cols
    for i, (title, text, theme) in enumerate(items):
        r, c = divmod(i, cols)
        d.note(i + 1, 20 + c * (w + gap), y + r * (h_ + 12), w, h_, title, text, theme)
    rows = (len(items) + cols - 1) // cols
    return y + rows * (h_ + 12)


# ====================================================================== sequence diagrams (08–12)


def _text_lines(html: str, width: float, px: float = 11) -> int:
    """Rough line count for wrapped label text (CJK glyphs are about twice as wide as Latin ones)."""
    lines = 0
    for seg in re.split(r"<br\s*/?>", html):
        plain = re.sub(r"&[a-z#0-9]+;", "x", re.sub(r"<[^>]+>", "", seg))
        w = sum(px if ord(c) > 0x2E7F else px * 0.54 for c in plain)
        lines += max(1, -(-int(w) // max(int(width), 1)))
    return lines


@dataclass
class _Frame:
    tag: str
    cond: str
    x1: float
    x2: float
    y: float
    parts: list[tuple[float, str]] = field(default_factory=list)
    h: float = 0


class Seq:
    """Sequence-diagram layer on a Diagram: participant heads, lifelines, numbered messages, frames and notes.

    Frames, phase bands and lifelines are inserted behind the heads and messages when finish() is called.
    """

    HEAD_H = 100
    ROW_GAP = 10

    def __init__(self, d: Diagram, top: float, lanes: list[tuple[str, str, str, str | None, str]]) -> None:
        self.d = d
        self.mark = len(d.cells)
        self.colw = (d.width - 40) / len(lanes)
        self.top = top
        self.lanes: dict[str, tuple[float, str]] = {}
        w = min(self.colw - 14, 184)
        for i, (key, title, sub, icon, theme) in enumerate(lanes):
            cx = 20 + self.colw * (i + 0.5)
            d.card(f"ll_{key}", cx - w / 2, top, title, sub, icon, theme, w, self.HEAD_H)
            self.lanes[key] = (cx, theme)
        self.y = top + self.HEAD_H + 22
        self.n = 0
        self.bands: list[tuple[float, str]] = []
        self.frames: list[_Frame] = []
        self.stack: list[_Frame] = []

    def x(self, key: str) -> float:
        return self.lanes[key][0]

    def _badge(self, x: float, y: float, kind: str) -> None:
        color = re.search(r"strokeColor=(#[0-9A-Fa-f]{6})", EDGES[kind][0])
        fill = color.group(1) if color and kind != "reply" else "#3B3B3B"
        style = f"ellipse;whiteSpace=wrap;html=1;fillColor={fill};strokeColor=#FFFFFF;strokeWidth=1.5;fontColor=#FFFFFF;fontStyle=1;fontSize=10;{FONT}"
        self.d.vertex(self.d._id("sb"), x, y, 22, 22, str(self.n), style)

    def _label(self, x: float, y: float, w: float, h_: float, html: str, valign: str = "bottom", align: str = "left") -> None:
        style = f"text;html=1;whiteSpace=wrap;align={align};verticalAlign={valign};fontSize=11;fontColor=#1B1B1B;spacing=0;{FONT}"
        self.d.vertex(self.d._id("sl"), x, y, w, h_, f'<span style="background-color:#FFFFFF;">{html}</span>', style)

    def phase(self, text: str) -> None:
        self.bands.append((self.y, text))
        self.y += 38

    def msg(self, src: str, dst: str, html: str, kind: str = "flow") -> None:
        """Numbered message between two lifelines; the label sits above the arrow next to its number."""
        self.n += 1
        x1, x2 = self.x(src), self.x(dst)
        left, right = min(x1, x2), max(x1, x2)
        lw = right - left - 40
        lh = 15 * _text_lines(html, lw)
        y = self.y + max(lh, 22) + 4
        bx = x1 + 6 if x1 < x2 else x1 - 28
        self._badge(bx, y - 26, kind)
        tx = left + (34 if x1 < x2 else 8)
        self._label(tx, y - lh - 3, lw, lh, html)
        self.d._free_edge(x1, y, x2, y, kind)
        self.y = y + self.ROW_GAP

    def self_msg(self, key: str, html: str, kind: str = "flow", width: float | None = None) -> None:
        """Numbered call on a single lifeline (local processing); the label is to the right of the loop."""
        self.n += 1
        x = self.x(key)
        lw = min(width or self.colw * 1.7, self.d.width - 30 - (x + 60))
        lh = 15 * _text_lines(html, lw)
        y = self.y + 4
        style = EDGE_BASE + EDGES[kind][0]
        self.d.cells.append(
            f'<mxCell id="{self.d._id("ss")}" value="" style={quoteattr(style)} edge="1" parent="1">'
            f'<mxGeometry relative="1" as="geometry"><mxPoint x="{x}" y="{y + 4}" as="sourcePoint"/>'
            f'<mxPoint x="{x}" y="{y + 20}" as="targetPoint"/><Array as="points"><mxPoint x="{x + 26}" y="{y + 4}"/>'
            f'<mxPoint x="{x + 26}" y="{y + 20}"/></Array></mxGeometry></mxCell>'
        )
        self._badge(x + 32, y + 1, kind)
        self._label(x + 60, y, lw, max(lh, 24), html, valign="middle")
        self.y = y + max(lh, 24) + self.ROW_GAP + 4

    def note(self, k1: str, k2: str, html: str, theme: str = "plain") -> None:
        x1, x2 = self.x(k1) - self.colw * 0.45, self.x(k2) + self.colw * 0.45
        lh = 15 * _text_lines(html, x2 - x1 - 20) + 12
        self.d.textbox(self.d._id("sn"), x1, self.y, x2 - x1, lh, html, theme)
        self.y += lh + self.ROW_GAP + 2

    def open(self, tag: str, cond: str, k1: str, k2: str) -> None:
        inset = 6 * (len(self.stack) + 1)
        f = _Frame(tag, cond, self.x(k1) - self.colw / 2 + inset, self.x(k2) + self.colw / 2 - inset, self.y)
        self.stack.append(f)
        self.y += 34

    def part(self, cond: str) -> None:
        self.stack[-1].parts.append((self.y, cond))
        self.y += 30

    def close(self) -> None:
        f = self.stack.pop()
        f.h = self.y - f.y + 4
        self.frames.append(f)
        self.y += 14

    def finish(self) -> float:
        """Draws lifelines, bands and frames behind the messages; returns the y below the sequence."""
        assert not self.stack, "unclosed frame"
        bottom = self.y + 6
        d, front = self.d, self.d.cells
        d.cells = []
        for y, text in self.bands:
            d.vertex(
                d._id("sp"),
                20,
                y,
                d.width - 40,
                26,
                f"<b>{text}</b>",
                f"rounded=0;whiteSpace=wrap;html=1;fillColor=#F3F2F1;strokeColor=none;fontSize=12;fontColor=#323130;align=left;spacingLeft=12;verticalAlign=middle;{FONT}",
            )
        for cx, theme in self.lanes.values():
            stroke = THEMES[theme][1]
            style = f"endArrow=none;html=1;dashed=1;dashPattern=4 4;strokeWidth=1.4;strokeColor={stroke};opacity=70;"
            d.cells.append(
                f'<mxCell id="{d._id("lf")}" value="" style={quoteattr(style)} edge="1" parent="1">'
                f'<mxGeometry relative="1" as="geometry"><mxPoint x="{cx}" y="{self.top + self.HEAD_H}" as="sourcePoint"/>'
                f'<mxPoint x="{cx}" y="{bottom}" as="targetPoint"/></mxGeometry></mxCell>'
            )
        for f in self.frames:
            d.vertex(d._id("fr"), f.x1, f.y, f.x2 - f.x1, f.h, "", "rounded=0;html=1;fillColor=none;strokeColor=#605E5C;strokeWidth=1.2;")
            d.vertex(
                d._id("ft"),
                f.x1,
                f.y,
                58,
                22,
                f"<b>{f.tag}</b>",
                f"shape=card;size=8;flipH=1;flipV=1;whiteSpace=wrap;html=1;fillColor=#605E5C;strokeColor=#605E5C;fontColor=#FFFFFF;fontSize=11;{FONT}",
            )
            self._label(f.x1 + 66, f.y + 2, f.x2 - f.x1 - 76, 20, f"<i>[{f.cond}]</i>", valign="middle")
            for py, cond in f.parts:
                d.cells.append(
                    f'<mxCell id="{d._id("fd")}" value="" style="endArrow=none;html=1;dashed=1;strokeColor=#605E5C;strokeWidth=1.2;" edge="1" parent="1">'
                    f'<mxGeometry relative="1" as="geometry"><mxPoint x="{f.x1}" y="{py + 4}" as="sourcePoint"/>'
                    f'<mxPoint x="{f.x2}" y="{py + 4}" as="targetPoint"/></mxGeometry></mxCell>'
                )
                self._label(f.x1 + 10, py + 6, f.x2 - f.x1 - 20, 20, f"<i>[{cond}]</i>", valign="middle")
        back = d.cells
        d.cells = front[: self.mark] + back + front[self.mark :]
        return bottom + 14


# ====================================================================== 01 overview


def overview() -> Diagram:
    d = Diagram(
        "01-overview",
        tr("01 Overview — Migration and resilience validation factory (Azure Japan East)", "01 全体概要 ― 移行・レジリエンス検証ファクトリー（Azure Japan East）"),
        tr(
            "Self-contained validation environments per bank (bank_stamp ×2) and a federation scope that only receives approved metrics. No path to production payments.",
            "銀行ごとに閉じた検証環境（bank_stamp ×2）と、許可された指標だけを受け取る連合スコープ。本番決済への経路はない。",
        ),
        1720,
        1430,
    )
    d.header()

    d.zone("gh", 20, 90, 250, 300, tr("GitHub (synthetic data only)", "GitHub（合成データのみ）"), "github", "github")
    d.card("gh_ci", 45, 135, "ci / lint / security", tr("tests, IaC, CodeQL, scans", "テスト・IaC・CodeQL・スキャン"), "github", "github", 200)
    d.card("gh_cd", 45, 265, "deploy / eval / kit-release", tr("OIDC (no secrets), provenance", "OIDC（秘密なし）・来歴証明"), "github", "github", 200)

    d.zone("entra", 20, 410, 250, 330, "Microsoft Entra ID", "entra", "entra-id")
    d.card("users", 45, 455, tr("Requester / approver", "申請者 / 承認者"), tr("App roles, separation of duties", "アプリロール・職務分離"), "users", "entra", 200)
    d.card("app", 45, 590, tr("App registration factory", "アプリ登録 factory"), tr("App roles, Easy Auth", "アプリロール・Easy Auth"), "app-registration", "entra", 200)

    d.zone("prod", 20, 770, 250, 110, tr("Production payment system", "本番決済システム"), "deny", dashed=True)
    d.vertex(
        "prod_t",
        35,
        805,
        220,
        60,
        tr("<b>No</b> route, credential<br>or API at all (HG-AUTH)", "経路・資格情報・API は<br><b>一切持たない</b>（HG-AUTH）"),
        f"text;html=1;align=center;verticalAlign=middle;fontSize=12;fontColor=#C62828;{FONT}",
    )

    d.zone(
        "rg",
        295,
        90,
        1405,
        1000,
        tr("Azure subscription / rg-<env> (Japan East, resources in in-country regions only)", "Azure サブスクリプション ／ rg-<env>（Japan East・リソースはすべて国内リージョン）"),
        "azure",
        "resource-group",
    )
    d.zone(
        "vnet",
        315,
        140,
        1035,
        800,
        tr("VNet 10.60.0.0/16 / Container Apps environment cae-<env> (snet-cae, Internet egress denied)", "VNet 10.60.0.0/16 ／ Container Apps 環境 cae-<env>（snet-cae・Internet 向け egress 拒否）"),
        "net",
        "vnet",
    )

    for key, x, theme, label in (
        ("a", 335, "bank_a", tr("Bank-A scope (bank_stamp)", "Bank-A 銀行スコープ（bank_stamp）")),
        ("b", 680, "bank_b", tr("Bank-B scope (bank_stamp)", "Bank-B 銀行スコープ（bank_stamp）")),
    ):
        d.zone(f"bank_{key}", x, 190, 325, 500, label, theme)
        c1, c2 = x + 15, x + 170
        d.card(f"portal_{key}", c1, 245, tr("Portal", "ポータル"), tr("External ingress, Easy Auth", "外部 ingress・Easy Auth"), "container-apps", theme, 140)
        d.card(f"queue_{key}", c2, 245, "Queue runs", tr("Run requests", "実行要求"), "storage-queue", theme, 140)
        d.card(f"oracle_{key}", c1, 355, tr("Oracle", "オラクル"), tr("Separate image, internal", "別イメージ・内部 ingress"), "container-apps", theme, 140)
        d.card(f"worker_{key}", c2, 355, tr("Worker Job", "ワーカー Job"), tr("KEDA event-driven", "KEDA イベント起動"), "container-apps", theme, 140)
        d.card(f"sql_{key}", c1, 465, "Azure SQL", tr("Entra-only, per bank", "Entra 専用・銀行専用"), "sql-database", theme, 140)
        d.card(f"blob_{key}", c2, 465, tr("Storage (Blob)", "Storage（Blob）"), "assets / runs / evidence", "storage-account", theme, 140)
        d.card(f"kv_{key}", c1, 575, "Key Vault", tr("EC P-256 signing key", "EC P-256 署名鍵"), "key-vault", theme, 140)
        d.card(f"mi_{key}", c2, 575, tr("Managed identities", "マネージド ID"), tr("app / oracle separated", "app / oracle を分離"), "managed-identity", theme, 140)
        d.edge(f"portal_{key}", f"queue_{key}", "", "flow")
        d.edge(f"queue_{key}", f"worker_{key}", "", "flow")
        d.edge(f"worker_{key}", f"oracle_{key}", tr("verdict", "判定"), "flow")

    d.zone("fed", 1025, 190, 305, 500, tr("Federation scope (federation.tf)", "連合スコープ（federation.tf）"), "fed")
    d.card("fed_portal", 1040, 245, tr("Federation portal", "連合ポータル"), tr("Readiness, CAB approval", "準備度・CAB 承認"), "container-apps", "fed", 130)
    d.card("fed_mon", 1185, 245, tr("Monitoring engine", "監視エンジン"), tr("Deterministic, 1 replica", "決定論・1 レプリカ"), "container-apps", "fed", 130)
    d.card("fed_sql", 1112, 410, tr("Federation SQL", "連合 SQL"), tr("S1, Entra-only", "S1・Entra 専用"), "sql-database", "fed", 130)
    d.card("fed_mi", 1112, 560, "id-fed", tr("Verifies with public keys", "公開鍵で検証のみ"), "managed-identity", "fed", 130)
    d.edge("fed_portal", "fed_sql", "", "flow", exit=(0.5, 1), entry=(0.25, 0))
    d.edge("fed_mon", "fed_sql", "", "flow", exit=(0.5, 1), entry=(0.75, 0))

    d.zone("ops", 335, 710, 620, 210, tr("Evaluation / operations Jobs (manual, defined in IaC)", "評価・運用 Job（手動起動・IaC 定義）"), "obs")
    d.card("eval", 360, 760, tr("Evaluation Job", "評価 Job"), tr("oracle image, id-eval", "oracle イメージ・id-eval"), "container-apps", "obs", 170)
    d.card("opsjob", 555, 760, tr("Operations Jobs", "運用 Job"), tr("Cross-bank probe, restore check", "越境プローブ・復元検査"), "container-apps", "obs", 170)
    d.card("ops_st", 750, 760, "ops Storage", tr("eval-results (evidence)", "eval-results（証跡）"), "storage-account", "obs", 170)
    d.edge("eval", "ops_st", "", "data", exit=(0.5, 1), entry=(0.5, 1), points=[(445, 880), (835, 880)])

    d.zone("netz", 975, 710, 355, 210, tr("Private networking", "閉域ネットワーク"), "net")
    d.card("nsg", 990, 760, "NSG", tr("Internet egress denied", "Internet egress 拒否"), "nsg", "net", 155)
    d.card("pe", 1160, 760, "Private Endpoint ×11", "Private DNS ×7", "private-endpoint", "net", 155)

    d.zone("aiz", 1370, 140, 310, 190, tr("Azure AI Services (Japan East)", "Azure AI Services（Japan East）"), "ai")
    d.chip(
        "ai",
        1390,
        182,
        "ais-&lt;env&gt;",
        tr("gpt-6.3-astra, APAC Data Zone<br>in-country mode: gpt-4.1-mini", "gpt-6.3-astra・APAC Data Zone<br>国内限定時：gpt-4.1-mini"),
        "azure-openai",
        "ai",
        270,
        62,
    )
    d.chip(
        "aigw",
        1390,
        256,
        tr("Opt-in: AI gateway, Defender, Prompt Shields, hosted A1/A2/A5", "オプトイン：AI ゲートウェイ・Defender・Prompt Shields・ホステッド A1/A2/A5"),
        tr("AI_GATEWAY / DEFENDER_FOR_AI / MODEL_GUARDRAILS / AGENT_HOST (off by default)", "AI_GATEWAY / DEFENDER_FOR_AI / MODEL_GUARDRAILS / AGENT_HOST（既定は無効）"),
        None,
        "ai",
        270,
        58,
        dashed=True,
    )
    d.zone("acrz", 1370, 350, 310, 150, tr("Container registry", "コンテナー レジストリ"), "shared")
    d.card("acr", 1390, 392, "ACR", tr("app / oracle images, admin disabled", "app / oracle の 2 イメージ・管理者無効"), "container-registry", "shared", 270)
    d.zone("obs", 1370, 520, 310, 400, tr("Monitoring / cost (monitoring.tf)", "監視・コスト（monitoring.tf）"), "obs")
    d.card("appi", 1385, 565, "App Insights", tr("Local auth disabled", "ローカル認証無効"), "app-insights", "obs", 135)
    d.card("law", 1530, 565, "Log Analytics", tr("30-day retention", "30 日保持"), "log-analytics", "obs", 135)
    d.card("alerts", 1385, 685, tr("Log alerts", "ログ アラート"), tr("Hold / denied ops", "Hold / 拒否操作"), "alerts", "obs", 135)
    d.card("wb", 1530, 685, "Workbook", tr("Ops dashboard", "運用ダッシュボード"), "workbooks", "obs", 135)
    d.card("budget", 1385, 805, tr("Budget", "予算"), tr("80% actual, 100% forecast", "80% 実績・100% 予測"), "cost-management", "obs", 135)
    d.card("ag", 1530, 805, "Action Group", tr("Email to requester", "申請者へメール"), "monitor", "obs", 135)
    d.edge("appi", "law", "", "telemetry")
    d.edge("law", "wb", "", "telemetry")
    d.edge("appi", "alerts", "", "telemetry")

    d.zone("gov", 315, 960, 1365, 110, tr("Governance (Azure Policy, RG scope)", "ガバナンス（Azure Policy・RG スコープ）"), "deny", "policy")
    d.chip("pol1", 340, 1000, "Allowed locations", tr("All resources limited to approved in-country regions", "全リソースを承認済みの国内リージョンに限定"), "policy", "deny", 440)
    d.chip(
        "pol2",
        800,
        1000,
        tr("Deny Global model deployments", "Deny Global モデル デプロイ"),
        tr("Data Zone for synthetic data only; in-country mode denies it too", "Data Zone は合成データのみ。国内限定時は Data Zone も拒否"),
        "policy",
        "deny",
        520,
    )

    # cross-zone flows
    d.edge("users", "bank_a", tr("Easy Auth sign-in", "Easy Auth サインイン"), "auth", exit=(1, 0.5), entry=(0, 0.63))
    d.edge("portal_a", "fed_portal", tr("Signed receipts, metric windows", "署名付きレシート・指標窓"), "receipt", exit=(0.5, 0), entry=(0.3, 0), points=[(420, 230), (1079, 230)])
    d.edge("portal_b", "fed_portal", "", "receipt", exit=(0.5, 0), entry=(0.3, 0), points=[(765, 230), (1079, 230)])
    d.edge("vnet", "ai", tr("inference", "推論"), "ai", exit=(1, 0.115), entry=(0, 0.5))
    d.edge("acr", "vnet", tr("AcrPull (MI)", "AcrPull（MI）"), "deploy", exit=(0, 0.5), entry=(1, 0.37))
    d.edge("vnet", "appi", tr("OTel, logs", "OTel・ログ"), "telemetry", exit=(1, 0.589), entry=(0, 0.5))
    d.edge("gh_cd", "acr", tr("azd deploy (OIDC) → remoteBuild", "azd deploy（OIDC）→ remoteBuild"), "deploy", exit=(0.85, 0), entry=(1, 0.5), points=[(215, 78), (1692, 78), (1692, 438)])
    d.edge("gh_cd", "eval", tr("Job start only", "Job 起動のみ"), "deploy", exit=(1, 0.7), entry=(0, 0.5), points=[(283, 330), (283, 806)])
    d.edge("bank_a", "prod_t", tr("no connection", "接続なし"), "deny", exit=(0, 0.9), entry=(1, 0.5))

    d.badge(1, 645, 180, "bank_a")
    d.badge(2, 1316, 180, "fed")
    d.badge(3, 1316, 700, "net")
    d.badge(4, 1666, 950, "deny")
    d.badge(5, 232, 96, "github")
    d.badge(6, 256, 760, "deny")

    y = notes_grid(
        d,
        1110,
        [
            (
                tr("Bank stamps (bank_stamp × 2)", "銀行スタンプ（bank_stamp × 2）"),
                tr(
                    "SQL, Storage, Queue, Key Vault and managed identities are isolated per bank. Source records and detailed evidence stay inside the bank.",
                    "SQL・Storage・Queue・Key Vault・マネージド ID を銀行ごとに分離。原記録と詳細証跡は銀行内に留まる。",
                ),
                "bank_a",
            ),
            (
                tr("Federation scope", "連合スコープ"),
                tr(
                    "Accepts only signed receipts and approved metrics from bank portals; records readiness, CAB approval and monitoring results.",
                    "銀行ポータルから届く署名付きレシートと許可済み指標だけを受理し、準備度・CAB 承認・監視結果を記録。",
                ),
                "fed",
            ),
            (
                tr("Private networking", "閉域ネットワーク"),
                tr(
                    "The whole data plane goes through Private Endpoints. The NSG denies Internet egress other than required service tags.",
                    "データ面はすべて Private Endpoint 経由。NSG がサービスタグ以外の Internet 向け egress を拒否。",
                ),
                "net",
            ),
            (
                tr("In-country processing guardrails", "国内処理のガードレール"),
                tr(
                    "Policy restricts resources to in-country regions and denies Global model deployments. By default, inference may run anywhere in the APAC data zone, for synthetic data only. In-country mode denies Data Zone too.",
                    "Policy でリソースを国内リージョンに限定し、Global のモデル デプロイを拒否。既定の推論は APAC データゾーン内で、合成データのみ。国内限定時は Data Zone も拒否。",
                ),
                "deny",
            ),
            (
                tr("Secretless CI/CD", "秘密を置かない CI/CD"),
                tr(
                    "GitHub Actions exchanges OIDC tokens for a UAMI. The kit and images are distributed with attested build provenance.",
                    "GitHub Actions は OIDC で UAMI に交換。キットとイメージはビルド来歴を証明して配布。",
                ),
                "github",
            ),
            (
                tr("Zero production access", "本番権限ゼロ"),
                tr(
                    "No connection, credential or cutover API to production payments. Drills run only in sim-* environments within a SimPermit issued by someone other than the requester.",
                    "本番決済への接続・資格情報・切替 API は作らない。訓練は、申請者以外が発行した SimPermit の範囲内で sim-* 環境だけ。",
                ),
                "deny",
            ),
        ],
    )
    d.legend(y + 6, ["flow", "receipt", "auth", "ai", "telemetry", "deploy", "deny"], ["github", "entra", "bank_a", "bank_b", "fed", "shared", "obs", "ai", "net", "deny"])
    d.footer()
    return d


# ====================================================================== 02 bank stamp


def bank_stamp() -> Diagram:
    d = Diagram(
        "02-bank-stamp",
        tr("02 Bank stamp — modules/bank_stamp (Bank-A shown; Bank-B is identical)", "02 銀行スタンプ詳細 ― modules/bank_stamp（Bank-A の例。Bank-B も同じ構成）"),
        tr(
            "One bank = its own SQL, Storage, Key Vault, identities and compute. Only the bank's data-plane identity reaches its data.",
            "1 銀行 = 独立した SQL・Storage・Key Vault・ID・コンピュート。銀行のデータ面 ID だけが自行のデータに届く。",
        ),
        1560,
        1250,
    )
    d.header()

    d.card("user", 40, 130, tr("Bank staff", "銀行の担当者"), "Bank.bank-a.Operator / Auditor / ResilienceLead", "users", "entra", 175)
    d.card("entra", 40, 290, "Entra ID", tr("Easy Auth, token validation", "Easy Auth・トークン検証"), "entra-id", "entra", 175)
    d.card("evalj", 40, 450, tr("Evaluation Job (id-eval)", "評価 Job（id-eval）"), "Bank.bank-a.Reader", "container-apps", "obs", 175)

    d.zone("stamp", 240, 90, 960, 830, tr("Bank-A stamp (for_each = var.banks: bank-a / bank-b)", "Bank-A 銀行スタンプ（for_each = var.banks：bank-a / bank-b）"), "bank_a")
    d.zone("compute", 260, 140, 440, 450, tr("Compute (in the Container Apps environment)", "コンピュート（Container Apps 環境内）"), "azure", "container-apps-env")
    d.card("miapp", 280, 190, "id-bank-a-app", tr("UAMI shared by portal and worker", "ポータル・ワーカー共通の UAMI"), "managed-identity", "shared", 190, 100)
    d.card(
        "portal",
        490,
        190,
        tr("Portal", "ポータル"),
        tr("ca-&lt;env&gt;-bank-a-portal<br>External ingress, Easy Auth, 1–3", "ca-&lt;env&gt;-bank-a-portal<br>外部 ingress・Easy Auth・1〜3"),
        "container-apps",
        "bank_a",
        190,
        100,
    )
    d.card(
        "worker",
        490,
        330,
        tr("Worker Job", "ワーカー Job"),
        tr("caj-banka-worker-…<br>Event (azure-queue, length 1)", "caj-banka-worker-…<br>Event（azure-queue・長さ 1）"),
        "container-apps",
        "bank_a",
        190,
        100,
    )
    d.card("mior", 280, 460, "id-bank-a-oracle", tr("Oracle-only UAMI", "オラクル専用の UAMI"), "managed-identity", "shared", 190, 100)
    d.card(
        "oracle",
        490,
        460,
        tr("Oracle", "オラクル"),
        tr("ca-&lt;env&gt;-bank-a-oracle<br>Internal ingress, oracle image", "ca-&lt;env&gt;-bank-a-oracle<br>内部 ingress・oracle イメージ"),
        "container-apps",
        "bank_a",
        190,
        100,
    )
    d.edge("miapp", "portal", "", "auth")
    d.edge("mior", "oracle", "", "auth")

    d.zone("data", 720, 140, 460, 450, tr("Data (stays inside the bank)", "データ（銀行内に閉じる）"), "azure")
    d.card(
        "sql",
        740,
        190,
        "Azure SQL",
        tr("sql-&lt;env&gt;-bank-a / DB bank-a (Basic)<br>Entra-only, public access off", "sql-&lt;env&gt;-bank-a ／ DB bank-a（Basic）<br>Entra 専用・公開無効"),
        "sql-database",
        "bank_a",
        200,
        100,
    )
    d.card(
        "st",
        960,
        190,
        tr("Storage (Blob)", "Storage（Blob）"),
        tr("assets / runs / evidence<br>Shared key off, versioning", "assets / runs / evidence<br>共有キー無効・バージョニング"),
        "storage-account",
        "bank_a",
        200,
        100,
    )
    d.card("q", 740, 330, "Queue runs", tr("Run requests (same Storage)", "実行要求（同じ Storage 内）"), "storage-queue", "bank_a", 200, 100)
    d.card(
        "kv",
        960,
        330,
        "Key Vault",
        tr("RBAC, EC P-256 (created via ARM)<br>evidence-signing / receipt-signing", "RBAC・EC P-256（ARM で作成）<br>evidence-signing / receipt-signing"),
        "key-vault",
        "bank_a",
        200,
        100,
    )
    d.chip(
        "diag",
        740,
        470,
        tr("Diagnostic settings → Log Analytics", "診断設定 → Log Analytics"),
        tr("KV AuditEvent / Blob Read, Write, Delete / SQL SecurityAuditEvents, Errors", "KV AuditEvent ／ Blob Read・Write・Delete ／ SQL SecurityAuditEvents・Errors"),
        "diagnostics",
        "obs",
        420,
        90,
    )

    d.zone("pez", 260, 610, 920, 110, tr("snet-pe (Private Endpoints + Private DNS zones)", "snet-pe（Private Endpoint ＋ Private DNS ゾーン）"), "net", "private-endpoint")
    for i, name in enumerate(["pe-sql-bank-a", "pe-st-bank-a-blob", "pe-st-bank-a-queue", "pe-kv-bank-a"]):
        d.chip(f"pe{i}", 280 + i * 225, 652, name, "privatelink.*", "private-endpoint", "net", 210, 52)

    d.table(
        "rbac",
        260,
        740,
        920,
        165,
        tr("Role assignments in the bank stamp (RBAC)", "銀行スタンプ内のロール割り当て（RBAC）"),
        [tr("Identity", "ID"), tr("Scope", "スコープ"), tr("Role", "ロール")],
        [
            ["id-bank-a-app", tr("Blob containers assets / runs / evidence", "Blob コンテナー assets / runs / evidence"), "Storage Blob Data Contributor"],
            ["id-bank-a-app", "Queue runs", "Queue Data Message Sender / Processor / Reader"],
            ["id-bank-a-app", "Key Vault", tr("Key Vault Crypto User (signing)", "Key Vault Crypto User（署名）")],
            ["id-bank-a-app", tr("Worker Job / SQL server", "ワーカー Job ／ SQL サーバー"), tr("Container Apps Jobs Operator / Entra admin", "Container Apps Jobs Operator ／ Entra 管理者")],
            [
                tr("id-fed (federation)", "id-fed（連合）"),
                tr("receipt-signing key only", "receipt-signing 鍵だけ"),
                tr("Key Vault Crypto Service Encryption User (verify only)", "Key Vault Crypto Service Encryption User（検証のみ）"),
            ],
            [tr("Deployer", "デプロイ担当"), tr("Storage account", "Storage アカウント"), "Storage Blob Data Reader"],
        ],
        "shared",
    )

    d.card("fed", 1250, 150, tr("Federation portal", "連合ポータル"), tr("Accepted as Ingest.bank-a", "Ingest.bank-a で受理"), "container-apps", "fed", 270, 96)
    d.card("fedmi", 1250, 290, "id-fed", tr("Reads receipt public key only", "receipt 公開鍵の参照のみ"), "managed-identity", "fed", 270, 96)
    d.card("ai", 1250, 430, "AI Services", "Cognitive Services OpenAI User", "azure-openai", "ai", 270, 96)
    d.card("law", 1250, 570, "Log Analytics / App Insights", tr("Diagnostic logs, OTel", "診断ログ・OTel"), "log-analytics", "obs", 270, 96)
    d.card(
        "bankb",
        1250,
        760,
        tr("Bank-B stamp", "Bank-B 銀行スタンプ"),
        tr("Same layout, separate resources<br>Cross-bank access denied (checked by probe-a)", "同構成・別リソース<br>越境アクセスは拒否（probe-a で確認）"),
        "resource-group",
        "bank_b",
        270,
        100,
    )

    d.edge("user", "portal", tr("sign-in", "サインイン"), "auth", exit=(1, 0.3), entry=(0.2, 0), points=[(228, 158), (228, 128), (528, 128)])
    d.edge("entra", "compute", tr("token validation", "トークン検証"), "auth", exit=(1, 0.5), entry=(0, 0.42))
    d.edge("portal", "q", tr("① run request", "① 実行要求"), "data", exit=(1, 0.5), entry=(0.5, 0), points=[(710, 240), (710, 312), (840, 312)])
    d.edge("q", "worker", tr("② KEDA trigger (MI)", "② KEDA 起動（MI）"), "flow", exit=(0, 0.5), entry=(1, 0.5))
    d.edge("worker", "oracle", tr("③ verdict request", "③ 判定依頼"), "flow", exit=(0.5, 1), entry=(0.5, 0))
    d.edge("worker", "data", tr("④ read/write, sign (MI)", "④ 読み書き・署名（MI）"), "data", exit=(1, 0.8), entry=(0, 0.7))
    d.edge("evalj", "oracle", tr("evaluation (Easy Auth allowed)", "評価（Easy Auth 許可済み）"), "flow", exit=(1, 0.5), entry=(0.5, 1), points=[(230, 498), (230, 578), (585, 578)])
    d.edge("data", "pez", "Private Link", "data", exit=(0.5, 1), entry=(0.83, 0))
    d.edge("portal", "fed", tr("⑤ signed receipts, metric windows", "⑤ 署名付きレシート・指標窓"), "receipt", exit=(0.85, 0), entry=(0, 0.5), points=[(651, 116), (1215, 116), (1215, 198)])
    d.edge("fedmi", "kv", tr("get public key (cannot sign)", "公開鍵の取得（署名不可）"), "auth", exit=(0, 0.5), entry=(1, 0.5))
    d.edge("worker", "ai", tr("A1/A2/A5 inference (PE)", "A1/A2/A5 推論（PE）"), "ai", exit=(0, 0.7), entry=(0, 0.5), points=[(480, 400), (480, 598), (1225, 598), (1225, 478)])
    d.edge("diag", "law", "", "telemetry", exit=(1, 0.5), entry=(0, 0.5))
    d.edge("stamp", "bankb", tr("denied", "拒否"), "deny", exit=(1, 0.868), entry=(0, 0.5))

    d.badge(1, 677, 178, "bank_a")
    d.badge(2, 667, 318, "bank_a")
    d.badge(3, 667, 448, "bank_a")
    d.badge(4, 1147, 178, "bank_a")
    d.badge(5, 1147, 318, "bank_a")
    d.badge(6, 1167, 612, "net")

    y = notes_grid(
        d,
        940,
        [
            (
                tr("Portal", "ポータル"),
                tr(
                    "External ingress + Easy Auth authenticate people; the app checks bank scope and app roles, then sends run requests to the Queue.",
                    "外部 ingress＋Easy Auth で人を認証し、銀行スコープとアプリロールはアプリ側で判定。実行要求を Queue へ送る。",
                ),
                "bank_a",
            ),
            (
                tr("Worker Job", "ワーカー Job"),
                tr("KEDA (azure-queue) watches Queue runs with MI auth and starts one replica per message.", "Queue runs を KEDA（azure-queue）が MI 認証で監視し、1 メッセージ＝1 レプリカで起動。"),
                "bank_a",
            ),
            (
                tr("Independent oracle", "独立オラクル"),
                tr(
                    "Separate image (holds the answers), separate UAMI, internal ingress. Only the bank app MI and the eval MI can call it.",
                    "別イメージ（正解を含む）・別 UAMI・内部 ingress。呼べるのは銀行の app MI と eval MI だけ。",
                ),
                "bank_a",
            ),
            (
                tr("Data", "データ"),
                tr(
                    "SQL is Entra-only (admin = bank app MI). Storage has shared keys disabled and versioning on for restore drills.",
                    "SQL は Entra 専用（管理者＝銀行 app MI）。Storage は共有キー無効・バージョニングで復元演習に備える。",
                ),
                "bank_a",
            ),
            (
                tr("Keys and signing", "鍵と署名"),
                tr(
                    "EC P-256 keys are created via ARM; key material never leaves the vault. Only the bank signs; federation verifies with the public key.",
                    "EC P-256 鍵を ARM で作成し、鍵素材は Vault 外に出さない。署名は銀行だけ、連合は公開鍵で検証。",
                ),
                "bank_a",
            ),
            (
                tr("Private access and audit", "閉域と監査"),
                tr(
                    "SQL / Blob / Queue / KV are reached through Private Endpoints. Data-plane audit logs are collected in Log Analytics.",
                    "SQL / Blob / Queue / KV は Private Endpoint 経由。データ面の監査ログは Log Analytics に集約。",
                ),
                "net",
            ),
        ],
    )
    d.legend(y + 6, ["flow", "data", "receipt", "auth", "ai", "telemetry", "deny"], ["entra", "bank_a", "bank_b", "fed", "shared", "obs", "ai", "net"])
    d.footer()
    return d


# ====================================================================== 03 federation


def federation() -> Diagram:
    d = Diagram(
        "03-federation",
        tr("03 Federation control plane — federation.tf", "03 連合コントロールプレーン詳細 ― federation.tf"),
        tr(
            "The federation receives only signed receipts and approved metrics. People (PMO, CAB) decide; AI only explains.",
            "連合が受け取るのは、署名付きレシートと許可済み指標だけ。判断は人（PMO・CAB）が行い、AI は説明に限る。",
        ),
        1560,
        1200,
    )
    d.header()

    d.zone("people", 20, 100, 280, 230, tr("People (Entra app roles)", "人（Entra アプリロール）"), "entra", "entra-id")
    d.card("pmo", 40, 140, tr("PMO (requester)", "PMO（申請者）"), tr("Federation.PMO: freezes the target version", "Federation.PMO：対象版を凍結"), "users", "entra", 240, 82)
    d.card("cab", 40, 235, tr("CAB (2 members)", "CAB（2 名）"), tr("Federation.CAB: 2 distinct approvals; hold / reject", "Federation.CAB：別人 2 名の承認・保留・却下"), "users", "entra", 240, 82)
    for key, y, theme in (("a", 360, "bank_a"), ("b", 590, "bank_b")):
        up = key.upper()
        d.zone(f"bank_{key}", 20, y, 280, 205, tr(f"Bank-{up} scope", f"Bank-{up} 銀行スコープ"), theme)
        d.card(
            f"portal_{key}",
            40,
            y + 40,
            tr(f"Bank-{up} portal", f"Bank-{up} ポータル"),
            tr(f"id-bank-{key}-app (Ingest.bank-{key})", f"id-bank-{key}-app（Ingest.bank-{key}）"),
            "container-apps",
            theme,
            240,
            84,
        )
        d.chip(
            f"kv_{key}", 40, y + 136, tr("Key Vault: receipt-signing", "Key Vault：receipt-signing"), tr("Federation reads the public key only", "連合は公開鍵の参照のみ"), "key-vault", theme, 240, 52
        )

    d.zone("fed", 340, 100, 760, 790, tr("Federation control plane (in rg-<env>, same Container Apps environment)", "連合コントロールプレーン（rg-<env> 内・同じ Container Apps 環境）"), "fed")
    d.card(
        "fp",
        380,
        160,
        tr("Federation portal", "連合ポータル"),
        tr(
            "ca-&lt;env&gt;-fed-portal<br>External ingress, Easy Auth, 1–3 replicas<br>Readiness, CAB, receipt intake and verification",
            "ca-&lt;env&gt;-fed-portal<br>外部 ingress・Easy Auth・1〜3 レプリカ<br>準備度・CAB・レシート受理と検証",
        ),
        "container-apps",
        "fed",
        330,
        128,
    )
    d.card(
        "mon",
        380,
        500,
        tr("Monitoring engine", "監視エンジン"),
        tr(
            "ca-&lt;env&gt;-fed-monitor<br>Internal ingress, fixed at 1 replica<br>Rule evaluation (deterministic) → Hold / Unknown",
            "ca-&lt;env&gt;-fed-monitor<br>内部 ingress・1 レプリカ固定<br>規則評価（決定論）→ Hold / Unknown",
        ),
        "container-apps",
        "fed",
        330,
        128,
    )
    d.card("fmi", 770, 160, tr("id-fed (UAMI)", "id-fed（UAMI）"), tr("SQL admin, AI use, reads bank public keys", "SQL 管理者・AI 利用・銀行の公開鍵参照"), "managed-identity", "shared", 290, 96)
    d.card(
        "fsql",
        770,
        300,
        tr("Federation SQL", "連合 SQL"),
        tr("sql-&lt;env&gt;-fed / DB (S1)<br>Entra-only, public access off", "sql-&lt;env&gt;-fed ／ DB（S1）<br>Entra 専用・公開無効"),
        "sql-database",
        "fed",
        290,
        110,
    )
    d.chip("fpe", 770, 430, "pe-sql-fed", tr("snet-pe, privatelink.database", "snet-pe・privatelink.database"), "private-endpoint", "net", 290, 52)
    d.textbox(
        "trust",
        380,
        660,
        680,
        100,
        tr(
            '<b style="color:#D86613;">Acceptance conditions (pinned by Terraform as environment variables)</b><br>'
            "• RECEIPT_TRUST_JSON: receipt-signing key (kid) per bank<br>"
            "• PARTICIPANTS_JSON: participants P-7F3A (Bank-A) / P-2C91 (Bank-B)<br>"
            "• DEPLOYMENT_PROFILE_JSON: in-country regions, permitted model deployment types, approved services",
            '<b style="color:#D86613;">受理条件（Terraform が環境変数で固定）</b><br>'
            "・RECEIPT_TRUST_JSON：銀行ごとの receipt-signing 鍵（kid）<br>"
            "・PARTICIPANTS_JSON：参加者 P-7F3A（Bank-A）／ P-2C91（Bank-B）<br>"
            "・DEPLOYMENT_PROFILE_JSON：国内リージョン・許可したモデルのデプロイ種別・承認済みサービス",
        ),
        "fed",
        fill="#FFFFFF",
    )
    d.textbox(
        "noshare",
        380,
        775,
        680,
        95,
        tr(
            '<b style="color:#C62828;">What never reaches the federation</b><br>Raw transactions, accounts, message bodies, detailed evidence, free text and transaction-derived hashes.<br>'
            "These stay inside each bank stamp under the bank's independent review.",
            '<b style="color:#C62828;">連合に届かないもの</b><br>原取引・口座・電文本文・詳細証跡・自由記述・取引由来のハッシュ。<br>これらは各銀行スタンプ内に保持し、銀行内の独立レビューが責任を持つ。',
        ),
        "deny",
    )

    d.card("ai", 1150, 140, "AI Services", tr("A4: explains monitoring results only (no decisions)", "A4：監視結果の説明だけ（判定しない）"), "azure-openai", "ai", 380, 96)
    d.card("appi", 1150, 290, "App Insights / Log Analytics", tr("Monitoring events (OTel, scalar attributes only)", "監視イベント（OTel・スカラー属性のみ）"), "app-insights", "obs", 380, 96)
    d.card(
        "alert",
        1150,
        440,
        tr("alert-&lt;env&gt;-cutover-hold (Sev1)", "alert-&lt;env&gt;-cutover-hold（Sev1）"),
        tr("Every minute, detects Hold / Unknown in the last 5 min", "1 分毎に直近 5 分の Hold / Unknown を検出"),
        "alerts",
        "obs",
        380,
        96,
    )
    d.card("ag", 1150, 590, "Action Group", tr("ag-&lt;env&gt;-ops → email to requester", "ag-&lt;env&gt;-ops → 申請者へメール"), "monitor", "obs", 380, 96)
    d.card(
        "eval",
        1150,
        740,
        tr("Evaluation Job (id-eval)", "評価 Job（id-eval）"),
        tr("Federation.Reader: checks readiness and approval denial", "Federation.Reader で準備度・承認拒否を検証"),
        "container-apps",
        "obs",
        380,
        96,
    )

    d.edge("pmo", "fp", tr("freeze", "凍結"), "auth", exit=(1, 0.5), entry=(0, 0.2))
    d.edge("cab", "fp", tr("approve", "承認"), "auth", exit=(1, 0.5), entry=(0, 0.55))
    d.edge("portal_a", "fp", tr("signed receipts, metric windows", "署名付きレシート・指標窓"), "receipt", exit=(1, 0.5), entry=(0, 0.85), points=[(355, 442), (355, 269)])
    d.edge("portal_b", "fp", "", "receipt", exit=(1, 0.5), entry=(0, 0.85), points=[(355, 672), (355, 269)])
    d.edge("fp", "fsql", tr("read/write", "読み書き"), "data", exit=(1, 0.75), entry=(0, 0.3))
    d.edge("mon", "fsql", tr("rules, windows", "規則・観測窓"), "data", exit=(1, 0.3), entry=(0, 0.7))
    d.edge("fmi", "fsql", "", "auth", exit=(0.5, 1), entry=(0.5, 0))
    d.edge("fsql", "fpe", "", "data", exit=(0.5, 1), entry=(0.5, 0))
    d.edge("mon", "ai", tr("explain only (A4)", "説明のみ（A4）"), "ai", exit=(1, 0.15), entry=(0, 0.5), points=[(1100, 519), (1100, 188)])
    d.edge("mon", "appi", tr("events", "イベント"), "telemetry", exit=(1, 0.6), entry=(0, 0.5), points=[(1085, 577), (1085, 338)])
    d.edge("appi", "alert", "KQL", "telemetry")
    d.edge("alert", "ag", "", "telemetry")
    d.edge("eval", "fp", tr("verify", "検証"), "auth", exit=(0, 0.5), entry=(0.5, 0), points=[(1125, 788), (1125, 138), (545, 138)])

    d.badge(1, 287, 390, "bank_a")
    d.badge(2, 1047, 648, "fed")
    d.badge(3, 287, 90, "entra")
    d.badge(4, 697, 488, "fed")
    d.badge(5, 1517, 128, "ai")
    d.badge(6, 1047, 288, "fed")

    y = notes_grid(
        d,
        910,
        [
            (
                tr("Only bank portal identities are accepted", "受理するのは銀行ポータル ID だけ"),
                tr(
                    "Accepts only signed receipts and metric windows from bank app MIs holding the Ingest.&lt;bank&gt; role.",
                    "Ingest.&lt;銀行&gt; ロールを持つ銀行の app MI からの、署名付きレシートと指標窓だけを受け付ける。",
                ),
                "bank_a",
            ),
            (
                tr("Signature verification", "署名の検証"),
                tr(
                    "RECEIPT_TRUST_JSON pins each bank's key; receipts are verified with each bank Key Vault's public key. The federation cannot sign.",
                    "RECEIPT_TRUST_JSON で銀行ごとの鍵を固定し、各銀行 Key Vault の公開鍵で検証する。連合は署名できない。",
                ),
                "fed",
            ),
            (
                tr("People decide", "人が判断する"),
                tr(
                    "The PMO freezes the target version and rollback criteria; two distinct CAB members approve. Requester and approvers differ (preprovision rejects the same UPN).",
                    "PMO が対象版とロールバック基準を凍結し、CAB の別人 2 名が承認する。申請者と承認者は別人（preprovision で同一 UPN を拒否）。",
                ),
                "entra",
            ),
            (
                tr("Deterministic monitoring", "監視は決定論"),
                tr(
                    "The monitoring engine is fixed at 1 replica. Rule breaches and missing observations are recorded as Hold / Unknown, never 0 or Pass.",
                    "監視エンジンは 1 レプリカ固定。規則超過や観測途絶は Hold / Unknown として記録し、0 や Pass にしない。",
                ),
                "fed",
            ),
            (
                tr("AI only explains", "AI は説明だけ"),
                tr(
                    "Limited to explaining monitoring results (A4). It takes no part in pass/fail, approval or alert decisions.",
                    "監視結果の説明（A4）に限る。合否・承認・アラートの判定には関与しない。",
                ),
                "ai",
            ),
            (
                tr("Federation SQL", "連合 SQL"),
                tr("Entra-only (admin = id-fed), public network access disabled, reached via Private Endpoint.", "Entra 専用（管理者＝id-fed）・公開ネットワーク無効・Private Endpoint 経由。"),
                "fed",
            ),
        ],
    )
    d.legend(y + 6, ["receipt", "data", "auth", "ai", "telemetry"], ["entra", "bank_a", "bank_b", "fed", "shared", "obs", "ai", "net", "deny"])
    d.footer()
    return d


# ====================================================================== 04 network & security


def network() -> Diagram:
    d = Diagram(
        "04-network-security",
        tr("04 Network and security — private access, egress control, in-country processing (main.tf)", "04 ネットワークとセキュリティ ― 閉域・egress 制御・国内処理（main.tf）"),
        tr(
            "The Container Apps environment is VNet-integrated. The data plane is Private Endpoint only, and the NSG denies Internet egress.",
            "Container Apps 環境は VNet 統合。データ面は Private Endpoint のみで、Internet 向け egress は NSG で拒否する。",
        ),
        1600,
        1200,
    )
    d.header()

    d.card("users", 40, 130, tr("Users", "利用者"), tr("Browser / Azure CLI", "ブラウザ / Azure CLI"), "users", "entra", 230, 92)
    d.card(
        "operator",
        40,
        290,
        tr("Operator IP (optional)", "運用者 IP（任意）"),
        tr("Only when OPERATOR_IP is set<br>IP-allows the data plane", "OPERATOR_IP 指定時のみ<br>データ面を IP 許可"),
        "users",
        "plain",
        230,
        100,
    )
    d.card("internet", 40, 460, "Internet", tr("deny-internet (priority 4000)", "deny-internet（優先度 4000）"), None, "deny", 230, 70)

    d.zone("vnet", 310, 90, 820, 780, tr("VNet vnet-<env> (10.60.0.0/16)", "VNet vnet-<env>（10.60.0.0/16）"), "net", "vnet")
    d.zone("snet_cae", 330, 140, 520, 580, tr("snet-cae 10.60.0.0/23 (delegated to Microsoft.App/environments)", "snet-cae 10.60.0.0/23（Microsoft.App/environments 委任）"), "azure", "subnet")
    d.chip(
        "cae",
        350,
        185,
        tr("Container Apps environment cae-&lt;env&gt;", "Container Apps 環境 cae-&lt;env&gt;"),
        tr("Consumption profile, logs → Log Analytics", "Consumption プロファイル・ログ → Log Analytics"),
        "container-apps-env",
        "net",
        480,
        56,
    )
    d.card(
        "ext",
        350,
        255,
        tr("External ingress", "外部 ingress"),
        tr("Bank-A / B portals, federation portal<br>(Easy Auth)", "Bank-A / B ポータル・連合ポータル<br>（Easy Auth）"),
        "container-apps",
        "bank_a",
        230,
        100,
    )
    d.card("int", 600, 255, tr("Internal ingress", "内部 ingress"), tr("Oracles ×2, monitoring engine", "オラクル ×2・監視エンジン"), "container-apps", "fed", 230, 100)
    d.card(
        "jobs", 350, 370, "Container Apps Jobs", tr("Workers ×2 (Event)<br>eval, probe, restore (Manual)", "ワーカー ×2（Event）<br>eval・probe・restore（Manual）"), "container-apps", "obs", 230, 100
    )
    d.card("nsg", 600, 370, "nsg-cae-&lt;env&gt;", tr("Associated with snet-cae", "snet-cae に関連付け"), "nsg", "deny", 230, 100)
    allow, deny_ = tr("Allow", "許可"), tr("Deny", "拒否")
    d.table(
        "rules",
        350,
        485,
        480,
        222,
        tr("NSG outbound rules (egress_lockdown = true)", "NSG 送信規則（egress_lockdown = true）"),
        [tr("Priority", "優先度"), tr("Destination", "宛先"), tr("Port", "ポート"), tr("Action", "動作")],
        [
            ["100", "MicrosoftContainerRegistry", "443", allow],
            ["110", "AzureFrontDoor.FirstParty", "443", allow],
            ["120", "AzureActiveDirectory", "443", allow],
            ["130", "AzureMonitor", "443", allow],
            ["140", "AzureContainerRegistry", "443", allow],
            ["150", "Storage.JapanEast", "443", allow],
            ["160", tr("AzureResourceManager (Job start)", "AzureResourceManager（Job 起動）"), "443", allow],
            ["170", tr("VirtualNetwork (Private Endpoints)", "VirtualNetwork（Private Endpoint）"), "*", allow],
            ["180", tr("Environment static IP (bank→fed)", "環境の静的 IP（銀行→連合）"), "443", allow],
            ['<b style="color:#C62828;">4000</b>', '<b style="color:#C62828;">Internet</b>', "*", f'<b style="color:#C62828;">{deny_}</b>'],
        ],
        "deny",
    )

    d.zone("snet_pe", 870, 140, 240, 580, "snet-pe 10.60.2.0/24", "azure", "private-endpoint")
    for i, (name, sub) in enumerate(
        [
            ("pe-sql-bank-a / -b", tr("+ pe-sql-fed", "＋ pe-sql-fed")),
            ("pe-st-bank-a-blob", tr("/ -queue", "／ -queue")),
            ("pe-st-bank-b-blob", tr("/ -queue", "／ -queue")),
            ("pe-kv-bank-a / -b", "Key Vault"),
            ("pe-ais-&lt;env&gt;", "AI Services"),
            ("pe-st-ops-blob", "ops Storage"),
        ]
    ):
        d.chip(f"pe{i}", 885, 185 + i * 86, name, sub, "private-endpoint", "net", 210, 62)

    d.chip(
        "dns",
        330,
        745,
        tr("Private DNS zones ×7 (VNet links)", "Private DNS ゾーン ×7（VNet リンク）"),
        tr(
            "privatelink.{blob, queue}.core.windows.net / vaultcore.azure.net / database.windows.net / openai.azure.com / cognitiveservices.azure.com / services.ai.azure.com",
            "privatelink.{blob, queue}.core.windows.net ／ vaultcore.azure.net ／ database.windows.net ／ openai.azure.com ／ cognitiveservices.azure.com ／ services.ai.azure.com",
        ),
        "dns-zone",
        "net",
        780,
        100,
    )

    d.zone("paas", 1160, 90, 420, 580, tr("PaaS (public access off / default Deny)", "PaaS（公開アクセス無効 / 既定 Deny）"), "shared")
    d.chip(
        "sql", 1180, 135, "Azure SQL ×3", tr("Bank A, Bank B, federation / public_network_access = false", "銀行 A・銀行 B・連合 ／ public_network_access = false"), "sql-database", "shared", 380, 70
    )
    d.chip("st", 1180, 220, "Storage ×3", tr("Bank A, Bank B, ops / shared key off, default Deny", "銀行 A・銀行 B・ops ／ 共有キー無効・既定 Deny"), "storage-account", "shared", 380, 70)
    d.chip("kv", 1180, 305, "Key Vault ×2", tr("RBAC authorization, default Deny", "RBAC 認可・既定 Deny"), "key-vault", "shared", 380, 70)
    d.chip("ai", 1180, 390, "AI Services", tr("Local auth off, default Deny", "ローカル認証無効・既定 Deny"), "azure-openai", "ai", 380, 70)
    d.chip(
        "aigw",
        1180,
        475,
        tr("Opt-in AI gateway (APIM StandardV2, AI_GATEWAY)", "オプトイン AI ゲートウェイ（APIM StandardV2・AI_GATEWAY）"),
        tr(
            "snet-apim (delegated) → AI PE; inbound pe-apim + privatelink.azure-api.net; public access off on 2nd provision",
            "snet-apim（委任）→ AI PE、受信は pe-apim ＋ privatelink.azure-api.net、公開アクセスは 2 回目の provision で無効化",
        ),
        None,
        "ai",
        380,
        74,
        dashed=True,
    )
    d.chip(
        "acr",
        1180,
        560,
        tr("Container Registry (no PE)", "Container Registry（PE なし）"),
        tr("Admin off, anonymous pull off, allowed via service tags", "管理者無効・匿名 pull 無効・サービスタグで許可"),
        "container-registry",
        "shared",
        380,
        80,
    )

    d.zone("pol", 1160, 700, 420, 170, tr("Azure Policy (RG scope)", "Azure Policy（RG スコープ）"), "deny", "policy")
    d.chip("pol1", 1180, 745, "Allowed locations", tr("Approved in-country regions only", "承認済みの国内リージョンのみ"), "policy", "deny", 380, 50)
    d.chip(
        "pol2",
        1180,
        805,
        tr("Deny Global deployments", "Deny Global デプロイ"),
        tr("Data Zone: synthetic data only", "Data Zone は合成データのみ"),
        "policy",
        "deny",
        380,
        50,
    )

    d.edge("users", "ext", tr("HTTPS 443 (Easy Auth)", "HTTPS 443（Easy Auth）"), "auth", exit=(1, 0.5), entry=(0, 0.3), points=[(300, 176), (300, 285)])
    d.edge("operator", "paas", tr("IP allow (optional)", "IP 許可（任意）"), "auth", exit=(1, 0.3), entry=(0.5, 0), points=[(278, 320), (278, 72), (1370, 72)])
    d.edge("snet_cae", "internet", tr("Internet egress denied", "Internet 向け egress 拒否"), "deny", exit=(0, 0.6), entry=(1, 0.5))
    d.edge("snet_cae", "snet_pe", "VirtualNetwork", "data", exit=(1, 0.2), entry=(0, 0.2))
    d.edge("snet_pe", "paas", "Private Link", "data", exit=(1, 0.35), entry=(0, 0.35))
    d.edge("dns", "snet_pe", tr("name resolution", "名前解決"), "flow", exit=(0.9, 0), entry=(0.5, 1))
    d.edge("pol", "paas", tr("enforce", "適用"), "rbac", exit=(0.5, 0), entry=(0.5, 1))

    d.badge(1, 1117, 80, "net")
    d.badge(2, 817, 358, "deny")
    d.badge(3, 1097, 130, "net")
    d.badge(4, 1547, 80, "shared")
    d.badge(5, 1547, 690, "deny")
    d.badge(6, 257, 280, "plain")

    y = notes_grid(
        d,
        890,
        [
            (
                tr("VNet integration", "VNet 統合"),
                tr(
                    "The Container Apps environment sits in snet-cae (/23, delegated). Only the portals people use have external ingress.",
                    "Container Apps 環境を snet-cae（/23・委任）に配置。外部 ingress は人が使うポータルだけ。",
                ),
                "net",
            ),
            (
                tr("Egress allow list", "egress の許可リスト"),
                tr(
                    "Only service tags required by Container Apps, the VNet and the environment's own IP are allowed; the rest of the Internet is denied.",
                    "Container Apps の公式要件のサービスタグと VNet・環境自身の IP だけを許可し、残りの Internet は拒否。",
                ),
                "deny",
            ),
            (
                "Private Endpoint ×11",
                tr(
                    "SQL, Blob, Queue, Key Vault and AI connect via snet-pe. DNS resolves through 7 privatelink zones.",
                    "SQL・Blob・Queue・Key Vault・AI を snet-pe 経由で接続。DNS は 7 つの privatelink ゾーンで解決。",
                ),
                "net",
            ),
            (
                tr("PaaS public surface", "PaaS の公開面"),
                tr(
                    "Public network access is off or default Deny. Shared keys and local auth are disabled; only Entra (MI) authorizes.",
                    "公開ネットワーク無効または既定 Deny。共有キー・ローカル認証は無効で、Entra（MI）だけで認可。",
                ),
                "shared",
            ),
            (
                tr("In-country processing (HG-RES)", "国内処理（HG-RES）"),
                tr(
                    "Policy enforces allowed regions; a custom policy denies Global model deployments. Only in-country mode, which also denies Data Zone, meets HG-RES for inference.",
                    "Policy で許可リージョンを強制し、Global のモデル デプロイをカスタム ポリシーで拒否。推論が HG-RES を満たすのは、Data Zone も拒否する国内限定時だけ。",
                ),
                "deny",
            ),
            (
                tr("Operator IP is an exception", "運用者 IP は例外扱い"),
                tr(
                    "IP allow rules are added only when OPERATOR_IP is set. The default is private endpoints only.",
                    "OPERATOR_IP を設定したときだけ IP 許可を追加。既定はプライベート エンドポイントのみ。",
                ),
                "plain",
            ),
        ],
    )
    d.legend(y + 6, ["data", "auth", "flow", "rbac", "deny"], ["entra", "bank_a", "fed", "shared", "obs", "ai", "net", "deny"])
    d.footer()
    return d


# ====================================================================== 05 identity & access


def identity() -> Diagram:
    d = Diagram(
        "05-identity-access",
        tr("05 Identity and access — Entra app roles, managed identities, RBAC (identity.tf)", "05 ID とアクセス ― Entra アプリロール・マネージド ID・RBAC（identity.tf）"),
        tr(
            "People get business permissions through Entra app roles, workloads through UAMIs + Azure RBAC. No credentials are stored, not even in GitHub.",
            "人の権限は Entra アプリロール、ワークロードの権限は UAMI＋Azure RBAC。資格情報は GitHub にも置かない。",
        ),
        1600,
        1130,
    )
    d.header()

    d.zone("entra", 20, 90, 380, 700, "Microsoft Entra ID", "entra", "entra-id")
    d.card(
        "users",
        40,
        135,
        tr("Requester / approver / CAB member #2 / legacy expert", "申請者 / 承認者 / CAB メンバー #2 / レガシー専門家"),
        tr(
            "REQUESTER_UPN, APPROVER_UPN, CAB_MEMBER_UPN all differ; LEGACY_EXPERT_UPN differs from the requester (preprovision)",
            "REQUESTER_UPN・APPROVER_UPN・CAB_MEMBER_UPN はすべて別人。LEGACY_EXPERT_UPN は申請者と別人（preprovision で検査）",
        ),
        "users",
        "entra",
        340,
        96,
    )
    d.card(
        "appreg",
        40,
        250,
        tr("App registration factory", "アプリ登録 factory"),
        tr("api://&lt;client_id&gt;, app role definitions, Easy Auth secret", "api://&lt;client_id&gt;・アプリロール定義・Easy Auth 用シークレット"),
        "app-registration",
        "entra",
        340,
        96,
    )
    d.card(
        "sp",
        40,
        365,
        tr("Service principal", "サービス プリンシパル"),
        tr("Role assignment target, Azure CLI pre-authorized", "ロールの割り当て先・Azure CLI を事前承認"),
        "enterprise-app",
        "entra",
        340,
        96,
    )
    d.card("easy", 40, 480, "Easy Auth allowedApplications", tr("Portal itself, Azure CLI, platform MIs only", "ポータル自身・Azure CLI・プラットフォーム MI のみ"), "entra-id", "entra", 340, 96)
    d.card(
        "fic",
        40,
        595,
        tr("GitHub OIDC federated credential", "GitHub OIDC 連携資格情報"),
        tr(
            "issuer: token.actions.githubusercontent.com<br>subject: repo:&lt;repo&gt;:environment:capstone-&lt;env&gt;",
            "issuer：token.actions.githubusercontent.com<br>subject：repo:&lt;repo&gt;:environment:capstone-&lt;env&gt;",
        ),
        "workload-id",
        "github",
        340,
        110,
    )

    d.table(
        "roles",
        430,
        90,
        520,
        345,
        tr("App roles (business permissions for people and apps)", "アプリロール（人とアプリの業務権限）"),
        [tr("App role", "アプリロール"), tr("Assigned to", "割り当て先")],
        [
            [tr("Bank.&lt;bank&gt;.Operator", "Bank.&lt;銀行&gt;.Operator"), tr("Requester (start runs, share receipts)", "申請者（実行開始・レシート共有）")],
            [tr("Bank.&lt;bank&gt;.ResilienceLead", "Bank.&lt;銀行&gt;.ResilienceLead"), tr("Approver (issue / revoke SimPermit, confirm cleanup)", "承認者（SimPermit の発行・取消、後始末の確認）")],
            [tr("Bank.&lt;bank&gt;.Auditor", "Bank.&lt;銀行&gt;.Auditor"), tr("Approver (accept / reject evidence packages)", "承認者（証跡パッケージの受理／却下）")],
            [tr("Bank.&lt;bank&gt;.Reader", "Bank.&lt;銀行&gt;.Reader"), tr("Bank app MI, eval MI (read)", "銀行 app MI・eval MI（読み取り）")],
            [tr("Ingest.&lt;bank&gt;", "Ingest.&lt;銀行&gt;"), tr("Bank app MI (send receipts, metric windows)", "銀行 app MI（レシート・指標窓の送信）")],
            ["Federation.PMO", tr("Requester (freeze the wave's target version)", "申請者（ウェーブの対象版を凍結）")],
            ["Federation.CAB", tr("Approver + CAB member #2 (2 distinct approvals)", "承認者＋CAB メンバー #2（別人 2 名の承認）")],
            ["Federation.Reader", tr("Requester, approver, eval MI", "申請者・承認者・eval MI")],
            ["Platform.Operator", tr("Requester (platform ops without business approval)", "申請者（業務承認なしの基盤操作）")],
        ],
        "entra",
    )

    d.zone("mi", 430, 450, 520, 340, tr("User-assigned managed identities (UAMI)", "ユーザー割り当てマネージド ID（UAMI）"), "shared", "managed-identity")
    for i, (name, sub, icon) in enumerate(
        [
            (tr("id-&lt;bank&gt;-app ×2", "id-&lt;銀行&gt;-app ×2"), tr("Portal, worker, operations Jobs", "ポータル・ワーカー・運用 Job"), "managed-identity"),
            (tr("id-&lt;bank&gt;-oracle ×2", "id-&lt;銀行&gt;-oracle ×2"), tr("Oracle only (separate ID)", "オラクル専用（別 ID）"), "managed-identity"),
            ("id-fed", tr("Federation portal, monitoring engine", "連合ポータル・監視エンジン"), "managed-identity"),
            ("id-eval", tr("Evaluation Job (oracle image)", "評価 Job（oracle イメージ）"), "managed-identity"),
            ("id-&lt;env&gt;-github", tr("GitHub Actions (OIDC)", "GitHub Actions（OIDC）"), "workload-id"),
            (tr("Deployer", "デプロイ担当"), tr("azd runner (principal_id)", "azd 実行者（principal_id）"), "users"),
        ]
    ):
        r, c = divmod(i, 2)
        d.chip(f"mi{i}", 450 + c * 250, 495 + r * 92, name, sub, icon, "shared", 235, 72)

    bank_app = tr("id-&lt;bank&gt;-app", "id-&lt;銀行&gt;-app")
    deployer = tr("Deployer", "デプロイ担当")
    d.table(
        "rbac",
        980,
        90,
        600,
        700,
        tr("Azure RBAC (permissions on resources)", "Azure RBAC（リソースへの権限）"),
        [tr("Identity", "ID"), tr("Scope", "スコープ"), tr("Role", "ロール")],
        [
            [tr("All MIs (app / oracle / fed / eval)", "全 MI（app / oracle / fed / eval）"), "ACR", "AcrPull"],
            [tr("All MIs", "全 MI"), "App Insights", "Monitoring Metrics Publisher"],
            [bank_app, tr("Own bank Blob containers ×3", "自行 Blob コンテナー ×3"), "Storage Blob Data Contributor"],
            [bank_app, tr("Own bank Queue runs", "自行 Queue runs"), "Queue Data Message Sender / Processor / Reader"],
            [bank_app, tr("Own bank Key Vault", "自行 Key Vault"), "Key Vault Crypto User"],
            [bank_app, tr("Own bank worker Job", "自行ワーカー Job"), "Container Apps Jobs Operator"],
            [bank_app, tr("Own bank SQL server", "自行 SQL サーバー"), tr("Entra admin", "Entra 管理者")],
            [tr("id-&lt;bank&gt;-app, id-fed, id-eval, deployer", "id-&lt;銀行&gt;-app・id-fed・id-eval・デプロイ担当"), "AI Services", "Cognitive Services OpenAI User"],
            ["id-fed", tr("Each bank's receipt-signing key", "各銀行 receipt-signing 鍵"), "Key Vault Crypto Service Encryption User"],
            ["id-fed", tr("Federation SQL server", "連合 SQL サーバー"), tr("Entra admin", "Entra 管理者")],
            ["id-eval", "ops Storage eval-results", "Storage Blob Data Contributor"],
            ["id-&lt;env&gt;-github", "RG", tr("Reader, Container Apps Contributor, Jobs Operator", "Reader・Container Apps Contributor・Jobs Operator")],
            ["id-&lt;env&gt;-github", "ACR", "AcrPush"],
            [deployer, "ACR", "AcrPush"],
            [deployer, tr("Bank Storage, ops Storage", "銀行 Storage・ops Storage"), "Storage Blob Data Reader"],
            [
                f'<b style="color:#C62828;">{tr("(none)", "（なし）")}</b>',
                f'<b style="color:#C62828;">{tr("Other banks' resources", "他の銀行のリソース")}</b>',
                f'<b style="color:#C62828;">{tr("Not assigned = cross-bank access denied", "割り当てない＝越境は拒否")}</b>',
            ],
        ],
        "shared",
    )

    d.edge("users", "roles", tr("assigned", "割り当て"), "auth", exit=(1, 0.5), entry=(0, 0.3))
    d.edge("appreg", "roles", tr("defines", "定義"), "auth", exit=(1, 0.5), entry=(0, 0.6))
    d.edge("mi", "roles", "Ingest / Reader", "auth", exit=(0.5, 0), entry=(0.5, 1))
    d.edge("mi", "rbac", "Azure RBAC", "rbac", exit=(1, 0.5), entry=(0, 0.83))
    d.edge("fic", "mi4", tr("token exchange", "トークン交換"), "auth", exit=(1, 0.5), entry=(0, 0.5))

    d.badge(1, 937, 80, "entra")
    d.badge(2, 367, 125, "entra")
    d.badge(3, 367, 470, "entra")
    d.badge(4, 367, 585, "github")
    d.badge(5, 937, 440, "shared")
    d.badge(6, 1567, 80, "shared")

    y = notes_grid(
        d,
        810,
        [
            (
                tr("Business permissions via app roles", "業務権限はアプリロール"),
                tr(
                    "Bank scope (Bank.&lt;bank&gt;.*) and federation (Federation.*) are separate; the app checks role and bank.",
                    "銀行スコープ（Bank.&lt;銀行&gt;.*）と連合（Federation.*）を分け、アプリ側で役割と銀行を判定する。",
                ),
                "entra",
            ),
            (
                tr("Separation of duties", "職務分離"),
                tr(
                    "Requester, approver and the second CAB member are different people (same UPN fails preprovision). Human-only actions refuse agent / app identities even if a role is mis-assigned.",
                    "申請者・承認者・2 人目の CAB メンバーは別の人（同じ UPN なら preprovision が失敗）。人だけの操作は、ロールを誤って割り当てられたエージェント・アプリ ID も拒否する。",
                ),
                "entra",
            ),
            (
                tr("Easy Auth caller restriction", "Easy Auth の呼び出し元制限"),
                tr("Tokens are accepted only from the portal itself, Azure CLI and platform MIs.", "トークンを受け付けるのはポータル自身・Azure CLI・プラットフォーム MI だけ。"),
                "entra",
            ),
            (
                tr("No secrets in GitHub", "GitHub に秘密を置かない"),
                tr(
                    "A federated OIDC credential exchanges for id-github. The subject is limited to the capstone-&lt;env&gt; environment.",
                    "OIDC 連携資格情報で id-github に交換。subject は環境 capstone-&lt;env&gt; に限定。",
                ),
                "github",
            ),
            (
                tr("Separate workload identities", "ワークロード ID の分離"),
                tr("One UAMI per bank and role; the oracle runs under a different identity from the agents.", "銀行ごと・役割ごとに UAMI を分け、オラクルはエージェントと別 ID で動く。"),
                "shared",
            ),
            (
                tr("Least-privilege RBAC", "最小権限の RBAC"),
                tr(
                    "Data-plane roles are assigned only on the bank's own resources. With no assignment on other banks, cross-bank access is denied.",
                    "データ面は自行のリソースにだけ割り当てる。他の銀行への割り当てがないため越境は拒否される。",
                ),
                "shared",
            ),
        ],
    )
    d.legend(y + 6, ["auth", "rbac"], ["github", "entra", "shared", "deny"])
    d.footer()
    return d


# ====================================================================== 06 observability & ops


def observability() -> Diagram:
    d = Diagram(
        "06-observability-ops",
        tr("06 Monitoring, evaluation and operations — monitoring.tf / ops.tf", "06 監視・評価・運用 ― monitoring.tf / ops.tf"),
        tr(
            "Telemetry goes to App Insights / Log Analytics with Entra auth. Alerts, budget and evaluation are all defined in IaC.",
            "テレメトリは Entra 認証で App Insights / Log Analytics へ。アラート・予算・評価はすべて IaC で定義する。",
        ),
        1600,
        1080,
    )
    d.header()

    d.zone("src", 20, 90, 400, 630, tr("Telemetry sources", "テレメトリの発生源"), "azure")
    d.card(
        "apps",
        40,
        135,
        "Container Apps / Jobs",
        tr("OpenTelemetry (factory.obs.event, scalar attributes only)", "OpenTelemetry（factory.obs.event・スカラー属性のみ）"),
        "container-apps",
        "plain",
        360,
        96,
    )
    d.card("cae", 40, 250, tr("Container Apps environment", "Container Apps 環境"), tr("Console / system logs", "コンソール / システム ログ"), "container-apps-env", "plain", 360, 96)
    d.card(
        "diag",
        40,
        365,
        tr("Diagnostic settings (diag)", "診断設定（diag）"),
        tr("KV AuditEvent / Blob Read, Write, Delete<br>SQL SecurityAuditEvents, Errors / AI audit", "KV AuditEvent ／ Blob Read・Write・Delete<br>SQL SecurityAuditEvents・Errors ／ AI audit"),
        "diagnostics",
        "plain",
        360,
        110,
    )
    d.card("cost", 40, 605, tr("RG consumption", "RG の消費"), "Cost Management", "cost-management", "plain", 360, 96)

    d.zone("mon", 460, 90, 520, 630, tr("Azure Monitor (monitoring.tf)", "Azure Monitor（monitoring.tf）"), "obs", "monitor")
    d.card("appi", 490, 135, "App Insights appi-…", tr("Local auth off (Entra only)", "ローカル認証無効（Entra のみ）"), "app-insights", "obs", 220, 96)
    d.card("law", 740, 135, "Log Analytics log-…", tr("PerGB2018, 30-day retention", "PerGB2018・30 日保持"), "log-analytics", "obs", 220, 96)
    d.card("a1", 490, 290, "alert-…-cutover-hold", tr("Sev1: every 1 min, 5-min window<br>Hold / Unknown", "Sev1：1 分毎・5 分窓<br>Hold / Unknown"), "alerts", "deny", 220, 100)
    d.card("a2", 740, 290, "alert-…-security-denied", tr("Sev2: every 5 min, 15-min window<br>Denied operations", "Sev2：5 分毎・15 分窓<br>拒否された操作"), "alerts", "deny", 220, 100)
    d.card(
        "svc",
        490,
        412,
        tr("4 service-level alerts", "サービスレベルのアラート ×4"),
        tr("api-slow, api-errors, work-stopped<br>monitor-silent (Sev1)", "api-slow・api-errors・work-stopped<br>monitor-silent（Sev1）"),
        "alerts",
        "deny",
        220,
        96,
    )
    d.card("wb", 490, 520, "Workbook", tr("Service levels, runs, usage", "サービスレベル・run・使用量"), None, "obs", 220, 72)
    d.card("ag", 740, 450, "Action Group ag-…-ops", tr("Email notification to requester", "申請者へメール通知"), "monitor", "obs", 220, 96)
    d.card("budget", 740, 605, tr("Budget budget-…", "予算 budget-…"), tr("Monthly, 80% actual / 100% forecast", "月次・80% 実績 / 100% 予測"), "cost-management", "obs", 220, 96)

    d.zone("ops", 1020, 90, 560, 630, tr("Evaluation / operations Jobs (ops.tf, manual start)", "評価・運用 Job（ops.tf・手動起動）"), "shared")
    d.card("gh", 1040, 135, "eval", tr("Weekly on Sunday / manual: only starts the Job", "毎週日曜 / 手動：Job を起動するだけ"), "github", "github", 240, 96)
    d.card(
        "eval",
        1320,
        135,
        tr("Evaluation Job caj-eval-…", "評価 Job caj-eval-…"),
        tr("oracle image, 2 CPU / 4 GiB<br>max 2 hours, id-eval", "oracle イメージ・2 CPU / 4 GiB<br>最大 2 時間・id-eval"),
        "container-apps",
        "obs",
        240,
        110,
    )
    d.card("fetch", 1040, 290, "fetch_evidence.py", tr("Rebuilds evidence per run<br>(partial files are rejected)", "実行単位で証跡を再構成<br>（部分ファイルは受理しない）"), None, "plain", 240, 110)
    d.card("opsst", 1320, 290, "ops Storage stops…", tr("eval-results, shared key off", "eval-results・共有キー無効"), "storage-account", "obs", 240, 110)
    d.card(
        "probe",
        1040,
        450,
        "caj-probe-a",
        tr("Tries Bank-B with Bank-A's ID<br>→ records the denial as evidence", "Bank-A の ID で Bank-B を試行<br>→ 拒否を証跡化"),
        "container-apps",
        "bank_a",
        240,
        110,
    )
    d.card("restore", 1320, 450, "caj-restore-a", tr("Integrity check of bank-a-restored<br>after PITR", "PITR 後の bank-a-restored を<br>整合性検査"), "container-apps", "bank_a", 240, 110)
    d.chip(
        "targets",
        1040,
        615,
        tr("Targets", "検証対象"),
        tr("Bank portals, oracles, federation portal (Easy Auth) / bank SQL, Storage", "銀行ポータル・オラクル・連合ポータル（Easy Auth）／ 銀行の SQL・Storage"),
        "resource-group",
        "fed",
        520,
        80,
    )

    d.edge("apps", "appi", tr("OTel (MI)", "OTel（MI）"), "telemetry", exit=(1, 0.5), entry=(0, 0.5))
    d.edge("appi", "law", "", "telemetry")
    d.edge("cae", "law", tr("logs", "ログ"), "telemetry", exit=(1, 0.5), entry=(0, 0.8), points=[(425, 298), (425, 273), (725, 273), (725, 212)])
    d.edge("diag", "law", tr("diagnostic logs", "診断ログ"), "telemetry", exit=(1, 0.3), entry=(0, 0.8), points=[(435, 398), (435, 273), (725, 273), (725, 212)])
    d.edge("law", "a1", "KQL", "flow", exit=(0.25, 1), entry=(0.5, 0), points=[(795, 260), (600, 260)])
    d.edge("law", "a2", "KQL", "flow", exit=(0.5, 1), entry=(0.5, 0))
    d.edge("a1", "ag", "", "flow", exit=(1, 0.8), entry=(0.15, 0), points=[(725, 370), (725, 430), (773, 430)])
    d.edge("svc", "ag", "", "flow", exit=(1, 0.5), entry=(0, 0.1))
    d.edge("a2", "ag", "", "flow", exit=(0.5, 1), entry=(0.5, 0))
    d.edge("cost", "budget", "", "flow", exit=(1, 0.5), entry=(0, 0.5))
    d.edge("budget", "ag", "", "flow", exit=(0.5, 0), entry=(0.5, 1))
    d.edge("gh", "eval", "job start", "deploy", exit=(1, 0.5), entry=(0, 0.45))
    d.edge("eval", "opsst", tr("results", "結果"), "data", exit=(0.5, 1), entry=(0.5, 0))
    d.edge("fetch", "opsst", tr("fetch", "取得"), "data", exit=(1, 0.5), entry=(0, 0.5))
    d.edge("eval", "targets", tr("evaluate", "評価"), "flow", exit=(1, 0.5), entry=(1, 0.5), points=[(1570, 190), (1570, 655)])
    d.edge("probe", "targets", tr("cross-bank access denied", "越境は拒否される"), "deny", exit=(0.5, 1), entry=(0.23, 0))
    d.edge("restore", "targets", "", "flow", exit=(0.5, 1), entry=(0.77, 0))

    d.badge(1, 407, 80, "plain")
    d.badge(2, 697, 123, "obs")
    d.badge(3, 947, 278, "deny")
    d.badge(4, 947, 593, "obs")
    d.badge(5, 1547, 123, "obs")
    d.badge(6, 1267, 438, "bank_a")

    y = notes_grid(
        d,
        740,
        [
            (
                tr("No business content in logs", "ログに業務内容を書かない"),
                tr(
                    "Only scalar attributes of factory.obs.event are sent. Prompts, model output and raw XML are never logged.",
                    "factory.obs.event のスカラー属性だけを送る。プロンプト・モデル出力・XML 原文は記録しない。",
                ),
                "plain",
            ),
            (
                tr("Entra-authenticated ingestion", "Entra 認証の取り込み"),
                tr(
                    "App Insights local auth is disabled; MIs get Monitoring Metrics Publisher to send telemetry.",
                    "App Insights のローカル認証を無効化し、MI に Monitoring Metrics Publisher を付与して送信。",
                ),
                "obs",
            ),
            (
                tr("Six log alerts", "6 種類のログ アラート"),
                tr(
                    "Two watch the wave and denied operations; four watch the factory's own service levels. A silent monitor is an alert too.",
                    "2 種類はウェーブと拒否された操作、4 種類は基盤自身のサービスレベルを見る。監視が沈黙した場合も通知する。",
                ),
                "deny",
            ),
            (
                tr("Budget", "予算"),
                tr("Monthly RG budget. Notifies the Action Group at 80% actual and 100% forecast.", "RG の月次予算。実績 80% と予測 100% で Action Group に通知する。"),
                "obs",
            ),
            (
                tr("Evaluation runs inside the VNet", "評価は VNet 内で実行"),
                tr(
                    "GitHub only starts the Job. Evaluation data, model traffic and evidence never reach the runner.",
                    "GitHub は Job を起動するだけ。評価データ・モデル通信・証跡はランナーに渡らない。",
                ),
                "obs",
            ),
            (
                tr("Operational evidence Jobs", "運用証跡 Job"),
                tr(
                    "IaC-defined Jobs reproduce the cross-bank probe, the post-PITR restore check and a monitoring replay on a scratch SQL database.",
                    "越境プローブ、PITR 後の復元検査、一時的な SQL データベースでの監視の再生を、IaC 定義の Job で行う。",
                ),
                "bank_a",
            ),
        ],
    )
    d.legend(y + 6, ["flow", "data", "telemetry", "deploy", "deny"], ["github", "bank_a", "fed", "shared", "obs", "deny"])
    d.footer()
    return d


# ====================================================================== 07 CI/CD & deploy


def cicd() -> Diagram:
    d = Diagram(
        "07-cicd-deploy",
        tr("07 CI/CD and deployment — GitHub Actions, azd, Terraform", "07 CI/CD とデプロイ ― GitHub Actions・azd・Terraform"),
        tr(
            "Code is verified and provenance-attested on GitHub, then deployed to Azure via OIDC. The operator applies the platform (Entra, RBAC) with azd provision.",
            "コードは GitHub で検証・来歴証明し、OIDC で Azure にデプロイする。基盤（Entra・RBAC）は運用担当が azd provision で適用。",
        ),
        1700,
        1100,
    )
    d.header()

    d.card("dev", 20, 140, tr("Developer", "開発者"), tr("PR / push (synthetic data only)", "PR / push（合成データのみ）"), "users", "plain", 200, 92)
    d.card("operator", 20, 470, tr("Operator", "運用担当"), tr("azd provision (incl. Entra, RBAC)", "azd provision（Entra・RBAC を含む）"), "users", "entra", 200, 92)

    d.zone("gh", 260, 90, 760, 560, tr("GitHub (.github/workflows/*)", "GitHub（.github/workflows/*）"), "github", "github")
    d.card(
        "ci",
        290,
        135,
        "ci",
        tr(
            "ruff, pyright, pytest (coverage ≥ 80%), kit diff<br>SQL Server dialect, terraform test, tflint<br>Trivy (IaC / images), image boundary, ci-gate",
            "ruff・pyright・pytest（カバレッジ 80% 以上）・キット差分<br>SQL Server 方言・terraform test・tflint<br>Trivy（IaC / イメージ）・イメージ境界・ci-gate",
        ),
        "github",
        "github",
        330,
        130,
    )
    d.card(
        "codeql",
        660,
        135,
        "codeql / lint / security",
        tr("PR, push, weekly: CodeQL, actionlint, zizmor<br>pip-audit, gitleaks, Trivy fs", "PR・push・毎週：CodeQL・actionlint・zizmor<br>pip-audit・gitleaks・Trivy fs"),
        "github",
        "github",
        330,
        100,
    )
    d.card(
        "kit",
        290,
        300,
        "kit-release",
        tr("On kit/ changes: deterministic archive<br>attest-build-provenance (SLSA)", "kit/ 変更時：決定的アーカイブ<br>attest-build-provenance（SLSA）"),
        "github",
        "github",
        330,
        110,
    )
    d.card(
        "deploy",
        660,
        285,
        tr("deploy (manual)", "deploy（手動）"),
        tr("environment capstone-&lt;env&gt;, OIDC<br>ci passed → deploy → verify or roll back", "environment capstone-&lt;env&gt;・OIDC<br>ci 合格 → deploy → 検査、不合格なら切り戻し"),
        "github",
        "github",
        330,
        110,
    )
    d.card(
        "art",
        290,
        450,
        tr("Artifacts", "成果物"),
        tr("kit-&lt;ver&gt;.tar.gz + provenance<br>SARIF (Code scanning)", "kit-&lt;ver&gt;.tar.gz＋来歴証明<br>SARIF（Code scanning）"),
        "github",
        "github",
        330,
        110,
    )
    d.card("eval", 660, 450, tr("eval (weekly / manual)", "eval（毎週 / 手動）"), tr("Only starts the evaluation Job in the VNet", "VNet 内の評価 Job を起動するだけ"), "github", "github", 330, 110)

    d.zone("azd", 1060, 90, 300, 560, tr("Azure Developer CLI (azure.yaml)", "Azure Developer CLI（azure.yaml）"), "shared")
    d.card(
        "pre",
        1080,
        135,
        "preprovision.sh",
        tr("UPN check (requester ≠ approver ≠ CAB #2)<br>GITHUB_REPO, kit signing key", "UPN 確認（申請者≠承認者≠CAB #2）<br>GITHUB_REPO・キット署名鍵の生成"),
        None,
        "shared",
        260,
        96,
    )
    d.card("tf", 1080, 255, tr("Terraform (infra/)", "Terraform（infra/）"), "azurerm / azapi / azuread", None, "shared", 260, 96)
    d.card("sign", 1080, 375, tr("predeploy: sign-kit.sh", "predeploy：sign-kit.sh"), tr("Signs kit/MANIFEST.json (kit key)", "kit/MANIFEST.json に署名（キット鍵）"), None, "shared", 260, 96)
    d.card("post", 1080, 520, "postdeploy.sh", tr("Updates Container Apps / Jobs<br>images", "Container Apps / Jobs の<br>イメージを更新"), None, "shared", 260, 96)

    d.zone("az", 1400, 90, 280, 560, tr("Azure (Japan East)", "Azure（Japan East）"), "azure", "resource-group")
    d.card("idgh", 1420, 135, "id-&lt;env&gt;-github", tr("Reader, ACA Contributor<br>Jobs Operator, AcrPush", "Reader・ACA Contributor<br>Jobs Operator・AcrPush"), "workload-id", "github", 240, 100)
    d.card("acr", 1420, 260, tr("ACR (remoteBuild)", "ACR（remoteBuild）"), tr("app / oracle images", "app / oracle の 2 イメージ"), "container-registry", "shared", 240, 96)
    d.card("aca", 1420, 385, "Container Apps / Jobs", tr("Portals, oracles, workers, monitoring", "ポータル・オラクル・ワーカー・監視"), "container-apps", "bank_a", 240, 96)
    d.card("rg", 1420, 520, tr("rg-&lt;env&gt; + Entra app", "rg-&lt;env&gt;＋Entra アプリ"), tr("Created / updated by Terraform", "Terraform が作成・更新"), "resource-group", "azure", 240, 96)

    d.edge("dev", "ci", "PR / push", "flow", exit=(1, 0.5), entry=(0, 0.35))
    d.edge("kit", "art", "", "flow")
    d.edge("codeql", "art", "SARIF", "flow", exit=(0.2, 1), entry=(1, 0.3), points=[(726, 262), (640, 262), (640, 483)])
    d.edge("deploy", "idgh", tr("OIDC token exchange", "OIDC トークン交換"), "auth", exit=(1, 0.2), entry=(0.5, 0), points=[(1036, 307), (1036, 74), (1540, 74)])
    d.edge("deploy", "sign", "azd deploy", "deploy", exit=(1, 0.75), entry=(0, 0.5), points=[(1028, 368), (1028, 423)])
    d.edge("sign", "acr", "remoteBuild", "deploy", exit=(1, 0.3), entry=(0, 0.5), points=[(1368, 404), (1368, 308)])
    d.edge("acr", "aca", tr("AcrPull (MI)", "AcrPull（MI）"), "deploy")
    d.edge("post", "aca", tr("image update", "イメージ更新"), "deploy", exit=(1, 0.3), entry=(0, 0.7), points=[(1388, 549), (1388, 452)])
    d.edge("operator", "pre", "azd provision", "deploy", exit=(0.5, 1), entry=(0, 0.5), points=[(120, 678), (1048, 678), (1048, 183)])
    d.edge("pre", "tf", "", "flow")
    d.edge("tf", "rg", "apply", "flow", exit=(1, 0.36), entry=(0, 0.4), points=[(1352, 290), (1352, 558)])
    d.edge("eval", "aca", "job start", "deploy", exit=(0.5, 1), entry=(1, 0.5), points=[(825, 654), (1668, 654), (1668, 433)])

    d.badge(1, 607, 125, "github")
    d.badge(2, 607, 290, "github")
    d.badge(3, 977, 275, "github")
    d.badge(4, 1327, 125, "shared")
    d.badge(5, 1327, 365, "shared")
    d.badge(6, 977, 440, "github")

    y = notes_grid(
        d,
        700,
        [
            (
                tr("CI uses only synthetic data, locally", "CI は合成データとローカルだけ"),
                tr(
                    "Tests and deterministic evidence without cloud or model calls. Manual edits to golden answers are caught by diffs.",
                    "クラウド・モデル呼び出しなしでテストと決定論の証跡を作る。正解（golden）の手編集は差分で検出。",
                ),
                "github",
            ),
            (
                tr("Kit provenance", "キットの来歴"),
                tr(
                    "Changes to kit/ produce a deterministic archive with SLSA provenance from attest-build-provenance.",
                    "kit/ の変更でアーカイブを決定的に作り、attest-build-provenance で SLSA 来歴を付ける。",
                ),
                "github",
            ),
            (
                tr("OIDC deployment", "OIDC デプロイ"),
                tr(
                    "No Azure secrets in GitHub. The capstone-&lt;env&gt; environment's OIDC token is exchanged for id-github.",
                    "GitHub に Azure の秘密を置かない。環境 capstone-&lt;env&gt; の OIDC トークンを id-github に交換。",
                ),
                "github",
            ),
            (
                tr("People apply the platform", "基盤は人が適用"),
                tr(
                    "Because it includes Entra app registration and RBAC, the operator applies Terraform with azd provision.",
                    "Entra アプリ登録と RBAC を含むため、Terraform は運用担当が azd provision で適用する。",
                ),
                "shared",
            ),
            (
                tr("Sign, then build", "署名してからビルド"),
                tr(
                    "predeploy signs MANIFEST.json, then ACR remoteBuild produces the app / oracle images.",
                    "predeploy で MANIFEST.json に署名し、ACR の remoteBuild で app / oracle の 2 イメージを作る。",
                ),
                "shared",
            ),
            (
                tr("Evaluation stays in Azure", "評価は Azure 内"),
                tr("eval only starts the evaluation Job in the VNet. The runner never touches evaluation data.", "eval は VNet 内の評価 Job を起動するだけ。ランナーは評価データに触れない。"),
                "github",
            ),
        ],
    )
    d.legend(y + 6, ["flow", "auth", "deploy"], ["github", "entra", "bank_a", "shared"])
    d.footer()
    return d


# ====================================================================== 08–12 use-case flows


AZURE_RUN = (
    " The flow ran on Azure in December 2026 with an earlier model; the default model of 2026-12-31 has not been deployed.",
    "2026年12月に以前のモデルで Azure 上を動作。2026-12-31 からの既定モデルは未デプロイ。",
)
AZURE_PARTS = (" On Azure, only the detection of alerts was measured (December 2026); the whole flow ran locally.", "Azure で測定したのはアラートの検知だけ（2026年12月）。流れ全体はローカルで動作。")


def flow_diagram(slug: str, title: tuple[str, str], subtitle: tuple[str, str], where: tuple[str, str] = AZURE_RUN) -> Diagram:
    d = Diagram(
        slug,
        tr(*title),
        tr(*subtitle)
        + tr(*where)
        + tr(
            " `factory dev` substitutes local services; AI uses managed SDK child processes.",
            "`factory dev` はローカルサービスへ置換し、AI は管理された SDK 子プロセスを使う。",
        ),
        1760,
        1000,
    )
    d.header()
    return d


def flow_footer(d: Diagram, sources: str) -> None:
    d.footer(
        tr(
            f"Source: {sources} / Icons: Microsoft Azure Architecture Icons (msicons.com) / Generated by tools/gen_diagrams.py",
            f"出典：{sources} ／ アイコン：Microsoft Azure Architecture Icons（msicons.com）／ 生成：tools/gen_diagrams.py",
        )
    )


def flow_run() -> Diagram:
    d = flow_diagram(
        "08-flow-verification-run",
        ("08 Use-case flow — Verification run (UC-01/02/03)", "08 ユースケースの流れ ― 検証ランの実行（UC-01/02/03）"),
        (
            "From an operator's request to sealed bank evidence. Everything stays inside one bank's scope; verdicts come only from the oracle.",
            "運用者の依頼から、封印された銀行内証跡まで。すべて 1 銀行のスコープ内で完結し、合否はオラクルだけが決める。",
        ),
    )
    s = Seq(
        d,
        84,
        [
            ("op", tr("Operator / IDE MCP", "運用者／IDE MCP"), tr("Human Operator<br>scope-bound factoryHarness", "人の Operator<br>scope 束縛 factoryHarness"), "users", "entra"),
            ("expert", tr("Legacy expert", "レガシー専門家"), "Human<br>Bank.&lt;bank&gt;.LegacyExpert", "users", "entra"),
            ("portal", tr("Bank portal", "銀行ポータル"), "Easy Auth + FastAPI<br>id-…-app", "container-apps", "bank_a"),
            ("sql", tr("Bank SQL", "銀行 SQL"), tr("Run, Step, Outbox, lease", "Run・Step・Outbox・リース"), "sql-database", "bank_a"),
            ("queue", tr("Queue runs", "Queue runs"), "Storage Queue", "storage-queue", "bank_a"),
            ("worker", tr("Worker Job", "ワーカー Job"), tr("KEDA, orchestrator<br>id-…-app", "KEDA・オーケストレーター<br>id-…-app"), "container-apps", "bank_a"),
            ("oracle", tr("Oracle", "オラクル"), tr("oracle image<br>id-…-oracle", "oracle イメージ<br>id-…-oracle"), "container-apps", "bank_a"),
            ("ai", tr("Guarded SDK / AI", "ガード付き SDK／AI"), tr("Pinned company bundle<br>APAC or in-country", "固定会社 bundle<br>APAC または国内"), "azure-openai", "ai"),
            ("kv", "Key Vault", tr("evidence-signing<br>EC P-256", "evidence-signing<br>EC P-256"), "key-vault", "bank_a"),
            ("blob", tr("Blob runs", "Blob runs"), tr("Stage artifacts, evidence", "ステージ成果物・証跡"), "blob", "bank_a"),
        ],
    )
    s.phase(tr("Request — portal or authenticated MCP; native IDE chat stays a draft", "依頼 ― ポータルまたは認証済み MCP。IDE 単独の会話は下書き"))
    s.msg("op", "portal", tr("Sign in through Easy Auth (Entra ID); the app checks the bank role", "Easy Auth（Entra ID）でサインイン。アプリが銀行のロールを確認"), "auth")
    s.msg(
        "op",
        "portal",
        tr(
            "POST /runs or MCP start_run → API: build, mode, idempotency key, expected bundle digest",
            "POST /runs または MCP start_run → API：build・mode・冪等キー・期待 bundle digest",
        ),
    )
    s.msg(
        "portal",
        "sql",
        tr("Freeze resolved .github/ bundle + full digest in Run; same key/different content → 409", ".github/ の実効 bundle と完全 digest を Run に固定。同じキー／異内容 → 409"),
        "data",
    )
    s.msg("portal", "queue", tr("Send {run_id, bank_id} (MI)", "{run_id, bank_id} を送信（MI）"), "data")
    s.msg("portal", "worker", tr("ARM: start the Job (fallback trigger; the Queue stays the source of truth)", "ARM：Job を起動（予備のトリガー。正は Queue）"))
    s.msg("portal", "op", tr("303 → run page", "303 → ラン画面"), "reply")
    s.phase(tr("Execution — an event-driven Job inside the VNet; each stage is committed once", "実行 ― VNet 内のイベント駆動 Job。各ステージは 1 回だけ確定する"))
    s.msg("queue", "worker", tr("KEDA scale rule (MI) starts an execution; receive one message", "KEDA スケール ルール（MI）が実行を開始。メッセージを 1 件受信"))
    s.msg("worker", "sql", tr("Acquire the run lease (no duplicate execution)", "ランのリースを取得（二重実行しない）"), "data")
    s.open("group", tr("preflight and A1; committed work is reused on resume", "preflight と A1。確定済み作業は再開時に再利用"), "sql", "blob")
    s.self_msg("worker", tr("Verify the kit signature and manifest against the kit trust; reject → security.denied", "キットの署名とマニフェストを信頼点で検証。拒否 → security.denied"))
    s.part(tr("A1 understanding — L4 draft", "A1 理解 ― L4 ドラフト"))
    s.msg("worker", "ai", tr("A1: frozen Agent/Skills/tools; synthetic source exploration → Draft", "A1：固定 Agent／Skills／tools。合成出典を探索 → Draft"), "ai")
    s.msg("worker", "blob", tr("Save catalogue + source digest/profile; commit A1 Step/Outbox in SQL", "カタログと source digest／profile を保存。A1 Step／Outbox を SQL 確定"), "data")
    s.msg("worker", "sql", tr("WaitingForHuman / CatalogReviewRequired; stop before A2", "WaitingForHuman／CatalogReviewRequired。A2 前に停止"), "data")
    s.close()
    s.phase(tr("Human specification gate — baseline also waits; MCP cannot approve or resume", "人による仕様の確認 ― baseline も待機。MCP は承認／再開できない"))
    s.msg(
        "expert",
        "portal",
        tr(
            "POST /runs/{id}/catalog-review: state_version, catalog_sha256, Approved / Returned, reasons, corrections",
            "POST /runs/{id}/catalog-review：state_version・catalog_sha256・Approved／Returned・理由・訂正",
        ),
    )
    s.msg("portal", "sql", tr("Persist immutable review vN; deny agent, wrong bank, stale state/digest", "不変 review vN を保存。agent・他の銀行・旧状態／digest は拒否"), "data")
    s.msg("op", "portal", tr("Resume with permit; require Approved review and valid distinct-issuer SimPermit", "許可証付き再開。Approved review と別人発行の有効 SimPermit が必須"))
    s.msg(
        "portal",
        "queue",
        tr(
            "Redispatch same Run; recheck kit signature/digest, source/profile/review; changed KIT.json → deny before A2",
            "同じ Run を再配送。kit 署名／digest・出典／profile／review を再検証。KIT.json 変更 → A2 前に拒否",
        ),
        "data",
    )
    s.phase(tr("Verification — same snapshot, remaining run budget and approved catalogue", "検証 ― 同じ snapshot・run 残予算・承認済みカタログ"))
    s.open("group", tr("A2/A3/A5; each SQL stage commit is atomic, not distributed exactly-once", "A2／A3／A5。SQL の工程確定は原子的。分散 exactly-once ではない"), "sql", "blob")
    s.part(tr("A2 mandatory cases", "A2 必須ケース"))
    s.msg("worker", "oracle", tr("POST /evaluate-batch, 50 cases per call (Entra token; only this bank's worker)", "POST /evaluate-batch を 50 件ずつ（Entra トークン。この銀行のワーカーだけ）"))
    s.msg("oracle", "worker", tr("Independent verdicts: Passed / Failed / Undetermined", "独立した判定：Passed / Failed / Undetermined"), "reply")
    s.part(tr("A2 adaptive probes", "A2 適応プローブ"))
    s.msg(
        "worker",
        "ai",
        tr(
            "Approved risks/correction notes → typed probes; 5 plans, 30 calls, 200,000 tokens; >12 probes refused whole",
            "承認済みリスク／訂正メモ → typed probe。5 計画・30 回・200,000 tokens。12 件超は全拒否",
        ),
        "ai",
    )
    s.msg("worker", "oracle", tr("Evaluate the probes; the LLM never decides pass/fail", "プローブを判定。合否を LLM は決めない"))
    s.part(tr("A3 drill — L3", "A3 ドリル ― L3"))
    s.msg(
        "worker",
        "sql",
        tr("Load the SimPermit (unexpired, not revoked, issuer ≠ requester; otherwise WaitingForHuman)", "SimPermit を読む（期限内・未取消・発行者 ≠ 申請者。満たさなければ WaitingForHuman）"),
        "data",
    )
    s.self_msg(
        "worker",
        tr("Before every injection re-check revocation, expiry and run status; inject into the sim-* twin only", "注入のたびに取消・期限・ランの状態を再確認し、sim-* のツインにだけ注入"),
    )
    s.part(tr("A5 evidence — L4 draft", "A5 証跡 ― L4 ドラフト"))
    s.msg("worker", "ai", tr("Draft claims from facts; free prose always Unverified; save draft and spent budget", "事実から下書き。自由文は常に Unverified。下書きと消費予算を保存"), "ai")
    s.msg("worker", "kv", tr("Sign the manifest digest (the key never leaves Key Vault)", "マニフェストのダイジェストに署名（鍵は Key Vault から出ない）"), "data")
    s.part(tr("end of every stage", "全ステージ共通の最後"))
    s.msg("worker", "blob", tr("Put artifacts; A5 seals/reuses deterministic package ID with catalogue review", "成果物保存。A5 は catalogue review 付き決定的 package ID を封印／再利用"), "data")
    s.msg("worker", "sql", tr("Atomic Step + Outbox; A5 also registers package in the same transaction", "Step と Outbox を原子的に確定。A5 は package 登録も同じ transaction"), "data")
    s.close()
    s.msg("worker", "sql", tr("Finalize: status and qualification (completed ≠ passed)", "完了処理：状態と合否（完了 ≠ 合格）"), "data")
    s.msg("worker", "queue", tr("Delete the message", "メッセージを削除"), "data")
    s.phase(tr("Review — the operator inspects results", "確認 ― 運用者が結果を見る"))
    s.msg("op", "portal", tr("GET /runs/{id}, /trace, /failures", "GET /runs/{id}・/trace・/failures"))
    s.msg("portal", "blob", tr("Read SQL state and artifacts (this bank only)", "SQL の状態と成果物を読む（自行のみ）"), "data")
    s.msg("portal", "op", tr("Verdicts, failures and unverified areas", "判定・失敗・未検証領域"), "reply")
    y = s.finish()
    y = notes_grid(
        d,
        y,
        [
            (
                tr("Oracle decides", "合否はオラクル"),
                tr(
                    "The golden catalogue exists only in the oracle image. Easy Auth on the oracle admits only this bank's worker identity.",
                    "正解カタログは oracle イメージにだけある。オラクルの Easy Auth はこの銀行のワーカー ID だけを通す。",
                ),
                "bank_a",
            ),
            (
                tr("Recoverable commitments", "復旧可能な確定"),
                tr(
                    "A5 reuses sealed bytes, saved draft and budget, then atomically registers package/Step/Outbox in SQL. No exactly-once claim across Blob and SQL.",
                    "A5 は封印バイト列・保存下書き・予算を再利用し、package／Step／Outbox を SQL 原子登録。Blob と SQL を跨ぐ exactly-once は主張しない。",
                ),
                "shared",
            ),
            (
                tr("AI is optional and chartered", "AI は任意で、権限は charter で固定"),
                tr(
                    "Baseline uses no model but still requires expert review. Guarded SDK uses only chartered tools and the pinned bundle; no ambient MCP or production actions.",
                    "baseline はモデルなしでも専門家レビューが必須。ガード付き SDK は charter 内 tools と固定 bundle だけを使い、周辺 MCP や本番操作は持たない。",
                ),
                "ai",
            ),
        ],
        h_=70,
    )
    d.legend(y + 6, ["flow", "data", "auth", "ai", "reply"], ["entra", "bank_a", "ai", "shared"])
    flow_footer(d, "src/factory/web/bank_app.py, bank_services.py, orchestrator.py, harness/, oracle/client.py")
    return d


def flow_evidence() -> Diagram:
    d = flow_diagram(
        "09-flow-evidence-receipt",
        ("09 Use-case flow — Evidence review and receipt sharing (UC-06)", "09 ユースケースの流れ ― 証跡レビューとレシート共有（UC-06）"),
        (
            "Detailed evidence stays in the bank. Only an allow-listed, signed readiness receipt crosses to the federation, which verifies it against the issuer's Key Vault.",
            "詳細な証跡は銀行内に残る。許可リストを通った署名付きレシートだけが連合へ渡り、連合は発行元の Key Vault で検証する。",
        ),
    )
    s = Seq(
        d,
        84,
        [
            ("aud", tr("Bank auditor", "銀行内監査"), tr("Human<br>Bank.&lt;bank&gt;.Auditor", "人<br>Bank.&lt;bank&gt;.Auditor"), "users", "entra"),
            ("op", tr("Bank operator", "銀行の運用者"), tr("Human<br>Bank.&lt;bank&gt;.Operator", "人<br>Bank.&lt;bank&gt;.Operator"), "users", "entra"),
            ("portal", tr("Bank portal", "銀行ポータル"), "Easy Auth + FastAPI<br>id-…-app", "container-apps", "bank_a"),
            ("sql", tr("Bank SQL", "銀行 SQL"), tr("Package, review, receipt, audit", "パッケージ・レビュー・レシート・監査"), "sql-database", "bank_a"),
            ("blob", tr("Blob runs", "Blob runs"), tr("Signed manifest, artifacts", "署名付きマニフェスト・成果物"), "blob", "bank_a"),
            ("kv", tr("Bank Key Vault", "銀行の Key Vault"), tr("evidence-signing<br>receipt-signing", "evidence-signing<br>receipt-signing"), "key-vault", "bank_a"),
            ("fed", tr("Federation portal", "連合ポータル"), tr("Ingest API (Easy Auth)<br>id-…-fed", "取り込み API（Easy Auth）<br>id-…-fed"), "container-apps", "fed"),
            ("fsql", tr("Federation SQL", "連合 SQL"), tr("Receipts, snapshots, audit", "レシート・スナップショット・監査"), "sql-database", "fed"),
        ],
    )
    s.phase(tr("Review — an auditor other than the requester checks content and integrity", "レビュー ― 依頼者以外の監査担当が内容と完全性を確認する"))
    s.msg("aud", "portal", tr("Sign in (Easy Auth) → GET /evidence/{id}", "サインイン（Easy Auth）→ GET /evidence/{id}"), "auth")
    s.msg("portal", "blob", tr("Load the signed manifest and every referenced artifact", "署名付きマニフェストと参照する全成果物を読む"), "data")
    s.msg("portal", "kv", tr("Resolve the public key by kid from the configured trust point (not from the package)", "kid の公開鍵を設定済みの信頼点から取得（パッケージ内の鍵は信用しない）"), "data")
    s.msg(
        "portal",
        "aud",
        tr(
            "Verify registered bytes, required kind-specific artifacts (catalog_review), unique IDs, versions, scope and signature",
            "登録済みバイト列・kind 別必須成果物（catalog_review）・ID 一意性・版・scope・署名を検証",
        ),
        "reply",
    )
    s.note(
        "aud",
        "blob",
        tr(
            "A5 free prose remains Unverified even with valid citations/numbers. Humans judge content separately from integrity and deterministic facts.",
            "A5 自由文は有効な引用／数値があっても Unverified。内容は完全性／決定的な事実と分けて人が確認する。",
        ),
        "bank_a",
    )
    s.msg("aud", "portal", tr("POST /evidence/{id}/review: Accepted / Rejected + reasons", "POST /evidence/{id}/review：Accepted / Rejected と理由"))
    s.open("alt", tr("outcome", "結果"), "aud", "kv")
    s.part(tr("agent identity, no Auditor role, or reviewer = requester", "エージェント ID・監査ロールなし・レビュー者 = 依頼者"))
    s.msg("portal", "aud", tr("403 ROLE_DENIED / SELF_APPROVAL (audited)", "403 ROLE_DENIED / SELF_APPROVAL（監査記録）"), "deny")
    s.part(tr("Accepted although integrity verification fails", "完全性検証に失敗しているのに Accepted"))
    s.msg("portal", "aud", tr("409: cannot accept; return with reasons instead", "409：受理できない。理由を付けて差し戻す"), "deny")
    s.part(tr("valid", "有効"))
    s.msg("portal", "sql", tr("Save the review with its verification report; package → Accepted / Rejected", "検証レポート付きでレビューを保存。パッケージ → Accepted / Rejected"), "data")
    s.close()
    s.phase(tr("Share — the operator issues a receipt to the federation", "共有 ― 運用者が連合へレシートを発行する"))
    s.msg("op", "portal", tr("POST /evidence/{id}/receipt", "POST /evidence/{id}/receipt"))
    s.msg("portal", "blob", tr("Revalidate accepted/current registered package and artifacts before issuing Ready", "Ready 発行前に受理済み／現行登録 package と成果物を再検証"), "data")
    s.note(
        "portal",
        "fsql",
        tr(
            "Issuance and each WaveProducer tick revalidate evidence/profile. Invalid/missing/changed → revoke; RevokePending blocks Ready and retries; share failure → HTTP 409.",
            "発行と WaveProducer 各 tick で証跡／profile 再検証。不正／欠落／変更 → 取消。RevokePending は Ready 拒否と再試行。共有失敗 → HTTP 409。",
        ),
        "deny",
    )
    s.msg(
        "portal",
        "sql",
        tr(
            "Frozen run profile + mandatory/drill/review → Ready / NotReady / Unknown; PROFILE_CHANGED stays Unknown",
            "固定 run profile と必須／drill／review → Ready／NotReady／Unknown。PROFILE_CHANGED は Unknown",
        ),
        "data",
    )
    s.self_msg("portal", tr("ExportGate: allow-listed fields only, sensitive terms, small populations", "ExportGate：許可リストの項目だけ・機微語・少数母集団"))
    s.open("alt", tr("gate result", "ゲートの結果"), "op", "fsql")
    s.part(tr("denied", "拒否"))
    s.msg("portal", "sql", tr("Record the receipt as Denied / NotSent; nothing leaves the bank", "レシートを Denied / NotSent として記録。銀行の外には何も出ない"), "data")
    s.part(tr("allowed", "許可"))
    s.msg("portal", "kv", tr("Sign the receipt with receipt-signing", "receipt-signing でレシートに署名"), "data")
    s.msg(
        "portal",
        "fed",
        tr("POST /api/ingest/receipts (portal MI token, app role Ingest.&lt;bank&gt;)", "POST /api/ingest/receipts（ポータル MI のトークン・アプリ ロール Ingest.&lt;bank&gt;）"),
        "receipt",
    )
    s.msg("fed", "kv", tr("Fetch the public key by kid (read-only on receipt-signing; cannot sign)", "kid の公開鍵を取得（receipt-signing は読み取りのみ。署名不可）"), "data")
    s.self_msg("fed", tr("Verify signature; signer = sender = participant, else SCOPE_DENIED", "署名を検証。署名者 = 送信者 = 参加者でなければ SCOPE_DENIED"), width=s.colw * 1.5)
    s.msg("fed", "fsql", tr("Store the receipt; invalidate open snapshots of that participant", "レシートを保存。その参加者の未決スナップショットを無効化"), "data")
    s.msg("fed", "portal", tr("200 receipt_id", "200 receipt_id"), "reply")
    s.msg("portal", "sql", tr("send_status Sent; previous receipt → Superseded (send failure → Failed)", "send_status Sent。前回のレシート → Superseded（送信失敗 → Failed）"), "data")
    s.close()
    s.note(
        "op",
        "fsql",
        tr(
            "Revocation uses POST /api/ingest/receipts/{id}/revoke with the same identity and also invalidates snapshots. A missing or expired receipt makes the participant Unknown, never Ready.",
            "失効は同じ ID で POST /api/ingest/receipts/{id}/revoke を呼び、スナップショットも無効化する。レシートの欠落・期限切れはその参加者を Unknown にし、Ready にはしない。",
        ),
        "fed",
    )
    s.phase(tr("Resubmit — latest reviewed readiness, no overwriting old manifests or reviews", "再提出 ― 最新レビュー済み readiness。旧 manifest／review は上書きしない"))
    s.msg("op", "portal", tr("POST /evidence/{id}/resubmit: idempotency_key, reasons, optional fresh completed run_id", "POST /evidence/{id}/resubmit：idempotency_key・理由・任意の新規完了 run_id"))
    s.msg(
        "portal",
        "blob",
        tr("Changed inputs require a fresh expert-reviewed Run; verify target evidence, seal v+1 with supersedes", "入力変更時は新規専門家レビュー済み Run。対象証跡検証、supersedes 付き v+1 を封印"),
        "data",
    )
    s.msg(
        "portal",
        "sql",
        tr(
            "Retain originals; invalidate old receipt/base draft applicability; new version Pending; identical retry reuses ID",
            "原本保持。旧 receipt／元下書きの適用無効化。新版 Pending。同一再試行は ID 再利用",
        ),
        "data",
    )
    s.msg("aud", "portal", tr("Independently verify and review new version; operator then shares a revalidated receipt", "新版を独立検証／レビュー。その後運用者が再検証済みレシートを共有"))
    s.phase(tr("Closure — separate evidence, not readiness or a production cutover action", "closure ― 別の証跡。readiness や本番切替操作ではない"))
    s.msg("op", "portal", tr("POST /evidence/{accepted-readiness}/closure: idempotency_key, reasons", "POST /evidence/{accepted-readiness}/closure：idempotency_key・理由"))
    s.msg("portal", "fed", tr("GET /api/control/evidence/{receipt_id} (Ingest bank scope)", "GET /api/control/evidence/{receipt_id}（Ingest 銀行 scope）"), "receipt")
    s.msg(
        "fed",
        "portal",
        tr(
            "Typed control IDs/outcomes only: current CAB quorum, frozen criteria, processed monitoring, no unresolved alerts",
            "typed 制御 ID／結果だけ：現行 CAB 定足数・固定基準・処理済み監視・未解決アラートなし",
        ),
        "reply",
    )
    s.msg(
        "portal",
        "blob",
        tr("Separate closure retains readiness bytes; missing control → Incomplete; no readiness receipt", "別 closure は readiness バイト列を保持。制御不足 → Incomplete。readiness receipt 不可"),
        "data",
    )
    s.msg("aud", "portal", tr("Independent closure review; reject incomplete version before later closure; retain prior seals", "独立 closure レビュー。不完全版は次版前に差戻し、旧封印は保持"))
    y = s.finish()
    y = notes_grid(
        d,
        y,
        [
            (
                tr("Separation of duties", "職務の分離"),
                tr(
                    "Reviewers need the Auditor role, cannot be an agent and cannot review their own run.",
                    "レビューには監査ロールが要り、エージェントや自分のランのレビューは拒否される。",
                ),
                "entra",
            ),
            (
                tr("Least data out", "出すデータは最小"),
                tr(
                    "Receipts share allow-listed counts/readiness/codes. Closure control returns scoped typed IDs/outcomes, no other-bank details or free-text reasons.",
                    "receipt は許可件数／readiness／code を共有。closure 制御は scope 内 typed ID／結果だけで、他の銀行詳細／自由文理由は出さない。",
                ),
                "bank_a",
            ),
            (
                tr("Issuer-anchored trust", "発行元に基づく信頼"),
                tr(
                    "The federation trusts a kid only from its registry and reads the key from the issuing bank's Key Vault.",
                    "連合は登録済みの kid だけを信頼し、鍵は発行元の銀行の Key Vault から読む。",
                ),
                "fed",
            ),
        ],
        h_=70,
    )
    d.legend(y + 6, ["flow", "data", "auth", "receipt", "deny", "reply"], ["entra", "bank_a", "fed"])
    flow_footer(d, "src/factory/web/bank_app.py, bank_services.py, federation/, signing.py, infra/modules/bank_stamp")
    return d


def flow_cab() -> Diagram:
    d = flow_diagram(
        "10-flow-cab-approval",
        ("10 Use-case flow — CAB wave approval (UC-04)", "10 ユースケースの流れ ― CAB によるウェーブ承認（UC-04）"),
        (
            "PMO freezes a versioned snapshot of all receipts and the pre-agreed rollback criteria; two distinct CAB members must approve exactly that version.",
            "PMO が全参加者のレシートと事前合意したロールバック基準を版付きスナップショットとして凍結し、CAB の別人 2 名がその版を承認する。",
        ),
    )
    s = Seq(
        d,
        84,
        [
            ("pmo", "PMO", tr("Human<br>Federation.PMO", "人<br>Federation.PMO"), "users", "entra"),
            ("cab", "CAB", tr("2 distinct humans<br>Federation.CAB", "別人 2 名<br>Federation.CAB"), "users", "entra"),
            ("agent", tr("Agent / app", "エージェント・アプリ"), tr("Non-human identity", "人以外の ID"), "managed-identity", "deny"),
            ("fed", tr("Federation portal", "連合ポータル"), "Easy Auth + FastAPI<br>id-…-fed", "container-apps", "fed"),
            ("fsql", tr("Federation SQL", "連合 SQL"), tr("Waves, snapshots, decisions, audit", "ウェーブ・スナップショット・判断・監査"), "sql-database", "fed"),
            ("mon", tr("Monitoring engine", "監視エンジン"), tr("fed-monitor, 1 replica", "fed-monitor・1 レプリカ"), "container-apps", "obs"),
            ("bank", tr("Bank portals", "銀行ポータル"), tr("Bank-A / Bank-B<br>Ingest.&lt;bank&gt;", "Bank-A / Bank-B<br>Ingest.&lt;bank&gt;"), "container-apps", "bank_a"),
        ],
    )
    s.phase(tr("Readiness — receipts arrive and PMO reviews the wave", "準備状況 ― レシートが届き、PMO がウェーブを確認する"))
    s.msg("bank", "fed", tr("Signed receipts (see 09); a new or revoked receipt invalidates open snapshots", "署名付きレシート（09 参照）。新規・失効のたびに未決スナップショットを無効化"), "receipt")
    s.msg("pmo", "fed", tr("Sign in (Easy Auth) → GET / : readiness per participant", "サインイン（Easy Auth）→ GET /：参加者ごとの準備状況"), "auth")
    s.msg("fed", "fsql", tr("Latest receipt per participant; re-verify signature, expiry and revocation", "参加者ごとの最新レシート。署名・期限・失効を再検証"), "data")
    s.msg("fed", "pmo", tr("Ready / NotReady / Unknown with reasons (Unknown is not Ready)", "Ready / NotReady / Unknown と理由（Unknown は Ready ではない）"), "reply")
    s.phase(tr("Freeze — PMO creates a versioned snapshot", "凍結 ― PMO が版付きスナップショットを作る"))
    s.msg("pmo", "fed", tr("POST /waves/{id}/snapshots (expected state_version from the page)", "POST /waves/{id}/snapshots（画面の state_version を添える）"))
    s.open("alt", tr("wave state", "ウェーブの状態"), "pmo", "fsql")
    s.part(tr("changed since the page was loaded", "画面を開いた後に変化"))
    s.msg("fed", "pmo", tr("409 STALE_VERSION", "409 STALE_VERSION"), "deny")
    s.part(tr("unchanged", "変化なし"))
    s.msg(
        "fed",
        "fsql",
        tr(
            "Freeze version n+1: receipts, policy / kit versions, rollback-criteria digest, quorum, expiry; supersede older snapshots",
            "版 n+1 を凍結：レシート・ポリシーとキットの版・ロールバック基準のダイジェスト・定足数・期限。古い版は置き換え",
        ),
        "data",
    )
    s.msg("fed", "pmo", tr("Snapshot page showing version + digest", "版とダイジェストを表示するスナップショット画面"), "reply")
    s.close()
    s.phase(tr("Decide — a human CAB member decides on exactly the frozen version", "判断 ― 人の CAB メンバーが凍結した版そのものに判断する"))
    s.msg("cab", "fed", tr("POST /snapshots/{id}/decision: Approve / Reject / Hold + reason, version, digest", "POST /snapshots/{id}/decision：Approve / Reject / Hold と理由・版・ダイジェスト"))
    s.open("alt", tr("checks in order", "順に検査"), "cab", "fsql")
    s.part(tr("agent or application identity", "エージェント・アプリの ID"))
    s.msg("agent", "fed", tr("Rejected: AGENT_APPROVAL (audited)", "拒否：AGENT_APPROVAL（監査記録）"), "deny")
    s.part(tr("CAB member created the snapshot", "CAB メンバーがスナップショットの作成者"))
    s.msg("fed", "cab", tr("Rejected: SELF_APPROVAL", "拒否：SELF_APPROVAL"), "deny")
    s.part(tr("version or digest outdated, snapshot expired or invalidated", "版・ダイジェストが古い、期限切れ、無効化済み"))
    s.msg("fed", "cab", tr("Rejected: STALE_VERSION / SNAPSHOT_EXPIRED / SNAPSHOT_INVALIDATED", "拒否：STALE_VERSION / SNAPSHOT_EXPIRED / SNAPSHOT_INVALIDATED"), "deny")
    s.part(tr("Approve, but not all Ready, receipts or rollback criteria changed, or this member already approved", "Approve だが全員 Ready でない・レシートや基準が変化・同じ人が承認済み"))
    s.msg(
        "fed",
        "cab",
        tr("Rejected: NOT_READY / SNAPSHOT_INVALIDATED / CRITERIA_MISMATCH / DUPLICATE_APPROVAL", "拒否：NOT_READY / SNAPSHOT_INVALIDATED / CRITERIA_MISMATCH / DUPLICATE_APPROVAL"),
        "deny",
    )
    s.part(tr("valid", "有効"))
    s.msg(
        "fed",
        "fsql",
        tr(
            "Record and audit. Approve counts 1 of 2; Hold resets approvals (OnHold); Reject vetoes",
            "記録・監査。Approve は 2 名中 1 名として数える。Hold は承認をリセット（OnHold）、Reject は拒否権",
        ),
        "data",
    )
    s.msg("fed", "fsql", tr("After commit: 2 distinct CAB approvals → snapshot and wave Approved", "確定後：CAB の別人 2 名が承認 → スナップショットとウェーブを Approved"), "data")
    s.close()
    s.phase(tr("Hand-off — the decision only enables the synthetic mock wave", "引き継ぎ ― 判断で動くのは合成のモック ウェーブだけ"))
    s.msg(
        "mon",
        "fsql",
        tr("Next tick: frozen criteria = criteria in force → InCutover; otherwise Suspended (see 11)", "次の tick：凍結した基準 = 適用中の基準 → InCutover。違えば Suspended（11 参照）"),
        "data",
    )
    s.msg("bank", "fed", tr("GET /api/control/waves (polling)", "GET /api/control/waves（ポーリング）"))
    s.msg("fed", "bank", tr("Status + snapshot id → produce synthetic metric windows", "状態とスナップショット ID → 合成の指標ウィンドウを生成"), "reply")
    s.note(
        "pmo",
        "bank",
        tr(
            "No screen or API executes a production cutover or rollback. Every accepted or rejected decision attempt is written to the federation audit log.",
            "本番の切替・切り戻しを実行する画面や API は存在しない。受理・拒否されたすべての判断の試みを連合の監査ログに記録する。",
        ),
        "deny",
    )
    y = s.finish()
    y = notes_grid(
        d,
        y,
        [
            (
                tr("Humans only, two of them", "判断は人だけ、しかも 2 名"),
                tr(
                    "Agents and the snapshot creator can never decide; approval needs 2 distinct CAB members (cab_quorum).",
                    "エージェントとスナップショット作成者は判断できない。承認には CAB の別人 2 名が必要（cab_quorum）。",
                ),
                "entra",
            ),
            (
                tr("Version- and criteria-bound", "版と基準に束縛"),
                tr(
                    "A decision names the snapshot version and digest, which include the rollback criteria; a changed receipt or criterion requires a new freeze.",
                    "判断は版とダイジェストを指定し、そこにロールバック基準も含む。レシートや基準が変われば凍結からやり直す。",
                ),
                "fed",
            ),
            (
                tr("Unknown is not Ready", "Unknown は Ready ではない"),
                tr("Missing, stale or unreviewed evidence keeps a participant Unknown, which blocks approval.", "証跡の欠落・古さ・未レビューは参加者を Unknown のままにし、承認を止める。"),
                "deny",
            ),
        ],
        h_=70,
    )
    d.legend(y + 6, ["flow", "data", "auth", "receipt", "deny", "reply"], ["entra", "fed", "obs", "bank_a", "deny"])
    flow_footer(d, "src/factory/web/fed_app.py, federation/service.py, monitor/engine.py")
    return d


def flow_monitor() -> Diagram:
    d = flow_diagram(
        "11-flow-wave-monitoring",
        ("11 Use-case flow — Wave monitoring and alerts (UC-05)", "11 ユースケースの流れ ― ウェーブ監視とアラート（UC-05）"),
        (
            "Banks send gated metric windows; a deterministic engine persists alerts before any notification or AI explanation, and humans choose the response.",
            "銀行はゲートを通した指標ウィンドウを送り、決定論のエンジンが通知や AI 説明より先にアラートを保存する。対応は人が選ぶ。",
        ),
        where=AZURE_PARTS,
    )
    s = Seq(
        d,
        84,
        [
            ("bank", tr("Bank portal", "銀行ポータル"), tr("WaveProducer thread<br>id-…-app", "WaveProducer スレッド<br>id-…-app"), "container-apps", "bank_a"),
            ("fed", tr("Federation portal", "連合ポータル"), tr("Ingest / control API<br>id-…-fed", "取り込み・制御 API<br>id-…-fed"), "container-apps", "fed"),
            ("fsql", tr("Federation SQL", "連合 SQL"), tr("Windows, heartbeats, alerts", "ウィンドウ・ハートビート・アラート"), "sql-database", "fed"),
            ("mon", tr("Monitoring engine", "監視エンジン"), tr("fed-monitor, 1 replica<br>id-…-fed", "fed-monitor・1 レプリカ<br>id-…-fed"), "container-apps", "obs"),
            ("ai", "AI Services", tr("A4 explanation (L2)", "A4 説明（L2）"), "azure-openai", "ai"),
            ("appi", "App Insights", tr("Log Analytics", "Log Analytics"), "app-insights", "obs"),
            ("alert", tr("Log alert", "ログ アラート"), "cutover-hold → Action Group", "alerts", "obs"),
            ("cab", tr("CAB / operations", "CAB・運用"), tr("Human<br>Federation.CAB", "人<br>Federation.CAB"), "users", "entra"),
        ],
    )
    s.phase(tr("Produce — each bank emits gated metric windows during an approved wave", "生成 ― 承認済みウェーブの間、各銀行がゲートを通した指標ウィンドウを送る"))
    s.open("loop", tr("every heartbeat (5 s), per bank", "銀行ごと・ハートビート（5 秒）ごと"), "bank", "fsql")
    s.msg("bank", "fed", tr("GET /api/control/waves", "GET /api/control/waves"))
    s.msg("fed", "bank", tr("Approved / InCutover / Suspended → produce", "Approved / InCutover / Suspended → 生成する"), "reply")
    s.self_msg("bank", tr("Synthetic window (counts only); ExportGate: allow-list, small-population suppression", "合成ウィンドウ（件数のみ）。ExportGate：許可リスト・少数母集団の抑制"))
    s.msg(
        "bank", "fed", tr("POST /api/ingest/metrics; participant from Ingest role (body mismatch → 403)", "POST /api/ingest/metrics。参加者は Ingest ロールから決定（本文と不一致 → 403）"), "receipt"
    )
    s.msg("fed", "fsql", tr("Idempotent insert by event_id; update heartbeat", "event_id で冪等に登録。ハートビート更新"), "data")
    s.close()
    s.phase(tr("Detect — the engine evaluates rules every second, independent of AI", "検知 ― エンジンが毎秒ルールを評価する（AI に依存しない）"))
    s.open("loop", tr("every 1 s", "1 秒ごと"), "fsql", "cab")
    s.msg(
        "mon",
        "fsql",
        tr(
            "Read windows and wave; criteria ≠ CAB-frozen → MON-CRIT-01 Unknown, Suspended; else Approved → InCutover; irreversible after 60 s",
            "ウィンドウとウェーブを読む。基準 ≠ CAB が凍結した基準 → MON-CRIT-01（Unknown）・Suspended。一致なら Approved → InCutover。60 秒で不可逆点",
        ),
        "data",
    )
    s.self_msg(
        "mon",
        tr(
            "Deterministic rules: reject rate, loss / duplicate / integrity → Hold; no fresh window in 15 s or suppressed → Unknown",
            "決定論のルール：拒否率・欠損／重複／整合性 → Hold。15 秒新しい窓なし・抑制 → Unknown",
        ),
    )
    s.open("opt", tr("rule breached or observation missing", "ルール違反または観測欠落"), "fsql", "cab")
    s.msg(
        "mon",
        "fsql",
        tr("Persist the alert first (one open per rule + target) and a notification row; wave → Suspended", "まずアラートを保存（ルール＋対象ごとに 1 件）と通知行。ウェーブ → Suspended"),
        "data",
    )
    s.msg("mon", "appi", tr("monitor.alert event (OTel, MI; scalar attributes only)", "monitor.alert イベント（OTel・MI・スカラー属性のみ）"), "telemetry")
    s.msg("appi", "alert", tr("KQL every 1 min (Sev1)", "KQL を 1 分ごと（Sev1）"), "telemetry")
    s.msg("alert", "cab", tr("Action Group email", "Action Group のメール"), "telemetry")
    s.msg("mon", "ai", tr("Asynchronous A4 explanation from facts only", "事実だけから A4 説明を非同期で生成"), "ai")
    s.msg("mon", "fsql", tr("Save explanation: Generated / Rejected / Unavailable (alert stays either way)", "説明を保存：Generated / Rejected / Unavailable（いずれでもアラートは残る）"), "data")
    s.close()
    s.close()
    s.phase(tr("Decide — a human records the response", "判断 ― 人が対応を記録する"))
    s.msg("cab", "fed", tr("GET /monitor: alerts, facts, options, irreversible point, monitor heartbeat", "GET /monitor：アラート・事実・選択肢・不可逆点・監視のハートビート"))
    s.msg("cab", "fed", tr("POST /alerts/{id}/decision: option + reason (Federation.CAB)", "POST /alerts/{id}/decision：選択肢と理由（Federation.CAB）"))
    s.msg("fed", "fsql", tr("Record once: alert Open → Decided; options must match the alert", "1 回だけ記録：アラート Open → Decided。選択肢はアラートに合うものだけ"), "data")
    s.note(
        "bank",
        "cab",
        tr(
            "Options are records for people. No production cutover or rollback API or credential exists; after the irreversible point old rollback options are rejected.",
            "選択肢は人のための記録。本番の切替・切り戻しの API や資格情報は存在しない。不可逆点を過ぎると古い切り戻しの選択肢は拒否される。",
        ),
        "deny",
    )
    y = s.finish()
    y = notes_grid(
        d,
        y,
        [
            (
                tr("Alert before explanation", "説明より先にアラート"),
                tr(
                    "Alerts are saved before notification or AI; if the model or email fails, the alert remains open.",
                    "通知や AI より先にアラートを保存する。モデルやメールが失敗してもアラートは残る。",
                ),
                "obs",
            ),
            (
                tr("Inconclusive is explicit", "判定不能を明示"),
                tr(
                    "A stopped heartbeat or criteria that CAB did not approve raise an Unknown alert instead of assuming everything is fine.",
                    "ハートビートの停止や CAB が承認していない基準は、正常とみなさず Unknown のアラートを上げる。",
                ),
                "deny",
            ),
            (
                tr("Measured locally", "計測はローカル"),
                tr("Detection latency is measured on evaluation-Job SQLite, not on the federation Azure SQL path.", "検知遅延は評価 Job の SQLite で計測し、連合の Azure SQL 経路では未計測。"),
                "plain",
            ),
        ],
        h_=70,
    )
    d.legend(y + 6, ["flow", "data", "receipt", "ai", "telemetry", "reply"], ["bank_a", "fed", "obs", "ai", "entra"])
    flow_footer(d, "src/factory/bank_services.py, web/fed_app.py, monitor/engine.py, cli.py, infra/monitoring.tf")
    return d


def flow_ops() -> Diagram:
    d = flow_diagram(
        "12-flow-assurance-ops",
        ("12 Use-case flow — Evaluation, isolation probe and restore check", "12 ユースケースの流れ ― 評価・越境プローブ・リストア検査"),
        (
            "People start Jobs inside the VNet; the Jobs record evidence that the controls hold. GitHub runners never read evaluation data.",
            "人が VNet 内の Job を起動し、Job が統制の有効性を証跡に残す。GitHub ランナーは評価データを読まない。",
        ),
    )
    s = Seq(
        d,
        84,
        [
            ("opr", tr("Operator", "運用担当"), tr("Human: az CLI<br>or eval workflow (OIDC)", "人：az CLI<br>または eval ワークフロー（OIDC）"), "users", "entra"),
            ("eval", tr("Evaluation Job", "評価 Job"), tr("caj-eval-…<br>id-eval", "caj-eval-…<br>id-eval"), "container-apps", "obs"),
            ("ops", tr("ops Storage", "ops Storage"), "eval-results", "storage-account", "obs"),
            ("law", "Log Analytics", tr("Job console logs", "Job のコンソール ログ"), "log-analytics", "obs"),
            ("probe", tr("Probe Job", "プローブ Job"), tr("caj-probe-a<br>Bank-A identity", "caj-probe-a<br>Bank-A の ID"), "container-apps", "bank_a"),
            ("own", tr("Bank-A resources", "Bank-A のリソース"), tr("SQL, Blob, oracle", "SQL・Blob・オラクル"), "sql-database", "bank_a"),
            ("other", tr("Bank-B resources", "Bank-B のリソース"), tr("SQL, Blob, Queue, Key Vault, oracle", "SQL・Blob・Queue・Key Vault・オラクル"), "resource-group", "bank_b"),
            ("fed", tr("Federation portal", "連合ポータル"), tr("Decision / ingest API", "判断・取り込み API"), "container-apps", "fed"),
            ("restore", tr("Restore-check Job", "リストア検査 Job"), tr("caj-restore-a<br>DB bank-a-restored", "caj-restore-a<br>DB bank-a-restored"), "container-apps", "bank_a"),
        ],
    )
    s.phase(tr("Evaluation — deterministic, monitoring, model comparison and API load", "評価 ― 決定論・監視・モデル比較・API 負荷"))
    s.msg("opr", "eval", tr("az containerapp job start (eval workflow only starts the Job)", "az containerapp job start（eval ワークフローも起動するだけ）"), "deploy")
    s.self_msg("eval", tr("eval all on synthetic data: deterministic evidence, monitoring, model comparison", "合成データで eval all：決定論の証跡・監視・モデル比較"))
    s.msg("eval", "fed", tr("EV-API: read API load through Easy Auth (concurrency 10, 30 s)", "EV-API：Easy Auth 経由の読み取り API 負荷（並列 10・30 秒）"))
    s.msg("eval", "ops", tr("Upload evidence files to eval-results/&lt;stamp&gt;", "証跡ファイルを eval-results/&lt;stamp&gt; へ保存"), "data")
    s.msg("eval", "law", tr("Also print chunked evidence (EVCHUNK lines)", "分割した証跡も出力（EVCHUNK 行）"), "telemetry")
    s.msg("opr", "law", tr("fetch_evidence.py: one execution only; reject mixed replicas, missing chunks, empty results", "fetch_evidence.py：1 実行だけ。レプリカ混在・欠落・空の結果は拒否"))
    s.phase(tr("Isolation probe — Bank-A's identity must not reach Bank-B or act for the federation", "越境プローブ ― Bank-A の ID は Bank-B に届かず、連合の操作もできないこと"))
    s.msg("opr", "probe", tr("job start caj-probe-a", "job start caj-probe-a"), "deploy")
    s.msg("probe", "own", tr("Positive controls: own Blob, own oracle → allowed", "陽性対照：自行 Blob・自行オラクル → 許可"), "data")
    s.msg(
        "probe",
        "other",
        tr("Blob list, enqueue, SQL login, sign with receipt key, call oracle → each must be denied", "Blob 一覧・キュー投入・SQL ログイン・receipt 鍵で署名・オラクル呼び出し → すべて拒否されること"),
        "deny",
    )
    s.msg("probe", "fed", tr("CAB decision as MI; metrics as Bank-B → denied", "MI として CAB 判断・Bank-B として指標送信 → 拒否"), "deny")
    s.msg("probe", "law", tr("EVIDENCE_JSON (EV-ACCESS-CLOUD)", "EVIDENCE_JSON（EV-ACCESS-CLOUD）"), "telemetry")
    s.phase(tr("Restore check — after a point-in-time restore of the bank database", "リストア検査 ― 銀行 DB をポイントインタイム リストアした後"))
    s.msg("opr", "own", tr("Azure SQL PITR: bank-a → bank-a-restored", "Azure SQL PITR：bank-a → bank-a-restored"))
    s.msg("opr", "restore", tr("job start caj-restore-a", "job start caj-restore-a"), "deploy")
    s.msg(
        "restore",
        "own",
        tr("Re-hash each stage artifact in Blob against the SQL digest; count missing / mismatched", "各ステージ成果物を Blob から再ハッシュし SQL のダイジェストと照合。欠落・不一致を数える"),
        "data",
    )
    s.msg("restore", "own", tr("Mark issued receipts Revoked (unverifiable after restore; re-issue after review)", "発行済みレシートを Revoked に（リストア後は検証不能。レビュー後に再発行）"), "data")
    s.msg("restore", "law", tr("EVIDENCE_JSON (EV-RESTORE)", "EVIDENCE_JSON（EV-RESTORE）"), "telemetry")
    y = s.finish()
    y = notes_grid(
        d,
        y,
        [
            (
                tr("Denial is the expected result", "拒否が期待される結果"),
                tr("The probe passes only if every cross-boundary attempt fails while the positive controls succeed.", "越境の試みがすべて失敗し、陽性対照が成功したときだけプローブは合格。"),
                "bank_b",
            ),
            (
                tr("No partial evidence", "部分的な証跡は使わない"),
                tr("Evidence is rebuilt per execution; mixed replicas or missing chunks fail instead of being merged.", "証跡は実行単位で再構成する。レプリカ混在や欠落は統合せずに失敗させる。"),
                "obs",
            ),
            (
                tr("Federation scope too", "連合スコープも同様"),
                tr(
                    "restore-check --scope fed invalidates open snapshots and decisions as RESTORED_UNVERIFIED.",
                    "restore-check --scope fed は未決スナップショットと判断を RESTORED_UNVERIFIED として無効化。",
                ),
                "fed",
            ),
        ],
        h_=70,
    )
    d.legend(y + 6, ["flow", "data", "deploy", "telemetry", "deny"], ["entra", "obs", "bank_a", "bank_b", "fed"])
    flow_footer(d, "src/factory/ops.py, eval/harness.py, cli.py, scripts/fetch_evidence.py, infra/ops.tf")
    return d


# ====================================================================== 13 resource dependencies / creation order


def dependencies() -> Diagram:
    d = Diagram(
        "13-resource-dependencies",
        tr("13 Resource dependencies — what azd and Terraform create, in which order", "13 リソースの依存関係 ― azd と Terraform が何をどの順で作るか"),
        tr(
            "Columns follow the creation order (left → right). Arrows point from the prerequisite to the resource that needs it. Dashed = opt-in, absent by default.",
            "列は作成順（左 → 右）。矢印は前提となるリソースから、それを必要とするリソースへ向く。破線はオプトイン（既定では作られない）。",
        ),
        2040,
        1700,
    )
    d.header()

    # ---- azd lifecycle (scripts/azd/deploy.sh → azd provision / azd deploy)
    d.zone("azd", 20, 80, 2000, 130, tr("azd lifecycle (scripts/azd/deploy.sh → azure.yaml hooks)", "azd のライフサイクル（scripts/azd/deploy.sh → azure.yaml のフック）"), "github", "github")
    steps = [
        ("s1", "preprovision.sh", tr("tfstate.sh sync (backend.tf), UPNs, kit release key", "tfstate.sh sync（backend.tf）・UPN・キット鍵"), False),
        ("s2", "terraform apply (infra/)", tr("first time: placeholder quickstart images", "初回はプレースホルダーのイメージ"), False),
        ("s3", "predeploy: sign-kit.sh", tr("signs kit/MANIFEST.json", "kit/MANIFEST.json に署名"), False),
        ("s4", "azd deploy app / oracle", tr("ACR remoteBuild of the two images", "ACR remoteBuild で 2 イメージ"), False),
        ("s5", "postdeploy.sh", tr("az containerapp (job) update --image for every app / Job", "全アプリ・Job のイメージを更新"), False),
        ("s6", tr("2nd provision (AI_GATEWAY)", "2 回目の provision（AI_GATEWAY）"), tr("apim → apim-private after pe-apim exists", "pe-apim 作成後に apim → apim-private"), True),
        (
            "s7",
            tr("Hosted agents (AGENT_HOST)", "ホステッド エージェント（AGENT_HOST）"),
            tr("azd ai agent, then HOSTED_AGENT_PRINCIPALS + provision", "azd ai agent の後 HOSTED_AGENT_PRINCIPALS で再 provision"),
            True,
        ),
    ]
    for i, (cid, title, sub, dashed) in enumerate(steps):
        d.chip(cid, 36 + i * 284, 124, title, sub, None, "github", 252, 66, dashed=dashed)
    for a, b in zip(["s1", "s2", "s3", "s4", "s5", "s6"], ["s2", "s3", "s4", "s5", "s6", "s7"], strict=True):
        d.edge(a, b, "", "optin" if b in ("s6", "s7") else "deploy")

    # ---- terraform apply: one column per creation stage
    top, lane0 = 232, 268
    d.zone("tf", 20, top, 2000, 820, tr("terraform apply — infra/*.tf (creation order left → right)", "terraform apply ― infra/*.tf（作成順は左 → 右）"), "azure", "resource-group")
    cy, zw, cw, ch, pitch = 330, 256, 238, 50, 60
    cols: list[tuple[str, str, str, list[tuple[str, str, str, str | None, bool]]]] = [
        (
            "c0",
            tr("A · Foundation (main.tf)", "A · 土台（main.tf）"),
            "deny",
            [
                ("tok", "local.token / local.name", tr("sha1(sub-env-location) → every name", "sha1(サブスクリプション-env-リージョン) → 全名称"), None, False),
                ("tags", "default_tags.json → local.tags", tr("merged into every taggable resource", "タグ付け可能な全リソースへ"), None, False),
                ("rg", "rg-&lt;env&gt;", tr("resource group (Japan East)", "リソース グループ（Japan East）"), "resource-group", False),
                ("pol1", "Allowed locations", tr("policy assignment (built-in)", "ポリシー割り当て（組み込み）"), "policy", False),
                ("pol2", tr("Deny Global models", "Deny Global モデル"), tr("custom definition + assignment", "カスタム定義 ＋ 割り当て"), "policy", False),
                ("sleep", "time_sleep (30 s)", tr("policy_propagation, after both", "policy_propagation（両方の後）"), None, False),
            ],
        ),
        (
            "c1",
            tr("B · Shared platform (main.tf)", "B · 共有基盤（main.tf）"),
            "net",
            [
                ("law", "Log Analytics", tr("30-day retention", "30 日保持"), "log-analytics", False),
                ("appi", "App Insights", tr("on LAW, local auth off", "LAW 上・ローカル認証無効"), "app-insights", False),
                ("acr", "ACR", tr("admin off; AcrPush for deployer", "管理者無効・デプロイ者に AcrPush"), "container-registry", False),
                ("vnet", "VNet 10.60.0.0/16", "vnet-&lt;env&gt;", "vnet", False),
                ("snet", "snet-cae /23 · snet-pe /24", tr("snet-cae delegated to Microsoft.App", "snet-cae は Microsoft.App に委任"), "subnet", False),
                ("nsg", tr("NSG + egress rules", "NSG ＋ egress 規則"), tr("allow 100–170, deny Internet 4000", "許可 100–170・Internet 拒否 4000"), "nsg", False),
                ("nsga", tr("NSG ↔ snet-cae association", "NSG ↔ snet-cae 関連付け"), "", "nsg", False),
                ("dns", tr("Private DNS zones ×7", "Private DNS ゾーン ×7"), tr("+ azure-api.net with AI_GATEWAY", "AI_GATEWAY 時は azure-api.net も"), "dns-zone", False),
                ("links", tr("VNet links ×7", "VNet リンク ×7"), tr("zones resolvable from the VNet", "VNet からゾーンを解決"), "dns-zone", False),
                ("r180", tr("NSG rule 180", "NSG 規則 180"), tr("allow env static IP :443 (needs CAE)", "環境の静的 IP :443 を許可（CAE が必要）"), "nsg", False),
            ],
        ),
        (
            "c2",
            tr("C · Identity (identity.tf, ops.tf)", "C · ID（identity.tf・ops.tf）"),
            "entra",
            [
                ("uami", tr("Managed identities", "マネージド ID"), tr("id-&lt;bank&gt;-app / -oracle, id-fed, id-eval", "id-&lt;bank&gt;-app / -oracle・id-fed・id-eval"), "managed-identity", False),
                ("entra", tr("Entra app factory", "Entra アプリ factory"), tr("app roles, SP, Easy Auth secret", "アプリロール・SP・Easy Auth シークレット"), "app-registration", False),
                ("acrpull", tr("AcrPull (every UAMI)", "AcrPull（全 UAMI）"), tr("scope: ACR", "スコープ：ACR"), "roles", False),
                ("mpub", "Monitoring Metrics Publisher", tr("scope: App Insights", "スコープ：App Insights"), "roles", False),
                ("approles", tr("App role assignments", "アプリロール割り当て"), tr("UPNs; Ingest / Reader for identities", "UPN・ID には Ingest / Reader"), "enterprise-app", False),
                ("split", tr("-worker UAMI + SQL admin group", "-worker UAMI ＋ SQL 管理グループ"), "WORKER_IDENTITY=split", "managed-identity", True),
                ("gh", "id-&lt;env&gt;-github + OIDC", tr("Reader, AcrPush, ACA roles (GITHUB_REPO)", "Reader・AcrPush・ACA ロール（GITHUB_REPO）"), "workload-id", True),
            ],
        ),
        (
            "c3",
            tr("D · Environment and AI (ai.tf, agents.tf, ai_gateway.tf)", "D · 環境と AI（ai.tf・agents.tf・ai_gateway.tf）"),
            "ai",
            [
                ("cae", tr("Container Apps env", "Container Apps 環境"), tr("cae-&lt;env&gt; on snet-cae, logs → LAW", "cae-&lt;env&gt;・snet-cae 上・ログ → LAW"), "container-apps-env", False),
                ("ais", "AI Services ais-&lt;env&gt;", tr("local auth off, default Deny", "ローカル認証無効・既定 Deny"), "azure-openai", False),
                (
                    "models",
                    tr("Model deployments", "モデル配置"),
                    tr("gpt-6.3-astra (Data Zone), gpt-4.1-mini / gpt-4o (Standard)", "gpt-6.3-astra（Data Zone）・gpt-4.1-mini / gpt-4o（Standard）"),
                    "azure-openai",
                    False,
                ),
                ("aiuser", "Cognitive Services OpenAI User", tr("bank app/worker, fed, eval, deployer", "銀行 app/worker・fed・eval・デプロイ者"), "roles", False),
                ("aipe", "pe-ais-&lt;env&gt;", tr("openai / cognitiveservices / services.ai", "openai / cognitiveservices / services.ai"), "private-endpoint", False),
                ("proj", tr("Foundry project per bank", "銀行ごとの Foundry プロジェクト"), tr("+ snet-agents (AGENT_HOST)", "＋ snet-agents（AGENT_HOST）"), None, True),
                ("rai", "Prompt Shields RAI policy", "MODEL_GUARDRAILS", None, True),
                ("apim", tr("APIM AI gateway", "APIM AI ゲートウェイ"), tr("snet-apim, pe-apim (AI_GATEWAY)", "snet-apim・pe-apim（AI_GATEWAY）"), None, True),
                ("sbx", tr("ACA sandbox group per bank", "銀行ごとの ACA サンドボックス グループ"), "DRILL_HOST=aca-sandbox", None, True),
            ],
        ),
        (
            "c4",
            tr("E · Bank stamps: module.bank (for_each)", "E · 銀行スタンプ：module.bank（for_each）"),
            "bank_a",
            [
                ("bsql", "SQL + DB + pe-sql", tr("Entra-only admin", "Entra 専用の管理者"), "sql-database", False),
                ("bst", "Storage + runs queue", tr("pe blob / queue, shared key off", "pe blob / queue・共有キー無効"), "storage-account", False),
                ("bkv", "Key Vault + pe-kv", tr("RBAC, default Deny", "RBAC・既定 Deny"), "key-vault", False),
                ("bkeys", tr("Signing keys", "署名鍵"), "evidence-signing, receipt-signing", "key-vault", False),
                ("bkr", tr("Crypto roles per key", "鍵ごとの暗号ロール"), tr("worker: evidence; portal: receipt; fed: verify", "worker：証跡・portal：レシート・fed：検証"), "roles", False),
                ("bdr", tr("Blob / Queue data roles", "Blob / Queue データ ロール"), tr("portal sends; worker processes, writes", "portal は送信・worker は処理と書込"), "roles", False),
                ("bportal", tr("Portal + authConfig", "ポータル ＋ authConfig"), tr("external ingress, Easy Auth", "外部 ingress・Easy Auth"), "container-apps", False),
                ("boracle", tr("Oracle + authConfig", "オラクル ＋ authConfig"), tr("internal ingress, allow-listed callers", "内部 ingress・呼び出し元を限定"), "container-apps", False),
                ("bworker", tr("Worker Job", "ワーカー Job"), tr("Event trigger, KEDA queue scaler (MI)", "Event 起動・KEDA キュー スケーラー（MI）"), "container-apps", False),
                ("bjop", "Container Apps Jobs Operator", tr("portal → own worker (fallback start)", "portal → 自行ワーカー（予備の起動）"), "roles", False),
                ("bdiag", tr("Diagnostic settings", "診断設定"), tr("SQL, Blob, Key Vault → LAW", "SQL・Blob・Key Vault → LAW"), "diagnostics", False),
            ],
        ),
        (
            "c5",
            tr("F · Federation and ops (federation.tf, ops.tf)", "F · 連合と運用（federation.tf・ops.tf）"),
            "fed",
            [
                ("fsql", "SQL + DB + pe-sql-fed", tr("S1, Entra-only admin id-fed", "S1・Entra 専用管理者 id-fed"), "sql-database", False),
                ("fportal", tr("Federation portal", "連合ポータル"), "RECEIPT_TRUST_JSON ← module.bank", "container-apps", False),
                ("fmon", tr("Monitoring engine", "監視エンジン"), tr("internal ingress, 1 replica", "内部 ingress・1 レプリカ"), "container-apps", False),
                (
                    "fauth",
                    tr("authConfig + redirect URIs", "authConfig ＋ リダイレクト URI"),
                    tr("fed, bank portals on the Entra app", "連合・銀行ポータルを Entra アプリへ"),
                    "app-registration",
                    False,
                ),
                ("opsst", "ops Storage + pe", tr("eval-results container", "eval-results コンテナー"), "storage-account", False),
                ("evalj", tr("Evaluation Job", "評価 Job"), tr("oracle image, id-eval", "oracle イメージ・id-eval"), "container-apps", False),
                (
                    "opsj",
                    tr("Ops Jobs probe-a, restore-a, monbench", "運用 Job probe-a・restore-a・monbench"),
                    tr("probe target ← module.bank[bank-b]", "プローブ先 ← module.bank[bank-b]"),
                    "container-apps",
                    False,
                ),
            ],
        ),
        (
            "c6",
            tr("G · Monitoring, outputs (monitoring.tf, outputs.tf)", "G · 監視と出力（monitoring.tf・outputs.tf）"),
            "obs",
            [
                ("ag", "Action Group", tr("email to the requester", "申請者へメール"), "monitor", False),
                ("alerts", tr("Log alerts ×6", "ログ アラート ×6"), tr("wave, denied ops, 4 service levels", "ウェーブ・拒否操作・サービスレベル 4 種"), "alerts", False),
                ("wb", "Workbook", tr("ops dashboard", "運用ダッシュボード"), "workbooks", False),
                ("budget", tr("Budget (RG)", "予算（RG）"), tr("80% actual, 100% forecast", "80% 実績・100% 予測"), "cost-management", False),
                ("outs", "outputs.tf → azd env", tr("URLs, app / Job names for postdeploy", "postdeploy 用の URL・アプリ / Job 名"), None, False),
                ("defender", "Defender for AI", "DEFENDER_FOR_AI=on", None, True),
            ],
        ),
    ]
    nmax = max(len(c[3]) for c in cols)
    col_h = 52 + nmax * pitch
    pos: dict[str, tuple[float, float]] = {}
    col_x: dict[str, float] = {}
    for i, (zid, label, theme, chips) in enumerate(cols):
        x = 36 + i * 284
        col_x[zid] = x
        d.zone(zid, x, cy, zw, col_h, label, theme)
        for k, (cid, title, sub, icon, dashed) in enumerate(chips):
            y = cy + 48 + k * pitch
            d.chip(cid, x + 9, y, title, sub, icon, theme, cw, ch, dashed=dashed)
            pos[cid] = (x + 9, y)

    def right(cid: str) -> tuple[float, float]:
        x, y = pos[cid]
        return x + cw, y + ch / 2

    def left(cid: str) -> tuple[float, float]:
        x, y = pos[cid]
        return x, y + ch / 2

    def gap(col: str, k: int) -> float:
        return col_x[col] + zw + 4 + k * 6

    lane = [lane0 + 10 * k for k in range(6)]

    # within a column
    d.edge("pol2", "sleep", "", "dep")
    x0, _ = left("pol1")
    d.edge("pol1", "sleep", "", "dep", exit=(0, 0.5), entry=(0, 0.5), points=[(x0 - 5, left("pol1")[1]), (x0 - 5, left("sleep")[1])])
    xr, _ = right("models")
    d.edge("models", "aipe", "", "dep", exit=(1, 0.5), entry=(1, 0.5), points=[(xr + 5, right("models")[1]), (xr + 5, right("aipe")[1])])
    d.edge("proj", "aipe", "", "optin", exit=(0.5, 0), entry=(0.5, 1))
    d.edge("rai", "models", "", "optin", exit=(0, 0.5), entry=(0, 0.8), points=[(left("rai")[0] - 5, left("rai")[1]), (left("rai")[0] - 5, pos["models"][1] + ch * 0.8)])
    d.edge("bkeys", "bkr", "", "dep")
    xr, _ = right("bdr")
    d.edge("bdr", "bworker", "", "dep", exit=(1, 0.5), entry=(1, 0.5), points=[(xr + 5, right("bdr")[1]), (xr + 5, right("bworker")[1])])
    d.edge("bportal", "bjop", "", "ref", exit=(0, 0.5), entry=(0, 0.5), points=[(left("bportal")[0] - 5, left("bportal")[1]), (left("bportal")[0] - 5, left("bjop")[1])])
    d.edge("fportal", "fauth", "", "ref", exit=(1, 0.5), entry=(1, 0.5), points=[(right("fportal")[0] + 5, right("fportal")[1]), (right("fportal")[0] + 5, right("fauth")[1])])
    d.edge("uami", "acrpull", "", "ref", exit=(1, 0.5), entry=(1, 0.5), points=[(right("uami")[0] + 5, right("uami")[1]), (right("uami")[0] + 5, right("acrpull")[1])])

    # across columns, routed through the gaps and the lanes above the columns
    def across(src: str, dst: str, kind: str, src_col: str, k_src: int, ln: int, dst_x: float, dst_y: float | None, k_dst_col: str | None = None, k_dst: int = 0) -> None:
        sy = right(src)[1]
        gx = gap(src_col, k_src)
        if dst_y is None:  # enter the destination column zone from the top
            d.edge(src, dst, "", kind, exit=(1, 0.5), entry=((dst_x - col_x[dst]) / zw, 0), points=[(gx, sy), (gx, lane[ln]), (dst_x, lane[ln])])
        else:
            tx = gap(k_dst_col, k_dst) if k_dst_col else dst_x
            d.edge(src, dst, "", kind, exit=(1, 0.5), entry=(0, 0.5), points=[(gx, sy), (gx, lane[ln]), (tx, lane[ln]), (tx, dst_y)])

    across("sleep", "models", "dep", "c0", 1, 0, 0, left("models")[1], "c2", 3)
    across("nsga", "cae", "dep", "c1", 1, 1, 0, left("cae")[1], "c2", 2)
    across("links", "c4", "dep", "c1", 3, 2, col_x["c4"] + 60, None)
    across("acrpull", "c4", "dep", "c2", 0, 3, col_x["c4"] + 110, None)
    across("acrpull", "c5", "dep", "c2", 0, 4, col_x["c5"] + 110, None)
    # CAE → rule 180 goes back to column B, below column C's last chip
    cyy = left("cae")[1]
    d.edge("cae", "r180", "", "ref", exit=(0, 0.5), entry=(1, 0.5), points=[(gap("c2", 1), cyy), (gap("c2", 1), right("r180")[1])])
    d.edge("cae", "c4", "", "ref", exit=(1, 0.5), entry=(0, (left("cae")[1] - cy) / col_h))
    d.edge("c4", "fportal", "", "ref", exit=(1, (left("fportal")[1] - cy) / col_h), entry=(0, 0.5))
    d.edge("c4", "opsj", "", "ref", exit=(1, (left("opsj")[1] - cy) / col_h), entry=(0, 0.5))
    d.edge("s2", "tf", "", "deploy", exit=(0.5, 1), entry=(0.18, 0))
    d.edge("outs", "s5", "", "deploy", exit=(1, 0.5), entry=(0.5, 1), points=[(right("outs")[0] + 12, right("outs")[1]), (right("outs")[0] + 12, 220), (36 + 4 * 284 + 126, 220)])

    # numbered badges match the notes below
    for n, (bx, by) in enumerate(
        [
            (pos["sleep"][0] + cw - 30, pos["sleep"][1] - 14),
            (pos["cae"][0] + cw - 30, pos["cae"][1] - 14),
            (col_x["c4"] + 180, cy - 14),
            (pos["aipe"][0] + cw - 30, pos["aipe"][1] - 14),
            (pos["bworker"][0] + cw - 30, pos["bworker"][1] - 14),
            (col_x["c5"] - 2, left("fportal")[1] - 30),
            (36 + 4 * 284 - 10, 112),
            (36 + 5 * 284 - 10, 112),
        ],
        start=1,
    ):
        d.badge(n, bx, by, "deny" if n == 1 else "net" if n in (2, 3) else "ai" if n == 4 else "bank_a" if n == 5 else "fed" if n == 6 else "github")

    y = notes_grid(
        d,
        top + 840,
        [
            (
                tr("Policy before models", "モデルの前にポリシー"),
                tr(
                    "Model deployments depend on time_sleep, which waits 30 s after both policy assignments, so the deny policy for model deployment types is effective first.",
                    "モデル配置は time_sleep に依存し、両方のポリシー割り当ての 30 秒後に作成される。デプロイ種別の拒否ポリシーが先に効く。",
                ),
                "deny",
            ),
            (
                tr("NSG before the environment", "環境の前に NSG"),
                tr(
                    "The CAE depends on the NSG association, so it starts with egress locked down. Rule 180 needs the CAE static IP, so it is a separate rule created after the CAE.",
                    "CAE は NSG 関連付けに依存し、最初から egress を制限した状態で作られる。規則 180 は CAE の静的 IP が必要なので、CAE の後に別規則として作る。",
                ),
                "net",
            ),
            (
                tr("DNS and AcrPull before apps", "アプリの前に DNS と AcrPull"),
                tr(
                    "module.bank, the federation apps and the Jobs depend on the AcrPull assignments (image pull with MI); bank stamps also wait for the private DNS VNet links.",
                    "module.bank・連合アプリ・各 Job は AcrPull 割り当て（MI でのイメージ取得）に依存。銀行スタンプは Private DNS の VNet リンクも待つ。",
                ),
                "net",
            ),
            (
                tr("AI private endpoint last", "AI の Private Endpoint は最後"),
                tr(
                    "pe-ais waits for the model deployments and Foundry projects: the account rejects endpoint updates while they change it (RequestConflict).",
                    "pe-ais はモデル配置と Foundry プロジェクトを待つ。変更中のアカウントはエンドポイント更新を拒否する（RequestConflict）。",
                ),
                "ai",
            ),
            (
                tr("Inside each bank stamp", "銀行スタンプの内部"),
                tr(
                    "Key-scoped crypto roles wait for the keys; the worker Job waits for its queue roles because the KEDA scaler authenticates with the MI.",
                    "鍵単位の暗号ロールは鍵の作成を待つ。KEDA スケーラーは MI で認証するので、ワーカー Job はキューのロールを待つ。",
                ),
                "bank_a",
            ),
            (
                tr("No cycle between bank and federation", "銀行と連合の間に循環を作らない"),
                tr(
                    "Banks get FED_URL from the CAE default domain, not from the federation app. The federation reads RECEIPT_TRUST_JSON from module.bank, and probe-a reads Bank-B's probe target.",
                    "銀行は FED_URL を連合アプリではなく CAE の既定ドメインから得る。連合は module.bank の RECEIPT_TRUST_JSON を、probe-a は Bank-B のプローブ先を読む。",
                ),
                "fed",
            ),
            (
                tr("Images after the platform", "イメージは基盤の後"),
                tr(
                    "The first apply runs placeholder images. azd deploy builds app / oracle in ACR; postdeploy.sh updates every app and Job named in the outputs.",
                    "初回 apply はプレースホルダー イメージで起動。azd deploy が ACR で app / oracle を作り、postdeploy.sh が出力に載った全アプリと Job を更新する。",
                ),
                "github",
            ),
            (
                tr("Two-phase opt-ins", "2 段階のオプトイン"),
                tr(
                    "APIM can disable public access only after pe-apim exists (apim, then apim-private). Hosted-agent principals are known only after azd ai agent deploys them.",
                    "APIM は pe-apim の作成後にしか公開アクセスを無効化できない（apim → apim-private）。ホステッド エージェントのプリンシパルは azd ai agent でデプロイした後に判明する。",
                ),
                "github",
            ),
            (
                tr("Names and teardown", "名前と削除"),
                tr(
                    "Every name derives from local.token. Reusing an env name after deleting only the RG can leave the policy definition, budget or diagnostic settings behind (DEPLOY.md 7.1). terraform test checks opt-ins are absent by default.",
                    "全名称は local.token から決まる。RG だけ削除して env 名を再利用すると、ポリシー定義・予算・診断設定が残ることがある（DEPLOY.md 7.1）。terraform test が既定でオプトインがないことを確認。",
                ),
                "deny",
            ),
        ],
        h_=88,
    )
    d.legend(y + 6, ["dep", "ref", "optin", "deploy"], ["github", "deny", "net", "entra", "ai", "bank_a", "fed", "obs"])
    d.footer(
        tr(
            "Source: azure.yaml, scripts/azd/*.sh, infra/*.tf, infra/modules/bank_stamp / Design view, not deployment evidence / Generated by tools/gen_diagrams.py",
            "出典：azure.yaml, scripts/azd/*.sh, infra/*.tf, infra/modules/bank_stamp ／ 設計図でありデプロイ実績ではない ／ 生成：tools/gen_diagrams.py",
        )
    )
    return d


# ====================================================================== 14 connectivity map


def connectivity() -> Diagram:
    d = Diagram(
        "14-connectivity-map",
        tr("14 Connectivity map — who connects to what, over which path, with which identity", "14 接続構成マップ ― 誰が何に、どの経路と ID で接続するか"),
        tr(
            "Bank-A is shown; Bank-B is identical with its own identities and endpoints. Numbers match the connection table below. Dashed = opt-in, absent by default.",
            "Bank-A の例。Bank-B は自身の ID とエンドポイントで同じ構成。番号は下の接続表に対応。破線はオプトイン（既定では作られない）。",
        ),
        2040,
        1900,
    )
    d.header()

    # ---- outside the VNet
    d.zone("outside", 20, 90, 270, 760, tr("Outside the VNet", "VNet の外"), "plain")
    d.card("users", 35, 135, tr("Users / operators", "利用者・運用者"), tr("Browser, Azure CLI (Entra user)", "ブラウザ・Azure CLI（Entra ユーザー）"), "users", "entra", 240, 92)
    d.card("github", 35, 255, "GitHub Actions", tr("OIDC → id-&lt;env&gt;-github (GITHUB_REPO)", "OIDC → id-&lt;env&gt;-github（GITHUB_REPO）"), "github", "github", 240, 92)
    d.chip("opip", 35, 375, tr("Operator IP", "運用者 IP"), tr("OPERATOR_IP (off: PE only)", "OPERATOR_IP（既定は PE のみ）"), "users", "plain", 240, 60, dashed=True)
    d.chip("inet", 35, 600, "Internet", tr("NSG deny-internet (4000)", "NSG deny-internet（4000）"), None, "deny", 240, 56)
    d.chip("prod", 35, 720, tr("Production payments", "本番決済"), tr("no route, credential or API", "経路・資格情報・API なし"), None, "deny", 240, 56)

    # ---- VNet
    d.zone("vnet", 310, 90, 1080, 870, "VNet vnet-<env> 10.60.0.0/16", "net", "vnet")
    d.zone(
        "cae",
        325,
        135,
        660,
        640,
        tr("snet-cae 10.60.0.0/23 — Container Apps environment cae-<env> (NSG nsg-cae)", "snet-cae 10.60.0.0/23 ― Container Apps 環境 cae-<env>（NSG nsg-cae）"),
        "azure",
        "container-apps-env",
    )
    d.chip("ext", 340, 180, tr("External ingress :443", "外部 ingress :443"), tr("*.&lt;env domain&gt;, Easy Auth", "*.&lt;環境ドメイン&gt;・Easy Auth"), None, "bank_a", 300, 50)
    d.chip("int", 670, 180, tr("Internal ingress :443", "内部 ingress :443"), tr("*.internal.&lt;env domain&gt;, Easy Auth", "*.internal.&lt;環境ドメイン&gt;・Easy Auth"), None, "fed", 300, 50)
    apps = [
        ("portal", 340, 260, tr("Bank-A portal", "Bank-A ポータル"), "id-bank-a-app", "bank_a"),
        ("oracle", 670, 260, tr("Bank-A oracle", "Bank-A オラクル"), "id-bank-a-oracle", "bank_a"),
        ("fportal", 340, 350, tr("Federation portal", "連合ポータル"), "id-fed", "fed"),
        ("fmon", 670, 350, tr("Monitoring engine", "監視エンジン"), tr("id-fed, internal ingress, 1 replica", "id-fed・内部 ingress・1 レプリカ"), "fed"),
        ("worker", 340, 440, tr("Bank-A worker Job", "Bank-A ワーカー Job"), tr("id-bank-a-app (-worker if split)", "id-bank-a-app（split 時は -worker）"), "bank_a"),
        ("eval", 670, 440, tr("Evaluation Job", "評価 Job"), "id-eval", "obs"),
        ("probe", 340, 530, tr("Ops Jobs probe-a / restore-a", "運用 Job probe-a / restore-a"), "id-bank-a-app", "obs"),
        ("bankb", 670, 530, tr("Bank-B portal, oracle, worker", "Bank-B ポータル・オラクル・ワーカー"), tr("same set, own identities", "同じ構成・自行の ID"), "bank_b"),
    ]
    for cid, x, y, title, sub, theme in apps:
        d.chip(cid, x, y, title, sub, "container-apps", theme, 300, 60)
    d.chip(
        "sbx",
        340,
        620,
        tr("ACA sandbox group per bank", "銀行ごとの ACA サンドボックス グループ"),
        tr("DRILL_HOST; no identity, deny-all egress", "DRILL_HOST・ID なし・egress 全拒否"),
        None,
        "bank_a",
        300,
        56,
        dashed=True,
    )
    d.chip(
        "nsg",
        670,
        620,
        tr("NSG egress allow-list", "NSG egress 許可リスト"),
        tr("100–160 service tags, 170 VNet, 180 env IP, 4000 deny", "100–160 サービスタグ・170 VNet・180 環境 IP・4000 拒否"),
        "nsg",
        "deny",
        300,
        56,
    )
    d.chip(
        "agents",
        325,
        800,
        tr("snet-agents 10.60.4.0/24", "snet-agents 10.60.4.0/24"),
        tr("Hosted A1/A2/A5 (AGENT_HOST), same NSG", "ホステッド A1/A2/A5（AGENT_HOST）・同じ NSG"),
        "subnet",
        "ai",
        320,
        60,
        dashed=True,
    )
    d.chip("snapim", 665, 800, tr("snet-apim 10.60.3.0/27", "snet-apim 10.60.3.0/27"), tr("APIM outbound (AI_GATEWAY)", "APIM の送信（AI_GATEWAY）"), "subnet", "ai", 320, 60, dashed=True)

    d.zone("pe", 1010, 135, 365, 810, tr("snet-pe 10.60.2.0/24 — Private Endpoints", "snet-pe 10.60.2.0/24 ― Private Endpoint"), "azure", "private-endpoint")
    pes = [
        ("pe_sql", "pe-sql-bank-a", "privatelink.database.windows.net"),
        ("pe_st", "pe-st-bank-a-blob / -queue", "privatelink.blob / queue.core.windows.net"),
        ("pe_kv", "pe-kv-bank-a", "privatelink.vaultcore.azure.net"),
        ("pe_ai", "pe-ais-&lt;env&gt;", "privatelink.openai / cognitiveservices / services.ai"),
        ("pe_fsql", "pe-sql-fed", "privatelink.database.windows.net"),
        ("pe_ops", "pe-st-ops-blob", "privatelink.blob.core.windows.net"),
        ("pe_apim", "pe-apim (AI_GATEWAY)", "privatelink.azure-api.net"),
    ]
    rows_y = [180 + i * 82 for i in range(len(pes))]
    for (cid, title, sub), y in zip(pes, rows_y, strict=True):
        d.chip(cid, 1025, y, title, sub, "private-endpoint", "net", 335, 60, dashed=cid == "pe_apim")
    d.chip("dns", 1025, 180 + 7 * 82, tr("Private DNS zones (VNet links)", "Private DNS ゾーン（VNet リンク）"), tr("resolve each FQDN to its PE", "各 FQDN を PE に解決"), "dns-zone", "net", 335, 60)

    # ---- PaaS behind private endpoints
    d.zone("paas", 1410, 135, 290, 650, tr("PaaS (public access off)", "PaaS（公開アクセス無効）"), "shared")
    targets = [
        ("t_sql", tr("Bank-A SQL", "Bank-A SQL"), tr("Entra-only", "Entra 専用"), "sql-database"),
        ("t_st", tr("Bank-A Storage", "Bank-A Storage"), tr("containers, runs queue", "コンテナー・runs キュー"), "storage-account"),
        ("t_kv", tr("Bank-A Key Vault", "Bank-A Key Vault"), tr("evidence / receipt keys", "証跡鍵・レシート鍵"), "key-vault"),
        ("t_ai", "AI Services", tr("Data Zone / Standard models", "Data Zone／Standard モデル"), "azure-openai"),
        ("t_fsql", tr("Federation SQL", "連合 SQL"), tr("Entra-only (id-fed)", "Entra 専用（id-fed）"), "sql-database"),
        ("t_ops", "ops Storage", "eval-results", "storage-account"),
        ("t_apim", tr("APIM AI gateway", "APIM AI ゲートウェイ"), tr("→ snet-apim → pe-ais", "→ snet-apim → pe-ais"), None),
    ]
    ports = ["1433", "443", "443", "443", "1433", "443", "443"]
    for (cid, title, sub, icon), y, port, (pe_id, _, _) in zip(targets, rows_y, ports, pes, strict=True):
        d.chip(cid, 1425, y, title, sub, icon, "ai" if cid in ("t_ai", "t_apim") else "shared", 260, 60, dashed=cid == "t_apim")
        d.edge(pe_id, cid, port, "optin" if cid == "t_apim" else "data")

    # ---- Azure services reached through NSG service tags
    d.zone("tags", 1720, 135, 300, 650, tr("Azure services via NSG service tags (:443)", "NSG サービスタグ経由の Azure サービス（:443）"), "obs")
    svc = [
        ("s_entra", "Microsoft Entra ID", "AzureActiveDirectory (120)", "entra-id"),
        ("s_acr", "ACR / MCR", "AzureContainerRegistry (140), MCR (100)", "container-registry"),
        ("s_mon", "Azure Monitor", tr("AzureMonitor (130): App Insights", "AzureMonitor（130）：App Insights"), "app-insights"),
        ("s_arm", "Azure Resource Manager", tr("AzureResourceManager (160): Job start", "AzureResourceManager（160）：Job 起動"), "resource-group"),
        ("s_st", tr("Storage / platform", "Storage・基盤"), "Storage.JapanEast (150), AFD.FirstParty (110)", "storage-account"),
    ]
    for i, (cid, title, sub, icon) in enumerate(svc):
        d.chip(cid, 1735, 180 + i * 82, title, sub, icon, "obs", 270, 60)
    d.zone("law", 1720, 805, 300, 140, tr("Platform logs (no workload egress)", "基盤のログ（ワークロード egress なし）"), "obs")
    d.chip("s_law", 1735, 850, "Log Analytics", tr("CAE logs, diagnostic settings", "CAE ログ・診断設定"), "log-analytics", "obs", 270, 60)

    # ---- numbered connections
    d.edge("users", "ext", "①", "auth", exit=(1, 0.4), entry=(0, 0.5), points=[(300, 172), (300, 205)])
    d.edge("ext", "portal", "①", "auth", exit=(0.3, 1), entry=(0.3, 0))
    d.edge("ext", "fportal", "①②", "auth", exit=(0, 0.5), entry=(0, 0.5), points=[(332, 205), (332, 380)])
    d.edge("portal", "ext", "②", "receipt", exit=(0.75, 0), entry=(0.75, 1))
    d.edge("worker", "int", "⑥", "flow", exit=(1, 0.3), entry=(0.1, 1), points=[(655, 458), (655, 240), (700, 240)])
    d.edge("eval", "int", "⑨", "flow", exit=(1, 0.5), entry=(1, 0.5), points=[(978, 470), (978, 205)])
    d.edge("int", "oracle", "⑥⑨", "flow", exit=(0.5, 1), entry=(0.5, 0))
    d.edge("cae", "pe", "③④⑤⑦⑧⑨", "data", exit=(1, 0.45), entry=(0, 0.3556))
    d.edge("agents", "pe_ai", "⑬", "optin", exit=(0.5, 1), entry=(0, 0.8), points=[(485, 875), (995, 875), (995, 474)])
    d.edge("snapim", "pe_ai", "⑦′", "optin", exit=(1, 0.3), entry=(0, 0.5), points=[(1000, 818), (1000, 464)])
    d.edge("nsg", "tags", "⑩", "telemetry", exit=(1, 0.5), entry=(0, 0.75), points=[(1000, 648), (1000, 955), (1700, 955), (1700, 622)])
    d.edge("github", "s_entra", "⑪", "deploy", exit=(1, 0.3), entry=(1, 0.5), points=[(296, 283), (296, 80), (2030, 80), (2030, 210)])
    d.edge("opip", "paas", "⑫", "optin", exit=(0.5, 1), entry=(0.5, 1), points=[(155, 980), (1555, 980)])
    d.edge("cae", "inet", tr("✕ Internet", "✕ Internet"), "deny", exit=(0, 0.75), entry=(1, 0.5), points=[(300, 615), (300, 628)])
    d.edge("vnet", "prod", tr("✕ none", "✕ なし"), "deny", exit=(0, 0.75), entry=(1, 0.5))
    d.edge("worker", "sbx", "⑭", "optin", exit=(0, 0.5), entry=(0, 0.5), points=[(332, 470), (332, 648)])
    d.edge("probe", "bankb", tr("⑮ ✕ 403", "⑮ ✕ 403"), "deny", exit=(1, 0.5), entry=(0, 0.5))
    d.edge("cae", "s_law", "", "telemetry", exit=(0.5, 1), entry=(0, 0.5), points=[(655, 990), (1710, 990), (1710, 880)])

    # ---- connection table
    opt = tr("opt-in", "オプトイン")
    rows = [
        [
            "①",
            tr("Users, operators", "利用者・運用者"),
            tr("Bank and federation portals", "銀行・連合ポータル"),
            "HTTPS 443",
            tr("External ingress", "外部 ingress"),
            tr(
                "Entra user token; Easy Auth allowed apps; app roles Bank.&lt;bank&gt;.*, Federation.*", "Entra ユーザー トークン・Easy Auth 許可アプリ・アプリロール Bank.&lt;bank&gt;.*、Federation.*"
            ),
            "bank_stamp, federation.tf",
        ],
        [
            "②",
            tr("Bank portal (id-&lt;bank&gt;-app)", "銀行ポータル（id-&lt;bank&gt;-app）"),
            tr("Federation portal /api/ingest", "連合ポータル /api/ingest"),
            "HTTPS 443",
            tr("Env static IP (NSG 180) → external ingress", "環境の静的 IP（NSG 180）→ 外部 ingress"),
            tr("App role Ingest.&lt;bank&gt;: signed receipts, metric windows", "アプリロール Ingest.&lt;bank&gt;：署名付きレシート・指標窓"),
            "main.tf, identity.tf",
        ],
        [
            "③",
            tr("Bank portal, worker", "銀行ポータル・ワーカー"),
            tr("Own bank SQL", "自行 SQL"),
            "TDS 1433",
            "pe-sql-&lt;bank&gt;",
            tr("Entra-only admin id-&lt;bank&gt;-app (group with -worker when split)", "Entra 専用管理者 id-&lt;bank&gt;-app（split 時は -worker とのグループ）"),
            "bank_stamp",
        ],
        [
            "④",
            tr("Portal; worker and KEDA scaler", "ポータル・ワーカーと KEDA"),
            tr("Own Blob, runs queue", "自行 Blob・runs キュー"),
            "HTTPS 443",
            "pe-st-&lt;bank&gt;-blob / -queue",
            tr(
                "Portal: Message Sender (+ Blob Reader if split); worker: Processor, Reader, Blob Data Contributor",
                "ポータル：Message Sender（split 時は Blob Reader も）・ワーカー：Processor、Reader、Blob Data Contributor",
            ),
            "bank_stamp",
        ],
        [
            "⑤",
            tr("Worker; portal; id-fed", "ワーカー・ポータル・id-fed"),
            tr("Bank Key Vault keys", "銀行 Key Vault の鍵"),
            "HTTPS 443",
            "pe-kv-&lt;bank&gt;",
            tr(
                "Crypto User on evidence-signing (worker) / receipt-signing (portal); fed: Crypto Service Encryption User (verify only)",
                "Crypto User：証跡鍵はワーカー、レシート鍵はポータル・連合：Crypto Service Encryption User（検証のみ）",
            ),
            "bank_stamp",
        ],
        [
            "⑥",
            tr("Worker", "ワーカー"),
            tr("Own bank oracle", "自行オラクル"),
            "HTTPS 443",
            tr("Internal ingress", "内部 ingress"),
            tr("Easy Auth allow-list: own worker, own portal, id-eval, own hosted A2", "Easy Auth 許可リスト：自行ワーカー・自行ポータル・id-eval・自行ホステッド A2"),
            "bank_stamp",
        ],
        [
            "⑦",
            tr("Portals, workers, id-fed, id-eval", "ポータル・ワーカー・id-fed・id-eval"),
            "AI Services",
            "HTTPS 443",
            "pe-ais-&lt;env&gt; (AOAI_ENDPOINT)",
            tr("Cognitive Services OpenAI User; keys disabled", "Cognitive Services OpenAI User・キーは無効"),
            "ai.tf",
        ],
        [
            "⑦′",
            tr("Same callers", "同じ呼び出し元"),
            tr("APIM → AI Services", "APIM → AI Services"),
            "HTTPS 443",
            "pe-apim → snet-apim → pe-ais",
            tr(
                f"validate-azure-ad-token (UAMI client ids), token limit; APIM MI: OpenAI User ({opt})", f"validate-azure-ad-token（UAMI クライアント ID）・トークン上限・APIM MI：OpenAI User（{opt}）"
            ),
            "ai_gateway.tf",
        ],
        [
            "⑧",
            tr("Federation portal, monitoring engine", "連合ポータル・監視エンジン"),
            tr("Federation SQL", "連合 SQL"),
            "TDS 1433",
            "pe-sql-fed",
            tr("Entra-only admin id-fed", "Entra 専用管理者 id-fed"),
            "federation.tf",
        ],
        [
            "⑨",
            tr("Evaluation Job", "評価 Job"),
            tr("Oracles, portals; ops Storage", "オラクル・ポータル・ops Storage"),
            "HTTPS 443",
            tr("Internal / external ingress; pe-st-ops-blob", "内部 / 外部 ingress・pe-st-ops-blob"),
            tr(
                "Bank.&lt;bank&gt;.Reader, Federation.Reader, oracle allow-list; Blob Data Contributor on eval-results",
                "Bank.&lt;bank&gt;.Reader・Federation.Reader・オラクル許可・eval-results に Blob Data Contributor",
            ),
            "ops.tf, identity.tf",
        ],
        [
            "⑩",
            tr("Every workload UAMI", "全ワークロードの UAMI"),
            tr("Entra, ACR, Azure Monitor, ARM", "Entra・ACR・Azure Monitor・ARM"),
            "HTTPS 443",
            tr("NSG service tags 100–160", "NSG サービスタグ 100–160"),
            tr(
                "AcrPull; Monitoring Metrics Publisher (local auth off); portal: Jobs Operator on own worker",
                "AcrPull・Monitoring Metrics Publisher（ローカル認証無効）・ポータル：自行ワーカーの Jobs Operator",
            ),
            "identity.tf, bank_stamp",
        ],
        [
            "⑪",
            "GitHub Actions",
            tr("Entra, ARM, ACR", "Entra・ARM・ACR"),
            "HTTPS 443",
            tr("Public Azure endpoints (OIDC)", "Azure の公開エンドポイント（OIDC）"),
            tr("id-&lt;env&gt;-github: Reader, AcrPush, Container Apps Contributor, Jobs Operator", "id-&lt;env&gt;-github：Reader・AcrPush・Container Apps Contributor・Jobs Operator"),
            tr("ops.tf (GITHUB_REPO)", "ops.tf（GITHUB_REPO）"),
        ],
        [
            "⑫",
            tr("Operator IP", "運用者 IP"),
            tr("Bank and ops data plane", "銀行・ops のデータ面"),
            tr("per service", "サービスごと"),
            tr("Public endpoint IP rule", "公開エンドポイントの IP 規則"),
            tr(f"Same Entra RBAC; only when OPERATOR_IP is set ({opt})", f"同じ Entra RBAC・OPERATOR_IP 指定時のみ（{opt}）"),
            "main.tf, bank_stamp",
        ],
        [
            "⑬",
            tr("Hosted A1/A2/A5", "ホステッド A1/A2/A5"),
            tr("AI Services; own oracle (A2)", "AI Services・自行オラクル（A2）"),
            "HTTPS 443",
            tr("snet-agents → pe-ais / internal ingress", "snet-agents → pe-ais / 内部 ingress"),
            tr(f"Agent identity: OpenAI User; oracle_extra_callers ({opt})", f"エージェント ID：OpenAI User・oracle_extra_callers（{opt}）"),
            "agents.tf",
        ],
        [
            "⑭",
            tr("Worker", "ワーカー"),
            tr("Own ACA sandbox group", "自行 ACA サンドボックス グループ"),
            "HTTPS 443",
            tr("Sandbox group linked to cae-&lt;env&gt;", "cae-&lt;env&gt; に紐づくグループ"),
            tr(f"Container Apps SandboxGroup Data Owner ({opt})", f"Container Apps SandboxGroup Data Owner（{opt}）"),
            "agents.tf",
        ],
        [
            "⑮ ✕",
            tr("Bank-A identity (probe-a)", "Bank-A の ID（probe-a）"),
            tr("Bank-B data, federation decisions", "Bank-B のデータ・連合の判断"),
            "—",
            tr("Reachable, but no role", "到達はするがロールなし"),
            tr("Denied (403); probe-a records the expected denials as evidence", "拒否（403）・probe-a が想定どおりの拒否を証跡に記録"),
            "ops.tf",
        ],
        ["✕", "snet-cae / snet-agents", "Internet", "*", "NSG 4000", tr("Denied", "拒否"), "main.tf, agents.tf"],
        ["✕", tr("Any component", "全コンポーネント"), tr("Production payments", "本番決済"), "—", "—", tr("No route, credential or API (HG-AUTH)", "経路・資格情報・API なし（HG-AUTH）"), "—"],
    ]
    d.table(
        "conn",
        20,
        1010,
        2000,
        330,
        tr("Connection table", "接続表"),
        ["#", tr("From (identity)", "接続元（ID）"), tr("To", "接続先"), tr("Protocol", "プロトコル"), tr("Path / DNS", "経路・DNS"), tr("Authorisation", "認可"), tr("Defined in", "定義")],
        rows,
        "net",
    )
    d.legend(1356, ["auth", "receipt", "flow", "data", "telemetry", "deploy", "optin", "deny"], ["entra", "github", "bank_a", "bank_b", "fed", "shared", "ai", "obs", "net", "deny"])
    d.footer(
        tr(
            "Source: infra/*.tf, infra/modules/bank_stamp, src/factory (callers) / Design view, not deployment evidence / Generated by tools/gen_diagrams.py",
            "出典：infra/*.tf, infra/modules/bank_stamp, src/factory（呼び出し元）／ 設計図でありデプロイ実績ではない ／ 生成：tools/gen_diagrams.py",
        )
    )
    return d


DIAGRAMS = [overview, bank_stamp, federation, network, identity, observability, cicd, flow_run, flow_evidence, flow_cab, flow_monitor, flow_ops, dependencies, connectivity]
PNG_FALLBACK = re.compile(r'</foreignObject><image [^>]*?xlink:href="data:image/png;base64,[^"]*"[^>]*/></switch>')


def drawio_cli() -> str:
    for cand in ("drawio", "draw.io", "/Applications/draw.io.app/Contents/MacOS/draw.io"):
        path = shutil.which(cand) or (cand if Path(cand).exists() else None)
        if path:
            return path
    sys.exit("draw.io CLI not found (install draw.io desktop, e.g. `brew install --cask drawio`)")


def out_name(slug: str, lang: str, ext: str) -> str:
    return f"{slug}{'' if lang == 'en' else '.' + lang}{ext}"


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate docs/images/*.drawio.svg architecture diagrams.")
    ap.add_argument("--xml-only", action="store_true", help="write .drawio sources to build/diagrams only")
    ap.add_argument("--png", type=Path, help="also export PNG previews to this directory")
    ap.add_argument("--lang", choices=LANGS, action="append", help="language to build (repeatable; default: all). en → NN-*.drawio.svg, ja → NN-*.ja.drawio.svg")
    ap.add_argument("only", nargs="*", help="diagram slugs to build (default: all)")
    args = ap.parse_args()

    builds: list[tuple[str, Diagram]] = []
    for lang in args.lang or LANGS:
        set_lang(lang)
        builds += [(lang, d) for d in (f() for f in DIAGRAMS) if not args.only or any(d.slug.startswith(o) for o in args.only)]
    set_lang("en")

    if args.xml_only:
        out = ROOT / "build" / "diagrams"
        out.mkdir(parents=True, exist_ok=True)
        for lang, d in builds:
            path = out / out_name(d.slug, lang, ".drawio")
            path.write_text(d.xml(), encoding="utf-8")
            print(path)
        return

    cli = drawio_cli()
    with tempfile.TemporaryDirectory() as tmp:
        for lang, d in builds:
            src = Path(tmp) / out_name(d.slug, lang, ".drawio")
            src.write_text(d.xml(), encoding="utf-8")
            dst = IMAGES / out_name(d.slug, lang, ".drawio.svg")
            subprocess.run([cli, "--export", "--format", "svg", "--embed-diagram", "--theme", "light", "--output", str(dst), str(src)], check=True, capture_output=True)
            svg = dst.read_text(encoding="utf-8")
            # draw.io adds a rasterised PNG fallback for every HTML label (megabytes); browsers render foreignObject.
            svg = PNG_FALLBACK.sub("</foreignObject></switch>", svg)
            dst.write_text(svg, encoding="utf-8")
            print(f"{dst.relative_to(ROOT)} ({len(svg.encode()) // 1024} KiB)")
            if args.png:
                args.png.mkdir(parents=True, exist_ok=True)
                subprocess.run([cli, "--export", "--format", "png", "--scale", "1", "--output", str(args.png / out_name(d.slug, lang, ".png")), str(src)], check=True, capture_output=True)


if __name__ == "__main__":
    main()
