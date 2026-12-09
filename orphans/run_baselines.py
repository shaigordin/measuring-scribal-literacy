"""E15 Classifier comparison: is the nearest normalised centroid (QTM) a reasonable choice of classifier?

The same reference manuscripts and labels as E1 (literature-defined traditions, >= 17 words), the same
tf-idf features (word forms + within-word sign 1-3-grams, "both"), and the same stratified 10-fold split
for every model:

  centroid   QTM: cosine to the normalised class centroid (run_experiments.py, qtm.assign)
  logreg     multinomial logistic regression on the same tf-idf rows (C chosen by inner 3-fold CV)
  svm        linear SVM (one-vs-rest) on the same tf-idf rows (C chosen by inner 3-fold CV)
  enc:<m>    frozen pretrained encoder (mean-pooled last layer of the transliterated word forms),
             then logistic regression (C chosen by inner 3-fold CV); no fine-tuning

Each model is scored on (a) whole held-out manuscripts and (b) word windows cut from them
(k = 5, 10, 17 words, 3 windows per k, manuscripts of >= 40 words), the fragment case. As for QTM's
margin (E2), each model's undecided rule is the gap between its top and runner-up score; the smallest
gap at which the pooled windows reach 80% precision is found for each model, and the share of
windows it keeps is reported ("kept at 80%").

Second opinion: the linear SVM, trained on every reference manuscript, is also applied to every
manuscript that is not a reference manuscript (orphans and the residual bins, >= 5 legible words),
with its own undecided rule from above. E15_svm_second_opinion.csv lists, for each, QTM's assignment
and the SVM's, with the five words that support each most. For the orphans, the report compares
the two: how often they agree, how many of their ten most decisive features they share, and how
much of each model's decision is evidence against the class it chooses (negative terms of the margin).

Usage: python run_baselines.py TOKENS.csv --out results/<run> [--encoders xlm-roberta-base google/byt5-small]
"""
import argparse
import json
import os
import time

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC

from qtm.assign import assign, centroids, scores
from qtm.corpus import load
from qtm.features import tokens
from qtm.groups import ABSTRACT, GROUPSETS, HISTORICAL, RESIDUE, label_map, is_orphan
from run_experiments import MIN_WORDS, SEED, featurise

KS = (5, 10, 17)
REPS = 3
MIN_LONG = 40
TARGET = 0.8
GRID = {"C": [0.1, 1, 10, 100]}
CHOSEN = {}


def gap(S):
    s = np.sort(S, axis=1)
    return s[:, -1] - s[:, -2]


def windows(docs, rng):
    """(row index in docs, k, word-window dict) for every manuscript of >= MIN_LONG words."""
    out = []
    for i, (_, d) in enumerate(docs.iterrows()):
        if d.n_words < MIN_LONG:
            continue
        for k in KS:
            for _ in range(REPS):
                s = int(rng.integers(0, d.n_words - k + 1))
                out.append((i, k, {"words": d.words[s:s + k], "signs": d.signs[s:s + k]}))
    return out


def kept_at(hit, g, target=TARGET):
    """Smallest gap (data-driven thresholds) at which precision >= target; share kept there."""
    order = np.argsort(-g)
    prec = np.cumsum(hit[order]) / np.arange(1, len(g) + 1)
    ok = np.where(prec >= target)[0]
    ok = ok[ok >= 50]                     # as calibrate_margin: at least 50 decisions
    if not len(ok):
        return 0.0, None
    j = ok.max()
    return float((j + 1) / len(g)), float(g[order[j]])


def evaluate(name, fit_predict, y, win, folds):
    """fit_predict(train_idx, test_idx, win_idx) -> (labels_order, S_test, S_win)."""
    pred = np.empty(len(y), dtype=object)
    wpred = np.empty(len(win), dtype=object)
    wgap = np.zeros(len(win))
    wrow = np.array([w[0] for w in win])
    t0 = time.time()
    for tr, te in folds:
        wi = np.where(np.isin(wrow, te))[0]
        labs, S, Sw = fit_predict(tr, te, wi)
        pred[te] = labs[S.argmax(1)]
        if len(wi):
            wpred[wi] = labs[Sw.argmax(1)]
            wgap[wi] = gap(Sw)
    wtrue = y[wrow]
    whit = (wpred == wtrue)
    wk = np.array([w[1] for w in win])
    share, thr = kept_at(whit.astype(float), wgap)
    res = {"model": name,
           "acc": round(float(np.mean(pred == y)), 3),
           "balanced_acc": round(float(balanced_accuracy_score(y, pred.astype(str))), 3),
           "windows": int(len(win)),
           "window_acc": {int(k): round(float(whit[wk == k].mean()), 3) for k in KS},
           "kept_at_80": round(share, 3), "gap_at_80": thr,
           "seconds": round(time.time() - t0, 1)}
    print(json.dumps(res), flush=True)
    return res


def tfidf_models(sub, y, win):
    vec, X = featurise(sub, "both")
    Xw = vec.transform([tokens(w[2], "both") for w in win])

    def centroid(tr, te, wi):
        C, labs = centroids(X[tr], y[tr])
        return labs, scores(X[te], C), scores(Xw[wi], C)

    def linear(est):
        # C is chosen once, by 3-fold cross-validation on all reference manuscripts, and then fixed,
        # so that the undecided rule found on the windows belongs to one model (this favours the
        # linear models slightly, not QTM, which has nothing to tune)
        est = GridSearchCV(est, GRID, cv=3, n_jobs=-1).fit(X, y).best_estimator_
        CHOSEN[type(est).__name__] = float(est.C)

        def fp(tr, te, wi):
            m = clone(est).fit(X[tr], y[tr])
            return m.classes_, m.decision_function(X[te]), m.decision_function(Xw[wi])
        return fp

    return {"centroid (QTM)": centroid,
            "logistic regression": linear(LogisticRegression(max_iter=3000)),
            "linear SVM": linear(LinearSVC(max_iter=20000))}


def embed(model_name, texts, batch=16, max_len=512):
    import torch
    from transformers import AutoModel, AutoTokenizer
    torch.manual_seed(SEED)
    tok = AutoTokenizer.from_pretrained(model_name)
    model = AutoModel.from_pretrained(model_name)
    enc = model.get_encoder() if model.config.is_encoder_decoder else model
    enc.eval()
    order = np.argsort([len(t) for t in texts])        # length-sorted batches: less padding
    out = np.zeros((len(texts), enc.config.hidden_size if hasattr(enc.config, "hidden_size") else enc.config.d_model),
                   dtype=np.float32)
    with torch.inference_mode():
        for b in range(0, len(texts), batch):
            idx = order[b:b + batch]
            t = tok([texts[i] for i in idx], padding=True, truncation=True, max_length=max_len, return_tensors="pt")
            h = enc(input_ids=t["input_ids"], attention_mask=t["attention_mask"]).last_hidden_state
            m = t["attention_mask"].unsqueeze(-1).float()
            out[idx] = ((h * m).sum(1) / m.sum(1)).numpy()
    return out


def encoder_model(model_name, sub, win, cache):
    path = os.path.join(cache, model_name.replace("/", "__") + ".npz")
    if os.path.exists(path):
        z = np.load(path)
        E, Ew = z["E"], z["Ew"]
    else:
        text = lambda ws: " ".join(ws)
        E = embed(model_name, [text(d.words) for _, d in sub.iterrows()])
        Ew = embed(model_name, [text(w[2]["words"]) for w in win])
        np.savez_compressed(path, E=E, Ew=Ew)

    def fp(tr, te, wi):
        sc = StandardScaler().fit(E[tr])
        m = GridSearchCV(LogisticRegression(max_iter=3000), {"C": [0.01, 0.1, 1, 10]}, cv=3, n_jobs=-1)
        m = m.fit(sc.transform(E[tr]), y_global[tr]).best_estimator_
        return m.classes_, m.decision_function(sc.transform(E[te])), m.decision_function(sc.transform(Ew[wi]))
    return fp


y_global = None


def second_opinion(docs, sub, y, margin, svm_gap, out):
    vec, X = featurise(sub, "both")
    names = vec.get_feature_names_out()
    C, labs = centroids(X, y)
    m = LinearSVC(C=CHOSEN["LinearSVC"], max_iter=20000).fit(X, y)
    W, wl = m.coef_, m.classes_
    rest = docs[~docs.txtid.isin(set(sub.txtid)) & (docs.n_words >= 5)].reset_index(drop=True)
    Xo = vec.transform([tokens(r, "both") for _, r in rest.iterrows()])
    S = scores(Xo, C)
    pc, _, gc = assign(S, labs, margin)
    D = m.decision_function(Xo)
    ps, _, gs = assign(D, wl, svm_gap)
    Xd = Xo.toarray()
    show = lambda idx: "; ".join(names[i].lstrip("§") + (" (signs)" if names[i].startswith("§") else "") for i in idx)
    rows, overlap = [], []
    # evidence against the chosen class, on the orphans each model assigns: share of the fragment's
    # features with a negative term in the margin, and the negative terms' sum relative to the positive
    against = {"qtm": [], "svm": []}
    mass = {"qtm": [], "svm": []}
    for i in range(len(rest)):
        rc, rs = np.argsort(-S[i]), np.argsort(-D[i])
        tc = Xd[i] * (C[rc[0]] - C[rc[1]])
        ts = Xd[i] * (W[rs[0]] - W[rs[1]])
        top_c, top_s = np.argsort(-tc)[:10], np.argsort(-ts)[:10]
        nz = Xd[i] > 0
        for k, t, p in (("qtm", tc, pc[i]), ("svm", ts, ps[i])):
            if rest.orphan[i] and p is not None:
                against[k].append(float((t[nz] < 0).mean()))
                mass[k].append(float(-t[t < 0].sum() / t[t > 0].sum()))
        if rest.orphan[i] and pc[i] is not None and ps[i] is not None and pc[i] == ps[i]:
            overlap.append(len(set(top_c) & set(top_s)) / 10)
        rows.append({"txtid": rest.txtid[i], "filed_under": rest.cth_number[i], "orphan": bool(rest.orphan[i]),
                     "n_words": int(rest.n_words[i]),
                     "qtm_assigned": pc[i], "qtm_gap": round(float(gc[i]), 4), "qtm_words": show(top_c[:5]),
                     "svm_assigned": ps[i], "svm_gap": round(float(gs[i]), 4), "svm_words": show(top_s[:5])})
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(out, "E15_svm_second_opinion.csv"), index=False)
    o = df[df.orphan]
    both = o[o.qtm_assigned.notna() & o.svm_assigned.notna()]
    return {"svm_C": float(m.C), "orphans": int(len(o)),
            "qtm_assigned": int(o.qtm_assigned.notna().sum()), "svm_assigned": int(o.svm_assigned.notna().sum()),
            "svm_only": int((o.qtm_assigned.isna() & o.svm_assigned.notna()).sum()),
            "qtm_only": int((o.qtm_assigned.notna() & o.svm_assigned.isna()).sum()),
            "both": int(len(both)), "same": int((both.qtm_assigned == both.svm_assigned).sum()),
            "same_share": round(float((both.qtm_assigned == both.svm_assigned).mean()), 3),
            "top10_shared_mean": round(float(np.mean(overlap)), 3),
            "svm_features_against_share": round(float(np.mean(against["svm"])), 3),
            "qtm_features_against_share": round(float(np.mean(against["qtm"])), 3),
            "svm_against_to_for_mass": round(float(np.mean(mass["svm"])), 3),
            "qtm_against_to_for_mass": round(float(np.mean(mass["qtm"])), 3),
            "svm_negative_weight_share": round(float((W < 0).mean()), 3),
            "centroid_negative_weight_share": round(float((C < 0).mean()), 3)}


def main():
    global y_global
    ap = argparse.ArgumentParser()
    ap.add_argument("tokens")
    ap.add_argument("--out", required=True, help="run folder with report.json (QTM's margin)")
    ap.add_argument("--encoders", nargs="*", default=["xlm-roberta-base", "google/byt5-small"])
    ap.add_argument("--cache", default="data/embeddings")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    os.makedirs(a.cache, exist_ok=True)

    lit = label_map(GROUPSETS["literature"])
    # load exactly as run_experiments.py does, so the reference set is the same as E1's
    allcths = sorted({str(c) for g in (HISTORICAL, ABSTRACT, GROUPSETS["literature"], RESIDUE)
                      for cs in g.values() for c in cs} | {"470"})
    docs = load(a.tokens, cths=allcths)
    docs["orphan"] = [is_orphan(t, c) for t, c in zip(docs.txtid, docs.cth_number)]
    sub = docs[~docs.orphan & (docs.n_words >= MIN_WORDS) & docs.cth_number.isin(lit)].reset_index(drop=True)
    y = sub.cth_number.map(lit).to_numpy()
    y_global = y
    rng = np.random.default_rng(SEED)
    win = windows(sub, rng)
    folds = list(StratifiedKFold(10, shuffle=True, random_state=SEED).split(np.zeros(len(y)), y))

    rows = []
    for name, fp in tfidf_models(sub, y, win).items():
        rows.append(evaluate(name, fp, y, win, folds))
    for m in a.encoders:
        rows.append(evaluate(f"frozen {m} + logistic regression", encoder_model(m, sub, win, a.cache), y, win, folds))

    margin = json.load(open(os.path.join(a.out, "report.json")))["E2_abstention"]["margin"]
    svm_gap = next(r["gap_at_80"] for r in rows if r["model"] == "linear SVM")
    second = second_opinion(docs, sub, y, margin, svm_gap, a.out)
    print(json.dumps(second), flush=True)
    report = {"protocol": {"folds": 10, "seed": SEED, "texts": int(len(y)), "classes": int(len(set(y))),
                           "window_k": list(KS), "windows_per_k": REPS, "window_min_words": MIN_LONG,
                           "precision_target": TARGET, "C_chosen": CHOSEN},
              "models": rows, "svm_second_opinion": second}
    json.dump(report, open(os.path.join(a.out, "E15_baselines.json"), "w"), indent=1)
    pd.DataFrame([{k: v for k, v in r.items() if k != "window_acc"} | {f"window_acc_k{k}": v for k, v in
                                                                         r["window_acc"].items()} for r in rows]
                 ).to_csv(os.path.join(a.out, "E15_baselines.csv"), index=False)


if __name__ == "__main__":
    main()
