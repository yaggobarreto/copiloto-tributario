import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type DragEvent } from "react";

import { api, uploadFile, unwrap, type Schemas } from "../../api/client";
import { ErrorBox, Loading, Modal, SEVERITY_BADGE, SEVERITY_LABEL } from "../../components/ui";
import { brl, cnpj, date, DOC_TYPE, int, points } from "../../lib/format";
import { useCompany } from "./CompanyLayout";

const STATUS: Record<string, string> = {
  pending: "Na fila",
  processing: "Processando",
  done: "Concluído",
  partial: "Concluído com falhas",
  failed: "Falhou",
};

function BatchProgress({ batchId }: { batchId: string }) {
  const { company } = useCompany();
  const queryClient = useQueryClient();
  const batch = useQuery({
    queryKey: ["batch", batchId],
    queryFn: () => unwrap(api.GET("/api/v1/ingestion/batches/{batch_id}", { params: { path: { batch_id: batchId } } })),
    refetchInterval: (q) => {
      const s = q.state.data?.status;
      if (s && s !== "pending" && s !== "processing") {
        void queryClient.invalidateQueries({ queryKey: ["documents", company.id] });
        void queryClient.invalidateQueries({ queryKey: ["company", company.id] });
        void queryClient.invalidateQueries({ queryKey: ["overview", company.id] });
        void queryClient.invalidateQueries({ queryKey: ["issues", company.id] });
        return false;
      }
      return 1000;
    },
  });
  const b = batch.data;
  if (!b) return <Loading label="Enviando..." />;
  const ratio = b.total_files ? (b.processed / b.total_files) * 100 : 0;
  return (
    <div aria-live="polite" style={{ marginTop: "0.75rem" }}>
      <p>
        <strong>{b.original_filename}</strong> — {STATUS[b.status] ?? b.status}: {int(b.processed)} de {int(b.total_files)}{" "}
        arquivo(s)
      </p>
      <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(ratio)}>
        <div style={{ width: `${ratio}%` }} />
      </div>
      <p className="small" style={{ marginTop: "0.5rem" }}>
        <span className="badge badge-green">{int(b.succeeded)} importada(s)</span>{" "}
        <span className="badge badge-gray">{int(b.duplicates)} duplicada(s)</span>{" "}
        <span className={`badge ${b.failed ? "badge-red" : "badge-gray"}`}>{int(b.failed)} com erro</span>
      </p>
      {b.errors.length ? (
        <ul className="small">
          {(b.errors as { file: string; code: string; message: string }[]).slice(0, 10).map((e, i) => (
            <li key={i}>
              <span className="mono">{e.file}</span>: {e.message}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function Upload() {
  const { company } = useCompany();
  const input = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [batchId, setBatchId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function send(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const batch = await uploadFile(company.id, file);
      setBatchId(batch.id);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDrag(false);
    void send(e.dataTransfer.files[0]);
  }
  return (
    <section className="card" aria-labelledby="upload-title">
      <h2 id="upload-title">Importar notas</h2>
      <div
        className={`dropzone ${drag ? "drag" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={onDrop}
      >
        <p>Arraste um arquivo XML ou ZIP (até 50 MB e 5.000 notas) ou</p>
        <label className="btn btn-primary" htmlFor="file" style={{ display: "inline-flex" }}>
          {busy ? "Enviando..." : "Escolher arquivo"}
        </label>
        <input
          id="file"
          ref={input}
          type="file"
          accept=".xml,.zip"
          className="sr-only"
          onChange={(e) => void send(e.target.files?.[0])}
          disabled={busy}
        />
        <p className="muted small" style={{ marginTop: "0.5rem" }}>
          Notas repetidas são reconhecidas pela chave de acesso e não são importadas de novo.
        </p>
      </div>
      <ErrorBox error={error} />
      {batchId ? <BatchProgress batchId={batchId} /> : null}
    </section>
  );
}

function DocumentDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const doc = useQuery({
    queryKey: ["document", id],
    queryFn: () => unwrap(api.GET("/api/v1/documents/{document_id}", { params: { path: { document_id: id } } })),
  });
  const d = doc.data;
  return (
    <Modal title="Detalhe da nota" onClose={onClose}>
      {!d ? (
        <Loading />
      ) : (
        <>
          <p className="mono small">{d.access_key}</p>
          <p>
            {DOC_TYPE[d.doc_type]} de {date(d.issue_date)} · {d.direction === "outbound" ? "venda" : "compra"} · total{" "}
            <strong>{brl(d.total_amount)}</strong>
          </p>
          <p className="small">
            Emitente: {d.issuer_name} ({cnpj(d.issuer_cnpj)})
            <br />
            Destinatário: {d.recipient_name ?? "consumidor final"} {d.recipient_cnpj ? `(${cnpj(d.recipient_cnpj)})` : ""}
          </p>
          {d.issues.length ? (
            <>
              <h3>Inconsistências</h3>
              <ul>
                {d.issues.map((i) => (
                  <li key={i.id}>
                    <span className={`badge ${SEVERITY_BADGE[i.severity]}`}>{i.code}</span> {i.message}
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="badge badge-green">Sem inconsistências</p>
          )}
          <h3>Itens</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Descrição</th>
                  <th>NCM/NBS</th>
                  <th className="num">Valor</th>
                  <th className="num">CBS</th>
                  <th className="num">IBS</th>
                </tr>
              </thead>
              <tbody>
                {d.items.map((it) => (
                  <tr key={it.id}>
                    <td>{it.item_number}</td>
                    <td>
                      {it.description}
                      <div className="muted small">cClassTrib {it.c_class_trib ?? "—"}</div>
                    </td>
                    <td className="mono">{it.ncm ?? it.nbs ?? "—"}</td>
                    <td className="num">{brl(it.gross_amount)}</td>
                    <td className="num">
                      {brl(it.cbs_amount)}
                      <div className="muted small">{points(it.cbs_rate)}</div>
                    </td>
                    <td className="num">{brl(it.ibs_amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Modal>
  );
}

export function DocumentsPage() {
  const { company, canEdit } = useCompany();
  const [direction, setDirection] = useState<"" | "inbound" | "outbound">("");
  const [docType, setDocType] = useState<"" | "nfe" | "nfce" | "nfse">("");
  const [withIssues, setWithIssues] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const docs = useInfiniteQuery({
    queryKey: ["documents", company.id, direction, docType, withIssues],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/companies/{company_id}/documents", {
          params: {
            path: { company_id: company.id },
            query: {
              direction: direction || undefined,
              doc_type: docType || undefined,
              with_issues: withIssues || undefined,
              cursor: pageParam,
              limit: 50,
            },
          },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const items: Schemas["DocumentListItem"][] = docs.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <>
      {canEdit ? <Upload /> : null}
      <section className="card" aria-labelledby="docs-title">
        <h2 id="docs-title">Notas fiscais</h2>
        <div className="row">
          <div className="field">
            <label htmlFor="dir">Direção</label>
            <select id="dir" value={direction} onChange={(e) => setDirection(e.target.value as typeof direction)}>
              <option value="">Vendas e compras</option>
              <option value="outbound">Vendas</option>
              <option value="inbound">Compras</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="type">Tipo</label>
            <select id="type" value={docType} onChange={(e) => setDocType(e.target.value as typeof docType)}>
              <option value="">Todos</option>
              <option value="nfe">NF-e</option>
              <option value="nfce">NFC-e</option>
              <option value="nfse">NFS-e</option>
            </select>
          </div>
          <div className="field">
            <label className="checkbox">
              <input type="checkbox" checked={withIssues} onChange={(e) => setWithIssues(e.target.checked)} />
              Só notas com inconsistência
            </label>
          </div>
        </div>
        <ErrorBox error={docs.error} />
        {docs.isLoading ? (
          <Loading />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Tipo</th>
                  <th>Direção</th>
                  <th>Contraparte</th>
                  <th className="num">Total</th>
                  <th className="num">CBS + IBS</th>
                  <th className="num">Pendências</th>
                </tr>
              </thead>
              <tbody>
                {items.map((d) => {
                  const taxes =
                    Number(d.cbs_amount ?? 0) + Number(d.ibs_state_amount ?? 0) + Number(d.ibs_city_amount ?? 0);
                  return (
                    <tr key={d.id} className="clickable" onClick={() => setSelected(d.id)}>
                      <td>{date(d.issue_date)}</td>
                      <td>{DOC_TYPE[d.doc_type]}</td>
                      <td>{d.direction === "outbound" ? "Venda" : "Compra"}</td>
                      <td>
                        <button
                          className="btn btn-ghost btn-sm"
                          style={{ border: 0, padding: 0, fontWeight: 500 }}
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelected(d.id);
                          }}
                        >
                          {d.direction === "outbound" ? (d.recipient_name ?? "Consumidor final") : d.issuer_name}
                        </button>
                      </td>
                      <td className="num">{brl(d.total_amount)}</td>
                      <td className="num">{d.has_tax_group ? brl(taxes) : <span className="badge badge-yellow">sem grupo</span>}</td>
                      <td className="num">{d.open_issues ? <span className="badge badge-yellow">{d.open_issues}</span> : "—"}</td>
                    </tr>
                  );
                })}
                {!items.length ? (
                  <tr>
                    <td colSpan={7} className="muted">
                      Nenhuma nota encontrada.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        )}
        {docs.hasNextPage ? (
          <button className="btn btn-ghost" onClick={() => void docs.fetchNextPage()} disabled={docs.isFetchingNextPage}>
            Carregar mais
          </button>
        ) : null}
      </section>
      {selected ? <DocumentDetail id={selected} onClose={() => setSelected(null)} /> : null}
      <p className="muted small">
        Legenda de severidade: {Object.entries(SEVERITY_LABEL).map(([k, v]) => `${v} (${k})`).join(", ")}.
      </p>
    </>
  );
}
