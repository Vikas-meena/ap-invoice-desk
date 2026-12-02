"""Generates the sample invoice PDFs from dataset.py.  Run:  python -m app.seed.make_invoices

Three layouts (A classic, B modern, C services) put the same fields in different places under
different labels. Two invoices are turned into scan-look PDFs: an image with no text layer.
Output is deterministic, so the committed PDFs and their hashes are stable.
"""
from __future__ import annotations

import hashlib
import io
import json
import random
from datetime import date
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops, ImageEnhance, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ..config import settings
from ..money import group_indian
from . import dataset

W, H = A4
INK = colors.HexColor("#111827")
GREY = colors.HexColor("#6b7280")
RULE = colors.HexColor("#9ca3af")


def money(rupees: int) -> str:
    return group_indian(rupees) + ".00"


def qty(n: int) -> str:
    return group_indian(n)


def _lines(c, x, y, lines, font="Helvetica", size=9, leading=12, color=INK):
    c.setFont(font, size)
    c.setFillColor(color)
    for ln in lines:
        c.drawString(x, y, ln)
        y -= leading
    return y


def _pair(c, x_label, x_value, y, label, value, bold=False, size=9.5, right=True):
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    c.setFillColor(INK)
    c.drawString(x_label, y, label)
    (c.drawRightString if right else c.drawString)(x_value, y, value)


def _tax_rows(t: dict, style: str) -> list[tuple[str, int]]:
    half = dataset.GST_RATE / 2
    half_s = f"{half:g}"
    if t["intra_state"]:
        if style == "A":
            return [(f"CGST @ {half_s}%", t["cgst"]), (f"SGST @ {half_s}%", t["sgst"])]
        if style == "B":
            return [(f"CGST ({half_s}%)", t["cgst"]), (f"SGST ({half_s}%)", t["sgst"])]
        return [(f"CGST {half_s}%", t["cgst"]), (f"SGST {half_s}%", t["sgst"])]
    rate = dataset.GST_RATE
    return [({"A": f"IGST @ {rate}%", "B": f"IGST ({rate}%)", "C": f"IGST {rate}%"}[style], t["igst"])]


# ------------------------------------------------------------------ template A: classic bordered table
def template_a(c, inv: dict, v: dict, t: dict) -> None:
    d = date.fromisoformat(inv["date"])
    inclusive = inv.get("inclusive", False)
    c.setFont("Helvetica-Bold", 15)
    c.setFillColor(INK)
    c.drawCentredString(W / 2, 800, "TAX INVOICE")
    c.setStrokeColor(RULE)
    c.line(40, 790, W - 40, 790)

    c.setFont("Helvetica-Bold", 12)
    c.drawString(40, 768, v["name"])
    _lines(c, 40, 754, v["address"] + [f"GSTIN: {v['gstin']}", f"Email: {v['email']}"])
    y = 768
    for label, value in (("Invoice No.:", inv["number"] or ""), ("Invoice Date:", d.strftime("%d-%m-%Y")),
                         ("PO No.:", inv["po"] or "")):
        _pair(c, 370, 462, y, label, value, right=False)
        y -= 14

    c.line(40, 700, W - 40, 700)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(40, 685, "Bill To:")
    b = dataset.BUYER
    _lines(c, 40, 671, [b["name"]] + b["address"] + [f"GSTIN: {b['gstin']}"])

    # table
    top = 608
    cols = [("Sr", 46, "l"), ("Description", 70, "l"), ("HSN/SAC", 300, "l"), ("Qty", 395, "r"), ("Unit", 405, "l"),
            ("Rate (INR)*" if inclusive else "Rate (INR)", 485, "r"),
            ("Amount (INR)*" if inclusive else "Amount (INR)", 552, "r")]
    c.setFillColor(colors.HexColor("#e5e7eb"))
    c.rect(40, top - 6, W - 80, 20, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 9)
    for name, x, align in cols:
        (c.drawRightString if align == "r" else c.drawString)(x, top, name)
    y = top - 22
    c.setFont("Helvetica", 9.5)
    factor = (100 + dataset.GST_RATE) if inclusive else 100
    for n, (desc, hsn, q, unit, price) in enumerate(inv["lines"], start=1):
        rate = price * factor // 100
        c.drawString(46, y, str(n))
        c.drawString(70, y, desc)
        c.drawString(300, y, hsn)
        c.drawRightString(395, y, qty(q))
        c.drawString(405, y, unit)
        c.drawRightString(485, y, money(rate))
        c.drawRightString(552, y, money(rate * q))
        y -= 18
    bottom = y + 6
    c.rect(40, bottom, W - 80, top + 14 - bottom, stroke=1, fill=0)

    y = bottom - 22
    if inclusive:
        c.setFont("Helvetica-Oblique", 9)
        c.drawString(40, y, f"* All prices are inclusive of GST @ {dataset.GST_RATE}%.")
        _pair(c, 360, 552, y, "Total (incl. GST)", money(t["total"]))
        y -= 16
    _pair(c, 360, 552, y, "Taxable Value", money(t["taxable"]))
    for label, amount in _tax_rows(t, "A"):
        y -= 16
        _pair(c, 360, 552, y, label, money(amount))
    y -= 8
    c.line(360, y, 552, y)
    y -= 16
    _pair(c, 360, 552, y, "Grand Total", money(t["total"]), bold=True, size=11)

    c.setFont("Helvetica", 8.5)
    c.setFillColor(GREY)
    c.drawString(40, 150, "Payment terms: 30 days from the invoice date. This is a computer generated invoice.")
    c.setFillColor(INK)
    c.drawRightString(552, 110, f"For {v['name']}")
    c.drawRightString(552, 70, "Authorised Signatory")


# ------------------------------------------------------------------ template B: modern, no borders
def template_b(c, inv: dict, v: dict, t: dict) -> None:
    d = date.fromisoformat(inv["date"])
    accent = colors.HexColor("#1d4ed8")
    c.setFillColor(accent)
    c.setFont("Helvetica-Bold", 19)
    c.drawString(40, 790, v["name"])
    c.setFillColor(GREY)
    c.setFont("Helvetica", 8.5)
    c.drawString(40, 772, " | ".join(v["address"]))
    c.drawString(40, 760, f"GSTIN {v['gstin']}   {v['email']}")
    c.setStrokeColor(accent)
    c.setLineWidth(2)
    c.line(40, 748, W - 40, 748)
    c.setLineWidth(1)

    b = dataset.BUYER
    c.setFillColor(GREY)
    c.setFont("Helvetica", 8.5)
    c.drawString(40, 722, "Billed to")
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(40, 706, b["name"])
    _lines(c, 40, 692, b["address"] + [f"GSTIN {b['gstin']}"])
    y = 722
    for label, value in (("Invoice #", inv["number"] or ""), ("Date", d.strftime("%d %b %Y")),
                         ("Purchase Order", inv["po"] or "")):
        c.setFillColor(GREY)
        c.setFont("Helvetica", 9)
        c.drawString(370, y, label)
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 10)
        c.drawRightString(552, y, value)
        y -= 16

    top = 618
    c.setFillColor(GREY)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(40, top, "DESCRIPTION")
    c.drawRightString(400, top, "QTY")
    c.drawRightString(475, top, "UNIT PRICE")
    c.drawRightString(552, top, "AMOUNT")
    c.setStrokeColor(RULE)
    c.line(40, top - 6, W - 40, top - 6)
    y = top - 24
    c.setFillColor(INK)
    c.setFont("Helvetica", 9.5)
    for desc, hsn, q, _unit, price in inv["lines"]:
        code = "SAC" if len(hsn) == 6 else "HSN"
        c.drawString(40, y, f"{desc} ({code} {hsn})")
        c.drawRightString(400, y, qty(q))
        c.drawRightString(475, y, money(price))
        c.drawRightString(552, y, money(price * q))
        c.line(40, y - 7, W - 40, y - 7)
        y -= 22

    y -= 8
    _pair(c, 360, 552, y, "Sub Total", money(t["taxable"]))
    for label, amount in _tax_rows(t, "B"):
        y -= 16
        _pair(c, 360, 552, y, label, money(amount))
    y -= 24
    c.setFillColor(colors.HexColor("#eff6ff"))
    c.rect(350, y - 8, 212, 24, stroke=0, fill=1)
    _pair(c, 360, 552, y, "Total Amount Payable", "INR " + money(t["total"]), bold=True, size=10.5)

    c.setFillColor(GREY)
    c.setFont("Helvetica", 8.5)
    c.drawString(40, 120, "Please quote the invoice reference with your payment. Payment due within 30 days.")
    c.drawString(40, 106, "Thank you for your business.")


# ------------------------------------------------------------------ template C: compact services invoice
def template_c(c, inv: dict, v: dict, t: dict) -> None:
    d = date.fromisoformat(inv["date"])
    c.setFillColor(INK)
    c.setFont("Times-Bold", 15)
    c.drawCentredString(W / 2, 802, v["name"])
    c.setFont("Times-Roman", 9.5)
    c.drawCentredString(W / 2, 788, ", ".join(v["address"]))
    c.setFont("Times-Bold", 12)
    c.drawCentredString(W / 2, 762, "Tax Invoice")
    c.setStrokeColor(INK)
    c.line(W / 2 - 34, 759, W / 2 + 34, 759)

    meta = [f"Tax Invoice Number: {inv['number'] or ''}", f"Dated: {d.strftime('%d/%m/%Y')}"]
    if inv["po"]:
        meta.append(f"Order Ref: {inv['po']}")
    y = _lines(c, 50, 732, meta, font="Times-Roman", size=10.5, leading=14)
    y = _lines(c, 50, y - 6, [f"Supplier GSTIN: {v['gstin']}"], font="Times-Roman", size=10.5, leading=14)
    b = dataset.BUYER
    y = _lines(c, 50, y - 10, [f"Buyer: {b['name']}", ", ".join(b["address"]), f"Buyer GSTIN: {b['gstin']}"],
               font="Times-Roman", size=10.5, leading=14)

    top = y - 18
    c.setStrokeColor(INK)
    c.line(50, top + 12, W - 50, top + 12)
    c.setFont("Times-Bold", 10)
    c.drawString(50, top, "Particulars")
    c.drawString(310, top, "SAC")
    c.drawRightString(390, top, "Qty")
    c.drawRightString(475, top, "Rate")
    c.drawRightString(545, top, "Amount (Rs.)")
    c.line(50, top - 5, W - 50, top - 5)
    y = top - 20
    c.setFont("Times-Roman", 10.5)
    for desc, hsn, q, unit, price in inv["lines"]:
        c.drawString(50, y, desc)
        c.drawString(310, y, hsn)
        c.drawRightString(390, y, qty(q))
        c.drawString(394, y, unit)
        c.drawRightString(475, y, money(price))
        c.drawRightString(545, y, money(price * q))
        y -= 18
    c.line(50, y + 8, W - 50, y + 8)

    box_top = y - 26
    rows = [("Taxable Amount", money(t["taxable"]))] + [(lbl, money(a)) for lbl, a in _tax_rows(t, "C")]
    c.rect(330, box_top - 16 * len(rows) - 30, 215, 16 * len(rows) + 46, stroke=1, fill=0)
    y = box_top
    c.setFont("Times-Roman", 10.5)
    for label, value in rows:
        c.drawString(340, y, label)
        c.drawRightString(535, y, value)
        y -= 16
    c.line(330, y + 8, 545, y + 8)
    y -= 8
    c.setFont("Times-Bold", 11)
    c.drawString(340, y, "Amount Due")
    c.drawRightString(535, y, "Rs. " + money(t["total"]))

    c.setFont("Times-Roman", 9.5)
    c.drawString(50, 170, "Payment is due within 30 days of the invoice date.")
    c.drawRightString(545, 130, f"For {v['name']}")
    c.drawRightString(545, 95, "Authorised Signatory")


TEMPLATES = {"A": template_a, "B": template_b, "C": template_c}


def render_digital(inv: dict) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    c.setTitle(f"Invoice {inv['number'] or ''}".strip())
    TEMPLATES[inv["template"]](c, inv, dataset.vendor(inv["vendor"]), dataset.totals(inv))
    c.showPage()
    c.save()
    return buf.getvalue()


def scanify(pdf: bytes, mode: str, seed: int) -> bytes:
    """A PDF that a text extractor sees as empty and a person sees as a photographed page."""
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        pix = doc[0].get_pixmap(dpi=150, colorspace=pymupdf.csGRAY, alpha=False)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    if mode == "skew":
        img = img.rotate(1.5, resample=Image.BICUBIC, expand=False, fillcolor=255)
    noise = Image.frombytes("L", img.size, random.Random(seed).randbytes(img.width * img.height))
    noise = noise.point(lambda p: int(128 + (p - 128) * 0.10)).filter(ImageFilter.GaussianBlur(0.5))
    img = ImageChops.add(img, noise, scale=1.0, offset=-128)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    if mode == "lowcontrast":
        img = ImageEnhance.Contrast(img).enhance(0.70)
        img = img.point(lambda p: min(255, int(p * 0.97 + 6)))
    jpeg = io.BytesIO()
    img.save(jpeg, "JPEG", quality=60)
    jpeg.seek(0)
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4, invariant=1)
    c.drawImage(ImageReader(jpeg), 0, 0, width=W, height=H)
    c.showPage()
    c.save()
    return out.getvalue()


def render(inv: dict, seed: int = 7) -> bytes:
    pdf = render_digital(inv)
    return scanify(pdf, inv["scan"], seed) if inv.get("scan") else pdf


def main(out_dir: Path | None = None) -> list[dict]:
    out_dir = out_dir or settings.SAMPLES_DIR
    (out_dir / "history").mkdir(parents=True, exist_ok=True)
    manifest = []
    for n, inv in enumerate(dataset.INVOICES + dataset.SEED_INVOICES):
        data = render(inv, seed=100 + n)
        path = out_dir / inv["file"]
        path.write_bytes(data)
        t = dataset.totals(inv)
        manifest.append({"id": inv["id"], "file": inv["file"], "sha256": hashlib.sha256(data).hexdigest(),
                         "bytes": len(data), "label": inv.get("label", "Seeded history"),
                         "title": inv.get("title", "Seeded history"), "vendor": inv["vendor"],
                         "scan": bool(inv.get("scan")), "total_paise": t["total"] * 100,
                         "expected_decision": inv.get("expect", "APPROVE"), "seed": inv["id"].startswith("H-")})
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    for row in main():
        print(f"{row['id']:5} {row['file']:40} {row['bytes'] / 1024:7.1f} KB  {'scan' if row['scan'] else 'text'}")
