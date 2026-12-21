import type { ReactNode } from "react";

type Props = { id: string; title: string; subtitle: string; note: string; why?: string; children: ReactNode; table: ReactNode };

/** Every chart: a title that states the finding, a subtitle with units, and the same numbers as a table. */
export default function Figure({ id, title, subtitle, note, why, children, table }: Props) {
  return (
    <section className="figure" id={id} aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>{title}</h2>
      <p className="subtitle">{subtitle}</p>
      {children}
      {why ? <p className="why"><b>Why:</b> {why}</p> : null}
      <p className="note">{note}</p>
      <details>
        <summary>Show as table</summary>
        <div className="scroll" tabIndex={0} role="region" aria-label={`Table: ${title}`}>{table}</div>
      </details>
    </section>
  );
}
