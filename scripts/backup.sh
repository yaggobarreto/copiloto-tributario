#!/usr/bin/env bash
# Backup diário (SPEC §18.5): dump do PostgreSQL + arquivos do storage local.
# Retenção local de RETENTION_DAYS dias; cópia no S3/R2 quando STORAGE_BACKEND=s3.
#
# Uso na VM (cron às 03:00):
#   0 3 * * * cd /opt/copiloto && ./scripts/backup.sh >> backups/backup.log 2>&1
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash no Windows: não converter caminhos do contêiner

COMPOSE=${COMPOSE:-"docker compose -f docker-compose.prod.yml --env-file .env.stack"}
BACKUP_DIR=${BACKUP_DIR:-./backups}
RETENTION_DAYS=${RETENTION_DAYS:-14}
stamp=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$BACKUP_DIR"

db_file="$BACKUP_DIR/copiloto-db-$stamp.dump"
files_file="$BACKUP_DIR/copiloto-storage-$stamp.tar.gz"

echo "[$(date -u +%FT%TZ)] backup do banco -> $db_file"
$COMPOSE exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --compress=6' \
  > "$db_file.partial"
mv "$db_file.partial" "$db_file"

echo "[$(date -u +%FT%TZ)] backup do storage local -> $files_file"
$COMPOSE exec -T api tar -C /data -czf - storage > "$files_file.partial"
mv "$files_file.partial" "$files_file"

# Cópia fora da VM, no mesmo bucket do storage (prefixo backups/), com a mesma retenção.
$COMPOSE exec -T api python scripts/upload_backup.py "$(basename "$db_file")" "$RETENTION_DAYS" < "$db_file"

find "$BACKUP_DIR" -name 'copiloto-*' -type f -mtime +"$RETENTION_DAYS" -print -delete
echo "[$(date -u +%FT%TZ)] backup concluído"
