import { useState, type FormEvent } from "react";

import { useAuth } from "../api/auth";
import { ErrorBox } from "../components/ui";

export function LoginPage() {
  const { login, loginDemo } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void run(() => login(email, password));
  }

  return (
    <div className="login-page">
      <section className="login-hero">
        <img src="/immanuai-logo-dark.png" alt="Immanu'AI" />
        <h1>Copiloto Tributário</h1>
        <p className="slogan">Seu aliado na nova era.</p>
        <p>
          Simule o impacto da reforma tributária (CBS e IBS) a partir das notas fiscais: compare regimes, ajuste
          preços e encontre inconsistências antes que virem problema.
        </p>
        <p className="small" style={{ color: "#cfcfcf" }}>
          Ambiente de demonstração com dados sintéticos e regras de exemplo.
        </p>
      </section>
      <section className="login-form">
        <form onSubmit={onSubmit} aria-labelledby="login-title">
          <h2 id="login-title">Entrar</h2>
          <ErrorBox error={error} />
          <div className="field">
            <label htmlFor="email">E-mail</label>
            <input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="password">Senha</label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <button className="btn btn-dark" type="submit" disabled={busy} style={{ width: "100%" }}>
            Entrar
          </button>
          <div className="divider">ou</div>
          <button
            className="btn btn-primary"
            type="button"
            disabled={busy}
            style={{ width: "100%" }}
            onClick={() => void run(loginDemo)}
          >
            Entrar na demo
          </button>
          <p className="muted small" style={{ marginTop: "1rem" }}>
            A demo entra como contador de um escritório fictício com 25 empresas.
          </p>
        </form>
      </section>
    </div>
  );
}
