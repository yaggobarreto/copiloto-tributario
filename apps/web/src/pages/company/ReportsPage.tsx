import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api, unwrap, type Schemas } from "../../api/client";
import { ErrorBox, Loading } from "../../components/ui";
import { date, dateTime, SCENARIO } from "../../lib/format";
import { useCompany } from "./CompanyLayout";

const STATUS: Record<string, { label: string; badge: string }> = {
  pending: { label: "Gerando...", badge: "badge-gray" },
  ready: { label: "Pronto", badge: "badge-green" },
  failed: { label: "Falhou", badge: "badge-red" },
};

type Report = Schemas["ReportOut"];

function DownloadButton({ report }: { report: Report }) {
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function download() {
    setBusy(true);
    setError(null);
    try {
      const fresh = await unwrap(
        api.GET("/api/v1/reports/{report_id}", { params: { path: { report_id: report.id } } }),
      );
      if (!fresh.download_url) throw new Error("O relatório ainda não está pronto.");
      const link = document.createElement("a");
      link.href = fresh.download_url;
      link.download = fresh.filename ?? "relatorio.pdf";
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button type="button" className="btn btn-dark btn-sm" onClick={download} disabled={busy}>
        {busy ? "Preparando..." : "Baixar PDF"}
      </button>
      <ErrorBox error={error} />
    </>
  );
}

export function ReportsPage() {
  const { company } = useCompany();
  const queryClient = useQueryClient();
  const latest = useQuery({
    queryKey: ["simulations", company.id, "regime-summary"],
    queryFn: async () => {
      const list = await unwrap(
        api.GET("/api/v1/companies/{company_id}/simulations", {
          params: { path: { company_id: company.id }, query: { kind: "regime", limit: 1 } },
        }),
      );
      return list[0] ?? null;
    },
  });
  const reports = useQuery({
    queryKey: ["reports", company.id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/companies/{company_id}/reports", { params: { path: { company_id: company.id } } })),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "pending") ? 1500 : false),
  });
  const create = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/companies/{company_id}/reports", {
          params: { path: { company_id: company.id } },
          body: { simulation_id: latest.data?.id ?? null },
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["reports", company.id] }),
  });

  const base = latest.data;
  const summary = base?.summary as
    | { period_start?: string; period_end?: string; projection_date?: string | null; current_scenario?: string }
    | undefined;

  return (
    <>
      <section className="card" aria-labelledby="report-title">
        <h2 id="report-title">Relatório em PDF</h2>
        <p className="muted">
          Relatório com a marca do escritório para entregar ao cliente: resumo executivo, comparação de regimes,
          impacto em preço e margem, inconsistências nas notas e próximos passos.
        </p>
        {latest.isLoading ? <Loading /> : null}
        {base ? (
          <>
            <p>
              Base: simulação de regime de {date(summary?.period_start)} a {date(summary?.period_end)}
              {summary?.projection_date ? `, com as regras de ${date(summary.projection_date)}` : ""} (feita em{" "}
              {dateTime(base.created_at)}). As simulações de preço mais recentes também entram no relatório.
            </p>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => create.mutate()}
              disabled={create.isPending}
            >
              {create.isPending ? "Enviando..." : "Gerar relatório"}
            </button>
            <p className="small muted" style={{ marginTop: "0.5rem" }}>
              Cenário atual: {SCENARIO[summary?.current_scenario ?? ""] ?? "—"}. Para mudar o período, rode uma nova{" "}
              <Link to="../regime">simulação de regime</Link>.
            </p>
          </>
        ) : !latest.isLoading ? (
          <p>
            Rode uma <Link to="../regime">simulação de regime</Link> antes de gerar o relatório.
          </p>
        ) : null}
        <ErrorBox error={create.error} />
      </section>

      <section className="card" aria-labelledby="reports-list">
        <h2 id="reports-list">Relatórios gerados</h2>
        {reports.isLoading ? <Loading /> : null}
        <ErrorBox error={reports.error} />
        {reports.data && reports.data.length === 0 ? <p className="muted">Nenhum relatório gerado ainda.</p> : null}
        {reports.data && reports.data.length > 0 ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Gerado em</th>
                  <th scope="col">Situação</th>
                  <th scope="col">
                    <span className="sr-only">Ações</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {reports.data.map((r) => {
                  const s = STATUS[r.status] ?? { label: r.status, badge: "badge-gray" };
                  return (
                    <tr key={r.id}>
                      <td>{dateTime(r.created_at)}</td>
                      <td aria-live="polite">
                        <span className={`badge ${s.badge}`}>{s.label}</span>
                        {r.error ? <div className="small muted">{r.error}</div> : null}
                      </td>
                      <td className="num">{r.status === "ready" ? <DownloadButton report={r} /> : null}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}
        <p className="small muted">O link de download vale por poucos minutos e é gerado a cada clique.</p>
      </section>
    </>
  );
}
