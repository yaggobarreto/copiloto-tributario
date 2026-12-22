# ADR-015: Relatórios PDF e deploy

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

A SPEC §16 define o relatório PDF white-label e a §18 a infraestrutura de deploy. Algumas escolhas
de implementação mudam o que o usuário vê, a segurança ou o custo.

## Decisão

### Relatórios

1. **Base do relatório.** O relatório parte de uma simulação de regime (a indicada ou a mais
   recente da empresa) e inclui as até 3 simulações de preço mais recentes. Os IDs ficam em
   `report.simulation_ids`. Sem simulação de regime, a API responde 409.
2. **Produtos com maior receita.** A seção de preço mostra os 5 itens de maior receita com a
   alíquota de CBS/IBS do item calculada pelo tax-engine nas regras da data de projeção. Os números
   vêm do motor, nunca do texto da IA.
3. **Resumo executivo.** Usa o mesmo serviço da explicação (cache, verificador de números e texto
   padrão). Falha da IA nunca impede o relatório.
4. **Só imagens embutidas.** O conversor do WeasyPrint aceita apenas URLs `data:`. Logo por URL
   `https://` não aparece no PDF; isso evita que o HTML do relatório faça requisições a partir do
   servidor (SSRF). Para aparecer no PDF, o logo deve ser enviado como imagem embutida.
5. **Download.** `GET /reports/{id}` devolve uma URL assinada (HMAC, 5 minutos) e registra
   `report.download` na auditoria a cada link emitido; a listagem não traz links. Com storage S3, a
   URL é pré-assinada pelo próprio S3.
6. **Cor da marca.** A cor do escritório aparece em faixas e destaques; o texto sobre ela é preto ou
   branco conforme o contraste.

### Deploy

7. **Frontend servido pelo Caddy, não pelo Cloudflare Pages.** O mesmo contêiner entrega os
   arquivos estáticos e faz o proxy de `/api`. Mesma origem: sem CORS e sem cookies de terceiros,
   CSP simples (`connect-src 'self'`) e um serviço a menos para configurar. O build continua
   estático; migrar para o Cloudflare Pages depois só exige apontar `/api` para a VM.
8. **Uma imagem para API, worker e migração.** Comandos diferentes na mesma imagem; o serviço
   `migrate` roda `alembic upgrade head` antes de `api` e `worker` subirem.
9. **Deploy opcional.** O `deploy.yml` sempre publica as imagens no GHCR após o CI verde e só faz o
   deploy por SSH se os segredos `DEPLOY_*` existirem.
10. **Backup no mesmo bucket do storage** (prefixo `backups/`), com retenção de 14 dias, para não
    criar outro serviço pago.

## Consequências

- O PDF só é gerado onde as bibliotecas do WeasyPrint existem (imagem Docker e CI). No Windows sem
  Docker, a geração falha com mensagem clara e o teste automatizado usa um conversor substituto.
- A demo pública depende de uma VM e de um domínio criados na conta do responsável
  (docs/operations.md).
