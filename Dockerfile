# File Tools — deployable with Docker (Render / Hugging Face Spaces / any host).
# Installs everything the tools need: LibreOffice (Word/Excel/PowerPoint to PDF),
# ffmpeg (video), poppler-utils (PDF to images), tesseract (OCR — works here,
# unlike the local machine where apt lists are unreachable).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice \
    libreoffice-writer \
    libreoffice-calc \
    libreoffice-impress \
    ffmpeg \
    poppler-utils \
    tesseract-ocr \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Hugging Face Spaces uses port 7860; Render/Railway set $PORT themselves.
ENV PORT=7860
ENV HOST=0.0.0.0
EXPOSE 7860

CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT} --workers 2 --threads 4 --timeout 300 app:app"]
