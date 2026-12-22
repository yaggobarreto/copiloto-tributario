/**
 * Cliente da API gerado do OpenAPI (openapi-typescript + openapi-fetch).
 * Regerar com: uv run python scripts/export_openapi.py && npm run gen:api
 */
import createClient, { type Middleware } from "openapi-fetch";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

const ACCESS = "copiloto.access";
const REFRESH = "copiloto.refresh";

/** Tokens ficam em sessionStorage: somem ao fechar a aba (menor exposição que localStorage). */
export const tokens = {
  get access() {
    return sessionStorage.getItem(ACCESS);
  },
  get refresh() {
    return sessionStorage.getItem(REFRESH);
  },
  set(access: string, refresh: string) {
    sessionStorage.setItem(ACCESS, access);
    sessionStorage.setItem(REFRESH, refresh);
  },
  clear() {
    sessionStorage.removeItem(ACCESS);
    sessionStorage.removeItem(REFRESH);
  },
};

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

let refreshing: Promise<boolean> | null = null;

async function tryRefresh(): Promise<boolean> {
  const refresh = tokens.refresh;
  if (!refresh) return false;
  refreshing ??= (async () => {
    try {
      const res = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refresh }),
      });
      if (!res.ok) return false;
      const body = (await res.json()) as Schemas["TokenResponse"];
      tokens.set(body.access_token, body.refresh_token);
      return true;
    } catch {
      return false;
    } finally {
      setTimeout(() => {
        refreshing = null;
      }, 0);
    }
  })();
  return refreshing;
}

const auth: Middleware = {
  async onRequest({ request }) {
    const access = tokens.access;
    if (access) request.headers.set("Authorization", `Bearer ${access}`);
    return request;
  },
  async onResponse({ request, response }) {
    if (response.status !== 401 || request.url.includes("/auth/")) return response;
    if (await tryRefresh()) {
      const retry = request.clone();
      retry.headers.set("Authorization", `Bearer ${tokens.access}`);
      return fetch(retry);
    }
    tokens.clear();
    onUnauthorized();
    return response;
  },
};

export const api = createClient<paths>({ baseUrl: "" });
api.use(auth);

/** Converte o envelope {data, error, response} em valor ou ApiError com mensagem em pt-BR. */
export async function unwrap<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await promise;
  if (error !== undefined || !response.ok) {
    const body = (error ?? {}) as { error?: { code?: string; message?: string; details?: Record<string, unknown> } };
    const e = body.error;
    let message = e?.message ?? `Erro ${response.status}`;
    const errors = e?.details?.errors as { loc: string[]; msg: string }[] | undefined;
    if (errors?.length) message = `${message}: ${errors.map((x) => x.msg).join("; ")}`;
    throw new ApiError(response.status, e?.code ?? "error", message, e?.details);
  }
  return data as T;
}

/** Upload multipart (openapi-fetch não serializa FormData de arquivo de forma tipada). */
export async function uploadFile(companyId: string, file: File): Promise<Schemas["BatchOut"]> {
  const form = new FormData();
  form.append("file", file);
  const send = () =>
    fetch(`/api/v1/companies/${companyId}/documents/upload`, {
      method: "POST",
      headers: tokens.access ? { Authorization: `Bearer ${tokens.access}` } : {},
      body: form,
    });
  let res = await send();
  if (res.status === 401 && (await tryRefresh())) res = await send();
  const body = await res.json();
  if (!res.ok) {
    throw new ApiError(res.status, body?.error?.code ?? "error", body?.error?.message ?? `Erro ${res.status}`);
  }
  return body as Schemas["BatchOut"];
}
