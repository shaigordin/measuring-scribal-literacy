# Orphans and Archetypes: code and results (anonymous review copy)

Supplementary material for the submission "Orphans and Archetypes: Quantitative Tradition
Mapping for Fragmentary Hittite Texts". It holds the code that produces every number and table
of the paper, the hand-made inputs it uses, and the outputs the paper reports.

In machine-learning terms the paper's task is text classification with abstention. Each
fragment is assigned to one of ten ritual and festival traditions (the classes), or the model
abstains. The model, QTM, is a nearest-centroid classifier over tf-idf features (word unigrams
and sign 1–3-grams, counting only signs still visible on the tablet). It abstains when the
margin between the best and the second-best class is below a threshold calibrated on held-out
fragments.

## Terms

| Term in the paper | Meaning | ML counterpart |
|---|---|---|
| manuscript | one tablet or fragment, usually broken | document |
| tradition | texts sharing origin, practitioners, gods and ritual language | class |
| reference manuscripts | manuscripts of known tradition with at least 17 legible words | labelled training set |
| orphan | fragment filed in a residual bin (CTH 470 or EBo) with no assigned composition | unlabelled test item |
| margin | lead of the best class over the runner-up | confidence score |
| assigned / below margin | the model decides / abstains | prediction / rejection |
| feature group | spellings, word categories, or sign n-grams | feature subset |

File names and column names in the code and results keep an older wording: "placement" and
"placed" mean assignment and assigned.

## Reproducing

```
cd orphans
python3 -m pip install -r requirements.txt     # Python 3.13, pinned versions
bash reproduce_paper.sh                        # download TLHdig 0.4, parse, run, write the numbers
```

`reproduce_paper.sh` downloads TLHdig Beta 0.4 from Zenodo (doi:10.5281/zenodo.24373727) and
checks its checksum, builds the token tables, runs every experiment and writes
`paper/generated/numbers.tex` (each number of the paper) and `paper/generated/tab_*.tex` (its
tables). `paper/generated/numbers_index.csv` names the result file and key behind each number.
The shipped `results/` and `paper/generated/` are the outputs the paper was built from, so a rerun
can be compared with them file by file.

All randomness is seeded and files are read in sorted order. Besides Zenodo, the run reads three
public sources over the network: eDiAna (Cuneiform Luwian lemmata, used to fill missing
analyses), the Konkordanz der hethitischen Keilschrifttafeln (known joins and duplicates, for the
join appendix) and the Open German WordNet and Princeton WordNet (the `wn` package, for the
check of the meaning classes).

## What each script does

Run in this order by `orphans/reproduce_paper.sh`; each can also be run alone (see its docstring).

| Script | What it does | Writes |
|---|---|---|
| `qtm/tlhdig.py` | parses the TLHdig XML into one row per word: spelling, lemma, word class, sign status (preserved, damaged, restored) | `data/tokens_marks.csv` |
| `qtm/variants.py` | makes the two versions of the token table: without restorations (C) and with them (A) | `data/tokens_*.csv` |
| `ediana_cluwian.py` | downloads the Cuneiform Luwian lemmata of eDiAna | `data/ediana_cluwian_forms.csv` |
| `fill_lemmas.py` | fills missing analyses from the same spelling elsewhere in TLHdig, or from eDiAna | `data/tokens_marks_filled.csv` |
| `run_experiments.py` | the model: leave-one-out validation on the reference manuscripts, accuracy by fragment size, threshold calibration, assignment of the orphans (E1–E6) | `report.json`, `E2_*`, `E3_*`, `E5_orphan_placement.csv` |
| `run_openset.py` | manuscripts from no reference class (open-set test): how often they are wrongly assigned instead of rejected (E9) | `E9_report.json` |
| `run_hypotheses.py` | scholarly groupings as hypotheses: leave-one-composition-out, contested texts (E10) | `E10_*` |
| `run_attribution.py` | decomposes each decision's margin into per-feature contributions, by word category and feature group (E11) | `E11_report.json` |
| `run_profiles.py` | spelling profiles and distinctive words per tradition (E7) | `E7_*` |
| `run_wordclass.py` | each word category alone and the text without it (E8) | `E8_report.json` |
| `run_spellings_only.py` | the model with spellings only, without word categories, on every reference manuscript | `R1_spellings_only.json` |
| `run_dating.py` | script date (Old, Middle, New Script, from the Konkordanz) as a rival explanation: labels shuffled within period, one period at a time, across periods (E12) | `E12_report.json` |
| `run_groupings.py` | clusters the manuscripts without labels and compares the clusters with traditions, genre (CTH sections, also the Konkordanz's CTH numbers), compositions, script date and scribes (E13) | `E13_report.json`, `E13_agreement.csv` |
| `run_scribes.py` | signed manuscripts: classification by scribe, family line and circle, by feature group, and prosopographical against textual distance (Mantel test) (E14) | `E14_report.json`, `E14_signed_manuscripts.csv` |
| `run_baselines.py` | QTM's nearest centroid against logistic regression and a linear SVM on the same manuscripts and 10-fold split (the script can also score frozen pretrained encoders, which the paper does not report); the SVM's assignments as a second opinion (E15, appendix) | `E15_baselines.json`, `E15_baselines.csv`, `E15_svm_second_opinion.csv` |
| `run_tree.py` | the tree of the traditions (average linkage on the distinctive features, bootstrap support) and of the compositions; classifying down the tree: a fragment on which QTM abstains is assigned to the deepest group of traditions it reaches, with the margin calibrated on held-out windows (E16) | `E16_tree.json`, `E16_composition_tree.json`, `E16_orphan_nodes.csv` |
| `stats_corpus.py` | corpus counts | `corpus_stats.json` |
| `run_case.py` | one manuscript in detail: similarities, margin, per-word contributions (worked examples) | `case/case_*.json` |
| `run_known_joins.py`, `run_join_model.py` | known joins and duplicates from the Konkordanz: their rank among nearest neighbours; a learned re-ranker (appendix) | `known_joins/`, `joins/` |
| `compare_filled.py` | results before and after filling missing analyses | `comparison.json` |
| `run_unicode.py` | the model on Unicode cuneiform instead of transliteration (appendix) | `U_unicode.json` |
| `check_hfr_conventions.py` | how far TLHdig follows the HFR transliteration and annotation guides | `hfr_conventions.json` |
| `check_gloss_wordnet.py` | the meaning classes against the German and English WordNets | `wordnet_check/` |
| `run_senses.py` | context rules for words with more than one meaning | `senses/` |
| `review_wordclass.py` | examples per word-class rule and the score of the expert-marked audit | `wordclass_*.json`, `.csv` |
| `make_release.py` | classifies every manuscript of the residual bins, with nearest compositions and manuscripts | `data/release_C/` (the `dataset/` files) |
| `summarise_bins.py` | assignments per residual bin and sphere of traditions | `bin_placements.json` |
| `../paper/make_numbers.py` | reads `results/` and writes every number and table of the paper | `paper/generated/` |
| `../paper/make_case_marks.py`, `make_case_figures.py` | data for the worked-example figure | `paper/figures/data/`, `paper/generated/case_data_c.tex` |
| `../paper/figures/*.py` | Figure 1: the archive map and the transliteration with estimated lost signs; the composition tree (appendix) | `paper/generated/` |

`qtm/` holds the shared code: `assign.py` (centroids, similarity, margin), `features.py`
(tf-idf features), `groups.py` (the reference traditions), `wordclass.py` and `senses.py`
(word categories and meaning rules), `layers.py` (feature groups), `corpus.py`, `pieces.py`,
`konkordanz.py` (reading the Konkordanz), `genres.py` (the sections of the CTH catalogue), `scribes.py`
(signed manuscripts and their prosopographical distance). `tests/` checks the bracket parser.

## What each dataset is

Hand-made inputs in `orphans/labels/`:

| File | Content |
|---|---|
| `gloss_lexicon.tsv` | dictionary gloss to meaning class (realia, place, abstract noun ...) |
| `sense_rules.csv` | context rules for glosses with several meanings, each with evidence, dictionary reference and who decided it |
| `word_fixes.csv`, `title_pairs.csv`, `wordclass_corrections.csv` | corrections to the word-class rules: titles and divine names read as one agent or deity, single words |
| `wordclass_audit.csv` | a random sample of words with the expert's verdict on their class |
| `scribes_stbot59.csv` | the list of Empire period manuscripts with scribal signatures in Hittite Scribal Circles (StBoT 59, 2015, §2.2), transcribed: scribe, supervisor, father, and the section of the book's prosopography |
| `scribe_aliases.csv` | Konkordanz writings of scribal names (often logographic) matched to the book's names, each with its basis |
| `konkordanz_scribes.csv`, `konkordanz_cth.csv` | Konkordanz snapshots: scribes named in the notes, and the CTH number the Konkordanz gives each publication |
| `cth701_labels.csv`, `konkordanz_meta.csv`, `konkordanz_joins_duplicates.csv`, `known_joins_pages.json` | Konkordanz snapshots (CTH 701 subgroups, find data and script dates, joins and duplicates), with access dates in the `.source.txt` files |

Results in `orphans/results/`:

| Folder | Content |
|---|---|
| `tlhdig04_literature_C_filled/` | main results: literature-defined traditions, without restorations, missing analyses filled |
| `tlhdig04_literature_A_filled/` | the same with restorations |
| `tlhdig04_literature_C/` | without restorations, before filling |
| `tlhdig04/` | baseline: the four spheres of the earlier festival study, plus CTH-range controls |
| `wordclass_rule_changes*.csv` | how revisions of the word-class rules moved words between classes; they compare successive rule versions and are not rebuilt |

`paper/traditions.csv` lists the reference traditions with their defining studies;
`paper/data/wordnet_audit_expert.csv` is the expert's judgement of the cases where the meaning
classes and WordNet disagree.

## The dataset

`dataset/without_restorations/` (main) and `dataset/with_restorations/` hold the model's decisions for
every manuscript of Laroche's residual bins (CTH 470, 500, 670, 832), the unclaimed rituals of
CTH 390–469 and the EBo fragments, built by the main and the comparison run.

| File | Content |
|---|---|
| `fragments.csv` | one row per manuscript: bin, legible words, status (`placed` = assigned, `below_margin` = the model abstains, `too_small` = fewer than five legible words), the three nearest traditions with their cosine similarity, the margin, the assigned tradition (`placed_tradition`), the five nearest compositions, the five and twenty nearest manuscripts, and the words of each category that count |
| `compositions.csv`, `traditions.csv` | the compositions and traditions the fragments are compared with |
| `summary.json` | counts per bin and status |

A second opinion: `results/tlhdig04_literature_C_filled/E15_svm_second_opinion.csv` gives, for every manuscript that is not a reference manuscript (at least five legible words), QTM's assignment and that of a linear SVM trained on the same features, each with the five words that support it most. The SVM is more accurate and assigns more fragments, but its decisions are harder for a philologist to check (paper, appendix "Classifier comparison").

The paper reports the orphans (CTH 470 and EBo); their rows in `fragments.csv` agree with
`orphans/results/*/E5_orphan_placement.csv`.

The TLHdig corpus itself is not included; it is openly licensed and downloaded by the script.
The photograph and hand copy in Figure 1 are not included; they are published by the
Hethitologie-Portal Mainz.
