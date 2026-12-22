# ADR-006: Idempotência da ingestão pela chave de acesso

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

Usuários reenviam os mesmos arquivos e ZIPs com frequência.

## Decisão

Restrição `UNIQUE (company_id, access_key)` em `fiscal_document`. O worker verifica a existência antes de inserir e marca o arquivo como duplicado.

## Consequências

Reenvio não duplica dados. O status do lote informa duplicadas.
