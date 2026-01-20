# Usamos una versión ligera de Python
FROM python:3.9-slim

# 1. INSTALAR TESSERACT (ESPAÑOL) Y POPPLER EN EL SISTEMA LINUX
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-spa \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# 2. Configurar carpeta de trabajo
WORKDIR /app

# 3. Copiar archivos del proyecto
COPY . /app

# 4. Instalar librerías de Python
RUN pip install --no-cache-dir -r requirements.txt

# 5. Comando para iniciar la web
CMD ["gunicorn", "app:app", "--bind", "0.0.0.0:10000", "--timeout", "120"]
