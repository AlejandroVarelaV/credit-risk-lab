import Curves from "@/components/Curves";
import Figure from "@/components/Figure";
import Island from "@/components/Island";
import { SiteFooter, SiteHeader } from "@/components/Site";
import TileMap from "@/components/TileMap";
import type { Metadata } from "next";
import {
  MARK, STATE_LABEL, STATE_SHORT, curves, definitions, headlines, highestStates, howBuilt, int, pct, project, rollRates, shade, stateMap, theme, vintageTable, why,
} from "@/lib/data";
import { pointAt } from "@/lib/point";

export const metadata: Metadata = {
  title: "Data: default behaviour of the loans",
  description: "How the Freddie Mac loans behaved: cumulative default by vintage, the states, roll rates between delinquency states and default rates by vintage.",
  alternates: { canonical: "/data" },
};

export default function Page() {
  const c = curves();
  const map = stateMap();
  const roll = rollRates();
  const table = vintageTable();
  const tableMonths = [12, c.horizon, 60, 120];

  return (
    <>
      <SiteHeader current="/data" lead="How the loans behaved: the default patterns that the models learn from." />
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

        <section aria-labelledby="built-title">
          <h2 id="built-title">How this was built</h2>
          <ul>{howBuilt().map((t) => <li key={t}>{t}</li>)}</ul>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
