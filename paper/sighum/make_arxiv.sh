#!/usr/bin/env bash
# Builds the arXiv source package of the SIGHUM paper (arxiv.tex, named-author copy of main_cs_hum.tex).
# arXiv compiles TeX itself and cannot run LuaLaTeX, so the package builds with XeLaTeX.
# Paths that leave the paper directory (../generated, ../figures) are flattened into the package root.
# Needs: figures/external/ (photo and hand copy of KBo 24.8: figures/fetch_fragment_images.sh;
# base map map_wide_colour_hl.png) and a Noto Sans Display Regular .ttf (OFL) in NOTO or the system.
# Usage: bash make_arxiv.sh [outdir]   -> outdir/arxiv_source/ , outdir/arxiv_source.tar.gz , outdir/arxiv_test.pdf
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$(mkdir -p "${1:-$HERE/arxiv_build}" && cd "${1:-$HERE/arxiv_build}" && pwd)"
PKG="$OUT/arxiv_source"
NOTO="${NOTO:-$(fc-match -f '%{file}' 'Noto Sans Display:style=Regular')}"
rm -rf "$PKG"; mkdir -p "$PKG/generated" "$PKG/figures/external" "$PKG/fonts"

cp "$HERE/arxiv.tex" "$PKG/main.tex"
cp "$HERE/acl.sty" "$HERE/acl_natbib.bst" "$HERE/../references.bib" "$PKG/"   # .bib removed after the build
cp "$NOTO" "$PKG/fonts/NotoSansDisplay-Regular.ttf"
for f in numbers case_data_c archive_map_G kbo24_8_translit_a kbo24_8_translit_b tree_fig \
         tab_baselines_lin tab_bins tab_dating tab_groupings tab_joins tab_layers tab_scribes \
         tab_summary tab_traditions_wide; do cp "$HERE/../generated/$f.tex" "$PKG/generated/"; done
cp "$HERE/../generated/fragment_size.dat" "$HERE/../generated/composition_tree.pdf" "$PKG/generated/"
cp "$HERE/../figures/case_cshum.pdf" "$HERE/../figures/map_fragment_body.tex" \
   "$HERE/../figures/map_fragment_fig_cshum.tex" "$PKG/figures/"
cp "$HERE/../figures/external/KBo_24_8_photo.jpg" "$HERE/../figures/external/KBo_24_8_handcopy.png" \
   "$HERE/../figures/external/map_wide_colour_hl.png" "$PKG/figures/external/"

# flatten paths: ../generated -> generated, ../figures -> figures, bibliography in the root
sed -i -e 's#\.\./generated/#generated/#g' -e 's#\.\./figures/#figures/#g' \
       -e 's#\\graphicspath{.*}#\\graphicspath{{figures/}{figures/external/}}#' \
       -e 's#\\bibliography{\.\./references}#\\bibliography{references}#' "$PKG/main.tex"
sed -i -e 's#\.\./generated/#generated/#g' -e 's#\.\./figures/#figures/#g' "$PKG"/figures/*.tex "$PKG"/generated/*.tex
# the half brackets of Figure 1 use the bundled font (by file, not by system name)
sed -i 's#\\fontspec{Noto Sans Display}#\\notodisplay #' "$PKG/figures/map_fragment_fig_cshum.tex"
if grep -rn -E '^[^%]*\.\./' "$PKG" --include=*.tex; then echo "paths leaving the package remain" >&2; exit 1; fi

# build once to make main.bbl (shipped instead of the .bib, so arXiv runs no BibTeX) and a test PDF
(cd "$PKG" && latexmk -xelatex -bibtex -interaction=nonstopmode -halt-on-error main.tex >/dev/null)
if grep -q -E "Undefined number|Missing character|Citation .* undefined|Reference .* undefined" "$PKG/main.log"; then
  grep -E "Undefined number|Missing character|undefined" "$PKG/main.log" >&2; exit 1; fi
cp "$PKG/main.pdf" "$OUT/arxiv_test.pdf"
# ship main.bbl only (cited entries), not the whole project .bib
(cd "$PKG" && cp main.bbl main.bbl.keep && latexmk -c >/dev/null && mv main.bbl.keep main.bbl \
   && rm -f main.pdf main.xdv main.run.xml references.bib)
# tell arXiv which engine to use
printf '{"process": {"compiler": "xelatex"}, "sources": [{"filename": "main.tex", "usage": "toplevel"}]}\n' > "$PKG/00README.json"
tar -C "$PKG" -czf "$OUT/arxiv_source.tar.gz" .
echo "package: $OUT/arxiv_source.tar.gz ($(du -h "$OUT/arxiv_source.tar.gz" | cut -f1)), test PDF: $OUT/arxiv_test.pdf"
