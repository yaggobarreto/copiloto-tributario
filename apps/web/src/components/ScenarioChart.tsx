import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { brl, pct, SCENARIO } from "../lib/format";

interface Scenario {
  scenario: string;
  net_total: string;
  effective_rate: string;
}

const compact = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });

/**
 * Uma série (carga líquida por cenário): uma cor só, sem legenda, rótulo direto em cada barra.
 * O cenário atual é marcado no rótulo do eixo (texto), não por cor. A tabela comparativa
 * abaixo do gráfico é a visão em tabela.
 */
export function ScenarioChart({ scenarios, current }: { scenarios: Scenario[]; current?: string | null }) {
  const data = scenarios.map((s) => ({
    name: `${SCENARIO[s.scenario] ?? s.scenario}${s.scenario === current ? " (atual)" : ""}`,
    net: Number(s.net_total),
    rate: s.effective_rate,
  }));
  return (
    <figure style={{ margin: 0 }}>
      <figcaption className="sr-only">
        Carga líquida de CBS e IBS por cenário: {data.map((d) => `${d.name}: ${brl(d.net)}`).join("; ")}
      </figcaption>
      <div className="chart-box" aria-hidden="true">
        <ResponsiveContainer>
          <BarChart data={data} margin={{ top: 28, right: 12, bottom: 4, left: 8 }} barCategoryGap="30%">
            <CartesianGrid vertical={false} stroke="#ececec" />
            <XAxis dataKey="name" tickLine={false} axisLine={{ stroke: "#c9c9c9" }} tick={{ fill: "#3d3d3d", fontSize: 12 }} />
            <YAxis
              tickFormatter={(v: number) => `R$ ${compact.format(v)}`}
              tickLine={false}
              axisLine={false}
              tick={{ fill: "#5f5f5f", fontSize: 12 }}
              width={72}
            />
            <Tooltip
              cursor={{ fill: "rgba(0,0,0,0.04)" }}
              formatter={(value, _name, item) => [
                `${brl(Number(value))} · ${pct((item.payload as { rate: string }).rate)} da receita`,
                "Carga líquida",
              ]}
            />
            <Bar dataKey="net" fill="#2b2b2b" radius={[4, 4, 0, 0]} maxBarSize={88} isAnimationActive={false}>
              <LabelList dataKey="net" position="top" formatter={(v) => brl(Number(v))} style={{ fill: "#111", fontSize: 12, fontWeight: 600 }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}
