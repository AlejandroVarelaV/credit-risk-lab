// Static server for the exported folder, with gzip as a CDN would serve it. Local tests and audits only.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize, resolve, sep } from "node:path";
import { gzipSync } from "node:zlib";

const root = resolve(process.argv[2] ?? "out");
const port = Number(process.argv[3] ?? 4173);
const types = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
  ".txt": "text/plain; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".pdf": "application/pdf",
};

createServer(async (req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname));
  const file = join(root, path.endsWith("/") ? `${path}index.html` : path);
  try {
    if (!file.startsWith(root + sep)) throw new Error("outside root");
    const body = await readFile(file);
    const ext = extname(file);
    const headers = { "content-type": types[ext] ?? "application/octet-stream" };
    if (path.startsWith("/_next/static/")) headers["cache-control"] = "public, max-age=31536000, immutable";
    const zip = [".html", ".js", ".css", ".txt", ".svg"].includes(ext) && /gzip/.test(req.headers["accept-encoding"] ?? "");
    if (zip) headers["content-encoding"] = "gzip";
    res.writeHead(200, headers).end(zip ? gzipSync(body) : body);
  } catch {
    res.writeHead(404, { "content-type": "text/plain" }).end("not found");
  }
}).listen(port, "127.0.0.1");
