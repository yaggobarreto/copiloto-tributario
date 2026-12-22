# ADR-013: Simulações e explicação por IA

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

A SPEC §12 e §13 definem os tipos de simulação e as regras da IA. Alguns detalhes de
implementação mudam o que o usuário vê e precisam ficar registrados.

## Decisão

### Simulações

1. **Projeção de regras.** A simulação de regime aceita `projection_date`: as notas do período
   escolhido são recalculadas com as regras vigentes nessa data. Assim dá para ver o efeito de
   2027 (alíquota cheia de CBS) sobre a operação real de 2026. Sem projeção, cada item usa a
   própria data de emissão.
2. **Entrada completa e compacta.** O `input` grava o perfil e todos os itens enviados ao motor
   em formato colunar (`columns` + `rows`), para reprodutibilidade (ADR-005). O PostgreSQL comprime
   o JSONB grande (TOAST).
3. **Regime do fornecedor.** Compras de fornecedor com CRT do Simples entram como
   `simples_padrao`; CRT de regime normal entra como `regular`. A opção híbrida do fornecedor não
   aparece no XML, então não é inferida.
4. **Carteira.** Roda no worker, uma transação por empresa; falha em uma empresa não derruba as
   outras (`status` `partial`). O ranking ordena por variação estimada e depois por carga efetiva.
5. **Conjunto de regras ativo** = `RULE_SET_VERSION`. Se a versão não está no banco, usa o seed
   empacotado do tax-engine. Publicar um conjunto não o ativa: a troca é feita na configuração.

### IA

6. **Modelo.** `AI_MODEL` padrão `claude-haiku-5-5`, o mais econômico, com `effort: low`
   (SPEC §13.2). Chamadas pelo SDK oficial `anthropic`, com timeout de 30 s e 2 retentativas.
7. **Fatos, não saída bruta.** O modelo recebe só os números já calculados, formatados em pt-BR
   (`R$ 1.234,56`, `8,80%`), e nada de CNPJ ou endereço. A chave de cache segue a SPEC:
   `sha256(tipo + json_canônico(output) + prompt_version + model)`.
8. **Verificador.** Todo número do texto precisa existir nos fatos; arredondar para 0, 1 ou 2
   casas decimais é aceito. Também há limite de palavras. Se a verificação falha, há uma nova
   tentativa e depois texto padrão.
9. **Texto padrão.** Sem `AI_API_KEY`, ou acima do limite mensal de tokens (por escritório e
   global), usa um template que só usa números dos fatos e é guardado em cache com
   `model = "template"`. Quando a IA falha, o template é devolvido sem ir para o cache, para que
   uma nova tentativa possa usar a IA.

## Consequências

- Uma segunda solicitação da mesma explicação nunca chama a API (critério da Etapa 5).
- Tokens gastos, inclusive em tentativas rejeitadas, contam no limite mensal (`ai_usage`).
