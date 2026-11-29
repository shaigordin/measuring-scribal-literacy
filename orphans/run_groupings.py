"""E13 Which grouping do the texts follow by themselves? Clustering without labels.

The paper tests one predefined grouping, the ritual and festival traditions. Scholarship offers
others: genre, as the catalogue divides the corpus; the scribe who wrote a tablet and his circle;
and the date of the script. Here the manuscripts are clustered without any label, and the clusters
are compared with each labelling in turn. A labelling the texts follow by themselves is one that
the clusters reproduce.

Labellings (each on the manuscripts that carry it, 17+ legible words):
  traditions         the reference traditions (Table 1 of the paper)
  genre              main sections of the CTH catalogue, whole corpus (qtm/genres.py)
  genre_sub          lettered subsections of the CTH catalogue, whole corpus
  genre_konkordanz   main CTH section of the CTH number the Konkordanz now gives a manuscript, which
                     is not always TLHdig's (Laroche's) number
  genre_reference    CTH section, on the reference manuscripts only (same texts as `traditions`)
  composition        the CTH number itself, residual bins excluded
  script_date        Old, Middle or New Script (Konkordanz date)
  scribe, scribal_line, scribal_circle   signed manuscripts (qtm/scribes.py), classes with 2+ manuscripts

Representations: spellings (sign 1-3-grams within words: how a text is written), word forms (what
is written), both (the placement model), and the word-category profile (share of agents, deities,
realia ... among a text's words).

Clustering: for a labelling with K classes, the manuscripts that carry it are clustered into K
groups: tf-idf rows reduced to 100 dimensions (truncated SVD), normalised, and k-means (10 starts;
five seeded runs, averaged); the category profiles (square-root shares) go to k-means directly. Agreement with the
labels is the adjusted mutual information (AMI; 0 = chance, 1 = identical) and the adjusted Rand
index (ARI). Both are corrected for chance, so labellings with different numbers of classes can be
compared; a permutation test (labels shuffled, clusters kept) gives the p-value.

Usage: python run_groupings.py TOKENS.csv --out results/<run> [--perm 200]
"""
import argparse
import json
import os

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.metrics import adjusted_mutual_info_score, adjusted_rand_score
from sklearn.preprocessing import normalize

from qtm.corpus import load
from qtm.genres import section_of, subsection_of
from qtm.groups import GROUPSETS, label_map, is_orphan
from qtm.scribes import norm_pub, signed_manuscripts
from run_dating import PERIOD
from run_experiments import MIN_WORDS, SEED
from run_scribes import SPACES, space_matrix

BINS = {"470", "500", "670", "832"}


SEEDS = 5   # k-means runs per labelling and representation; AMI and ARI are their means


def cluster(X, k, dense, seed):
    if not dense:
        dim = min(100, X.shape[1] - 1, X.shape[0] - 1)
        X = normalize(TruncatedSVD(dim, random_state=SEED).fit_transform(X))
    return KMeans(k, n_init=10, random_state=seed).fit_predict(X)


def agreement(labs, y, n_perm, rng):
    """Mean AMI and ARI over the k-means runs; the permutation null uses the first run."""
    amis = [adjusted_mutual_info_score(y, lab) for lab in labs]
    ami = float(np.mean(amis))
    null = np.array([adjusted_mutual_info_score(rng.permutation(y), labs[0]) for _ in range(n_perm)])
    return {"ami": round(ami, 3), "ami_min": round(float(min(amis)), 3), "ami_max": round(float(max(amis)), 3),
            "ari": round(float(np.mean([adjusted_rand_score(y, lab) for lab in labs])), 3),
            "null_ami_mean": round(float(null.mean()), 3), "null_ami_max": round(float(null.max()), 3),
            "p": round(float((1 + (null >= ami).sum()) / (1 + n_perm)), 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tokens")
    ap.add_argument("--out", default="results/run")
    ap.add_argument("--konk-cth", default="labels/konkordanz_cth.csv")
    ap.add_argument("--konk-scribes", default="labels/konkordanz_scribes.csv")
    ap.add_argument("--meta", default="labels/konkordanz_meta.csv")
    ap.add_argument("--book", default="labels/scribes_stbot59.csv")
    ap.add_argument("--perm", type=int, default=200)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    docs = load(a.tokens)
    classes = sorted({c for ws in docs.wclasses for c in ws if isinstance(c, str)})
    docs = docs[docs.n_words >= MIN_WORDS].reset_index(drop=True)
    key = docs.txtid.map(norm_pub)

    lm = label_map(GROUPSETS["literature"])
    labels = pd.DataFrame({"txtid": docs.txtid, "cth": docs.cth_number})
    labels["traditions"] = [lm.get(c) if not is_orphan(t, c) else None for t, c in zip(docs.txtid, docs.cth_number)]
    labels["genre"] = docs.cth_number.map(section_of)
    labels["genre_sub"] = docs.cth_number.map(subsection_of)
    kc = pd.read_csv(a.konk_cth)
    kc = kc.assign(k=kc.publication.map(norm_pub)).drop_duplicates("k").set_index("k").konkordanz_cth
    labels["konkordanz_cth"] = key.map(kc)
    labels["genre_konkordanz"] = labels.konkordanz_cth.map(section_of)
    labels["genre_reference"] = labels.genre.where(labels.traditions.notna())
    labels["composition"] = docs.cth_number.where(~docs.cth_number.isin(BINS) & docs.cth_number.str.match(r"^\d+$"))
    meta = pd.read_csv(a.meta)
    date = meta.assign(k=meta.publication.map(norm_pub)).drop_duplicates("k").set_index("k").date
    labels["script_date"] = key.map(date).map(PERIOD)
    konk = pd.read_csv(a.konk_scribes)
    signed, _ = signed_manuscripts(docs.txtid, a.book, konk)
    labels = labels.merge(signed[["txtid", "scribe_key", "line", "circle"]], on="txtid", how="left") \
        .rename(columns={"scribe_key": "scribe", "line": "scribal_line", "circle": "scribal_circle"})
    labels.to_csv(f"{a.out}/E13_labels.csv", index=False)

    both = labels.konkordanz_cth.notna()
    rep = {"texts": int(len(docs)),
           "konkordanz": {"found": int(both.sum()),
                          "same_cth_number": round(float((labels.konkordanz_cth[both].str.extract(r"^(\d+)")[0]
                                                          == labels.cth[both]).mean()), 3),
                          "same_section": round(float((labels.genre_konkordanz[both] == labels.genre[both]).mean()), 3)}}
    LAB = ["traditions", "genre_reference", "genre", "genre_sub", "genre_konkordanz", "composition", "script_date",
           "scribe", "scribal_line", "scribal_circle"]
    rep["E13"] = {}
    rows = []
    for name in LAB:
        sub = labels[labels[name].notna()]
        sub = sub[sub[name].map(sub[name].value_counts()) >= 2]
        idx = sub.index.to_numpy()
        y = sub[name].to_numpy()
        k = len(set(y))
        rep["E13"][name] = {"n": int(len(y)), "classes": k}
        for sp in SPACES:
            X = space_matrix(docs.loc[idx], sp, classes)
            labs = [cluster(X, k, sp == "categories", SEED + i) for i in range(SEEDS)]
            r = agreement(labs, y, a.perm if k <= 50 else max(20, a.perm // 4), np.random.default_rng(SEED))
            rep["E13"][name][sp] = r
            rows.append({"labelling": name, "space": sp, "n": len(y), "classes": k, **r})
        print("E13", name, json.dumps(rep["E13"][name]), flush=True)
    pd.DataFrame(rows).to_csv(f"{a.out}/E13_agreement.csv", index=False)
    with open(f"{a.out}/E13_report.json", "w") as f:
        json.dump(rep, f, indent=2, ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
