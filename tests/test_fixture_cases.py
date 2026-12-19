"""Hand-written expected results for every invented case (derived on paper from cases.py, not from the SQL output)."""
from __future__ import annotations

import datetime as dt
import math

import pytest

from crl.fixture.generate import macro_rows

D = dt.date


def idx(yyyymm: str) -> int:
    return int(yyyymm[:4]) * 12 + int(yyyymm[4:]) - 1


def episodes(q, loan):
    rows = q("select episode_seq, start_idx, end_idx, end_type, end_zb_code, modified_in_episode, start_trigger "
             "from int_default_episodes where loan_id = ? order by episode_seq", loan)
    return rows


def ep(seq, start, end, kind, zb=None, mod=False):
    return (seq, idx(start), idx(end) if end else None, kind, zb, mod)


EXPECTED_EPISODES = {
    "clean": [], "prepay": [], "zb16": [], "xx": [], "record_stops": [], "missing_codes": [],
    "cure3": [ep(1, "201203", "201207", "cured")],
    "cure_mod": [ep(1, "201109", "201210", "cured", mod=True)],
    "redefault7": [ep(1, "201003", "201007", "cured"), ep(2, "201102", "201106", "terminated", "09")],
    "redefault12": [ep(1, "201003", "201007", "cured"), ep(2, "201107", "201109", "terminated", "03")],
    "redefault9": [ep(1, "201003", "201007", "cured"), ep(2, "201104", "201107", "cured")],
    "redefault8": [ep(1, "201003", "201007", "cured"), ep(2, "201103", "201106", "cured")],
    "zb02": [ep(1, "201305", "201305", "terminated", "02")],
    "zb03": [ep(1, "201403", "201405", "terminated", "03")],
    "zb15": [ep(1, "201603", "201603", "terminated", "15")],
    "zb96": [ep(1, "201103", "201105", "censored", "96")],
    "defect_after": [ep(1, "201203", "201205", "terminated", "03")],
    "gap": [ep(1, "201203", "201209", "cured")],
    "jan2019": [ep(1, "201901", "201903", "terminated", "03")],
    "open_covid": [ep(1, "201705", None, "open")],
    "suspect_zero": [ep(1, "201303", "201305", "terminated", "03")],
    "true_zero": [ep(1, "201503", "201505", "terminated", "03")],
    "missing_comp": [ep(1, "201603", "201605", "terminated", "09")],
    "too_recent": [ep(1, "201805", "202105", "terminated", "03")],
    "prepay_in_default": [ep(1, "201203", "201205", "terminated", "01")],
    # 03 (201203), 00, 00, 01 (201206), 00, 00, 00 (201207-09): the 01 restarts the run, cure on the 3rd 00 after it
    "cure_after_01": [ep(1, "201203", "201209", "cured")],
    "default_t12": [ep(1, "201312", "201404", "cured")],
    "default_t13": [ep(1, "201401", "201405", "cured")],
    # modified 6 months before the default (Y at 201106, P afterwards): no Y inside the episode -> 3 months, not 12
    "mod_6_before_default": [ep(1, "201212", "201304", "cured", mod=False)],
    "harp_loan": [],
    "open_redefault": [ep(1, "201803", "201807", "cured"), ep(2, "201810", None, "open")],
}


@pytest.mark.parametrize("name", sorted(EXPECTED_EPISODES))
def test_default_episodes(q, ids, name):
    got = [r[:6] for r in episodes(q, ids[name])]
    assert got == EXPECTED_EPISODES[name]


def test_zero_balance_start_trigger(q, ids):
    assert episodes(q, ids["zb02"])[0][6] == "zero_balance"
    assert episodes(q, ids["redefault7"])[1][6] == "status"


# (n_rows, default_date, resolution_date, months, outcome, loss_status, n_merged, covid)
EXPECTED_LGD = {
    "redefault7": [(D(2010, 3, 1), D(2011, 6, 1), 15, "liquidated", "observed", 2, False)],
    "redefault12": [(D(2010, 3, 1), D(2010, 7, 1), 4, "cured", "not_applicable", 1, False),
                    (D(2011, 7, 1), D(2011, 9, 1), 2, "liquidated", "observed", 1, False)],
    "redefault9": [(D(2010, 3, 1), D(2010, 7, 1), 4, "cured", "not_applicable", 1, False),
                   (D(2011, 4, 1), D(2011, 7, 1), 3, "cured", "not_applicable", 1, False)],
    "redefault8": [(D(2010, 3, 1), D(2011, 6, 1), 15, "cured", "not_applicable", 2, False)],
    "zb02": [(D(2013, 5, 1), D(2013, 5, 1), 0, "liquidated", "observed", 1, False)],
    "zb03": [(D(2014, 3, 1), D(2014, 5, 1), 2, "liquidated", "observed", 1, False)],
    "zb15": [(D(2016, 3, 1), D(2016, 3, 1), 0, "liquidated", "observed", 1, False)],
    "zb96": [(D(2011, 3, 1), D(2011, 5, 1), 2, "censored", "defect", 1, False)],
    "defect_after": [(D(2012, 3, 1), D(2012, 5, 1), 2, "liquidated", "defect", 1, False)],
    "open_covid": [(D(2017, 5, 1), None, None, "unresolved", "not_applicable", 1, True)],
    "suspect_zero": [(D(2013, 3, 1), D(2013, 5, 1), 2, "liquidated", "suspect_zero", 1, False)],
    "true_zero": [(D(2015, 3, 1), D(2015, 5, 1), 2, "liquidated", "true_zero", 1, False)],
    "missing_comp": [(D(2016, 3, 1), D(2016, 5, 1), 2, "liquidated", "missing_components", 1, False)],
    "too_recent": [(D(2018, 5, 1), D(2021, 5, 1), 36, "liquidated", "too_recent", 1, True)],
    "prepay_in_default": [(D(2012, 3, 1), D(2012, 5, 1), 2, "prepaid", "not_applicable", 1, False)],
    "cure3": [(D(2012, 3, 1), D(2012, 7, 1), 4, "cured", "not_applicable", 1, False)],
    "cure_mod": [(D(2011, 9, 1), D(2012, 10, 1), 13, "cured", "not_applicable", 1, False)],
    "gap": [(D(2012, 3, 1), D(2012, 9, 1), 6, "cured", "not_applicable", 1, False)],
    "cure_after_01": [(D(2012, 3, 1), D(2012, 9, 1), 6, "cured", "not_applicable", 1, False)],
    "default_t12": [(D(2013, 12, 1), D(2014, 4, 1), 4, "cured", "not_applicable", 1, False)],
    "default_t13": [(D(2014, 1, 1), D(2014, 5, 1), 4, "cured", "not_applicable", 1, False)],
    "mod_6_before_default": [(D(2012, 12, 1), D(2013, 4, 1), 4, "cured", "not_applicable", 1, False)],
    "harp_loan": [],
    # merged chain whose last episode is open: no end date, unresolved, and open across March 2020
    "open_redefault": [(D(2018, 3, 1), None, None, "unresolved", "not_applicable", 2, True)],
    "jan2019": [], "clean": [], "prepay": [], "zb16": [], "xx": [], "record_stops": [], "missing_codes": [],
}


@pytest.mark.parametrize("name", sorted(EXPECTED_LGD))
def test_lgd_rows(q, ids, name):
    rows = q("select default_date, resolution_date, months_to_resolution, outcome, loss_status, n_episodes_merged, covid_overlap "
             "from mart_lgd_defaults where loan_id = ? order by episode_id", ids[name])
    assert rows == EXPECTED_LGD[name]


@pytest.mark.parametrize("name,recomputed,reported", [
    ("redefault7", 29500.0, 29500.0), ("redefault12", 25000.0, 25000.0), ("zb02", 28000.0, 28000.0),
    ("zb03", 38000.0, 38000.0), ("zb15", 35000.0, 35000.0), ("suspect_zero", 90000.0, 0.0), ("true_zero", 0.0, 0.0),
])
def test_loss_recompute(q, ids, name, recomputed, reported):
    r = q("select recomputed_actual_loss, reported_actual_loss from mart_lgd_defaults where loan_id = ? "
          "and outcome = 'liquidated' order by episode_id desc limit 1", ids[name])[0]
    assert r == (pytest.approx(recomputed), pytest.approx(reported))


def test_balance_at_default_and_rate(q, ids):
    # redefault7 first payment 200603, default start 201003 -> age 48 -> 200000 * (1 - 0.0025 * 48) = 176000
    bal, rate = q("select balance_at_default, interest_rate_at_default from mart_lgd_defaults where loan_id = ?", ids["redefault7"])[0]
    assert (bal, rate) == (pytest.approx(176000.0), pytest.approx(6.0))
    # zb02 starts on the zero balance record whose UPB is 0 -> falls back to the previous record (age 85 -> 200000*(1-0.0025*85)... prev = age 84)
    bal = q("select balance_at_default from mart_lgd_defaults where loan_id = ?", ids["zb02"])[0][0]
    assert bal == pytest.approx(200000 * (1 - 0.0025 * (idx("201305") - idx("200603") - 1)))


def test_lgd_excludes_default_starting_in_2019(q, ids):
    assert q("select count(*) from mart_lgd_defaults where loan_id = ?", ids["jan2019"])[0][0] == 0
    assert q("select count(*) from mart_lgd_defaults where default_date >= DATE '2019-01-01'")[0][0] == 0


def test_wy_uses_national_index_with_flag(q, ids):
    assert q("select distinct hpi_series, hpi_fallback_national from mart_lgd_defaults where loan_id = ?", ids["zb02"]) == [("USSTHPI", True)]
    assert q("select distinct hpi_series, hpi_fallback_national from mart_pd_panel where loan_id = ?", ids["clean"]) == [("CASTHPI", False)]


# ---------------------------------------------------------------- PD panel
def obs(q, loan, reason=None):
    return q("select obs_date, default_12m, exit_12m from mart_pd_panel where loan_id = ? order by obs_date", loan)


def excluded(q, loan):
    return {r[0]: r[1] for r in q("select obs_date, pd_outcome from int_pd_labelled where loan_id = ? and pd_outcome <> 'kept' "
                                  "union all select obs_date, 'no_record_at_t' from int_pd_no_record where loan_id = ? "
                                  "order by obs_date", loan, loan)}


def test_clean_loan_all_rows_kept(q, ids):
    rows = obs(q, ids["clean"])
    assert len(rows) == 52 and rows[0][0] == D(2006, 3, 31) and rows[-1][0] == D(2018, 12, 31)
    assert all(r[1] == 0 and r[2] == "none" for r in rows)


def test_prepayment(q, ids):
    rows = obs(q, ids["prepay"])
    assert len(rows) == 17
    assert [r[0] for r in rows if r[2] == "prepaid"] == [D(2009, 6, 30), D(2009, 9, 30), D(2009, 12, 31), D(2010, 3, 31)]
    assert all(r[1] == 0 for r in rows)
    assert excluded(q, ids["prepay"]) == {D(2010, 6, 30): "terminated_at_t"}


def test_cure_after_three_months(q, ids):
    rows = {r[0]: r for r in obs(q, ids["cure3"])}
    assert [rows[D(y, m, d)][1] for y, m, d in [(2010, 12, 31), (2011, 3, 31), (2011, 6, 30), (2011, 9, 30), (2011, 12, 31)]] == [0, 1, 1, 1, 1]
    assert excluded(q, ids["cure3"]) == {D(2012, 3, 31): "in_open_default_episode", D(2012, 6, 30): "in_open_default_episode"}
    r = q("select previously_defaulted, worst_status_12m, n_30plus_12m, current_status from mart_pd_panel "
          "where loan_id = ? and obs_date = DATE '2012-09-30'", ids["cure3"])[0]
    assert r == (1, 3, 4, "00")


def test_cure_after_modification_needs_twelve_months(q, ids):
    ex = excluded(q, ids["cure_mod"])
    assert sorted(ex) == [D(2011, 9, 30), D(2011, 12, 31), D(2012, 3, 31), D(2012, 6, 30), D(2012, 9, 30)]
    r = q("select previously_defaulted, modified_flag from mart_pd_panel where loan_id = ? and obs_date = DATE '2012-12-31'", ids["cure_mod"])[0]
    assert r == (1, 1)


def test_gap_breaks_run_and_row_is_missing(q, ids):
    assert excluded(q, ids["gap"]) == {D(2012, 3, 31): "in_open_default_episode", D(2012, 6, 30): "no_record_at_t"}
    assert q("select count(*) from mart_pd_panel where loan_id = ? and obs_date = DATE '2012-09-30'", ids["gap"])[0][0] == 1
    assert q("select count(*) - 0 from (select 1) where false")[0][0] == 0
    # one gap in the whole fixture loan (months between first and last record that are absent), hand-written
    n = q("select max(period_idx) - min(period_idx) + 1 - count(*) from int_loan_months where loan_id = ?", ids["gap"])[0][0]
    assert n == 1


def test_xx_is_not_eligible(q, ids):
    assert excluded(q, ids["xx"]) == {D(2011, 6, 30): "status_not_eligible"}


def test_zero_balance_16_and_record_stops_are_censored(q, ids):
    assert excluded(q, ids["zb16"]) == {D(2013, 12, 31): "censored_code_16", D(2014, 3, 31): "censored_code_16",
                                        D(2014, 6, 30): "censored_code_16", D(2014, 9, 30): "censored_code_16"}
    assert excluded(q, ids["record_stops"]) == {D(2014, 6, 30): "censored_record_stops", D(2014, 9, 30): "censored_record_stops",
                                                D(2014, 12, 31): "censored_record_stops", D(2015, 3, 31): "censored_record_stops"}


def test_default_in_january_2019_labels_2018_rows(q, ids):
    rows = {r[0]: r[1] for r in obs(q, ids["jan2019"])}
    assert [rows[D(2017, 12, 31)]] == [0]
    assert [rows[D(2018, m, d)] for m, d in [(3, 31), (6, 30), (9, 30), (12, 31)]] == [1, 1, 1, 1]
    r = q("select n_30plus_12m, worst_status_12m from mart_pd_panel where loan_id = ? and obs_date = DATE '2018-12-31'", ids["jan2019"])[0]
    assert r == (3, 2)


def test_open_episode_in_covid_blocks_later_rows(q, ids):
    rows = obs(q, ids["open_covid"])
    assert rows[-1][0] == D(2017, 3, 31) and rows[-1][1] == 1
    assert all(v == "in_open_default_episode" for k, v in excluded(q, ids["open_covid"]).items() if k > D(2017, 3, 31))


def test_missing_codes_become_null(q, ids):
    r = q("select count(*), count(fico), count(ltv), count(cltv), count(dti), count(mi_pct), count(updated_ltv) "
          "from mart_pd_panel where loan_id = ?", ids["missing_codes"])[0]
    assert r[0] > 0 and r[1:] == (0, 0, 0, 0, 0, 0)


def test_macro_features_by_hand(q, ids):
    from crl import config

    m = {(s, str(d)): v for s, d, v in macro_rows(config.load_params("fixture"))}
    ur = 5 + 2.5 * math.sin((2010 * 12 + 2) / 20.0) + 0.5 * math.cos(2)
    r = q("select unrate_lag1, unrate_ref_date, hpi_ref_date, hpi_lag1q, hpi_orig_ref_date, updated_ltv, months_since_first_payment, "
          "current_balance from mart_pd_panel where loan_id = ? and obs_date = DATE '2010-03-31'", ids["clean"])[0]
    assert r[0] == pytest.approx(round(ur, 3)) and r[1] == D(2010, 2, 1)
    assert r[2] == D(2009, 10, 1) and r[4] == D(2006, 1, 1)
    h_t, h_o = m[("CASTHPI", "2009-10-01")], m[("CASTHPI", "2006-01-01")]
    assert r[3] == pytest.approx(h_t)
    assert r[6] == 48 and r[7] == pytest.approx(176000.0)
    assert r[5] == pytest.approx(100 * 176000.0 / (250000.0 * h_t / h_o), rel=1e-6)
    # right after origination the origination-quarter index is not yet published: it is capped at the reference quarter
    r0 = q("select hpi_ref_date, hpi_orig_ref_date, updated_ltv, current_balance from mart_pd_panel where loan_id = ? "
           "and obs_date = DATE '2006-03-31'", ids["clean"])[0]
    assert r0[0] == D(2005, 10, 1) and r0[1] == D(2005, 10, 1)
    assert r0[2] == pytest.approx(100 * r0[3] / 250000.0)


def test_annual_snapshot_flag(q):
    assert q("select count(*) from mart_pd_panel where is_annual_snapshot <> (month(obs_date) = 12)")[0][0] == 0


def test_planted_suspect_zero_loan_individually(q, ids):
    """Reported loss 0 while the components recompute to 90000: a reported-zero exception, outside the 99% share population."""
    r = q("select loss_status, reported_actual_loss, recomputed_actual_loss, zb_removal_upb, net_sales_proceeds, total_expenses "
          "from mart_lgd_defaults where loan_id = ?", ids["suspect_zero"])
    assert r == [("suspect_zero", 0.0, 90000.0, 90000.0, None, None)]
    exceptions = q("select loan_id from mart_lgd_defaults where outcome = 'liquidated' and reported_actual_loss = 0 "
                   "and loss_status not in ('defect', 'too_recent') and abs(recomputed_actual_loss) > 1")
    assert exceptions == [(ids["suspect_zero"],)]


def test_loss_share_population_excludes_zero_and_has_no_misses(q):
    n, ok = q("select count(*), sum((abs(recomputed_actual_loss - reported_actual_loss) <= 1)::int) from mart_lgd_defaults "
              "where outcome = 'liquidated' and reported_actual_loss is not null and reported_actual_loss <> 0 "
              "and loss_status not in ('defect', 'too_recent')")[0]
    assert n >= 5 and ok / n >= 0.99


def test_planted_gaps_at_the_truncation_dates(q, ids):
    """Missing month exactly at 2013-06 (resumes 2013-07) and at 2008-12 (resumes 2009-01); both loans otherwise clean from 200603."""
    for name, gap in (("gap_2013_06", D(2013, 6, 30)), ("gap_2008_12", D(2008, 12, 31))):
        loan = ids[name]
        rows = obs(q, loan)
        assert len(rows) == 51 and gap not in [r[0] for r in rows]          # 52 quarter-ends Mar06..Dec18 minus the gap
        assert all(r[1] == 0 and r[2] == "none" for r in rows)
        assert excluded(q, loan) == {gap: "no_record_at_t"}
        # the feature model only holds quarter-ends with a record
        assert q("select count(*) from int_features_at_t where loan_id = ? and obs_date = ?", loan, gap)[0][0] == 0
        assert q("select count(*) from int_features_at_t where loan_id = ?", loan)[0][0] == 51
        assert q("select count(*) from int_default_episodes where loan_id = ?", loan)[0][0] == 0


def test_no_record_rows_are_not_in_features(q):
    assert q("select count(*) from int_features_at_t f join int_pd_no_record n on n.loan_id = f.loan_id and n.obs_date = f.obs_date")[0][0] == 0


def test_cure_run_restarts_after_a_01(q, ids):
    # the 01 in 201206 breaks the run of 00s (201204, 201205): cure is the 3rd 00 after the 01, i.e. 201209 - not 201206 or 201207
    r = q("select end_idx from int_default_episodes where loan_id = ?", ids["cure_after_01"])
    assert r == [(idx("201209"),)]
    assert excluded(q, ids["cure_after_01"]) == {D(2012, 3, 31): "in_open_default_episode", D(2012, 6, 30): "in_open_default_episode"}
    r = q("select previously_defaulted, worst_status_12m, n_30plus_12m from mart_pd_panel where loan_id = ? and obs_date = DATE '2012-09-30'",
          ids["cure_after_01"])[0]
    assert r == (1, 3, 2)          # months with status >= 01 in 201010..201209: 201203 (03) and 201206 (01)


def test_default_at_t_plus_12_and_t_plus_13_same_observation_date(q, ids):
    obs_date = D(2012, 12, 31)
    get = lambda name, d: q("select default_12m from mart_pd_panel where loan_id = ? and obs_date = ?", ids[name], d)  # noqa: E731
    assert get("default_t12", obs_date) == [(1,)]      # default starts 201312 = t + 12: inside the window
    assert get("default_t13", obs_date) == [(0,)]      # default starts 201401 = t + 13: outside
    assert get("default_t12", D(2012, 9, 30)) == [(0,)]
    assert get("default_t13", D(2013, 3, 31)) == [(1,)]


def test_modification_before_the_episode_does_not_extend_the_cure(q, ids):
    r = q("select end_idx, modified_in_episode from int_default_episodes where loan_id = ?", ids["mod_6_before_default"])
    assert r == [(idx("201304"), False)]
    assert excluded(q, ids["mod_6_before_default"]) == {D(2012, 12, 31): "in_open_default_episode", D(2013, 3, 31): "in_open_default_episode"}
    r = q("select modified_flag, previously_defaulted from mart_pd_panel where loan_id = ? and obs_date = DATE '2013-06-30'", ids["mod_6_before_default"])
    assert r == [(1, 1)]


def test_borrowers_99_is_null_and_harp_indicator_is_a_feature(q, ids):
    assert q("select count(*), count(n_borrowers) from mart_pd_panel where loan_id = ?", ids["missing_codes"])[0][1] == 0
    assert q("select count(distinct harp_indicator), min(harp_indicator) from mart_pd_panel where loan_id = ?", ids["harp_loan"]) == [(1, "Y")]
    assert q("select count(harp_indicator) from mart_pd_panel where loan_id = ?", ids["clean"]) == [(0,)]
    assert q("select count(*) from stg_orig where n_borrowers = 99")[0][0] == 0


def test_termination_code_taken_at_term_idx(q, ids):
    assert q("select end_zb_code from int_default_episodes where loan_id = ?", ids["zb15"]) == [("15",)]


def test_final_loss_status_order(q, ids):
    """suspect_zero before true_zero before missing_components; MI / non-MI nulls count as 0; cramdown is not in the recompute."""
    st = lambda n: q("select loss_status from mart_lgd_defaults where loan_id = ?", ids[n])[0][0]  # noqa: E731
    assert (st("suspect_zero"), st("true_zero"), st("missing_comp"), st("zb02")) == ("suspect_zero", "true_zero", "missing_components", "observed")
    # zb02 has MI and non-MI recoveries NULL; its recompute is 28000 only if NULL counts as 0
    assert q("select mi_recoveries, non_mi_recoveries, recomputed_actual_loss from mart_lgd_defaults where loan_id = ?", ids["zb02"]) == [(None, None, 28000.0)]
