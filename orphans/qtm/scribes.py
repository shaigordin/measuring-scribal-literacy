"""Scribes of signed manuscripts and their prosopographical relations.

Two sources, both committed as snapshots:

1. labels/scribes_stbot59.csv: the list of Empire period manuscripts with scribal signatures in
   Hittite Scribal Circles (StBoT 59, 2015), section 2.2 (pp. 52-73), transcribed from the
   book's table. One row per manuscript: the scribe who signed it, the supervisor named "in front of"
   (pāran) him, his father where the colophon names one, and the section of the book's prosopography
   (chapters 5-6) that discusses him. Names written with logograms that the transcription could not
   render are left empty; such rows still carry their section.
2. Colophon notes of the Konkordanz der hethitischen Keilschrifttafeln (hethport.net/hetkonk): the
   notes column records scribes as "Schreiber mX" (often "Sohn von mY"). These add manuscripts that
   the book does not list (e.g. Old and Middle Hittite colophons, or colophons published since 2015).

Relations come from the book's prosopography, not from spelling. Each section of chapter 5 treats
one scribal circle (the supervisor, his family and his apprentices), and its subsections treat
family lines within it. The hierarchy used here is

    scribe  <  line (a family line or a supervisor's apprentices, one subsection)  <  circle

and the prosopographical distance of two manuscripts is 0 (same scribe), 1 (same line), 2 (same
circle) or 3 (different circles). Manuscripts whose scribe the book treats among the "smaller or
fragmentary circles" (5.7) or the officials (5.8) have no circle: they enter only through their scribe.
"""
import re
import unicodedata
from pathlib import Path

import pandas as pd
from lxml import html

# book section -> (line, circle). Chapter 6 sections study the same circles' handwriting.
LINES = [
    ("5.1", "Walwaziti circle", "Walwaziti"), ("6.2", "Walwaziti circle", "Walwaziti"),
    ("5.2.2", "Anuwanza and his family", "Anuwanza and successors"),
    ("6.3.1", "Anuwanza and his family", "Anuwanza and successors"),
    ("5.2.4.1", "Ziti II's family", "Anuwanza and successors"),
    ("6.3.2", "Ziti II's family", "Anuwanza and successors"),
    ("5.2.4.2", "Pikku II and Piḫḫuniya", "Anuwanza and successors"),
    ("5.2.4.3", "Palla and Angulli", "Anuwanza and successors"),
    ("5.2.4.4", "Ḫapatiwalwi, Tatigganna, Karunuwa II", "Anuwanza and successors"),
    ("5.2.4.5", "smaller Anuwanza lines", "Anuwanza and successors"),
    ("5.5.1", "Angulli's circle", "Anuwanza and successors"),
    ("5.5.2", "Ziti II's circle", "Anuwanza and successors"),
    ("6.3.3", "Ziti II's circle", "Anuwanza and successors"),
    ("5.2", "Anuwanza and his family", "Anuwanza and successors"),   # "in front of Anuwanza"
    ("5.3", "Šipaziti and the recopied tablets", "Šipaziti"),
    ("5.4", "Palluwaraziti and Piḫawalwi", "Palluwaraziti and Piḫawalwi"),
    ("5.6.1", "Maḫḫuzzi and Ḫalwaziti", "Maḫḫuzzi and Ḫalwaziti"),
    ("5.6.2", "Zuwa, Miramuwa and Muwa", "Zuwa, Miramuwa and Muwa"),
]


def line_of(section):
    s = str(section) if pd.notna(section) else ""
    for prefix, line, circle in LINES:            # longest prefixes first within each family
        if s == prefix or s.startswith(prefix + "."):
            return line, circle
    return None, None


def norm_name(n):
    """Compare names across sources: no diacritics, no determinative m, no brackets, lower case."""
    n = unicodedata.normalize("NFD", str(n))
    n = "".join(c for c in n if not unicodedata.combining(c))
    n = re.sub(r"[\[\]⸢⸣?()]", "", n).strip()
    n = re.sub(r"^m\.?(?=[A-Z])", "", n)
    return n.lower().replace("ḫ", "h").replace(" ", "")


def norm_pub(p):
    return re.sub(r"\s+", " ", str(p).replace("(+)", "").replace("_", "/").rstrip("+").strip())


def txtid_index(txtids):
    idx = {}
    for t in txtids:
        idx.setdefault(norm_pub(t), t)
    return idx


def book_scribes(path="labels/scribes_stbot59.csv"):
    b = pd.read_csv(path)
    b[["line", "circle"]] = [line_of(s) for s in b.section]
    b["source"] = "StBoT 59, §2.2"
    return b


SCHREIBER = re.compile(r"Schreiber[s]?\s+(?:ist\s+)?m\.?\s?([A-ZḪŠ][\w\-\.ḫšḪŠ]+(?:\s?[IV]+\b)?)")


def konkordanz_scribes(cache):
    """Scribes named in the Konkordanz notes ("Schreiber mX"), one row per (publication, name)."""
    rows = []
    for f in sorted(Path(cache).glob("hetkonk_c*.html")):
        for tr in html.fromstring(f.read_bytes()).iter("tr"):
            tds = tr.findall("td")
            if len(tds) < 7 or tds[0].get("id") != "y1":
                continue
            y3 = [" ".join(td.text_content().split()) for td in tds if td.get("id") == "y3"]
            yr = [" ".join(td.text_content().split()) for td in tds if td.get("id") == "yr"]
            if not y3 or not yr:
                continue
            y4 = [" ".join(td.text_content().split()) for td in tds if td.get("id") == "y4"]
            for m in SCHREIBER.finditer(yr[0]):
                pub = y3[0] if y3[0] not in ("(publ.)", ".", "") else " ".join(tds[0].text_content().split())
                rows.append({"publication": pub, "cth": y3[1] if len(y3) > 1 else "", "date": y4[0] if y4 else "",
                             "scribe": m.group(1).rstrip(".,"), "context": yr[0][max(0, m.start() - 40):m.end() + 60]})
    return pd.DataFrame(rows, columns=["publication", "cth", "date", "scribe", "context"]).drop_duplicates(["publication", "scribe"])


def aliases(path="labels/scribe_aliases.csv"):
    """Konkordanz name forms (often logographic, e.g. Palluwara-LÚ) -> the book's name for the scribe."""
    try:
        a = pd.read_csv(path)
    except FileNotFoundError:
        return {}
    return {norm_name(f): n for f, n in zip(a.konkordanz_form, a.book_name)}


def signed_manuscripts(txtids, book_csv="labels/scribes_stbot59.csv", konk=None,
                       alias_csv="labels/scribe_aliases.csv"):
    """One row per TLHdig manuscript with a known scribe or book section.

    Book rows are matched on any of their pieces. Konkordanz names go through the alias table first.
    Where the book has a row, its name wins, and the Konkordanz fills only a name the book leaves
    unread. Where it has none, the Konkordanz scribe is added; a scribe of the book on a New Script
    tablet inherits his line and circle."""
    idx = txtid_index(txtids)
    b = book_scribes(book_csv)
    out, seen = [], set()
    for _, r in b.iterrows():
        hits = [idx[norm_pub(p)] for p in str(r.manuscript).split("+") if norm_pub(p) in idx]
        if not hits or hits[0] in seen:
            continue
        seen.add(hits[0])
        out.append({"txtid": hits[0], "scribe": r.scribe if pd.notna(r.scribe) else None,
                    "supervisor": r.supervisor if pd.notna(r.supervisor) else None,
                    "line": r.line, "circle": r.circle, "section": r.section, "source": r.source})
    book_lines = {norm_name(r.scribe): (r.line, r.circle) for _, r in b.iterrows() if pd.notna(r.scribe)}
    agree, alias = [], aliases(alias_csv)
    filled = 0
    if konk is not None and len(konk):
        for _, r in konk.iterrows():
            t = idx.get(norm_pub(r.publication))
            if t is None:
                continue
            name = alias.get(norm_name(r.scribe), r.scribe)
            if t in seen:
                prev = next(o for o in out if o["txtid"] == t)
                if prev["scribe"]:            # the book's reading wins; record whether the two agree
                    agree.append(norm_name(prev["scribe"]) == norm_name(name))
                elif prev["source"] != "Konkordanz":  # the book gives no readable name: take the Konkordanz's
                    prev["scribe"], prev["source"] = name, prev["source"] + "; name from Konkordanz"
                    filled += 1
                continue
            r = r.copy()
            r["scribe"] = name
            seen.add(t)
            # a scribe of the book on a New Script tablet joins his line and circle; an Old or Middle
            # Hittite namesake of an Empire scribe (e.g. Zuwa of the land grants) is another person
            key, line, circle = norm_name(r.scribe), None, None
            if key in book_lines:
                if str(r.date).startswith("jh"):
                    line, circle = book_lines[key]
                else:
                    key += "_older"
            out.append({"txtid": t, "scribe": r.scribe, "scribe_key": key, "supervisor": None, "line": line,
                        "circle": circle, "section": None, "source": "Konkordanz"})
    df = pd.DataFrame(out)
    df["scribe_key"] = [k if isinstance(k, str) else (norm_name(s) if isinstance(s, str) and s else None)
                        for k, s in zip(df.get("scribe_key", [None] * len(df)), df.scribe)]
    # one key per scribe across sources and spellings of his name
    return df, {"book_konkordanz_same_scribe": int(sum(agree)), "book_konkordanz_compared": len(agree),
                "book_names_filled_from_konkordanz": filled}


def prosopographic_distance(a, b):
    """0 same scribe, 1 same line, 2 same circle, 3 different circles; None if undefined."""
    ok = lambda v: isinstance(v, str) and v != ""
    if ok(a["scribe_key"]) and a["scribe_key"] == b["scribe_key"]:
        return 0
    if ok(a["line"]) and a["line"] == b["line"]:
        return 1
    if ok(a["circle"]) and ok(b["circle"]):
        return 2 if a["circle"] == b["circle"] else 3
    return None


def konkordanz_cth(cache):
    """Publication -> the CTH designation the Konkordanz gives it (first row of each manuscript)."""
    rows = []
    for f in sorted(Path(cache).glob("hetkonk_c*.html")):
        for tr in html.fromstring(f.read_bytes()).iter("tr"):
            tds = tr.findall("td")
            if len(tds) >= 7 and tds[0].get("id") == "y1":
                y3 = [" ".join(td.text_content().split()) for td in tds if td.get("id") == "y3"]
                if len(y3) >= 2:
                    pub = y3[0] if y3[0] not in ("(publ.)", ".", "") else " ".join(tds[0].text_content().split())
                    rows.append({"publication": pub, "konkordanz_cth": y3[1]})
    return pd.DataFrame(rows, columns=["publication", "konkordanz_cth"]).drop_duplicates("publication")


if __name__ == "__main__":
    # snapshots read by run_scribes.py and run_groupings.py:
    #   python -m qtm.scribes data/konkordanz labels
    import datetime
    import sys
    cache, out = Path(sys.argv[1]), Path(sys.argv[2])
    konkordanz_scribes(cache).to_csv(out / "konkordanz_scribes.csv", index=False)
    konkordanz_cth(cache).to_csv(out / "konkordanz_cth.csv", index=False)
    dates = sorted({f.read_text().strip() for f in cache.glob("hetkonk_c*.accessed")})
    (out / "konkordanz_scribes.source.txt").write_text(
        "Parsed from https://hethport.net/hetkonk/hetkonk_abfrage.php?c=<CTH> for every CTH number of "
        f"TLHdig 0.4 ({len(list(cache.glob('hetkonk_c*.html')))} pages), accessed {dates}; "
        f"built {datetime.date.today().isoformat()} by python -m qtm.scribes\n")
