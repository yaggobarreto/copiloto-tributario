import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api, unwrap } from "../../api/client";
import { Disclaimer, ErrorBox, Loading, StatTile, Term } from "../../components/ui";
import { brl, date, dateTime, int, pct, SCENARIO } from "../../lib/format";
import { useCompany } from "./CompanyLayout";

function RegimeEditor() {
  const { company, canEdit } = useCompany();
  const queryClient = useQueryClient();
  const [option, setOption] = useState(company.cbs_ibs_option ?? "");
  const mutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.PATCH("/api/v1/companies/{company_id}", {
          params: { path: { company_id: company.id } },
          body: { cbs_ibs_option: (option || null) as "simples_padrao" | "simples_hibrido" | "regular" | null },
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["company", company.id] });
      void queryClient.invalidateQueries({ queryKey: ["companies"] });
    },
  });
  if (company.tax_regime !== "simples") return null;
  return (
    <section className="card" aria-labelledby="opt-title">
      <h2 id="opt-title">Opção de CBS/IBS no Simples</h2>
      <p className="muted small">
        Empresas do Simples escolhem recolher CBS/IBS dentro do DAS ou no modelo <Term name="Simples híbrido" />, que
        transfere <Term name="crédito" /> integral aos clientes empresa.
      </p>
      <ErrorBox error={mutation.error} />
      <div className="row">
        <div className="field">
          <label htmlFor="opt">Opção atual</label>
          <select id="opt" value={option} onChange={(e) => setOption(e.target.value)} disabled={!canEdit}>
            <option value="">Pendente</option>
            <option value="simples_padrao">{SCENARIO.simples_padrao}</option>
            <option value="simples_hibrido">{SCENARIO.simples_hibrido}</option>
          </select>
        </div>
        {canEdit ? (
          <div className="field" style={{ flex: "0 0 auto" }}>
            <button className="btn btn-dark" onClick={() => mutation.mutate()} disabled={mutation.isPending}>
              Salvar
            </button>
          </div>
        ) : null}
      </div>
      {mutation.isSuccess ? <p className="small">Opção salva.</p> : null}
    </section>
  );
}

export function OverviewPage() {
  const { company } = useCompany();
  const overview = useQuery({
    queryKey: ["overview", company.id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/companies/{company_id}/overview", { params: { path: { company_id: company.id } } })),
  });
  if (overview.isLoading) return <Loading />;
  if (!overview.data) return <ErrorBox error={overview.error} />;
  const o = overview.data;
  const last = o.last_regime_simulation;
  const summary = (last?.summary ?? {}) as Record<string, string | null>;
  const openIssues = (o.open_issues.error ?? 0) + (o.open_issues.warning ?? 0);
  return (
    <>
      <p className="muted">
        Período com notas: {date(o.period_start)} a {date(o.period_end)} · {int(o.documents)} notas
      </p>
      <div className="tiles">
        <StatTile label="Faturamento do período" value={brl(o.revenue)} />
        <StatTile label="Compras do período" value={brl(o.purchases)} />
        <StatTile
          label="CBS + IBS destacados"
          value={brl(o.highlighted_cbs_ibs)}
          hint={<>nas notas de venda (<Term name="CBS" /> e <Term name="IBS" />)</>}
        />
        <StatTile
          label="Carga líquida estimada"
          value={o.estimated_net_cbs_ibs ? brl(o.estimated_net_cbs_ibs) : "—"}
          hint={last ? `cenário ${SCENARIO[o.current_scenario] ?? o.current_scenario}` : "rode uma simulação de regime"}
        />
        <StatTile
          label="Inconsistências abertas"
          value={int(openIssues)}
          hint={<Link to={`/empresas/${company.id}/inconsistencias`}>ver lista</Link>}
        />
      </div>
      <div className="grid grid-2">
        <section className="card" aria-labelledby="last-title">
          <h2 id="last-title">Última simulação de regime</h2>
          {last ? (
            <>
              <p>
                {date(summary.period_start)} a {date(summary.period_end)}
                {summary.projection_date ? ` · regras de ${date(summary.projection_date)}` : ""}
              </p>
              <p>
                Cenário de menor carga: <strong>{SCENARIO[summary.lowest_burden ?? ""] ?? "—"}</strong>
                <br />
                Carga atual sobre a receita: <strong>{pct(summary.current_effective_rate)}</strong>
              </p>
              <p className="muted small">{dateTime(last.created_at)}</p>
              <Link className="btn btn-ghost btn-sm" to={`/empresas/${company.id}/regime`}>
                Abrir simulação
              </Link>
            </>
          ) : (
            <>
              <p className="muted">Ainda não há simulação de regime para esta empresa.</p>
              <Link className="btn btn-primary" to={`/empresas/${company.id}/regime`}>
                Simular agora
              </Link>
            </>
          )}
        </section>
        <RegimeEditor />
      </div>
      <Disclaimer ruleSetVersion={o.rule_set_version} />
    </>
  );
}
