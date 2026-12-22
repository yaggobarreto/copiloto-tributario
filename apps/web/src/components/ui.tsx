import { useEffect, useRef, type ReactNode } from "react";

import type { Schemas } from "../api/client";

export const GLOSSARY: Record<string, string> = {
  CBS: "Contribuição sobre Bens e Serviços: tributo federal que substitui PIS e Cofins.",
  IBS: "Imposto sobre Bens e Serviços: tributo de estados e municípios que substitui ICMS e ISS.",
  crédito:
    "Valor de CBS/IBS pago nas compras que a empresa pode descontar do que deve nas vendas.",
  "carga líquida": "Débitos de CBS/IBS nas vendas menos os créditos das compras.",
  "Simples híbrido":
    "Empresa do Simples que recolhe CBS/IBS por fora do DAS, para transferir crédito integral aos clientes.",
  cClassTrib: "Código de classificação tributária do item, usado para aplicar reduções e isenções.",
};

export function Term({ name, children }: { name: keyof typeof GLOSSARY | string; children?: ReactNode }) {
  const tip = GLOSSARY[name];
  if (!tip) return <>{children ?? name}</>;
  return (
    <span className="term" tabIndex={0} aria-label={`${name}: ${tip}`}>
      {children ?? name}
      <span className="term-tip" role="tooltip">
        {tip}
      </span>
    </span>
  );
}

const RISK_LABEL = { red: "Atenção", yellow: "Revisar", green: "Em dia" } as const;

export function RiskBadge({ risk }: { risk: Schemas["CompanyRisk"] }) {
  const level = risk.level;
  return (
    <span className={`badge badge-${level}`} title={riskReason(risk)}>
      <span className={`dot dot-${level}`} aria-hidden="true" />
      {RISK_LABEL[level]}
    </span>
  );
}

export function riskReason(risk: Schemas["CompanyRisk"]): string {
  const reasons: string[] = [];
  if (risk.open_errors) reasons.push(`${risk.open_errors} erro(s) nas notas`);
  if (risk.open_warnings) reasons.push(`${risk.open_warnings} alerta(s)`);
  if (risk.pending_regime_decision) reasons.push("opção de CBS/IBS do Simples pendente");
  if (risk.estimated_variation_pct && Number(risk.estimated_variation_pct) > 0)
    reasons.push("há cenário com carga menor");
  return reasons.join(" · ") || "sem pendências relevantes";
}

export function Disclaimer({ ruleSetVersion }: { ruleSetVersion?: string | null }) {
  return (
    <p className="disclaimer" role="note">
      <strong>Simulação. Valide com seu contador.</strong>
      {ruleSetVersion ? <span>Versão das regras: {ruleSetVersion}</span> : null}
      <span className="muted">Regras de EXEMPLO e dados sintéticos.</span>
    </p>
  );
}

export function StatTile({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="tile">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {hint ? <div className="hint">{hint}</div> : null}
    </div>
  );
}

export function Loading({ label = "Carregando..." }: { label?: string }) {
  return (
    <p role="status" className="muted">
      <span className="spinner" aria-hidden="true" /> {label}
    </p>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : "Erro inesperado.";
  return (
    <div className="alert alert-error" role="alert">
      {message}
    </div>
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      previous?.focus();
    };
  }, [onClose]);
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref}>
        <div className="page-head">
          <h2>{title}</h2>
          <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Fechar">
            Fechar
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export const SEVERITY_LABEL: Record<string, string> = { error: "Erro", warning: "Alerta", info: "Informativo" };
export const SEVERITY_BADGE: Record<string, string> = { error: "badge-red", warning: "badge-yellow", info: "badge-gray" };
