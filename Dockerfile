FROM python:3.12-slim

ARG INSTALL_OPTIONAL=false

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PDI_WEB_HOST=0.0.0.0 \
    PDI_WEB_PORT=8099

WORKDIR /app

COPY requirements.txt requirements-optional.txt ./
RUN pip install --no-cache-dir -r requirements.txt && \
    if [ "$INSTALL_OPTIONAL" = "true" ]; then pip install --no-cache-dir -r requirements-optional.txt; fi

COPY pdi.py config.example.yaml .env.example LICENSE ./
COPY src ./src
COPY web ./web
COPY agent_api ./agent_api
COPY local ./local

RUN mkdir -p /app/data/raw /app/data/processed /app/logs /app/bridge_jobs

EXPOSE 8099

CMD ["python3", "pdi.py", "serve", "--host", "0.0.0.0", "--port", "8099"]
