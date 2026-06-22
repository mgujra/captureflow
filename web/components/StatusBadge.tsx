export function badgeClass(status: string): string {
  const s = status.toLowerCase();
  if (s === "submitted") return "success";
  if (s.includes("awaiting")) return "warning";
  if (s === "drafting" || s.includes("pursuit")) return "info";
  return "neutral";
}

export default function StatusBadge({ status }: { status: string }) {
  return <span className={`badge ${badgeClass(status)}`}>{status}</span>;
}
