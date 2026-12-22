import Island from "@/components/Island";
import Scenarios from "@/components/Scenarios";
import { SiteFooter, SiteHeader } from "@/components/Site";
import Waterfall from "@/components/Waterfall";
import roadmap from "@/config/roadmap.json";
import { eclGrid, eclHeadline, eclWaterfall, eclWhy, int, usd } from "@/lib/data";

export default function Page() {
  const k = eclHeadline();
  const wf = eclWaterfall();
  const grid = eclGrid();
  return (
    <>
      <SiteHeader current="/" lead="Tested credit risk modelling on US mortgage data: from raw loan files to an IFRS 9 expected credit loss." />
      <main className="exec">
        <section className="kpis" aria-label="Headline numbers">
          <div>
            <p className="value">{usd(k.weighted)}</p>
            <p>probability-weighted expected credit loss at 31 December 2018</p>
          </div>
          <div>
            <p className="value">{k.coverage.toFixed(2)}%</p>
            <p>coverage: ECL over the {usd(k.ead, 0)} balance</p>
          </div>
          <div>
            <p className="label">Stage mix, by balance</p>
            <ul className="mix">
              {k.stages.map((s) => (
                <li key={s.stage}><b>Stage {s.stage}</b> {s.share.toFixed(1)}% <span>({int(s.loans ?? 0)} loans)</span></li>
              ))}
            </ul>
          </div>
          <div>
            <p className="label">Scenario weights</p>
            <ul className="mix">
              {k.scenarios.map((s) => <li key={s.key}><b>{s.name}</b> {s.weight.toFixed(0)}% <span>({usd(s.ecl)})</span></li>)}
            </ul>
          </div>
        </section>

        <div className="exec-grid">
          <section className="figure" id="waterfall" aria-labelledby="waterfall-title">
            <h2 id="waterfall-title">{wf.title}</h2>
            <p className="subtitle">{wf.subtitle}</p>
            <Waterfall steps={wf.steps} alt={wf.alt} />
            <p className="why"><b>Why:</b> {eclWhy("ecl-waterfall")}</p>
          </section>

          <section className="figure" id="what-if" aria-labelledby="what-if-title">
            <h2 id="what-if-title">What if the economy were worse?</h2>
            <p className="subtitle">Move the sliders: every cell of the grid is a full ECL run with the three scenarios shifted by the shock.</p>
            <Island name="grid" component={Scenarios} props={{ unemployment: grid.unemployment, hpi: grid.hpi, weighted: grid.weighted, ead: grid.ead, centre: grid.centre }} />
            <p className="why"><b>Why:</b> {eclWhy("ecl-grid")}</p>
          </section>
        </div>

        <nav className="next" aria-label="More">
          <a href="/model">Models: PD and LGD, and the validation report</a>
          <a href="/data">Data: how the loans behaved</a>
          <a href="/validation_report.pdf">Validation report (PDF)</a>
        </nav>
        <p className="note">Roadmap: {roadmap.done.map((r) => r.name).join(", ")}: all done.</p>
      </main>
      <SiteFooter />
    </>
  );
}
