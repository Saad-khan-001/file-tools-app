# File Tools — Free Local File-Tools Web App

A full-stack web app with all the file tools from the list: PDF tools, photo
tools, document converters, video tools and a QR code maker. Everything runs
on your own computer — no sign-up, no accounts, no payments, no file uploads
to the internet.

## How to run it

```bash
cd ~/workspace/file-tools-app
./start.sh
```

Then open in your browser (phone or computer):

```
http://127.0.0.1:5000
```

To stop it, press `Ctrl+C` in the terminal where it is running.

`start.sh` just runs:

```bash
PYTHONPATH=/home/hatch/.local/lib/python3.12/site-packages python3 app.py
```

(The Python packages live in `~/.local/lib/python3.12/site-packages`, which is
not on the default path, so `PYTHONPATH` is needed — same as reportlab.)

## What is inside

| File | What it is |
|---|---|
| `app.py` | The whole backend (Flask) — all 26 tools |
| `templates/index.html` | The whole frontend — one dashboard page |
| `run_tests.py` | Automated tests for every tool |
| `TESTS.md` | Test results (26/26 passed) |
| `requirements.txt` | Python packages used |
| `work/` | Temporary files (auto-deleted) |

## Tools included (all tested working)

**PDF:** Merge, Split, Compress, Rotate, Photos to PDF, PDF to Photos,
PDF to Text, PDF to Word, Protect (password), Unlock, Sign (signature photo).

**Documents:** Word to PDF, Excel to PDF, PowerPoint to PDF, Text to PDF.

**Photos:** Compress, Resize, Change type (JPG/PNG/WebP), Crop.

**Video & audio:** Compress video, Convert video to MP4, Trim video,
Video to MP3.

**QR code:** Make a QR code PNG from any link or text.

## Privacy

Uploaded files are processed on this computer only. Each file is deleted
60 seconds after you download the result, and anything left over is deleted
after 30 minutes. Maximum file size: 200 MB.

## Honest limits

- **PDF to Word:** the text comes across well, but exact layout, tables and
  fonts can change. Check the Word file before using it for important work.
- **Word / Excel / PowerPoint to PDF:** done by LibreOffice. Most files look
  right, but very fancy formatting can shift a little.
- **Video tools are slow on CPU:** a 1-minute phone video takes about
  20–60 seconds. Big videos (over 200 MB) are refused.
- **PDF compress:** works best on PDFs with big photos inside (test: 2.3 MB
  → 150 KB). A PDF that is already small will not shrink much.
- **Photo compress:** a noisy or detailed photo will not shrink as much as a
  simple one.
- **OCR (read text from a photo) is NOT included:** the `tesseract` program
  could not be installed on this computer (apt package lists are unreachable),
  so the OCR tool is hidden from the page. The code for it is still in
  `app.py` — install `tesseract-ocr` and restart, and it appears.
- **PDF to PowerPoint is NOT included:** LibreOffice makes a poor PowerPoint
  from a PDF, so it was left out rather than give a bad result.
- **Background remover is NOT included:** it needs an AI model that is not
  free to run locally. Use remove.bg (free website) for that one.
- **PDF text editor (change words inside a PDF) is NOT included:** that needs
  a different kind of tool; the app can add text only as a signature image.
- The app runs on this computer only (`127.0.0.1`). To use it from a phone
  on the same Wi-Fi, the app must be started with `--host 0.0.0.0` — ask Muse
  to help with that; do not expose it to the whole internet.
