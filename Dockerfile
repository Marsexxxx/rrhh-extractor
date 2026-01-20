# Usamos la imagen COMPLETA de Python (más estable que slim)
FROM python:3.9

# Evitamos mensajes de error de terminal
ENV DEBIAN_FRONTEND=noninteractive

# 1. Instalar Tesseract (Español) y Poppler
# Agregamos 'apt-get clean' para reducir errores de caché
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-spa \
    poppler-utils \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# 2. Configurar carpeta
WORKDIR /app

# 3. Copiar archivos
COPY . /app

# 4. Instalar librerías de Python
# Actualizamos pip primero para evitar errores de instalación
RUN pip install --upgrade pip
RUN pip install --no-cache-dir -r requirements.txt

# 5. Iniciar la web
CMD ["gunicorn", "app:app", "--bind", "0.0.0.0:10000", "--timeout", "120"]
