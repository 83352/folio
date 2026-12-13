FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libmagic1 poppler-utils tesseract-ocr tesseract-ocr-eng tzdata antiword catdoc && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/folio
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
RUN groupadd -g 10001 folio && useradd -r -u 10001 -g folio folio && install -d -m 0700 -o folio -g folio /data /session
COPY --chown=10001:10001 app app
USER 10001:10001
ENTRYPOINT ["python","-m","app.launch"]
CMD ["web"]
