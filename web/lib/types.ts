// Client-safe types + constants (NO node-only imports here).

export type Opportunity = {
  notice_id: string;
  title: string;
  agency: string;
  sector: string;
  naics: string;
  due_date: string;
  pwin: number;
  status: string;
  action_needed: boolean;
};

export type TimelineEntry = { agent: string; action: string; outcome: string; at: string };
export type Artifact = { kind: string; url: string };

export type Detail = {
  meta: Record<string, string>;
  pwin: number;
  recommendation: string;
  factors: Record<string, number>;
  background: string;
  timeline: TimelineEntry[];
  artifacts: Artifact[];
  package: null | {
    status: string;
    verdict: string;
    coverage_pct: number;
    grounding_pct: number;
    total_evaluated_price: number | null;
    price_competitiveness: number | null;
  };
};

export type Todo = {
  id: string;
  notice_id: string;
  title: string;
  type: string;
  created: string;
  pwin: number;
};

export type Snapshot = {
  generated: string;
  metrics: { ingested: number; needs_action: number; in_pursuit: number; submitted: number };
  opportunities: Opportunity[];
  todos: Todo[];
  details: Record<string, Detail>;
};

export const SECTOR_LABEL: Record<string, string> = {
  defense: "Defense",
  national_security: "National Security",
  civil: "Civil",
};
