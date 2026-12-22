# Layouts dos documentos sintéticos

Gerados por `tools/synthetic-data`. **Todos com `tpAmb=2` (homologação) e marcados "SEM VALOR FISCAL".**

## NF-e (modelo 55) e NFC-e (modelo 65)

- Estrutura base: NF-e layout 4.00 (`nfeProc` → `NFe/infNFe` + `protNFe`), sem assinatura digital.
- Grupo de CBS/IBS por item segue a estrutura da **NT 2025.002-RTC** (Reforma Tributária do Consumo):

```
det/imposto/IBSCBS
  CST, cClassTrib
  gIBSCBS
    vBC
    gIBSUF  { pIBSUF, gRed{pRedAliq, pAliqEfet}?, vIBSUF }
    gIBSMun { pIBSMun, gRed?, vIBSMun }
    vIBS
    gCBS    { pCBS, gRed?, vCBS }
total/IBSCBSTot
  vBCIBSCBS, gIBS{gIBSUF{vIBSUF}, gIBSMun{vIBSMun}, vIBS}, gCBS{vCBS}
```

- Percentuais (`pCBS`, `pIBSUF`, ...) em pontos percentuais com 4 casas (ex.: `8.8000`).
- **Simplificações:** os totais omitem campos de diferimento, devolução e crédito presumido
  (`vDif`, `vDevTrib`, `vCredPres`...); ICMS/IPI/PIS/Cofins não são gerados.
- **Mapeamento na API:** `apps/api/src/app/modules/ingestion/mappings/nfe.py`
  (`nfe-4.00/rtc-nt2025.002@1`) lê exatamente a estrutura acima.
- **Pendência:** conferir nomes e cardinalidade de todos os campos contra a versão vigente da NT
  (v1.61, dez/2026) antes de importar XML real; até lá, o mapeamento cobre só a estrutura dos
  documentos sintéticos (ADR-012).

Fontes: [NT 2025.002 v1.61 (CGIBS)](https://www.cgibs.gov.br/upload/arquivos/202612/18063654-acesse-a-nt-2025-002-v1-61-rtc-nf-e-ibs-cbs-is-atc-16-cgibs-e-rfb-1.pdf).

## NFS-e simplificada (layout próprio do projeto)

A NFS-e nacional tem chave de 50 posições e layout extenso. No MVP usamos um formato
**próprio e simplificado**, com namespace `urn:copiloto-tributario:nfse-simplificada:v1`, para
não ser confundido com o layout oficial:

- Chave de 44 dígitos no mesmo formato da NF-e, com **modelo `99`** (não usado oficialmente).
- `prestador`, `tomador` (opcional), `servicos/servico` com `NBS`, `vServ`, `vDesc` e grupo
  `IBSCBS` achatado (`CST`, `cClassTrib`, `vBC`, `pRedAliq?`, `pIBSUF`, `vIBSUF`, `pIBSMun`,
  `vIBSMun`, `pCBS`, `vCBS`); `totais` com `vServicos`, `vDesc`, `vLiq` e totais de CBS/IBS.

Suporte ao layout nacional da NFS-e fica para a fase 2 (captura automática).

## Erros intencionais

Cada nota recebe no máximo um erro, com probabilidade `errors.rate` do perfil (ou `--error-rate`).
O `manifest.json` registra o erro e a validação que deve detectá-lo:

| Erro | Efeito no XML | Validação esperada |
|---|---|---|
| `missing_cbs_ibs` | remove `IBSCBS` e `IBSCBSTot` | VAL-003 |
| `divergent_rate` | `pCBS` do 1º item somado de `divergent_rate_delta` (valor recalculado) | VAL-004 |
| `invalid_ncm` | NCM de um produto com formato inválido | VAL-006 |
| `inconsistent_total` | `vNF`/`vLiq` difere da soma dos itens | VAL-008 |
| `out_of_period` | `dhEmi` 14 meses antes do início ou depois do fim do período | VAL-010 |

## Alíquotas e códigos

Alíquotas, reduções e isenções são calculadas pelo **tax-engine** com o seed `example_2027`
(EXEMPLO). Em `tools/synthetic-data/src/synthetic_data/data/tax_highlight_example.yaml` ficam só
o mapeamento cClassTrib → CST e o desvio do erro `divergent_rate`.
O código `200000` (redução de 60%) é ilustrativo. Códigos NBS dos perfis também são ilustrativos;
os NCMs são reais (classificação pública).
