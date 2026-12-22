# Copiloto Tributário — Especificação Completa do Projeto

> **Documento-mestre para desenvolvimento assistido por IA.**
> Este arquivo descreve o produto, a arquitetura, as regras de negócio e o roteiro passo a passo.
> Ele foi escrito para ser lido por um agente de IA de programação (Claude Code, Copilot, Cursor etc.) e por desenvolvedores humanos.
> Coloque este arquivo na raiz do repositório (sugestão: `docs/SPEC.md`, com um resumo em `CLAUDE.md` ou `AGENTS.md`).

---

## 0. Instruções para o agente de IA (leia primeiro)

Você é o engenheiro responsável por implementar este projeto. Siga estas regras em todas as tarefas:

1. **Leia este documento inteiro antes de escrever código.** Quando uma tarefa citar uma seção (ex.: "§8"), releia essa seção.
2. **Trabalhe em etapas pequenas e verificáveis.** Siga o roteiro da §20, uma tarefa por vez. Ao concluir cada tarefa, rode os testes e confira os critérios de aceite.
3. **O LLM NUNCA calcula imposto.** Todo cálculo tributário é feito pelo motor determinístico (`packages/tax-engine`). A IA só explica resultados, classifica texto e chama ferramentas (tools) que usam o motor. Esta é a regra mais importante do projeto.
4. **Nenhuma alíquota ou regra tributária fica fixa no código.** Regras são dados versionados com vigência (§8). Valores numéricos neste documento são **exemplos** marcados como `EXEMPLO`; não os trate como lei.
5. **Use apenas dados sintéticos** no desenvolvimento, nos testes e na demo (§10). Nunca use notas fiscais reais de terceiros no repositório.
6. **Teste antes de expandir.** O motor de regras precisa de testes unitários e de testes "golden" (casos com resultado esperado conhecido) antes de qualquer tela que dependa dele.
7. **Isolamento entre clientes é inegociável.** Toda tabela de negócio tem `company_id` e é protegida por Row-Level Security (§7.3). Nunca desative o RLS para "facilitar".
8. **Pergunte antes de desviar.** Se uma decisão contrariar este documento, pare e explique o motivo antes de implementar. Registre decisões novas como ADR em `docs/adr/`.
9. **Código em inglês, domínio em português.** Nomes de variáveis, funções e tabelas em inglês. Termos do domínio fiscal brasileiro sem tradução direta ficam como estão: `cnpj`, `ncm`, `nbs`, `cfop`, `cst`, `c_class_trib`, `cbs`, `ibs`. Textos de interface e documentação para o usuário em português do Brasil.
10. **Custo mínimo.** Prefira soluções que rodem em uma única VM com Docker Compose. Não introduza serviços pagos sem aprovação.
11. **Segurança por padrão.** Segredos só em variáveis de ambiente. Nunca grave segredo, certificado ou token no repositório ou em log.
12. **Ao terminar cada etapa**, atualize o `CHANGELOG.md` e, se a arquitetura mudar, a seção correspondente deste documento.

---

## 1. Visão do produto

**Nome provisório:** Copiloto Tributário
**Codinome técnico:** `copiloto-tributario`

**Problema:** a reforma tributária do consumo (CBS e IBS) muda a forma de calcular, destacar e recolher tributos no Brasil. Em 2027 começa a cobrança efetiva da CBS e PIS/Cofins são extintos. Pequenas empresas e escritórios contábeis precisam entender o impacto em preço, margem, créditos e caixa, cliente a cliente, com base nas notas fiscais reais, e não em simulações genéricas.

**Solução:** uma plataforma SaaS que:
1. Importa as notas fiscais (XML) de cada empresa.
2. Valida as notas e aponta erros e riscos relacionados a CBS/IBS.
3. Simula o impacto da reforma: regime tributário, margem, preço de venda, créditos e caixa.
4. Gera relatórios prontos, com a marca do escritório contábil.
5. Explica os resultados em linguagem simples com IA.

**Diferencial:** simuladores genéricos e gratuitos já existem. O valor deste produto está em **processar os dados reais da carteira inteira de um escritório, em lote, e entregar o relatório pronto para o contador vender consultoria ao cliente.**

**Objetivo duplo:**
- **Portfólio:** projeto público, bem documentado e com demo online, demonstrando backend, dados, multi-tenancy, IA aplicada e arquitetura.
- **Produto:** base para um SaaS vendido a escritórios contábeis, com acesso para os empresários clientes deles.

---

## 2. Contexto de negócio

### 2.1 Personas

| Persona | Quem é | O que quer |
|---|---|---|
| **Contador (admin do escritório)** | Dono ou sócio de escritório contábil com 30 a 300 empresas clientes | Saber quais clientes estão em risco, decidir regime, gerar relatórios e vender consultoria de reforma tributária |
| **Analista contábil** | Funcionário do escritório | Importar notas, revisar inconsistências, gerar relatórios |
| **Empresário** | Dono de pequena empresa cliente do escritório | Entender, sem "tributês", quanto vai pagar, quanto cobrar e se a margem será afetada |
| **Administrador da plataforma** | Você (dono do SaaS) | Gerenciar regras tributárias, escritórios, planos e monitoramento |

### 2.2 Modelo de distribuição (B2B2C)

- O **escritório contábil** é o cliente pagante principal (cobrança por faixa de CNPJs).
- O escritório **convida** seus clientes empresários, que acessam uma versão simplificada com a marca do escritório (white-label).
- Empresários sem contador parceiro podem assinar diretamente (fase futura).
- O produto **fortalece o contador**, nunca o substitui. Decisões importantes geram tarefa para o contador validar.

### 2.3 Fatos de negócio relevantes (validar sempre com a legislação vigente)

- 2026: fase de testes, com destaque de CBS/IBS nas notas.
- 2027: início da cobrança efetiva da CBS e extinção de PIS/Cofins; início do Imposto Seletivo.
- Transição completa até 2033.
- Empresas do Simples Nacional poderão escolher entre recolher CBS/IBS dentro do Simples ou pelo regime regular ("Simples híbrido"), o que afeta o crédito que geram para clientes empresas.
- Split payment: recolhimento do tributo no momento do pagamento (implementação gradual).
- A Receita Federal disponibiliza uma calculadora oficial de CBS/IBS. **Use-a como referência para validar o motor** (§19.3).

> ⚠️ A legislação e a regulamentação estão em evolução. O sistema deve ser construído para absorver mudanças por meio de novas versões de regras, sem alterar código.

---

## 3. Escopo

### 3.1 MVP (fase 1 — portfólio e primeiros pilotos)

- [ ] Autenticação e multi-tenancy (escritório → empresas → usuários)
- [ ] Gerador de notas fiscais sintéticas (XML NF-e e NFS-e simplificada)
- [ ] Importação de XML (upload individual e ZIP)
- [ ] Validação de notas com regras de inconsistência
- [ ] Motor de regras tributárias versionado
- [ ] Simulação de regime (Simples padrão × Simples híbrido × regime regular)
- [ ] Simulação de margem e preço de venda
- [ ] Painel do contador (carteira com semáforo de risco)
- [ ] Relatório PDF white-label por empresa
- [ ] Explicação dos resultados com IA (com cache e limite de custo)
- [ ] Demo online com login de teste e dados sintéticos

### 3.2 Fase 2 (após primeiro cliente pagante)

- App do empresário (PWA)
- Captura automática de notas via Distribuição DF-e (certificado A1)
- Análise de créditos e score de fornecedores
- Alertas e agenda de obrigações
- Planos, cobrança e assinatura

### 3.3 Fase 3

- Agente no WhatsApp (Meta Cloud API)
- Leitura de contratos com IA (cláusulas de reajuste tributário)
- Impacto do split payment no fluxo de caixa
- RAG sobre legislação (pgvector)

### 3.4 Fora de escopo

- Emissão de notas fiscais
- Apuração oficial e entrega de obrigações acessórias
- Substituir o sistema contábil do escritório

---

## 4. Princípios de arquitetura (decisões registradas)

Cada princípio abaixo deve virar um ADR em `docs/adr/` (formato: contexto, decisão, consequências).

| # | Decisão | Motivo |
|---|---|---|
| ADR-001 | **Monolito modular** em FastAPI, com módulos por domínio e interfaces explícitas | Time pequeno; microsserviços só aumentariam custo e complexidade. Um módulo pode ser extraído depois. |
| ADR-002 | **Multi-tenancy hierárquico com RLS no PostgreSQL** | Isolamento garantido no banco, mesmo com bug na API. Requisito de LGPD. |
| ADR-003 | **Regras tributárias como dados versionados com vigência** | A legislação muda com frequência; mudanças viram dados, não deploy. Permite reproduzir qualquer cálculo. |
| ADR-004 | **LLM não calcula imposto** | Evita alucinação onde o erro custa dinheiro. A IA explica e chama ferramentas determinísticas. |
| ADR-005 | **Toda simulação grava entrada, saída e versão das regras** | Reprodutibilidade, auditoria e proteção jurídica. |
| ADR-006 | **Idempotência da ingestão pela chave de acesso da nota** | Reenvio de arquivos não duplica dados. |
| ADR-007 | **Motor de regras como biblioteca independente e open source** | Testável isoladamente, reutilizável e vitrine de portfólio. O SaaS consome a biblioteca. |
| ADR-008 | **Infraestrutura de custo zero no MVP** (uma VM com Docker Compose) | Validar o produto antes de gastar. Migração para AWS gerenciada na fase de escala. |
| ADR-009 | **Dados sintéticos em desenvolvimento e demo** | Evita tratamento de dados reais sem base legal e permite repositório público. |

---

## 5. Stack tecnológica

| Camada | Tecnologia | Observações |
|---|---|---|
| Linguagem backend | Python 3.12+ | Tipagem estrita (`mypy --strict` no motor) |
| API | FastAPI | Monolito modular |
| ORM e migrações | SQLAlchemy 2.x + Alembic | |
| Validação | Pydantic v2 | Schemas de entrada e saída |
| Banco | PostgreSQL 16 | RLS habilitado; pgvector apenas na fase 3 |
| Fila | Redis + `arq` | Leve; trocar por SQS apenas se necessário |
| Parsing XML | `lxml` | Com proteção contra XXE (`resolve_entities=False`, `no_network=True`) |
| PDF | WeasyPrint (HTML → PDF) | Templates Jinja2 por escritório |
| IA | Claude API (modelo econômico para explicações) | Tool use; cache de respostas; limite mensal de gasto |
| Frontend | React + Vite + TypeScript + TanStack Query | UI com shadcn/ui ou Mantine |
| Autenticação | JWT (access curto + refresh), senhas com Argon2 | Alternativa: biblioteca pronta (ex.: FastAPI Users) |
| Armazenamento de arquivos | Cloudflare R2 (compatível com S3) via `boto3` | Abstração `StorageBackend` para trocar por S3 ou disco local |
| Proxy e HTTPS | Caddy | Certificado automático |
| Infra MVP | Oracle Cloud Always Free (VM ARM) ou similar | Docker Compose |
| CI/CD | GitHub Actions | Lint, testes, build e deploy |
| Observabilidade | Sentry (erros), logs estruturados JSON (`structlog`), UptimeRobot | |
| Qualidade | `ruff`, `mypy`, `pytest`, `pytest-cov`, `hypothesis` (testes de propriedade no motor) | |
| Frontend qualidade | ESLint, Prettier, Vitest, Playwright (E2E básico) | |

---

## 6. Estrutura do repositório

Monorepo:

```
copiloto-tributario/
├── CLAUDE.md                  # Resumo curto para agentes de IA (aponta para docs/SPEC.md)
├── README.md                  # Vitrine do projeto (portfólio)
├── CHANGELOG.md
├── docker-compose.yml         # Desenvolvimento local
├── docker-compose.prod.yml    # Produção (VM)
├── Caddyfile
├── .env.example
├── .github/workflows/
│   ├── ci.yml
│   └── deploy.yml
├── docs/
│   ├── SPEC.md                # Este documento
│   ├── adr/                   # Registros de decisão
│   ├── architecture.md        # Diagrama e explicação
│   └── rules/                 # Documentação das regras tributárias e fontes
├── packages/
│   └── tax-engine/            # Biblioteca open source do motor de regras
│       ├── pyproject.toml
│       ├── src/tax_engine/
│       │   ├── __init__.py
│       │   ├── models.py      # Tipos de domínio (Pydantic/dataclasses)
│       │   ├── rules/
│       │   │   ├── schema.py      # Estrutura de uma regra
│       │   │   ├── repository.py  # Interface de carregamento de regras
│       │   │   ├── resolver.py    # Seleção de regra por vigência e critérios
│       │   │   └── seeds/         # Regras de exemplo em YAML/JSON
│       │   ├── calculators/
│       │   │   ├── cbs_ibs.py
│       │   │   ├── regime.py      # Comparação de regimes
│       │   │   ├── pricing.py     # Preço e margem
│       │   │   └── credits.py     # Créditos (fase 2)
│       │   ├── money.py           # Decimal e arredondamento
│       │   └── errors.py
│       └── tests/
│           ├── unit/
│           ├── golden/            # Casos com resultado esperado
│           └── property/          # Testes com hypothesis
├── tools/
│   └── synthetic-data/        # Gerador de empresas e notas sintéticas
│       ├── generator.py
│       ├── profiles/          # Perfis setoriais (padaria, oficina, clínica...)
│       └── templates/         # Modelos de XML
├── apps/
│   ├── api/
│   │   ├── pyproject.toml
│   │   ├── alembic/
│   │   └── src/app/
│   │       ├── main.py
│   │       ├── config.py
│   │       ├── db/            # Sessão, RLS, base
│   │       ├── core/          # Auth, segurança, tenancy, logging
│   │       ├── modules/
│   │       │   ├── tenancy/       # Escritórios, empresas, usuários, vínculos
│   │       │   ├── ingestion/     # Upload, parsing, validação de XML
│   │       │   ├── validation/    # Regras de inconsistência
│   │       │   ├── simulation/    # Orquestra o tax-engine
│   │       │   ├── reports/       # Geração de PDF
│   │       │   ├── ai/            # Explicações, tools, cache
│   │       │   ├── rules_admin/   # CRUD de regras (admin da plataforma)
│   │       │   └── audit/
│   │       ├── workers/       # Tarefas arq
│   │       └── storage/       # Abstração R2/S3/local
│   │   └── tests/
│   └── web/
│       ├── package.json
│       └── src/
│           ├── pages/
│           ├── components/
│           ├── features/      # Por domínio: companies, documents, simulations, reports
│           ├── api/           # Cliente gerado do OpenAPI
│           └── lib/
└── scripts/
    ├── seed_demo.py           # Popula a demo com dados sintéticos
    └── backup.sh              # pg_dump para R2
```

**Regra de dependência:** `apps/api` depende de `packages/tax-engine`. O `tax-engine` **não** depende de nada do `apps/` nem de banco de dados. Ele recebe dados e regras e devolve resultados.

---

## 7. Modelo de dados

### 7.1 Entidades principais

```
accounting_firm (escritório)
  └── company (empresa cliente, por CNPJ)
        ├── fiscal_document (nota fiscal)
        │     └── fiscal_document_item (itens da nota)
        ├── validation_issue (inconsistências encontradas)
        ├── simulation (simulações executadas)
        └── report (relatórios gerados)

app_user
  └── membership (vínculo usuário ↔ escritório ou empresa, com papel)

tax_rule (regras tributárias versionadas, globais)
tax_rule_set (conjunto de regras publicado, com versão)
ai_explanation (cache de explicações geradas)
audit_log
```

### 7.2 Esquema (referência — implementar via Alembic)

```sql
-- Escritório contábil
CREATE TABLE accounting_firm (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            TEXT NOT NULL,
    cnpj            CHAR(14) UNIQUE,
    branding        JSONB NOT NULL DEFAULT '{}',   -- logo_url, primary_color, report_footer
    plan            TEXT NOT NULL DEFAULT 'demo',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Empresa cliente
CREATE TABLE company (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    firm_id             UUID NOT NULL REFERENCES accounting_firm(id),
    cnpj                CHAR(14) NOT NULL,
    legal_name          TEXT NOT NULL,
    trade_name          TEXT,
    state               CHAR(2) NOT NULL,           -- UF
    city_ibge_code      CHAR(7),
    tax_regime          TEXT NOT NULL,              -- 'simples', 'presumido', 'real'
    cbs_ibs_option      TEXT,                       -- 'simples_padrao', 'simples_hibrido', 'regular'
    main_activity_cnae  CHAR(7),
    sector_profile      TEXT,                       -- 'comercio', 'servicos', 'industria'
    is_synthetic        BOOLEAN NOT NULL DEFAULT false,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (firm_id, cnpj)
);

-- Usuário
CREATE TABLE app_user (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           CITEXT UNIQUE NOT NULL,
    password_hash   TEXT NOT NULL,
    full_name       TEXT NOT NULL,
    phone_e164      TEXT,
    is_platform_admin BOOLEAN NOT NULL DEFAULT false,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Vínculo e papel
CREATE TABLE membership (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES app_user(id),
    firm_id     UUID REFERENCES accounting_firm(id),
    company_id  UUID REFERENCES company(id),
    role        TEXT NOT NULL,   -- 'firm_admin', 'firm_analyst', 'business_owner'
    CHECK (firm_id IS NOT NULL OR company_id IS NOT NULL)
);

-- Nota fiscal
CREATE TABLE fiscal_document (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id      UUID NOT NULL REFERENCES company(id),
    access_key      CHAR(44) NOT NULL,           -- chave de acesso
    doc_type        TEXT NOT NULL,               -- 'nfe', 'nfse', 'cte', 'nfce'
    direction       TEXT NOT NULL,               -- 'inbound' (entrada) | 'outbound' (saída)
    issue_date      DATE NOT NULL,
    issuer_cnpj     CHAR(14) NOT NULL,
    issuer_regime   TEXT,                        -- regime do emitente (CRT)
    recipient_cnpj  CHAR(14),
    total_amount    NUMERIC(15,2) NOT NULL,
    cbs_amount      NUMERIC(15,2),
    ibs_state_amount NUMERIC(15,2),
    ibs_city_amount NUMERIC(15,2),
    raw_storage_key TEXT NOT NULL,               -- caminho do XML no storage
    parse_version   TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (company_id, access_key)
);

-- Itens da nota
CREATE TABLE fiscal_document_item (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id     UUID NOT NULL REFERENCES fiscal_document(id) ON DELETE CASCADE,
    company_id      UUID NOT NULL REFERENCES company(id),   -- redundante para RLS
    item_number     INT NOT NULL,
    description     TEXT NOT NULL,
    ncm             CHAR(8),
    nbs             TEXT,
    cfop            CHAR(4),
    c_class_trib    TEXT,
    cst_ibs_cbs     TEXT,
    quantity        NUMERIC(15,4) NOT NULL,
    unit_price      NUMERIC(15,6) NOT NULL,
    gross_amount    NUMERIC(15,2) NOT NULL,
    discount_amount NUMERIC(15,2) NOT NULL DEFAULT 0,
    cbs_base        NUMERIC(15,2),
    cbs_rate        NUMERIC(7,4),
    cbs_amount      NUMERIC(15,2),
    ibs_base        NUMERIC(15,2),
    ibs_state_rate  NUMERIC(7,4),
    ibs_city_rate   NUMERIC(7,4),
    ibs_amount      NUMERIC(15,2)
);

-- Inconsistências
CREATE TABLE validation_issue (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id      UUID NOT NULL REFERENCES company(id),
    document_id     UUID REFERENCES fiscal_document(id) ON DELETE CASCADE,
    item_id         UUID REFERENCES fiscal_document_item(id) ON DELETE CASCADE,
    code            TEXT NOT NULL,          -- ex.: 'VAL-003'
    severity        TEXT NOT NULL,          -- 'info', 'warning', 'error'
    message         TEXT NOT NULL,
    details         JSONB NOT NULL DEFAULT '{}',
    status          TEXT NOT NULL DEFAULT 'open',  -- 'open', 'acknowledged', 'resolved'
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Regras tributárias versionadas (globais, sem RLS por empresa)
CREATE TABLE tax_rule_set (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    version         TEXT UNIQUE NOT NULL,     -- ex.: '2027.01.0'
    description     TEXT NOT NULL,
    status          TEXT NOT NULL,            -- 'draft', 'published', 'retired'
    published_at    TIMESTAMPTZ,
    source_notes    TEXT                      -- referência à legislação usada
);

CREATE TABLE tax_rule (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_set_id     UUID NOT NULL REFERENCES tax_rule_set(id),
    code            TEXT NOT NULL,            -- ex.: 'CBS_STANDARD_RATE'
    kind            TEXT NOT NULL,            -- 'rate', 'reduction', 'exemption', 'credit_policy', 'regime_param'
    valid_from      DATE NOT NULL,
    valid_to        DATE,                     -- NULL = sem fim
    priority        INT NOT NULL DEFAULT 100, -- maior prevalece em empate
    criteria        JSONB NOT NULL DEFAULT '{}',  -- ncm_prefix, nbs, c_class_trib, regime, uf...
    parameters      JSONB NOT NULL,           -- valores da regra
    UNIQUE (rule_set_id, code, valid_from, criteria)
);

-- Simulação
CREATE TABLE simulation (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id      UUID NOT NULL REFERENCES company(id),
    kind            TEXT NOT NULL,            -- 'regime', 'pricing', 'portfolio'
    input           JSONB NOT NULL,
    output          JSONB NOT NULL,
    rule_set_version TEXT NOT NULL,
    engine_version  TEXT NOT NULL,
    created_by      UUID REFERENCES app_user(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Relatório
CREATE TABLE report (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id      UUID NOT NULL REFERENCES company(id),
    simulation_ids  UUID[] NOT NULL,
    storage_key     TEXT NOT NULL,
    status          TEXT NOT NULL,            -- 'pending', 'ready', 'failed'
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Cache de explicações de IA
CREATE TABLE ai_explanation (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id      UUID NOT NULL REFERENCES company(id),
    cache_key       TEXT NOT NULL,            -- hash(tipo + output da simulação + versão do prompt)
    model           TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    content         TEXT NOT NULL,
    input_tokens    INT,
    output_tokens   INT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (company_id, cache_key)
);

-- Auditoria
CREATE TABLE audit_log (
    id              BIGSERIAL PRIMARY KEY,
    actor_user_id   UUID,
    firm_id         UUID,
    company_id      UUID,
    action          TEXT NOT NULL,            -- 'document.upload', 'simulation.run', 'report.download'...
    target_type     TEXT,
    target_id       TEXT,
    metadata        JSONB NOT NULL DEFAULT '{}',
    ip_address      INET,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Índices mínimos: `fiscal_document(company_id, issue_date)`, `fiscal_document_item(document_id)`, `fiscal_document_item(company_id, ncm)`, `validation_issue(company_id, status)`, `simulation(company_id, created_at DESC)`, `tax_rule(rule_set_id, code, valid_from)`.

### 7.3 Row-Level Security

A API define, a cada requisição, variáveis de sessão do PostgreSQL com o contexto do usuário:

```sql
SET LOCAL app.user_id = '<uuid>';
SET LOCAL app.firm_ids = '<uuid1>,<uuid2>';
SET LOCAL app.company_ids = '<uuid1>,<uuid2>';   -- empresas acessíveis
```

Política padrão para toda tabela com `company_id`:

```sql
ALTER TABLE fiscal_document ENABLE ROW LEVEL SECURITY;
ALTER TABLE fiscal_document FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON fiscal_document
    USING (company_id = ANY (string_to_array(current_setting('app.company_ids', true), ',')::uuid[]))
    WITH CHECK (company_id = ANY (string_to_array(current_setting('app.company_ids', true), ',')::uuid[]));
```

Requisitos:
- A aplicação conecta com um usuário de banco **sem** `BYPASSRLS` e que **não** é dono das tabelas.
- Migrações rodam com outro usuário (dono).
- O cálculo de `company_ids` acessíveis vem de `membership`:
  - `firm_admin` / `firm_analyst`: todas as empresas do escritório.
  - `business_owner`: apenas as empresas vinculadas.
- **Teste obrigatório:** um usuário da empresa A não consegue ler, listar, alterar nem apagar dados da empresa B, nem por chamada direta à API nem por consulta SQL com a sessão do app.

---

## 8. Motor de regras tributárias (`packages/tax-engine`)

### 8.1 Objetivo

Biblioteca Python pura, determinística e sem I/O, que recebe dados de operações e um conjunto de regras e devolve resultados calculados com rastreabilidade.

### 8.2 Requisitos

- Usar `decimal.Decimal` em todos os valores monetários e alíquotas. **Proibido `float`.**
- Arredondamento centralizado em `money.py` (padrão: `ROUND_HALF_EVEN` ou o definido por regra; parametrizável).
- Funções puras: mesma entrada + mesmas regras = mesma saída.
- Cada resultado inclui um **trace**: quais regras foram aplicadas, com código, versão e parâmetros.
- Tipagem estrita (`mypy --strict`).
- Cobertura de testes acima de 90%.

### 8.3 Estrutura de uma regra

```python
class TaxRule(BaseModel):
    code: str  # 'CBS_STANDARD_RATE'
    kind: Literal["rate", "reduction", "exemption", "credit_policy", "regime_param"]
    valid_from: date
    valid_to: date | None
    priority: int = 100
    criteria: RuleCriteria  # filtros de aplicação
    parameters: dict[str, Decimal | str | bool]


class RuleCriteria(BaseModel):
    ncm_prefixes: list[str] | None = None
    nbs_codes: list[str] | None = None
    c_class_trib: list[str] | None = None
    regimes: list[str] | None = None
    states: list[str] | None = None
    sector_profiles: list[str] | None = None
```

Exemplo de seed (`rules/seeds/example_2027.yaml`) — **valores ilustrativos, substituir pelos oficiais**:

```yaml
rule_set:
  version: "2027.01.0-example"
  description: "Conjunto de EXEMPLO para desenvolvimento. NÃO usar em produção."
  source_notes: "Valores fictícios. Substituir conforme LC 214/2025 e regulamentação vigente."
rules:
  - code: CBS_STANDARD_RATE
    kind: rate
    valid_from: 2027-01-01
    criteria: {}
    parameters: { rate: "0.0880" }        # EXEMPLO
  - code: IBS_STATE_RATE
    kind: rate
    valid_from: 2027-01-01
    criteria: {}
    parameters: { rate: "0.0010" }        # EXEMPLO
  - code: IBS_CITY_RATE
    kind: rate
    valid_from: 2027-01-01
    criteria: {}
    parameters: { rate: "0.0000" }        # EXEMPLO
  - code: REDUCED_RATE_60
    kind: reduction
    valid_from: 2027-01-01
    criteria: { c_class_trib: ["EXEMPLO_200"] }
    parameters: { reduction_pct: "0.60" }  # EXEMPLO
```

### 8.4 Resolução de regras (`resolver.py`)

Dada uma operação (item) e uma data de referência:
1. Filtrar regras do conjunto publicado em que `valid_from <= data` e (`valid_to` é nulo ou `data <= valid_to`).
2. Filtrar pelos critérios (todos os critérios presentes devem casar).
3. Ordenar por especificidade (quantidade de critérios preenchidos, maior primeiro), depois por `priority`, depois por `valid_from` mais recente.
4. Retornar a primeira regra de cada `code`/`kind` necessário.
5. Se uma regra obrigatória não for encontrada, lançar `MissingRuleError` com contexto (nunca assumir valor padrão silenciosamente).

### 8.5 Interface pública

```python
from tax_engine import Engine, RuleSet

engine = Engine(rule_set=RuleSet.from_yaml("example_2027.yaml"))

# 1. Cálculo de CBS/IBS por item
result = engine.calculate_item(item: OperationItem, reference_date: date) -> ItemTaxResult

# 2. Comparação de regimes para uma empresa em um período
result = engine.compare_regimes(profile: CompanyProfile, period: Period,
                                sales: list[OperationItem], purchases: list[OperationItem]) -> RegimeComparison

# 3. Preço e margem
result = engine.price_for_target_margin(input: PricingInput) -> PricingResult
result = engine.margin_at_price(input: PricingInput) -> PricingResult
```

Todos os resultados herdam de:

```python
class EngineResult(BaseModel):
    engine_version: str
    rule_set_version: str
    trace: list[AppliedRule]  # regras aplicadas com parâmetros
    warnings: list[str]
```

### 8.6 Cálculos (lógica de referência)

> ⚠️ As fórmulas abaixo são a **estrutura** do cálculo. Detalhes como composição da base de cálculo e arredondamento devem ser parametrizados por regra e validados contra a calculadora oficial (§19.3).

**Cálculo por item:**
```
base = valor_bruto - descontos                (+/- ajustes definidos por regra)
aliquota_efetiva_cbs = aliquota_cbs × (1 - percentual_reducao)
cbs = arredondar(base × aliquota_efetiva_cbs)
ibs = arredondar(base × (aliquota_ibs_uf + aliquota_ibs_municipio) × (1 - percentual_reducao))
```

**Comparação de regimes:** para cada cenário (`simples_padrao`, `simples_hibrido`, `regular`):
- Tributos devidos sobre as vendas do período.
- Créditos aproveitáveis sobre as compras (no regular e no híbrido, conforme regras de crédito).
- Carga líquida = débitos − créditos (+ parcela do Simples, quando aplicável).
- **Impacto no cliente B2B:** crédito que cada cenário transfere aos clientes da empresa (indicador de competitividade).
- Saída: tabela comparativa, cenário de menor carga, cenário de maior competitividade e explicação estruturada dos fatores.

**Preço e margem:**
```
Entradas: custo_unitario, despesas_variaveis_pct, margem_desejada_pct,
          aliquota_efetiva_total, creditos_unitarios
custo_liquido = custo_unitario - creditos_unitarios
preco_sem_tributo = custo_liquido / (1 - despesas_variaveis_pct - margem_desejada_pct)
preco_final = preco_sem_tributo × (1 + aliquota_efetiva_total)    # tributo calculado "por fora"
```
O modo de cálculo (`por_fora` ou `por_dentro`) é um parâmetro de regra (`pricing_tax_mode`), não uma constante no código.

### 8.7 Versionamento

- `engine_version`: versão semântica da biblioteca (`pyproject.toml`).
- `rule_set_version`: versão do conjunto de regras.
- Nunca editar um `rule_set` publicado. Corrigir = publicar nova versão.

---

## 9. Ingestão de notas fiscais (`modules/ingestion`)

### 9.1 Fluxo

1. Usuário envia XML ou ZIP (até 50 MB, até 5.000 arquivos por ZIP no MVP).
2. API valida tipo e tamanho, grava o arquivo bruto no storage (`raw/{company_id}/{yyyy}/{mm}/{uuid}.xml`) e cria uma tarefa na fila.
3. Worker:
   1. Faz o parse com `lxml` seguro (sem entidades externas, sem rede).
   2. Identifica o tipo de documento e a versão do layout.
   3. Extrai e valida a chave de acesso (44 dígitos, dígito verificador módulo 11).
   4. Verifica idempotência: se `(company_id, access_key)` já existe, marca como duplicada e não reinsere.
   5. Determina a direção (`outbound` se emitente = CNPJ da empresa; `inbound` se destinatário = CNPJ da empresa; caso contrário, rejeita com erro claro).
   6. Persiste documento e itens em uma transação.
   7. Dispara a validação (§11).
4. API expõe o status do lote (`pending`, `processing`, `done`, `partial`, `failed`) com contagem de sucessos, duplicadas e erros.

### 9.2 Mapeamento de campos

- Todo o mapeamento de tags XML → modelo interno fica **em um único módulo** (`ingestion/mappings/nfe.py`), versionado por layout.
- Os nomes exatos das tags do grupo IBS/CBS devem seguir a **Nota Técnica oficial da Reforma Tributária do Consumo vigente** do Portal da NF-e. Consulte a documentação oficial antes de implementar e registre a versão da NT usada em `docs/rules/`.
- Campos ausentes viram `None` e geram inconsistência, nunca erro fatal (exceto chave de acesso e CNPJs).

### 9.3 Segurança do parsing

- `lxml.etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)`.
- Validar tamanho descompactado do ZIP (proteção contra zip bomb) e nomes de arquivo (proteção contra path traversal).
- Nunca executar nem renderizar conteúdo do XML.

---

## 10. Gerador de dados sintéticos (`tools/synthetic-data`)

### 10.1 Objetivo

Criar empresas fictícias e notas fiscais realistas para desenvolvimento, testes e demo, sem nenhum dado real.

### 10.2 Requisitos

- CNPJs válidos matematicamente (dígitos verificadores corretos), gerados aleatoriamente, com marcação `is_synthetic = true`.
- Chaves de acesso válidas (44 dígitos com dígito verificador).
- Perfis setoriais configuráveis em YAML (`profiles/`):
  - `padaria` (comércio de alimentos, Simples)
  - `oficina_mecanica` (serviços + peças, Simples)
  - `clinica_odontologica` (serviços, Presumido)
  - `distribuidora` (comércio atacadista, Real)
  - `software_house` (serviços digitais, Simples)
- Cada perfil define: faixa de faturamento mensal, mix de produtos/serviços (NCM/NBS de exemplo), fornecedores típicos (com regimes variados), sazonalidade e taxa de erros intencionais.
- **Erros intencionais configuráveis** (para testar a validação): CBS ausente, alíquota divergente, NCM inválido, valores inconsistentes, data fora do período.
- Determinístico com `--seed` (mesma semente = mesmos dados).
- CLI:
  ```bash
  python -m synthetic_data generate --profile padaria --months 6 --seed 42 --out ./data/padaria
  python -m synthetic_data generate-portfolio --companies 25 --seed 7 --out ./data/demo
  ```
- Seed da demo: `scripts/seed_demo.py` cria um escritório demo com 25 empresas e 6 meses de notas.

---

## 11. Validação de notas (`modules/validation`)

Regras determinísticas, cada uma com código, severidade e mensagem em português. Implementar como classes registradas em um catálogo, para facilitar inclusão de novas regras.

| Código | Severidade | Regra |
|---|---|---|
| VAL-001 | error | Chave de acesso inválida (formato ou dígito verificador) |
| VAL-002 | error | CNPJ do emitente ou destinatário inválido |
| VAL-003 | warning | Grupo CBS/IBS ausente em nota emitida a partir da data de obrigatoriedade configurada |
| VAL-004 | warning | Alíquota de CBS destacada diverge da alíquota esperada pelo motor para a data e classificação |
| VAL-005 | warning | Valor de CBS/IBS destacado diverge do recalculado (tolerância configurável, ex.: R$ 0,02) |
| VAL-006 | warning | NCM ausente ou com formato inválido |
| VAL-007 | info | `c_class_trib` ausente |
| VAL-008 | warning | Soma dos itens diverge do total da nota |
| VAL-009 | info | Fornecedor do Simples: crédito potencialmente menor (sinalização para análise de fornecedores) |
| VAL-010 | warning | Nota com data futura ou fora do período analisado |

**Semáforo de risco por empresa** (painel do contador):
- 🔴 Vermelho: há issues `error` abertas ou a variação de carga estimada é superior a X% (configurável).
- 🟡 Amarelo: há issues `warning` abertas ou decisão de regime pendente.
- 🟢 Verde: sem pendências relevantes.

---

## 12. Simulações (`modules/simulation`)

O módulo orquestra: carrega dados do banco → monta os objetos do `tax-engine` → chama o motor → grava `simulation` com entrada, saída e versões → retorna.

Tipos no MVP:

1. **`regime`** — compara cenários de regime para uma empresa em um período (§8.6).
2. **`pricing`** — preço para margem desejada ou margem a um preço, por produto/serviço.
3. **`portfolio`** — roda `regime` para todas as empresas do escritório em background e produz um ranking de impacto.

Regras:
- Simulações de carteira rodam no worker, com progresso consultável.
- Resultado sempre inclui `rule_set_version`, `engine_version` e `trace`.
- Toda simulação gera registro em `audit_log`.

---

## 13. Inteligência artificial (`modules/ai`)

### 13.1 Papel da IA

| Pode | Não pode |
|---|---|
| Explicar resultados de simulação em linguagem simples | Calcular tributos ou alterar números |
| Resumir inconsistências encontradas | Inventar regras, alíquotas ou prazos |
| Sugerir perguntas para o empresário levar ao contador | Dar parecer jurídico ou decisão final |
| Chamar ferramentas (tools) que usam o motor | Acessar dados de outra empresa |

### 13.2 Explicação de relatório (MVP)

- Entrada: `output` estruturado da simulação + perfil da empresa (sem dados pessoais desnecessários).
- Saída: texto em português, até 250 palavras, com seções "O que muda", "Por que muda", "O que avaliar com seu contador".
- Modelo: o mais econômico disponível que atenda à qualidade (configurável em `AI_MODEL`).
- **Cache:** `cache_key = sha256(tipo + json_canonico(output) + prompt_version + model)`. Se existir, reutilizar.
- **Limite de custo:** contador de tokens mensal por escritório e global; ao atingir o limite, retornar mensagem padrão sem chamar a API.
- **Validação da saída:** todo número citado no texto deve existir no `output` de entrada. Implementar um verificador que extrai números do texto e confere; se falhar, regenerar uma vez ou usar um template sem IA.

### 13.3 Prompt de sistema (base)

```
Você é um assistente que explica resultados de simulações tributárias para empresários brasileiros.
Regras:
- Use APENAS os números fornecidos no JSON de entrada. Nunca calcule, estime ou invente valores.
- Escreva em português do Brasil, de forma simples, sem jargão. Quando usar um termo técnico (CBS, IBS, crédito), explique-o em uma frase.
- Não dê recomendações definitivas. Indique o que deve ser avaliado com o contador.
- Se faltar informação no JSON, diga que a informação não está disponível.
- Estrutura: "O que muda", "Por que muda", "O que avaliar com seu contador".
- Máximo de 250 palavras.
```

Versionar prompts em `modules/ai/prompts/` com `prompt_version`.

### 13.4 Tools (fase 3, agente conversacional)

Definir desde já as interfaces, para o agente futuro:
- `get_company_summary(company_id)`
- `run_pricing_simulation(company_id, product_ref, cost, target_margin)`
- `list_open_issues(company_id, severity?)`
- `explain_rule(rule_code)`
- `create_task_for_accountant(company_id, question)`

Todas respeitam o RLS do usuário que está conversando.

---

## 14. API (principais endpoints)

Base: `/api/v1`. Documentação OpenAPI automática do FastAPI. Gerar o cliente TypeScript do frontend a partir do OpenAPI.

| Método | Rota | Descrição |
|---|---|---|
| POST | `/auth/login` | Login (retorna access + refresh) |
| POST | `/auth/refresh` | Renova token |
| POST | `/auth/logout` | Revoga refresh |
| GET | `/me` | Usuário atual e vínculos |
| GET | `/firms/{firm_id}` | Dados do escritório |
| PATCH | `/firms/{firm_id}/branding` | Logo, cor, rodapé do relatório |
| GET | `/firms/{firm_id}/companies` | Lista empresas com semáforo |
| POST | `/firms/{firm_id}/companies` | Cadastra empresa |
| GET | `/companies/{company_id}` | Detalhe da empresa |
| PATCH | `/companies/{company_id}` | Atualiza regime/opção |
| POST | `/companies/{company_id}/invites` | Convida empresário (fase 2) |
| POST | `/companies/{company_id}/documents/upload` | Upload XML/ZIP (retorna `batch_id`) |
| GET | `/ingestion/batches/{batch_id}` | Status do lote |
| GET | `/companies/{company_id}/documents` | Lista notas (filtros: período, direção, tipo) |
| GET | `/documents/{document_id}` | Detalhe da nota e itens |
| GET | `/companies/{company_id}/issues` | Inconsistências (filtros: severidade, status) |
| PATCH | `/issues/{issue_id}` | Atualiza status |
| POST | `/companies/{company_id}/simulations/regime` | Executa comparação de regimes |
| POST | `/companies/{company_id}/simulations/pricing` | Executa simulação de preço/margem |
| POST | `/firms/{firm_id}/simulations/portfolio` | Simulação da carteira (assíncrona) |
| GET | `/simulations/{simulation_id}` | Resultado |
| POST | `/simulations/{simulation_id}/explanation` | Gera ou retorna explicação de IA |
| POST | `/companies/{company_id}/reports` | Gera relatório PDF (assíncrono) |
| GET | `/reports/{report_id}` | Status e URL assinada de download |
| GET | `/admin/rule-sets` | (admin) Lista conjuntos de regras |
| POST | `/admin/rule-sets` | (admin) Cria rascunho |
| POST | `/admin/rule-sets/{id}/publish` | (admin) Publica |
| GET | `/health` | Healthcheck |

Padrões:
- Erros no formato `{"error": {"code": "...", "message": "...", "details": {...}}}`.
- Paginação por cursor (`?cursor=&limit=`).
- Rate limit básico por IP e por usuário (ex.: `slowapi`).
- Toda rota com `company_id` passa por dependência que valida o vínculo **e** confia no RLS como segunda barreira.

---

## 15. Frontend (`apps/web`)

### 15.1 Páginas do MVP

| Página | Conteúdo |
|---|---|
| Login | E-mail e senha; botão "Entrar na demo" (usuário de teste) |
| Carteira (home do contador) | Tabela de empresas: nome, CNPJ, regime, semáforo, variação estimada de carga, pendências. Filtros e busca. Botão "Simular carteira". |
| Empresa — visão geral | Resumo: faturamento do período, carga atual × estimada, issues abertas, última simulação |
| Empresa — notas | Lista de notas, upload de XML/ZIP com progresso do lote |
| Empresa — inconsistências | Lista agrupada por código, com ação "marcar como resolvida" |
| Empresa — simulação de regime | Formulário de período → tabela comparativa e gráfico de barras dos cenários + explicação de IA |
| Empresa — preço e margem | Formulário com custo, margem desejada → preço sugerido; ou preço → margem resultante |
| Relatórios | Gerar e baixar PDF |
| Configurações do escritório | Branding (logo, cor), usuários |

### 15.2 Diretrizes de UI

- Linguagem simples, sem jargão; tooltips explicando termos (CBS, IBS, crédito).
- Todo número de simulação mostra "versão das regras: X" e o aviso "Simulação. Valide com seu contador."
- Responsivo; a visão do empresário (fase 2) prioriza celular.
- Acessibilidade: contraste AA, navegação por teclado, rótulos em formulários.

---

## 16. Relatórios PDF (`modules/reports`)

- HTML + Jinja2 → PDF com WeasyPrint.
- Template com o branding do escritório (logo, cor primária, rodapé).
- Seções:
  1. Capa (empresa, período, data, escritório)
  2. Resumo executivo (explicação de IA validada ou texto padrão)
  3. Comparação de regimes (tabela e gráfico)
  4. Impacto em preço e margem (principais produtos/serviços)
  5. Inconsistências encontradas nas notas
  6. Próximos passos (checklist para conversar com o contador)
  7. Rodapé técnico: versão das regras, versão do motor, aviso legal
- Geração assíncrona no worker; arquivo no storage; download por URL assinada com expiração curta.
- **Aviso legal obrigatório:** "Este relatório é uma simulação baseada nos dados fornecidos e nas regras vigentes na versão indicada. Não substitui a análise do profissional contábil responsável."

---

## 17. Segurança e LGPD

- Senhas com Argon2id. Bloqueio progressivo após tentativas falhas.
- JWT de acesso com expiração curta (15 min); refresh rotativo com revogação.
- HTTPS obrigatório (Caddy). Cabeçalhos de segurança (HSTS, CSP, X-Content-Type-Options).
- CORS restrito ao domínio do frontend.
- RLS em todas as tabelas de negócio (§7.3).
- Segredos apenas em variáveis de ambiente; `.env` no `.gitignore`.
- Logs sem dados sensíveis (mascarar CNPJ parcialmente em logs, nunca logar XML nem tokens).
- `audit_log` para: login, upload, simulação, geração e download de relatório, alteração de regras, alteração de permissões.
- **LGPD:**
  - Minimização: coletar apenas o necessário.
  - Dados sintéticos no MVP.
  - Antes de dados reais: termos de uso, política de privacidade, contrato de operador de dados com o escritório (o escritório é controlador; a plataforma é operadora), registro de operações de tratamento, procedimento de exclusão e exportação de dados por empresa.
  - Endpoint (fase 2) para exportar e excluir todos os dados de uma empresa.
- **Certificado digital A1 (fase 2):** armazenado criptografado (envelope encryption com chave em gerenciador de segredos), nunca no banco em texto claro, nunca em log, acesso apenas pelo worker de captura.

---

## 18. Infraestrutura e deploy

### 18.1 Ambientes

| Ambiente | Onde | Dados |
|---|---|---|
| Local | Docker Compose na máquina do desenvolvedor | Sintéticos |
| Demo/Produção MVP | 1 VM (Oracle Cloud Always Free ou equivalente) | Sintéticos (demo) |
| Produção escala (futuro) | AWS (ECS Fargate, RDS, S3, Secrets Manager) | Reais |

### 18.2 Docker Compose (serviços)

- `api` — FastAPI (uvicorn com múltiplos workers)
- `worker` — arq
- `db` — PostgreSQL 16 (volume persistente)
- `redis` — Redis 7
- `caddy` — proxy reverso com HTTPS
- (frontend estático publicado no Cloudflare Pages)

### 18.3 Variáveis de ambiente (`.env.example`)

```
APP_ENV=development
APP_SECRET_KEY=change-me
DATABASE_URL=postgresql+psycopg://app_user:password@db:5432/copiloto
DATABASE_MIGRATION_URL=postgresql+psycopg://owner:password@db:5432/copiloto
REDIS_URL=redis://redis:6379/0
STORAGE_BACKEND=local            # local | s3
S3_ENDPOINT_URL=
S3_BUCKET=
S3_ACCESS_KEY_ID=
S3_SECRET_ACCESS_KEY=
AI_PROVIDER=anthropic
AI_API_KEY=
AI_MODEL=
AI_MONTHLY_TOKEN_LIMIT=2000000
SENTRY_DSN=
CORS_ORIGINS=http://localhost:5173
DEMO_MODE=true
```

### 18.4 CI/CD (GitHub Actions)

- `ci.yml` (em todo PR):
  - `ruff check`, `ruff format --check`, `mypy`
  - `pytest` (tax-engine, api) com PostgreSQL de serviço
  - Cobertura mínima: 90% no tax-engine, 75% na API
  - Frontend: lint, typecheck, testes, build
- `deploy.yml` (na branch `main`):
  - Build das imagens, push para registro (GitHub Container Registry)
  - Deploy via SSH na VM: `docker compose pull && docker compose up -d && alembic upgrade head`
  - Frontend publicado no Cloudflare Pages

### 18.5 Backup

- `scripts/backup.sh`: `pg_dump` diário, compactado, enviado ao storage, com retenção de 14 dias.
- Teste de restauração documentado e executado ao menos uma vez.

---

## 19. Testes e qualidade

### 19.1 Pirâmide

- **Unitários:** motor de regras, parsers, validações, utilitários.
- **Propriedade (`hypothesis`):** no motor — por exemplo, tributo nunca negativo, base zero gera tributo zero, alíquota maior nunca gera tributo menor para a mesma base.
- **Golden:** casos com entrada e saída esperada em `tests/golden/*.yaml`.
- **Integração:** API + banco real (PostgreSQL em container), incluindo RLS.
- **E2E básico:** Playwright — login na demo, upload, simulação, geração de relatório.

### 19.2 Testes obrigatórios de segurança

- Isolamento entre empresas (leitura, listagem, alteração, exclusão).
- Usuário `business_owner` não acessa outras empresas do mesmo escritório.
- Upload de XML com entidade externa é rejeitado.
- ZIP com path traversal é rejeitado.

### 19.3 Validação contra referência oficial

- Montar ao menos 20 casos golden comparando o resultado do motor com a calculadora oficial de CBS/IBS da Receita Federal para as mesmas entradas.
- Documentar em `docs/rules/validation.md` a data, a versão da calculadora e os casos.

---

## 20. Roteiro de implementação passo a passo

Cada etapa tem tarefas e **critérios de aceite**. Não avance sem cumprir os critérios.

### Etapa 0 — Fundação (dias 1–3)
**Tarefas**
- Criar o monorepo com a estrutura da §6.
- Configurar `pyproject.toml` (tax-engine e api), `ruff`, `mypy`, `pytest`.
- Criar `docker-compose.yml` com `db` e `redis`.
- Criar `CLAUDE.md` resumido apontando para `docs/SPEC.md`.
- Criar os ADRs 001 a 009 (§4).
- Configurar `ci.yml` básico.

**Critérios de aceite**
- `docker compose up` sobe banco e Redis.
- `pytest` roda (mesmo sem testes de domínio ainda) e o CI passa.

### Etapa 1 — Gerador de dados sintéticos (semana 1)
**Tarefas**
- Geradores de CNPJ e chave de acesso válidos.
- Perfis setoriais em YAML (§10.2).
- Geração de XML de NF-e a partir de templates.
- Erros intencionais configuráveis.
- CLI com `--seed`.

**Critérios de aceite**
- Mesma semente gera arquivos idênticos.
- 100% dos CNPJs e chaves passam na validação de dígito verificador.
- `generate-portfolio --companies 25 --months 6` roda em menos de 60 segundos.

### Etapa 2 — Motor de regras (semanas 2–3)
**Tarefas**
- Modelos de domínio, `money.py` com Decimal.
- Schema de regra, carregamento de YAML, resolver (§8.4).
- `calculate_item`, `compare_regimes`, `price_for_target_margin`, `margin_at_price`.
- Trace de regras aplicadas.
- Testes unitários, de propriedade e golden.

**Critérios de aceite**
- Cobertura ≥ 90%; `mypy --strict` sem erros.
- Nenhum `float` no pacote (verificar com regra de lint ou teste).
- `MissingRuleError` quando faltar regra obrigatória.
- Biblioteca instalável isoladamente (`pip install -e packages/tax-engine`).

### Etapa 3 — Banco, autenticação e multi-tenancy (semana 4)
**Tarefas**
- Migrações Alembic do esquema da §7.2.
- Políticas RLS (§7.3) e usuários de banco separados.
- Autenticação JWT, papéis e dependências de autorização.
- Middleware que define as variáveis de sessão do PostgreSQL.
- Endpoints de escritório, empresas e `/me`.

**Critérios de aceite**
- Testes de isolamento (§19.2) passando.
- Login, refresh e logout funcionando.

### Etapa 4 — Ingestão e validação (semana 5)
**Tarefas**
- Abstração de storage (local e S3/R2).
- Upload XML/ZIP, fila arq, worker de parsing (§9).
- Idempotência por chave de acesso.
- Catálogo de validações VAL-001 a VAL-010 (§11).
- Semáforo de risco.

**Critérios de aceite**
- Importar a carteira sintética de 25 empresas sem erro fatal.
- Reenvio do mesmo ZIP não cria duplicatas.
- Erros intencionais do gerador são detectados pelas validações correspondentes.
- Testes de XXE e path traversal passando.

### Etapa 5 — Simulações e IA (semana 6)
**Tarefas**
- Módulo de simulação integrando o tax-engine (§12).
- Simulação de carteira assíncrona.
- Explicação de IA com cache, limite de custo e verificador de números (§13).

**Critérios de aceite**
- Toda simulação grava `rule_set_version`, `engine_version` e `trace`.
- Segunda solicitação da mesma explicação não chama a API de IA (cache).
- Verificador rejeita texto com número que não existe no `output`.
- Com `AI_API_KEY` vazia, o sistema funciona usando texto padrão.

### Etapa 6 — Frontend (semana 7)
**Tarefas**
- Páginas da §15.1, cliente gerado do OpenAPI.
- Modo demo com login de teste.
- Gráficos de comparação de regimes.

**Critérios de aceite**
- Fluxo completo na demo: login → carteira → empresa → upload → simulação → explicação.
- Sem erros no console; build de produção funcionando.

### Etapa 7 — Relatórios, deploy e observabilidade (semana 8)
**Tarefas**
- Relatório PDF white-label (§16).
- `docker-compose.prod.yml`, Caddy, deploy na VM, `deploy.yml`.
- Sentry, logs estruturados, healthcheck, UptimeRobot.
- Backup diário e teste de restauração.

**Critérios de aceite**
- Demo pública acessível por HTTPS.
- PDF gerado com logo e cor do escritório demo.
- Restauração de backup testada e documentada.

### Etapa 8 — Portfólio e lançamento (semana 8, final)
**Tarefas**
- README de vitrine (§23).
- Vídeo de 2 minutos da demo.
- Validação contra a calculadora oficial documentada (§19.3).
- Publicar o `tax-engine` como pacote open source (licença MIT ou Apache-2.0).

**Critérios de aceite**
- Um avaliador consegue entender o projeto, abrir a demo e ver os testes em menos de 5 minutos.

---

## 21. Backlog das fases 2 e 3

**Fase 2**
- App do empresário (PWA) com convite pelo escritório.
- Captura automática de notas via Distribuição DF-e com certificado A1 (§17).
- Análise de créditos e score de fornecedores (regime do fornecedor × crédito gerado).
- Alertas e agenda de obrigações.
- Planos e cobrança (gateway de pagamento brasileiro com Pix e cartão).
- Exportação e exclusão de dados por empresa (LGPD).

**Fase 3**
- Agente no WhatsApp com as tools da §13.4 (cuidado com custo por mensagem: cobrar como adicional).
- Leitura de contratos com IA: extração estruturada de cláusulas de reajuste e de tributos, com saída validada por Pydantic.
- Simulação do efeito do split payment no fluxo de caixa.
- RAG sobre legislação com pgvector, sempre citando a fonte.
- Migração para AWS gerenciada quando o volume justificar.

---

## 22. Modelo de negócio (referência)

**Proposta inicial de preços** (hipóteses a validar com entrevistas):

| Plano | CNPJs | Preço/mês |
|---|---|---|
| Essencial | até 30 | R$ 297 |
| Profissional | até 100 | R$ 697 |
| Escritório | até 300 | R$ 1.497 |
| CNPJ adicional | — | R$ 6 |

Adicionais futuros: agente de WhatsApp (por CNPJ), leitura de contratos (por contrato ou pacote), assinatura direta do empresário.

**Aquisição:** diagnóstico gratuito de 3 clientes do escritório; programa de 10 escritórios fundadores com desconto em troca de feedback e depoimento; plano anual com desconto.

**Argumento de venda:** o contador pode cobrar dos clientes um acompanhamento da reforma tributária usando os relatórios gerados pela plataforma. A ferramenta é fonte de receita nova, não custo.

---

## 23. Checklist de portfólio

O `README.md` deve conter:
- [ ] Uma frase sobre o problema e a solução.
- [ ] Link da demo online e credenciais de teste.
- [ ] GIF ou vídeo curto do fluxo principal.
- [ ] Diagrama de arquitetura.
- [ ] Destaques técnicos: monolito modular, RLS multi-tenant, motor de regras versionado, IA com verificação de números, dados sintéticos, custo zero de infraestrutura.
- [ ] Link para os ADRs.
- [ ] Badges de CI e cobertura.
- [ ] Como rodar localmente em 3 comandos.
- [ ] Aviso: "Projeto com dados sintéticos. Regras de exemplo; não usar para apuração real."

---

## 24. Glossário

| Termo | Significado |
|---|---|
| CBS | Contribuição sobre Bens e Serviços (federal), substitui PIS e Cofins |
| IBS | Imposto sobre Bens e Serviços (estados e municípios), substitui ICMS e ISS gradualmente |
| IS | Imposto Seletivo, sobre bens e serviços prejudiciais à saúde ou ao meio ambiente |
| IVA dual | Modelo com dois tributos sobre valor agregado (CBS e IBS) |
| Crédito | Valor de tributo pago nas compras que pode ser abatido do tributo devido nas vendas |
| Split payment | Recolhimento do tributo no momento da liquidação do pagamento |
| Simples híbrido | Opção da empresa do Simples de recolher CBS/IBS pelo regime regular, gerando crédito integral aos clientes |
| NF-e / NFS-e / CT-e / NFC-e | Nota fiscal de produtos, de serviços, de transporte e ao consumidor |
| Chave de acesso | Identificador de 44 dígitos de um documento fiscal eletrônico |
| NCM | Nomenclatura Comum do Mercosul, classificação de mercadorias (8 dígitos) |
| NBS | Nomenclatura Brasileira de Serviços |
| CFOP | Código Fiscal de Operações e Prestações |
| CST | Código de Situação Tributária |
| cClassTrib | Código de classificação tributária usado para CBS/IBS no novo layout |
| DF-e | Documentos Fiscais eletrônicos; a Distribuição DF-e permite baixar notas emitidas contra um CNPJ |
| Certificado A1 | Certificado digital em arquivo, usado para autenticar serviços da SEFAZ |
| RLS | Row-Level Security, isolamento de linhas por política no PostgreSQL |
| White-label | Produto exibido com a marca do cliente (escritório) |
| Golden test | Teste com entrada e saída esperada fixas, usado como referência de regressão |
| ADR | Architecture Decision Record, registro curto de decisão de arquitetura |

---

## 25. Resumo para `CLAUDE.md` (copiar para a raiz do repositório)

```markdown
# Copiloto Tributário — instruções para o agente

Especificação completa: docs/SPEC.md (leia antes de qualquer tarefa).

Regras inegociáveis:
1. O LLM nunca calcula imposto. Cálculos só no packages/tax-engine.
2. Nenhuma alíquota fixa no código: regras são dados versionados com vigência.
3. Decimal sempre; float proibido em valores monetários.
4. Toda tabela de negócio tem company_id e RLS. Nunca desativar.
5. Somente dados sintéticos no repositório, testes e demo.
6. Toda simulação grava input, output, rule_set_version e engine_version.
7. Siga o roteiro em docs/SPEC.md §20, uma etapa por vez, cumprindo os critérios de aceite.
8. Código em inglês; textos de interface em português do Brasil.
9. Antes de desviar da especificação, explique e registre um ADR.

Comandos:
- Subir ambiente: docker compose up -d
- Testes: pytest
- Lint e tipos: ruff check . && mypy
- Gerar demo: python scripts/seed_demo.py
```
