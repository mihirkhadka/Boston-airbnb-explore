"""Train and evaluate the nightly price model for short-term Boston listings.

Run from the repo root:   python etl/train_model.py

What it does
  1. Builds the same DuckDB database as the app and pulls model inputs with SQL
     (short-term listings only: minimum stay under 28 nights).
  2. Removes the top and bottom 1% of prices, then holds out 20% of listings as a
     test set that no model sees during training.
  3. Scores two baselines (city median; median for the same neighborhood and bedrooms,
     which is what the calculator used before) and three models (linear regression,
     random forest, gradient boosting), all on the same test set.
  4. Saves the best model to models/price_model.joblib and every result the app shows
     to models/model_scores.json.

Models predict log(price) and are converted back to dollars, so a few very expensive
listings don't dominate training.
"""
import json
import sys
from pathlib import Path

import duckdb
import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import GridSearchCV, KFold, cross_val_predict, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import parse_sql_file  # noqa: E402  (plain function, no Streamlit needed)

SEED = 42
OUT = ROOT / "models"
CHOSEN = "Gradient boosting"   # see the note in main() for why

# ---- 1. inputs, pulled with SQL ------------------------------------------------------
FEATURE_SQL = """
SELECT l.listing_id,
       l.neighborhood,
       l.room_type,
       CASE WHEN l.property_type ILIKE '%hotel%'                       THEN 'Hotel'
            WHEN l.property_type ILIKE '%boat%'
              OR l.property_type ILIKE '%houseboat%'                   THEN 'Boat or other'
            WHEN l.property_type ILIKE '%guest suite%'                 THEN 'Guest suite'
            WHEN l.property_type ILIKE '%home%'
              OR l.property_type ILIKE '%townhouse%'
              OR l.property_type ILIKE '%guesthouse%'
              OR l.property_type ILIKE '%villa%'                       THEN 'House'
            ELSE 'Apartment or condo'
       END                                       AS property_group,
       l.bedrooms, l.bathrooms,
       CAST(l.shared_bath AS INTEGER)            AS shared_bath,
       l.accommodates, l.minimum_nights,
       l.number_of_reviews, l.review_scores_rating,
       l.lat, l.lon,
       n.median_value_per_sqft                   AS nbhd_value_per_sqft,
       l.price
FROM listings_v l
JOIN neighborhood_stats n USING (neighborhood)
WHERE l.is_short_term
  AND l.price IS NOT NULL
"""

CATEGORICAL = ["neighborhood", "room_type", "property_group"]
NUMERIC = ["bedrooms", "bathrooms", "shared_bath", "accommodates", "minimum_nights",
           "number_of_reviews", "review_scores_rating", "lat", "lon", "nbhd_value_per_sqft"]
FEATURES = CATEGORICAL + NUMERIC


def load_features():
    con = duckdb.connect()
    con.execute("CREATE TABLE listings AS SELECT * FROM read_csv_auto(?)",
                [str(ROOT / "data" / "listings.csv")])
    con.execute("CREATE TABLE homes AS SELECT * FROM read_parquet(?)",
                [str(ROOT / "data" / "homes.parquet")])
    for block in parse_sql_file(ROOT / "sql" / "app_views.sql").values():
        con.execute(block["sql"])
    return con.execute(FEATURE_SQL).df()


# ---- scoring -------------------------------------------------------------------------
def scores(actual, predicted):
    err = np.abs(predicted - actual)
    return {
        "mae": float(err.mean()),
        "mape": float((err / actual).mean() * 100),
        "within_20": float((err / actual <= 0.20).mean() * 100),
        "r2": float(1 - ((actual - predicted) ** 2).sum() / ((actual - actual.mean()) ** 2).sum()),
    }


def group_median_baseline(train, test):
    """Median price for the same neighborhood and bedroom count, learned on the
    training set; falls back to the neighborhood, then the city median."""
    bed = lambda d: d["bedrooms"].clip(upper=4).fillna(1)
    tr = train.assign(bed=bed(train))
    te = test.assign(bed=bed(test))
    by_group = tr.groupby(["neighborhood", "bed"])["price"].median()
    by_nbhd = tr.groupby("neighborhood")["price"].median()
    keys = list(zip(te["neighborhood"], te["bed"]))
    pred = pd.Series([by_group.get(k, np.nan) for k in keys], index=te.index)
    pred = pred.fillna(te["neighborhood"].map(by_nbhd)).fillna(tr["price"].median())
    return pred.values


# ---- 2-5. models ---------------------------------------------------------------------
def make_models():
    onehot = OneHotEncoder(handle_unknown="ignore", min_frequency=5)
    num_fill = SimpleImputer(strategy="median", add_indicator=True)
    linear = Pipeline([
        ("prep", ColumnTransformer([
            ("cat", onehot, CATEGORICAL),
            ("num", Pipeline([("fill", num_fill), ("scale", StandardScaler())]), NUMERIC)])),
        ("model", RidgeCV(alphas=np.logspace(-2, 3, 20)))])
    forest = Pipeline([
        ("prep", ColumnTransformer([
            ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=5), CATEGORICAL),
            ("num", SimpleImputer(strategy="median", add_indicator=True), NUMERIC)])),
        ("model", RandomForestRegressor(n_estimators=400, min_samples_leaf=2,
                                        max_features=0.5, n_jobs=-1, random_state=SEED))])
    # gradient boosting handles categories and missing values itself
    boosting = Pipeline([
        ("model", HistGradientBoostingRegressor(
            categorical_features="from_dtype", random_state=SEED))])
    # small tuning grids, searched with 5-fold cross-validation on the training set only
    grids = {
        "Linear regression": {},
        "Random forest": {"model__min_samples_leaf": [1, 2, 4], "model__max_features": [0.33, 0.5]},
        "Gradient boosting": {"model__learning_rate": [0.03, 0.06],
                              "model__max_leaf_nodes": [15, 31],
                              "model__max_iter": [300, 600],
                              "model__l2_regularization": [0.0, 1.0]},
    }
    return {"Linear regression": linear, "Random forest": forest,
            "Gradient boosting": boosting}, grids


def main():
    df = load_features()
    n_all = len(df)
    lo, hi = df["price"].quantile([0.01, 0.99])
    df = df[df["price"].between(lo, hi)].reset_index(drop=True)
    # pandas categories, so every model sees the same set of values
    for c in CATEGORICAL:
        df[c] = df[c].astype("category")
    print(f"{n_all} short-term listings with a price; {len(df)} after removing the top and "
          f"bottom 1% (${lo:,.0f} to ${hi:,.0f})")

    train, test = train_test_split(df, test_size=0.2, random_state=SEED)
    X_tr, X_te = train[FEATURES], test[FEATURES]
    y_tr, y_te = np.log(train["price"]), test["price"].values
    folds = KFold(5, shuffle=True, random_state=SEED)

    results, test_preds, fitted, cv_mae = [], {}, {}, {}
    # baselines
    city = np.full(len(test), train["price"].median())
    test_preds["City median"] = city
    test_preds["Neighborhood + bedrooms median"] = group_median_baseline(train, test)

    models, grids = make_models()
    for name, pipe in models.items():
        search = GridSearchCV(pipe, grids[name] or {"model": [pipe.named_steps["model"]]},
                              cv=folds, scoring="neg_mean_absolute_error", n_jobs=1)
        search.fit(X_tr, y_tr)
        best = search.best_estimator_
        fitted[name] = best
        # cross-validated error in dollars on the training set (5 folds)
        cv_pred = np.exp(cross_val_predict(best, X_tr, y_tr, cv=folds))
        cv_mae[name] = float(np.abs(cv_pred - train["price"].values).mean())
        test_preds[name] = np.exp(best.predict(X_te))
        print(f"  {name}: best {search.best_params_ if grids[name] else 'defaults'}, "
              f"CV MAE ${cv_mae[name]:,.0f}")

    for name, pred in test_preds.items():
        row = {"method": name, "kind": "baseline" if "median" in name else "model",
               **scores(y_te, pred), "cv_mae": cv_mae.get(name)}
        results.append(row)
    table = pd.DataFrame(results)
    print("\nTest set results (dollars):")
    print(table.round(2).to_string(index=False))
    # The random forest scored about $2 better on MAE, but its saved file is ~20 MB;
    # gradient boosting is within 3% on every measure and under 1 MB, so the app uses it.
    best_name = CHOSEN
    top = table[table.kind == "model"].sort_values("mae").iloc[0]["method"]
    print(f"\nLowest test error: {top}. Model used in the app: {best_name}")

    # ---- where the best model struggles --------------------------------------------
    pred = test_preds[best_name]
    base = test_preds["Neighborhood + bedrooms median"]
    t = test.assign(pred=pred, base=base, err=np.abs(pred - y_te), base_err=np.abs(base - y_te))
    t["bed_bucket"] = np.where(t["bedrooms"] >= 4, "4+", t["bedrooms"].fillna(-1).astype(int).astype(str))
    t["bed_bucket"] = t["bed_bucket"].replace({"0": "Studio", "-1": "Unknown"})
    t["price_band"] = pd.cut(t["price"], [0, 150, 300, 500, np.inf],
                             labels=["Under $150", "$150-300", "$300-500", "$500+"])
    by = lambda col: (t.groupby(col, observed=True)
                      .agg(n=("err", "size"), mae=("err", "mean"), base_mae=("base_err", "mean"),
                           mape=("err", lambda e: float((e / t.loc[e.index, "price"]).mean() * 100)))
                      .reset_index().rename(columns={col: "group"}).round(1).to_dict("records"))

    # ---- what the model relies on (permutation importance on the test set) ------------
    imp = permutation_importance(fitted[best_name], X_te, np.log(y_te), n_repeats=10,
                                 random_state=SEED, scoring="neg_mean_absolute_error")
    importance = (pd.DataFrame({"feature": FEATURES, "importance": imp.importances_mean})
                  .sort_values("importance", ascending=False))
    print("\nWhat the best model relies on:")
    print(importance.round(4).to_string(index=False))

    # ---- refit the best model on all listings and save ----------------------------------
    final = fitted[best_name]
    final.fit(df[FEATURES], np.log(df["price"]))
    OUT.mkdir(exist_ok=True)
    joblib.dump({"model": final, "features": FEATURES, "categorical": CATEGORICAL,
                 "categories": {c: list(df[c].cat.categories) for c in CATEGORICAL}},
                OUT / "price_model.joblib", compress=3)
    typical = {
        "minimum_nights": float(df["minimum_nights"].median()),
        "number_of_reviews": float(df["number_of_reviews"].median()),
        "review_scores_rating": float(df["review_scores_rating"].median()),
        # typical bathrooms and guests for each bedroom count (0 = studio, 4 = 4+)
        "by_bedrooms": {str(b): {"bathrooms": float(g["bathrooms"].median()),
                                 "accommodates": int(g["accommodates"].median())}
                        for b, g in df.assign(b=df["bedrooms"].clip(upper=4)).groupby("b")},
    }
    payload = {
        "typical_inputs": typical,
        "best_model": best_name,
        "lowest_error_model": top,
        "sklearn_version": sklearn.__version__,
        "n_listings": int(n_all), "n_used": int(len(df)),
        "n_train": int(len(train)), "n_test": int(len(test)),
        "price_range": [float(lo), float(hi)],
        "results": table.round(4).replace({np.nan: None}).to_dict("records"),
        "by_neighborhood": by("neighborhood"),
        "by_bedrooms": by("bed_bucket"),
        "by_price_band": by("price_band"),
        "importance": importance.round(5).to_dict("records"),
        "test_predictions": t[["listing_id", "neighborhood", "bed_bucket", "price", "pred", "base"]]
                            .assign(neighborhood=lambda x: x["neighborhood"].astype(str))
                            .round(2).to_dict("records"),
        "feature_sql": FEATURE_SQL.strip(),
    }
    (OUT / "model_scores.json").write_text(json.dumps(payload, indent=1))
    print(f"\nSaved {OUT / 'price_model.joblib'} and {OUT / 'model_scores.json'}")


if __name__ == "__main__":
    main()
