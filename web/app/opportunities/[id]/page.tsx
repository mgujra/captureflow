import { notFound } from "next/navigation";
import { getSnapshot } from "@/lib/data";
import LiveDetail from "@/components/LiveDetail";

export function generateStaticParams() {
  return getSnapshot().opportunities.map((o) => ({ id: o.notice_id }));
}

export default function OpportunityDetail({ params }: { params: { id: string } }) {
  const snap = getSnapshot();
  const opp = snap.opportunities.find((o) => o.notice_id === params.id);
  const detail = snap.details[params.id];
  if (!opp || !detail) return notFound();

  return <LiveDetail id={params.id} initialOpp={opp} initialDetail={detail} />;
}
