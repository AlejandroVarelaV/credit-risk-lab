// After `next build`: take Next's browser runtime out of the static export (it would hydrate the whole page on load) and add
// the loader that hydrates only the interactive charts, with Preact in the place of React.
import { readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import { build } from "esbuild";

const out = "out";
const result = await build({
  entryPoints: ["src/islands/loader.ts"],
  outdir: join(out, "islands"),
  bundle: true,
  splitting: true,
  format: "esm",
  minify: true,
  entryNames: "[name]-[hash]",
  chunkNames: "[name]-[hash]",
  alias: { react: "preact/compat", "react-dom": "preact/compat" },
  jsx: "automatic",
  jsxImportSource: "preact",
  target: "es2022",
  define: { "process.env.NODE_ENV": '"production"' },
  metafile: true,
});
const loader = Object.entries(result.metafile.outputs).find(([, o]) => o.entryPoint === "src/islands/loader.ts")[0];
const tag = `<script type="module" src="/${relative(out, loader)}"></script>`;

const walk = (dir) => readdirSync(dir).flatMap((n) => (statSync(join(dir, n)).isDirectory() ? walk(join(dir, n)) : [join(dir, n)]));
for (const path of walk(out)) {
  const name = relative(out, path);
  // Next's scripts, build manifests and page payloads are fetched by its runtime only
  if ((name.startsWith("_next/") && name.endsWith(".js")) || (name.endsWith(".txt") && !name.startsWith("licenses/") && name !== "robots.txt")) {
    rmSync(path);
  } else if (name.endsWith(".html")) {
    let html = readFileSync(path, "utf8")
      .replace(/<script(?![^>]*type="application\/json")[^>]*>[\s\S]*?<\/script>/g, "")
      .replace(/<link[^>]*as="script"[^>]*>/g, "");
    // the summary and the data page hold islands; the models page is static
    if (["index.html", "data/index.html"].includes(name) && !html.includes("data-island=")) throw new Error(`no island in ${name}`);
    if (html.includes("data-island=")) html = html.replace("</body>", `${tag}</body>`);
    writeFileSync(path, html);
  }
}
for (const dir of readdirSync(join(out, "_next", "static"))) {
  const path = join(out, "_next", "static", dir);
  if (!walk(path).length) rmSync(path, { recursive: true });
}
for (const dir of ["_not-found"]) rmSync(join(out, dir), { recursive: true, force: true });
console.log(`islands: ${walk(join(out, "islands")).length} files, Next runtime removed`);
