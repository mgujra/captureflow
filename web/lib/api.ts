// Client helpers for the CaptureFlow backend (FastAPI). Set NEXT_PUBLIC_API_URL to point at it.
export const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

// --- live reads (return null on any failure so the UI can fall back to the snapshot) ---
export async function getOpportunities() {
  try { const r = await fetch(`${API}/opportunities`, { cache: "no-store" }); return r.ok ? await r.json() : null; }
  catch { return null; }
}
export async function getOpportunity(id: string) {
  try { const r = await fetch(`${API}/opportunities/${id}`, { cache: "no-store" }); return r.ok ? await r.json() : null; }
  catch { return null; }
}
export async function getTodos() {
  try { const r = await fetch(`${API}/todos`, { cache: "no-store" }); return r.ok ? await r.json() : null; }
  catch { return null; }
}

export async function syncDrive() {
  const r = await fetch(`${API}/sync`, { method: "POST" });
  return r.json();
}

export async function startRun(params: { naics?: string[]; keyword?: string }) {
  const r = await fetch(`${API}/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  return r.json();
}

export async function pursue(noticeId: string) {
  const r = await fetch(`${API}/opportunities/${noticeId}/pursue`, { method: "POST" });
  return r.json();
}

export async function sendEmail(noticeId: string, address: string) {
  const r = await fetch(`${API}/opportunities/${noticeId}/email`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ address }),
  });
  if (!r.ok) throw new Error((await r.json()).detail || "email failed");
  return r.json();
}

export async function withdraw(noticeId: string, feedback: string) {
  const r = await fetch(`${API}/opportunities/${noticeId}/withdraw`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ feedback }),
  });
  return r.json();
}

export async function finalize(noticeId: string) {
  const r = await fetch(`${API}/opportunities/${noticeId}/finalize`, { method: "POST" });
  return r.json();
}

export async function revise(noticeId: string, feedback: string) {
  const r = await fetch(`${API}/opportunities/${noticeId}/revise`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ feedback }),
  });
  return r.json();
}

export function streamUrl(runId: string) {
  return `${API}/runs/${runId}/stream`;
}
