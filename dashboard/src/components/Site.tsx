import Link from "next/link";
import { TitleStars } from "@/components/Stars";
import roadmap from "@/config/roadmap.json";
import { definitions, project } from "@/lib/data";

const PAGES = [{ href: "/", name: "Summary" }, { href: "/model", name: "Models" }, { href: "/data", name: "Data" }];

export function SiteHeader({ current, lead }: { current: string; lead: string }) {
  return (
    <header>
      <div className="masthead">
        <TitleStars />
        <p className="badge">{roadmap.version}</p>
        <h1>Credit Risk Lab</h1>
      </div>
      <p className="lead">{lead}</p>
      <nav aria-label="Pages">
        {PAGES.map((p) => <Link key={p.href} href={p.href} aria-current={p.href === current ? "page" : undefined}>{p.name}</Link>)}
        <a href="https://alejandro-varela.vercel.app/">By Alejandro Varela</a>
      </nav>
    </header>
  );
}

export function SiteFooter() {
  const built = new Date().toISOString().slice(0, 10);
  return (
    <footer>
      <p>Source: Freddie Mac Single-Family Loan-Level Dataset, sample files, {project.data_release}. Noncommercial use. Scenarios: Board of Governors of the Federal Reserve System, 2019 supervisory scenarios.</p>
      <p>No loan-level data is published: this site holds aggregates only, none under {definitions.min_cell} loans.</p>
      <p>Built {built}. Fonts: <a href="/licenses/inter-tight-OFL.txt">Inter Tight</a> and <a href="/licenses/source-sans-3-OFL.txt">Source Sans 3</a>, SIL Open Font License.</p>
    </footer>
  );
}
