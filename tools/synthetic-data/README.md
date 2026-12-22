# synthetic-data

Gerador determinístico de empresas e notas fiscais **sintéticas** (SPEC §10). Nenhum dado real.

```bash
uv run python -m synthetic_data list-profiles
uv run python -m synthetic_data generate --profile padaria --months 6 --seed 42 --out ./data/padaria
uv run python -m synthetic_data generate-portfolio --companies 25 --seed 7 --out ./data/demo
```

Opções: `--start AAAA-MM` (padrão `2027-01`), `--months`, `--error-rate 0..1`,
`--profiles` (rodízio da carteira). A pasta de saída precisa estar vazia ou não existir.

- Mesma semente = arquivos idênticos byte a byte.
- CNPJs e chaves de acesso com dígitos verificadores válidos.
- Perfis em `src/synthetic_data/profiles/*.yaml`; templates XML em `src/synthetic_data/templates/`.
- Saída e layouts: [docs/rules/synthetic-layouts.md](../../docs/rules/synthetic-layouts.md).
