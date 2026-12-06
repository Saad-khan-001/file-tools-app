# File Tools — Test Results

Tested on 6 Dec 2026 against the live app at http://127.0.0.1:5000.
Every tool was tested with a real file through its real upload endpoint.

| Tool | Result | Details | Output size |
|---|---|---|---|
| PDF merge (3p + 2p = 5p) | PASS | pages=5 | 2299422 bytes |
| PDF split ranges 1-2,3 | PASS | zip files=['pages-1-2.pdf', 'pages-3-3.pdf'] | 1777 bytes |
| PDF split every page | PASS | zip files=['page-1.pdf', 'page-2.pdf', 'page-3.pdf'] | 2302 bytes |
| PDF compress (2.3MB photo PDF) | PASS | 2297822 -> 150130 bytes | 150130 bytes |
| PDF rotate 90 | PASS | pages=3 | 2334 bytes |
| Photos to PDF (2 photos) | PASS | pages=2 | 806587 bytes |
| PDF to photos (3 pages) | PASS | zip files=['page-1.png', 'page-2.png', 'page-3.png'] | 37405 bytes |
| PDF to text | PASS | contains 'Test Document 1' | 413 bytes |
| PDF to Word | PASS | valid .docx | 36909 bytes |
| PDF protect | PASS | encrypted=True | 2666 bytes |
| PDF unlock | PASS | pages=3 | 2331 bytes |
| PDF sign (image on p1) | PASS | pages=3 | 6502 bytes |
| Word to PDF | PASS | pages=1 | 15238 bytes |
| Excel to PDF | PASS | pages=1 | 7990 bytes |
| PowerPoint to PDF | PASS | pages=1 | 13452 bytes |
| Text to PDF (typed text) | PASS | PDF ok | 1637 bytes |
| Text to PDF (.txt upload) | PASS | PDF ok | 1512 bytes |
| Photo compress (1.8MB jpg) | PASS | 1836361 -> 472024 bytes | 472024 bytes |
| Photo resize to 800px wide | PASS | size=(800, 600) | 228732 bytes |
| Photo convert PNG to JPG | PASS | JPEG image data, JFIF standard 1.01, aspect ratio, density 1x1, segment length 16, baseline, precision 8, 1600x1200, components 3 | 1379012 bytes |
| Photo crop centre square | PASS | size=(1200, 1200) | 948274 bytes |
| Video compress (720p, real photo video) | PASS | ISO Media, MP4 Base Media v1 [ISO 14496-12:2003], 639912 -> 272645 | 272645 bytes |
| Video convert AVI to MP4 | PASS | ISO Media, MP4 Base Media v1 [ISO 14496-12:2003] | 151329 bytes |
| Video trim 2s to 5s | PASS | ISO Media, MP4 Base Media v1 [ISO 14496-12:2003] | 70973 bytes |
| Video to MP3 | PASS | Audio file with ID3 version 2.4.0, contains: MPEG ADTS, layer III, v1, 56 kbps, 44.1 kHz, Monaural | 33354 bytes |
| QR code | PASS | size=(512, 512) | 2475 bytes |

**26/26 tools passed.**

## Bug found and fixed during testing

- **PDF merge first failed (HTTP 500):** `pypdf` 7.2 has no `PdfMerger`
  class. Fixed by merging with `PdfWriter` instead. Re-tested: PASS
  (3-page + 2-page PDF = 5-page merged PDF).

## Tools NOT included (honest reasons)

- **OCR — read text from a photo:** code is written in `app.py`, but the
  `tesseract` program could not be installed — `apt-get update` hangs and
  the package is not found in the package lists. The tool is hidden from
  the page until tesseract is installed.
- **PDF to PowerPoint:** left out — LibreOffice makes a poor PowerPoint
  from a PDF.
- **Remove photo background:** left out — needs an AI model that is not
  free to run locally.
- **Edit text inside a PDF:** left out — needs a different kind of tool.
  The app can add a signature image to a PDF instead.
- **Word to JPG / Excel to Word:** left out — rarely needed, and the
  Word/Excel to PDF tools cover the common need.
- **Screen recorder, translate, spell check, link shortener, zip/unzip:**
  not file-processing tools — they are phone/computer features or other
  websites, not part of this app.

