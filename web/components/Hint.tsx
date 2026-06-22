// Lightweight CSS tooltip ("bubble help"). Pure component — works on hover and keyboard focus.
// Wrap a label: <Hint text="...">Label</Hint>  ·  Standalone dot: <Hint text="..." />

export default function Hint({
  text, children, side = "top",
}: { text: string; children?: React.ReactNode; side?: "top" | "bottom" }) {
  return (
    <span className="hint" tabIndex={0} role="button" aria-label={text}>
      {children ?? <span className="hint-dot" aria-hidden>i</span>}
      <span className={`bub bub-${side}`} role="tooltip">{text}</span>
    </span>
  );
}
