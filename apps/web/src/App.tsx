import { Navigate, NavLink, Outlet, Route, Routes } from "react-router-dom";

import { useAuth } from "./api/auth";
import { Loading } from "./components/ui";
import { CompanyLayout } from "./pages/company/CompanyLayout";
import { DocumentsPage } from "./pages/company/DocumentsPage";
import { IssuesPage } from "./pages/company/IssuesPage";
import { OverviewPage } from "./pages/company/OverviewPage";
import { PricingPage } from "./pages/company/PricingPage";
import { RegimePage } from "./pages/company/RegimePage";
import { ReportsPage } from "./pages/company/ReportsPage";
import { LoginPage } from "./pages/LoginPage";
import { PortfolioPage } from "./pages/PortfolioPage";
import { SettingsPage } from "./pages/SettingsPage";

function Shell() {
  const { me, firmName, isFirmStaff, ownCompanyId, logout } = useAuth();
  return (
    <div className="shell">
      <a className="skip-link" href="#conteudo">
        Pular para o conteúdo
      </a>
      <aside className="sidebar" aria-label="Navegação principal">
        <NavLink to="/" className="brand" aria-label="Início">
          <img src="/immanuai-logo-dark.png" alt="" />
          <span>
            <strong>Copiloto Tributário</strong>
            <small>Immanu'AI · Seu aliado na nova era.</small>
          </span>
        </NavLink>
        <nav className="nav">
          {isFirmStaff ? (
            <>
              <NavLink to="/" end>
                Carteira
              </NavLink>
              <NavLink to="/configuracoes">Configurações</NavLink>
            </>
          ) : ownCompanyId ? (
            <NavLink to={`/empresas/${ownCompanyId}`}>Minha empresa</NavLink>
          ) : null}
        </nav>
        <div className="sidebar-foot">
          <div>{me?.full_name}</div>
          <div className="muted">{firmName}</div>
          <button className="btn btn-ghost btn-sm" onClick={() => void logout()}>
            Sair
          </button>
        </div>
      </aside>
      <main className="main" id="conteudo">
        <Outlet />
      </main>
    </div>
  );
}

function Home() {
  const { isFirmStaff, ownCompanyId } = useAuth();
  if (isFirmStaff) return <PortfolioPage />;
  if (ownCompanyId) return <Navigate to={`/empresas/${ownCompanyId}`} replace />;
  return <p>Seu usuário ainda não tem vínculo com um escritório ou empresa.</p>;
}

export function App() {
  const { loggedIn, loading } = useAuth();
  if (!loggedIn) {
    return (
      <Routes>
        <Route path="*" element={<LoginPage />} />
      </Routes>
    );
  }
  if (loading) return <Loading label="Abrindo sua conta..." />;
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Home />} />
        <Route path="configuracoes" element={<SettingsPage />} />
        <Route path="empresas/:companyId" element={<CompanyLayout />}>
          <Route index element={<OverviewPage />} />
          <Route path="notas" element={<DocumentsPage />} />
          <Route path="inconsistencias" element={<IssuesPage />} />
          <Route path="regime" element={<RegimePage />} />
          <Route path="preco" element={<PricingPage />} />
          <Route path="relatorios" element={<ReportsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
