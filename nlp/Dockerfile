FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/models \
    HF_HOME=/models \
    SENTENCE_TRANSFORMERS_HOME=/models

WORKDIR /app

RUN addgroup --system nlpuser && adduser --system --ingroup nlpuser nlpuser \
    && mkdir -p /models && chown -R nlpuser:nlpuser /models

COPY requirements.txt /app/nlp/requirements.txt
RUN pip install --no-cache-dir \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    "torch==2.5.1+cpu" \
    -r /app/nlp/requirements.txt

COPY __init__.py main.py model.py schemas.py /app/nlp/

USER nlpuser

EXPOSE 8001

HEALTHCHECK --interval=20s --timeout=5s --start-period=60s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health')"

CMD ["uvicorn", "nlp.main:app", "--host", "0.0.0.0", "--port", "8001"]
