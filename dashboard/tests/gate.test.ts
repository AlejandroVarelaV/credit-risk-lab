import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { problems } from "../scripts/gate.mjs";

let dir = "";
beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "gate-"));
  mkdirSync(join(dir, "islands"), { recursive: true });
  mkdirSync(join(dir, "_next", "static", "chunks"), { recursive: true });
  writeFileSync(join(dir, "index.html"), "<p>ok</p>");
});
afterEach(() => rmSync(dir, { recursive: true, force: true }));

describe("publication gate", () => {
  it("accepts a clean export", () => {
    writeFileSync(join(dir, "islands", "loader-A1B2.js"), "1");
    expect(problems(dir).out).toEqual([]);
  });

  it.each(["data.csv", "loans.parquet", "cumulative_default.json", "AGENTS.md", ".env", "_next/static/chunks/a.js.map", "_next/static/chunks/runtime.js", "index.txt"])("rejects %s", (name) => {
    writeFileSync(join(dir, name), "x");
    expect(problems(dir).out).toEqual([`not on the allowlist: ${name}`]);
  });

  it("accepts the three pages and the validation report, and nothing else beside them", () => {
    mkdirSync(join(dir, "model"));
    mkdirSync(join(dir, "data"));
    writeFileSync(join(dir, "model", "index.html"), "<p>ok</p>");
    writeFileSync(join(dir, "data", "index.html"), "<p>ok</p>");
    writeFileSync(join(dir, "validation_report.pdf"), "%PDF");
    expect(problems(dir).out).toEqual([]);
    writeFileSync(join(dir, "model", "loans.csv"), "x");
    expect(problems(dir).out).toEqual(["not on the allowlist: model/loans.csv"]);
  });

  it("rejects something shaped like a loan identifier without printing it", () => {
    const made = ["F", "09", "Q1", "0".repeat(7)].join(""); // built here so that no identifier is written in the repository
    writeFileSync(join(dir, "index.html"), `<p>${made}</p>`);
    const { out } = problems(dir);
    expect(out).toEqual(["looks like a loan identifier in: index.html"]);
  });
});
