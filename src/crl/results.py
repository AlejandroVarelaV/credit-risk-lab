"""Read numbers from the generated result files. README and explanation page take every figure from here."""
from __future__ import annotations

import json

from crl import config, publish

JSON_DIR = config.ROOT / "reports" / "json"
HIDDEN = {"<30": "fewer than 30", "s": "(hidden)"}


class Pub:
    def __init__(self, name: str) -> None:
        self.data = json.loads((JSON_DIR / f"{name}.json").read_text())

    def n(self, cid: str) -> str:
        c = self.data["cells"][cid]
        return HIDDEN[c["m"]] if c["m"] else f"{c['v']:,}"

    def pct(self, num: str, den: str, digits: int = 1) -> str:
        a, b = self.data["cells"][num], self.data["cells"][den]
        return "(hidden)" if a["m"] or b["m"] or not b["v"] else f"{100.0 * a['v'] / b['v']:.{digits}f}%"

    def table(self, title_start: str) -> dict:
        return next(t for t in self.data["tables"] if t["title"].startswith(title_start))

    def text(self, cell) -> str:
        return publish.text(self.data, cell)
