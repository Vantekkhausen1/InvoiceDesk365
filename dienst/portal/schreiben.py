"""Schriftverkehr: DIN-5008-Brief (PDF & Word), E-Mail-Entwurf (.eml) mit Signatur, Gesamt-PDF & ZIP."""
from __future__ import annotations

import html
import io
import os
import re
import zipfile
from datetime import date
from email.message import EmailMessage
from typing import Any

# Standard-Absender (1:1 abgeleitet aus Briefkopf_Nicole_Jahn_Vorlage.dotx).
# Über Umgebungsvariablen (SENDER_*) jederzeit ohne Code-Änderung überschreibbar.
_DEFAULT_SENDER = {
    "name": "Nicole Jahn",
    "initials": "NJ",
    "street": "Bahnhofstraße 25",
    "city_long": "06800 Raguhn-Jeßnitz OT Jeßnitz",
    "city_short": "06800 Raguhn-Jeßnitz",
    "return_line": "Nicole Jahn · Bahnhofstr. 25 · 06800 Raguhn-Jeßnitz",
    "phone": "0177 2167548",
    "email": "nicole.jahn@famfreiheit.de",
    "bank": "Kreissparkasse Anhalt-Bitterfeld",
    "iban": "DE82 8005 3722 0400 0534 54",
    "bic": "NOLADE21BTF",
    "closing": "Mit besten Grüßen",
}

MONATE_DE = (
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
)

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")


def sender_config() -> dict[str, str]:
    """Liest Absender-/Briefkopfdaten aus Umgebungsvariablen mit hinterlegtem Standardprofil."""
    s = dict(_DEFAULT_SENDER)
    env_map = {
        "name": "SENDER_NAME",
        "initials": "SENDER_INITIALS",
        "street": "SENDER_STREET",
        "city_long": "SENDER_CITY_LONG",
        "city_short": "SENDER_CITY_SHORT",
        "return_line": "SENDER_RETURN_LINE",
        "phone": "SENDER_PHONE",
        "email": "SENDER_EMAIL",
        "bank": "SENDER_BANK",
        "iban": "SENDER_IBAN",
        "bic": "SENDER_BIC",
        "closing": "SENDER_CLOSING",
    }
    for key, env_name in env_map.items():
        val = os.environ.get(env_name)
        if val is not None and val.strip():
            s[key] = val.strip()
    return s


def datum_lang_de(d: date | None = None) -> str:
    d = d or date.today()
    return f"{d.day}. {MONATE_DE[d.month - 1]} {d.year}"


def fmt_bytes(num: int) -> str:
    if num >= 1024 * 1024:
        return f"{num / (1024 * 1024):.1f} MB".replace(".", ",")
    if num >= 1024:
        return f"{num / 1024:.0f} KB"
    return f"{num} B"


def _xml_esc(s: Any) -> str:
    return html.escape("" if s is None else str(s), quote=False)


# ---------------------------------------------------------------------------
# E-Mail-Signatur & HTML-Text
# ---------------------------------------------------------------------------
def signatur_text(include_bank: bool = True, sender: dict[str, str] | None = None) -> str:
    s = sender or sender_config()
    lines = [
        s["closing"],
        "",
        s["name"],
        f"{s['street']} · {s['city_long']}",
        f"Tel.: {s['phone']}",
        f"E-Mail: {s['email']}",
    ]
    if include_bank and s.get("iban"):
        lines += ["--", s["bank"], f"IBAN: {s['iban']}", f"BIC: {s['bic']}"]
    return "\n".join(lines)


def signatur_html(include_bank: bool = True, sender: dict[str, str] | None = None) -> str:
    """Inline-CSS-Tabellensignatur (Outlook-, Apple-Mail- & Webmail-kompatibel, ohne externe Bilder)."""
    s = sender or sender_config()
    tel_href = re.sub(r"[^+\d]", "", s["phone"])
    if tel_href.startswith("0"):
        tel_href = "+49" + tel_href[1:]
    bank_row = ""
    if include_bank and s.get("iban"):
        bank_row = (
            '<tr><td colspan="2" style="padding:10px 0 0 0;">'
            '<table cellpadding="0" cellspacing="0" border="0" '
            'style="border-collapse:collapse;width:100%;border-top:1px solid #BBBBBB;">'
            '<tr><td style="padding:7px 0 0 0;font-size:11px;color:#7A7A7A;line-height:1.4;">'
            f"{html.escape(s['bank'])} &middot; IBAN: {html.escape(s['iban'])} &middot; BIC: {html.escape(s['bic'])}"
            "</td></tr></table></td></tr>"
        )
    return (
        '<table cellpadding="0" cellspacing="0" border="0" '
        'style="border-collapse:collapse;font-family:Calibri,Arial,Helvetica,sans-serif;'
        'font-size:13px;line-height:1.45;color:#222222;max-width:560px;margin-top:16px;">'
        '<tr><td colspan="2" style="padding:0 0 12px 0;font-size:13px;color:#222222;">'
        f"{html.escape(s['closing'])}</td></tr>"
        '<tr><td style="vertical-align:top;padding:2px 14px 0 0;width:44px;">'
        '<table cellpadding="0" cellspacing="0" border="0" '
        'style="border-collapse:collapse;width:42px;height:42px;background-color:#3A3A3A;">'
        '<tr><td align="center" valign="middle" '
        'style="width:42px;height:42px;background-color:#3A3A3A;color:#FFFFFF;'
        'font-family:Calibri,Arial,Helvetica,sans-serif;font-size:16px;font-weight:bold;text-align:center;">'
        f"{html.escape(s['initials'])}</td></tr></table></td>"
        '<td style="vertical-align:top;border-left:2px solid #3A3A3A;padding:0 0 0 14px;">'
        f'<div style="font-size:15px;font-weight:bold;color:#3A3A3A;line-height:1.2;margin:0 0 3px 0;">{html.escape(s["name"])}</div>'
        f'<div style="font-size:12px;color:#555555;line-height:1.45;margin:0 0 6px 0;">{html.escape(s["street"])} &middot; {html.escape(s["city_long"])}</div>'
        '<div style="font-size:12px;color:#3A3A3A;line-height:1.5;margin:0;">'
        f'<span style="color:#7A7A7A;">Tel.:</span> <a href="tel:{html.escape(tel_href)}" style="color:#3A3A3A;text-decoration:none;">{html.escape(s["phone"])}</a><br>'
        f'<span style="color:#7A7A7A;">E-Mail:</span> <a href="mailto:{html.escape(s["email"])}" style="color:#3A3A3A;text-decoration:none;">{html.escape(s["email"])}</a>'
        "</div></td></tr>"
        f"{bank_row}</table>"
    )


def text_html(text: str, include_signature: bool = False, include_bank: bool = True,
              sender: dict[str, str] | None = None) -> str:
    absaetze = "".join(
        f"<p style=\"margin:0 0 10px 0;\">{html.escape(a.strip()).replace(chr(10), '<br>')}</p>"
        for a in text.strip().split("\n\n") if a.strip()
    )
    sig = signatur_html(include_bank=include_bank, sender=sender) if include_signature else ""
    return (
        "<div style=\"font-family:Calibri,Segoe UI,Arial,sans-serif;font-size:14px;color:#1B2233;line-height:1.5;\">"
        f"{absaetze}{sig}</div>"
    )


# ---------------------------------------------------------------------------
# Word-Brief (DIN 5008 mit NJ-Briefkopf & Fußzeile)
# ---------------------------------------------------------------------------
def _set_cell_shading(cell: Any, hex_color: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_color.lstrip("#"))
    tc_pr.append(shd)


def _set_cell_borders(cell: Any, top: str | None = None, bottom: str | None = None,
                      left: str | None = None, right: str | None = None, sz: int = 4) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for side, color in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        el = OxmlElement(f"w:{side}")
        if color:
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), color.lstrip("#"))
        else:
            el.set(qn("w:val"), "none")
        borders.append(el)
    tc_pr.append(borders)


def _set_table_no_borders(table: Any) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "none")
        borders.append(el)
    tbl_pr.append(borders)


def brief_docx(absender: str, empfaenger: str, betreff: str, zeichen: str, text: str,
               anlagen: list[str], datum: date, *, ihre_nachricht_vom: str = "",
               mein_zeichen: str = "", betreff2: str = "", include_bank: bool = True,
               sender: dict[str, str] | None = None) -> bytes:
    """Geschäftsbrief nach DIN 5008 (Form B) mit NJ-Briefkopf & 3-spaltiger Fußzeile."""
    from docx import Document
    from docx.enum.table import WD_ALIGN_VERTICAL
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    s = sender or sender_config()
    dark = RGBColor(0x3A, 0x3A, 0x3A)
    gray = RGBColor(0x7A, 0x7A, 0x7A)
    body_c = RGBColor(0x22, 0x22, 0x22)

    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
    sec.left_margin, sec.right_margin, sec.top_margin, sec.bottom_margin = Cm(2.5), Cm(2.0), Cm(2.8), Cm(2.6)
    sec.header_distance, sec.footer_distance = Cm(1.2), Cm(1.1)
    sec.different_first_page_header_footer = True
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)
    st.font.color.rgb = body_c
    st.paragraph_format.space_after = Pt(0)

    # Kopfzeile Seite 1 (NJ-Badge links, Absender rechts)
    abs_lines = [x.strip() for x in absender.strip().splitlines() if x.strip()]
    head_name = abs_lines[0] if abs_lines else s["name"]
    head_addr = " · ".join(abs_lines[1:]) if len(abs_lines) > 1 else f"{s['street']} · {s['city_long']}"
    hdr = sec.first_page_header
    hdr.paragraphs[0].text = ""
    htbl = hdr.add_table(rows=1, cols=2, width=Cm(16.5))
    _set_table_no_borders(htbl)
    c0, c1 = htbl.rows[0].cells
    c0.width, c1.width = Cm(1.6), Cm(14.9)
    c0.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_shading(c0, "#3A3A3A")
    _set_cell_borders(c0)
    p0 = c0.paragraphs[0]
    p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r0 = p0.add_run(s["initials"] if not abs_lines else "".join(w[0] for w in abs_lines[0].split()[:2]).upper() or s["initials"])
    r0.bold, r0.font.size, r0.font.color.rgb = True, Pt(15), RGBColor(0xFF, 0xFF, 0xFF)
    _set_cell_borders(c1)
    c1.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p1 = c1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    rn = p1.add_run(head_name + "\n")
    rn.bold, rn.font.size, rn.font.color.rgb = True, Pt(14), dark
    ra = p1.add_run(f"{head_addr}\nTel. {s['phone']} · {s['email']}")
    ra.font.size, ra.font.color.rgb = Pt(8), gray

    # Kopfzeile Folgeseiten
    shdr = sec.header
    sp = shdr.paragraphs[0]
    sp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    sr = sp.add_run(head_name)
    sr.bold, sr.font.size, sr.font.color.rgb = True, Pt(9), dark

    # 3-spaltige Fußzeile Seite 1
    ftr = sec.first_page_footer
    ftr.paragraphs[0].text = ""
    ftbl = ftr.add_table(rows=1, cols=3, width=Cm(16.5))
    _set_table_no_borders(ftbl)
    f_cols = [
        f"{s['name']}\n{s['street']}\n{s['city_short']}" if not abs_lines else "\n".join(abs_lines[:3]),
        f"Tel.: {s['phone']}\nE-Mail: {s['email']}",
        f"{s['bank']}\nIBAN: {s['iban']}\nBIC: {s['bic']}" if (include_bank and s.get("iban")) else "",
    ]
    for idx, ftxt in enumerate(f_cols):
        cell = ftbl.rows[0].cells[idx]
        cell.width = Cm(5.5)
        _set_cell_borders(cell, top="#CCCCCC", sz=4)
        fp = cell.paragraphs[0]
        fp.paragraph_format.space_before = Pt(4)
        fr = fp.add_run(ftxt)
        fr.font.size, fr.font.color.rgb = Pt(7.5), gray

    def para(t: str = "", bold=False, size=None, color=None, align=None, after=0, before=0):
        p = doc.add_paragraph()
        r = p.add_run(t)
        r.bold = bold
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = color
        if align:
            p.alignment = align
        p.paragraph_format.space_after = Pt(after)
        p.paragraph_format.space_before = Pt(before)
        return p

    # Rücksendeangabe + Empfänger (als echte Absatz-Elemente im Dokumentkörper)
    zeile = " · ".join(abs_lines) if abs_lines else s["return_line"]
    para(zeile, size=7.5, color=gray, before=18, after=4)
    for z in empfaenger.strip().splitlines():
        para(z, size=10.5, after=0)
    para(after=16)

    # Bezugs-/Datumszeile (kein Clipping)
    meta_parts = []
    if zeichen:
        meta_parts.append(f"Ihr Zeichen: {zeichen}")
    if ihre_nachricht_vom:
        meta_parts.append(f"Ihre Nachricht vom: {ihre_nachricht_vom}")
    if mein_zeichen:
        meta_parts.append(f"Mein Zeichen: {mein_zeichen}")
    para(datum_lang_de(datum), align=WD_ALIGN_PARAGRAPH.RIGHT, size=10, color=dark, after=12)
    para(betreff, bold=True, size=11, color=dark, after=2 if (betreff2 or meta_parts) else 12)
    if betreff2:
        para(betreff2, bold=True, size=10.5, color=dark, after=2 if meta_parts else 12)
    if meta_parts:
        para("  |  ".join(meta_parts), size=8.5, color=gray, after=12)

    for absatz in text.strip().split("\n\n"):
        if absatz.strip():
            para(absatz.strip(), after=9)

    if anlagen:
        para(after=8)
        para("Anlagen", bold=True, size=9.5, color=dark, after=2)
        for a in anlagen:
            para(f"– {a}", size=9.2, color=dark, after=1)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# DIN 5008 Anschreiben-PDF (ReportLab, exakt NJ-Briefkopf)
# ---------------------------------------------------------------------------
def _draw_nj_badge(c: Any, x: float, y: float, size: float, initials: str = "NJ") -> None:
    from reportlab.lib import colors
    c.saveState()
    c.setFillColor(colors.HexColor("#3A3A3A"))
    c.rect(x, y, size, size, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 14.5 if size >= 40 else 10.5)
    c.drawCentredString(x + size / 2, y + size / 2 - (5 if size >= 40 else 3.6), initials)
    c.restoreState()


def brief_pdf(
    empfaenger_name: str,
    empfaenger_anschrift: str = "",
    *,
    ihr_zeichen: str = "-",
    ihre_nachricht_vom: str = "-",
    mein_zeichen: str = "-",
    datum: date | None = None,
    datum_text: str | None = None,
    betreff1: str = "",
    betreff2: str = "",
    anrede: str = "Sehr geehrte Damen und Herren,",
    body_text: str = "",
    anlagen_list: list[str] | None = None,
    include_bank: bool = True,
    sender: dict[str, str] | None = None,
) -> bytes:
    """Erzeugt ein DIN-5008-Form-B-Anschreiben als PDF im exakten NJ-Design."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    s = sender or sender_config()
    col_dark = colors.HexColor("#3A3A3A")
    col_text = colors.HexColor("#222222")
    col_gray = colors.HexColor("#7A7A7A")
    page_w, page_h = A4

    datum_str = datum_text or datum_lang_de(datum)
    st_body = ParagraphStyle("NJBody", fontName="Helvetica", fontSize=10, leading=14.2, textColor=col_text, spaceAfter=8)
    st_bold = ParagraphStyle("NJBold", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=col_text, spaceAfter=2)
    st_meta = ParagraphStyle("NJMeta", fontName="Helvetica", fontSize=8, leading=11, textColor=col_text)
    st_lbl = ParagraphStyle("NJLbl", fontName="Helvetica", fontSize=8, leading=11, textColor=col_gray)

    def draw_first(c: Any, _doc: Any) -> None:
        c.saveState()
        # Falzmarken DIN 5008 Form B
        c.setStrokeColor(colors.HexColor("#999999"))
        c.setLineWidth(0.4)
        c.line(3.5 * mm, page_h - 105 * mm, 8.5 * mm, page_h - 105 * mm)
        c.line(3.5 * mm, page_h - 148.5 * mm, 11 * mm, page_h - 148.5 * mm)
        c.line(3.5 * mm, page_h - 210 * mm, 8.5 * mm, page_h - 210 * mm)

        # NJ-Badge & Absender
        _draw_nj_badge(c, 25 * mm, page_h - 28 * mm, 15.5 * mm, s["initials"])
        c.setFillColor(col_dark)
        c.setFont("Helvetica-Bold", 14)
        c.drawRightString(page_w - 20 * mm, page_h - 18.5 * mm, s["name"])
        c.setFillColor(col_gray)
        c.setFont("Helvetica", 8)
        c.drawRightString(page_w - 20 * mm, page_h - 23 * mm, f"{s['street']} · {s['city_long']}")
        c.drawRightString(page_w - 20 * mm, page_h - 26.8 * mm, f"Tel. {s['phone']} · {s['email']}")

        # Rücksendeangabe + Empfänger links (Fensterbriefumschlag)
        rx = 25 * mm
        ry = page_h - 50 * mm
        c.setFont("Helvetica", 7.3)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(rx, ry, s["return_line"])
        c.setStrokeColor(colors.HexColor("#999999"))
        c.line(rx, ry - 1.5 * mm, rx + 82 * mm, ry - 1.5 * mm)

        c.setFillColor(col_text)
        c.setFont("Helvetica", 10)
        ey = ry - 8 * mm
        lines = ([empfaenger_name] if empfaenger_name else []) + (empfaenger_anschrift or "").splitlines()
        for line in lines:
            if line.strip():
                c.drawString(rx, ey, line.strip())
                ey -= 4.8 * mm

        # Infoblock rechts (dynamische Höhe -> kein Clipping!)
        info_data = [
            [Paragraph("Ihr Zeichen", st_lbl), Paragraph(f"<b>{_xml_esc(ihr_zeichen or '-')}</b>", st_meta)],
            [Paragraph("Ihre Nachricht vom", st_lbl), Paragraph(_xml_esc(ihre_nachricht_vom or "-"), st_meta)],
            [Paragraph("Mein Zeichen", st_lbl), Paragraph(_xml_esc(mein_zeichen or "-"), st_meta)],
            [Paragraph("Telefon", st_lbl), Paragraph(_xml_esc(s["phone"]), st_meta)],
            [Paragraph("E-Mail", st_lbl), Paragraph(_xml_esc(s["email"]), st_meta)],
            [Paragraph("Datum", st_lbl), Paragraph(_xml_esc(datum_str), st_meta)],
        ]
        it = Table(info_data, colWidths=[30 * mm, 44 * mm])
        it.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ]))
        _iw, ih = it.wrap(74 * mm, 50 * mm)
        it.drawOn(c, page_w - 20 * mm - 74 * mm, page_h - 48 * mm - ih)

        # 3-spaltige Fußzeile
        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.setLineWidth(0.5)
        c.line(25 * mm, 24 * mm, page_w - 20 * mm, 24 * mm)
        c.setFillColor(col_dark)
        c.setFont("Helvetica", 7.8)
        cols_x = [25 * mm, 82 * mm, 134 * mm]
        c.drawString(cols_x[0], 19.5 * mm, s["name"])
        c.drawString(cols_x[0], 15.8 * mm, s["street"])
        c.drawString(cols_x[0], 12.1 * mm, s["city_short"])
        c.drawString(cols_x[1], 19.5 * mm, f"Tel.: {s['phone']}")
        c.drawString(cols_x[1], 15.8 * mm, f"E-Mail: {s['email']}")
        if include_bank and s.get("iban"):
            c.drawString(cols_x[2], 19.5 * mm, s["bank"])
            c.drawString(cols_x[2], 15.8 * mm, f"IBAN: {s['iban']}")
            c.drawString(cols_x[2], 12.1 * mm, f"BIC: {s['bic']}")
        c.restoreState()

    def draw_later(c: Any, doc: Any) -> None:
        c.saveState()
        c.setFillColor(col_dark)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(25 * mm, page_h - 16 * mm, s["name"])
        c.setFillColor(col_gray)
        c.setFont("Helvetica", 8)
        c.drawRightString(page_w - 20 * mm, page_h - 16 * mm, f"Seite {doc.page}")
        c.setStrokeColor(colors.HexColor("#BBBBBB"))
        c.setLineWidth(0.5)
        c.line(25 * mm, page_h - 18.5 * mm, page_w - 20 * mm, page_h - 18.5 * mm)
        c.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=25 * mm, rightMargin=20 * mm,
        topMargin=98 * mm, bottomMargin=29 * mm,
        title=betreff1 or f"Brief {s['name']}",
        author=s["name"],
    )
    story: list[Any] = []
    if betreff1:
        story.append(Paragraph(_xml_esc(betreff1), st_bold))
    if betreff2:
        story.append(Paragraph(_xml_esc(betreff2), st_bold))
    story.append(Spacer(1, 14))
    if anrede.strip():
        story.append(Paragraph(_xml_esc(anrede.strip()), st_body))
    cleaned_body = (body_text or "").strip()
    for p in cleaned_body.split("\n\n"):
        if p.strip():
            story.append(Paragraph(_xml_esc(p).replace("\n", "<br/>"), st_body))
    # Grußformel nur ergänzen, wenn nicht bereits im Freitext enthalten
    low_body = cleaned_body.lower()
    if "mit besten grüßen" not in low_body and "mit freundlichen grüßen" not in low_body:
        story.append(Spacer(1, 14))
        story.append(Paragraph(_xml_esc(s["closing"]), st_body))
        story.append(Spacer(1, 22))
        story.append(Paragraph(_xml_esc(s["name"]), st_body))

    if anlagen_list:
        story.append(Spacer(1, 10))
        st_anl = ParagraphStyle("NJAnl", fontName="Helvetica", fontSize=8.8, leading=12.5, textColor=col_dark)
        anl_html = "<b>Anlagen:</b><br/>" + "<br/>".join(
            f"{idx}. {_xml_esc(a)}" for idx, a in enumerate(anlagen_list, 1)
        )
        story.append(Paragraph(anl_html, st_anl))

    doc.build(story, onFirstPage=draw_first, onLaterPages=draw_later)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Gesamt-PDF (Anschreiben + Anlagenverzeichnis + PDFs/Bilder + Lesezeichen)
# ---------------------------------------------------------------------------
def _image_bytes_to_pdf(raw: bytes, label: str) -> bytes:
    from PIL import Image
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    page_w, page_h = A4
    img = Image.open(io.BytesIO(raw))
    if img.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        if img.mode == "P":
            img = img.convert("RGBA")
        bg.paste(img, mask=img.split()[-1] if "A" in img.mode else None)
        img = bg
    else:
        img = img.convert("RGB")
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFillColor(colors.HexColor("#7A7A7A"))
    c.setFont("Helvetica", 7.5)
    c.drawString(16 * mm, page_h - 10 * mm, f"Anlage: {label}")
    max_w, max_h = page_w - 28 * mm, page_h - 28 * mm
    iw, ih = img.size
    scale = min(max_w / max(iw, 1), max_h / max(ih, 1))
    dw, dh = iw * scale, ih * scale
    tmp = io.BytesIO()
    img.save(tmp, format="JPEG", quality=92)
    tmp.seek(0)
    c.drawImage(ImageReader(tmp), (page_w - dw) / 2, (page_h - 14 * mm - dh) / 2, dw, dh)
    c.showPage()
    c.save()
    return buf.getvalue()


def anlagen_deckblatt_pdf(title: str, bezug: str, entries: list[dict[str, Any]],
                          skipped: list[str] | None = None,
                          sender: dict[str, str] | None = None) -> bytes:
    """Erzeugt ein sauber formatiertes Anlagenverzeichnis als PDF."""
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table

    from .berichte import _draw_report_chrome, _report_doc, _st_h1, _st_kicker, _st_sub, _st_td, _st_th, _table_style

    s = sender or sender_config()
    buf = io.BytesIO()
    doc = _report_doc(buf, f"Anlagenverzeichnis – {title}", sender=s)
    story: list[Any] = [
        Paragraph("ANLAGENVERZEICHNIS", _st_kicker()),
        Paragraph(_xml_esc(title), _st_h1()),
        Paragraph(f"Bezug: {_xml_esc(bezug)} &nbsp;|&nbsp; Erstellt am {datum_lang_de()}", _st_sub()),
        Spacer(1, 10),
    ]
    rows = [[
        Paragraph("Nr.", _st_th()), Paragraph("Bezeichnung / Dateiname", _st_th()),
        Paragraph("Quelle", _st_th()), Paragraph("Seiten", _st_th()), Paragraph("Größe", _st_th()),
    ]]
    for i, e in enumerate(entries, 1):
        rows.append([
            Paragraph(str(i), _st_td()),
            Paragraph(_xml_esc(e.get("name", "")), _st_td()),
            Paragraph(_xml_esc(e.get("source", "Vorgang")), _st_td()),
            Paragraph(str(e.get("pages", "–")), _st_td()),
            Paragraph(fmt_bytes(int(e.get("size", 0))), _st_td()),
        ])
    t = Table(rows, colWidths=[12 * mm, 88 * mm, 32 * mm, 16 * mm, 22 * mm], repeatRows=1)
    t.setStyle(_table_style())
    story.append(t)
    if skipped:
        story.append(Spacer(1, 10))
        note = "Hinweis: Folgende nicht-PDF/Bild-Dateien konnten nicht direkt eingebettet werden (in E-Mail/ZIP enthalten): " + ", ".join(skipped)
        story.append(Paragraph(_xml_esc(note), _st_td(color=colors.HexColor("#7A7A7A"), size=7.6)))

    def _chrome(c: Any, d: Any) -> None:
        _draw_report_chrome(c, d, sender=s)

    doc.build(story, onFirstPage=_chrome, onLaterPages=_chrome)
    return buf.getvalue()


def gesamt_pdf_mit_info(
    anschreiben_pdf: bytes,
    anhaenge: list[tuple[str, bytes, str]],
    *,
    include_cover: bool = True,
    bezug_label: str = "Vorgang / Vertragsakte",
    betreff: str = "Anschreiben inkl. Anlagen",
    sender: dict[str, str] | None = None,
) -> tuple[bytes, list[str]]:
    """Führt Anschreiben-PDF + optionales Anlagenverzeichnis + PDFs/Bilder zu einer Gesamt-PDF zusammen.

    anhaenge: Liste aus (dateiname, bytes, quelle_label)
    Gibt (pdf_bytes, uebersprungene_dateinamen) zurück.
    """
    from pypdf import PdfReader, PdfWriter

    s = sender or sender_config()
    writer = PdfWriter()
    meta_entries: list[dict[str, Any]] = []
    converted: list[tuple[str, PdfReader, str]] = []
    skipped: list[str] = []

    for fname, raw, source_label in anhaenge:
        lower = fname.lower()
        try:
            if lower.endswith(".pdf"):
                rdr = PdfReader(io.BytesIO(raw))
            elif lower.endswith(IMAGE_EXTS):
                rdr = PdfReader(io.BytesIO(_image_bytes_to_pdf(raw, fname)))
            else:
                skipped.append(fname)
                continue
        except Exception:  # noqa: BLE001 – defekte Einzeldatei darf Gesamt-PDF nicht blockieren
            skipped.append(fname)
            continue
        meta_entries.append({
            "name": fname,
            "source": source_label,
            "pages": len(rdr.pages),
            "size": len(raw),
        })
        converted.append((fname, rdr, source_label))

    # 1) Anschreiben
    letter_rdr = PdfReader(io.BytesIO(anschreiben_pdf))
    writer.add_outline_item(title="Anschreiben", page_number=len(writer.pages))
    for p in letter_rdr.pages:
        writer.add_page(p)

    # 2) Optionales Anlagenverzeichnis
    if include_cover and meta_entries:
        cover_bytes = anlagen_deckblatt_pdf(betreff, bezug_label, meta_entries, skipped=skipped, sender=s)
        cover_rdr = PdfReader(io.BytesIO(cover_bytes))
        writer.add_outline_item(title="Anlagenverzeichnis", page_number=len(writer.pages))
        for p in cover_rdr.pages:
            writer.add_page(p)

    # 3) Anlagen mit Lesezeichen
    for idx, (fname, rdr, _src) in enumerate(converted, 1):
        writer.add_outline_item(title=f"Anlage {idx}: {fname}", page_number=len(writer.pages))
        for p in rdr.pages:
            writer.add_page(p)

    writer.add_metadata({
        "/Title": betreff,
        "/Author": s["name"],
        "/Subject": f"{bezug_label} – Gesamt-PDF",
    })
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue(), skipped


def gesamt_pdf(
    anschreiben_pdf: bytes,
    anhaenge: list[tuple[str, bytes, str]],
    *,
    include_cover: bool = True,
    bezug_label: str = "Vorgang / Vertragsakte",
    betreff: str = "Anschreiben inkl. Anlagen",
    sender: dict[str, str] | None = None,
) -> bytes:
    """Komfort-Wrapper, der direkt die fertigen Gesamt-PDF-Bytes zurückgibt."""
    data, _skipped = gesamt_pdf_mit_info(
        anschreiben_pdf, anhaenge, include_cover=include_cover,
        bezug_label=bezug_label, betreff=betreff, sender=sender,
    )
    return data


# ---------------------------------------------------------------------------
# E-Mail-Entwurf (.eml) mit HTML-Signatur & echten MIME-Anlagen
# ---------------------------------------------------------------------------
def entwurf_eml(
    an: str,
    betreff: str,
    text: str,
    anhaenge: list[tuple[str, bytes, str]],
    cc: str = "",
    *,
    include_signature: bool = True,
    include_bank: bool = True,
    von: str | None = None,
    sender: dict[str, str] | None = None,
) -> bytes:
    """E-Mail als Entwurf (X-Unsent: 1) inkl. NJ-Signatur – öffnet in Outlook als neue Nachricht."""
    s = sender or sender_config()
    m = EmailMessage()
    m["From"] = von if von else f"{s['name']} <{s['email']}>"
    m["To"] = an
    if cc:
        m["Cc"] = cc
    m["Subject"] = betreff
    m["X-Unsent"] = "1"

    plain_body = text.strip()
    if include_signature:
        plain_body = f"{plain_body}\n\n{signatur_text(include_bank=include_bank, sender=s)}" if plain_body else signatur_text(include_bank=include_bank, sender=s)
    m.set_content(plain_body, charset="utf-8")
    m.add_alternative(text_html(text, include_signature=include_signature, include_bank=include_bank, sender=s),
                      subtype="html", charset="utf-8")
    for name, data, ctype in anhaenge:
        main, _, sub = (ctype or "application/octet-stream").partition("/")
        m.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
    return bytes(m)


def anlagen_zip(anhaenge: list[tuple[str, bytes, str]]) -> bytes:
    buf = io.BytesIO()
    namen: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, (name, data, _) in enumerate(anhaenge, 1):
            n = f"{i:02d}_{name}"
            while n in namen:
                n = "_" + n
            namen.add(n)
            z.writestr(n, data)
    return buf.getvalue()
