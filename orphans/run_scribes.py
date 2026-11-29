"""E14 Scribes: do the manuscripts of one scribe, family line or circle spell alike?

The ritual and festival traditions are recognised by what a text names, hardly by how it is
spelled (E7). Scribes are the opposite case: a scribe copies many compositions but keeps his own
habits. This experiment asks how far the same method recovers scribes, and whether scribes who are
closely related in the prosopography spell more alike.

Signed manuscripts and relations: qtm/scribes.py (Hittite Scribal Circles, StBoT 59, 2015, §2.2 and chapters 5-6,
plus the scribes named in the Konkordanz notes).

E14a  The signed manuscripts in TLHdig: how many, how many scribes, lines and circles, and
      how many manuscripts share a composition with another manuscript of the same scribe.
E14b  Placement: leave-one-out nearest-centroid accuracy for the scribe (scribes with at least two
      manuscripts), the line and the circle, in four representations: spellings (sign 1-3-grams),
      word forms, both (the main model) and the word-category profile (share of each category).
      Baselines: the largest class; labels shuffled freely; labels shuffled only among manuscripts
      of the same composition (CTH number) and of the same genre (CTH catalogue section). A scribe
      copies particular compositions, so whatever the composition explains survives these shuffles;
      accuracy above them is the scribe beyond his texts.
E14c  Layers (as E7a): which layer identifies a scribe or circle, content (logograms, foreign words,
      Hittite lexicon) or habit (spelling choice against the same words collapsed).
E14d  Network against spelling (Mantel test): Spearman correlation of the prosopographical distance
      (0 same scribe, 1 same line, 2 same circle, 3 different circles) with the cosine distance of
      two manuscripts, against 1,000 permutations of the manuscripts' places in the prosopography,
      freely and within genre; and the same with pairs of the same composition left out.

Usage: python run_scribes.py TOKENS.csv --out results/<run> [--perm 200]
"""
import argparse
import json
import os

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.preprocessing import normalize

from qtm.assign import assign, loo_scores
from qtm.corpus import load
from qtm.features import tokens, vectorizer
from qtm.layers import variable_words
from qtm.scribes import prosopographic_distance, signed_manuscripts
from run_experiments import MIN_WORDS, SEED
from run_profiles import LAYERS, layer_matrix
from qtm.genres import section_of

SPACES = ("signs", "words", "both", "categories")


def category_matrix(docs, classes):
    """Share of each word category among a text's classified words (dense, unit length rows)."""
    M = np.array([[sum(1 for c in d["wclasses"] if c == k) for k in classes] for _, d in docs.iterrows()], float)
    M = M / np.maximum(M.sum(1, keepdims=True), 1)
    return normalize(np.sqrt(M))          # Hellinger: cosine of square-root shares


def space_matrix(docs, space, classes):
    if space == "categories":
        return category_matrix(docs, classes)
    return vectorizer().fit_transform([tokens(d, space) for _, d in docs.iterrows()])


def loo_acc(X, y):
    return float(np.mean(assign(*loo_scores(X, y))[0] == y))


def shuffle_within(y, strata, rng):
    p = y.copy()
    for s in np.unique(strata):
        i = np.flatnonzero(strata == s)
        p[i] = rng.permutation(y[i])
    return p


def placement(X, y, strata, n_perm):
    rng = np.random.default_rng(SEED)
    acc = loo_acc(X, y)
    out = {"acc": round(acc, 3), "n": int(len(y)), "classes": int(len(set(y))),
           "majority": round(float(pd.Series(y).value_counts(normalize=True).iloc[0]), 3)}
    draws = {"free": lambda: rng.permutation(y)}
    for name, s in strata.items():
        draws[f"within_{name}"] = (lambda s=s: shuffle_within(y, s, rng))
    for name, draw in draws.items():
        null = np.array([loo_acc(X, draw()) for _ in range(n_perm)])
        out[f"null_{name}"] = round(float(null.mean()), 3)
        out[f"p_{name}"] = round(float((1 + (null >= acc).sum()) / (1 + n_perm)), 4)
    return out


def mantel(D_net, D_sp, valid, perm_groups, n_perm, rng):
    """Spearman r between two distance matrices over the valid pairs, with permutation null.
    A permutation reassigns the manuscripts' places in the prosopography (rows/columns of D_net
    together), within each group of `perm_groups`."""
    iu = np.triu_indices(len(D_net), 1)
    ok = valid[iu]
    r = spearmanr(D_net[iu][ok], D_sp[iu][ok]).statistic
    null = []
    for _ in range(n_perm):
        p = shuffle_within(np.arange(len(D_net)), perm_groups, rng)
        Dp, Vp = D_net[np.ix_(p, p)], valid[np.ix_(p, p)]
        okp = Vp[iu] & ok
        null.append(spearmanr(Dp[iu][okp], D_sp[iu][okp]).statistic)
    null = np.array(null)
    return {"r": round(float(r), 3), "pairs": int(ok.sum()), "null_mean": round(float(np.nanmean(null)), 3),
            "p": round(float((1 + (null >= r).sum()) / (1 + n_perm)), 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tokens")
    ap.add_argument("--out", default="results/run")
    ap.add_argument("--konk-scribes", default="labels/konkordanz_scribes.csv",
                    help="snapshot of the Konkordanz scribe notes (python -m qtm.scribes data/konkordanz labels)")
    ap.add_argument("--book", default="labels/scribes_stbot59.csv")
    ap.add_argument("--perm", type=int, default=200)
    ap.add_argument("--mantel-perm", type=int, default=1000)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    docs = load(a.tokens)
    konk = pd.read_csv(a.konk_scribes) if os.path.exists(a.konk_scribes) else None
    signed, agree = signed_manuscripts(docs.txtid, a.book, konk)
    d = docs.merge(signed, on="txtid")
    d["section"] = d.cth_number.map(section_of)
    d["n_ok"] = d.n_words >= MIN_WORDS
    d.drop(columns=["words", "translits", "signs", "langs", "wclasses", "layers"], errors="ignore") \
        .to_csv(f"{a.out}/E14_signed_manuscripts.csv", index=False)
    d = d[d.n_ok].reset_index(drop=True)
    classes = sorted({c for ws in docs.wclasses for c in ws if isinstance(c, str)})

    per_scribe = d[d.scribe_key.notna()].groupby("scribe_key").size()
    same_comp = d[d.scribe_key.notna()].groupby("scribe_key").cth_number.agg(lambda s: s.duplicated(keep=False).sum()).sum()
    rep = {"E14a": {"signed_in_tlhdig": int(len(signed)), "from_book": int((signed.source != "Konkordanz").sum()),
                    "from_konkordanz": int((signed.source == "Konkordanz").sum()),
                    "konkordanz_rows": int(0 if konk is None else len(konk)), **agree,
                    "with_min_words": int(len(d)), "named": int(d.scribe_key.notna().sum()),
                    "scribes": int(per_scribe.size), "scribes_2plus": int((per_scribe >= 2).sum()),
                    "mss_of_scribes_2plus": int(per_scribe[per_scribe >= 2].sum()),
                    "mss_sharing_composition_with_same_scribe": int(same_comp),
                    "lines": d.line.value_counts().to_dict(), "circles": d.circle.value_counts().to_dict(),
                    "sections": d.section.value_counts().to_dict()}}
    print("E14a", json.dumps(rep["E14a"], ensure_ascii=False), flush=True)

    levels = {}
    s2 = d[d.scribe_key.map(per_scribe).fillna(0) >= 2]
    levels["scribe"] = (s2, s2.scribe_key.to_numpy())
    for lev in ("line", "circle"):
        sub = d[d[lev].notna()]
        sub = sub[sub[lev].map(sub[lev].value_counts()) >= 2]
        levels[lev] = (sub, sub[lev].to_numpy())

    # E14b placement
    rep["E14b"] = {}
    for lev, (sub, y) in levels.items():
        sub = sub.reset_index(drop=True)
        strata = {"composition": sub.cth_number.to_numpy(), "genre": sub.section.to_numpy()}
        rep["E14b"][lev] = {sp: placement(space_matrix(sub, sp, classes), y, strata, a.perm) for sp in SPACES}
        print("E14b", lev, json.dumps(rep["E14b"][lev], ensure_ascii=False), flush=True)

    # E14c layers
    variable = variable_words(docs[docs.n_words >= MIN_WORDS])
    rep["E14c"] = {}
    for lev, (sub, y) in levels.items():
        sub = sub.reset_index(drop=True)
        rep["E14c"][lev] = {}
        for layer in LAYERS:
            _, XL, _ = layer_matrix(sub, layer, variable)
            has = np.asarray(XL.getnnz(axis=1) > 0)
            ys = y[has]
            keep = pd.Series(ys).map(pd.Series(ys).value_counts()).to_numpy() >= 2
            if keep.sum() < 4 or len(set(ys[keep])) < 2:
                continue
            Xk, yk = XL[has][keep], ys[keep]
            rng = np.random.default_rng(SEED)
            null = np.mean([loo_acc(Xk, rng.permutation(yk)) for _ in range(a.perm)])
            rep["E14c"][lev][layer] = {"acc": round(loo_acc(Xk, yk), 3), "null": round(float(null), 3), "n": int(len(yk))}
        print("E14c", lev, json.dumps(rep["E14c"][lev], ensure_ascii=False), flush=True)

    # E14d network against spelling
    net = d[d.scribe_key.notna() | d.line.notna()].reset_index(drop=True)
    recs = net[["scribe_key", "line", "circle"]].to_dict("records")
    n = len(net)
    D_net = np.full((n, n), np.nan)
    for i in range(n):
        for j in range(i + 1, n):
            v = prosopographic_distance(recs[i], recs[j])
            if v is not None:
                D_net[i, j] = D_net[j, i] = v
    valid = ~np.isnan(D_net)
    D_net = np.nan_to_num(D_net, nan=-1)
    same_comp = net.cth_number.to_numpy()[:, None] == net.cth_number.to_numpy()[None, :]
    rep["E14d"] = {"manuscripts": n}
    rng = np.random.default_rng(SEED)
    for sp in SPACES:
        X = space_matrix(net, sp, classes)
        Xd = X.toarray() if hasattr(X, "toarray") else X
        D_sp = 1 - Xd @ Xd.T
        res = {"free": mantel(D_net, D_sp, valid, np.zeros(n), a.mantel_perm, rng),
               "within_genre": mantel(D_net, D_sp, valid, net.section.to_numpy(), a.mantel_perm, rng),
               "no_same_composition": mantel(D_net, D_sp, valid & ~same_comp, np.zeros(n), a.mantel_perm, rng)}
        iu = np.triu_indices(n, 1)
        ok = valid[iu]
        res["mean_distance_by_level"] = {int(k): round(float(v), 3) for k, v in
                                         pd.Series(D_sp[iu][ok]).groupby(D_net[iu][ok]).mean().items()}
        res["pairs_by_level"] = {int(k): int(v) for k, v in pd.Series(D_net[iu][ok]).value_counts().sort_index().items()}
        rep["E14d"][sp] = res
        print("E14d", sp, json.dumps(res), flush=True)

    with open(f"{a.out}/E14_report.json", "w") as f:
        json.dump(rep, f, indent=2, ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
