# DWH Build Report

_Generated 2026-12-02 07:00_

## Row counts
| Table | Rows |
|---|---|
| dim_date | 2,191 |
| dim_time | 1,440 |
| dim_channel | 3 |
| dim_error | 22 |
| dim_location | 24,476 |
| dim_merchant | 71,193 |
| dim_customer | 4,954 |
| dim_card | 9,045 |
| fact_transaction | 8,579,189 |
| fact_customer_daily | 2,517,004 |

## Integrity checks (all must be 0)
| Check | Value |
|---|---|
| fact rows with NULL customer_sk | 0 |
| fact rows with NULL card_sk | 0 |
| fact rows with NULL merchant_sk | 0 |
| fact rows with NULL location_sk | 0 |
| fact rows with NULL channel_key | 0 |
| fact rows with NULL error_key | 0 |
| fact rows with NULL date_key | 0 |
| fact rows with NULL time_key | 0 |
| duplicate transaction_id | 0 |

## SCD Type 2 - customer versions per customer
| Versions | Customers |
|---|---|
| 2 | 1,339 |
| 3 | 444 |
| 4 | 155 |
| 5 | 48 |
| 6 | 14 |

## SCD Type 2 - card versions
| Version | Cards |
|---|---|
| 1 | 6,146 |
| 2 | 2,899 |

## SCD Type 3 - merchant activity (previous -> current)
| Previous (2018) | Current (2019) | Merchants |
|---|---|---|
| Dormant | Dormant | 25,334 |
| Low | Low | 13,135 |
| Dormant | Low | 10,723 |
| Low | Dormant | 10,558 |
| Medium | Medium | 7,167 |
| Medium | Low | 1,292 |
| Low | Medium | 1,277 |
| High | High | 1,122 |
| Medium | Dormant | 214 |
| Dormant | Medium | 196 |

## Enrichment coverage
- MCC codes with no reference match: **0**

| Region | Rows | Fraud | Fraud % |
|---|---|---|---|
| South | 2,856,827 | 377 | 0.013 |
| West | 1,639,764 | 216 | 0.013 |
| Midwest | 1,614,774 | 275 | 0.017 |
| Northeast | 1,335,793 | 165 | 0.012 |
| Online | 1,074,054 | 5,978 | 0.557 |
| International | 57,977 | 4,682 | 8.076 |

## First look at behavior features vs fraud (evidence for H2/H3)
| Feature | Value | Rows | Fraud | Fraud % |
|---|---|---|---|---|
| is_new_merchant | 0 | 8,370,126 | 5,902 | 0.071 |
| is_new_merchant | 1 | 209,063 | 5,791 | 2.77 |
| is_new_city | 0 | 8,457,716 | 10,718 | 0.127 |
| is_new_city | 1 | 121,473 | 975 | 0.803 |
| is_foreign | 0 | 8,521,212 | 7,011 | 0.082 |
| is_foreign | 1 | 57,977 | 4,682 | 8.076 |
| is_expired_card | 0 | 8,579,127 | 11,691 | 0.136 |
| is_expired_card | 1 | 62 | 2 | 3.226 |
| amount_zscore | 1 - 3 | 551,558 | 2,372 | 0.43 |
| amount_zscore | < 1 | 7,931,155 | 7,906 | 0.1 |
| amount_zscore | >= 3 | 95,987 | 1,414 | 1.473 |
| amount_zscore | no history | 489 | 1 | 0.204 |

_Runtime: 131s_