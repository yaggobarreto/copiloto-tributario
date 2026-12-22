"""Envia um backup (lido da entrada padrão) ao bucket S3/R2 e apaga os mais antigos.

Roda dentro do contêiner da API, que já tem boto3 e as variáveis S3_*. Com storage local, não
faz nada: o backup fica só na VM.
Uso: python scripts/upload_backup.py <nome-do-arquivo> <dias-de-retencao> < arquivo
"""

import sys
from datetime import UTC, datetime, timedelta

sys.path.insert(0, "apps/api/src")

from app.config import get_settings

PREFIX = "backups/"


def main() -> None:
    name, retention_days = sys.argv[1], int(sys.argv[2])
    settings = get_settings()
    if settings.storage_backend != "s3":
        print("storage local: backup mantido apenas na VM")
        return
    import boto3

    client = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url or None,
        aws_access_key_id=(
            settings.s3_access_key_id.get_secret_value() if settings.s3_access_key_id else None
        ),
        aws_secret_access_key=(
            settings.s3_secret_access_key.get_secret_value()
            if settings.s3_secret_access_key
            else None
        ),
    )
    client.put_object(Bucket=settings.s3_bucket, Key=PREFIX + name, Body=sys.stdin.buffer.read())
    print(f"enviado: {PREFIX}{name}")
    limit = datetime.now(UTC) - timedelta(days=retention_days)
    pages = client.get_paginator("list_objects_v2").paginate(
        Bucket=settings.s3_bucket, Prefix=PREFIX
    )
    for page in pages:
        for obj in page.get("Contents", []):
            if obj["LastModified"] < limit:
                client.delete_object(Bucket=settings.s3_bucket, Key=obj["Key"])
                print(f"removido: {obj['Key']}")


if __name__ == "__main__":
    main()
