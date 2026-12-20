// The font and library licences travel with the exported site.
import { copyFileSync, mkdirSync } from "node:fs";

mkdirSync("public/licenses", { recursive: true });
for (const font of ["inter-tight", "source-sans-3"]) {
  copyFileSync(`node_modules/@fontsource-variable/${font}/LICENSE`, `public/licenses/${font}-OFL.txt`);
}
copyFileSync("node_modules/preact/LICENSE", "public/licenses/preact-MIT.txt");
