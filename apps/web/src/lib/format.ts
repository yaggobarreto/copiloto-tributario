/** Formatação pt-BR. Valores monetários chegam da API como string decimal (nunca float no cálculo). */

type Num = string | number | null | undefined;

const brlFmt = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const intFmt = new Intl.NumberFormat("pt-BR");

function toNumber(value: Num): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n : null;
}

/** Apenas para exibição: o valor exato continua sendo a string decimal da API. */
export function brl(value: Num): string {
  const n = toNumber(value);
  return n === null ? "—" : brlFmt.format(n);
}

/** Fração (0.088) → "8,80%". */
export function pct(fraction: Num, digits = 2): string {
  const n = toNumber(fraction);
  if (n === null) return "—";
  return `${(n * 100).toLocaleString("pt-BR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}%`;
}

/** Percentual já em pontos (8.8 → "8,80%"), como as alíquotas destacadas no XML. */
export function points(value: Num, digits = 2): string {
  const n = toNumber(value);
  if (n === null) return "—";
  return `${n.toLocaleString("pt-BR", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
}

export function int(value: Num): string {
  const n = toNumber(value);
  return n === null ? "—" : intFmt.format(n);
}

/** "2026-03-31" → "31/03/2026" (sem fuso: datas fiscais são datas, não instantes). */
export function date(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return d && m && y ? `${d}/${m}/${y}` : iso;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

export function cnpj(value: string | null | undefined): string {
  if (!value || value.length !== 14) return value ?? "—";
  return `${value.slice(0, 2)}.${value.slice(2, 5)}.${value.slice(5, 8)}/${value.slice(8, 12)}-${value.slice(12)}`;
}

export const REGIME: Record<string, string> = {
  simples: "Simples Nacional",
  presumido: "Lucro Presumido",
  real: "Lucro Real",
};

export const SCENARIO: Record<string, string> = {
  simples_padrao: "Simples (CBS/IBS no DAS)",
  simples_hibrido: "Simples híbrido",
  regular: "Regular",
};

export const SECTOR: Record<string, string> = {
  comercio: "Comércio",
  servicos: "Serviços",
  industria: "Indústria",
};

export const DOC_TYPE: Record<string, string> = { nfe: "NF-e", nfce: "NFC-e", nfse: "NFS-e" };

/** Primeiro dia do mês, N meses antes de `ref` (inclusive), e último dia do mês anterior a `ref`. */
export function lastFullMonths(n: number, ref = new Date()): { start: string; end: string } {
  const endDate = new Date(ref.getFullYear(), ref.getMonth(), 0);
  const startDate = new Date(endDate.getFullYear(), endDate.getMonth() - (n - 1), 1);
  const iso = (d: Date) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  return { start: iso(startDate), end: iso(endDate) };
}
