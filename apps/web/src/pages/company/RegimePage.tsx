import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";

import { api, unwrap, type Schemas } from "../../api/client";
import { Explanation } from "../../components/Explanation";
import { ScenarioChart } from "../../components/ScenarioChart";
import { Disclaimer, ErrorBox, Loading, Term } from "../../components/ui";
import { brl, date, dateTime, lastFullMonths, pct, SCENARIO } from "../../lib/format";
import { useCompany } from "./CompanyLayout";

interface ScenarioOut {
  scenario: string;
  revenue: string;
  purchases: string;
  debit_cbs: string;
  debit_ibs: string;
  credit_cbs: string;
  credit_ibs: string;
  net_total: string;
  effective_rate: string;
  b2b_credit_transferred: string;
  b2b_credit_rate: string;
}

interface RegimeOutput {
  scenarios: ScenarioOut[];
  lowest_burden: string;
  most_competitive: string | null;
  factors: { code: string; value: string; description: string }[];
  warnings: string[];
  trace: { code: string; kind: string; valid_from: string; parameters: Record<string, string> }[];
  summary: { current_scenario: string; estimated_variation_pct: string | null; documents: number };
}

function Result({ sim }: { sim: Schemas["SimulationOut"] }) {
  const out = sim.output as unknown as RegimeOutput;
  const input = sim.input as { period_start: string; period_end: string; projection_date: string | null };
  const current = out.summary?.current_scenario;
  const add = (a: string, b: string) => Number(a) + Number(b);
  const traceCodes = Array.from(new Set(out.trace.map((t) => t.code)));
  return (
    <>
      <section className="card" aria-labelledby="res-title">
        <div className="page-head">
          <div>
            <h2 id="res-title">Comparação de cenários</h2>
            <p className="small">
              Notas de {date(input.period_start)} a {date(input.period_end)} ({out.summary?.documents ?? 0} notas)
              {input.projection_date ? ` · regras vigentes em ${date(input.projection_date)}` : ""} ·{" "}
              {dateTime(sim.created_at)}
            </p>
          </div>
          <div>
            <span className="badge badge-dark">Menor carga: {SCENARIO[out.lowest_burden]}</span>
            {out.summary?.estimated_variation_pct && Number(out.summary.estimated_variation_pct) > 0 ? (
              <div className="small" style={{ marginTop: "0.3rem" }}>
                Redução possível sobre a carga atual: <strong>{pct(out.summary.estimated_variation_pct, 1)}</strong>
              </div>
            ) : null}
          </div>
        </div>
        <ScenarioChart scenarios={out.scenarios} current={current} />
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Tabela comparativa dos cenários</caption>
            <thead>
              <tr>
                <th>Cenário</th>
                <th className="num">Receita</th>
                <th className="num">Débitos CBS+IBS</th>
                <th className="num">
                  <Term name="crédito">Créditos</Term>
                </th>
                <th className="num">
                  <Term name="carga líquida">Carga líquida</Term>
                </th>
                <th className="num">Carga / receita</th>
                <th className="num">Crédito ao cliente empresa</th>
              </tr>
            </thead>
            <tbody>
              {out.scenarios.map((s) => (
                <tr key={s.scenario}>
                  <th scope="row" style={{ background: "none", textTransform: "none", fontSize: "0.95rem", color: "var(--ink)" }}>
                    {SCENARIO[s.scenario]}
                    {s.scenario === current ? <span className="badge badge-gray" style={{ marginLeft: 6 }}>atual</span> : null}
                  </th>
                  <td className="num">{brl(s.revenue)}</td>
                  <td className="num">{brl(add(s.debit_cbs, s.debit_ibs))}</td>
                  <td className="num">{brl(add(s.credit_cbs, s.credit_ibs))}</td>
                  <td className="num">
                    <strong>{brl(s.net_total)}</strong>
                  </td>
                  <td className="num">{pct(s.effective_rate)}</td>
                  <td className="num">
                    {brl(s.b2b_credit_transferred)}
                    <div className="muted small">{pct(s.b2b_credit_rate)} da receita B2B</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {out.most_competitive ? (
          <p className="small" style={{ marginTop: "0.75rem" }}>
            Mais competitivo para clientes empresa: <strong>{SCENARIO[out.most_competitive]}</strong> (transfere mais
            crédito).
          </p>
        ) : null}
        {out.factors.length ? (
          <>
            <h3>Fatores</h3>
            <ul className="small">
              {out.factors.map((f) => (
                <li key={f.code}>
                  {f.description}: <strong>{pct(f.value, 1)}</strong>
                </li>
              ))}
            </ul>
          </>
        ) : null}
        {out.warnings.length ? (
          <div className="alert alert-warn small" role="note">
            <strong>Avisos do motor:</strong>
            <ul style={{ margin: "0.3rem 0 0" }}>
              {out.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </div>
        ) : null}
        <details className="small">
          <summary>Regras aplicadas (rastreabilidade)</summary>
          <p className="muted">
            Motor {sim.engine_version} · conjunto {sim.rule_set_version} · regras: {traceCodes.join(", ")}
          </p>
        </details>
        <Disclaimer ruleSetVersion={sim.rule_set_version} />
      </section>
      <Explanation simulationId={sim.id} />
    </>
  );
}

export function RegimePage() {
  const { company, canEdit } = useCompany();
  const queryClient = useQueryClient();
  const overview = useQuery({
    queryKey: ["overview", company.id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/companies/{company_id}/overview", { params: { path: { company_id: company.id } } })),
  });
  const latest = useQuery({
    queryKey: ["simulations", company.id, "regime"],
    queryFn: async () => {
      const list = await unwrap(
        api.GET("/api/v1/companies/{company_id}/simulations", {
          params: { path: { company_id: company.id }, query: { kind: "regime", limit: 1 } },
        }),
      );
      const first = list[0];
      if (!first) return null;
      return unwrap(api.GET("/api/v1/simulations/{simulation_id}", { params: { path: { simulation_id: first.id } } }));
    },
  });
  const fallback = lastFullMonths(6);
  const [start, setStart] = useState(fallback.start);
  const [end, setEnd] = useState(fallback.end);
  const [project, setProject] = useState(true);
  const [projection, setProjection] = useState("2027-01-01");
  useEffect(() => {
    if (overview.data?.period_start && overview.data.period_end) {
      setStart(overview.data.period_start);
      setEnd(overview.data.period_end);
    }
  }, [overview.data?.period_start, overview.data?.period_end]);

  const run = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/companies/{company_id}/simulations/regime", {
          params: { path: { company_id: company.id } },
          body: { period_start: start, period_end: end, projection_date: project ? projection : null },
        }),
      ),
    onSuccess: (sim) => {
      queryClient.setQueryData(["simulations", company.id, "regime"], sim);
      void queryClient.invalidateQueries({ queryKey: ["overview", company.id] });
      void queryClient.invalidateQueries({ queryKey: ["company", company.id] });
      void queryClient.invalidateQueries({ queryKey: ["companies"] });
    },
  });
  function onSubmit(e: FormEvent) {
    e.preventDefault();
    run.mutate();
  }
  return (
    <>
      {canEdit ? (
        <section className="card" aria-labelledby="form-title">
          <h2 id="form-title">Simular regime</h2>
          <p className="muted small">
            Compara a carga de <span><abbr title="Contribuição sobre Bens e Serviços">CBS</abbr></span> e{" "}
            <abbr title="Imposto sobre Bens e Serviços">IBS</abbr> nos cenários possíveis, usando as notas do período.
          </p>
          <form onSubmit={onSubmit}>
            <div className="row">
              <div className="field">
                <label htmlFor="rs">Início</label>
                <input id="rs" type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
              </div>
              <div className="field">
                <label htmlFor="re">Fim</label>
                <input id="re" type="date" value={end} onChange={(e) => setEnd(e.target.value)} required />
              </div>
              <div className="field">
                <label className="checkbox">
                  <input type="checkbox" checked={project} onChange={(e) => setProject(e.target.checked)} />
                  Projetar com as regras de
                </label>
                <input
                  type="date"
                  aria-label="Data das regras"
                  value={projection}
                  onChange={(e) => setProjection(e.target.value)}
                  disabled={!project}
                />
              </div>
              <div className="field" style={{ flex: "0 0 auto" }}>
                <button className="btn btn-primary" type="submit" disabled={run.isPending}>
                  {run.isPending ? "Simulando..." : "Simular"}
                </button>
              </div>
            </div>
          </form>
          <ErrorBox error={run.error} />
        </section>
      ) : null}
      {latest.isLoading || run.isPending ? <Loading /> : null}
      {run.isPending ? null : latest.data ? (
        <Result key={latest.data.id} sim={latest.data} />
      ) : !latest.isLoading ? (
        <p className="muted">Nenhuma simulação de regime ainda.</p>
      ) : null}
    </>
  );
}
