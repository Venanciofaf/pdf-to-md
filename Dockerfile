FROM python:3.12-slim

# Tesseract (OCR) + pacotes de idioma usados pela UI: por+eng.
# tessdata do Debian bookworm fica em /usr/share/tesseract-ocr/5/tessdata
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-por \
        tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

ENV TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Conversao de PDF/OCR e pesada e demorada:
#  - workers baixos para nao estourar memoria com uploads grandes (ate 500 MB)
#  - timeout longo para conversoes demoradas
#  - reciclagem de workers para evitar acumulo de memoria do PyMuPDF
CMD gunicorn --bind 0.0.0.0:${PORT} \
    --workers 2 \
    --threads 2 \
    --timeout 600 \
    --max-requests 50 \
    --max-requests-jitter 10 \
    app:app
