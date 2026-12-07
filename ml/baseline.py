#!/usr/bin/env python3
"""Baseline anomaly detection on Loghub HDFS_v1 (event-count vectors).

Protocol: stratified 60/20/20 split (seed fixed); models are fit on NORMAL
training blocks only; the decision threshold is tuned on validation; metrics
are reported once on the untouched test split.
"""
import argparse, json, platform, re, sys, time
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest
from sklearn.metrics import confusion_matrix, precision_recall_curve, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.neighbors import LocalOutlierFactor
from sklearn.svm import OneClassSVM

SEED = 42


def load(csv_path):
    df = pd.read_csv(csv_path)
    if "Label" not in df.columns:
        sys.exit(f"No 'Label' column. Columns found: {list(df.columns)[:15]}")
    feats = [c for c in df.columns if re.fullmatch(r"E\d+", str(c))]
    if not feats:
        sys.exit(f"No event columns like E1..En. Columns found: {list(df.columns)[:15]}")
    lab = df["Label"]
    if pd.api.types.is_numeric_dtype(lab):
        y = (lab.to_numpy() != 0).astype(int)
    else:
        y = lab.astype(str).str.strip().str.lower().isin(
            {"anomaly", "anomalous", "fail", "failure", "1", "true"}).astype(int).to_numpy()
    print("label counts:", dict(lab.value_counts()))
    if not 0 < y.sum() < len(y):
        sys.exit(f"Label parsing gave {int(y.sum())} anomalies of {len(y)}; check the Label column")
    return df[feats].to_numpy(dtype=float), y, feats


def best_threshold(y_val, s_val):
    p, r, thr = precision_recall_curve(y_val, s_val)
    f1 = 2 * p[:-1] * r[:-1] / np.clip(p[:-1] + r[:-1], 1e-12, None)
    return float(thr[int(np.argmax(f1))])


def evaluate(name, scores_val, scores_te, y_val, y_te, fit_seconds):
    thr = best_threshold(y_val, scores_val)
    pred = (scores_te >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_te, pred, labels=[0, 1]).ravel()
    prec = tp / max(tp + fp, 1)
    rec = tp / max(tp + fn, 1)
    f1 = 2 * prec * rec / max(prec + rec, 1e-12)
    return {
        "model": name,
        "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4),
        "auc_roc": round(float(roc_auc_score(y_te, scores_te)), 4),
        "fpr": round(fp / max(fp + tn, 1), 4),
        "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn),
        "threshold": thr, "fit_seconds": round(fit_seconds, 1),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", default="docs/ml-results/hdfs_baseline.json")
    ap.add_argument("--baselines", action="store_true", help="also run LOF and One-Class SVM on a subsample")
    ap.add_argument("--sub", type=int, default=20000, help="training subsample for LOF/OCSVM")
    a = ap.parse_args()

    X, y, feats = load(a.csv)
    print(f"blocks={len(y)} features={len(feats)} anomalies={int(y.sum())} ({y.mean():.2%})")

    X_tr, X_tmp, y_tr, y_tmp = train_test_split(X, y, test_size=0.4, stratify=y, random_state=SEED)
    X_val, X_te, y_val, y_te = train_test_split(X_tmp, y_tmp, test_size=0.5, stratify=y_tmp, random_state=SEED)
    X_fit = X_tr[y_tr == 0]
    print(f"train(normal)={len(X_fit)} val={len(y_val)} test={len(y_te)} test_anomalies={int(y_te.sum())}")

    results = []

    t = time.time()
    iso = IsolationForest(n_estimators=200, contamination="auto", random_state=SEED, n_jobs=-1).fit(X_fit)
    results.append(evaluate("IsolationForest", -iso.score_samples(X_val), -iso.score_samples(X_te),
                            y_val, y_te, time.time() - t))

    if a.baselines:
        rng = np.random.default_rng(SEED)
        sub = X_fit[rng.choice(len(X_fit), size=min(a.sub, len(X_fit)), replace=False)]
        for name, model in [("LOF", LocalOutlierFactor(n_neighbors=20, novelty=True, n_jobs=-1)),
                            ("OneClassSVM", OneClassSVM(nu=0.03, gamma="scale"))]:
            t = time.time()
            model.fit(sub)
            results.append(evaluate(name, -model.score_samples(X_val), -model.score_samples(X_te),
                                    y_val, y_te, time.time() - t))

    print(f"\n{'model':<16}{'prec':>8}{'recall':>8}{'f1':>8}{'auc':>8}{'fpr':>8}")
    for r in results:
        print(f"{r['model']:<16}{r['precision']:>8}{r['recall']:>8}{r['f1']:>8}{r['auc_roc']:>8}{r['fpr']:>8}")

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "dataset": "Loghub HDFS_v1 (Event occurrence matrix)",
        "seed": SEED, "split": "60/20/20 stratified; fit on normal train only; threshold tuned on validation",
        "n_blocks": int(len(y)), "n_anomalies": int(y.sum()),
        "versions": {"python": platform.python_version(), "sklearn": sklearn.__version__,
                     "numpy": np.__version__, "pandas": pd.__version__},
        "results": results,
    }, indent=2))
    print(f"\nsaved -> {out}")


if __name__ == "__main__":
    main()
