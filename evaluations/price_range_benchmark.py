"""How well can asking prices be predicted for references never seen before?

Usage: python -m evaluations.price_range_benchmark
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import OneHotEncoder

import config
from watch_matching.watch_identity import normalize_brand, normalize_reference


FEATURES = ["brand", "model", "mvmt", "casem", "bracem", "cond"]
COVERAGE = .90


def load(path):
    rows = pd.read_csv(path, usecols=[*FEATURES, "ref", "price"], dtype=str)
    rows = rows.dropna(subset=["brand", "model", "ref"]).copy()
    rows["price"] = pd.to_numeric(rows["price"].str.extract(r"^\s*\$\s*([\d,.]+)\s*$")[0]
                                  .str.replace(",", "", regex=False), errors="coerce")
    rows = rows[rows["price"].gt(0) & np.isfinite(rows["price"])].copy()
    rows["brand"] = rows["brand"].map(normalize_brand)
    rows["ref"] = [normalize_reference(ref, brand) for ref, brand in zip(rows["ref"], rows["brand"])]
    return rows.dropna(subset=["ref"]).fillna("unknown")


def split(rows):
    groups = rows["brand"] + ":" + rows["ref"]
    development, test = next(GroupShuffleSplit(n_splits=1, test_size=.2, random_state=42)
                             .split(rows, groups=groups))
    train, calibration = next(GroupShuffleSplit(n_splits=1, test_size=.25, random_state=43)
                              .split(rows.iloc[development], groups=groups.iloc[development]))
    return rows.iloc[development[train]], rows.iloc[development[calibration]], rows.iloc[test]


def metrics(calibration, test, predicted_cal, predicted_test):
    residuals = abs(np.log(calibration["price"].to_numpy()) - predicted_cal)
    # Calibrate on the largest error per unseen reference, so frequent listings
    # for one reference cannot dominate the calibration sample.
    group = calibration["brand"] + ":" + calibration["ref"]
    residuals = pd.Series(residuals, index=group).groupby(level=0).max().to_numpy()
    rank = min(len(residuals), int(np.ceil((len(residuals) + 1) * COVERAGE)))
    radius = np.partition(residuals, rank - 1)[rank - 1]
    price = test["price"].to_numpy()
    low, high = np.exp(predicted_test - radius), np.exp(predicted_test + radius)
    hit = (price >= low) & (price <= high)
    test_groups = test["brand"] + ":" + test["ref"]
    return {
        "mae_usd": round(float(np.mean(abs(price - np.exp(predicted_test)))), 2),
        "median_absolute_percentage_error": round(float(np.median(abs(price - np.exp(predicted_test)) / price)), 4),
        "interval_row_coverage": round(float(np.mean(hit)), 4),
        "interval_reference_coverage": round(float(pd.Series(hit, index=test_groups).groupby(level=0).all().mean()), 4),
        "median_interval_width_usd": round(float(np.median(high - low)), 2),
    }


def evaluate(rows):
    train, calibration, test = split(rows)
    family = train.groupby(["brand", "model"])["price"].median().to_dict()
    brand = train.groupby("brand")["price"].median().to_dict()
    global_price = train["price"].median()

    def median_prediction(frame):
        return np.log([family.get((b, m), brand.get(b, global_price)) for b, m in zip(frame["brand"], frame["model"])])

    encoder = OneHotEncoder(handle_unknown="ignore", min_frequency=10)
    model = Ridge(alpha=10)
    model.fit(encoder.fit_transform(train[FEATURES]), np.log(train["price"]))
    return {
        "split_rows": {"train": len(train), "calibration": len(calibration), "test": len(test)},
        "split_references": {name: len(frame[["brand", "ref"]].drop_duplicates())
                             for name, frame in [("train", train), ("calibration", calibration), ("test", test)]},
        "family_median": metrics(calibration, test, median_prediction(calibration), median_prediction(test)),
        "regularized_log_price": metrics(calibration, test, model.predict(encoder.transform(calibration[FEATURES])),
                                         model.predict(encoder.transform(test[FEATURES]))),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path, default=config.REFERENCE_WATCHES_CSV)
    args = parser.parse_args()
    print(json.dumps(evaluate(load(args.seed)), indent=2))


if __name__ == "__main__":
    main()
