import Curves from "@/components/Curves";
import Figure from "@/components/Figure";
import Island from "@/components/Island";
import LgdModel from "@/components/LgdModel";
import PdModel from "@/components/PdModel";
import TileMap from "@/components/TileMap";
import roadmap from "@/config/roadmap.json";
import {
  MARK, STATE_LABEL, STATE_SHORT, curves, definitions, headlines, highestStates, howBuilt, int, monthName, pct, project, rollRates, shade, stateMap, theme, vintageTable, why,
} from "@/lib/data";
import { pointAt } from "@/lib/point";

export default function Page() {
  const c = curves();
  const map = stateMap();
  const roll = rollRates();
  const table = vintageTable();
  const phases = roadmap.done.length + roadmap.planned.length;
  const built = new Date().toISOString().slice(0, 10);
  const pdIntro = `A scorecard and a gradient-boosted challenger estimate the chance that a loan defaults within the next ${definitions.pd_horizon_months} months. Both are fitted on older loans and checked on later ones that they never saw.`;
  const lgdIntro = "Loss given default is the share of the balance never recovered. A two-stage model estimates first whether a default loses money at all, then how much, and is checked on later defaults that it never saw.";
  const tableMonths = [12, c.horizon, 60, 120];

  return (
    <>
      <header>
        <p className="badge">In progress: Phase {roadmap.done.length} of {phases}</p>
        <h1>Credit Risk Lab</h1>
        <p className="lead">Tested credit risk modelling on US mortgage data, from raw loan files towards IFRS 9 loss estimates.</p>
        <p>By <a href="https://alejandro-varela.vercel.app/">Alejandro Varela</a></p>
      </header>
      <main>
        <section className="headlines" aria-label="Headline numbers">
          {headlines().map((h) => (
            <div key={h.value}>
              <p className="value">{h.value}</p>
              <p>{h.context}</p>
            </div>
          ))}
        </section>

        <Figure
          id="curves"
          title={c.title}
          subtitle={c.subtitle}
          note={c.note}
          why={why("curves")}
          table={
            <table>
              <thead>
                <tr>
                  <th scope="col">Vintage</th>
                  {tableMonths.map((m) => <th scope="col" key={m}>By month {m}</th>)}
                  <th scope="col">End of curve</th>
                </tr>
              </thead>
              <tbody>
                {c.series.map((s) => {
                  const end = s.points[s.points.length - 1];
                  return (
                    <tr key={s.vintage}>
                      <th scope="row">{s.vintage}</th>
                      {tableMonths.map((m) => {
                        const p = s.points.find((x) => x[0] === m) ?? (end && m <= end[0] ? pointAt(s.points, m) : null);
                        return <td key={m}>{p ? `${p[1].toFixed(2)}%${p[0] === m ? "" : ` (month ${p[0]})`}` : ""}</td>;
                      })}
                      <td>{end ? `${end[1].toFixed(2)}% (month ${end[0]})` : MARK}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          }
        >
          <Island
            name="curves"
            component={Curves}
            props={{
              alt: c.alt, series: c.series, maxMonth: c.maxMonth, maxRate: c.maxRate, horizon: c.horizon,
              xTicks: c.xTicks, yTicks: c.yTicks, colors: theme.series, faded: theme.faded,
            }}
          />
        </Figure>

        <Figure
          id="states"
          title={map.title}
          subtitle={map.subtitle}
          note={map.note}
          why={why("states")}
          table={
            <table>
              <thead>
                <tr><th scope="col">State</th><th scope="col">Loans</th><th scope="col">Defaulted within {map.horizon} months</th></tr>
              </thead>
              <tbody>
                {[...map.states].sort((a, b) => (b.rate ?? -1) - (a.rate ?? -1) || a.name.localeCompare(b.name)).map((s) => (
                  <tr key={s.code}>
                    <th scope="row">{s.name}</th>
                    <td>{s.loans === null ? MARK : int(s.loans)}</td>
                    <td>{pct(s.rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          }
        >
          <Island name="map" component={TileMap} props={{ alt: map.alt, states: map.states, horizon: map.horizon, min: definitions.min_cell }} />
          <div className="scale" aria-label={`Colour scale from 0% to ${pct(map.highest)}`} role="img">
            <span>0%</span>
            <i style={{ background: `linear-gradient(90deg, ${theme.panel}, ${theme.accent})` }} />
            <span>{pct(map.highest)}</span>
            <em />
            <span>{MARK} not shown</span>
          </div>
          <div className="top5">
            <h3>Highest 5</h3>
            <ol>
              {highestStates(map.states).map((s) => <li key={s.code}><span>{s.name}</span> <span>{pct(s.rate)}</span></li>)}
            </ol>
          </div>
        </Figure>

        <Figure
          id="rolls"
          title={roll.title}
          subtitle={roll.subtitle}
          note={roll.note}
          why={why("rolls")}
          table={
            <table>
              <thead>
                <tr><th scope="col">Period, starting state</th>{roll.to.map((t) => <th scope="col" key={t}>{STATE_LABEL[t]}</th>)}<th scope="col">Loan-months</th></tr>
              </thead>
              <tbody>
                {roll.panels.flatMap((p) => p.rows.map((r) => (
                  <tr key={`${p.period}-${r.from}`}>
                    <th scope="row">{p.period}, {STATE_LABEL[r.from]}</th>
                    {r.cells.map((x, i) => <td key={roll.to[i]}>{x.share === null ? MARK : `${pct(x.share)} (${x.count})`}</td>)}
                    <td>{r.total}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          }
        >
          <fieldset className="periods">
            <legend>Period</legend>
            {roll.panels.map((p, i) => (
              <label key={p.period}>
                <input type="radio" name="period" id={`period-${i}`} defaultChecked={i === 0} />
                {p.period}
              </label>
            ))}
          </fieldset>
          <div className="heatmaps" role="img" aria-label={roll.alt}>
            {roll.panels.map((p, i) => (
              <div key={p.period} className={`heatmap panel-${i}`}>
                <p className="period">{p.period}</p>
                <div className="heat-grid">
                  <span className="corner">from ↓ to →</span>
                  {roll.to.map((t) => <span key={t} className="head"><span className="long">{STATE_LABEL[t]}</span><span className="short">{STATE_SHORT[t]}</span></span>)}
                  {p.rows.map((r) => [
                    <span key={r.from} className="side"><span className="long">{STATE_LABEL[r.from]}</span><span className="short">{STATE_SHORT[r.from]}</span></span>,
                    ...r.cells.map((x, j) => (
                      <span key={`${r.from}-${roll.to[j]}`} className="heat" style={shade(x.share === null ? 0 : Math.sqrt(x.share / 100))}>
                        {x.share === null ? MARK : x.share > 0 && x.share < 0.05 ? "<0.1" : x.share.toFixed(1)}
                      </span>
                    )),
                  ])}
                </div>
              </div>
            ))}
          </div>
          <p className="key">d = days late, paid = prepaid, liq. = liquidated.</p>
        </Figure>

        <Figure
          id="vintages"
          title={table.title}
          subtitle={table.subtitle}
          note={table.note}
          why={why("vintages")}
          table={
            <table>
              <thead>
                <tr><th scope="col">Vintage</th><th scope="col">Loans</th><th scope="col">Defaulted</th><th scope="col">Rate</th></tr>
              </thead>
              <tbody>
                {table.rows.map((r) => (
                  <tr key={r.vintage}>
                    <th scope="row">{r.vintage}{r.restricted ? "*" : ""}</th>
                    <td>{r.loans}</td>
                    <td>{r.defaulted}</td>
                    <td>{pct(r.rate, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          }
        >
          <ul className="bars" aria-label={table.alt}>
            {table.rows.map((r) => (
              <li key={r.vintage} className={r.worst ? "worst" : undefined}>
                <span>{r.vintage}{r.restricted ? "*" : ""}</span>
                <span className="track" aria-hidden="true"><i style={{ width: `${r.rate === null ? 0 : (100 * r.rate) / table.highest}%` }} /></span>
                <span>{pct(r.rate, 2)}</span>
              </li>
            ))}
          </ul>
        </Figure>

        <section className="phase" aria-labelledby="pd-title">
          <p className="badge">Phase 2 of {phases}</p>
          <h2 id="pd-title">PD model</h2>
          <p>{pdIntro}</p>
        </section>
        <PdModel />

        <section className="phase" aria-labelledby="lgd-title">
          <p className="badge">Phase 3 of {phases}</p>
          <h2 id="lgd-title">LGD model</h2>
          <p>{lgdIntro}</p>
        </section>
        <LgdModel />

        <section aria-labelledby="built-title">
          <h2 id="built-title">How this was built</h2>
          <ul>{howBuilt().map((t) => <li key={t}>{t}</li>)}</ul>
        </section>

        <section aria-labelledby="roadmap-title">
          <h2 id="roadmap-title">Roadmap</h2>
          <ol className="roadmap">
            {roadmap.done.map((r) => <li key={r.name} className="done"><b>{r.name}</b><span>Done</span></li>)}
            {roadmap.planned.map((r) => <li key={r.name}><b>{r.name}</b><span>{monthName(r.month)}</span></li>)}
          </ol>
        </section>
      </main>
      <footer>
        <p>Source: Freddie Mac Single-Family Loan-Level Dataset, sample files, {project.data_release}. Noncommercial use.</p>
        <p>No loan-level data is published: this page holds aggregates only.</p>
        <p>Built {built}. Fonts: <a href="/licenses/inter-tight-OFL.txt">Inter Tight</a> and <a href="/licenses/source-sans-3-OFL.txt">Source Sans 3</a>, SIL Open Font License.</p>
      </footer>
    </>
  );
}
