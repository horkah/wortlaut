"""Wie viele Silben ein Wort hat.

Gezählt werden Silbenkerne - Vokale und Doppellaute -, nicht Trennstellen: Wo
eine Silbe endet, ist für eine Zahl gleich. Damit braucht der Server keine
Trennmuster; die farbigen Silben der Oberfläche (`packages/ui/silben.ts`)
trennen wirklich und kommen auf dieselbe Zahl.

Deutsch ist ausgearbeitet. Für Englisch, dessen Schrift die Silben schlechter
zeigt, ist es eine Näherung.
"""

from __future__ import annotations

import re
from functools import lru_cache

from .. import sprachen

# Ein Kern: erst die Doppellaute, dann jeder Vokal für sich. Was nicht als
# Doppellaut dasteht, sind zwei Silben: „The-a-ter", „Ra-di-o", „neu-e".
_KERN = re.compile(r"aa|ee|oo|a[iuy]|e[iuy]|äu|ie|o[iuy]|[aeiouyäöüéèêáàâóôúûíî]")

# Zwei Vokale, die wie ein Doppellaut aussehen und keiner sind. Der Strich
# trennt sie vor dem Zählen.
_GETRENNT: list[tuple[re.Pattern[str], str]] = [
    (re.compile(muster), ersatz)
    for muster, ersatz in (
        # „be-enden", „ge-eignet", „ge-impft" - aber „Beere", „Geist", „Beute".
        (r"\b(un|vor|an|ab|aus|ein|mit)?(be|ge)(?=end|eil|ein[a-zäöüß]|erd|ehr|eign|ebn|impf|irr|erb|ernt|"
         r"inhalt|urteil|unruh|urlaub|urkund|einträ)", r"\1\2|"),
        (r"([eä])(ums?\b)", r"\1|\2"),  # Muse-um, Jubilä-um
        (r"(us|id|arm|all|orchid)e(en)", r"\1e|\2"),  # Muse-en, Ide-en, Alle-en
        # „Akti-en-kurs", „spezi-ell", „Effizi-enz" - aber „vielleicht", „Dienst".
        (r"(\bakt|\bas|stud|famil|\bmed|\bfer|\blin|\bal)i(en)", r"\1i|\2"),
        (r"(?<!v)i(ell)", r"i|\1"),
        (r"(?<=z)i(en[tz])", r"i|\1"),
        (r"(?<=ad|lg|ur|ar|än)i(er(?:n|s|in|innen)?\b)", r"i|\1"),
        # „Feri-en", „Itali-en" - aber „Wien", „schien", „Knien".
        (r"(?<=[a-zäöü]{3})(?<!sch)(?<!kn)i(ens?\b)", r"i|\1"),
        (r"(pat|kl|quot|or|amb|ingred)i(en)", r"\1i|\2"),
        (r"(ital|span|hyg|dan|gabr|austral|bras?il|sizil)i(e(?!n?\b|ns\b))", r"\1i|\2"),
        (r"(prot|koff|kas)e(in)", r"\1e|\2"),
        (r"(kok|mos|ukr)a(i)", r"\1a|\2"),
        (r"\bna(iv)", r"na|\1"),
        (r"(r|jes)u(i[nt])", r"\1u|\2"),
        (r"(athe|ego|hero)(is)", r"\1|\2"),
        (r"(mi)(cha)e(l)", r"\1\2|e\3"),
        (r"\b(k|z)o(?=o[lpr])", r"\1o|"),  # ko-operieren
        # „Na-tio-nen", aber „Na-ti-on" - wie die farbigen Silben.
        (r"(?<=[tsx])io(?=n[a-zäöü])", r"o"),
        (r"(klim|pizz|them)a(?=a)", r"\1a|"),  # Klima-anlage
        (r"(aut|kin|fot|radi|bi|vide)o(?=u)", r"\1o|"),  # Auto-unfall
    )
]

# Englische Wörter im Deutschen, in denen ein Vokal stumm ist.
_FREMD = {
    "team": 1, "teams": 1, "jeans": 1, "steak": 1, "steaks": 1, "deal": 1, "beat": 1,
    "stream": 1, "beamer": 2, "trainer": 2, "coach": 1, "toast": 1, "boot": 1, "boots": 1,
    "cake": 1, "game": 1, "games": 1, "home": 1, "live": 1, "life": 1, "time": 1, "love": 1,
    "online": 2, "offline": 2, "website": 2, "software": 2, "hardware": 2, "facebook": 2,
    "smartphone": 2, "service": 2, "creme": 1, "chance": 2, "restaurant": 3, "youtube": 2,
    "make": 1, "up": 1, "date": 1, "update": 2, "college": 2, "house": 1, "saison": 2,
    "ideal": 3, "genie": 2, "email": 2, "baby": 2, "babys": 2, "interview": 3, "guy": 1,
}  # fmt: skip


@lru_cache(maxsize=50_000)
def zaehle(wort: str, sprache: str = sprachen.VORGABE) -> int:
    """Silben eines Wortes, mindestens eine. Ein Bindestrich trennt Teile."""
    teile = [teil for teil in re.split(r"[^\w]+", wort) if teil]
    return max(1, sum(_zaehle_teil(teil, sprachen.normiere(sprache)) for teil in teile))


def _zaehle_teil(teil: str, sprache: str) -> int:
    # Abkürzungen werden buchstabiert: „EKG" sind drei Silben.
    if len(teil) > 1 and teil.isupper():
        return len(teil)
    klein = teil.lower()
    if sprache == sprachen.ENGLISCH:
        return _englisch(klein)
    if klein in _FREMD:
        return _FREMD[klein]
    # `qu` ist ein Konsonant, `y` vor einem Vokal am Anfang auch („Yoga").
    klein = klein.replace("qu", "q")
    klein = re.sub(r"^y(?=[aeiou])", "j", klein)
    for muster, ersatz in _GETRENNT:
        klein = muster.sub(ersatz, klein)
    return len(_KERN.findall(klein))


def _englisch(klein: str) -> int:
    kerne = re.findall(r"[aeiouy]+", re.sub(r"^y", "", klein.replace("qu", "q")))
    zahl = len(kerne)
    # Stummes e: „make", „makes", „walked" - nicht „table", „wanted", „boxes".
    if (
        zahl > 1
        and re.search(r"[^aeiouy](e|es|ed)$", klein)
        and not re.search(r"([^aeiouylr]le|[td]ed|([sxz]|ch|sh|c|g)es)$", klein)
    ):
        zahl -= 1
    # „ra-di-o", „cre-ate", „sci-ence", „do-ing"
    return zahl + len(re.findall(r"i[ao](?!n|us)|eo(?!u)|[iy]ing|oing|ience|iet|reat(?=e|i)", klein))
