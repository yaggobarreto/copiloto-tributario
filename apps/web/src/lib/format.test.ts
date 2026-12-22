import { describe, expect, it } from "vitest";

import { brl, cnpj, date, lastFullMonths, pct, points } from "./format";

describe("format", () => {
  it("formata moeda e percentuais em pt-BR", () => {
    expect(brl("1234.5").replace(/\s/g, " ")).toBe("R$ 1.234,50");
    expect(brl(null)).toBe("—");
    expect(pct("0.088")).toBe("8,80%");
    expect(points("8.8")).toBe("8,80%");
  });

  it("formata datas e CNPJ", () => {
    expect(date("2026-03-31")).toBe("31/03/2026");
    expect(cnpj("11222333000181")).toBe("11.222.333/0001-81");
  });

  it("calcula os últimos meses completos", () => {
    expect(lastFullMonths(6, new Date(2026, 11, 22))).toEqual({
      start: "2026-06-01",
      end: "2026-11-30",
    });
  });
});
