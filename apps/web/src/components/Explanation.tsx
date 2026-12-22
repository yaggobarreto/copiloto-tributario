import { useMutation } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";
import { ErrorBox } from "./ui";

/** Explicação em linguagem simples (IA verificada ou texto padrão). A IA nunca calcula. */
export function Explanation({ simulationId }: { simulationId: string }) {
  const mutation = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/simulations/{simulation_id}/explanation", {
          params: { path: { simulation_id: simulationId } },
        }),
      ),
  });
  const data = mutation.data;
  return (
    <section className="card" aria-labelledby={`exp-${simulationId}`}>
      <div className="explanation-head">
        <h2 id={`exp-${simulationId}`}>Explicação em linguagem simples</h2>
        {data ? (
          <span className={`badge ${data.source === "ai" ? "badge-dark" : "badge-gray"}`}>
            {data.source === "ai" ? "Gerada por IA e verificada" : "Texto padrão"}
            {data.cached ? " · do cache" : ""}
          </span>
        ) : null}
      </div>
      {!data && (
        <>
          <p className="muted small">
            A IA só reescreve os números calculados pelo motor de regras; um verificador confere cada número citado.
          </p>
          <button className="btn btn-dark" onClick={() => mutation.mutate()} disabled={mutation.isPending}>
            {mutation.isPending ? "Gerando..." : "Gerar explicação"}
          </button>
        </>
      )}
      <ErrorBox error={mutation.error} />
      {data ? (
        <>
          <div className="explanation">{data.content}</div>
          <p className="disclaimer">
            <strong>{data.disclaimer}</strong>
            <span>Versão das regras: {data.rule_set_version}</span>
            <span className="muted">Prompt {data.prompt_version}</span>
          </p>
        </>
      ) : null}
    </section>
  );
}
