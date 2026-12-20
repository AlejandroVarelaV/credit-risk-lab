# Phase 1 checks

`<30`: a count that covers 1 to 29 distinct loans. `s`: hidden so that no `<30` cell can be recovered from totals or margins.

## HARP indicator and missing DTI by vintage (loans)

HARP = `harp_indicator` Y (Relief Refinance). The guide says DTI is Not Available for all HARP loans.

| vintage | loans | HARP | non-HARP | DTI missing, HARP | DTI missing, non-HARP |
|---|---|---|---|---|---|
| 2005 | 50000 | 0 | 50000 | 0 | 1532 |
| 2006 | 50000 | 0 | 50000 | 0 | 1069 |
| 2007 | 50000 | 0 | 50000 | 0 | 1124 |
| 2008 | 50000 | 0 | 50000 | 0 | 1026 |
| 2009 | 50000 | 5364 | 44636 | 5364 | 98 |
| 2010 | 50000 | 14641 | 35359 | 14641 | <30 |
| 2011 | 50000 | 15493 | 34507 | 15493 | <30 |
| 2012 | 50000 | 17399 | 32601 | 17399 | <30 |
| 2013 | 50000 | 14382 | 35618 | 14382 | <30 |
| 2014 | 50000 | 7307 | 42693 | 7307 | <30 |
| 2015 | 50000 | 4017 | 45983 | 4017 | <30 |
| 2016 | 50000 | 2525 | 47475 | 2525 | <30 |
| all | 600000 | 81128 | 518872 | 81128 | 4886 |

## Default episodes starting 2016-2018: disaster flag by outcome

Flag Y: `Delinquency Due to Disaster` is Y in at least one month of the (merged) episode.

| default year | disaster flag | liquidated | prepaid | cured | censored or unresolved | all |
|---|---|---|---|---|---|---|
| 2016 | Y | s | <30 | s | s | 156 |
| 2016 | no | s | s | s | s | 1338 |
| 2016 | all | 442 | 287 | 663 | 102 | 1494 |
| 2017 | Y | 57 | 92 | 448 | 60 | 657 |
| 2017 | no | 303 | 321 | 618 | 89 | 1331 |
| 2017 | all | 360 | 413 | 1066 | 149 | 1988 |
| 2018 | Y | 37 | 52 | 168 | 58 | 315 |
| 2018 | no | 225 | 310 | 445 | 66 | 1046 |
| 2018 | all | 262 | 362 | 613 | 124 | 1361 |

## default_12m by observation year, split by the disaster flag of the default episode (loan-quarters)

The episode is the first one starting in t+1..t+12. The flag looks at the whole episode. Rates are % of all rows of the year.

| year | rows | defaults | rate % | flag Y | rate % | no flag | rate % |
|---|---|---|---|---|---|---|---|
| 2016 | 1051562 | 6610 | 0.629 | 1133 | 0.108 | 5477 | 0.521 |
| 2017 | 1008758 | 7423 | 0.736 | 2510 | 0.249 | 4913 | 0.487 |
| 2018 | 899809 | 4747 | 0.528 | 1018 | 0.113 | 3729 | 0.414 |

## LGD episodes: outcome by loss status

`with a loss status` covers observed, true_zero, too_recent, suspect_zero and missing_components.

| outcome | with a loss status | defect | not_applicable | all |
|---|---|---|---|---|
| liquidated | 14492 | 1132 | 0 | 15624 |
| prepaid, cured, censored or unresolved | 0 | 1009 | 17636 | 18645 |
| all | 14492 | 2141 | 17636 | 34269 |

## PD panel: loan-quarters excluded as censored (zero balance codes 16 and 96)

| vintage | candidates | excluded (16 or 96) | % of candidates |
|---|---|---|---|
| 2005 | 1229982 | 1382 | 0.112 |
| 2006 | 1011333 | 1969 | 0.195 |
| 2007 | 936553 | 2496 | 0.267 |
| 2008 | 759096 | 1445 | 0.190 |
| 2009 | 927344 | 562 | 0.061 |
| 2010 | 950690 | 375 | 0.039 |
| 2011 | 932453 | 445 | 0.048 |
| 2012 | 1027700 | 317 | 0.031 |
| 2013 | 894950 | 235 | 0.026 |
| 2014 | 693494 | 234 | 0.034 |
| 2015 | 596548 | 83 | 0.014 |
| 2016 | 465190 | 141 | 0.030 |
| all | 10425333 | 9684 | 0.093 |

## PD panel: from candidate loan-quarters to kept rows

| step | loan-quarters |
|---|---|
| candidates | 10425333 |
| in an open default episode | 248821 |
| terminated in that month | 129152 |
| censored: code 16 or 96 within 12 months | 9684 |
| censored: records stop | 0 |
| no record that month | 215 |
| kept | 10037461 |

## default_12m by observation year (loan-quarters)

| year | rows | defaults | rate % |
|---|---|---|---|
| 2005 | 99960 | 485 | 0.485 |
| 2006 | 279739 | 1982 | 0.709 |
| 2007 | 446009 | 6201 | 1.390 |
| 2008 | 595841 | 20088 | 3.371 |
| 2009 | 666860 | 25521 | 3.827 |
| 2010 | 723434 | 17604 | 2.433 |
| 2011 | 779383 | 15008 | 1.926 |
| 2012 | 798715 | 11519 | 1.442 |
| 2013 | 802453 | 8265 | 1.030 |
| 2014 | 898447 | 6777 | 0.754 |
| 2015 | 986491 | 6169 | 0.625 |
| 2016 | 1051562 | 6610 | 0.629 |
| 2017 | 1008758 | 7423 | 0.736 |
| 2018 | 899809 | 4747 | 0.528 |

## LGD episodes by outcome

| outcome | episodes |
|---|---|
| liquidated | 15624 |
| prepaid | 3191 |
| cured | 13676 |
| censored | 1707 |
| unresolved | 71 |
| all | 34269 |

## Liquidated episodes with a reported loss of zero

| loss status | episodes |
|---|---|
| true_zero | <30 |
| suspect_zero | 0 |

## Merged episodes still open (the population of the open-episode bug)

| where | episodes |
|---|---|
| all default years | 72 |
| of which in mart_lgd_defaults | <30 |
