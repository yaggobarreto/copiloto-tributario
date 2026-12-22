# ADR-004: O LLM não calcula imposto

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

Modelos de linguagem podem alucinar números. Aqui um erro custa dinheiro ao cliente.

## Decisão

Todo cálculo é feito pelo `tax-engine` determinístico. A IA apenas explica resultados, resume e chama ferramentas que usam o motor. Um verificador confere que todo número citado pela IA existe na saída da simulação.

## Consequências

Confiabilidade e auditabilidade. A IA é opcional: sem chave de API, o sistema usa texto padrão.
