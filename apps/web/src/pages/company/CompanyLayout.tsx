import { useQuery } from "@tanstack/react-query";
import { NavLink, Outlet, useOutletContext, useParams } from "react-router-dom";

import { useAuth } from "../../api/auth";
import { api, unwrap, type Schemas } from "../../api/client";
import { ErrorBox, Loading, RiskBadge, riskReason } from "../../components/ui";
import { cnpj, REGIME, SCENARIO } from "../../lib/format";

export interface CompanyContext {
  company: Schemas["CompanyListItem"];
  canEdit: boolean;
}

export function useCompany(): CompanyContext {
  return useOutletContext<CompanyContext>();
}

export function CompanyLayout() {
  const { companyId = "" } = useParams();
  const { isFirmStaff } = useAuth();
  const query = useQuery({
    queryKey: ["company", companyId],
    queryFn: () => unwrap(api.GET("/api/v1/companies/{company_id}", { params: { path: { company_id: companyId } } })),
  });
  if (query.isLoading) return <Loading />;
  if (query.error || !query.data) return <ErrorBox error={query.error ?? new Error("Empresa não encontrada.")} />;
  const company = query.data;
  const base = `/empresas/${company.id}`;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{company.trade_name ?? company.legal_name}</h1>
          <p>
            <span className="mono">{cnpj(company.cnpj)}</span> · {REGIME[company.tax_regime] ?? company.tax_regime}
            {company.cbs_ibs_option ? ` · ${SCENARIO[company.cbs_ibs_option]}` : ""} · {company.state}
            {company.is_synthetic ? " · dados sintéticos" : ""}
          </p>
        </div>
        <div style={{ textAlign: "right" }}>
          <RiskBadge risk={company.risk} />
          <div className="muted small">{riskReason(company.risk)}</div>
        </div>
      </div>
      <nav className="tabs" aria-label="Seções da empresa">
        <NavLink to={base} end>
          Visão geral
        </NavLink>
        <NavLink to={`${base}/notas`}>Notas</NavLink>
        <NavLink to={`${base}/inconsistencias`}>Inconsistências</NavLink>
        <NavLink to={`${base}/regime`}>Simulação de regime</NavLink>
        <NavLink to={`${base}/preco`}>Preço e margem</NavLink>
        <NavLink to={`${base}/relatorios`}>Relatórios</NavLink>
      </nav>
      <Outlet context={{ company, canEdit: isFirmStaff } satisfies CompanyContext} />
    </>
  );
}
