#!/usr/bin/env python3
"""Replace 'Éditions Dhabarry' branding (cover image + title/colophon text)
with 'Ryva Éditions' in the three sold PDF files, in place.

Technique:
- Page 1 (cover): replace the embedded raster image with the already-corrected
  web cover PNG (confirmed pixel-identical to the original except for the
  branding text, which was already fixed via inpainting+recompositing).
- Page 2 (title page) and last page (colophon): white-box redact the old
  text runs (using exact coordinates from pdfplumber) and overlay the new
  text in the same font/size/position using reportlab + Poppins/Lora TTFs,
  then merge that overlay onto the original page with pypdf.
"""
import io
import sys
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import pypdf
from pypdf.generic import NameObject
from PIL import Image
from strip_text import strip_words_from_page

POPPINS_REG = "/usr/share/fonts/truetype/google-fonts/Poppins-Regular.ttf"
LORA_REG = "/usr/share/fonts/truetype/google-fonts/Lora-Variable.ttf"

pdfmetrics.registerFont(TTFont("Poppins", POPPINS_REG))
pdfmetrics.registerFont(TTFont("Lora", LORA_REG))

WHITE = (1, 1, 1)
INK = (0.102, 0.102, 0.102)      # ~#1a1a1a used as near-black text color on these pages
GOLD = (0.714, 0.608, 0.396)     # approx warm gold matching "Éditions"/label color on cover/title


def redact_and_overlay(page, overlay_ops, page_width, page_height):
    """overlay_ops: list of dicts with keys:
       erase: (x0, top, x1, bottom) in pdfplumber 'top-left' coords to whiteout
       text: new text to draw
       font, size, color
       anchor: (x, top) baseline-left position (pdfplumber coords, top-origin)
       baseline_from_bottom: the 'bottom' value from pdfplumber for the ORIGINAL
         word (used to compute the reportlab y, since reportlab is bottom-origin)
    """
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(page_width, page_height))
    for op in overlay_ops:
        x0, top, x1, bottom = op["erase"]
        pad = op.get("pad", 1.5)
        pad_top = op.get("pad_top", pad + 4)  # accents/diacritics extend above the word's reported top
        pad_right = op.get("pad_right", pad + 4)  # guard against underestimated old-text width
        pad_bottom = op.get("pad_bottom", pad + 4)  # descenders extend below the word's reported bottom
        c.setFillColorRGB(*WHITE)
        c.rect(
            x0 - pad,
            page_height - bottom - pad_bottom,
            (x1 - x0) + pad + pad_right,
            (bottom - top) + pad_bottom + pad_top,
            fill=1,
            stroke=0,
        )
    for op in overlay_ops:
        if not op.get("text"):
            continue
        c.setFont(op["font"], op["size"])
        c.setFillColorRGB(*op["color"])
        ax, atop_bottom = op["anchor"]
        y = page_height - atop_bottom
        if op.get("tracking"):
            t = c.beginText(ax, y)
            t.setFont(op["font"], op["size"])
            t.setFillColorRGB(*op["color"])
            t.setCharSpace(op["tracking"])
            t.textOut(op["text"])
            c.drawText(t)
        else:
            c.drawString(ax, y, op["text"])
    c.save()
    buf.seek(0)
    overlay_reader = pypdf.PdfReader(buf)
    page.merge_page(overlay_reader.pages[0])


def replace_cover_image(pdf_path, new_cover_png, out_path):
    reader = pypdf.PdfReader(pdf_path)
    writer = pypdf.PdfWriter()
    writer.append(reader)

    page0 = writer.pages[0]
    xobjects = page0["/Resources"]["/XObject"]
    # find the (single) image XObject on the cover page
    img_keys = [k for k in xobjects.keys()]
    assert len(img_keys) >= 1, "no image xobject found on cover page"
    img_key = img_keys[0]
    img_obj = xobjects[img_key]

    new_img = Image.open(new_cover_png).convert("RGB")
    jpg_buf = io.BytesIO()
    new_img.save(jpg_buf, format="JPEG", quality=92)
    jpg_bytes = jpg_buf.getvalue()

    img_obj._data = jpg_bytes
    img_obj[NameObject("/Filter")] = NameObject("/DCTDecode")
    img_obj[NameObject("/Width")] = pypdf.generic.NumberObject(new_img.width)
    img_obj[NameObject("/Height")] = pypdf.generic.NumberObject(new_img.height)
    img_obj[NameObject("/ColorSpace")] = NameObject("/DeviceRGB")
    img_obj[NameObject("/BitsPerComponent")] = pypdf.generic.NumberObject(8)
    if "/SMask" in img_obj:
        del img_obj[NameObject("/SMask")]
    if "/DecodeParms" in img_obj:
        del img_obj[NameObject("/DecodeParms")]
    if "/Decode" in img_obj:
        del img_obj[NameObject("/Decode")]

    with open(out_path, "wb") as f:
        writer.write(f)
    return writer


def main():
    new_cover = "assets/intelligence-emotionnelle/couverture.png"
    new_wb_cover = "assets/intelligence-emotionnelle/workbook-couverture.png"

    jobs = [
        {
            "src": "downloads/book_print_mobile.pdf",
            "cover": new_cover,
            "pagesize": (324, 540),
            "title_label": {"x0": 104.7, "top": 136.2, "x1": 217.5, "bottom": 144.7, "size": 8.5},
            "title_year": {"x0": 81.9, "top": 394.5, "x1": 241.5, "bottom": 406.1, "size": 11.59, "sep": "—"},
            "colophon": {"page": 364, "x0": 23.2, "top": 129.3, "x1": 135.3, "bottom": 139.0, "size": 9.78, "sep": "·", "font": "Lora"},
        },
        {
            "src": "downloads/book_print.pdf",
            "cover": new_cover,
            "pagesize": (396, 648),
            "title_label": {"x0": 145.5, "top": 173.8, "x1": 283.0, "bottom": 183.3, "size": 9.49},
            "title_year": {"x0": 146.9, "top": 466.8, "x1": 283.0, "bottom": 478.4, "size": 10.0, "sep": "—"},
            "colophon": {"page": 383, "x0": 68.2, "top": 395.8, "x1": 183.6, "bottom": 405.9, "size": 10.06, "sep": "·", "font": "Lora"},
        },
        {
            "src": "downloads/workbook.pdf",
            "cover": new_wb_cover,
            "pagesize": (396, 648),
            "title_label": {"x0": 145.5, "top": 206.1, "x1": 283.0, "bottom": 215.6, "size": 9.49},
            "title_year": {"x0": 150.3, "top": 435.3, "x1": 280.0, "bottom": 446.9, "size": 10.0, "sep": "·"},
            "colophon": {"page": 64, "x0": 173.0, "top": 393.0, "x1": 270.0, "bottom": 400.5, "size": 7.49, "sep": "·", "font": "Lora"},
        },
    ]

    for job in jobs:
        src = job["src"]
        out = src  # overwrite in place (backups already taken by caller)
        print(f"Processing {src} ...")

        # Step 1: replace cover image on page 1
        tmp1 = src + ".tmp1"
        replace_cover_image(src, job["cover"], tmp1)

        # Step 2: redact + overlay page 2 and last page text
        reader = pypdf.PdfReader(tmp1)
        writer = pypdf.PdfWriter()
        writer.append(reader)
        pw, ph = job["pagesize"]

        # --- Strip the old brand words from the text layer itself (not just
        # visually), on both the title page and the colophon page, before
        # painting the white-box + new overlay on top.
        n1 = strip_words_from_page(reader, writer.pages[1], ["ÉDITIONS", "DHABARRY", "Éditions", "Dhabarry"])
        last_idx0 = job["colophon"]["page"] - 1
        n2 = strip_words_from_page(reader, writer.pages[last_idx0], ["Éditions", "Dhabarry"])
        print(f"  stripped {n1} ops on page 2, {n2} ops on page {job['colophon']['page']}")

        # --- Page 2 (index 1): title-page label + "Éditions Dhabarry <sep> 2025"
        p2 = writer.pages[1]
        tl = job["title_label"]
        ty = job["title_year"]
        sep = ty.get("sep", "—")
        new_label = "RYVA ÉDITIONS"
        new_line = f"Ryva Éditions {sep} 2025"

        ops = [
            {
                "erase": (tl["x0"] - 2, tl["top"], tl["x1"] + 2, tl["bottom"]),
                "text": new_label,
                "font": "Poppins",
                "size": tl["size"],
                "color": GOLD,
                "anchor": (tl["x0"], tl["bottom"] - (tl["bottom"] - tl["top"]) * 0.18),
                "tracking": 1.6,
            },
            {
                "erase": (ty["x0"] - 2, ty["top"], ty["x1"] + 2, ty["bottom"]),
                "text": new_line,
                "font": "Poppins",
                "size": ty["size"],
                "color": INK,
                "anchor": (ty["x0"], ty["bottom"] - (ty["bottom"] - ty["top"]) * 0.22),
            },
        ]
        redact_and_overlay(p2, ops, pw, ph)

        # --- Last page: colophon "Éditions Dhabarry <sep> 2025"
        col = job["colophon"]
        last_idx = col["page"] - 1
        p_last = writer.pages[last_idx]
        new_col_line = f"Ryva Éditions {col['sep']} 2025"
        ops_last = [
            {
                "erase": (col["x0"] - 2, col["top"], col["x1"] + 2, col["bottom"]),
                "text": new_col_line,
                "font": col.get("font", "Lora"),
                "size": col["size"],
                "color": INK,
                "anchor": (col["x0"], col["bottom"] - (col["bottom"] - col["top"]) * 0.18),
            }
        ]
        redact_and_overlay(p_last, ops_last, pw, ph)

        with open(out, "wb") as f:
            writer.write(f)
        import os
        os.remove(tmp1)
        print(f"  done -> {out}")


if __name__ == "__main__":
    main()
