"""E16 Tradition tree: do the ten traditions nest into larger groups, and can a fragment that is too
short for a tradition still be assigned to a group of traditions?

Same reference manuscripts, labels and tf-idf features ("both") as E1/E15.

1. Tree. Each tradition is the normalised centroid of its reference manuscripts (as in QTM), on the
   distinctive features: those found in fewer than a quarter of the reference manuscripts (the
   frequent ones weigh in every tradition's profile alike; E11b). The ten centroids are clustered by
   average linkage on cosine distance (UPGMA). Branch support: the features are
   resampled with replacement (B bootstrap replicates, as in phylogenetic stemmatology), the
   centroids recomputed on the resampled columns and the tree rebuilt; a branch's support is the
   share of replicates that contain the same set of traditions as one branch. The same is done
   for the compositions (CTH numbers with >= MIN_COMP reference manuscripts) for the appendix
   figure, and each tradition is checked for whether its compositions form one branch of their own.

2. Classifying down the tree. A fragment is first classified as in QTM (flat, ten traditions, margin
   tau from E2). If QTM abstains, the fragment descends the tradition tree from the root: at each
   branching it is scored against the centroids of the two branches (the normalised mean of all
   reference manuscripts below each) and goes on only if one leads by at least tau_branch; it stops
   at the deepest branch of two or more traditions reached ("assigned to a group"); a single
   tradition is only ever assigned by QTM's own rule. tau_branch is calibrated like QTM's margin:
   on word windows (3-40 words) cut from held-out manuscripts (10-fold) on which QTM abstains, it is
   the smallest margin at which the groups assigned reach 80% precision. The validation reports, for the windows, how many
   are assigned to a tradition, to a group only, or to nothing, and how often the answer is right
   (the true tradition is the one assigned, or lies inside the group assigned).

3. Orphans (CTH 470 and EBo, >= 5 legible words) and the other residual bins get the same treatment.

4. Scribes. If E14_signed_manuscripts.csv (run_scribes.py) is in the run folder, each signed
   manuscript gets its tradition (its reference label, or QTM's assignment); for every scribe with
   at least two such manuscripts, the smallest branch of the tree that holds all his traditions is
   found. A scribe "crosses the main split" if that branch holds more than half of the traditions.

Writes E16_tree.json (tree, support, validation, orphan counts per node), E16_composition_tree.json
(linkage of the compositions with their traditions) and E16_orphan_nodes.csv.

Usage: python run_tree.py TOKENS.csv --out results/<run> [--boot 1000]
"""
import argparse
import json
import os

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import linkage, to_tree
from scipy.spatial.distance import pdist
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import normalize

from qtm.assign import assign, centroids, scores
from qtm.corpus import load
from qtm.features import tokens
from qtm.groups import ABSTRACT, GROUPSETS, HISTORICAL, RESIDUE, label_map, is_orphan
from run_experiments import MIN_WORDS, SEED, featurise

KS = (3, 5, 8, 10, 17, 25, 40)
REPS = 2
TARGET = 0.8
MIN_COMP = 3
COMMON = 0.25            # as E11b: features in at least a quarter of the reference manuscripts


def tree_of(C, labels):
    """Average-linkage tree on cosine distance; returns linkage and the leaf sets of all branches."""
    Z = linkage(pdist(C, "cosine"), "average")
    root = to_tree(Z)
    nodes = []

    def walk(n):
        if n.is_leaf():
            return frozenset([labels[n.id]])
        s = walk(n.left) | walk(n.right)
        nodes.append((s, walk_cache[n.left.id], walk_cache[n.right.id]))
        walk_cache[n.id] = s
        return s
    walk_cache = {}

    def leaves(n):
        if n.is_leaf():
            walk_cache[n.id] = frozenset([labels[n.id]])
        else:
            leaves(n.left), leaves(n.right)
            walk_cache[n.id] = walk_cache[n.left.id] | walk_cache[n.right.id]
            nodes.append((walk_cache[n.id], walk_cache[n.left.id], walk_cache[n.right.id]))
    leaves(root)
    return Z, nodes, root


def support(Xcols_fn, labels, clades, boot, rng, d):
    """Share of bootstrap replicates (features resampled) in which each clade appears."""
    hits = {c: 0 for c in clades}
    for _ in range(boot):
        w = np.bincount(rng.integers(0, d, d), minlength=d).astype(float)
        Cb = normalize(Xcols_fn(w))
        _, nb, _ = tree_of(Cb, labels)
        found = {n[0] for n in nb}
        for c in clades:
            hits[c] += c in found
    return {c: hits[c] / boot for c in clades}


def windows(sub, idx, rng):
    out = []
    for i in idx:
        d = sub.iloc[i]
        for k in KS:
            if d.n_words < k:
                continue
            for _ in range(REPS):
                s = int(rng.integers(0, d.n_words - k + 1))
                out.append((i, k, {"words": d.words[s:s + k], "signs": d.signs[s:s + k]}))
    return out


def branch_centroids(X, y, nodes):
    """For each internal branching: normalised centroids of its two branches."""
    out = []
    for s, a, b in nodes:
        ca = normalize(np.asarray(X[np.isin(y, list(a))].sum(0)))
        cb = normalize(np.asarray(X[np.isin(y, list(b))].sum(0)))
        out.append((s, a, b, np.vstack([ca, cb])))
    return out


def descend(x, bc, root_set, tau_b):
    """Deepest branch reached from the root with a lead >= tau_b at every step (None if none)."""
    by_set = {s: (a, b, C) for s, a, b, C in bc}
    cur, reached, gaps = root_set, None, []
    while cur in by_set:
        a, b, C = by_set[cur]
        s = scores(x, C).ravel()
        g = abs(s[0] - s[1])
        nxt = a if s[0] > s[1] else b
        if g < tau_b or len(nxt) < 2:
            break
        cur = nxt
        reached = cur
        gaps.append(g)
    return reached, gaps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tokens")
    ap.add_argument("--out", required=True)
    ap.add_argument("--boot", type=int, default=1000)
    a = ap.parse_args()
    rng = np.random.default_rng(SEED)

    lit = label_map(GROUPSETS["literature"])
    allcths = sorted({str(c) for g in (HISTORICAL, ABSTRACT, GROUPSETS["literature"], RESIDUE)
                      for cs in g.values() for c in cs} | {"470"})
    docs = load(a.tokens, cths=allcths)
    docs["orphan"] = [is_orphan(t, c) for t, c in zip(docs.txtid, docs.cth_number)]
    sub = docs[~docs.orphan & (docs.n_words >= MIN_WORDS) & docs.cth_number.isin(lit)].reset_index(drop=True)
    y = sub.cth_number.map(lit).to_numpy()
    comp = sub.cth_number.astype(str).to_numpy()
    tau = json.load(open(os.path.join(a.out, "report.json")))["E2_abstention"]["margin"]

    vec, X = featurise(sub, "both")
    X = X.tocsr()
    dist = np.asarray((X > 0).mean(0)).ravel() < COMMON
    Xd = X[:, np.where(dist)[0]]
    d = Xd.shape[1]

    # ---- 1. tradition tree and support
    C, labs = centroids(X, y)
    labs = list(labs)
    Cd, _ = centroids(Xd, y)
    Z, nodes, root = tree_of(Cd, labs)
    S_raw = np.asarray(np.vstack([Xd[y == l].sum(0) for l in labs]))      # class sums
    sup = support(lambda w: S_raw * w, labs, [n[0] for n in nodes], a.boot, rng, d)
    sim = 1 - pdist(Cd, "cosine")

    # compositions
    vc = pd.Series(comp).value_counts()
    keep = sorted(vc[vc >= MIN_COMP].index, key=lambda c: (lit[c], c))
    comp_trad = {c: lit[c] for c in keep}
    Sc = np.asarray(np.vstack([Xd[comp == c].sum(0) for c in keep]))
    Zc, nodes_c, _ = tree_of(normalize(Sc), keep)
    sup_c = support(lambda w: Sc * w, keep, [n[0] for n in nodes_c], min(a.boot, 200), rng, d)
    mono = {}
    for t in labs:
        mine = frozenset(c for c in keep if comp_trad[c] == t)
        if len(mine) < 2:
            mono[t] = {"compositions": len(mine), "one_branch": None}
            continue
        smallest = min((n[0] for n in nodes_c if mine <= n[0]), key=len)
        mono[t] = {"compositions": len(mine), "one_branch": smallest == mine,
                   "smallest_branch_size": len(smallest),
                   "others_in_branch": sorted(smallest - mine)}

    # ---- 2. calibrate tau_branch on held-out windows (10-fold)
    folds = list(StratifiedKFold(10, shuffle=True, random_state=SEED).split(np.zeros(len(y)), y))
    rows = []
    for tr, te in folds:
        v, Xtr = featurise(sub.iloc[tr], "both")
        Ctr, ltr = centroids(Xtr, y[tr])
        dtr = np.asarray((Xtr > 0).mean(0)).ravel() < COMMON
        _, ntr, rtr = tree_of(centroids(Xtr[:, np.where(dtr)[0]], y[tr])[0], list(ltr))
        bc = branch_centroids(Xtr.tocsr(), y[tr], ntr)
        by_set = {s: (a_, b_, Cb) for s, a_, b_, Cb in bc}
        win = windows(sub, te, rng)
        Xw = v.transform([tokens(w[2], "both") for w in win])
        flat, _, gflat = assign(scores(Xw, Ctr), ltr, tau)
        root_set = frozenset(ltr)
        for j, (i, k, _) in enumerate(win):
            x = Xw[j]
            # record every branch decision along the true path's first wrong turn: all decisions
            # the fragment would take from the root down (greedy), with their gap and correctness
            cur, steps = root_set, []
            while cur in by_set:
                a_, b_, Cb = by_set[cur]
                s = scores(x, Cb).ravel()
                nxt = a_ if s[0] > s[1] else b_
                if len(nxt) < 2:          # a single tradition is QTM's own decision
                    break
                steps.append((abs(float(s[0] - s[1])), y[i] in nxt, len(nxt)))
                if y[i] not in nxt:
                    break
                cur = nxt
            rows.append({"i": int(i), "k": k, "true": y[i], "flat": flat[j] if flat[j] is not None else "",
                         "flat_gap": float(gflat[j]),
                         "steps": steps})
    W = pd.DataFrame(rows)
    def group_answer(steps, t):
        """(reached, right) for the descent with threshold t; reached False if no step taken."""
        reached, right = False, True
        for g, ok, _ in steps:
            if g < t:
                break
            reached = True
            if not ok:
                right = False
                break
        return reached, right
    abst = W[W.flat == ""]
    tau_b = None
    for m in np.arange(0, 0.5, 0.001):
        res = [group_answer(st, m) for st in abst.steps]
        got = [ok for re_, ok in res if re_]
        if len(got) > 50 and np.mean(got) >= TARGET:
            tau_b = float(m)
            break

    # evaluate the full rule on the windows: flat tradition if QTM decides, else deepest branch
    def outcome(r):
        if r.flat != "":
            return "tradition", r.flat == r.true
        reached, ok = group_answer(r.steps, tau_b)
        return ("group", ok) if reached else ("none", None)
    def group_size(r):
        if r.flat != "":
            return 1
        size = None
        for g, ok, sz in r.steps:
            if g < tau_b:
                break
            size = sz
        return size       # traditions in the group reached (None: none reached)
    oc = W.apply(outcome, axis=1, result_type="expand")
    W["level"], W["right"] = oc[0], oc[1]
    W["size"] = W.apply(group_size, axis=1)
    val = {"windows": int(len(W)), "tau": tau, "tau_branch": tau_b,
           "share": W.level.value_counts(normalize=True).round(3).to_dict(),
           "precision": {lv: round(float(W[W.level == lv].right.astype(float).mean()), 3)
                         for lv in ("tradition", "group")},
           "group_by_size": {int(sz): {"share_of_windows": round(float(len(g) / len(W)), 3),
                                       "precision": round(float(g.right.astype(float).mean()), 3)}
                             for sz, g in W[W.level == "group"].groupby("size")},
           "by_k": {int(k): {"tradition": round(float((g.level == "tradition").mean()), 3),
                             "group": round(float((g.level == "group").mean()), 3)}
                    for k, g in W.groupby("k")}}

    # ---- 3. orphans and residual bins
    bc = branch_centroids(X, y, nodes)
    rest = docs[~docs.txtid.isin(set(sub.txtid)) & (docs.n_words >= 5)].reset_index(drop=True)
    Xo = vec.transform([tokens(r, "both") for _, r in rest.iterrows()])
    flat, _, gflat = assign(scores(Xo, C), np.array(labs), tau)
    out = []
    for i in range(len(rest)):
        if flat[i] is not None:
            node, level = frozenset([flat[i]]), "tradition"
        else:
            node, _ = descend(Xo[i], bc, frozenset(labs), tau_b)
            level = "group" if node is not None else "none"
        out.append({"txtid": rest.txtid[i], "filed_under": rest.cth_number[i], "orphan": bool(rest.orphan[i]),
                    "n_words": int(rest.n_words[i]), "level": level,
                    "node": " | ".join(sorted(node)) if node is not None else None,
                    "flat_gap": round(float(gflat[i]), 4)})
    O = pd.DataFrame(out)
    O.to_csv(os.path.join(a.out, "E16_orphan_nodes.csv"), index=False)
    orph = O[O.orphan]
    node_counts = orph[orph.node.notna()].node.value_counts().to_dict()

    def node_json(n):
        if n.is_leaf():
            t = labs[n.id]
            return {"leaf": t, "n_ref": int((y == t).sum()), "orphans": int(node_counts.get(t, 0))}
        s = frozenset(walk_set(n))
        key = " | ".join(sorted(s))
        return {"members": sorted(s), "height": round(float(n.dist), 4), "support": round(sup[s], 3),
                "orphans_here": int(node_counts.get(key, 0)),
                "children": [node_json(n.left), node_json(n.right)]}

    def walk_set(n):
        return [labs[n.id]] if n.is_leaf() else walk_set(n.left) + walk_set(n.right)

    # ---- 4. scribes across the tree
    scribes = None
    sp = os.path.join(a.out, "E14_signed_manuscripts.csv")
    if os.path.exists(sp):
        sg = pd.read_csv(sp, dtype=str)
        sg = sg[sg.n_ok == "True"]
        flat_of = dict(zip(O.txtid, O.node.where(O.level == "tradition")))
        sg["tradition"] = [lit.get(c) or flat_of.get(t) for t, c in zip(sg.txtid, sg.cth_number)]
        sg = sg.dropna(subset=["tradition"])
        per = sg.groupby("scribe_key").tradition.agg(lambda x: sorted(set(x)))
        n = sg.groupby("scribe_key").size()
        per = per[n >= 2]
        branch_sets = [nd[0] for nd in nodes]

        def lowest(ts):
            ts = frozenset(ts)
            return len(ts) if len(ts) == 1 else min(len(b) for b in branch_sets if ts <= b)
        low = {k: lowest(v) for k, v in per.items()}
        scribes = {"manuscripts_with_tradition": int(len(sg)), "scribes_2plus": int(len(per)),
                   "scribes_several_traditions": int(sum(len(v) > 1 for v in per)),
                   "scribes_across_main_split": int(sum(v > len(labs) / 2 for v in low.values())),
                   "by_scribe": {k: {"traditions": per[k], "manuscripts": int(n[k]),
                                     "smallest_branch": low[k]} for k in per.index}}

    report = {"protocol": {"seed": SEED, "boot": a.boot, "linkage": "average, cosine distance",
                           "window_k": list(KS), "windows_per_k": REPS, "folds": 10,
                           "precision_target": TARGET, "min_comp_manuscripts": MIN_COMP},
              "tree": node_json(root),
              "similarity": {f"{labs[i]} | {labs[j]}": round(float(sim[n]), 3)
                             for n, (i, j) in enumerate((i, j) for i in range(len(labs)) for j in range(i + 1, len(labs)))},
              "compositions": {"n": len(keep), "monophyly": mono,
                               "support_mean": round(float(np.mean(list(sup_c.values()))), 3)},
              "validation": val,
              "orphans": {"scored": int(len(orph)),
                          "tradition": int((orph.level == "tradition").sum()),
                          "group": int((orph.level == "group").sum()),
                          "none": int((orph.level == "none").sum()),
                          "nodes": {k: int(v) for k, v in node_counts.items()},
                          "group_upto5": int(((orph.level == "group") & (orph.node.fillna("").str.count(r"\|") <= 4)).sum())},
              "scribes": scribes,
              "all_rest": {"scored": int(len(O)), "tradition": int((O.level == "tradition").sum()),
                           "group": int((O.level == "group").sum())}}
    json.dump(report, open(os.path.join(a.out, "E16_tree.json"), "w"), indent=1, ensure_ascii=False)
    json.dump({"labels": keep, "traditions": [comp_trad[c] for c in keep], "linkage": Zc.tolist(),
               "support": {" | ".join(sorted(k)): round(v, 3) for k, v in sup_c.items()}},
              open(os.path.join(a.out, "E16_composition_tree.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: report[k] for k in ("validation", "orphans", "compositions")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
