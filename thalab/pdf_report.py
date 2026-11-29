"""Create downloadable reports entirely in memory."""
from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


@lru_cache(maxsize=1)
def _report_fonts() -> tuple[str, str]:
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
