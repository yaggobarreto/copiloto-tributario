import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { useAuth } from "../api/auth";
import { api, unwrap, type Schemas } from "../api/client";
import { Disclaimer, ErrorBox, Loading, Modal, RiskBadge, StatTile, Term } from "../components/ui";
import { brl, cnpj, date, dateTime, int, lastFullMonths, pct, REGIME, SCENARIO } from "../lib/format";

type Risk = "red" | "yellow" | "green" | "";

function useCompanies(firmId: string, q: string, risk: Risk) {
  return useInfiniteQuery({
    queryKey: ["companies", firmId, q, risk],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/firms/{firm_id}/companies", {
          params: {
            path: { firm_id: firmId },
            query: { q: q || undefined, risk: risk || undefined, cursor: pageParam, limit: 50 },
          },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

function PortfolioRunModal({ firmId, onClose }: { firmId: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const defaults = lastFullMonths(6);
  const [start, setStart] = useState(defaults.start);
  const [end, setEnd] = useState(defaults.end);
  const [project, setProject] = useState(true);
  const [projection, setProjection] = useState("2027-01-01");
  const mutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/firms/{firm_id}/simulations/portfolio", {
          params: { path: { firm_id: firmId } },
          body: { period_start: start, period_end: end, projection_date: project ? projection : null },
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["portfolio-runs", firmId] });
      void queryClient.invalidateQueries({ queryKey: ["companies", firmId] });
      onClose();
    },
  });
  function onSubmit(e: FormEvent) {
    e.preventDefault();
    mutation.mutate();
  }
  return (
    <Modal title="Simular carteira" onClose={onClose}>
      <form onSubmit={onSubmit}>
        <p className="muted">
          Compara os cenários de CBS/IBS de todas as empresas com base nas notas do período e gera um ranking de impacto.
        </p>
        <ErrorBox error={mutation.error} />
        <div className="row">
          <div className="field">
            <label htmlFor="ps">Início do período</label>
            <input id="ps" type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
          </div>
          <div className="field">
            <label htmlFor="pe">Fim do período</label>
            <input id="pe" type="date" value={end} onChange={(e) => setEnd(e.target.value)} required />
          </div>
        </div>
        <div className="field">
          <label className="checkbox">
            <input type="checkbox" checked={project} onChange={(e) => setProject(e.target.checked)} />
            Aplicar as regras vigentes em outra data (projeção)
          </label>
          {project ? (
            <>
              <input
                type="date"
                aria-label="Data das regras"
                value={projection}
                onChange={(e) => setProjection(e.target.value)}
                style={{ marginTop: "0.4rem", maxWidth: 220 }}
              />
              <small>Ex.: 01/01/2027, quando a CBS passa a ser cobrada com alíquota cheia.</small>
            </>
          ) : null}
        </div>
        <button className="btn btn-primary" type="submit" disabled={mutation.isPending}>
          {mutation.isPending ? "Simulando..." : "Simular"}
        </button>
      </form>
    </Modal>
  );
}

function LatestRun({ firmId }: { firmId: string }) {
  const runs = useQuery({
    queryKey: ["portfolio-runs", firmId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/firms/{firm_id}/portfolio-runs", { params: { path: { firm_id: firmId }, query: { limit: 1 } } })),
    refetchInterval: (q) => {
      const status = q.state.data?.[0]?.status;
      return status === "pending" || status === "processing" ? 1500 : false;
    },
  });
  const run = runs.data?.[0];
  if (!run) return null;
  const ranking = ((run.result as { ranking?: RankingRow[] }).ranking ?? []).slice(0, 10);
  const running = run.status === "pending" || run.status === "processing";
  const input = run.input as { period_start?: string; period_end?: string; projection_date?: string | null };
  return (
    <section className="card" aria-labelledby="ranking-title">
      <div className="page-head">
        <div>
          <h2 id="ranking-title">Ranking de impacto da carteira</h2>
          <p className="small">
            Período {date(input.period_start)} a {date(input.period_end)}
            {input.projection_date ? ` · regras de ${date(input.projection_date)}` : ""} · {dateTime(run.created_at)}
          </p>
        </div>
        <span className="badge badge-gray">
          {running ? `Processando ${run.done}/${run.total}` : `${run.done} empresa(s) simulada(s)`}
        </span>
      </div>
      {running ? (
        <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={run.total} aria-valuenow={run.done}>
          <div style={{ width: `${run.total ? (run.done / run.total) * 100 : 0}%` }} />
        </div>
      ) : (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Empresas com maior oportunidade de redução de carga</caption>
            <thead>
              <tr>
                <th>Empresa</th>
                <th>Cenário atual</th>
                <th>Menor carga</th>
                <th className="num">Carga atual</th>
                <th className="num">Carga / receita</th>
                <th className="num">Redução possível</th>
              </tr>
            </thead>
            <tbody>
              {ranking.map((r) => (
                <tr key={r.company_id}>
                  <td>
                    <Link to={`/empresas/${r.company_id}/regime`}>{r.company_name}</Link>
                  </td>
                  <td>{SCENARIO[r.current_scenario ?? ""] ?? r.current_scenario}</td>
                  <td>{SCENARIO[r.lowest_burden ?? ""] ?? r.lowest_burden}</td>
                  <td className="num">{brl(r.current_net_total)}</td>
                  <td className="num">{pct(r.current_effective_rate)}</td>
                  <td className="num">{r.estimated_variation_pct ? pct(r.estimated_variation_pct, 1) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Disclaimer />
    </section>
  );
}

interface RankingRow {
  company_id: string;
  company_name: string;
  current_scenario: string | null;
  lowest_burden: string | null;
  current_net_total: string | null;
  current_effective_rate: string | null;
  estimated_variation_pct: string | null;
}

export function PortfolioPage() {
  const { firmId, firmName } = useAuth();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [risk, setRisk] = useState<Risk>("");
  const [showRun, setShowRun] = useState(false);
  const companies = useCompanies(firmId ?? "", search, risk);
  if (!firmId) return null;
  const items: Schemas["CompanyListItem"][] = companies.data?.pages.flatMap((p) => p.items) ?? [];
  const counts = { red: 0, yellow: 0, green: 0 };
  items.forEach((c) => (counts[c.risk.level] += 1));

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Carteira</h1>
          <p>{firmName}</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowRun(true)}>
          Simular carteira
        </button>
      </div>
      <div className="tiles">
        <StatTile label="Empresas" value={int(items.length)} hint={companies.hasNextPage ? "mais na próxima página" : undefined} />
        <StatTile label="Atenção" value={<span className="badge badge-red">{counts.red}</span>} hint="erros nas notas ou carga muito acima do mínimo" />
        <StatTile label="Revisar" value={<span className="badge badge-yellow">{counts.yellow}</span>} hint="alertas ou decisão de regime pendente" />
        <StatTile label="Em dia" value={<span className="badge badge-green">{counts.green}</span>} />
      </div>
      <LatestRun firmId={firmId} />
      <section className="card" aria-labelledby="companies-title">
        <h2 id="companies-title">Empresas</h2>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            setSearch(q.trim());
          }}
          role="search"
        >
          <div className="field">
            <label htmlFor="q">Buscar por nome ou CNPJ</label>
            <input id="q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ex.: padaria ou 12.345.678" />
          </div>
          <div className="field" style={{ maxWidth: 200 }}>
            <label htmlFor="risk">Semáforo</label>
            <select id="risk" value={risk} onChange={(e) => setRisk(e.target.value as Risk)}>
              <option value="">Todos</option>
              <option value="red">Atenção</option>
              <option value="yellow">Revisar</option>
              <option value="green">Em dia</option>
            </select>
          </div>
          <div className="field" style={{ flex: "0 0 auto" }}>
            <button className="btn btn-dark" type="submit">
              Buscar
            </button>
          </div>
        </form>
        <ErrorBox error={companies.error} />
        {companies.isLoading ? (
          <Loading />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Empresa</th>
                  <th>CNPJ</th>
                  <th>Regime</th>
                  <th>Semáforo</th>
                  <th className="num">
                    <Term name="carga líquida">Redução possível</Term>
                  </th>
                  <th className="num">Pendências</th>
                </tr>
              </thead>
              <tbody>
                {items.map((c) => (
                  <tr key={c.id} className="clickable" onClick={() => navigate(`/empresas/${c.id}`)}>
                    <td>
                      <Link to={`/empresas/${c.id}`} onClick={(e) => e.stopPropagation()}>
                        {c.trade_name ?? c.legal_name}
                      </Link>
                      <div className="muted small">{c.sector_profile ? c.legal_name : null}</div>
                    </td>
                    <td className="mono">{cnpj(c.cnpj)}</td>
                    <td>
                      {REGIME[c.tax_regime] ?? c.tax_regime}
                      {c.tax_regime === "simples" ? (
                        <div className="muted small">
                          {c.cbs_ibs_option ? SCENARIO[c.cbs_ibs_option] : "opção de CBS/IBS pendente"}
                        </div>
                      ) : null}
                    </td>
                    <td>
                      <RiskBadge risk={c.risk} />
                    </td>
                    <td className="num">{c.risk.estimated_variation_pct ? pct(c.risk.estimated_variation_pct, 1) : "—"}</td>
                    <td className="num">{c.risk.open_errors + c.risk.open_warnings}</td>
                  </tr>
                ))}
                {!items.length ? (
                  <tr>
                    <td colSpan={6} className="muted">
                      Nenhuma empresa encontrada.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        )}
        {companies.hasNextPage ? (
          <button className="btn btn-ghost" onClick={() => void companies.fetchNextPage()} disabled={companies.isFetchingNextPage}>
            Carregar mais
          </button>
        ) : null}
      </section>
      {showRun ? <PortfolioRunModal firmId={firmId} onClose={() => setShowRun(false)} /> : null}
    </>
  );
}
