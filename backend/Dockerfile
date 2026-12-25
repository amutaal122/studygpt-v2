FROM python:3.14-slim
RUN useradd --create-home app && mkdir -p /home/app/.cache/huggingface /home/app/beat && chown -R app:app /home/app
WORKDIR /srv
COPY requirements.txt requirements-embeddings.txt ./
# CPU build of torch: the default Linux wheel pulls in several GB of CUDA libraries.
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu torch==2.16.0+cpu \
    && pip install --no-cache-dir -r requirements-embeddings.txt
COPY app ./app
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
