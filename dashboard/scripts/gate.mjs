// Publication gate: every exported file must be on the allowlist and hold nothing that looks like a loan identifier;
// gitleaks must find nothing.  node scripts/gate.mjs <folder> [--no-gitleaks]
import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";

export const ALLOWED = [
  /^(index|404|_not-found)\.html$/,
  /^404\/index\.html$/,
  /^_not-found\/index\.html$/,
  /^(index|404|_not-found|__next\.[\w$.-]+)\.txt$/,
  /^_not-found\/(index|__next\.[\w$.\/-]+)\.txt$/,
  /^_next\/static\/[\w~.\/-]+\.(js|css|woff2)$/,
  /^_next\/static\/media\/icon\.[\w~.-]+\.svg$/,
  /^_next\/static\/[\w-]+\/_(build|ssg|clientMiddleware)Manifest\.js$/,
  /^licenses\/[\w-]+-OFL\.txt$/,
  /^(og\.png|icon\.svg|robots\.txt)$/,
];
// PYYQnXXXXXXX: product letter, origination year, quarter, sequence number
export const LOAN_ID = /(?<![A-Za-z0-9])[A-Z]\d{2}Q[1-4]\d{5,}(?![A-Za-z0-9])/;

export function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

export function problems(dir) {
  const found = files(dir);
  const out = [];
  for (const path of found) {
    const name = relative(dir, path).split(sep).join("/");
    if (!ALLOWED.some((rule) => rule.test(name))) out.push(`not on the allowlist: ${name}`);
    // report the file only: the matched text is never printed
    if (LOAN_ID.test(readFileSync(path).toString("latin1")) || LOAN_ID.test(name)) out.push(`looks like a loan identifier in: ${name}`);
  }
  return { out, found };
}

if (process.argv[1] === import.meta.filename) {
  const dir = process.argv[2] ?? "out";
  const { out, found } = problems(dir);
  for (const path of found.map((p) => relative(dir, p)).sort()) console.log(`  ${path}`);
  console.log(`${found.length} files checked`);
  if (out.length) {
    console.error(out.join("\n"));
    process.exit(1);
  }
  console.log("allowlist: ok\nloan identifier pattern: 0 matches");
  if (!process.argv.includes("--no-gitleaks")) execFileSync("gitleaks", ["detect", "--no-git", "--source", dir, "--verbose"], { stdio: "inherit" });
}
