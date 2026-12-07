#!/usr/bin/env python3
"""Final evaluation on Loghub HDFS_v1.

Models (chosen on VALIDATION F1 in the exploration rounds):
  * PCA (binary events, fit on NORMAL blocks only)            -> primary
  * IsolationForest (binary, unlabeled train, deep trees)      -> comparison
Several fresh seeds -> mean +- std. PCA is evaluated with two thresholds:
  * validation-tuned (uses labels, optimistic)
  * label-free: 99.5th percentile of training-normal scores
The PCA model is exported as JSON (no pickle: nothing executable is ever deserialized).
"""
import argparse, json, platform, time
from pathlib import Path

import numpy as np
import sklearn
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.metrics import confusion_matrix, roc_auc_score
from sklearn.model_selection import train_test_split

from baseline import evaluate, load

KEYS = ["precision", "recall", "f1", "auc_roc", "fpr"]


def binary(X):
    return (X > 0).astype(float)


def spe(pca, Z):
    return ((Z - pca.inverse_transform(pca.transform(Z))) ** 2).sum(axis=1)


def at_threshold(s, y, thr, auc):
    pred = (s >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    p, r = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    return {"precision": p, "recall": r, "f1": 2 * p * r / max(p + r, 1e-12),
            "auc_roc": auc, "fpr": fp / max(fp + tn, 1)}


def agg(rows):
    return {k: [round(float(np.mean([r[k] for r in rows])), 4),
                round(float(np.std([r[k] for r in rows])), 4)] for k in KEYS}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--seeds", type=int, nargs="+", default=[101, 102, 103, 104, 105])
    ap.add_argument("--out", default="docs/ml-results/hdfs_final.json")
    ap.add_argument("--model-out", default="ml/artifacts/hdfs_pca.json")
    a = ap.parse_args()

    X, y, feats = load(a.csv)
    runs = {"PCA/val-threshold": [], "PCA/label-free-p99.5": [], "IsolationForest/unlabeled": []}
    export = None

    for seed in a.seeds:
        X_tr, X_tmp, y_tr, y_tmp = train_test_split(X, y, test_size=0.4, stratify=y, random_state=seed)
        X_val, X_te, y_val, y_te = train_test_split(X_tmp, y_tmp, test_size=0.5, stratify=y_tmp, random_state=seed)

        Z_fit = binary(X_tr[y_tr == 0])
        pca = PCA(n_components=0.95, svd_solver="full", random_state=seed).fit(Z_fit)
        s_val, s_te = spe(pca, binary(X_val)), spe(pca, binary(X_te))
        r = evaluate("PCA", s_val, s_te, y_val, y_te, 0.0)
        runs["PCA/val-threshold"].append(r)
        thr_free = float(np.percentile(spe(pca, Z_fit), 99.5))
        runs["PCA/label-free-p99.5"].append(at_threshold(s_te, y_te, thr_free, r["auc_roc"]))
        if export is None:
            export = (seed, pca, r["threshold"], thr_free, binary(X_te[:2000]), s_te[:2000])

        t0 = time.time()
        Z_all = binary(X_tr)
        iso = IsolationForest(n_estimators=100, max_samples=min(32768, len(Z_all)),
                              random_state=seed, n_jobs=-1).fit(Z_all)
        runs["IsolationForest/unlabeled"].append(
            evaluate("IF", -iso.score_samples(binary(X_val)), -iso.score_samples(binary(X_te)),
                     y_val, y_te, time.time() - t0))
        print(f"seed {seed} done", flush=True)

    summary = {k: agg(v) for k, v in runs.items()}
    print(f"\nmean +- std over seeds {a.seeds}")
    print(f"{'model':<28}" + "".join(f"{k:>16}" for k in KEYS))
    for name, s in summary.items():
        print(f"{name:<28}" + "".join(f"{s[k][0]:>9.4f}+-{s[k][1]:<5.4f}" for k in KEYS))

    seed, pca, thr_val, thr_free, Z_chk, s_chk = export
    model = {
        "type": "pca-spe-anomaly-detector", "dataset": "Loghub HDFS_v1", "seed": seed,
        "features": feats, "transform": "binary(count > 0)",
        "n_components": int(pca.n_components_),
        "mean": pca.mean_.tolist(), "components": pca.components_.tolist(),
        "threshold_val_f1": thr_val, "threshold_label_free_p99_5": thr_free,
        "decision": "anomaly if SPE >= threshold",
    }
    # self-check: numpy-only scoring must match scikit-learn
    C, m = np.array(model["components"]), np.array(model["mean"])
    Zc = Z_chk - m
    np_spe = ((Zc - Zc @ C.T @ C) ** 2).sum(axis=1)
    assert np.allclose(np_spe, s_chk, rtol=1e-6, atol=1e-9), "JSON model does not reproduce sklearn scores"
    Path(a.model_out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.model_out).write_text(json.dumps(model))
    print(f"exported model -> {a.model_out} (self-check passed)")

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({
        "dataset": "Loghub HDFS_v1", "seeds": a.seeds,
        "protocol": "60/20/20 stratified; PCA fit on normal train only; IF on unlabeled train; "
                    "val-threshold tuned on validation labels; label-free threshold = p99.5 of training-normal scores",
        "versions": {"python": platform.python_version(), "sklearn": sklearn.__version__, "numpy": np.__version__},
        "summary": summary}, indent=2))
    print(f"saved -> {a.out}")


if __name__ == "__main__":
    main()
