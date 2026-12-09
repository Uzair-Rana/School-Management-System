// API client. School requests carry the X-School header so one API host serves every school;
// console requests go to the public schema. Tokens refresh automatically on 401.
const BASE = import.meta.env.VITE_API_URL || "";
const KEY = "erp.session";

export function loadSession() {
  try {
    return JSON.parse(localStorage.getItem(KEY)) || null;
  } catch {
    return null;
  }
}

export function saveSession(s) {
  if (s) localStorage.setItem(KEY, JSON.stringify(s));
  else localStorage.removeItem(KEY);
  window.dispatchEvent(new Event("erp-session"));
}

export class ApiError extends Error {
  constructor(status, data) {
    super(errorText(data) || `Request failed (${status})`);
    this.status = status;
    this.data = data;
  }
}

export function errorText(data) {
  if (!data) return "";
  if (typeof data === "string") return data;
  if (data.detail) return Array.isArray(data.detail) ? data.detail.join(" ") : data.detail;
  return Object.entries(data)
    .map(([k, v]) => `${k === "non_field_errors" ? "" : k + ": "}${Array.isArray(v) ? v.join(" ") : typeof v === "object" ? JSON.stringify(v) : v}`)
    .join(" · ");
}

let refreshing = null;

async function refresh(session) {
  if (!refreshing) {
    refreshing = fetch(`${BASE}/api/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: session.refresh }),
    })
      .then(async (r) => {
        if (!r.ok) throw new Error("expired");
        const { access } = await r.json();
        const next = { ...loadSession(), access };
        saveSession(next);
        return next;
      })
      .finally(() => (refreshing = null));
  }
  return refreshing;
}

export async function api(path, { method = "GET", body, form, raw, anonymous } = {}) {
  let session = anonymous ? null : loadSession();
  const send = async (s) => {
    const headers = {};
    if (s?.access) headers.Authorization = `Bearer ${s.access}`;
    if (s?.school?.schema && s.mode === "school") headers["X-School"] = s.school.schema;
    let payload;
    if (form) payload = form;
    else if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      payload = JSON.stringify(body);
    }
    return fetch(`${BASE}/api/${path.replace(/^\//, "")}`, { method, headers, body: payload });
  };

  let res = await send(session);
  if (res.status === 401 && session?.refresh) {
    try {
      session = await refresh(session);
      res = await send(session);
    } catch {
      saveSession(null);
      throw new ApiError(401, { detail: "Your session ended. Please log in again." });
    }
  }
  if (raw) return res;
  const text = await res.text();
  const data = text ? safeJson(text) : null;
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}

function safeJson(t) {
  try {
    return JSON.parse(t);
  } catch {
    return t;
  }
}

export const get = (p) => api(p);
export const post = (p, body) => api(p, { method: "POST", body: body ?? {} });
export const patch = (p, body) => api(p, { method: "PATCH", body });
export const put = (p, body) => api(p, { method: "PUT", body });
export const del = (p) => api(p, { method: "DELETE" });

export function qs(params) {
  const s = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null));
  const str = s.toString();
  return str ? `?${str}` : "";
}

// DRF paginated or plain list -> array
export const rows = (d) => (Array.isArray(d) ? d : d?.results || []);
