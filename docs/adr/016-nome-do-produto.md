# ADR-016: Nome do produto Immanu'AI

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

A SPEC chama o produto de "Copiloto Tributário". O responsável pelo projeto definiu a marca
Immanu'AI ("Seu aliado na nova era.", preto, amarelo e branco; docs/brand).

## Decisão

O nome do produto é **Immanu'AI** em tudo o que o usuário vê: telas, título do site, documentação
da API (OpenAPI), README e a seção técnica do relatório PDF. O relatório continua white-label: a
capa e as cores são do escritório.

Identificadores internos mantêm o nome de trabalho: repositório `copiloto-tributario`, pacotes
`copiloto-*`, banco `copiloto`, imagens `ghcr.io/.../copiloto-tributario-*` e usuários de demo
`@copiloto.dev`. Renomear esses nomes quebraria links, o deploy e os dados existentes sem ganho
visível.

## Consequências

- A SPEC continua usando o nome antigo; este ADR prevalece onde houver diferença.
- Se o repositório for renomeado no futuro, ajustar as imagens do GHCR e o `deploy.yml`.
