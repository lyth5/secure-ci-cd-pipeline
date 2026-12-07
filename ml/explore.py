#!/usr/bin/env python3
"""Representation study: which feature transform makes Isolation Forest work on HDFS_v1?"""
import argparse, json, time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import train_test_split

from baseline import SEED, evaluate, load


def make_transforms(X_fit):
    n = len(X_fit)
    df = (X_fit > 0).sum(axis=0)
    idf = np.log(n / (df + 1e-8))          # fitted on the fitting data only (no test leakage)
    return {
        "raw": lambda X: X,
        "log1p": lambda X: np.log1p(X),
        "binary": lambda X: (X > 0).astype(float),
        "tfidf": lambda X: X * idf,
        "tfidf_log": lambda X: np.log1p(X) * idf,
    }


def ceiling(X, y):
    """Best possible lookup classifier on identical count vectors (in-sample upper bound)."""
    keys = pd.util.hash_pandas_object(pd.DataFrame(X.astype(np.int64)), index=False).to_numpy()
    g = pd.DataFrame({"k": keys, "y": y}).groupby("k")["y"].agg(["size", "sum"])
    pred = (g["sum"] / g["size"]) > 0.5
    tp = int(g.loc[pred, "sum"].sum())
    fp = int((g.loc[pred, "size"] - g.loc[pred, "sum"]).sum())
    fn = int(g.loc[~pred, "sum"].sum())
    return {
        "unique_vectors": int(len(g)),
        "vectors_with_mixed_labels": int(((g["sum"] > 0) & (g["sum"] < g["size"])).sum()),
        "ceiling_precision": round(tp / max(tp + fp, 1), 4),
        "ceiling_recall": round(tp / max(tp + fn, 1), 4),
        "ceiling_f1": round(2 * tp / max(2 * tp + fp + fn, 1), 4),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", default="docs/ml-results/hdfs_representation_study.json")
    a = ap.parse_args()

    X, y, _ = load(a.csv)
    ceil = ceiling(X, y)
    print("count-vector ceiling:", ceil)

    X_tr, X_tmp, y_tr, y_tmp = train_test_split(X, y, test_size=0.4, stratify=y, random_state=SEED)
    X_val, X_te, y_val, y_te = train_test_split(X_tmp, y_tmp, test_size=0.5, stratify=y_tmp, random_state=SEED)

    results = []
    for mode, X_fit in [("normal-only", X_tr[y_tr == 0]), ("unlabeled", X_tr)]:
        for name, f in make_transforms(X_fit).items():
            t = time.time()
            iso = IsolationForest(n_estimators=200, random_state=SEED, n_jobs=-1).fit(f(X_fit))
            r = evaluate(f"{mode}/{name}", -iso.score_samples(f(X_val)), -iso.score_samples(f(X_te)),
                         y_val, y_te, time.time() - t)
            results.append(r)

    print(f"\n{'config':<28}{'prec':>8}{'recall':>8}{'f1':>8}{'auc':>8}{'fpr':>8}")
    for r in results:
        print(f"{r['model']:<28}{r['precision']:>8}{r['recall']:>8}{r['f1']:>8}{r['auc_roc']:>8}{r['fpr']:>8}")

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"ceiling": ceil, "seed": SEED, "results": results}, indent=2))
    print(f"\nsaved -> {out}")


if __name__ == "__main__":
    main()
