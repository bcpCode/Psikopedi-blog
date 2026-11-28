// Talking to the backend. Same origin, so the session cookie goes along by
// itself; every state-changing call also carries the session's CSRF token.

let csrfToken = "";
export const SESSION_PATH = "/api/v1/auth/session";

export function setCsrf(token: string) {
  csrfToken = token;
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  code: string | null;

  constructor(status: number, detail: unknown) {
    super(describe(detail, status));
    this.status = status;
    this.detail = detail;
    this.code = isObject(detail) && typeof detail.code === "string" ? detail.code : null;
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** A message a person can read, whatever shape the error came in. */
export function describe(detail: unknown, status = 0): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{loc: [...], msg: "..."}]
    return detail
      .map((e) => (isObject(e) ? `${(e.loc as unknown[] | undefined)?.slice(1).join(".") ?? ""}: ${e.msg}` : String(e)))
      .join("; ");
  }
  if (isObject(detail) && typeof detail.message === "string") return detail.message;
  if (status === 413) return "Dosya çok büyük.";
  if (status >= 500) return "Sunucuda bir sorun oluştu; biraz sonra tekrar dene.";
  return "İstek başarısız oldu.";
}

type Body = Record<string, unknown> | unknown[] | FormData | undefined;

async function request<T>(method: string, path: string, body?: Body, query?: Record<string, unknown>): Promise<T> {
  let url = path;
  if (query) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "" && value !== false) params.set(key, String(value));
    }
    const text = params.toString();
    if (text) url += `?${text}`;
  }
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(url, { method, headers, body: payload, credentials: "same-origin" });
  if (res.status === 204) return undefined as T;
  const data = res.headers.get("content-type")?.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    const error = new ApiError(res.status, isObject(data) && "detail" in data ? data.detail : data);
    // Tell the app its session ended, except for the request that checks the session itself
    // (that one already handles 401, and announcing it would ask again, forever).
    if ((res.status === 401 || error.code === "mfa_setup_required") && !path.startsWith(SESSION_PATH)) {
      window.dispatchEvent(new CustomEvent("session-lost"));
    }
    throw error;
  }
  return data as T;
}

export const api = {
  get: <T>(path: string, query?: Record<string, unknown>) => request<T>("GET", path, undefined, query),
  post: <T>(path: string, body?: Body) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body?: Body) => request<T>("PUT", path, body ?? {}),
  patch: <T>(path: string, body?: Body) => request<T>("PATCH", path, body ?? {}),
  delete: <T>(path: string, query?: Record<string, unknown>) => request<T>("DELETE", path, undefined, query),
  /** GET that also returns the X-Total-Count header (public lists). */
  async list<T>(path: string, query?: Record<string, unknown>): Promise<{ items: T[]; total: number }> {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined && v !== "" && v !== null) params.set(k, String(v));
    const res = await fetch(`${path}?${params}`, { credentials: "same-origin" });
    if (!res.ok) throw new ApiError(res.status, await res.text());
    return { items: await res.json(), total: Number(res.headers.get("X-Total-Count") ?? 0) };
  },
};
