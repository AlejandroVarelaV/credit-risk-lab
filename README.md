# Credit Risk Lab

<!-- BEGIN generated: src/crl/phase1_checks.py -->
Counts come from [reports/phase1_checks.md](reports/phase1_checks.md).

## Limitations

- **Defect liquidations have no LGD.** 1,132 liquidated episodes carry `loss_status = defect`.
- **Censoring on zero balance codes 16 and 96 biases PD.** 9,684 loan-quarters are excluded (0.093% of candidates), because these exits are not counted as defaults.
- **Disaster-related delinquencies in 2017 and 2018.** Of the default episodes starting in 2017, 657 of 1,988 carried the disaster flag; in 2018, 315 of 1,361. Default rates of those observation years include them.
- **Loan identifier year differing from the file vintage** (1 loan in vintage 2008). The guide defines `YYQn` as origination year and quarter. The loan is kept in its file's vintage, because the sample file is the authority for vintage membership; the guide does not explain the difference. The count rule is `id_year_exceptions` in `config/params.yml`.

## Data-quality notes

- UPB is rounded to the nearest $1,000 up to loan month 6 (for unmodified loans, per the guide), so early balances are approximate.
<!-- END generated -->
