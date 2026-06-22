import Link from "next/link";
import { getSnapshot } from "@/lib/data";

export default function TodosPage() {
  const snap = getSnapshot();
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Your to-do queue</h1>
          <p className="subtle">
            Human-in-the-loop decisions waiting on you. Open one to review the agents’ evidence and act —
            approving a bid triggers the proposal agents; approving pricing finalizes and lets you deliver.
          </p>
        </div>
      </div>

      {snap.todos.length === 0 && <p className="subtle">Nothing waiting on you right now.</p>}

      {snap.todos.map((t) => {
        const isBid = /bid/i.test(t.type);
        return (
          <div className="todo" key={t.id}>
            <div>
              <div className="t-title">{t.title}</div>
              <div className="t-type">{t.type} · {t.notice_id} · Pwin {Math.round(t.pwin * 100)}%</div>
              <div className="t-note">
                {isBid
                  ? "Approve to run the proposal agents (Analyst → Architect → Writer → Reviewer → Pricing)."
                  : "Review the draft & price volume, then approve to finalize and deliver."}
              </div>
            </div>
            <Link className="btn btn--primary" href={`/opportunities/${t.notice_id}`}>Review &amp; decide →</Link>
          </div>
        );
      })}
    </>
  );
}
