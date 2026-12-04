// Thin client for the CivicShield HTTP API. Same origin in production
// (CloudFront routes /api/* to API Gateway), proxied by Vite in development.

const BASE = "/api";
export const KEY_STORE = "civicshield.demoKey";

// The presenter's demo key (Operator panel). Never in the bundle: typed in once.
export function readKey() {
  try {
    return localStorage.getItem(KEY_STORE) || "";
  } catch {
    return "";
  }
}

async function request(path, { method = "GET", body, key } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["x-demo-key"] = key;
  const res = await fetch(BASE + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* empty or non-JSON body */
  }
  if (!res.ok) {
    const msg = data?.message || `${res.status} ${res.statusText}`;
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  wards: () => request("/wards"),
  ward: (id) => request(`/wards/${encodeURIComponent(id)}`),
  hospitals: () => request("/hospitals"),
  latestCycle: () => request("/cycles/latest").catch((e) => (e.status === 404 ? null : Promise.reject(e))),
  alerts: () => request("/alerts"),
  subscribe: (email) => request("/subscribe", { method: "POST", body: { email } }),
  // Road geometry (AWS Location) only with the demo key; otherwise a ward-to-ward route.
  route: (lat, lon) => request("/route", { method: "POST", key: readKey() || undefined, body: { lat, lon } }),
  warm: (key) => request("/warm", { method: "POST", key }),
  runCycle: (key) => request("/cycle/run", { method: "POST", key }),
  simulate: (key, scenario, runCycle = false) =>
    request("/simulate", { method: "POST", key, body: { scenario, run_cycle: runCycle } }),
};
