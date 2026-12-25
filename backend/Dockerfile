FROM python:3.14-slim
# Tesseract reads scanned PDFs (English, Urdu, Arabic).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-urd tesseract-ocr-ara \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
# The folders used as volumes must belong to the app user, or it cannot write to them.
RUN useradd --create-home app && mkdir -p /home/app/.cache/huggingface /home/app/beat /srv/uploads \
    && chown -R app:app /home/app /srv/uploads
COPY requirements.txt requirements-embeddings.txt ./
# CPU build of torch: the default Linux wheel pulls in several GB of CUDA libraries.
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu torch==2.16.0+cpu \
    && pip install --no-cache-dir -r requirements-embeddings.txt
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
