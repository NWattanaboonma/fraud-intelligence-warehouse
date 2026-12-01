# Raw Data Audit - IBM TabFormer

_Generated 2026-12-01 06:23_

## 1. Volume
| File | Rows | Columns |
|---|---|---|
| transactions | 24,386,900 | 15 |
| users | 2,000 | 18 |
| cards | 6,146 | 13 |

## 2. Missing values (NULL or blank)
| Table | Column | Missing | % missing | ~Distinct |
|---|---|---|---|---|
| transactions | merchant_state | 2,720,821 | 11.157 | 222 |
| transactions | zip | 2,878,135 | 11.802 | 26,907 |
| transactions | errors | 23,998,469 | 98.407 | 22 |
| users | apartment | 1,472 | 73.6 | 210 |

## 3. Format / validity issues (transactions)
| Check | Rows | % of rows |
|---|---|---|
| amount_has_dollar_sign | 24,386,900 | 100.0 |
| amount_unparseable | 0 | 0.0 |
| amount_negative_refund | 1,244,683 | 5.104 |
| amount_zero | 20,213 | 0.083 |
| time_bad_format | 0 | 0.0 |
| timestamp_unparseable | 0 | 0.0 |
| rows_with_errors_field | 388,431 | 1.593 |
| zip_non_numeric_or_float | 0 | 0.0 |
| zip_stored_as_float | 21,508,765 | 88.198 |
| label_not_yes_no | 0 | 0.0 |

## 4. Duplicates
| Type | Rows |
|---|---|
| Exact duplicate rows | 66 |
| Same user+card+datetime+amount+merchant | 220 |

## 5. Label distribution
| is_fraud | Rows | % |
|---|---|---|
| No | 24,357,143 | 99.878 |
| Yes | 29,757 | 0.122 |

## 6. Rows per year (latest first) - choose the 5-10M window
| Year | Rows | Fraud | Fraud % | Cum. rows | Cum. fraud |
|---|---|---|---|---|---|
| 2020 | 336,500 | 0 | 0.0 | 336,500 | 0 |
| 2019 | 1,723,938 | 2,087 | 0.1211 | 2,060,438 | 2,087 |
| 2018 | 1,721,615 | 2,491 | 0.1447 | 3,782,053 | 4,578 |
| 2017 | 1,723,360 | 255 | 0.0148 | 5,505,413 | 4,833 |
| 2016 | 1,708,924 | 3,579 | 0.2094 | 7,214,337 | 8,412 |
| 2015 | 1,701,371 | 3,281 | 0.1928 | 8,915,708 | 11,693 |
| 2014 | 1,672,343 | 1,052 | 0.0629 | 10,588,051 | 12,745 |
| 2013 | 1,650,917 | 2,018 | 0.1222 | 12,238,968 | 14,763 |
| 2012 | 1,610,829 | 1,333 | 0.0828 | 13,849,797 | 16,096 |
| 2011 | 1,570,551 | 55 | 0.0035 | 15,420,348 | 16,151 |
| 2010 | 1,491,225 | 3,835 | 0.2572 | 16,911,573 | 19,986 |
| 2009 | 1,355,434 | 1,140 | 0.0841 | 18,267,007 | 21,126 |
| 2008 | 1,223,460 | 3,710 | 0.3032 | 19,490,467 | 24,836 |
| 2007 | 1,064,483 | 1,881 | 0.1767 | 20,554,950 | 26,717 |
| 2006 | 908,793 | 1,118 | 0.123 | 21,463,743 | 27,835 |
| 2005 | 746,653 | 229 | 0.0307 | 22,210,396 | 28,064 |
| 2004 | 597,003 | 620 | 0.1039 | 22,807,399 | 28,684 |
| 2003 | 466,408 | 311 | 0.0667 | 23,273,807 | 28,995 |
| 2002 | 350,732 | 139 | 0.0396 | 23,624,539 | 29,134 |
| 2001 | 257,998 | 354 | 0.1372 | 23,882,537 | 29,488 |
| 2000 | 177,729 | 171 | 0.0962 | 24,060,266 | 29,659 |
| 1999 | 118,250 | 24 | 0.0203 | 24,178,516 | 29,683 |
| 1998 | 78,345 | 32 | 0.0408 | 24,256,861 | 29,715 |
| 1997 | 49,753 | 32 | 0.0643 | 24,306,614 | 29,747 |
| 1996 | 29,945 | 10 | 0.0334 | 24,336,559 | 29,757 |
| 1995 | 20,928 | 0 | 0.0 | 24,357,487 | 29,757 |
| 1994 | 14,316 | 0 | 0.0 | 24,371,803 | 29,757 |
| 1993 | 8,378 | 0 | 0.0 | 24,380,181 | 29,757 |
| 1992 | 5,134 | 0 | 0.0 | 24,385,315 | 29,757 |
| 1991 | 1,585 | 0 | 0.0 | 24,386,900 | 29,757 |

Recommended window: **2015-2020** (largest window within 5-10M) = 8,915,708 rows, 11,693 fraud

## 7. Channel (Use Chip)
| use_chip | Rows | Fraud | Fraud % |
|---|---|---|---|
| Swipe Transaction | 15,386,082 | 6,572 | 0.043 |
| Chip Transaction | 6,287,598 | 4,836 | 0.077 |
| Online Transaction | 2,713,220 | 18,349 | 0.676 |

## 7. Errors? values
| errors | Rows | Fraud | Fraud % |
|---|---|---|---|
| None | 23,998,469 | 28,471 | 0.119 |
| Insufficient Balance | 242,783 | 396 | 0.163 |
| Bad PIN | 58,918 | 302 | 0.513 |
| Technical Glitch | 48,157 | 63 | 0.131 |
| Bad Card Number | 13,321 | 105 | 0.788 |
| Bad CVV | 10,740 | 280 | 2.607 |
| Bad Expiration | 10,716 | 120 | 1.12 |
| Bad Zipcode | 2,079 | 0 | 0.0 |
| Bad PIN,Insufficient Balance | 581 | 7 | 1.205 |
| Insufficient Balance,Technical Glitch | 457 | 0 | 0.0 |
| Bad PIN,Technical Glitch | 128 | 1 | 0.781 |
| Bad Card Number,Insufficient Balance | 122 | 2 | 1.639 |
| Bad CVV,Insufficient Balance | 89 | 4 | 4.494 |
| Bad Expiration,Insufficient Balance | 78 | 1 | 1.282 |
| Bad Card Number,Bad CVV | 60 | 0 | 0.0 |

## 7. Merchant State (top 15)
| merchant_state | Rows | Fraud | Fraud % |
|---|---|---|---|
| None | 2,720,821 | 18,349 | 0.674 |
| CA | 2,591,830 | 751 | 0.029 |
| TX | 1,793,298 | 305 | 0.017 |
| FL | 1,458,699 | 314 | 0.022 |
| NY | 1,446,864 | 240 | 0.017 |
| OH | 895,970 | 878 | 0.098 |
| IL | 850,074 | 114 | 0.013 |
| PA | 839,647 | 144 | 0.017 |
| NC | 779,234 | 144 | 0.018 |
| GA | 638,884 | 100 | 0.016 |
| NJ | 630,317 | 171 | 0.027 |
| MI | 618,407 | 160 | 0.026 |
| IN | 613,432 | 105 | 0.017 |
| WA | 537,762 | 107 | 0.02 |
| TN | 504,116 | 109 | 0.022 |

### Missing merchant_state by channel (is missing = online?)
| use_chip | state_missing | Rows |
|---|---|---|
| Chip Transaction | 0 | 6,279,997 |
| Chip Transaction | 1 | 7,601 |
| Online Transaction | 1 | 2,713,220 |
| Swipe Transaction | 0 | 15,386,082 |

## 8. Referential integrity (for ETL joins)
| Check | Count |
|---|---|
| Distinct users in tx not found in users.csv (row index) | 0 |
| Distinct (user, card) in tx not found in cards.csv | 0 |
| Cards with no transactions | 7 |
| Distinct users in transactions | 2,000 |
| Distinct merchants | 100,343 |
| Distinct MCC codes (need reference lookup) | 109 |

## 9. users / cards format, PII and SCD evidence
| Check | Count |
|---|---|
| income_has_dollar | 2,000 |
| debt_has_dollar | 2,000 |
| apartment_null | 1,472 |
| credit_limit_has_dollar | 6,146 |
| expires_MM_YYYY | 6,146 |
| card_on_dark_web_yes | 0 |
| card_number_present_PII | 6,146 |
| cvv_present_PII | 6,146 |
| pin_changed_after_open=False | 3,247 |
| pin_changed_after_open=True | 2,899 |

> card_number and cvv are PII -> drop or SHA-256 hash in staging.

### Customer history depth (does SCD Type 2 have something to track?)
| Metric | Value |
|---|---|
| median_active_years | 14 |
| median_tx_per_user | 10,859 |
| min_tx_per_user | 15 |

_Runtime: 139s_