# Staging Report (after cleaning)

_Generated 2026-12-01 06:29_

## ETL log
| Step | Rows in | Rows out | Rejected | Note |
|---|---|---|---|---|
| tx_filter_years | 24,386,900 | 10,251,551 | 14,135,349 | keep 2014-2019; drop <2014 and 2020 (no fraud labels) |
| tx_drop_exact_duplicates | 10,251,551 | 10,251,530 | 21 | identical in all 15 columns |
| tx_type_and_standardise | 10,251,530 | 10,251,530 | 0 | amount->decimal, timestamp, zip, state fill, error flags, label 0/1 |
| users_clean | 2,000 | 2,000 | 0 | $ -> decimal, hash name, drop address/apartment |
| cards_clean | 6,146 | 6,146 | 0 | hash card number, drop CVV + dark_web, dates, $ -> decimal |
| tx_referential_integrity | 10,251,530 | 10,251,530 | 0 | drop tx without matching user/card |

## After-cleaning quality (fact window 2015-2019, history year excluded)
| Check | Value |
|---|---|
| rows | 8,579,189 |
| fraud | 11,693 |
| amount_null | 0 |
| ts_null | 0 |
| state_null | 0 |
| zip_still_float | 0 |
| refunds | 413,813 |
| zero_amount | 6,769 |
| foreign | 57,977 |
| possible_dups | 80 |
| channel_conflict_chip_but_online | 7,347 |

## Check 1 - how missing merchant_state was filled
| Filled as | Channel | Rows |
|---|---|---|
| ONLINE | Online | 1,066,707 |
| ONLINE | Chip | 7,347 |

## Check 2 - non-US merchant_state values (hypothesis: foreign merchants)
| merchant_state | Rows | Fraud | Zip missing |
|---|---|---|---|
| MEXICO | 16,712 | 0 | 16,712 |
| CANADA | 7,198 | 0 | 7,198 |
| ITALY | 6,308 | 4,682 | 6,308 |
| UNITED KINGDOM | 3,154 | 0 | 3,154 |
| FRANCE | 1,890 | 0 | 1,890 |
| GERMANY | 1,864 | 0 | 1,864 |
| CHINA | 1,813 | 0 | 1,813 |
| JAPAN | 1,276 | 0 | 1,276 |
| INDIA | 1,268 | 0 | 1,268 |
| DOMINICAN REPUBLIC | 1,034 | 0 | 1,034 |
| SPAIN | 905 | 0 | 905 |
| NETHERLANDS | 857 | 0 | 857 |
| JAMAICA | 763 | 0 | 763 |
| SOUTH KOREA | 705 | 0 | 705 |
| THE BAHAMAS | 660 | 0 | 660 |
| IRELAND | 631 | 0 | 631 |
| COSTA RICA | 627 | 0 | 627 |
| TAIWAN | 550 | 0 | 550 |
| PHILIPPINES | 488 | 0 | 488 |
| SWITZERLAND | 476 | 0 | 476 |

## Check 3 - rows still UNKNOWN after the ONLINE-city rule (expected 0)
_none_

## Check 4 - near-duplicates kept and flagged
| Metric | Value |
|---|---|
| rows | 80 |
| with_error | 40 |
| fraud | 0 |

## Fraud by channel (after cleaning)
| Channel | Rows | Fraud | Fraud % |
|---|---|---|---|
| Chip | 6,051,721 | 4,836 | 0.08 |
| Online | 1,066,707 | 5,978 | 0.56 |
| Swipe | 1,460,761 | 879 | 0.06 |

_Runtime: 227s_