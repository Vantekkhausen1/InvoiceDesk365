"""8 A4-PDF-Berichte für InvoiceDesk & Leistungsakten (Klassisch Enterprise Design)."""
from __future__ import annotations

import io
from datetime import date
from typing import Any
from xml.sax.saxutils import escape as _esc

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .aktentypen import decode_notizen, typ_by_id, zusatzdaten_lesbar
from .schreiben import sender_config

# Farbschema abgestimmt auf App-Switcher: InvoiceDesk Slate (#1E293B), Leistungsakten Teal (#134E4A), Steuer Navy (#1B365D)
COL_INVOICE = colors.HexColor("#1E293B")
COL_LEISTUNG = colors.HexColor("#134E4A")
COL_STEUER = colors.HexColor("#1B365D")
COL_BG = colors.HexColor("#F2F4F7")
COL_BORDER = colors.HexColor("#CBD5E1")
COL_MUTED = colors.HexColor("#64748B")
COL_TEXT = colors.HexColor("#0F172A")
COL_GREEN = colors.HexColor("#166534")
COL_AMBER = colors.HexColor("#92400E")
COL_RED = colors.HexColor("#991B1B")


def _fmt_eur(v: Any) -> str:
    if v in (None, ""):
        return "–"
    try:
        num = float(str(v).replace(",", "."))
    except ValueError:
        return str(v)
    return f"{num:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_date(v: Any) -> str:
    s = str(v or "")[:10]
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return f"{s[8:10]}.{s[5:7]}.{s[0:4]}"
    return s or "–"


def _doc(buf: io.BytesIO, title: str, accent: colors.Color, app_label: str, person_name: str = "") -> SimpleDocTemplate:
    sender = sender_config()
    today_de = date.today().strftime("%d.%m.%Y")

    def _on_page(canvas, doc):
        canvas.saveState()
        w, h = A4
        # Kopfbalken (Klassisch Enterprise)
        canvas.setFillColor(accent)
        canvas.rect(0, h - 16 * mm, w, 16 * mm, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 10.5)
        canvas.drawString(16 * mm, h - 10.2 * mm, app_label.upper())
        canvas.setFont("Helvetica", 8)
        meta = f"Stand: {today_de}" + (f"  ·  Bereich: {person_name}" if person_name else "")
        canvas.drawRightString(w - 16 * mm, h - 10.0 * mm, meta)
        # Fußzeile
        canvas.setStrokeColor(COL_BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(16 * mm, 13 * mm, w - 16 * mm, 13 * mm)
        canvas.setFillColor(COL_MUTED)
        canvas.setFont("Helvetica", 7.2)
        canvas.drawString(16 * mm, 8.5 * mm, f"{sender['name']}  ·  {title[:75]}")
        canvas.drawRightString(w - 16 * mm, 8.5 * mm, f"Seite {canvas.getPageNumber()}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf, pagesize=A4, title=title, author=sender["name"],
        leftMargin=16 * mm, rightMargin=16 * mm, topMargin=22 * mm, bottomMargin=18 * mm,
    )
    doc._on_page_cb = _on_page  # type: ignore[attr-defined]
    return doc


def _build(doc: SimpleDocTemplate, story: list[Any], buf: io.BytesIO) -> bytes:
    cb = doc._on_page_cb  # type: ignore[attr-defined]
    doc.build(story, onFirstPage=cb, onLaterPages=cb)
    return buf.getvalue()


def _st(name: str = "body", size: float = 8.2, color: colors.Color = COL_TEXT, bold: bool = False, align: int = 0) -> ParagraphStyle:
    return ParagraphStyle(name, fontName="Helvetica-Bold" if bold else "Helvetica",
                          fontSize=size, leading=size * 1.32, textColor=color, alignment=align)


def _h1(text: str) -> Paragraph:
    return Paragraph(_esc(text), _st("h1", 15, COL_TEXT, True))


def _h2(text: str) -> Paragraph:
    return Paragraph(_esc(text), ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=10, leading=13,
                                               textColor=COL_TEXT, spaceBefore=10, spaceAfter=4))


def _sub(text: str) -> Paragraph:
    return Paragraph(_esc(text), ParagraphStyle("sub", fontName="Helvetica", fontSize=8.0, leading=11,
                                                textColor=COL_MUTED, spaceAfter=6))


def _kpi_row(items: list[tuple[str, str, str]], accent: colors.Color) -> Table:
    cells = []
    for k, v, s in items:
        cells.append([
            Paragraph(_esc(k.upper()), _st("kk", 6.5, COL_MUTED, True)),
            Paragraph(_esc(v), _st("kv", 11.5, accent, True)),
            Paragraph(_esc(s), _st("ks", 6.6, COL_MUTED, False)),
        ])
    n = len(items)
    t = Table([[Table([[r[0]], [r[1]], [r[2]]], colWidths=[178 * mm / n - 3 * mm]) for r in cells]],
              colWidths=[178 * mm / n] * n)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), COL_BG),
        ("BOX", (0, 0), (-1, -1), 0.6, COL_BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, COL_BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def _tbl_style(accent: colors.Color) -> TableStyle:
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), accent),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 7.5),
        ("FONTSIZE", (0, 1), (-1, -1), 7.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, COL_BG]),
        ("GRID", (0, 0), (-1, -1), 0.4, COL_BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ])


def _kv_grid(pairs: list[tuple[str, str]]) -> Table:
    rows = []
    for i in range(0, len(pairs), 2):
        l1, v1 = pairs[i]
        l2, v2 = pairs[i + 1] if i + 1 < len(pairs) else ("", "")
        rows.append([
            Paragraph(_esc(l1), _st("kvl", 7.3, COL_MUTED, True)),
            Paragraph(_esc(v1 or "–"), _st("kvv", 7.6, COL_TEXT, False)),
            Paragraph(_esc(l2), _st("kvl2", 7.3, COL_MUTED, True)),
            Paragraph(_esc(v2 or "–"), _st("kvv2", 7.6, COL_TEXT, False)),
        ])
    t = Table(rows, colWidths=[37 * mm, 52 * mm, 37 * mm, 52 * mm])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, COL_BORDER),
        ("BACKGROUND", (0, 0), (0, -1), COL_BG),
        ("BACKGROUND", (2, 0), (2, -1), COL_BG),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


# ---------------------------------------------------------------------------
# 1) Ratenplan-Bericht & Druck-Nachverfolgungsformular
# ---------------------------------------------------------------------------
def ratenplan_pdf(plan: dict[str, Any], raten: list[dict[str, Any]], person_name: str = "") -> bytes:
    buf = io.BytesIO()
    titel = str(plan.get("titel") or "Ratenzahlungsplan")
    doc = _doc(buf, f"Ratenplan – {titel}", COL_INVOICE, "InvoiceDesk · Ratenplan & Nachverfolgung", person_name)
    plan_sum = sum(float(r.get("planBetrag") or 0) for r in raten)
    gezahlt_sum = sum(float(r.get("gezahltBetrag") or 0) for r in raten)
    rest = max(0.0, plan_sum - gezahlt_sum)
    offen = sum(1 for r in raten if r.get("status") != "Bezahlt")

    story: list[Any] = [
        _h1(titel),
        _sub(f"Gläubiger: {plan.get('glaeubiger') or '–'}  |  Aktenzeichen: {plan.get('aktenzeichen') or '–'}  |  Status: {plan.get('status') or 'Aktiv'}"),
        _kpi_row([
            ("Gesamtforderung", _fmt_eur(plan_sum), f"{len(raten)} Rate(n)"),
            ("Bereits gezahlt", _fmt_eur(gezahlt_sum), f"{len(raten) - offen} erledigt"),
            ("Restbetrag", _fmt_eur(rest), f"{offen} offen"),
            ("Status", str(plan.get("status") or "Aktiv"), "Nachverfolgung"),
        ], COL_INVOICE),
        Spacer(1, 4),
        _h2("1. Vereinbarungsdaten"),
        _kv_grid([
            ("Gläubiger / Stelle", str(plan.get("glaeubiger") or "–")),
            ("Aktenzeichen / Ref.", str(plan.get("aktenzeichen") or "–")),
            ("IBAN (Zahlungsziel)", str(plan.get("iban") or "–")),
            ("Erste Rate am", _fmt_date(raten[0]["faelligAm"]) if raten else "–"),
            ("Vereinbarung am", _fmt_date(plan.get("vereinbartAm"))),
            ("Letzte Rate am", _fmt_date(raten[-1]["faelligAm"]) if raten else "–"),
        ]),
        _h2("2. Ratenübersicht & Nachverfolgungsformular"),
        Paragraph("Die rechten Spalten können bei Bedarf handschriftlich ausgefüllt oder digital im Portal nachgebucht werden.", _st("hn", 7.3, COL_MUTED)),
        Spacer(1, 3),
    ]
    rows: list[list[Any]] = [[
        Paragraph("Nr.", _st("th", 7.3, colors.white, True)),
        Paragraph("Fällig am", _st("th", 7.3, colors.white, True)),
        Paragraph("Planrate", _st("th", 7.3, colors.white, True, 2)),
        Paragraph("Tatsächlich gezahlt (€)", _st("th", 7.3, colors.white, True)),
        Paragraph("Zahldatum", _st("th", 7.3, colors.white, True)),
        Paragraph("Vermerk / Beleg / Kürzel", _st("th", 7.3, colors.white, True)),
    ]]
    for r in raten:
        bezahlt = r.get("status") == "Bezahlt" or float(r.get("gezahltBetrag") or 0) > 0
        gez = _fmt_eur(r["gezahltBetrag"]) if bezahlt else ""
        zdat = _fmt_date(r["gezahltAm"]) if r.get("gezahltAm") else ""
        hinw = str(r.get("hinweis") or ("Bezahlt" if r.get("status") == "Bezahlt" else ""))
        rows.append([
            str(r.get("nr") or ""),
            _fmt_date(r.get("faelligAm")),
            Paragraph(_fmt_eur(r.get("planBetrag")), _st("num", 7.5, COL_TEXT, False, 2)),
            gez,
            zdat,
            hinw,
        ])
    tbl = Table(rows, colWidths=[10 * mm, 24 * mm, 24 * mm, 36 * mm, 26 * mm, 58 * mm], repeatRows=1)
    st_t = _tbl_style(COL_INVOICE)
    st_t.add("TOPPADDING", (0, 1), (-1, -1), 7)
    st_t.add("BOTTOMPADDING", (0, 1), (-1, -1), 7)
    tbl.setStyle(st_t)
    story.append(tbl)
    if plan.get("notizen"):
        story.append(Spacer(1, 8))
        story.append(Paragraph(f"<b>Notizen / Konditionen:</b> {_esc(str(plan['notizen']))}", _st("nt", 7.6, COL_MUTED)))
    story.append(Spacer(1, 14))
    sig = Table([
        ["Geprüft / Datum:", "___________________________", "Unterschrift / Erledigt-Vermerk:", "___________________________"]
    ], colWidths=[28 * mm, 54 * mm, 46 * mm, 50 * mm])
    sig.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 7.5), ("TEXTCOLOR", (0, 0), (-1, -1), COL_MUTED)]))
    story.append(KeepTogether([sig]))
    return _build(doc, story, buf)


# ---------------------------------------------------------------------------
# 2) Vertragsakte & Journal-Bericht
# ---------------------------------------------------------------------------
def vertragsjournal_pdf(vertrag: dict[str, Any], journal: list[dict[str, Any]], rechnungen: list[dict[str, Any]], person_name: str = "") -> bytes:
    buf = io.BytesIO()
    titel = str(vertrag.get("titel") or "Vertragsakte")
    plain, zdata = decode_notizen(vertrag.get("notizen") or "")
    typ_id = str(zdata.get("_typ") or vertrag.get("vertragsart") or "Allgemeine Akte")
    tdef = typ_by_id(typ_id)
    doc = _doc(buf, f"Vertragsakte – {titel}", COL_INVOICE, "InvoiceDesk · Vertragsakte & Journal", person_name)

    story: list[Any] = [
        _h1(titel),
        _sub(f"{vertrag.get('aktenNr') or ''}  |  {typ_id}  |  Partner: {vertrag.get('partner') or '–'}  |  Status: {vertrag.get('status') or 'Aktiv'}"),
        _kpi_row([
            ("Status", str(vertrag.get("status") or "Aktiv"), typ_id),
            ("Betrag", _fmt_eur(vertrag.get("betrag")), str(vertrag.get("zahlungsintervall") or "–")),
            ("Kündigungsfrist", str(vertrag.get("kuendigungsfrist") or "–"), f"Termin: {_fmt_date(vertrag.get('letzterKuendigungstermin'))}"),
            ("Journal / Rechnungen", f"{len(journal)} / {len(rechnungen)}", "Einträge"),
        ], COL_INVOICE),
        _h2("1. Stammdaten"),
        _kv_grid([
            (tdef.get("partnerLabel", "Partner"), str(vertrag.get("partner") or "–")),
            (tdef.get("nummerLabel", "Vertragsnummer"), str(vertrag.get("vertragsnummer") or "–")),
            ("Kundennummer", str(vertrag.get("kundennummer") or "–")),
            ("Zahlungsart", str(vertrag.get("zahlungsart") or "–")),
            ("Beginn / Ende", f"{_fmt_date(vertrag.get('beginn'))} – {_fmt_date(vertrag.get('ende'))}"),
            ("Verlängerung", str(vertrag.get("verlaengerung") or "–")),
            ("E-Mail", str(vertrag.get("partnerEmail") or "–")),
            ("Telefon", str(vertrag.get("partnerTelefon") or "–")),
        ]),
    ]
    z_pairs = zusatzdaten_lesbar(zdata, typ_id)
    if z_pairs:
        story.append(_h2(f"Spezifische Angaben ({typ_id})"))
        story.append(_kv_grid(z_pairs))
    if plain:
        story.append(Spacer(1, 4))
        story.append(Paragraph(f"<b>Notizen:</b> {_esc(plain)}", _st("vn", 7.6, COL_MUTED)))

    story.append(_h2(f"2. Gesprächs- & Korrespondenz-Journal ({len(journal)})"))
    if journal:
        rows = [["Datum", "Kanal / Art", "Betreff / Eintrag", "Status"]]
        for j in journal:
            rows.append([
                _fmt_date(j.get("datum")),
                str(j.get("kanal") or "Journal"),
                Paragraph(f"<b>{_esc(str(j.get('titel') or ''))}</b><br/><font color='#64748B'>{_esc(str(j.get('inhalt') or '')[:220])}</font>", _st("j", 7.3)),
                str(j.get("status") or "Erledigt"),
            ])
        t = Table(rows, colWidths=[22 * mm, 28 * mm, 102 * mm, 26 * mm], repeatRows=1)
        t.setStyle(_tbl_style(COL_INVOICE))
        story.append(t)
    else:
        story.append(_sub("Noch keine Journal- oder Korrespondenz-Einträge vorhanden."))

    story.append(_h2(f"3. Erzeugte / zugeordnete Rechnungen ({len(rechnungen)})"))
    if rechnungen:
        rows = [["Rechnungsnr.", "Periode", "Fällig am", "Betrag", "Status"]]
        for r in rechnungen:
            rows.append([
                str(r.get("rechnungsnummer") or "–"),
                str(r.get("periode") or "–"),
                _fmt_date(r.get("faelligAm")),
                Paragraph(_fmt_eur(r.get("betrag")), _st("rn", 7.4, COL_TEXT, False, 2)),
                str(r.get("status") or "Offen"),
            ])
        t = Table(rows, colWidths=[48 * mm, 26 * mm, 26 * mm, 30 * mm, 48 * mm], repeatRows=1)
        t.setStyle(_tbl_style(COL_INVOICE))
        story.append(t)
    else:
        story.append(_sub("Noch keine Rechnungen zu dieser Vertragsakte hinterlegt."))
    return _build(doc, story, buf)


# ---------------------------------------------------------------------------
# 3) Rechnungs- & SEPA-Übersichtsbericht
# ---------------------------------------------------------------------------
def rechnungen_pdf(rechnungen: list[dict[str, Any]], person_name: str = "") -> bytes:
    buf = io.BytesIO()
    doc = _doc(buf, "Rechnungseingangsbuch & SEPA-Freigaben", COL_INVOICE, "InvoiceDesk · Rechnungseingangsbuch", person_name)
    offen = [r for r in rechnungen if r.get("status") not in ("Bezahlt", "Storniert")]
    freig = [r for r in offen if r.get("sepaFreigegeben")]
    sum_offen = sum(float(r.get("betrag") or 0) for r in offen)
    sum_sepa = sum(float(r.get("betrag") or 0) for r in freig)
    story: list[Any] = [
        _h1("Rechnungseingangsbuch & SEPA-Freigabe"),
        _sub("Es werden ausschließlich manuell freigegebene Rechnungen in SEPA-Zahlungsläufe übernommen."),
        _kpi_row([
            ("Belege gesamt", str(len(rechnungen)), "im gewählten Bereich"),
            ("Offene Posten", _fmt_eur(sum_offen), f"{len(offen)} offen"),
            ("SEPA freigegeben", _fmt_eur(sum_sepa), f"{len(freig)} Position(en)"),
            ("Bezahlt", str(sum(1 for r in rechnungen if r.get("status") == "Bezahlt")), "abgeschlossen"),
        ], COL_INVOICE),
        _h2("Belegliste"),
    ]
    rows = [["Re.-Nr.", "Gläubiger / Betreff", "Belegart", "Fällig", "Betrag", "SEPA", "Status"]]
    for r in rechnungen:
        rows.append([
            str(r.get("rechnungsnummer") or "–")[:18],
            Paragraph(_esc(f"{r.get('glaeubiger') or ''} · {r.get('titel') or ''}"), _st("rb", 7.2)),
            str(r.get("belegart") or "Rechnung"),
            _fmt_date(r.get("faelligAm")),
            Paragraph(_fmt_eur(r.get("betrag")), _st("ra", 7.3, COL_TEXT, False, 2)),
            "Ja" if r.get("sepaFreigegeben") else "–",
            str(r.get("status") or "Offen"),
        ])
    t = Table(rows, colWidths=[28 * mm, 56 * mm, 24 * mm, 20 * mm, 22 * mm, 12 * mm, 16 * mm], repeatRows=1)
    t.setStyle(_tbl_style(COL_INVOICE))
    story.append(t)
    return _build(doc, story, buf)


# ---------------------------------------------------------------------------
# 4) Leistungsakte Stammblatt (F-YYYY-XXXX)
# ---------------------------------------------------------------------------
def leistungsakte_pdf(
    akte: dict[str, Any],
    bescheide: list[dict[str, Any]],
    fristen: list[dict[str, Any]],
    rechtsbehelfe: list[dict[str, Any]],
    zahlungen: list[dict[str, Any]],
    person_name: str = "",
) -> bytes:
    buf = io.BytesIO()
    titel = str(akte.get("titel") or "Leistungsakte")
    doc = _doc(buf, f"Leistungsakte – {titel}", COL_LEISTUNG, "Leistungsakten · Aktenstammblatt", person_name)
    offene_f = sum(1 for f in fristen if f.get("status") != "Erledigt")
    offene_rb = sum(1 for r in rechtsbehelfe if r.get("status") not in ("Erledigt", "Abgeschlossen", "Zurückgenommen"))
    story: list[Any] = [
        _h1(f"{akte.get('aktenNr') or ''} · {titel}"),
        _sub(f"{akte.get('leistungsart') or ''}  |  Stelle: {akte.get('behoerde') or '–'}  |  Az.: {akte.get('aktenzeichen') or '–'}  |  Status: {akte.get('status') or 'Offen'}"),
        _kpi_row([
            ("Monatsleistung", _fmt_eur(akte.get("betragMonat")), str(akte.get("status") or "Laufend")),
            ("Bescheide", str(len(bescheide)), f"bis {_fmt_date(akte.get('bewilligtBis'))}"),
            ("Offene Fristen", str(offene_f), f"von {len(fristen)} gesamt"),
            ("Rechtsbehelfe", str(offene_rb), "offen"),
        ], COL_LEISTUNG),
        _h2("1. Aktendaten"),
        _kv_grid([
            ("Aktenzeichen Behörde", str(akte.get("aktenzeichen") or "–")),
            ("Person", person_name or str(akte.get("personName") or "–")),
            ("Antragsdatum", _fmt_date(akte.get("antragsdatum"))),
            ("Leistungsart", str(akte.get("leistungsart") or "–")),
            ("Bewilligt von / bis", f"{_fmt_date(akte.get('bewilligtVon'))} – {_fmt_date(akte.get('bewilligtBis'))}"),
            ("Bedarfsgemeinschafts-Nr.", str(akte.get("bgNummer") or "–")),
        ]),
    ]
    story.append(_h2(f"2. Bescheide ({len(bescheide)})"))
    if bescheide:
        rows = [["Datum", "Art", "Titel", "Zeitraum", "Betrag/Mon."]]
        for b in bescheide:
            rows.append([
                _fmt_date(b.get("datum")),
                str(b.get("bescheidart") or "Bescheid"),
                str(b.get("titel") or ""),
                f"{_fmt_date(b.get('von'))} – {_fmt_date(b.get('bis'))}",
                Paragraph(_fmt_eur(b.get("betragMonat")), _st("bm", 7.4, COL_TEXT, False, 2)),
            ])
        t = Table(rows, colWidths=[22 * mm, 30 * mm, 64 * mm, 38 * mm, 24 * mm], repeatRows=1)
        t.setStyle(_tbl_style(COL_LEISTUNG))
        story.append(t)
    else:
        story.append(_sub("Keine Bescheide erfasst."))

    story.append(_h2(f"3. Rechtsbehelfe ({len(rechtsbehelfe)}) & Offene Fristen ({offene_f})"))
    rb_rows = [["Art", "Eingereicht", "Aktenzeichen / Gericht", "Status"]]
    for r in rechtsbehelfe:
        rb_rows.append([str(r.get("art") or ""), _fmt_date(r.get("datum")), str(r.get("aktenzeichen") or "–"), str(r.get("status") or "Offen")])
    if len(rb_rows) > 1:
        t = Table(rb_rows, colWidths=[46 * mm, 24 * mm, 76 * mm, 32 * mm], repeatRows=1)
        t.setStyle(_tbl_style(COL_LEISTUNG))
        story.append(t)
    f_rows = [["Fällig am", "Frist / Aufgabe", "Typ", "Status"]]
    for f in fristen:
        f_rows.append([_fmt_date(f.get("faelligAm")), str(f.get("titel") or ""), str(f.get("typ") or "Frist"), str(f.get("status") or "Offen")])
    if len(f_rows) > 1:
        story.append(Spacer(1, 5))
        tf = Table(f_rows, colWidths=[24 * mm, 96 * mm, 30 * mm, 28 * mm], repeatRows=1)
        tf.setStyle(_tbl_style(COL_LEISTUNG))
        story.append(tf)
    if zahlungen:
        story.append(_h2(f"4. Zahlungen & Forderungen ({len(zahlungen)})"))
        zr = [["Datum", "Art", "Bezeichnung", "Betrag", "Übertragen"]]
        for z in zahlungen:
            zr.append([
                _fmt_date(z.get("datum")), str(z.get("art") or ""), str(z.get("titel") or ""),
                Paragraph(_fmt_eur(z.get("betrag")), _st("zb", 7.4, COL_TEXT, False, 2)),
                "Ja" if z.get("uebertragenAnInvoiceDesk") else "–",
            ])
        tz = Table(zr, colWidths=[22 * mm, 28 * mm, 78 * mm, 26 * mm, 24 * mm], repeatRows=1)
        tz.setStyle(_tbl_style(COL_LEISTUNG))
        story.append(tz)
    return _build(doc, story, buf)


# ---------------------------------------------------------------------------
# 5) Bescheidvergleich PDF
# ---------------------------------------------------------------------------
def bescheidvergleich_pdf(vergleich: dict[str, Any], akte_titel: str = "", person_name: str = "") -> bytes:
    buf = io.BytesIO()
    doc = _doc(buf, f"Bescheidvergleich – {akte_titel}", COL_LEISTUNG, "Leistungsakten · Bescheidvergleich", person_name)
    diff = float(vergleich.get("differenzGesamt") or 0)
    story: list[Any] = [
        _h1(f"Bescheidvergleich · {akte_titel or 'Leistungsakte'}"),
        _sub(f"{vergleich.get('altTitel')}  →  {vergleich.get('neuTitel')}"),
        _kpi_row([
            ("Summe Alt", _fmt_eur(vergleich.get("summeAlt")), "Ausgangsbescheid"),
            ("Summe Neu", _fmt_eur(vergleich.get("summeNeu")), "Vergleichsbescheid"),
            ("Differenz gesamt", _fmt_eur(diff), str(vergleich.get("bewertung") or "")),
            ("Positionen", str(len(vergleich.get("zeilen") or [])), "Monate"),
        ], COL_LEISTUNG),
        _h2("Monatliche Gegenüberstellung"),
    ]
    rows = [["Monat", "Bisher (€)", "Neu (€)", "Differenz (€)"]]
    for z in vergleich.get("zeilen") or []:
        rows.append([
            str(z.get("monat") or ""),
            Paragraph(_fmt_eur(z.get("alt")), _st("va", 7.5, COL_TEXT, False, 2)),
            Paragraph(_fmt_eur(z.get("neu")), _st("vn", 7.5, COL_TEXT, False, 2)),
            Paragraph(_fmt_eur(z.get("differenz")), _st("vd", 7.5, COL_GREEN if float(z.get("differenz") or 0) > 0 else (COL_RED if float(z.get("differenz") or 0) < 0 else COL_TEXT), True, 2)),
        ])
    t = Table(rows, colWidths=[50 * mm, 42 * mm, 42 * mm, 44 * mm], repeatRows=1)
    t.setStyle(_tbl_style(COL_LEISTUNG))
    story.append(t)
    return _build(doc, story, buf)


# ---------------------------------------------------------------------------
# 6) Zahlungen & Forderungen PDF
# ---------------------------------------------------------------------------
def forderungen_pdf(eintraege: list[dict[str, Any]], person_name: str = "") -> bytes:
    buf = io.BytesIO()
    doc = _doc(buf, "Zahlungen & Forderungen", COL_LEISTUNG, "Leistungsakten · Zahlungen & Forderungen", person_name)
    ford = [x for x in eintraege if "forderung" in str(x.get("art") or "").lower()]
    ausz = [x for x in eintraege if x not in ford]
    story: list[Any] = [
        _h1("Zahlungen & Forderungen"),
        _sub(f"Personenbezogene Aufstellung inkl. Status der Übergabe an InvoiceDesk."),
        _kpi_row([
            ("Einträge gesamt", str(len(eintraege)), person_name or "Alle"),
            ("Auszahlungen", _fmt_eur(sum(float(x.get("betrag") or 0) for x in ausz)), f"{len(ausz)} Buchung(en)"),
            ("Forderungen", _fmt_eur(sum(float(x.get("betrag") or 0) for x in ford)), f"{len(ford)} Forderung(en)"),
            ("Übertragen", str(sum(1 for x in eintraege if x.get("uebertragenAnInvoiceDesk"))), "an InvoiceDesk"),
        ], COL_LEISTUNG),
        _h2("Buchungen"),
    ]
    rows = [["Datum", "Art", "Bezeichnung", "Person", "Betrag", "Status"]]
    for x in eintraege:
        rows.append([
            _fmt_date(x.get("datum")), str(x.get("art") or ""), str(x.get("titel") or ""),
            str(x.get("personName") or person_name or "–"),
            Paragraph(_fmt_eur(x.get("betrag")), _st("fb", 7.4, COL_TEXT, False, 2)),
            "In InvoiceDesk" if x.get("uebertragenAnInvoiceDesk") else str(x.get("status") or "Offen"),
        ])
    t = Table(rows, colWidths=[22 * mm, 26 * mm, 58 * mm, 26 * mm, 24 * mm, 22 * mm], repeatRows=1)
    t.setStyle(_tbl_style(COL_LEISTUNG))
    story.append(t)
    return _build(doc, story, buf)


# ---------------------------------------------------------------------------
# 7) Steuerakte (VZ) PDF
# ---------------------------------------------------------------------------
def steuerakte_pdf(akte: dict[str, Any], fristen: list[dict[str, Any]], person_name: str = "") -> bytes:
    buf = io.BytesIO()
    titel = str(akte.get("titel") or "Steuerakte")
    doc = _doc(buf, f"Steuerakte – {titel}", COL_STEUER, "Steuerakten · AO / EStG Stammblatt", person_name)
    story: list[Any] = [
        _h1(titel),
        _sub(f"Veranlagungszeitraum (VZ): {akte.get('vz') or '–'}  |  Steuerart: {akte.get('steuerart') or 'Einkommensteuer'}  |  Status: {akte.get('status') or 'In Vorbereitung'}"),
        _kpi_row([
            ("VZ", str(akte.get("vz") or "–"), str(akte.get("steuerart") or "ESt")),
            ("Ergebnis", _fmt_eur(akte.get("betrag")), str(akte.get("ergebnis") or "Offen")),
            ("Abgabefrist", _fmt_date(akte.get("abgabefrist")), f"Abgegeben: {_fmt_date(akte.get('abgegebenAm'))}"),
            ("Einspruchsfrist", _fmt_date(akte.get("einspruchsfrist")), f"Bescheid: {_fmt_date(akte.get('bescheiddatum'))}"),
        ], COL_STEUER),
        _h2("Stammdaten & AO-Verfahren"),
        _kv_grid([
            ("Finanzamt", str(akte.get("finanzamt") or "–")),
            ("Steuernummer", str(akte.get("steuernummer") or "–")),
            ("Steuer-ID", str(akte.get("steuerId") or "–")),
            ("Ablageordner", f"Archiv/Steuer/VZ {akte.get('vz') or '…'}"),
        ]),
    ]
    if akte.get("notizen"):
        story.append(Spacer(1, 5))
        story.append(Paragraph(f"<b>Notizen:</b> {_esc(str(akte['notizen']))}", _st("sn", 7.6, COL_MUTED)))
    if fristen:
        story.append(_h2(f"Fristen ({len(fristen)})"))
        rows = [["Fällig am", "Frist / Aufgabe", "Status"]]
        for f in fristen:
            rows.append([_fmt_date(f.get("faelligAm")), str(f.get("titel") or ""), str(f.get("status") or "Offen")])
        t = Table(rows, colWidths=[26 * mm, 122 * mm, 30 * mm], repeatRows=1)
        t.setStyle(_tbl_style(COL_STEUER))
        story.append(t)
    return _build(doc, story, buf)


# ---------------------------------------------------------------------------
# 8) Audit-Protokoll PDF
# ---------------------------------------------------------------------------
def audit_pdf(entries: list[dict[str, Any]], person_name: str = "") -> bytes:
    buf = io.BytesIO()
    doc = _doc(buf, "Änderungs- & Audit-Protokoll", COL_INVOICE, "InvoiceDesk Suite · Audit-Protokoll", person_name)
    story: list[Any] = [
        _h1("Änderungs- & Audit-Protokoll"),
        _sub(f"Revisionssicheres Aktivitätsprotokoll ({len(entries)} Einträge)"),
    ]
    rows = [["Zeitpunkt", "Bereich", "Aktion", "Objekt / Details", "Benutzer"]]
    for e in entries[:250]:
        rows.append([
            _fmt_date(e.get("zeitpunkt")),
            str(e.get("bereich") or ""),
            str(e.get("aktion") or ""),
            Paragraph(_esc(f"{e.get('titel') or ''} {e.get('details') or ''}"[:140]), _st("au", 7.0)),
            str(e.get("benutzer") or "–"),
        ])
    t = Table(rows, colWidths=[22 * mm, 24 * mm, 26 * mm, 76 * mm, 30 * mm], repeatRows=1)
    t.setStyle(_tbl_style(COL_INVOICE))
    story.append(t)
    return _build(doc, story, buf)
