FROM python:3.15-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY download.py model*/ ./
RUN mkdir -p model && for file in tokenizer.json model_quint8_avx2.onnx; do if [ -f "$file" ]; then mv "$file" model/; fi; done && python download.py
COPY app ./app
COPY tests ./tests
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
