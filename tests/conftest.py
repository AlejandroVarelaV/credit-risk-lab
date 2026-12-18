"""Session fixtures: generate the synthetic fixture, ingest it, build the dbt project once."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from crl.fixture.build import build_fixture_root
from crl.fixture.cases import case_ids


@pytest.fixture(scope="session")
def fx(tmp_path_factory) -> Path:
    return build_fixture_root(tmp_path_factory.mktemp("fx_full"))


@pytest.fixture(scope="session")
def ids() -> dict[str, str]:
    return case_ids()


@pytest.fixture(scope="session")
def q(fx):
    def run(sql: str, *args):
        con = duckdb.connect(str(fx / "crl.duckdb"), read_only=True)
        try:
            return con.execute(sql, list(args)).fetchall()
        finally:
            con.close()
    return run
