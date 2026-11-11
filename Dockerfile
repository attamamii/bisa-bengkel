FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 5000

# Waitress: server WSGI multi-thread sederhana, cocok untuk demo maupun
# deployment kecil. Ganti dengan Gunicorn + Nginx bila memakai Linux.
CMD ["waitress-serve", "--host=0.0.0.0", "--port=5000", "--threads=8", "run:app"]
