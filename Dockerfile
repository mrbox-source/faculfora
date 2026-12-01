FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data TZ=America/Sao_Paulo
RUN apt-get update \
 && apt-get install -y --no-install-recommends nginx ca-certificates tzdata unzip \
 && rm -rf /var/lib/apt/lists/* /etc/nginx/sites-enabled/default

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY docker/nginx.conf /etc/nginx/conf.d/faculfora.conf
RUN chmod +x docker/start.sh

EXPOSE 8000
VOLUME ["/data"]
CMD ["/app/docker/start.sh"]
