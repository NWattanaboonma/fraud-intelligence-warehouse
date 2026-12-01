"""
Builds the 4 small reference (enrichment) files in data/reference/.
These are the EXTERNAL sources the ETL integrates with TabFormer.

    mcc_codes.csv     MCC -> description + our category grouping
                      source: github.com/greggles/mcc-codes (public, IRS/USDA descriptions)
    zip_geo.csv       US zip -> city, state, lat, long      source: `zipcodes` package (US Census/USPS)
    us_holidays.csv   US federal holidays 2014-2019          source: `holidays` package
    state_region.csv  US state -> Census region/division     source: US Census Bureau definitions

Run once (needs: pip install zipcodes holidays):
    python src/reference/build_reference.py --mcc-source path/to/greggles_mcc_codes.csv
"""
import argparse
import csv
import os

CENSUS = {  # region, division  (US Census Bureau)
    "Northeast": {"New England": "CT ME MA NH RI VT", "Middle Atlantic": "NJ NY PA"},
    "Midwest": {"East North Central": "IL IN MI OH WI", "West North Central": "IA KS MN MO NE ND SD"},
    "South": {"South Atlantic": "DE DC FL GA MD NC SC VA WV", "East South Central": "AL KY MS TN",
              "West South Central": "AR LA OK TX"},
    "West": {"Mountain": "AZ CO ID MT NV NM UT WY", "Pacific": "AK CA HI OR WA"},
}


def mcc_category(code: int) -> str:
    """Group ~1,000 MCC codes into 16 business categories used for OLAP drill-down."""
    exact = {
        "Grocery & Food Stores": [5411, 5422, 5441, 5451, 5462, 5499],
        "Restaurants & Bars": [5812, 5813, 5814],
        "Gas Stations": [5541, 5542],
        "General Merchandise": [5300, 5310, 5311, 5331, 5399],
        "Pharmacy & Drug Stores": [5912, 5122],
        "Electronics & Computers": [5045, 5732, 5734, 5946, 7372],
        "Travel & Airlines": [4511, 4722],
        "Lodging": [7011],
        "Transportation": [4111, 4112, 4121, 4131, 4214, 4784, 4789],
        "Utilities & Telecom": [4814, 4899, 4900],
        "Cash & Money Transfer": [4829, 6010, 6011, 6012, 6051, 6211],
        "Entertainment & Recreation": [5815, 5816, 7832, 7922, 7995, 7996],
    }
    for cat, codes in exact.items():
        if code in codes:
            return cat
    if 3000 <= code <= 3299: return "Travel & Airlines"
    if 3300 <= code <= 3499: return "Transportation"
    if 3500 <= code <= 3999: return "Lodging"
    if 4000 <= code <= 4799: return "Transportation"
    if 4800 <= code <= 4999: return "Utilities & Telecom"
    if 5000 <= code <= 5999: return "Other Retail"
    if 7800 <= code <= 7999: return "Entertainment & Recreation"
    if 8000 <= code <= 8099: return "Health & Medical"
    if 9000 <= code <= 9999: return "Government"
    if 6000 <= code <= 6999: return "Financial Services"
    return "Services"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mcc-source", required=True)
    ap.add_argument("--out", default="data/reference")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    with open(a.mcc_source, encoding="utf-8") as f, \
            open(f"{a.out}/mcc_codes.csv", "w", newline="", encoding="utf-8") as g:
        w = csv.writer(g)
        w.writerow(["mcc", "mcc_description", "mcc_category"])
        for r in csv.DictReader(f):
            code = int(r["mcc"])
            w.writerow([code, r["edited_description"], mcc_category(code)])

    import zipcodes
    with open(f"{a.out}/zip_geo.csv", "w", newline="", encoding="utf-8") as g:
        w = csv.writer(g)
        w.writerow(["zip", "zip_city", "zip_state", "latitude", "longitude"])
        for z in zipcodes.list_all():
            if z["lat"] and z["long"]:
                w.writerow([z["zip_code"], z["city"], z["state"], z["lat"], z["long"]])

    import holidays
    with open(f"{a.out}/us_holidays.csv", "w", newline="", encoding="utf-8") as g:
        w = csv.writer(g)
        w.writerow(["date", "holiday_name"])
        for d, name in sorted(holidays.US(years=range(2014, 2020)).items()):
            w.writerow([d.isoformat(), name])

    with open(f"{a.out}/state_region.csv", "w", newline="", encoding="utf-8") as g:
        w = csv.writer(g)
        w.writerow(["state", "region", "division"])
        for region, divs in CENSUS.items():
            for div, states in divs.items():
                for s in states.split():
                    w.writerow([s, region, div])
    print("reference files written to", a.out)


if __name__ == "__main__":
    main()
