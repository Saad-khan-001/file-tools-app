#!/usr/bin/env python3
"""
File Tools — a free, local, full-stack file-tools web app.
No sign-up, no accounts, no payments. Files are processed on this
computer only and auto-deleted after 30 minutes (or right after download).

Run:  PYTHONPATH=/home/hatch/.local/lib/python3.12/site-packages python3 app.py
Then open: http://127.0.0.1:5000
"""
import io
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
import zipfile

from flask import Flask, jsonify, request, send_file, after_this_request
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WORK_DIR = os.path.join(BASE_DIR, "work")
os.makedirs(WORK_DIR, exist_ok=True)

MAX_MB = 200
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_MB * 1024 * 1024

TESSERACT = shutil.which("tesseract") is not None


# ---------------------------------------------------------------- helpers
def new_job():
    d = os.path.join(WORK_DIR, uuid.uuid4().hex)
    os.makedirs(d, exist_ok=True)
    return d


def schedule_delete(path, delay=60):
    def _rm():
        time.sleep(delay)
        shutil.rmtree(path, ignore_errors=True)
        if os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass
    threading.Thread(target=_rm, daemon=True).start()


def sweep_old():
    """Delete work dirs older than 30 minutes, every 10 minutes."""
    while True:
        time.sleep(600)
        now = time.time()
        for name in os.listdir(WORK_DIR):
            p = os.path.join(WORK_DIR, name)
            try:
                if now - os.path.getmtime(p) > 1800:
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass


threading.Thread(target=sweep_old, daemon=True).start()


def err(msg, code=400):
    return jsonify({"ok": False, "error": msg}), code


def get_file(field="file"):
    f = request.files.get(field)
    if f is None or f.filename == "":
        return None, err("Please choose a file first.")
    return f, None


def save_upload(f, jobdir, name=None):
    fn = secure_filename(name or f.filename)
    path = os.path.join(jobdir, fn)
    f.save(path)
    return path


def send_result(jobdir, out_path, download_name, orig_size):
    out_size = os.path.getsize(out_path)

    @after_this_request
    def _cleanup(response):
        schedule_delete(jobdir, delay=60)
        return response

    resp = send_file(out_path, as_attachment=True, download_name=download_name)
    resp.headers["X-Orig-Size"] = str(orig_size)
    resp.headers["X-Out-Size"] = str(out_size)
    return resp


def zip_files(jobdir, paths, zip_name):
    zpath = os.path.join(jobdir, zip_name)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            z.write(p, os.path.basename(p))
    return zpath


def parse_ranges(text, max_page):
    """'1-3, 5' -> [(1,3),(5,5)]  (1-based, inclusive)."""
    out = []
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            a, b = int(a), int(b)
        else:
            a = b = int(part)
        if a < 1 or b > max_page or a > b:
            raise ValueError(f"Page numbers must be between 1 and {max_page}.")
        out.append((a, b))
    if not out:
        raise ValueError("Type page numbers, e.g. 1-3, 5")
    return out


def lo_convert(src, jobdir, fmt="pdf"):
    """LibreOffice headless conversion (Word/Excel/PowerPoint -> PDF)."""
    outdir = os.path.join(jobdir, "lo_out")
    os.makedirs(outdir, exist_ok=True)
    profile = os.path.join(jobdir, "lo_profile")
    env = dict(os.environ)
    cmd = ["soffice", "--headless", "--norestore",
           f"-env:UserInstallation=file://{profile}",
           "--convert-to", fmt, "--outdir", outdir, src]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=240, env=env)
    outs = [os.path.join(outdir, f) for f in os.listdir(outdir)]
    if not outs:
        raise RuntimeError("Conversion failed. Details: " + (r.stderr or r.stdout or "unknown")[-500:])
    return outs[0]


# ---------------------------------------------------------------- pages
@app.route("/")
def index():
    from flask import render_template
    return render_template("index.html", ocr_available=TESSERACT)


@app.route("/api/features")
def features():
    return jsonify({"ok": True, "ocr": TESSERACT, "max_mb": MAX_MB})


# ---------------------------------------------------------------- PDF tools
@app.route("/api/pdf-merge", methods=["POST"])
def pdf_merge():
    files = request.files.getlist("files")
    if len(files) < 2:
        return err("Please choose at least 2 PDF files.")
    import pypdf
    jobdir = new_job()
    writer = pypdf.PdfWriter()
    total = 0
    try:
        for f in files:
            if not f.filename.lower().endswith(".pdf"):
                return err("All files must be PDF files.")
            p = save_upload(f, jobdir)
            total += os.path.getsize(p)
            reader = pypdf.PdfReader(p)
            for page in reader.pages:
                writer.add_page(page)
        out = os.path.join(jobdir, "merged.pdf")
        with open(out, "wb") as fh:
            writer.write(fh)
    except Exception as e:
        return err("Could not merge: " + str(e))
    return send_result(jobdir, out, "merged.pdf", total)


@app.route("/api/pdf-split", methods=["POST"])
def pdf_split():
    f, e = get_file()
    if e:
        return e
    import pypdf
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        reader = pypdf.PdfReader(src)
        n = len(reader.pages)
        mode = request.form.get("mode", "ranges")
        outs = []
        if mode == "each":
            for i, page in enumerate(reader.pages):
                w = pypdf.PdfWriter()
                w.add_page(page)
                p = os.path.join(jobdir, f"page-{i+1}.pdf")
                with open(p, "wb") as fh:
                    w.write(fh)
                outs.append(p)
        else:
            ranges = parse_ranges(request.form.get("ranges", ""), n)
            for k, (a, b) in enumerate(ranges, 1):
                w = pypdf.PdfWriter()
                for i in range(a - 1, b):
                    w.add_page(reader.pages[i])
                p = os.path.join(jobdir, f"pages-{a}-{b}.pdf")
                with open(p, "wb") as fh:
                    w.write(fh)
                outs.append(p)
        z = zip_files(jobdir, outs, "split.zip")
    except ValueError as ve:
        return err(str(ve))
    except Exception as e:
        return err("Could not split: " + str(e))
    return send_result(jobdir, z, "split-pdfs.zip", total)


@app.route("/api/pdf-compress", methods=["POST"])
def pdf_compress():
    f, e = get_file()
    if e:
        return e
    import pymupdf
    from PIL import Image
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    quality = request.form.get("quality", "medium")
    max_px = {"high": 2000, "medium": 1500, "low": 1000}.get(quality, 1500)
    jpg_q = {"high": 85, "medium": 75, "low": 60}.get(quality, 75)
    out = os.path.join(jobdir, "compressed.pdf")
    try:
        doc = pymupdf.open(src)
        for page in doc:
            for img in page.get_images(full=True):
                xref = img[0]
                try:
                    base = doc.extract_image(xref)
                except Exception:
                    continue
                if base["ext"] not in ("jpeg", "jpg"):
                    continue
                if base["width"] <= max_px:
                    continue
                pix = pymupdf.Pixmap(doc, xref)
                if pix.n > 3:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                nw = max_px
                nh = max(1, int(pix.height * max_px / pix.width))
                pil = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                pil = pil.resize((nw, nh), Image.LANCZOS)
                buf = io.BytesIO()
                pil.save(buf, "JPEG", quality=jpg_q)
                doc.update_stream(xref, buf.getvalue())
        doc.save(out, garbage=4, deflate=True, clean=True)
        doc.close()
        # Fallback: if nothing was saved, re-render pages as images (smaller).
        if os.path.getsize(out) >= total * 0.98:
            doc = pymupdf.open(src)
            new = pymupdf.open()
            dpi = {"high": 200, "medium": 150, "low": 110}[quality]
            for page in doc:
                pix = page.get_pixmap(dpi=dpi)
                buf = io.BytesIO()
                Image.frombytes("RGB", (pix.width, pix.height), pix.samples).save(
                    buf, "JPEG", quality=jpg_q)
                buf.seek(0)
                npage = new.new_page(width=page.rect.width, height=page.rect.height)
                npage.insert_image(page.rect, stream=buf.read())
            new.save(out, garbage=4, deflate=True)
            new.close()
            doc.close()
    except Exception as e:
        return err("Could not compress: " + str(e))
    return send_result(jobdir, out, "compressed.pdf", total)


@app.route("/api/pdf-rotate", methods=["POST"])
def pdf_rotate():
    f, e = get_file()
    if e:
        return e
    import pypdf
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        deg = int(request.form.get("degrees", "90"))
        if deg not in (90, 180, 270):
            return err("Choose 90, 180 or 270 degrees.")
        reader = pypdf.PdfReader(src)
        n = len(reader.pages)
        pages = request.form.get("pages", "all").strip().lower()
        if pages in ("all", ""):
            idx = list(range(n))
        else:
            idx = []
            for a, b in parse_ranges(pages, n):
                idx.extend(range(a - 1, b))
        writer = pypdf.PdfWriter()
        for i, page in enumerate(reader.pages):
            if i in idx:
                page.rotate(deg)
            writer.add_page(page)
        out = os.path.join(jobdir, "rotated.pdf")
        with open(out, "wb") as fh:
            writer.write(fh)
    except ValueError as ve:
        return err(str(ve))
    except Exception as e:
        return err("Could not rotate: " + str(e))
    return send_result(jobdir, out, "rotated.pdf", total)


@app.route("/api/images-to-pdf", methods=["POST"])
def images_to_pdf():
    files = request.files.getlist("files")
    if not files or files[0].filename == "":
        return err("Please choose at least 1 photo.")
    from PIL import Image
    jobdir = new_job()
    total = 0
    imgs = []
    try:
        for f in files:
            p = save_upload(f, jobdir)
            total += os.path.getsize(p)
            im = Image.open(p).convert("RGB")
            imgs.append(im)
        out = os.path.join(jobdir, "photos.pdf")
        imgs[0].save(out, save_all=True, append_images=imgs[1:])
    except Exception as e:
        return err("Could not make PDF: " + str(e))
    return send_result(jobdir, out, "photos.pdf", total)


@app.route("/api/pdf-to-images", methods=["POST"])
def pdf_to_images():
    f, e = get_file()
    if e:
        return e
    import pymupdf
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        dpi = int(request.form.get("dpi", "150"))
        dpi = max(72, min(300, dpi))
        doc = pymupdf.open(src)
        outs = []
        for i, page in enumerate(doc):
            pix = page.get_pixmap(dpi=dpi)
            p = os.path.join(jobdir, f"page-{i+1}.png")
            pix.save(p)
            outs.append(p)
        doc.close()
        z = zip_files(jobdir, outs, "pages.zip")
    except Exception as e:
        return err("Could not convert: " + str(e))
    return send_result(jobdir, z, "pdf-pages.zip", total)


@app.route("/api/pdf-text", methods=["POST"])
def pdf_text():
    f, e = get_file()
    if e:
        return e
    import pymupdf
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        doc = pymupdf.open(src)
        parts = []
        for i, page in enumerate(doc):
            parts.append(f"----- Page {i+1} -----\n" + page.get_text())
        doc.close()
        out = os.path.join(jobdir, "text.txt")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write("\n".join(parts))
    except Exception as e:
        return err("Could not read text: " + str(e))
    return send_result(jobdir, out, "pdf-text.txt", total)


@app.route("/api/pdf-to-word", methods=["POST"])
def pdf_to_word():
    f, e = get_file()
    if e:
        return e
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    out = os.path.join(jobdir, "document.docx")
    try:
        from pdf2docx import Converter
        cv = Converter(src)
        cv.convert(out)
        cv.close()
    except Exception as e:
        return err("Could not convert to Word: " + str(e))
    return send_result(jobdir, out, "document.docx", total)


@app.route("/api/pdf-protect", methods=["POST"])
def pdf_protect():
    f, e = get_file()
    if e:
        return e
    import pypdf
    pw = request.form.get("password", "")
    if not pw:
        return err("Please type a password.")
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        reader = pypdf.PdfReader(src)
        writer = pypdf.PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        writer.encrypt(pw)
        out = os.path.join(jobdir, "protected.pdf")
        with open(out, "wb") as fh:
            writer.write(fh)
    except Exception as e:
        return err("Could not protect: " + str(e))
    return send_result(jobdir, out, "protected.pdf", total)


@app.route("/api/pdf-unlock", methods=["POST"])
def pdf_unlock():
    f, e = get_file()
    if e:
        return e
    import pypdf
    pw = request.form.get("password", "")
    if not pw:
        return err("Please type the password.")
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        reader = pypdf.PdfReader(src)
        if reader.is_encrypted:
            if reader.decrypt(pw) == 0:
                return err("Wrong password. The PDF could not be unlocked.")
        writer = pypdf.PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        out = os.path.join(jobdir, "unlocked.pdf")
        with open(out, "wb") as fh:
            writer.write(fh)
    except Exception as e:
        return err("Could not unlock: " + str(e))
    return send_result(jobdir, out, "unlocked.pdf", total)


@app.route("/api/pdf-sign", methods=["POST"])
def pdf_sign():
    f, e = get_file()
    if e:
        return e
    sig = request.files.get("signature")
    if sig is None or sig.filename == "":
        return err("Please choose your signature photo.")
    import pymupdf
    jobdir = new_job()
    src = save_upload(f, jobdir)
    sig_path = save_upload(sig, jobdir, "signature.png")
    total = os.path.getsize(src)
    try:
        page_no = int(request.form.get("page", "1"))
        pos = request.form.get("position", "bottom-right")
        doc = pymupdf.open(src)
        if page_no < 1 or page_no > len(doc):
            return err(f"Page must be between 1 and {len(doc)}.")
        page = doc[page_no - 1]
        r = page.rect
        w, h = 150, 60
        margin = 36
        spots = {
            "bottom-right": (r.width - w - margin, r.height - h - margin),
            "bottom-left": (margin, r.height - h - margin),
            "top-right": (r.width - w - margin, margin),
            "top-left": (margin, margin),
            "center": ((r.width - w) / 2, (r.height - h) / 2),
        }
        x, y = spots.get(pos, spots["bottom-right"])
        page.insert_image(pymupdf.Rect(x, y, x + w, y + h), filename=sig_path)
        out = os.path.join(jobdir, "signed.pdf")
        doc.save(out, garbage=4, deflate=True)
        doc.close()
    except Exception as e:
        return err("Could not sign: " + str(e))
    return send_result(jobdir, out, "signed.pdf", total)

# ---------------------------------------------------------------- document tools
@app.route("/api/word-to-pdf", methods=["POST"])
def word_to_pdf():
    f, e = get_file()
    if e:
        return e
    if not f.filename.lower().endswith((".doc", ".docx")):
        return err("Please choose a Word file (.doc or .docx).")
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        out = lo_convert(src, jobdir, "pdf")
    except Exception as e:
        return err("Could not convert: " + str(e))
    return send_result(jobdir, out, "document.pdf", total)


@app.route("/api/excel-to-pdf", methods=["POST"])
def excel_to_pdf():
    f, e = get_file()
    if e:
        return e
    if not f.filename.lower().endswith((".xls", ".xlsx", ".csv", ".ods")):
        return err("Please choose an Excel file (.xls, .xlsx or .csv).")
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        out = lo_convert(src, jobdir, "pdf")
    except Exception as e:
        return err("Could not convert: " + str(e))
    return send_result(jobdir, out, "spreadsheet.pdf", total)


@app.route("/api/ppt-to-pdf", methods=["POST"])
def ppt_to_pdf():
    f, e = get_file()
    if e:
        return e
    if not f.filename.lower().endswith((".ppt", ".pptx", ".odp")):
        return err("Please choose a PowerPoint file (.ppt or .pptx).")
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        out = lo_convert(src, jobdir, "pdf")
    except Exception as e:
        return err("Could not convert: " + str(e))
    return send_result(jobdir, out, "presentation.pdf", total)


@app.route("/api/text-to-pdf", methods=["POST"])
def text_to_pdf():
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    jobdir = new_job()
    text = request.form.get("text", "")
    f = request.files.get("file")
    total = len(text.encode("utf-8"))
    if f is not None and f.filename != "":
        p = save_upload(f, jobdir)
        total = os.path.getsize(p)
        text = open(p, encoding="utf-8", errors="replace").read()
    if not text.strip():
        return err("Please type some text or choose a .txt file.")
    out = os.path.join(jobdir, "text.pdf")
    try:
        style = ParagraphStyle("body", fontName="Helvetica", fontSize=12, leading=17)
        title_style = ParagraphStyle("title", fontName="Helvetica-Bold",
                                     fontSize=16, leading=20, spaceAfter=6 * mm)
        title = request.form.get("title", "").strip()
        doc = SimpleDocTemplate(out, pagesize=A4, topMargin=20 * mm,
                                bottomMargin=20 * mm, leftMargin=20 * mm,
                                rightMargin=20 * mm)
        story = []
        if title:
            story.append(Paragraph(title.replace("&", "&amp;"), title_style))
        for para in text.split("\n"):
            para = para.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            if para.strip() == "":
                story.append(Spacer(1, 4 * mm))
            else:
                story.append(Paragraph(para, style))
                story.append(Spacer(1, 2 * mm))
        doc.build(story)
    except Exception as e:
        return err("Could not make PDF: " + str(e))
    return send_result(jobdir, out, "text.pdf", total)


# ---------------------------------------------------------------- image tools
def _open_image(jobdir, f):
    from PIL import Image
    p = save_upload(f, jobdir)
    return p, Image.open(p)


@app.route("/api/image-compress", methods=["POST"])
def image_compress():
    f, e = get_file()
    if e:
        return e
    from PIL import Image
    jobdir = new_job()
    try:
        quality = int(request.form.get("quality", "70"))
        quality = max(5, min(95, quality))
    except ValueError:
        quality = 70
    try:
        p, im = _open_image(jobdir, f)
        total = os.path.getsize(p)
        ext = os.path.splitext(p)[1].lower()
        out = os.path.join(jobdir, "compressed" + ext)
        if ext in (".jpg", ".jpeg"):
            im.convert("RGB").save(out, "JPEG", quality=quality, optimize=True)
        elif ext == ".png":
            im.save(out, "PNG", optimize=True)
            # PNG optimize alone is weak; offer smaller via quality if still big
            if os.path.getsize(out) >= total and im.mode in ("RGB", "RGBA"):
                im.convert("P").save(out, "PNG", optimize=True)
        elif ext == ".webp":
            im.save(out, "WEBP", quality=quality)
        else:
            im.convert("RGB").save(out, "JPEG", quality=quality, optimize=True)
            out = os.path.join(jobdir, "compressed.jpg")
        if not os.path.exists(out):
            return err("Could not compress this photo.")
    except Exception as e:
        return err("Could not compress: " + str(e))
    return send_result(jobdir, out, os.path.basename(out), total)


@app.route("/api/image-resize", methods=["POST"])
def image_resize():
    f, e = get_file()
    if e:
        return e
    from PIL import Image
    jobdir = new_job()
    try:
        p, im = _open_image(jobdir, f)
        total = os.path.getsize(p)
        w = request.form.get("width", "").strip()
        h = request.form.get("height", "").strip()
        if not w and not h:
            return err("Type a new width or a new height.")
        ow, oh = im.size
        if w and h:
            nw, nh = int(w), int(h)
        elif w:
            nw = int(w)
            nh = max(1, int(oh * nw / ow))
        else:
            nh = int(h)
            nw = max(1, int(ow * nh / oh))
        im2 = im.resize((nw, nh), Image.LANCZOS)
        ext = os.path.splitext(p)[1].lower() or ".jpg"
        out = os.path.join(jobdir, "resized" + ext)
        fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}.get(ext.lstrip("."), "JPEG")
        if fmt == "JPEG":
            im2.convert("RGB").save(out, fmt, quality=90)
        else:
            im2.save(out, fmt)
    except ValueError:
        return err("Width and height must be numbers.")
    except Exception as e:
        return err("Could not resize: " + str(e))
    return send_result(jobdir, out, os.path.basename(out), total)


@app.route("/api/image-convert", methods=["POST"])
def image_convert():
    f, e = get_file()
    if e:
        return e
    from PIL import Image
    jobdir = new_job()
    fmt = request.form.get("format", "jpg").lower()
    if fmt not in ("jpg", "png", "webp"):
        return err("Choose JPG, PNG or WebP.")
    try:
        p, im = _open_image(jobdir, f)
        total = os.path.getsize(p)
        out = os.path.join(jobdir, "converted." + fmt)
        if fmt == "jpg":
            im.convert("RGB").save(out, "JPEG", quality=90)
        elif fmt == "png":
            im.save(out, "PNG")
        else:
            im.save(out, "WEBP", quality=90)
    except Exception as e:
        return err("Could not convert: " + str(e))
    return send_result(jobdir, out, os.path.basename(out), total)


@app.route("/api/image-crop", methods=["POST"])
def image_crop():
    f, e = get_file()
    if e:
        return e
    from PIL import Image
    jobdir = new_job()
    try:
        p, im = _open_image(jobdir, f)
        total = os.path.getsize(p)
        ow, oh = im.size
        if request.form.get("preset") == "center-square":
            side = min(ow, oh)
            left, top = (ow - side) // 2, (oh - side) // 2
            box = (left, top, left + side, top + side)
        else:
            left = int(request.form.get("left", "0"))
            top = int(request.form.get("top", "0"))
            w = int(request.form.get("width", "0"))
            h = int(request.form.get("height", "0"))
            if w <= 0 or h <= 0:
                return err("Type the crop width and height.")
            box = (left, top, min(ow, left + w), min(oh, top + h))
        im2 = im.crop(box)
        ext = os.path.splitext(p)[1].lower() or ".jpg"
        out = os.path.join(jobdir, "cropped" + ext)
        fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}.get(ext.lstrip("."), "JPEG")
        if fmt == "JPEG":
            im2.convert("RGB").save(out, fmt, quality=90)
        else:
            im2.save(out, fmt)
    except ValueError:
        return err("Crop numbers must be whole numbers.")
    except Exception as e:
        return err("Could not crop: " + str(e))
    return send_result(jobdir, out, os.path.basename(out), total)


# ---------------------------------------------------------------- video / audio
def run_ffmpeg(args, timeout=600):
    r = subprocess.run(["ffmpeg", "-y", "-v", "error"] + args,
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "ffmpeg failed")[-500:])
    return r


@app.route("/api/video-compress", methods=["POST"])
def video_compress():
    f, e = get_file()
    if e:
        return e
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    out = os.path.join(jobdir, "compressed.mp4")
    try:
        run_ffmpeg(["-i", src, "-vf", "scale='min(1280,iw)':-2",
                    "-c:v", "libx264", "-crf", "28", "-preset", "veryfast",
                    "-c:a", "aac", "-b:a", "128k", out])
    except Exception as e:
        return err("Could not compress video: " + str(e))
    return send_result(jobdir, out, "compressed.mp4", total)


@app.route("/api/video-convert", methods=["POST"])
def video_convert():
    f, e = get_file()
    if e:
        return e
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    out = os.path.join(jobdir, "converted.mp4")
    try:
        run_ffmpeg(["-i", src, "-c:v", "libx264", "-crf", "23",
                    "-preset", "veryfast", "-c:a", "aac", "-b:a", "128k", out])
    except Exception as e:
        return err("Could not convert video: " + str(e))
    return send_result(jobdir, out, "converted.mp4", total)


@app.route("/api/video-trim", methods=["POST"])
def video_trim():
    f, e = get_file()
    if e:
        return e
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        start = float(request.form.get("start", "0"))
        end = float(request.form.get("end", "0"))
        if end <= start:
            return err("End time must be after start time.")
        out = os.path.join(jobdir, "trimmed.mp4")
        run_ffmpeg(["-ss", str(start), "-to", str(end), "-i", src,
                    "-c:v", "libx264", "-crf", "23", "-preset", "veryfast",
                    "-c:a", "aac", "-b:a", "128k", out])
    except ValueError:
        return err("Start and end must be numbers (seconds).")
    except Exception as e:
        return err("Could not trim video: " + str(e))
    return send_result(jobdir, out, "trimmed.mp4", total)


@app.route("/api/video-to-mp3", methods=["POST"])
def video_to_mp3():
    f, e = get_file()
    if e:
        return e
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    out = os.path.join(jobdir, "audio.mp3")
    try:
        run_ffmpeg(["-i", src, "-vn", "-c:a", "libmp3lame", "-q:a", "4", out])
    except Exception as e:
        return err("Could not make MP3: " + str(e))
    return send_result(jobdir, out, "audio.mp3", total)


# ---------------------------------------------------------------- QR code + OCR
@app.route("/api/qr", methods=["POST"])
def qr_code():
    import qrcode
    from PIL import Image
    text = request.form.get("text", "").strip()
    if not text:
        return err("Please type a link or some text.")
    jobdir = new_job()
    try:
        size = int(request.form.get("size", "512"))
        size = max(128, min(2048, size))
    except ValueError:
        size = 512
    try:
        qr = qrcode.QRCode(border=4, box_size=10,
                           error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(text)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        img = img.resize((size, size), Image.NEAREST)
        out = os.path.join(jobdir, "qr-code.png")
        img.save(out, "PNG")
    except Exception as e:
        return err("Could not make QR code: " + str(e))
    return send_result(jobdir, out, "qr-code.png", len(text.encode()))


@app.route("/api/ocr", methods=["POST"])
def ocr():
    if not TESSERACT:
        return err("Text reading (OCR) is not installed on this computer.")
    f, e = get_file()
    if e:
        return e
    jobdir = new_job()
    src = save_upload(f, jobdir)
    total = os.path.getsize(src)
    try:
        lang = request.form.get("lang", "eng")
        if not re.fullmatch(r"[a-z]{3}(\+[a-z]{3})?", lang):
            lang = "eng"
        r = subprocess.run(["tesseract", src, "stdout", "-l", lang],
                           capture_output=True, text=True, timeout=180)
        if r.returncode != 0:
            return err("Could not read text from this file.")
        out = os.path.join(jobdir, "ocr-text.txt")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(r.stdout)
    except Exception as e:
        return err("Could not read text: " + str(e))
    return send_result(jobdir, out, "ocr-text.txt", total)


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    print(f"File Tools running at http://{host}:{port}")
    print(f"Max file size: {MAX_MB} MB | OCR available: {TESSERACT}")
    app.run(host=host, port=port, threaded=True)
