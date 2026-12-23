# Credit Risk Lab - Phase 1. PROFILE=real uses data/raw zips; PROFILE=fixture uses the synthetic fixture (no network).
PY      ?= .venv/bin/python
PROFILE ?= real
export PYTHONPATH := src:.

.PHONY: ecl ecl-run ecl-figures ecl-report explain-ecl ecl-stage1 ecl-stage1-fixture lgd lgd-fixture lgd-figures explain-lgd pd pd-figures explain-pd pd-fixture dashboard-data report checks readme provenance fixture ingest macro dbt dbt-test test lint pytest figures explain all all-steps ci ci-pipeline negative-control clean-fixture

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

provenance:         ## reports/json/macro_provenance.json from the macro pull, when there is one
	$(PY) -m crl.publish

readme: provenance  ## README.md from the result files
	$(PY) -m crl.readme

explain:            ## local page reports/explained/phase1.html
	$(PY) -m crl.explain

all-steps: ingest macro dbt dbt-test checks report figures readme explain pd lgd ecl dashboard-data

all:                ## rebuild everything from the raw zips, recording peak memory and run time
	/usr/bin/time -v -o data/make_all.time $(MAKE) PROFILE=real all-steps

pytest:
	.venv/bin/pytest -q

ci-pipeline: PROFILE=fixture
ci-pipeline: fixture ingest macro dbt dbt-test pd-fixture lgd-fixture ecl-stage1-fixture

ci: lint pytest ci-pipeline   ## ruff + full pytest + the fixture pipeline; any failure fails the target (no network access)

negative-control:   ## the truncation test failing on a leaky copy of the dbt project
	.venv/bin/pytest -q -s tests/test_leakage.py -k negative

# ---- Phase 2 (PD model). Every real-data step runs under the memory monitor (stop: available < 500 MB or swap growth > 300 MB in one step).
WATCH = $(PY) -m crl.memwatch

pd:                 ## PD model on real data: extract, bins, scorecard, XGBoost, validation, published JSON, figures, README, explanation page
	$(WATCH) pd_extract -- $(PY) -m crl.pd.extract --profile $(PROFILE)
	$(WATCH) pd_binning -- $(PY) -m crl.pd.run_binning --profile $(PROFILE)
	$(WATCH) pd_prepare -- $(PY) -m crl.pd.prepare --profile $(PROFILE)
	$(WATCH) pd_channel -- $(PY) -m crl.pd.channel_mix --profile $(PROFILE)
	$(WATCH) pd_scorecard -- $(PY) -m crl.pd.scorecard_run --profile $(PROFILE)
	$(WATCH) pd_xgb -- $(PY) -m crl.pd.xgb_run --profile $(PROFILE)
	$(WATCH) pd_validate -- $(PY) -m crl.pd.validate_run --profile $(PROFILE)
	$(WATCH) pd_publish -- $(PY) -m crl.pd.pd_publish --profile $(PROFILE)
	$(MAKE) pd-figures readme explain-pd

pd-figures:         ## dark/light SVG and PNG of the five Phase 2 figures, from reports/json/pd_*.json
	$(PY) -m crl.viz.charts_pd

explain-pd:         ## local page reports/explained/phase2.html
	$(PY) -m crl.pd.explain_pd

pd-fixture: PROFILE=fixture
pd-fixture:         ## the same pipeline on the synthetic fixture (no real data)
	$(PY) -m crl.pd.extract --profile fixture
	$(PY) -m crl.pd.run_binning --profile fixture
	$(PY) -m crl.pd.prepare --profile fixture
	$(PY) -m crl.pd.channel_mix --profile fixture
	$(PY) -m crl.pd.scorecard_run --profile fixture
	$(PY) -m crl.pd.xgb_run --profile fixture
	$(PY) -m crl.pd.validate_run --profile fixture
	$(PY) -m crl.pd.pd_publish --profile fixture

# ---- Phase 3 (LGD). One command; every step that reads loan-level data runs under the memory monitor.
lgd:                ## LGD on real data: dataset, realised LGD, models, validation, published JSON, figures, why lines, README, explanation page
	$(WATCH) lgd_build -- $(PY) -m crl.lgd.build --profile $(PROFILE)
	$(WATCH) lgd_realised -- $(PY) -m crl.lgd.realised --profile $(PROFILE)
	$(WATCH) lgd_model -- $(PY) -m crl.lgd.model --profile $(PROFILE)
	$(WATCH) lgd_validate -- $(PY) -m crl.lgd.validate --profile $(PROFILE)
	$(WATCH) lgd_publish -- $(PY) -m crl.lgd.lgd_publish --profile $(PROFILE)
	$(WATCH) lgd_why -- $(PY) -m crl.why --profile $(PROFILE)
	$(MAKE) lgd-figures readme explain-lgd

lgd-figures:        ## dark/light SVG and PNG of the Phase 3 figures, from reports/json/lgd_*.json
	$(PY) -m crl.viz.charts_lgd

explain-lgd:        ## reports/explained/phase3.html
	$(PY) -m crl.lgd.explain_lgd

lgd-fixture: PROFILE=fixture
lgd-fixture:        ## the same on the synthetic fixture (no real data)
	$(PY) -m crl.lgd.build --profile fixture
	$(PY) -m crl.lgd.realised --profile fixture

# ---- Phase 4 (IFRS 9 ECL), stop 1: portfolio, staging, satellite model, seasoning and prepayment curves, scenario paths.
ecl-stage1:         ## portfolio marts, staging, satellite, curves, scenarios (real data under the memory monitor)
	$(WATCH) ecl_portfolio -- $(PY) -m crl.ecl.portfolio --profile $(PROFILE)
	$(WATCH) ecl_stage -- $(PY) -m crl.ecl.stage1 --profile $(PROFILE)
	$(WATCH) ecl_curves -- $(PY) -m crl.ecl.curves --profile $(PROFILE)
	$(WATCH) ecl_satellite -- $(PY) -m crl.ecl.satellite --profile $(PROFILE)
	$(PY) -m crl.ecl.publish1 --profile $(PROFILE)

ecl-stage1-fixture: PROFILE=fixture
ecl-stage1-fixture:
	$(PY) -m crl.ecl.portfolio --profile fixture
	$(PY) -m crl.ecl.stage1 --profile fixture
	$(PY) -m crl.ecl.curves --profile fixture
	$(PY) -m crl.ecl.satellite --profile fixture
	$(PY) -m crl.ecl.publish1 --profile fixture

# ---- Phase 4 (IFRS 9 ECL). One command; every step that reads loan-level data runs under the memory monitor.
ecl:                ## ECL on real data: stage 1 steps, engine, grid, backtest, migration, publication, figures, validation report, explanation page, README
	$(MAKE) ecl-stage1
	$(MAKE) ecl-run
	$(MAKE) ecl-figures ecl-report explain-ecl readme

ecl-run:            ## the ECL run, the sensitivity grid, the 2019 backtest and the stage migration (real data under the memory monitor)
	$(WATCH) ecl_run -- $(PY) -m crl.ecl.run_ecl --profile $(PROFILE)
	$(WATCH) ecl_grid -- $(PY) -m crl.ecl.grid --profile $(PROFILE)
	$(WATCH) ecl_backtest -- $(PY) -m crl.ecl.backtest --profile $(PROFILE)
	$(WATCH) ecl_migration -- $(PY) -m crl.ecl.migration --profile $(PROFILE)
	$(PY) -m crl.ecl.publish2 --profile $(PROFILE)

ecl-figures:        ## dark/light SVG and PNG of the four ECL figures and the social preview
	$(PY) -m crl.viz.charts_ecl --profile $(PROFILE)

dashboard/node_modules: dashboard/package-lock.json
	cd dashboard && npm ci
	@touch dashboard/node_modules

ecl-report: provenance dashboard/node_modules  ## reports/validation_report.html and its PDF (Node Playwright in dashboard/), copied with the data the site is built from
	$(PY) -m crl.ecl.report
	cd dashboard && node scripts/print_report.mjs
	$(PY) -m crl.dashboard_data

release-check:      ## tracked files with flags, no data or identifiers in any commit, gitleaks over the full history
	$(PY) -m crl.release_check
	gitleaks detect --source . --log-opts="--all" --redact --no-banner -v

explain-ecl:        ## reports/explained/phase4.html
	$(PY) -m crl.ecl.explain_ecl
