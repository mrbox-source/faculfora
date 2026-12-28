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
      # consulta todas as URLs da sitemap publicada e corrige as que não respondem bem
      python -m faculfora.verificar || echo "[faculfora] verificação falhou $(date)"
      sleep "${REBUILD_SECONDS:-21600}"
    else
      echo "[faculfora] build FALHOU $(date) - mantendo versão anterior, nova tentativa em 30 min"
      sleep 1800
    fi
  done
) &

# IndexNow: envia URLs novas/alteradas a partir da VPS (1x por hora)
python -m faculfora.indexnow --loop &

exec nginx -g 'daemon off;'
