"""Appendix figure: the tree of the compositions (E16, orphans/run_tree.py), leaves = CTH numbers
coloured by their tradition. Reads results/<MAIN>/E16_composition_tree.json, writes
paper/generated/composition_tree.pdf and .png (the PNG for the Word copy)."""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.cluster.hierarchy import dendrogram

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "..", "orphans", "results", "tlhdig04_literature_C_filled")
OUT = os.path.join(HERE, "..", "generated")
SHORT = {"Kizzuwatna–Lower Land (Hurrian)": "Kizzuwatna and Lower Land (Hurr.)",
         "Syro-Mesopotamia (Hurrian)": "Syro-Mesopotamian (Hurr.)",
         "Mixed (Hurrian, Syrian, Luwian)": "Mixed (Hurr., Syr., Luw.)",
         "Luwian festivals (Ištanuwa, Lallupiya)": "Ištanuwa and Lallupiya festivals",
         "Luwian rituals (Puriyanni, Kuwattalla)": "Luwian rituals (Lower Land)",
         "Arzawa / western rituals": "Arzawa (western) rituals"}
# ten clearly distinct hues (matplotlib tab10)
COLOURS = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#e377c2", "#7f7f7f",
           "#bcbd22", "#17becf"]


def main():
    t = json.load(open(os.path.join(sys.argv[1] if len(sys.argv) > 1 else RES, "E16_composition_tree.json")))
    Z = np.array(t["linkage"])
    labs, trads = t["labels"], t["traditions"]
    names = sorted(set(trads))
    col = {n: COLOURS[i % len(COLOURS)] for i, n in enumerate(names)}
    plt.rcParams.update({"font.family": "serif", "font.serif": ["TeX Gyre Termes", "DejaVu Serif"], "font.size": 7})
    fig, ax = plt.subplots(figsize=(6.3, 2.3))
    d = dendrogram(Z, labels=labs, ax=ax, color_threshold=0, above_threshold_color="#555555",
                   
                   leaf_font_size=5, leaf_rotation=90)
    for c in ax.collections:
        c.set_linewidth(0.6)
    for lbl in ax.get_xmajorticklabels():
        lbl.set_color(col[trads[labs.index(lbl.get_text())]])
    ax.set_ylabel("cosine distance")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    handles = [plt.Line2D([], [], marker="s", ls="", color=col[n], label=SHORT.get(n, n).replace(
        "Syro-Mesopotamia ", "Syro-Mesopotamian ")) for n in names]
    ax.legend(handles=handles, ncol=5, fontsize=5.5, frameon=False, loc="upper center",
              bbox_to_anchor=(0.5, -0.18), handletextpad=0.2, columnspacing=0.8)
    fig.tight_layout()
    for ext in ("pdf", "png"):
        fig.savefig(os.path.join(OUT, f"composition_tree.{ext}"), dpi=300, bbox_inches="tight")


if __name__ == "__main__":
    main()
