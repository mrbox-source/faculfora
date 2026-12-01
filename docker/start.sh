#!/bin/sh
# Serve o site com nginx e regenera os dados uma vez por dia.
set -e
mkdir -p "$DATA_DIR"
if [ ! -e "$DATA_DIR/www" ]; then
  ln -sfn /app/placeholder "$DATA_DIR/www"
fi

(
  while true; do
    echo "[faculfora] build iniciado $(date)"
    if python -m faculfora.build; then
      echo "[faculfora] build concluído $(date)"
    else
      echo "[faculfora] build FALHOU $(date) - mantendo versão anterior"
    fi
    sleep "${REBUILD_SECONDS:-86400}"
  done
) &

exec nginx -g 'daemon off;'
