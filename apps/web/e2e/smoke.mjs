/**
 * Teste de fumaça do fluxo da demo (SPEC Etapa 6):
 * login → carteira → empresa → upload → simulação → explicação → preço → inconsistências →
 * relatório PDF.
 *
 * Uso: BASE_URL=http://localhost:5173 UPLOAD_FILE=<xml ou zip da empresa> node e2e/smoke.mjs
 * Pilha Docker: BASE_URL=http://localhost:8088. Sem as bibliotecas do WeasyPrint (Windows sem
 * Docker), use PDF_OPTIONAL=1 para aceitar a falha na geração do PDF.
 * Usa o Chrome/Edge instalado (CHROME_PATH) via playwright-core; salva capturas em SHOTS_DIR.
 */
import { existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";

import { chromium } from "playwright-core";

const BASE = process.env.BASE_URL ?? "http://localhost:5173";
const SHOTS = process.env.SHOTS_DIR ?? "e2e-shots";
const candidates = [
  process.env.CHROME_PATH,
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
].filter(Boolean);
const executablePath = candidates.find((p) => existsSync(p));
mkdirSync(SHOTS, { recursive: true });

const browser = await chromium.launch({ executablePath, headless: true });
const page = await browser.newPage({ viewport: { width: 1366, height: 900 }, locale: "pt-BR" });
const problems = [];
page.on("console", (msg) => {
  if (msg.type() === "error" || msg.type() === "warning") problems.push(`${msg.type()}: ${msg.text()}`);
});
page.on("pageerror", (err) => problems.push(`pageerror: ${err.message}`));
page.on("response", (res) => {
  if (res.url().includes("/api/") && res.status() >= 500) problems.push(`HTTP ${res.status()} ${res.url()}`);
});

const shot = (name) => page.screenshot({ path: join(SHOTS, `${name}.png`), fullPage: true });
const step = (name) => console.log(`✓ ${name}`);

try {
  await page.goto(BASE);
  await page.getByRole("button", { name: "Entrar na demo" }).click();
  await page.getByRole("heading", { name: "Carteira", exact: true }).waitFor();
  await page.locator("tbody tr").first().waitFor();
  step("login na demo e carteira");
  await shot("01-carteira");

  await page.getByRole("button", { name: "Simular carteira" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Simular" }).click();
  await page.getByText(/empresa\(s\) simulada\(s\)/).waitFor({ timeout: 120_000 });
  step("simulação da carteira");

  const firstCompany = page.locator("table").last().locator("tbody tr a").first();
  const companyName = await firstCompany.innerText();
  await firstCompany.click();
  await page.getByRole("heading", { name: companyName, exact: true }).waitFor();
  await page.getByText("Faturamento do período").waitFor();
  step(`empresa ${companyName}`);
  await shot("02-empresa");

  await page.getByRole("link", { name: "Notas" }).click();
  await page.locator("tbody tr").first().waitFor();
  if (process.env.UPLOAD_FILE) {
    await page.locator("#file").setInputFiles(process.env.UPLOAD_FILE);
    await page.getByText(/Concluído|Falhou/).waitFor({ timeout: 60_000 });
    step("upload com progresso do lote");
  }
  await page.locator("tbody tr").first().click();
  await page.getByRole("dialog").getByText("Itens").waitFor();
  await shot("03-nota");
  await page.getByRole("button", { name: "Fechar" }).click();
  step("lista e detalhe de notas");

  await page.getByRole("link", { name: "Simulação de regime" }).click();
  await page.getByRole("button", { name: "Simular", exact: true }).click();
  await page.getByRole("heading", { name: "Comparação de cenários" }).waitFor();
  await page.getByRole("button", { name: "Gerar explicação" }).click();
  await page.getByText("O que avaliar com seu contador").waitFor({ timeout: 60_000 });
  step("simulação de regime e explicação");
  await shot("04-regime");

  await page.getByRole("link", { name: "Preço e margem" }).click();
  await page.getByRole("button", { name: "Calcular" }).click();
  await page.getByText("Preço final").waitFor();
  step("preço e margem");
  await shot("05-preco");

  await page.getByRole("link", { name: "Inconsistências" }).click();
  await page.getByRole("heading", { name: "Inconsistências por tipo" }).waitFor();
  const resolve = page.getByRole("button", { name: "Marcar como resolvida" }).first();
  if (await resolve.count()) {
    await resolve.click();
    await page.waitForTimeout(800);
  }
  step("inconsistências");
  await shot("06-inconsistencias");

  await page.getByRole("link", { name: "Relatórios" }).click();
  await page.getByRole("button", { name: "Gerar relatório" }).waitFor();
  await page.waitForLoadState("networkidle");
  const rows = page.locator("tbody tr");
  const before = await rows.count();
  await page.getByRole("button", { name: "Gerar relatório" }).click();
  await page.waitForFunction((n) => document.querySelectorAll("tbody tr").length > n, before);
  const status = rows.first().getByText(/^(Pronto|Falhou)$/);
  await status.waitFor({ timeout: 90_000 });
  if ((await status.innerText()) === "Pronto") {
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      rows.first().getByRole("button", { name: "Baixar PDF" }).click(),
    ]);
    const name = download.suggestedFilename();
    if (!name.endsWith(".pdf")) throw new Error(`download inesperado: ${name}`);
    await download.saveAs(join(SHOTS, name));
    step(`relatório PDF (${name})`);
  } else if (process.env.PDF_OPTIONAL) {
    step("relatório PDF (falhou; aceito com PDF_OPTIONAL)");
  } else {
    throw new Error("geração do relatório PDF falhou");
  }
  await shot("08-relatorios");

  await page.getByRole("link", { name: "Configurações" }).click();
  await page.getByText("Versão ativa").waitFor();
  step("configurações");
  await shot("07-config");

  await page.getByRole("button", { name: "Sair" }).click();
  await page.getByRole("heading", { name: "Entrar" }).waitFor();
  step("logout");

} catch (err) {
  await shot("falha");
  console.error(problems.join("\n"));
  throw err;
}
await browser.close();
if (problems.length) {
  console.error("Problemas no console:\n" + problems.join("\n"));
  process.exit(1);
}
console.log("Fluxo completo sem erros no console.");
