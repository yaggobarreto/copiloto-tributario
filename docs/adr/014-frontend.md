# ADR-014: Frontend web

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

A SPEC §6 e §14 pedem um frontend React + TypeScript com Vite e TanStack Query, telas em
português do Brasil e gráficos simples. Algumas escolhas de implementação não estão na SPEC.

## Decisão

1. **Cliente tipado gerado do contrato.** `scripts/export_openapi.py` grava
   `apps/web/openapi.json`; `openapi-typescript` gera `src/api/schema.d.ts` e `openapi-fetch` faz as
   chamadas. O CI regenera os dois arquivos e falha se mudaram sem commit, então API e frontend
   não se separam em silêncio. TypeScript fica em `~5.9` porque o `openapi-typescript` 7 ainda não
   funciona com TypeScript 7.
2. **Tokens no `sessionStorage`.** O token de acesso e o de renovação ficam no `sessionStorage`
   (somem ao fechar a aba). Um middleware renova o acesso uma vez quando recebe 401. Cookies
   `httpOnly` exigem CSRF e mesmo domínio para API e web; ficam para quando houver domínio próprio.
   O risco de XSS é mitigado por React (sem `dangerouslySetInnerHTML`) e CSP do proxy (Etapa 7).
3. **Erros.** O envelope de erro da API vira `ApiError` com `code` e `message` em português; a
   interface mostra a mensagem e nunca o corpo bruto.
4. **Gráfico de cenários.** Recharts, uma série, uma cor (preto da marca), rótulo de valor direto
   nas barras, tooltip e a tabela de comparação logo abaixo como visão acessível. Amarelo fica
   para ações e destaques, nunca como texto sobre branco.
5. **Resultados antigos durante nova simulação.** Enquanto uma simulação roda, o resultado
   anterior some da tela, para que ninguém gere explicação ou relatório sobre dados que estão
   sendo substituídos.
6. **Portas locais.** API em 8010 e Vite em 5173 (proxy `/api`), para não colidir com outros
   projetos que costumam ocupar 8000 e 8080. `VITE_API_PROXY` muda o destino.
7. **Teste de ponta a ponta.** `e2e/smoke.mjs` usa `playwright-core` com o Chrome instalado na
   máquina (sem baixar navegadores) e percorre o fluxo da demo. Falha se o console do navegador
   tiver erro ou aviso. Não roda no CI por depender do ambiente completo com dados da demo.

## Consequências

- Mudar um schema da API exige rodar `export_openapi.py` e `npm run gen:api`.
- O login dura enquanto a aba estiver aberta; isso é aceitável para o MVP.
