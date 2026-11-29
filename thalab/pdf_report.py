"""Create downloadable reports entirely in memory."""
from __future__ import annotations

from functools import lru_cache
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
import sys
from xml.sax.saxutils import escape


_RENDERER_WHEEL = Path(__file__).resolve().parents[1] / "vendor" / "reportlab-4.5.1-py3-none-any.whl"


@lru_cache(maxsize=1)
def _report_fonts() -> tuple[str, str]:
    import reportlab
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    bundled = Path(reportlab.__file__).parent / "fonts"
    for regular, bold in [
        (Path("C:/Windows/Fonts/tahoma.ttf"), Path("C:/Windows/Fonts/tahomabd.ttf")),
        (Path("/usr/share/fonts/truetype/tlwg/Garuda.ttf"), Path("/usr/share/fonts/truetype/tlwg/Garuda-Bold.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
        (bundled / "Vera.ttf", bundled / "VeraBd.ttf"),
    ]:
        if regular.is_file() and bold.is_file():
            pdfmetrics.registerFont(TTFont("ThalReport", str(regular)))
            pdfmetrics.registerFont(TTFont("ThalReportBold", str(bold)))
            return "ThalReport", "ThalReportBold"
    return "Helvetica", "Helvetica-Bold"


def build_pdf_report(title: str, subtitle: str, sections: list[tuple[str, list[str]]]) -> bytes:
    # Cloud can update source files while its Python environment still lacks ReportLab.
    # This official pure-Python wheel can be imported directly without a runtime install.
    if find_spec("reportlab") is None and _RENDERER_WHEEL.is_file():
        wheel_path = str(_RENDERER_WHEEL)
        if wheel_path not in sys.path:
            sys.path.append(wheel_path)

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    regular, bold = _report_fonts()
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, leftMargin=20*mm, rightMargin=20*mm,
                                 topMargin=27*mm, bottomMargin=22*mm, title=title, author="ThalLink Laboratory")
    ink, red = colors.HexColor("#28212A"), colors.HexColor("#93172E")
    heading = ParagraphStyle("Heading", fontName=bold, textColor=red, fontSize=13, leading=19,
                             spaceBefore=12, spaceAfter=4, keepWithNext=True)
    body = ParagraphStyle("Body", fontName=regular, fontSize=10, leading=15, textColor=ink, spaceAfter=4)
    title_style = ParagraphStyle("Title", parent=heading, fontSize=22, leading=28, spaceBefore=0)
    story = [Paragraph(escape(title), title_style), Paragraph(escape(subtitle), body), Spacer(1, 5*mm)]

    def draw_chrome(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(red)
        canvas.rect(0, A4[1]-18*mm, A4[0], 18*mm, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont(bold, 12)
        canvas.drawString(20*mm, A4[1]-11*mm, "ThalLink Laboratory")
        canvas.setFillColor(ink)
        canvas.setFont(regular, 8)
        canvas.drawString(20*mm, 12*mm, "Laboratory decision support  |  Research prototype")
        canvas.drawRightString(A4[0]-20*mm, 12*mm, str(doc.page))
        canvas.restoreState()

    for name, lines in sections:
        story.append(Paragraph(escape(name), heading))
        for line in lines:
            story.append(Paragraph(escape(str(line)).replace("\n", "<br/>"), body))
    document.build(story, onFirstPage=draw_chrome, onLaterPages=draw_chrome)
    return output.getvalue()


def report_download_options(title: str, subtitle: str, sections: list[tuple[str, list[str]]],
                            file_name: str, label: str) -> dict[str, str | bytes]:
    try:
        data = build_pdf_report(title, subtitle, sections)
    except ModuleNotFoundError as error:
        if (error.name or "").split(".", 1)[0] != "reportlab":
            raise
    else:
        return dict(label=label, data=data, file_name=file_name, mime="application/pdf")

    instructions = "เปิดไฟล์นี้ในเบราว์เซอร์ แล้วเลือกพิมพ์ → บันทึกเป็น PDF"
    parts = [
        '<!doctype html><html lang="th"><head><meta charset="utf-8">',
        f'<title>{escape(title)}</title>',
        '<style>@page{size:A4;margin:18mm}body{max-width:52rem;margin:2rem auto;padding:0 1rem;'
        'font:1rem/1.55 Tahoma,sans-serif;color:#292329;overflow-wrap:anywhere}'
        'h1,h2{color:#831329;break-after:avoid}li{white-space:pre-wrap}'
        '@media print{.print-help{display:none}body{margin:0;padding:0}}</style></head><body>',
        f'<p class="print-help">{instructions}</p><header><p>ThalLink Laboratory</p>',
        f'<h1>{escape(title)}</h1><p>{escape(subtitle)}</p></header>',
    ]
    for heading, lines in sections:
        parts.append(f'<section><h2>{escape(heading)}</h2><ul>')
        parts.extend(f'<li>{escape(str(line))}</li>' for line in lines)
        parts.append('</ul></section>')
    parts.append('<footer>Laboratory decision support | Research prototype</footer></body></html>')
    return dict(label="ดาวน์โหลดรายงานสำหรับพิมพ์ (HTML)", data="".join(parts).encode("utf-8"),
                file_name=file_name.removesuffix(".pdf") + ".html", mime="text/html", help=instructions)
