# syntax=docker/dockerfile:1
# Build args:
#   WHISPER_MODEL     tiny | base | small ...     (baked into the image)
#   WITH_TRANSLATION  0 | 1                       1 converts NLLB-200 600M (large build, needs ~6 GB RAM to convert)

FROM python:3.11-slim AS models
ARG WHISPER_MODEL=base
ARG WITH_TRANSLATION=0
WORKDIR /build
COPY requirements.txt requirements-convert.txt ./
COPY scripts/prepare_models.py ./
RUN pip install --no-cache-dir -r requirements.txt \
 && if [ "$WITH_TRANSLATION" = "1" ]; then pip install --no-cache-dir -r requirements-convert.txt; fi
RUN python prepare_models.py --models-dir /models --whisper ${WHISPER_MODEL} \
 && if [ "$WITH_TRANSLATION" = "1" ]; then python prepare_models.py --models-dir /models --translation; fi

FROM python:3.11-slim
ARG WHISPER_MODEL=base
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 MODELS_DIR=/srv/models WHISPER_MODEL=${WHISPER_MODEL} PORT=8000
WORKDIR /srv
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY --from=models /models /srv/models
COPY app ./app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/healthz')"
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
