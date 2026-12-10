# Imagen de la API GIRU-IA. Construir desde la RAÍZ del repo:
#   docker build -f despliegue/Dockerfile -t giru-ia-api .
#
# Si el índice ya está descomprimido en grafo/ y buscador/ (ver docs/INDEXACION.md),
# queda DENTRO de la imagen: sirve para servicios sin volúmenes (p. ej. AWS Fargate).
# Con Docker Compose, en cambio, grafo/ se monta desde el disco y pisa lo copiado.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    GIRU_PROYECTO=/app/grafo \
    GIRU_BUSCADOR=/app/buscador \
    GIRU_SESIONES=/datos/sesiones_datos

RUN apt-get update && apt-get install -y --no-install-recommends git curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY run_api.py .
COPY api/ api/
COPY buscador/ buscador/
COPY grafo/ grafo/

VOLUME ["/datos"]
EXPOSE 8000

# start-period largo: el primer arranque carga el grafo y, en CPU, embebe el corpus.
HEALTHCHECK --interval=30s --timeout=5s --start-period=600s --retries=3 \
  CMD curl -fsS http://localhost:8000/salud || exit 1

CMD ["python", "run_api.py"]
