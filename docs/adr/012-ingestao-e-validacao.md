# ADR-012: Decisões de ingestão e validação

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

A SPEC §9 e §11 definem o fluxo e o catálogo de validações, mas deixam em aberto alguns pontos
de implementação que afetam o resultado visto pelo usuário.

## Decisão

1. **Percentuais em pontos percentuais.** `fiscal_document_item.*_rate` guarda o valor como no
   XML (`8.8000` = 8,8%), compatível com `NUMERIC(7,4)` da SPEC. O tax-engine trabalha com
   frações; a conversão acontece só na validação.
2. **VAL-001 e VAL-002 são fatais.** Chave de acesso ou CNPJ inválidos impedem a gravação da
   nota (SPEC §9.2). A inconsistência é gravada com `document_id` nulo, ligada à empresa, e
   deixa o semáforo vermelho. A VAL-001 também confere se a chave contém o CNPJ do emitente e o
   modelo do documento. Reenvios não duplicam essas inconsistências.
3. **VAL-004 antes da VAL-005.** Se a alíquota de CBS diverge da esperada, a VAL-005 (valor) não
   é emitida para o item: o valor divergente é consequência da alíquota. Itens sem regra vigente
   na data de emissão não são avaliados.
4. **VAL-010 em duas partes.** (a) data de emissão posterior a hoje (fuso de Brasília), por nota;
   (b) nota a mais de `ANALYSIS_WINDOW_MONTHS` (padrão 12) meses da mediana das datas do lote,
   avaliada ao fim do lote. Não há cadastro de "período analisado" no MVP.
5. **Upload grava antes de enfileirar.** A API extrai e valida o ZIP (limites, path traversal),
   grava cada XML em `raw/{company_id}/{aaaa}/{mm}/{uuid}.xml` e um mapa `chave → nome original`
   em `raw/{company_id}/batches/{batch_id}.json`, confirma a transação e só então enfileira a
   tarefa. O worker processa cada arquivo na sua própria transação, com escopo RLS da empresa.
6. **DOCTYPE recusado.** Além de `resolve_entities=False` e `no_network=True`, qualquer XML com
   DOCTYPE ou declaração de entidade é recusado: NF-e não usa DTD.
7. **Dados de demonstração no passado.** Como a VAL-010 sinaliza datas futuras, a demo e os
   testes geram notas em meses já encerrados (a partir de 2026, quando há regras no seed).

## Consequências

- O lote reporta `done`, `partial` ou `failed`; erros por arquivo ficam em `ingestion_batch.errors`
  (até 200), com código e mensagem em português.
- O mapeamento do grupo IBSCBS segue a estrutura documentada em `docs/rules/synthetic-layouts.md`
  (NT 2025.002-RTC). A conferência campo a campo com a versão vigente da NT continua pendente e
  deve ser feita antes de importar XML real.
