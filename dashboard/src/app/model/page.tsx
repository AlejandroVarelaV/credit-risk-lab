import type { Metadata } from "next";
import LgdModel from "@/components/LgdModel";
import PdModel from "@/components/PdModel";
import { SiteFooter, SiteHeader } from "@/components/Site";
import { definitions } from "@/lib/data";

export const metadata: Metadata = {
  title: "Models: PD and LGD",
  description: "A scorecard and a gradient-boosted challenger for the probability of default, a two-stage model for loss given default, each checked on later loans.",
  alternates: { canonical: "/model" },
};

export default function Page() {
  const pdIntro = `A scorecard and a gradient-boosted challenger estimate the chance that a loan defaults within the next ${definitions.pd_horizon_months} months. Both are fitted on older loans and checked on later ones that they never saw.`;
  const lgdIntro = "Loss given default is the share of the balance never recovered. A two-stage model estimates first whether a default loses money at all, then how much, and is checked on later defaults that it never saw.";
  return (
    <>
      <SiteHeader current="/model" lead="The models behind the provision: default probability and loss given default, checked out of time." />
      <main>
        <section aria-labelledby="report-title">
          <h2 id="report-title">Validation report</h2>
          <p>The full validation of the PD, LGD and ECL models, with the limitations and the model risk findings, is a PDF of the same numbers.</p>
          <p><a href="/validation_report.pdf">Read the validation report (PDF)</a></p>
        </section>

        <section className="phase" aria-labelledby="pd-title">
          <p className="badge">Phase 2</p>
          <h2 id="pd-title">PD model</h2>
          <p>{pdIntro}</p>
        </section>
        <PdModel />

        <section className="phase" aria-labelledby="lgd-title">
          <p className="badge">Phase 3</p>
          <h2 id="lgd-title">LGD model</h2>
          <p>{lgdIntro}</p>
        </section>
        <LgdModel />
      </main>
      <SiteFooter />
    </>
  );
}
