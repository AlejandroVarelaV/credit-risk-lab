# Credit Risk Lab - Phase 1. PROFILE=real uses data/raw zips; PROFILE=fixture uses the synthetic fixture (no network).
PY      ?= .venv/bin/python
PROFILE ?= real
export PYTHONPATH := src:.

.PHONY: dashboard-data report checks readme fixture ingest macro dbt dbt-test test lint pytest figures explain all all-steps ci ci-pipeline negative-control clean-fixture

fixture:            ## synthetic, seeded fixture (raw zips + macro series) in data/fixture
	$(PY) -m crl.fixture.generate

ingest:             ## zip -> Parquet, one vintage at a time
	$(PY) -m ingest.ingest --profile $(PROFILE)

macro:              ## FRED pull (real); the fixture macro series are written by `make fixture` (never touches the network)
	@if [ "$(PROFILE)" = "real" ]; then $(PY) -m ingest.fred --profile real; else echo "fixture macro series already generated (no network)"; fi

dbt:                ## persisted models vintage by vintage, then views for all vintages
	$(PY) -m crl.dbt_run --profile $(PROFILE) --all-vintages --

dbt-test:           ## dbt tests on the complete marts
	$(PY) -m crl.dbt_run --profile $(PROFILE) -- test

lint:
	.venv/bin/ruff check .

test: lint pytest   ## ruff + pytest (fixture based)

report:             ## published tables with two-round suppression (reports/)
	$(PY) -m crl.phase1_checks --profile $(PROFILE)

figures:            ## chart and table data (suppressed) and dark/light SVG + PNG
	$(PY) -m crl.figure_data --profile $(PROFILE)
	$(PY) -m crl.project_data
	$(PY) -m crl.viz.charts

dashboard-data:     ## copy the published JSON the site is built from
	$(PY) -m crl.dashboard_data

checks:             ## real data: truncation and label tests on 2012, episode reference on every vintage
	$(PY) -m crl.real_checks all

readme:             ## README.md from the result files
	$(PY) -m crl.readme

explain:            ## local page reports/explained/phase1.html
	$(PY) -m crl.explain

all-steps: ingest macro dbt dbt-test checks report figures readme explain

all:                ## rebuild everything from the raw zips, recording peak memory and run time
	/usr/bin/time -v -o data/make_all.time $(MAKE) PROFILE=real all-steps

pytest:
	.venv/bin/pytest -q

ci-pipeline: PROFILE=fixture
ci-pipeline: fixture ingest macro dbt dbt-test

ci: lint pytest ci-pipeline   ## ruff + full pytest + the fixture pipeline; any failure fails the target (no network access)

negative-control:   ## the truncation test failing on a leaky copy of the dbt project
	.venv/bin/pytest -q -s tests/test_leakage.py -k negative
