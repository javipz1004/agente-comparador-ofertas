# Imagen del agente. Se construye desde la carpeta agente/:
#   az acr build --registry <acr> --image agente:<tag> agente
# La configuración (endpoint, claves, URLs de las agencias) llega por variables de entorno:
# el .env no entra en la imagen (ver .dockerignore).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Sin permisos de root dentro del contenedor
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
