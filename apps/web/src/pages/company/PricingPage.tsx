import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, unwrap, type Schemas } from "../../api/client";
import { Explanation } from "../../components/Explanation";
import { Disclaimer, ErrorBox, StatTile, Term } from "../../components/ui";
import { brl, pct } from "../../lib/format";
import { useCompany } from "./CompanyLayout";

interface PricingOutput {
  mode: string;
  effective_tax_rate: string;
  net_cost: string;
  price_without_tax: string;
  final_price: string;
  tax_amount: string;
  margin_amount: string;
  margin_pct: string;
  warnings: string[];
}

/** Converte "20" ou "20,5" (percentual digitado) em fração decimal como string ("0.2", "0.205"). */
function percentToFraction(value: string): string {
  const n = Number(value.replace(",", "."));
  if (!Number.isFinite(n)) return "0";
  return String(Math.round(n * 10000) / 1000000);
}

function money(value: string): string {
  return value.replace(/\./g, "").replace(",", ".");
}

export function PricingPage() {
  const { company, canEdit } = useCompany();
  const products = useQuery({
    queryKey: ["products", company.id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/companies/{company_id}/products", { params: { path: { company_id: company.id } } })),
  });
  const [mode, setMode] = useState<"margin" | "price">("margin");
  const [product, setProduct] = useState<Schemas["ProductOut"] | null>(null);
  const [cost, setCost] = useState("100,00");
  const [expenses, setExpenses] = useState("10");
  const [margin, setMargin] = useState("20");
  const [price, setPrice] = useState("");
  const [credits, setCredits] = useState("0");
  const [refDate, setRefDate] = useState("2027-01-01");

  const run = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/companies/{company_id}/simulations/pricing", {
          params: { path: { company_id: company.id } },
          body: {
            reference_date: refDate,
            unit_cost: money(cost),
            variable_expenses_pct: percentToFraction(expenses),
            unit_credits: money(credits || "0"),
            target_margin_pct: mode === "margin" ? percentToFraction(margin) : null,
            price: mode === "price" ? money(price) : null,
            product_ref: product?.description ?? null,
            ncm: product?.ncm ?? null,
            nbs: product?.nbs ?? null,
            c_class_trib: product?.c_class_trib ?? null,
          },
        }),
      ),
  });

  function pick(description: string) {
    const p = products.data?.find((x) => x.description === description) ?? null;
    setProduct(p);
    if (p && mode === "price") setPrice(Number(p.average_unit_price).toFixed(2).replace(".", ","));
  }
  function onSubmit(e: FormEvent) {
    e.preventDefault();
    run.mutate();
  }
  const out = run.data?.output as PricingOutput | undefined;

  return (
    <>
      <section className="card" aria-labelledby="pricing-title">
        <h2 id="pricing-title">Preço e margem</h2>
        <p className="muted small">
          Calcule o preço para a margem desejada ou a margem que sobra a um preço, já com <Term name="CBS" /> e{" "}
          <Term name="IBS" />. Os <Term name="crédito">créditos</Term> das compras reduzem o custo.
        </p>
        {!canEdit ? <p className="alert alert-info">Somente a equipe do escritório pode rodar simulações.</p> : null}
        <form onSubmit={onSubmit}>
          <fieldset style={{ border: 0, padding: 0, margin: "0 0 0.75rem" }}>
            <legend className="sr-only">O que calcular</legend>
            <label className="checkbox" style={{ display: "inline-flex", marginRight: "1rem" }}>
              <input type="radio" name="mode" checked={mode === "margin"} onChange={() => setMode("margin")} />
              Quero uma margem → preço sugerido
            </label>
            <label className="checkbox" style={{ display: "inline-flex" }}>
              <input type="radio" name="mode" checked={mode === "price"} onChange={() => setMode("price")} />
              Tenho um preço → margem resultante
            </label>
          </fieldset>
          <div className="field">
            <label htmlFor="prod">Produto ou serviço (opcional)</label>
            <select id="prod" value={product?.description ?? ""} onChange={(e) => pick(e.target.value)}>
              <option value="">Item genérico (alíquota padrão)</option>
              {(products.data ?? []).map((p) => (
                <option key={`${p.description}-${p.ncm}-${p.nbs}`} value={p.description}>
                  {p.description} — preço médio {brl(p.average_unit_price)}
                </option>
              ))}
            </select>
            {product ? (
              <small>
                {product.ncm ? `NCM ${product.ncm}` : `NBS ${product.nbs ?? "—"}`} · cClassTrib {product.c_class_trib ?? "—"}
              </small>
            ) : null}
          </div>
          <div className="row">
            <div className="field">
              <label htmlFor="cost">Custo unitário (R$)</label>
              <input id="cost" inputMode="decimal" value={cost} onChange={(e) => setCost(e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="cred">Créditos por unidade (R$)</label>
              <input id="cred" inputMode="decimal" value={credits} onChange={(e) => setCredits(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="exp">Despesas variáveis (%)</label>
              <input id="exp" inputMode="decimal" value={expenses} onChange={(e) => setExpenses(e.target.value)} />
            </div>
            {mode === "margin" ? (
              <div className="field">
                <label htmlFor="mg">Margem desejada (%)</label>
                <input id="mg" inputMode="decimal" value={margin} onChange={(e) => setMargin(e.target.value)} required />
              </div>
            ) : (
              <div className="field">
                <label htmlFor="pr">Preço de venda (R$)</label>
                <input id="pr" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} required />
              </div>
            )}
            <div className="field">
              <label htmlFor="rd">Regras de</label>
              <input id="rd" type="date" value={refDate} onChange={(e) => setRefDate(e.target.value)} required />
            </div>
          </div>
          <button className="btn btn-primary" type="submit" disabled={run.isPending || !canEdit}>
            {run.isPending ? "Calculando..." : "Calcular"}
          </button>
        </form>
        <ErrorBox error={run.error} />
      </section>
      {out && run.data ? (
        <>
          <section className="card" aria-labelledby="pr-res">
            <h2 id="pr-res">Resultado</h2>
            <div className="tiles">
              <StatTile label="Preço final" value={brl(out.final_price)} hint={`tributo ${out.mode === "por_fora" ? "por fora" : "por dentro"}`} />
              <StatTile label="CBS + IBS por unidade" value={brl(out.tax_amount)} hint={`alíquota ${pct(out.effective_tax_rate)}`} />
              <StatTile label="Margem" value={pct(out.margin_pct)} hint={brl(out.margin_amount)} />
              <StatTile label="Custo líquido" value={brl(out.net_cost)} hint={`preço sem tributo ${brl(out.price_without_tax)}`} />
            </div>
            {out.warnings.length ? <div className="alert alert-warn small">{out.warnings.join(" · ")}</div> : null}
            <Disclaimer ruleSetVersion={run.data.rule_set_version} />
          </section>
          <Explanation key={run.data.id} simulationId={run.data.id} />
        </>
      ) : null}
    </>
  );
}
