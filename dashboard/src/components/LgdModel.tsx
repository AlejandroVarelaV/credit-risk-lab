import Figure from "@/components/Figure";
import { lgdByYear, lgdDistribution, lgdLtv, pct, why } from "@/lib/data";

/** Phase 3: three static charts (no script needed), each with its table. */
export default function LgdModel() {
  const dist = lgdDistribution();
  const ltv = lgdLtv();
  const year = lgdByYear();
  return (
    <>
      <Figure
        id="lgd-distribution"
        title={dist.title}
        subtitle={dist.subtitle}
        note={dist.note}
        why={why("lgd-distribution")}
        table={
          <table>
            <thead><tr><th scope="col">Loss given default</th><th scope="col">Episodes</th><th scope="col">Share</th></tr></thead>
            <tbody>
              {dist.rows.map((r) => <tr key={r.label}><th scope="row">{r.label}</th><td>{r.count}</td><td>{pct(r.share)}</td></tr>)}
            </tbody>
          </table>
        }
      >
        <ul className="bars wide" aria-label={dist.alt}>
          {dist.rows.map((r) => (
            <li key={r.label}>
              <span>{r.label}</span>
              <span className="track" aria-hidden="true"><i style={{ width: `${r.width}%` }} /></span>
              <span>{pct(r.share)}</span>
            </li>
          ))}
        </ul>
      </Figure>

      <Figure
        id="lgd-ltv"
        title={ltv.title}
        subtitle={ltv.subtitle}
        note="Buckets under 30 loans are not drawn. The 95% intervals are in the repository figure and README. Source: Freddie Mac Single-Family Loan-Level Dataset, sample files."
        why={why("lgd-ltv")}
        table={
          <table>
            <thead><tr><th scope="col">Sample, updated LTV</th><th scope="col">Realised</th><th scope="col">Model</th><th scope="col">LTV benchmark</th></tr></thead>
            <tbody>
              {ltv.panels.flatMap((p) => p.rows.map((r) => (
                <tr key={`${p.label}-${r.bucket}`}><th scope="row">{p.label}, {r.bucket}</th><td>{pct(r.realised)}</td><td>{pct(r.model)}</td><td>{pct(r.benchmark)}</td></tr>
              )))}
            </tbody>
          </table>
        }
      >
        <div role="img" aria-label={ltv.alt}>
          {ltv.panels.map((p) => (
            <div key={p.label}>
              <h3 className="panel-title">{p.label}</h3>
              <ul className="pairs">
                {p.rows.filter((r) => r.bucket !== "no value" || r.realised !== null).map((r) => (
                  <li key={r.bucket}>
                    <span className="grade">{r.bucket}</span>
                    <span className="track" aria-hidden="true"><i className="predicted" style={{ width: `${r.modelWidth}%` }} /><i className="observed" style={{ width: `${r.realisedWidth}%` }} /></span>
                    <span className="values">{pct(r.model)} predicted, {pct(r.realised)} realised</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <p className="key-line"><i className="swatch predicted" /> two-stage model <i className="swatch observed" /> realised. Updated loan-to-value, percent.</p>
      </Figure>

      <Figure
        id="lgd-year"
        title={year.title}
        subtitle={year.subtitle}
        note="2013 is in no sample. Cure share counts every episode of the year, unfinished ones too. Source: Freddie Mac Single-Family Loan-Level Dataset, sample files."
        why={why("lgd-year")}
        table={
          <table>
            <thead><tr><th scope="col">Default year</th><th scope="col">Realised</th><th scope="col">Model</th><th scope="col">Cured</th></tr></thead>
            <tbody>
              {year.table.map((r) => (
                <tr key={r.year}><th scope="row">{r.year}</th><td>{pct(r.realised)}</td><td>{pct(r.model)}</td><td>{pct(r.cured)}</td></tr>
              ))}
            </tbody>
          </table>
        }
      >
        <div className="points" role="img" aria-label={year.alt}>
          {year.panels.map((p) => (
            <div key={p.key} className="points-var">
              <h3>{p.label}</h3>
              <ul className="bars">
                {p.rows.map((r) => (
                  <li key={r.year} className={r.downturn ? "worst" : undefined}>
                    <span>{r.year}</span>
                    <span className="track" aria-hidden="true"><i style={{ width: `${r.width}%` }} /></span>
                    <span>{pct(r.value)}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <p className="key-line">Bold: downturn years.</p>
      </Figure>
    </>
  );
}
