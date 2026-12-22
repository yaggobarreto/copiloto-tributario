import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap, type Schemas } from "../../api/client";
import { ErrorBox, Loading, SEVERITY_BADGE, SEVERITY_LABEL } from "../../components/ui";
import { dateTime } from "../../lib/format";
import { useCompany } from "./CompanyLayout";

type Status = "open" | "acknowledged" | "resolved";

export function IssuesPage() {
  const { company } = useCompany();
  const queryClient = useQueryClient();
  const [code, setCode] = useState<string | null>(null);
  const [status, setStatus] = useState<Status | "">("open");
  const summary = useQuery({
    queryKey: ["issues", company.id, "summary"],
    queryFn: () =>
      unwrap(api.GET("/api/v1/companies/{company_id}/issues/summary", { params: { path: { company_id: company.id } } })),
  });
  const issues = useInfiniteQuery({
    queryKey: ["issues", company.id, code, status],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/companies/{company_id}/issues", {
          params: {
            path: { company_id: company.id },
            query: { code: code ?? undefined, status: status || undefined, cursor: pageParam, limit: 50 },
          },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const update = useMutation({
    mutationFn: ({ id, next }: { id: string; next: Status }) =>
      unwrap(api.PATCH("/api/v1/issues/{issue_id}", { params: { path: { issue_id: id } }, body: { status: next } })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["issues", company.id] });
      void queryClient.invalidateQueries({ queryKey: ["company", company.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", company.id] });
    },
  });
  const items: Schemas["IssueOut"][] = issues.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <>
      <section className="card" aria-labelledby="groups-title">
        <h2 id="groups-title">Inconsistências por tipo</h2>
        {summary.isLoading ? <Loading /> : null}
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Código</th>
                <th>Descrição</th>
                <th>Severidade</th>
                <th className="num">Abertas</th>
                <th className="num">Total</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(summary.data ?? []).map((g) => (
                <tr key={`${g.code}-${g.severity}`}>
                  <td className="mono">{g.code}</td>
                  <td>{g.title}</td>
                  <td>
                    <span className={`badge ${SEVERITY_BADGE[g.severity]}`}>{SEVERITY_LABEL[g.severity]}</span>
                  </td>
                  <td className="num">{g.open}</td>
                  <td className="num">{g.total}</td>
                  <td>
                    <button
                      className="btn btn-ghost btn-sm"
                      onClick={() => setCode(code === g.code ? null : g.code)}
                      aria-pressed={code === g.code}
                    >
                      {code === g.code ? "Mostrar todas" : "Filtrar"}
                    </button>
                  </td>
                </tr>
              ))}
              {summary.data && !summary.data.length ? (
                <tr>
                  <td colSpan={6} className="muted">
                    Nenhuma inconsistência encontrada nas notas.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </section>
      <section className="card" aria-labelledby="list-title">
        <div className="page-head">
          <h2 id="list-title">{code ? `Inconsistências ${code}` : "Todas as inconsistências"}</h2>
          <div className="field" style={{ margin: 0, minWidth: 180 }}>
            <label htmlFor="st" className="sr-only">
              Situação
            </label>
            <select id="st" value={status} onChange={(e) => setStatus(e.target.value as Status | "")}>
              <option value="open">Abertas</option>
              <option value="acknowledged">Em análise</option>
              <option value="resolved">Resolvidas</option>
              <option value="">Todas</option>
            </select>
          </div>
        </div>
        <ErrorBox error={issues.error ?? update.error} />
        {issues.isLoading ? <Loading /> : null}
        <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {items.map((i) => (
            <li key={i.id} className="issue-group" style={{ borderBottom: "1px solid var(--line)", padding: "0.6rem 0" }}>
              <div>
                <span className={`badge ${SEVERITY_BADGE[i.severity]}`}>{i.code}</span> {i.message}
                <div className="muted small">
                  {dateTime(i.created_at)}
                  {typeof i.details.file === "string" ? ` · arquivo ${i.details.file}` : ""}
                </div>
              </div>
              <div style={{ display: "flex", gap: "0.4rem" }}>
                {i.status !== "resolved" ? (
                  <button
                    className="btn btn-dark btn-sm"
                    onClick={() => update.mutate({ id: i.id, next: "resolved" })}
                    disabled={update.isPending}
                  >
                    Marcar como resolvida
                  </button>
                ) : (
                  <button
                    className="btn btn-ghost btn-sm"
                    onClick={() => update.mutate({ id: i.id, next: "open" })}
                    disabled={update.isPending}
                  >
                    Reabrir
                  </button>
                )}
              </div>
            </li>
          ))}
          {!issues.isLoading && !items.length ? <li className="muted">Nada por aqui.</li> : null}
        </ul>
        {issues.hasNextPage ? (
          <button className="btn btn-ghost" onClick={() => void issues.fetchNextPage()} disabled={issues.isFetchingNextPage}>
            Carregar mais
          </button>
        ) : null}
      </section>
    </>
  );
}
