# Operação: pilha completa, deploy, observabilidade e backup

Todos os dados da demo são sintéticos. Regras de EXEMPLO; não usar para apuração real.

## 1. Pilha completa com Docker (local ou VM)

`docker-compose.prod.yml` sobe tudo o que a SPEC §18.2 pede:

| Serviço | Imagem | Função |
|---|---|---|
| `web` | `infra/docker/web.Dockerfile` | Caddy: frontend estático, proxy de `/api`, HTTPS automático, cabeçalhos de segurança |
| `api` | `infra/docker/api.Dockerfile` | FastAPI (uvicorn, 2 workers), com WeasyPrint para os PDFs |
| `worker` | mesma imagem da API | arq: ingestão, simulação da carteira e relatórios |
| `migrate` | mesma imagem da API | `alembic upgrade head` antes de `api` e `worker` subirem |
| `db` | `postgres:16-alpine` | banco com o usuário `app_user` sem BYPASSRLS (`infra/postgres/init`) |
| `redis` | `redis:7-alpine` | fila |

Na máquina local (Docker Desktop):

```bash
cp .env.stack.example .env.stack      # troque os segredos
docker compose -f docker-compose.prod.yml --env-file .env.stack up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.stack exec api python scripts/seed_demo.py
# abra http://localhost:8088 e clique em "Entrar na demo"
```

O banco e o Redis não expõem portas para fora da rede do Docker. O site usa `HTTP_PORT` (8088 no
exemplo) para não colidir com outros projetos.

## 2. Deploy na VM (Oracle Cloud Always Free ou equivalente)

Preparação única na VM (Ubuntu 22.04+, 1 GB de RAM já basta para a demo):

1. Instalar Docker Engine com o plugin compose.
2. `git clone https://github.com/yaggobarreto/copiloto-tributario /opt/copiloto`
3. Criar `/opt/copiloto/.env.stack` a partir do exemplo, com:
   - `SITE_ADDRESS=demo.seudominio.com.br` (HTTPS automático pelo Caddy/Let's Encrypt);
   - `HTTP_PORT=80`, `HTTPS_PORT=443`, `CORS_ORIGINS=https://demo.seudominio.com.br`;
   - segredos novos (`APP_SECRET_KEY` com 48+ caracteres aleatórios, senhas do banco).
4. Apontar o DNS do domínio para o IP da VM e liberar as portas 80 e 443 no firewall da nuvem.
5. Se os pacotes do GHCR estiverem privados: `docker login ghcr.io` com um token só de leitura
   (`read:packages`). Alternativa: marcar os dois pacotes como públicos no GitHub.
6. `docker compose -f docker-compose.prod.yml --env-file .env.stack up -d` e depois o seed da demo.

Deploy contínuo (`.github/workflows/deploy.yml`): depois do CI verde na `main`, as imagens
`ghcr.io/yaggobarreto/copiloto-tributario-api` e `-web` são publicadas. Se os segredos abaixo
existirem no repositório (ambiente `production`), o workflow entra na VM por SSH, faz checkout do
commit, `pull` das imagens e `up -d` (as migrações rodam no serviço `migrate`):

| Segredo / variável | Conteúdo |
|---|---|
| `DEPLOY_HOST`, `DEPLOY_USER` | endereço e usuário SSH da VM |
| `DEPLOY_PATH` | pasta do repositório na VM (padrão `/opt/copiloto`) |
| `DEPLOY_SSH_KEY` | chave privada de um usuário só para deploy |
| `DEPLOY_KNOWN_HOSTS` | saída de `ssh-keyscan <host>` |
| `PUBLIC_URL` (variável) | URL pública, usada para conferir `/api/v1/health` depois do deploy |

Sem esses segredos o workflow publica as imagens e pula o deploy.

**Estado atual:** a pilha foi validada localmente (seção 5). A demo pública depende de uma VM e de
um domínio, que precisam ser criados na conta do responsável pelo projeto.

## 3. Observabilidade

- **Logs estruturados:** `LOG_JSON=true` na pilha; API e worker escrevem JSON em stdout com
  `request_id`, rota, status e duração. Sem CNPJ completo, XML ou tokens. Caddy registra acessos
  em JSON e oculta cabeçalhos de autenticação. `docker compose ... logs -f api worker`.
- **Healthcheck:** `GET /api/v1/health` confere o banco e devolve versões da API, do motor e das
  regras. O contêiner da API usa esse endpoint no `HEALTHCHECK`; o `web` só sobe com a API saudável.
- **Erros:** com `SENTRY_DSN` definido, API e worker enviam exceções ao Sentry (plano gratuito), sem
  dados pessoais (`send_default_pii` desligado) e sem tracing.
- **Disponibilidade:** criar no UptimeRobot (plano gratuito) um monitor HTTP(S) de
  `https://<domínio>/api/v1/health` a cada 5 minutos, com alerta por e-mail.

## 4. Backup e restauração

- `scripts/backup.sh`: `pg_dump` em formato custom (compactado) e `tar.gz` do storage local, em
  `./backups`, com retenção de 14 dias (`RETENTION_DAYS`). Com `STORAGE_BACKEND=s3`, o dump também
  vai para o bucket (prefixo `backups/`) com a mesma retenção. Agendar no cron da VM:
  `0 3 * * * cd /opt/copiloto && ./scripts/backup.sh >> backups/backup.log 2>&1`
- `scripts/restore.sh <dump>`: teste de restauração num banco temporário, com conferência da
  migração, das tabelas com RLS e das contagens; o banco temporário é apagado no fim.
- `scripts/restore.sh <dump> --production`: restauração real (pede confirmação, para `api` e
  `worker`, recria o banco, restaura e reinicia). Os arquivos do storage voltam com
  `docker compose ... exec -T api tar -C /data -xzf - < backups/copiloto-storage-<data>.tar.gz`.

## 5. Registro de testes

### Restauração de backup — 22/12/2026

Pilha `docker-compose.prod.yml` local com a demo completa.

```
$ ./scripts/backup.sh
backup do banco -> ./backups/copiloto-db-20261222T061735Z.dump        (2,7 MB)
backup do storage local -> ./backups/copiloto-storage-20261222T061735Z.tar.gz
$ ./scripts/restore.sh backups/copiloto-db-20261222T061735Z.dump
  migração:            0001
  tabelas com RLS:     12
  escritórios:         1
  empresas:            25
  notas fiscais:       8042
  simulações:          81
  relatórios:          7
teste de restauração concluído (banco temporário removido)
```

As contagens conferem com o banco de origem.

### Pilha completa e PDF — 22/12/2026

`apps/web/e2e/smoke.mjs` com `BASE_URL=http://localhost:8088` (Caddy + API + worker em Docker):
login na demo, simulação da carteira, upload, notas, simulação de regime e explicação, preço e
margem, inconsistências, geração e download do PDF, configurações e logout. Nenhum erro no console
do navegador com a CSP ativa. O PDF sai com o logo, a cor e o rodapé do escritório demo e com o
aviso legal na capa, em todas as páginas (rodapé) e na seção técnica.
