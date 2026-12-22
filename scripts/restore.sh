#!/usr/bin/env bash
# Restauração de backup (SPEC §18.5).
#
# Teste (padrão): restaura num banco separado, confere tabelas, RLS e contagens, e apaga o banco.
#   ./scripts/restore.sh backups/copiloto-db-<data>.dump
# Restauração real (para api e worker, recria o banco e restaura):
#   ./scripts/restore.sh backups/copiloto-db-<data>.dump --production
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash no Windows: não converter caminhos do contêiner

COMPOSE=${COMPOSE:-"docker compose -f docker-compose.prod.yml --env-file .env.stack"}
dump=${1:?informe o arquivo .dump}
mode=${2:-test}
[ -f "$dump" ] || { echo "arquivo não encontrado: $dump" >&2; exit 1; }

psql() { $COMPOSE exec -T db sh -c "psql -v ON_ERROR_STOP=1 -U \"\$POSTGRES_USER\" -d $1 -Atc \"$2\""; }

if [ "$mode" = "--production" ]; then
  read -r -p "Isso substitui o banco de produção. Digite RESTAURAR para continuar: " answer
  [ "$answer" = "RESTAURAR" ] || { echo "cancelado"; exit 1; }
  $COMPOSE stop api worker
  target=$($COMPOSE exec -T db sh -c 'echo -n "$POSTGRES_DB"')
  psql postgres "DROP DATABASE IF EXISTS $target WITH (FORCE)"
  psql postgres "CREATE DATABASE $target"
else
  target=copiloto_restore_test
  psql postgres "DROP DATABASE IF EXISTS $target WITH (FORCE)"
  psql postgres "CREATE DATABASE $target"
fi

echo "restaurando $dump em $target..."
$COMPOSE exec -T db sh -c "pg_restore -U \"\$POSTGRES_USER\" -d $target --exit-on-error" < "$dump"

echo "conferência:"
echo "  migração:            $(psql "$target" 'SELECT version_num FROM alembic_version')"
echo "  tabelas com RLS:     $(psql "$target" "SELECT count(*) FROM pg_class WHERE relrowsecurity AND relforcerowsecurity AND relkind = 'r'")"
echo "  escritórios:         $(psql "$target" 'SELECT count(*) FROM accounting_firm')"
echo "  empresas:            $(psql "$target" 'SELECT count(*) FROM company')"
echo "  notas fiscais:       $(psql "$target" 'SELECT count(*) FROM fiscal_document')"
echo "  simulações:          $(psql "$target" 'SELECT count(*) FROM simulation')"
echo "  relatórios:          $(psql "$target" 'SELECT count(*) FROM report')"

if [ "$mode" = "--production" ]; then
  $COMPOSE up -d api worker
  echo "restauração concluída; api e worker reiniciados"
else
  psql postgres "DROP DATABASE $target"
  echo "teste de restauração concluído (banco temporário removido)"
fi
