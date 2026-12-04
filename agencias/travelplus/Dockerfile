# Imagen de la agencia travelplus. Se construye desde la carpeta agencias/ para poder copiar mercado_comun:
#   az acr build --registry <acr> --image travelplus:<tag> --file agencias/travelplus/Dockerfile agencias
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Paquete compartido por las tres agencias (datos del mercado simulado)
COPY mercado_comun ./mercado_comun
RUN pip install --no-cache-dir ./mercado_comun

COPY travelplus/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY travelplus/app ./app

# Sin permisos de root dentro del contenedor
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
