"""Genres of the Hittite corpus as the Catalogue of Hittite Texts (CTH) divides it.

Main sections and lettered subsections of the catalogue (E. Laroche, continued by S. Košak,
G.G.W. Müller, S. Görke and Ch.W. Steitler, hethiter.net/: CTH, accessed 2026-07-22,
https://hethport.net/CTH/index.php?lang=EN), with the first and last CTH number each covers.
The same table drives the "Genres and compositions" browser of the website (js/genres.js).
"""
import re

GENRES = [
    ("I", "Historical texts", 1, 220, [("A", 1, 39), ("B", 40, 130), ("C", 131, 150), ("D", 151, 210), ("E", 211, 220)]),
    ("II", "Administrative and technical texts", 221, 290,
     [("A", 221, 229), ("B", 230, 250), ("C", 251, 275), ("D", 276, 283), ("E", 284, 288), ("F", 289, 290)]),
    ("III", "Legal texts", 291, 298, [("A", 291, 292), ("B", 293, 298)]),
    ("IV", "Scholarly texts", 299, 320, [("A", 299, 309), ("B", 310, 320)]),
    ("V", "Mythology", 321, 370, [("A", 321, 340), ("B", 341, 359), ("C", 360, 370)]),
    ("VI", "Hymns and prayers", 371, 389, []),
    ("VII", "Rituals", 390, 500, [("A", 390, 470), ("B", 471, 500)]),
    ("VIII", "Cult inventories", 501, 530, []),
    ("IX", "Divination", 531, 590, [("A", 531, 560), ("B", 561, 590)]),
    ("X", "Festivals and cults", 591, 724,
     [("A", 591, 603), ("B", 604, 625), ("C", 626, 670), ("D", 671, 680), ("E", 681, 689), ("F", 690, 694),
      ("G", 695, 709), ("H", 710, 724)]),
    ("XI", "Texts in other languages", 725, 791, [("A", 725, 749), ("B", 750, 755), ("C", 756, 773), ("D", 774, 791)]),
    ("XII", "Sumerian and Akkadian literature", 792, 819, [("A", 792, 799), ("B", 800, 813), ("C", 814, 819)]),
    ("XIII", "Varia", 820, 9999, []),
]


def _num(cth):
    m = re.match(r"\s*(\d+)", str(cth))
    return int(m.group(1)) if m else None


def section_of(cth):
    c = _num(cth)
    if c is None:
        return None
    for n, name, lo, hi, _ in GENRES:
        if lo <= c <= hi:
            return name
    return None


def subsection_of(cth):
    c = _num(cth)
    if c is None:
        return None
    for n, name, lo, hi, subs in GENRES:
        if lo <= c <= hi:
            for s, a, b in subs:
                if a <= c <= b:
                    return f"{n}.{s}"
            return n
    return None
