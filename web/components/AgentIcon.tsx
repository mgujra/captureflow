// Shared agent icon set (inline SVG, stroke = currentColor). Used by the workflow trail,
// the help page, and tooltips so every surface uses the same visual language.

export default function AgentIcon({ name, size = 20 }: { name: string; size?: number }) {
  const p = {
    fill: "none", stroke: "currentColor", strokeWidth: 1.7,
    strokeLinecap: "round" as const, strokeLinejoin: "round" as const,
  };
  const svg = (children: React.ReactNode) => (
    <svg viewBox="0 0 20 20" width={size} height={size} aria-hidden>{children}</svg>
  );
  switch (name) {
    case "supervisor":
      return svg(<><circle cx="10" cy="10" r="2.4" {...p} /><circle cx="4" cy="5" r="1.6" {...p} /><circle cx="16" cy="5" r="1.6" {...p} /><circle cx="10" cy="17" r="1.6" {...p} /><line x1="8.4" y1="8.6" x2="5.2" y2="6" {...p} /><line x1="11.6" y1="8.6" x2="14.8" y2="6" {...p} /><line x1="10" y1="12.4" x2="10" y2="15.4" {...p} /></>);
    case "scout":
      return svg(<><circle cx="8.5" cy="8.5" r="4.5" {...p} /><line x1="12" y1="12" x2="16.5" y2="16.5" {...p} /></>);
    case "router":
      return svg(<><circle cx="5" cy="5" r="1.8" {...p} /><circle cx="5" cy="15" r="1.8" {...p} /><circle cx="15" cy="10" r="1.8" {...p} /><path d="M6.8 5H9a4 4 0 0 1 4 4M6.8 15H9a4 4 0 0 0 4-4" {...p} /></>);
    case "qualifier":
      return svg(<><line x1="5" y1="16" x2="5" y2="11" {...p} /><line x1="10" y1="16" x2="10" y2="7" {...p} /><line x1="15" y1="16" x2="15" y2="4" {...p} /></>);
    case "bid": case "final": case "human":
      return svg(<><circle cx="10" cy="6.5" r="3" {...p} /><path d="M4.5 16.5c0-3 2.5-5.2 5.5-5.2s5.5 2.2 5.5 5.2" {...p} /></>);
    case "analyst":
      return svg(<><rect x="5" y="3" width="10" height="14" rx="1.2" {...p} /><line x1="7.3" y1="7" x2="12.7" y2="7" {...p} /><line x1="7.3" y1="10" x2="12.7" y2="10" {...p} /><line x1="7.3" y1="13" x2="11" y2="13" {...p} /></>);
    case "architect":
      return svg(<><path d="M4 16L10 4l6 12z" {...p} /><line x1="6.4" y1="16" x2="13.6" y2="16" {...p} /><line x1="10" y1="9" x2="10" y2="16" {...p} /></>);
    case "writer":
      return svg(<><path d="M4 16l8.5-8.5 2.5 2.5L6.5 18.5H4z" {...p} /><line x1="11.5" y1="5" x2="14" y2="7.5" {...p} /></>);
    case "reviewer":
      return svg(<><path d="M10 3l5.5 1.8v4.5c0 3.6-2.7 5.5-5.5 6.4-2.8-.9-5.5-2.8-5.5-6.4V4.8z" {...p} /><path d="M7.4 9.8l1.9 1.9 3.4-3.6" {...p} /></>);
    case "pricing":
      return svg(<><circle cx="10" cy="10" r="7" {...p} /><text x="10" y="14" textAnchor="middle" fontSize="11" fill="currentColor" stroke="none">$</text></>);
    case "email":
      return svg(<><rect x="3.5" y="5.5" width="13" height="9.5" rx="1.2" {...p} /><path d="M4 6.5l6 4.5 6-4.5" {...p} /></>);
    default:
      return svg(<circle cx="10" cy="10" r="6" {...p} />);
  }
}
