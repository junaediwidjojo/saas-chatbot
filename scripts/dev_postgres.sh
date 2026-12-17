#!/bin/sh
# Isolated, socket-only PostgreSQL for local development: data lives in .pgdata/ (git-ignored).
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DATA="$ROOT/.pgdata"
PORT=5433
case "${1:-}" in
  init)
    if [ -f "$DATA/PG_VERSION" ]; then echo "Already initialized: $DATA"; exit 0; fi
    initdb -D "$DATA" -U saas_owner --auth-local=trust --auth-host=reject -E UTF8 --locale=C >/dev/null
    # Small footprint for an 8 GB laptop; no TCP listener.
    cat >> "$DATA/postgresql.conf" <<CONF
listen_addresses = ''
unix_socket_directories = '$DATA'
port = $PORT
shared_buffers = 16MB
max_connections = 20
CONF
    pg_ctl -D "$DATA" -l "$DATA/server.log" -w start >/dev/null
    createdb -h "$DATA" -p $PORT -U saas_owner saas_chatbot
    echo "Initialized and started. Next: .venv/bin/python -m app.db migrate && .venv/bin/python -m app.db seed"
    ;;
  start) pg_ctl -D "$DATA" -l "$DATA/server.log" -w start ;;
  stop) pg_ctl -D "$DATA" -m fast stop ;;
  status) pg_ctl -D "$DATA" status ;;
  *) echo "Usage: $0 init|start|stop|status" >&2; exit 2 ;;
esac
