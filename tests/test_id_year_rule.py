"""The id_year_matches_vintage SQL, run on tiny in-memory tables with made-up identifiers."""
import datetime as dt

import duckdb
import jinja2
import pytest

from crl import config

SQL = (config.ROOT / "dbt" / "tests" / "id_year_matches_vintage.sql").read_text()
EXCEPTIONS = [{"vintage": 2008, "expected_mismatches": 1}]


def broken(orig, perf=None, exceptions=EXCEPTIONS):
    con = duckdb.connect()
    con.execute("create table stg_orig(loan_id varchar, vintage int, id_year_matches_vintage bool, first_payment_date date)")
    con.execute("create table stg_perf(loan_id varchar, vintage int)")
    for loan, vintage, first_year in orig:
        con.execute("insert into stg_orig values (?,?,?,?)", [loan, vintage, int(loan[1:3]) == vintage % 100, dt.date(first_year, 3, 1)])
    for loan, vintage in perf if perf is not None else [(o[0], o[1]) for o in orig]:
        con.execute("insert into stg_perf values (?,?)", [loan, vintage])
    sql = jinja2.Template(SQL).render(ref=lambda name: name, var=lambda name, default=None: exceptions)
    return sorted({r[0] for r in con.execute(sql).fetchall()})


OK = ("X08-ok", 2008, 2008)
ODD = ("X09-odd", 2008, 2009)


def test_the_listed_count_passes():
    assert broken([OK, ODD]) == []


@pytest.mark.parametrize("orig", [[OK], [OK, ODD, ("X09-second", 2008, 2009)]], ids=["none", "two"])
def test_any_other_count_fails(orig):
    assert "orig: mismatch count" in broken(orig)


def test_a_mismatch_in_an_unlisted_vintage_fails():
    assert "orig: mismatch count" in broken([OK, ODD, ("X09-other", 2007, 2009)])


def test_first_payment_year_must_equal_identifier_year():
    assert "orig: first payment year differs from identifier year" in broken([OK, ("X09-odd", 2008, 2008)])


def test_perf_only_mismatch_fails():
    assert "perf: unaccepted mismatch" in broken([OK, ODD], perf=[("X09-ghost", 2008)])


def test_no_exceptions_means_no_mismatch():
    assert broken([OK], exceptions=[]) == []
    assert "orig: mismatch count" in broken([OK, ODD], exceptions=[])
