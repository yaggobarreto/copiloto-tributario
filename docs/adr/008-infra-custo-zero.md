# ADR-008: Infraestrutura de custo zero no MVP

- **Status:** aceito
- **Data:** 2026-12-22

## Contexto

O produto ainda não tem receita; é preciso validar antes de gastar.

## Decisão

Uma VM (Oracle Cloud Always Free ou equivalente) com Docker Compose: API, worker, PostgreSQL, Redis e Caddy. Frontend estático no Cloudflare Pages; arquivos no Cloudflare R2.

## Consequências

Custo próximo de zero. Sem alta disponibilidade. Migração para AWS gerenciada na fase de escala; a abstração `StorageBackend` e a configuração por variáveis de ambiente facilitam essa migração.
