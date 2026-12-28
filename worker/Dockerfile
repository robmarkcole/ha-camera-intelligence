FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
ENV ORT_DISABLE_TELEMETRY=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY *.whl /wheels/
COPY worker/requirements.txt /app/
RUN python -m pip install --no-index --find-links=/wheels --no-cache-dir --no-deps --require-hashes -r requirements.txt && mkdir /state && chown 10001 /state && chmod 700 /state
COPY dev/nano.py dev/worker.py dev/https_worker.py /app/dev/
USER 10001:10001
ENTRYPOINT ["python", "-B", "-s", "-m", "dev.https_worker"]
LABEL camera-intelligence.worker="1"
