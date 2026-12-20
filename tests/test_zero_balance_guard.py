"""no_record_after_zero_balance must fail on a copy of the fixture that holds a loan with a record after its zero balance month."""
import duckdb

from crl import dbt_run
from crl.fixture.build import build_dbt, copy_data
from crl.fixture.cases import case_ids

GHOST = "F06Q19999999"  # made-up identifier, not used by the fixture generator
TEST = "no_record_after_zero_balance"


def _run_test(root):
    return dbt_run.run_dbt(["test", "--select", TEST], "fixture", data_dir=root, db=root / "crl.duckdb", check=False)


def _add_loan_with_trailing_record(root) -> None:
    """A copy of the prepaid case under a new identifier, plus one more monthly record after the zero balance month."""
    source = case_ids()["prepay"]
    con = duckdb.connect()
    for kind in ("orig", "perf"):
        f = root / "parquet" / kind / "vintage=2006" / "data.parquet"
        rows = f"select * from read_parquet('{f}', hive_partitioning=false)"
        ghost = f"select * replace ('{GHOST}' as loan_id) from ({rows}) where loan_id = '{source}'"
        parts = [rows, ghost]
        if kind == "perf":
            parts.append(f"select * replace ('201007' as period, null as zb_code) from ({ghost}) where zb_code is not null")
        tmp = f.with_suffix(".tmp")
        con.execute(f"copy ({' union all '.join(parts)}) to '{tmp}' (format parquet)")
        tmp.replace(f)
    con.close()


def test_guard_passes_on_the_fixture(fx):
    assert _run_test(fx).returncode == 0


def test_guard_fails_on_a_copy_with_a_record_after_zero_balance(fx, tmp_path):
    root = copy_data(fx, tmp_path / "broken")
    build_dbt(root, select=["--select", "staging"])
    assert _run_test(root).returncode == 0, "the untouched copy must pass"
    _add_loan_with_trailing_record(root)
    res = _run_test(root)
    print(res.stdout[-900:])
    assert res.returncode == 1 and "Got 1 result" in res.stdout and TEST in res.stdout
    assert "F06Q1" not in res.stdout, "no identifier in the output"
