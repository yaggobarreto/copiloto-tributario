import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";

import { useAuth } from "../api/auth";
import { api, unwrap } from "../api/client";
import { ErrorBox, Loading } from "../components/ui";
import { dateTime } from "../lib/format";

export function SettingsPage() {
  const { firmId, me } = useAuth();
  const queryClient = useQueryClient();
  const firm = useQuery({
    queryKey: ["firm", firmId],
    queryFn: () => unwrap(api.GET("/api/v1/firms/{firm_id}", { params: { path: { firm_id: firmId ?? "" } } })),
    enabled: Boolean(firmId),
  });
  const rules = useQuery({ queryKey: ["rule-set-active"], queryFn: () => unwrap(api.GET("/api/v1/rule-sets/active")) });
  const branding = (firm.data?.branding ?? {}) as { logo_url?: string; primary_color?: string; report_footer?: string };
  const [color, setColor] = useState("#FFC20E");
  const [logo, setLogo] = useState("");
  const [footer, setFooter] = useState("");
  useEffect(() => {
    setColor(branding.primary_color ?? "#FFC20E");
    setLogo(branding.logo_url ?? "");
    setFooter(branding.report_footer ?? "");
  }, [branding.primary_color, branding.logo_url, branding.report_footer]);
  const isAdmin = me?.memberships.some((m) => m.firm_id === firmId && m.role === "firm_admin") ?? false;
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.PATCH("/api/v1/firms/{firm_id}/branding", {
          params: { path: { firm_id: firmId ?? "" } },
          body: { primary_color: color, logo_url: logo || null, report_footer: footer || null },
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["firm", firmId] }),
  });
  function onLogoFile(file: File | undefined) {
    if (!file) return;
    if (file.size > 140_000) {
      alert("Use uma imagem de até 140 KB.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => setLogo(String(reader.result));
    reader.readAsDataURL(file);
  }
  function onSubmit(e: FormEvent) {
    e.preventDefault();
    save.mutate();
  }
  if (firm.isLoading) return <Loading />;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Configurações do escritório</h1>
          <p>{firm.data?.name}</p>
        </div>
      </div>
      <div className="grid grid-2">
        <section className="card" aria-labelledby="brand-title">
          <h2 id="brand-title">Marca nos relatórios</h2>
          <p className="muted small">Os relatórios em PDF usam o logo, a cor e o rodapé do escritório.</p>
          <ErrorBox error={save.error} />
          <form onSubmit={onSubmit}>
            <div className="field">
              <label htmlFor="color">Cor principal</label>
              <div className="row" style={{ alignItems: "center" }}>
                <input id="color" type="color" value={color} onChange={(e) => setColor(e.target.value.toUpperCase())} style={{ width: 64, height: 40, padding: 2 }} disabled={!isAdmin} />
                <input aria-label="Cor em hexadecimal" value={color} onChange={(e) => setColor(e.target.value)} style={{ maxWidth: 140 }} disabled={!isAdmin} />
              </div>
            </div>
            <div className="field">
              <label htmlFor="logo">Logo (PNG, JPG ou SVG, até 140 KB)</label>
              <input id="logo" type="file" accept="image/png,image/jpeg,image/svg+xml" onChange={(e) => onLogoFile(e.target.files?.[0])} disabled={!isAdmin} />
              {logo ? <img src={logo} alt="Logo atual do escritório" style={{ maxHeight: 64, marginTop: 8 }} /> : null}
            </div>
            <div className="field">
              <label htmlFor="footer">Rodapé do relatório</label>
              <textarea id="footer" rows={2} maxLength={500} value={footer} onChange={(e) => setFooter(e.target.value)} disabled={!isAdmin} />
            </div>
            {isAdmin ? (
              <button className="btn btn-dark" type="submit" disabled={save.isPending}>
                Salvar
              </button>
            ) : (
              <p className="muted small">Somente o administrador do escritório pode alterar a marca.</p>
            )}
            {save.isSuccess ? <p className="small">Marca salva.</p> : null}
          </form>
        </section>
        <section className="card" aria-labelledby="rules-title">
          <h2 id="rules-title">Regras tributárias</h2>
          {rules.data ? (
            <>
              <p>
                Versão ativa: <strong className="mono">{rules.data.version}</strong>
              </p>
              <p className="small">{rules.data.description}</p>
              <p className="muted small">
                {rules.data.rules} regras · origem: {rules.data.source === "seed" ? "pacote do motor" : "banco de dados"}
                {rules.data.published_at ? ` · publicada em ${dateTime(rules.data.published_at)}` : ""}
              </p>
              {rules.data.source_notes ? <p className="alert alert-warn small">{rules.data.source_notes}</p> : null}
            </>
          ) : (
            <Loading />
          )}
        </section>
      </div>
    </>
  );
}
