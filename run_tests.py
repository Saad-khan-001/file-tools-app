#!/usr/bin/env python3
"""Test every File Tools endpoint with real files. Writes results to TESTS.md."""
import io
import json
import os
import subprocess
import sys
import urllib.request
import urllib.error
import zipfile

BASE = "http://127.0.0.1:5000"
D = "/tmp/ft-test"
OUT = "/tmp/ft-test/out"
os.makedirs(OUT, exist_ok=True)

results = []


def post(endpoint, fields=None, files=None, timeout=300):
    """fields: dict of str->str; files: list of (fieldname, path)."""
    boundary = "----testboundary1234"
    body = io.BytesIO()
    for k, v in (fields or {}).items():
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode())
        body.write(f"{v}\r\n".encode())
    for name, path in (files or []):
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="{name}"; '
                   f'filename="{os.path.basename(path)}"\r\n'.encode())
        body.write(b"Content-Type: application/octet-stream\r\n\r\n")
        with open(path, "rb") as fh:
            body.write(fh.read())
        body.write(b"\r\n")
    body.write(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(BASE + endpoint, data=body.getvalue(), method="POST")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def check(name, endpoint, fields, files, validate, outname):
    try:
        status, headers, data = post(endpoint, fields, files)
        if status != 200:
            try:
                msg = json.loads(data).get("error", data[:200])
            except Exception:
                msg = data[:200]
            results.append((name, "FAIL", f"HTTP {status}: {msg}", ""))
            print(f"FAIL {name}: HTTP {status}: {msg}")
            return
        path = os.path.join(OUT, outname)
        with open(path, "wb") as fh:
            fh.write(data)
        ok, note = validate(path, headers)
        results.append((name, "PASS" if ok else "FAIL", note,
                        f"{len(data)} bytes"))
        print(f"{'PASS' if ok else 'FAIL'} {name}: {note} ({len(data)} bytes)")
    except Exception as e:
        results.append((name, "FAIL", f"exception: {e}", ""))
        print(f"FAIL {name}: exception {e}")


def is_pdf(p):
    with open(p, "rb") as fh:
        return fh.read(5) == b"%PDF-"


def pdf_pages(p):
    sys.path.insert(0, "/home/hatch/.local/lib/python3.12/site-packages")
    from pypdf import PdfReader
    return len(PdfReader(p).pages)


def filetype(p):
    return subprocess.run(["file", "-b", p], capture_output=True, text=True).stdout.strip()


def zip_names(p):
    with zipfile.ZipFile(p) as z:
        return z.namelist()


# --- PDF tools ---
check("PDF merge (3p + 2p = 5p)", "/api/pdf-merge", {}, [("files", f"{D}/doc1.pdf"), ("files", f"{D}/doc2.pdf")],
      lambda p, h: (is_pdf(p) and pdf_pages(p) == 5, f"pages={pdf_pages(p) if is_pdf(p) else '?'}"), "merged.pdf")
check("PDF split ranges 1-2,3", "/api/pdf-split", {"mode": "ranges", "ranges": "1-2, 3"}, [("file", f"{D}/doc1.pdf")],
      lambda p, h: (zipfile.is_zipfile(p) and len(zip_names(p)) == 2, f"zip files={zip_names(p) if zipfile.is_zipfile(p) else '?'}"), "split.zip")
check("PDF split every page", "/api/pdf-split", {"mode": "each"}, [("file", f"{D}/doc1.pdf")],
      lambda p, h: (zipfile.is_zipfile(p) and len(zip_names(p)) == 3, f"zip files={zip_names(p) if zipfile.is_zipfile(p) else '?'}"), "split-each.zip")
orig = os.path.getsize(f"{D}/doc2.pdf")
check("PDF compress (2.3MB photo PDF)", "/api/pdf-compress", {"quality": "low"}, [("file", f"{D}/doc2.pdf")],
      lambda p, h: (is_pdf(p) and os.path.getsize(p) < orig, f"{orig} -> {os.path.getsize(p)} bytes"), "compressed.pdf")
check("PDF rotate 90", "/api/pdf-rotate", {"degrees": "90", "pages": "all"}, [("file", f"{D}/doc1.pdf")],
      lambda p, h: (is_pdf(p) and pdf_pages(p) == 3, f"pages={pdf_pages(p) if is_pdf(p) else '?'}"), "rotated.pdf")
check("Photos to PDF (2 photos)", "/api/images-to-pdf", {}, [("files", f"{D}/photo.jpg"), ("files", f"{D}/small.jpg")],
      lambda p, h: (is_pdf(p) and pdf_pages(p) == 2, f"pages={pdf_pages(p) if is_pdf(p) else '?'}"), "photos.pdf")
check("PDF to photos (3 pages)", "/api/pdf-to-images", {"dpi": "100"}, [("file", f"{D}/doc1.pdf")],
      lambda p, h: (zipfile.is_zipfile(p) and len(zip_names(p)) == 3, f"zip files={zip_names(p) if zipfile.is_zipfile(p) else '?'}"), "pages.zip")
check("PDF to text", "/api/pdf-text", {}, [("file", f"{D}/doc1.pdf")],
      lambda p, h: (b"Test Document 1" in open(p, "rb").read(), "contains 'Test Document 1'"), "text.txt")
check("PDF to Word", "/api/pdf-to-word", {}, [("file", f"{D}/doc1.pdf")],
      lambda p, h: (zipfile.is_zipfile(p) and "word/document.xml" in zip_names(p), "valid .docx"), "document.docx")
check("PDF protect", "/api/pdf-protect", {"password": "secret123"}, [("file", f"{D}/doc1.pdf")],
      lambda p, h: (is_pdf(p) and __import__("pypdf").PdfReader(p).is_encrypted, "encrypted=True"), "protected.pdf")
# unlock: use the protected file just made
check("PDF unlock", "/api/pdf-unlock", {"password": "secret123"}, [("file", f"{OUT}/protected.pdf")],
      lambda p, h: (is_pdf(p) and pdf_pages(p) == 3, f"pages={pdf_pages(p) if is_pdf(p) else '?'}"), "unlocked.pdf")
check("PDF sign (image on p1)", "/api/pdf-sign", {"page": "1", "position": "bottom-right"},
      [("file", f"{D}/doc1.pdf"), ("signature", f"{D}/signature.png")],
      lambda p, h: (is_pdf(p) and pdf_pages(p) == 3, f"pages={pdf_pages(p) if is_pdf(p) else '?'}"), "signed.pdf")

# --- document tools ---
check("Word to PDF", "/api/word-to-pdf", {}, [("file", f"{D}/test.docx")],
      lambda p, h: (is_pdf(p) and pdf_pages(p) >= 1, f"pages={pdf_pages(p) if is_pdf(p) else '?'}"), "word.pdf")
check("Excel to PDF", "/api/excel-to-pdf", {}, [("file", f"{D}/test.xlsx")],
      lambda p, h: (is_pdf(p) and pdf_pages(p) >= 1, f"pages={pdf_pages(p) if is_pdf(p) else '?'}"), "excel.pdf")
check("PowerPoint to PDF", "/api/ppt-to-pdf", {}, [("file", f"{D}/test.pptx")],
      lambda p, h: (is_pdf(p) and pdf_pages(p) >= 1, f"pages={pdf_pages(p) if is_pdf(p) else '?'}"), "ppt.pdf")
check("Text to PDF (typed text)", "/api/text-to-pdf", {"title": "My Note", "text": "Hello world.\nSecond line."}, [],
      lambda p, h: (is_pdf(p), "PDF ok"), "text.pdf")
check("Text to PDF (.txt upload)", "/api/text-to-pdf", {}, [("file", f"{D}/note.txt")],
      lambda p, h: (is_pdf(p), "PDF ok"), "text2.pdf")

# --- photo tools ---
pj = os.path.getsize(f"{D}/photo.jpg")
check("Photo compress (1.8MB jpg)", "/api/image-compress", {"quality": "50"}, [("file", f"{D}/photo.jpg")],
      lambda p, h: (os.path.getsize(p) < pj, f"{pj} -> {os.path.getsize(p)} bytes"), "compressed.jpg")
check("Photo resize to 800px wide", "/api/image-resize", {"width": "800"}, [("file", f"{D}/photo.jpg")],
      lambda p, h: (__import__("PIL.Image", fromlist=["Image"]).open(p).size == (800, 600), f"size={__import__('PIL.Image', fromlist=['Image']).open(p).size}"), "resized.jpg")
check("Photo convert PNG to JPG", "/api/image-convert", {"format": "jpg"}, [("file", f"{D}/photo.png")],
      lambda p, h: ("JPEG" in filetype(p), filetype(p)), "converted.jpg")
check("Photo crop centre square", "/api/image-crop", {"preset": "center-square"}, [("file", f"{D}/photo.jpg")],
      lambda p, h: (__import__("PIL.Image", fromlist=["Image"]).open(p).size == (1200, 1200), f"size={__import__('PIL.Image', fromlist=['Image']).open(p).size}"), "cropped.jpg")

# --- video tools ---
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", f"{D}/test.mp4", "-c:v", "libx264",
                "-c:a", "aac", f"{D}/test.avi"], check=True)
vm = os.path.getsize(f"{D}/smooth.mp4")
check("Video compress (720p, real photo video)", "/api/video-compress", {}, [("file", f"{D}/smooth.mp4")],
      lambda p, h: (("MP4" in filetype(p) or "ISO Media" in filetype(p)) and os.path.getsize(p) < vm, f"{filetype(p)}, {vm} -> {os.path.getsize(p)}"), "vcompressed.mp4")
check("Video convert AVI to MP4", "/api/video-convert", {}, [("file", f"{D}/test.avi")],
      lambda p, h: ("MP4" in filetype(p) or "ISO Media" in filetype(p), filetype(p)), "vconverted.mp4")
check("Video trim 2s to 5s", "/api/video-trim", {"start": "2", "end": "5"}, [("file", f"{D}/test.mp4")],
      lambda p, h: ("MP4" in filetype(p) or "ISO Media" in filetype(p), filetype(p)), "vtrimmed.mp4")
check("Video to MP3", "/api/video-to-mp3", {}, [("file", f"{D}/test.mp4")],
      lambda p, h: ("Audio" in filetype(p) or "MPEG" in filetype(p), filetype(p)), "audio.mp3")

# --- QR ---
check("QR code", "/api/qr", {"text": "https://example.com", "size": "512"}, [],
      lambda p, h: (__import__("PIL.Image", fromlist=["Image"]).open(p).size == (512, 512), f"size={__import__('PIL.Image', fromlist=['Image']).open(p).size}"), "qr.png")

# --- write TESTS.md ---
lines = ["# File Tools — Test Results", "",
         "Tested on 6 Dec 2026 against the live app at http://127.0.0.1:5000.",
         "Every tool was tested with a real file through its real upload endpoint.",
         "", "| Tool | Result | Details | Output size |",
         "|---|---|---|---|"]
for name, res, note, size in results:
    lines.append(f"| {name} | {res} | {note} | {size} |")
npass = sum(1 for r in results if r[1] == "PASS")
lines += ["", f"**{npass}/{len(results)} tools passed.**", ""]
with open("/home/hatch/workspace/file-tools-app/TESTS.md", "w") as fh:
    fh.write("\n".join(lines) + "\n")
print(f"\n{npass}/{len(results)} passed. Wrote TESTS.md")
