"""Filtre de non-fuite (T5.1, SEC-02, REC-06) : rien de ce qui part vers le modele externe ne contient le nom d'un
soumissionnaire ni le montant d'une offre. Les donnees confidentielles sont remplacees par un marqueur et chaque
remplacement est consigne dans le journal de l'assistant (journal des envois)."""
import re

from . import db

MARQUEUR = "[DONNEE CONFIDENTIELLE MASQUEE]"


def _formats(montant):
    """Ecritures usuelles d'un montant : 1234567.5 ; 1 234 567,500 ; 1.234.567,500 ; 1234567."""
    if montant is None:
        return []
    m = float(montant)
    entier = int(round(m))
    res = {str(entier), "{:,}".format(entier).replace(",", " "), "{:,}".format(entier).replace(",", "."),
           "{:,.3f}".format(m).replace(",", " ").replace(".", ","), "{:.3f}".format(m), "{:.3f}".format(m).replace(".", ",")}
    if m != entier:
        res |= {repr(m), str(m).replace(".", ",")}
    return sorted((x for x in res if len(re.sub(r"\D", "", x)) >= 4), key=len, reverse=True)


def termes_sensibles():
    noms, montants = set(), []
    # Les titulaires deja publies (avis d'attribution, art. 73) ne sont pas secrets ; les autres participants le sont.
    publics = {(r["titulaire"] or "").strip().lower() for r in db.lignes("SELECT titulaire FROM lots WHERE date_signature IS NOT NULL")}
    for o in db.lignes("SELECT soumissionnaire, montant_lu, montant_corrige FROM offres"):
        n = (o["soumissionnaire"] or "").strip()
        if len(n) >= 3 and n.lower() not in publics:
            noms.add(n)
        for v in (o["montant_lu"], o["montant_corrige"]):
            montants += _formats(v)
    return sorted(noms, key=len, reverse=True), sorted(set(montants), key=len, reverse=True)


def filtrer(texte, termes=None):
    """(texte filtre, nombre de remplacements)."""
    if not texte:
        return texte, 0
    noms, montants = termes or termes_sensibles()
    n = 0
    for nom in noms:
        texte, k = re.subn(re.escape(nom), MARQUEUR, texte, flags=re.I)
        n += k
    for m in montants:
        texte, k = re.subn(r"(?<![\d.,])%s(?![\d])" % re.escape(m), MARQUEUR, texte)
        n += k
    return texte, n


# Montants tapes par l'utilisateur dans une question portant sur une offre (le nom d'un soumissionnaire ne peut pas
# etre reconnu de facon fiable : l'interface demande de ne pas le saisir).
CONTEXTE_OFFRE = re.compile(r"\b(offres?|soumission\w*|soumissionnaires?|candidats?|bid|عرض|عروض|العرض|العروض|العارض\w*|"
                            r"المشارك\w*)\b", re.I)
MONTANT = re.compile(r"(?<![\d/.,])(?:\d{1,3}(?:[ \u00a0.]\d{3})+|\d{4,})(?:[.,]\d{1,3})?(?:\s*(?:DT|TND|dinars?|"
                     r"د\.?ت|دينار\w*|TTC|HT|millimes?))?(?![\d/])", re.I)
ANNEE = re.compile(r"^(?:19|20)\d\d$")
APPEL_OFFRES = re.compile(r"\bappels?\s+d['’]\s*offres?\b|\bAO\b|طلبات?\s+(?:ال)?عروض", re.I)


def masquer_montants_offre(texte):
    """(texte, nombre de montants masques) : seulement si la question parle d'une offre ; annees et references
    (ex. 12/2026) conservees."""
    # « appel d'offres » / « طلب عروض » designe la procedure, pas l'offre d'un soumissionnaire : l'estimation reste lisible.
    if not texte or not CONTEXTE_OFFRE.search(APPEL_OFFRES.sub(" ", texte)):
        return texte, 0
    n = 0

    def remplacer(m):
        nonlocal n
        brut = m.group(0).strip()
        if ANNEE.match(brut):
            return m.group(0)
        n += 1
        return MARQUEUR
    return MONTANT.sub(remplacer, texte), n


# Documents dont le contenu est confidentiel par nature : analyses localement, jamais envoyes au modele externe.
DOCUMENT_CONFIDENTIEL = [
    re.compile(r"rapport\s+d.?[ée]valuation\s+des\s+offres|proc[eè]s.verbal\s+d.?[ée]valuation", re.I),
    re.compile(r"تقرير\s+(?:فرز|تقييم)\s+العروض|محضر\s+(?:فرز|تقييم)\s+العروض"),
    re.compile(r"(?:offre\s+financi[eè]re|soumission)[\s\S]{0,400}montant\s+total[\s\S]{0,80}\d[\d .,]{3,}", re.I),
    re.compile(r"(?:العرض\s+المالي|وثيقة\s+التعهد)[\s\S]{0,400}المبلغ\s+الجملي[\s\S]{0,80}\d[\d .,]{3,}"),
]


def document_confidentiel(texte):
    debut = (texte or "")[:6000]
    return any(r.search(debut) for r in DOCUMENT_CONFIDENTIEL)
