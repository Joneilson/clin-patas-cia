#!/usr/bin/env bash
# Recria o banco local de teste e roda migrations, seed e testes.
# Uso: DB_URL=postgresql://postgres@localhost:5432/erp ./db/rodar_local.sh
set -euo pipefail
cd "$(dirname "$0")"
for f in migrations/*.sql seed/*.sql; do
  echo "→ $f"; psql "$DB_URL" -v ON_ERROR_STOP=1 -q -f "$f" >/dev/null
done
echo "→ tests/test_fluxos.sql"
psql "$DB_URL" -v ON_ERROR_STOP=1 -q -f tests/test_fluxos.sql 2>&1 | grep -E "OK|FALHOU|ERRO|ERROR|PASSARAM" | sed -E 's/^psql:[^ ]+ //; s/NOTICE:  //'
