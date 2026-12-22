# ADR-011: Extensões do esquema de dados e decisões de multi-tenancy

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

O esquema da SPEC §7.2 não cobre alguns requisitos da própria SPEC: refresh rotativo com
revogação (§17), bloqueio progressivo de login (§17), status de lote de importação (§9.1),
progresso da simulação de carteira (§12) e limite mensal de tokens de IA por escritório (§13.2).

## Decisão

Tabelas e colunas adicionadas:

| Item | Motivo | RLS |
|---|---|---|
| `refresh_token` | refresh rotativo, revogação e detecção de reuso | não (consultado antes do login; guarda só hash) |
| `app_user.failed_login_count`, `locked_until` | bloqueio progressivo | — |
| `ingestion_batch` | status e contagens do lote | sim, por empresa |
| `fiscal_document.batch_id`, `issuer_name`, `recipient_name`, `has_tax_group` | rastrear o lote, exibir as partes, VAL-003 | sim |
| `portfolio_run` | progresso da simulação de carteira | sim, por escritório |
| `ai_usage` | contador mensal de tokens por escritório | não (só contadores, sem dados de cliente) |
| `ai_explanation.source` | distinguir texto de IA e texto padrão | sim |
| `report.error`, `report.created_by` | diagnóstico e auditoria | sim |
| `tax_rule.position` | ordem estável das regras (desempate do resolver) | não (regras são globais) |

Também:

- `fiscal_document_item.ncm` é `TEXT`, e não `CHAR(8)`, para guardar NCM inválido e apontá-lo na
  VAL-006 em vez de rejeitar a nota.
- **Políticas de RLS:** `company` é visível por `firm_id ∈ app.firm_ids` ou `id ∈ app.company_ids`.
  Isso permite calcular as empresas acessíveis a partir dos vínculos, sem precisar de um usuário
  com `BYPASSRLS`. Para o empresário, `accounting_firm` também é visível pela empresa vinculada
  (white-label). `audit_log` aceita inserção de qualquer contexto, mas a leitura é restrita.
- Funções `app_user_id()`, `app_firm_ids()` e `app_company_ids()` centralizam a leitura das
  variáveis de sessão nas políticas.
- A auditoria grava sem `RETURNING`, porque com RLS as linhas devolvidas também passam pela política
  de leitura.
- Empresa fora do escopo responde **404**, e não 403, para não revelar que ela existe.

## Consequências

O isolamento continua garantido no banco (ADR-002), e os testes de §19.2 cobrem API e SQL. As tabelas
sem RLS não guardam dados de clientes.
