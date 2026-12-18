"""Layout config versus the documents (when present locally), and ingest behaviour on the fixture."""
from __future__ import annotations

import re
import zipfile

import duckdb
import pytest

from crl import config
from ingest.ingest import ingest_vintage

DOCS = config.ROOT / "data" / "raw" / "docs"


def test_layout_field_counts_and_unique_names():
    lay = config.load_layout()
    assert (len(lay["orig"]), len(lay["perf"])) == (31, 35) == (lay["orig_fields"], lay["perf_fields"])
    for k in ("orig", "perf"):
        assert [f["pos"] for f in lay[k]] == list(range(1, len(lay[k]) + 1))
        assert len({f["name"] for f in lay[k]}) == len(lay[k])


@pytest.mark.skipif(not (DOCS / "file_headers_july_2026.zip").exists(), reason="Freddie Mac documents not present")
def test_layout_matches_header_files(tmp_path):
    lay = config.load_layout()
    with zipfile.ZipFile(DOCS / "file_headers_july_2026.zip") as z:
        z.extractall(tmp_path)
    def norm(s):
        return re.sub(r"[^A-Z0-9%/()+.-]", "", s.upper().replace("®", ""))
    for kind, fname in (("orig", "origination_data_file_header.txt"), ("perf", "performance_data_file_header.txt")):
        header = (tmp_path / fname).read_text().strip().split("|")
        assert [norm(h) for h in header] == [norm(f["doc_name"]) for f in lay[kind]], kind


def test_ingest_row_counts_and_unique_loans(fx):
    import json

    man = json.loads((fx / "fixture_manifest.json").read_text())
    con = duckdb.connect()
    for v, c in man["counts"].items():
        o = con.execute(f"select count(*), count(distinct loan_id) from read_parquet('{fx}/parquet/orig/vintage={v}/data.parquet')").fetchone()
        p = con.execute(f"select count(*) from read_parquet('{fx}/parquet/perf/vintage={v}/data.parquet')").fetchone()[0]
        assert o == (c["orig"], c["orig"]) and p == c["perf"]
    assert not list((fx / "tmp").glob("ingest_*")), "temporary text files must be deleted"


def test_ingest_error_does_not_echo_raw_values(tmp_path):
    root = tmp_path / "bad"
    (root / "raw").mkdir(parents=True)
    with zipfile.ZipFile(root / "raw" / "sample_2006.zip", "w") as z:
        z.writestr("sample_orig_2006.txt", "SECRETVALUE|only|three\n")
        z.writestr("sample_perf_2006.txt", "SECRETVALUE|x\n")
    with pytest.raises(Exception) as e:
        ingest_vintage("fixture", 2006, root)
    assert "SECRETVALUE" not in str(e.value) and "SECRETVALUE" not in repr(e.value)
    assert not list((root / "tmp").glob("ingest_*"))


def test_corrupt_numeric_value_fails_the_build_with_column_and_count_only(fx, tmp_path):
    """One corrupt UPB value in the performance file: ingest must fail, naming the column and the count, never the value."""
    root = tmp_path / "corrupt"
    (root / "raw").mkdir(parents=True)
    src = fx / "raw" / "sample_2006.zip"
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(root / "raw" / "sample_2006.zip", "w") as out:
        out.writestr("sample_orig_2006.txt", z.read("sample_orig_2006.txt"))
        lines = z.read("sample_perf_2006.txt").decode().splitlines()
        cols = lines[5].split("|")
        cols[2] = "CORRUPTVALUE"          # position 3 = Current Actual UPB
        lines[5] = "|".join(cols)
        out.writestr("sample_perf_2006.txt", "\n".join(lines) + "\n")
    with pytest.raises(ValueError) as e:
        ingest_vintage("fixture", 2006, root)
    msg = str(e.value)
    assert "upb=1" in msg and "CORRUPTVALUE" not in msg
    assert not (root / "parquet" / "perf" / "vintage=2006").exists(), "no partial output may be left behind"
    assert not list((root / "tmp").glob("ingest_*"))
