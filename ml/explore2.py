#!/usr/bin/env python3
"""Round 2: IsolationForest depth (max_samples) and a PCA baseline.
Config selection uses VALIDATION F1 only; test metrics are reported for the chosen config."""
import argparse, json, time
from pathlib import Path

import numpy as np
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.metrics import precision_recall_curve
from sklearn.model_selection import train_test_split

from baseline import SEED, evaluate, load
from explore import make_transforms


def val_f1(y_val, s_val):
    p, r, _ = precision_recall_curve(y_val, s_val)
    return float(np.max(2 * p * r / np.clip(p + r, 1e-12, None)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", default="docs/ml-results/hdfs_round2.json")
    a = ap.parse_args()

    X, y, _ = load(a.csv)
    X_tr, X_tmp, y_tr, y_tmp = train_test_split(X, y, test_size=0.4, stratify=y, random_state=SEED)
    X_val, X_te, y_val, y_te = train_test_split(X_tmp, y_tmp, test_size=0.5, stratify=y_tmp, random_state=SEED)

    results = []

    def record(name, sv, st, t0):
        r = evaluate(name, sv, st, y_val, y_te, time.time() - t0)
        r["val_f1"] = round(val_f1(y_val, sv), 4)
        results.append(r)
        print(f"done {name:<34} val_f1={r['val_f1']}", flush=True)

    for mode, X_fit in [("normal-only", X_tr[y_tr == 0]), ("unlabeled", X_tr)]:
        tf = make_transforms(X_fit)
        for tname in ["raw", "binary", "tfidf_log"]:
            f = tf[tname]
            Z_fit, Z_val, Z_te = f(X_fit), f(X_val), f(X_te)
            for ms in [256, 4096, 32768]:
                t0 = time.time()
                iso = IsolationForest(n_estimators=100, max_samples=min(ms, len(Z_fit)),
                                      random_state=SEED, n_jobs=-1).fit(Z_fit)
                record(f"IF/{mode}/{tname}/ms{ms}", -iso.score_samples(Z_val), -iso.score_samples(Z_te), t0)
            t0 = time.time()
            pca = PCA(n_components=0.95, svd_solver="full", random_state=SEED).fit(Z_fit)
            spe = lambda Z: ((Z - pca.inverse_transform(pca.transform(Z))) ** 2).sum(axis=1)
            record(f"PCA/{mode}/{tname}", spe(Z_val), spe(Z_te), t0)

    results.sort(key=lambda r: r["val_f1"], reverse=True)
    print(f"\n{'config (sorted by VALIDATION f1)':<36}{'val_f1':>8}{'prec':>8}{'recall':>8}{'f1':>8}{'auc':>8}{'fpr':>8}")
    for r in results:
        print(f"{r['model']:<36}{r['val_f1']:>8}{r['precision']:>8}{r['recall']:>8}{r['f1']:>8}{r['auc_roc']:>8}{r['fpr']:>8}")
    print(f"\nCHOSEN by validation: {results[0]['model']}  ->  test f1={results[0]['f1']}")

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"seed": SEED, "chosen": results[0]["model"], "results": results}, indent=2))
    print(f"saved -> {out}")


if __name__ == "__main__":
    main()
