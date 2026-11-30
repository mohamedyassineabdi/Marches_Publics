"""Simulation de la publication sur TUNEPS et de la passation, jusqu'a la notification.

L'AFI n'a pas d'acces a TUNEPS : cette simulation sert a comprendre et a s'exercer. Elle part d'un besoin (objet,
estimation, nature), calcule la procedure et les delais avec le moteur de regles, genere des offres d'entreprises
FICTIVES (dont certaines comportent volontairement des anomalies) et controle chaque etape au regard du decret
2014-1039.

Regles de conception :
- isolation : tables sim_* uniquement ; rien n'est lu par le moteur d'alertes, le tableau de bord, l'API, les
  notifications ni les outils de donnees de l'assistant ;
- aucune decision automatique (BF18), meme en simulation : l'utilisateur joue la commission et motive ses decisions ;
- horloge simulee : la date du jour reelle n'est jamais modifiee ;
- calculs par le code (calendrier, seuils, controles existants), jamais par le modele de langage.
"""
import datetime
import json
import random

from . import calendrier as cal
from . import controles, db, evaluation, programmation, regles

HEURE_LIMITE = "10:00"
ETAPES = [
    ("publiee", "Avis publié (simulation)"),
    ("offres_recues", "Offres reçues"),
    ("ouverture", "Séance d'ouverture tenue"),
    ("rapport", "Rapport d'évaluation établi"),
    ("avis", "Avis de la commission de contrôle"),
    ("attribuee", "Résultat publié"),
    ("signee", "Marché signé"),
    ("notifiee", "Marché notifié"),
]
LIBELLES_ETAPES = dict(ETAPES)
TYPES = {"appel_offres": "Appel d'offres", "simplifiee": "Procédure simplifiée", "consultation": "Consultation"}

# Entreprises fictives par famille de nature (jamais de nom d'entreprise reelle).
ENTREPRISES = {
    "informatique": ["Alpha Informatique SARL", "Société Numérique du Sahel", "Data Équipements SA", "Réseaux et Systèmes Plus",
                     "Bureautique Moderne SARL", "Infotech Méditerranée", "Société Pixel Pro", "Nord Matériel Informatique"],
    "travaux": ["Entreprise Bâtir Plus", "Société Génie Civil du Centre", "Travaux et Routes SA", "Constructions El Amel",
                "Société Aménagement Sud", "Entreprise Ouvrages Modernes", "Bâtiment et Infrastructures SARL", "Société Terrassements Nord"],
    "etudes": ["Bureau d'études Horizon", "Cabinet Ingénierie Conseil", "Bureau Études et Méthodes", "Cabinet Urbanisme Plus",
               "Bureau Technique Sahel", "Cabinet Expertise Aménagement", "Bureau Projets et Contrôle", "Cabinet Géo Conseil"],
    "fournitures": ["Société Fournitures Générales", "Équipements Pro SARL", "Société Commerce et Services", "Distribution Moderne SA",
                    "Société Approvisionnement Plus", "Services Intégrés SARL", "Société Logistique Centre", "Comptoir des Équipements"],
}
# (code, description pour la page, article)
ANOMALIES = [
    ("retard", "Offre arrivée après l'heure limite", "Art. 60 et 62"),
    ("sans_caution", "Cautionnement provisoire absent", "Art. 56"),
    ("piece_fiscale", "Attestation de situation fiscale manquante (régularisable)", "Art. 56 et 60"),
    ("anormalement_basse", "Prix anormalement bas", "Art. 65"),
    ("erreur_calcul", "Erreur arithmétique dans le bordereau des prix", "Art. 63"),
    ("validite_courte", "Durée de validité inférieure à celle exigée", "Art. 54"),
]
LIBELLES_ANOMALIES = {c: lib for c, lib, _ in ANOMALIES}
PIECES = [code for code, _, _ in controles.PIECES_OFFRE]


class Refus(ValueError):
    """Action contraire a une regle : rien n'est enregistre."""


def famille(nature):
    if nature in ("materiel_informatique", "logiciels_services_info", "etudes_tic"):
        return "informatique"
    return {"travaux": "travaux", "etudes": "etudes"}.get(nature, "fournitures")


def _iso(d):
    return d.isoformat() if isinstance(d, (datetime.date, datetime.datetime)) else d


def _evt(sim_id, date, etape, texte, article="", etat="info", utilisateur=""):
    db.executer("INSERT INTO sim_evenements(sim_id, date_simulee, etape, texte, article, etat, utilisateur, cree_le) "
                "VALUES (?,?,?,?,?,?,?,?)", sim_id, _iso(date), etape, texte, article, etat, utilisateur, db.maintenant())


def charger(sim_id):
    s = db.ligne("SELECT * FROM sim_procedures WHERE id=?", int(sim_id))
    if not s:
        raise Refus("Simulation introuvable.")
    return s


def offres(sim_id):
    return db.lignes("SELECT * FROM sim_offres WHERE sim_id=? ORDER BY lot, id", int(sim_id))


def reference(s):
    return "SIM-%d/%s" % (s["id"], (s.get("date_publication") or s.get("cree_le") or "")[:4])


def caution_provisoire(nature, estimation):
    """Art. 57 : 0,5 % a 1,5 % de l'estimation ; 1 % retenu, arrondi a la dizaine ; bureaux d'etudes dispenses."""
    if nature in ("etudes", "etudes_tic") or not estimation:
        return 0.0
    return float(round(estimation * 0.01 / 10) * 10)


def montant_estime(montant_ttc=None, quantite=None, prix_unitaire_ttc=None):
    """Estimation TTC : saisie, ou quantite x prix unitaire (calcule ici, jamais par le modele)."""
    if montant_ttc not in (None, ""):
        return float(montant_ttc)
    if quantite and prix_unitaire_ttc:
        return float(quantite) * float(prix_unitaire_ttc)
    return None


def delai_publicite(type_procedure, urgence):
    """(jours, article, hypothese) entre la publication et la date limite."""
    if type_procedure == "appel_offres":
        if urgence:
            return 15, "Art. 53 (modifié par le décret 2018-416) : 15 jours en cas d'urgence justifiée", False
        return 30, "Art. 53 (modifié par le décret 2018-416) : 30 jours au moins avant la date limite", False
    if type_procedure == "simplifiee":
        return 15, ("Art. 51 : délai raisonnable fixé par l'acheteur ; 15 jours retenus par la simulation "
                    "(hypothèse, aucune valeur uniforme dans le décret)"), True
    return 10, "Art. 5, 2e alinéa : consultation selon des procédures écrites ; 10 jours retenus (hypothèse)", True


def creer(objet, utilisateur, montant_ttc=None, quantite=None, prix_unitaire_ttc=None, nature=None, lots=1,
          urgence=False, motif_urgence="", validite_jours=60, date_publication=None):
    """Cree la simulation et publie l'avis (simulation) a la date choisie. Renvoie l'identifiant."""
    objet = (objet or "").strip()
    if not objet:
        raise Refus("L'objet de l'achat est obligatoire.")
    estimation = montant_estime(montant_ttc, quantite, prix_unitaire_ttc)
    if not estimation or estimation <= 0:
        raise Refus("Estimation TTC manquante : saisissez le montant, ou la quantité et le prix unitaire TTC.")
    nature = nature or regles.deduire_nature(objet)
    if nature not in regles.NATURES:
        raise Refus("Nature inconnue.")
    validite = int(validite_jours or 60)
    if not 1 <= validite <= 120:
        raise Refus("Durée de validité des offres : 120 jours au plus (art. 54).")
    prop = programmation.proposer(objet, estimation, int(lots or 1), None, nature)
    type_ = prop["type_procedure"]
    urgence = bool(urgence) and type_ == "appel_offres"
    if urgence and not (motif_urgence or "").strip():
        raise Refus("Urgence : le motif écrit est obligatoire pour réduire le délai à 15 jours (art. 53).")
    pub = cal.en_date(date_publication) or cal.aujourdhui()
    jours, article, _ = delai_publicite(type_, urgence)
    limite, etapes = cal.decaler(pub, jours, "calendaires", "apres", report_ferie=True)
    sid = db.inserer("sim_procedures", {
        "cree_par": utilisateur, "cree_le": db.maintenant(), "objet": objet, "nature": nature,
        "quantite": int(quantite) if quantite else None, "prix_unitaire_ttc": float(prix_unitaire_ttc) if prix_unitaire_ttc else None,
        "estimation_ttc": estimation, "lots": int(lots or 1), "type_procedure": type_, "urgence": int(urgence),
        "motif_urgence": (motif_urgence or "").strip() if urgence else "",
        "caution_provisoire": caution_provisoire(nature, estimation), "validite_jours": validite,
        "date_simulee": pub.isoformat(), "date_publication": pub.isoformat(), "date_limite": limite.isoformat(),
        "etape": "publiee", "graine": random.SystemRandom().randint(1, 10 ** 6)})
    db.journaliser(utilisateur, "simulation TUNEPS creee", "sim_procedures", sid)
    s = charger(sid)
    _evt(sid, pub, "publiee", "Procédure retenue : %s. %s" % (TYPES[type_], (prop.get("seuil") or {}).get("conclusion", "")),
         (prop.get("seuil") or {}).get("source", ""), "conforme", utilisateur)
    _evt(sid, pub, "publiee", "Avis %s publié sur TUNEPS (simulation). Date limite de réception : %s à %s. %s" % (
        reference(s), cal.fr(limite), HEURE_LIMITE, " ".join(etapes[1:])), article, "conforme", utilisateur)
    if s["caution_provisoire"]:
        _evt(sid, pub, "publiee", "Cautionnement provisoire : %s (1 %% de l'estimation, dans la fourchette de 0,5 à 1,5 %%)." %
             regles.montant(s["caution_provisoire"]), "Art. 57", "conforme", utilisateur)
    else:
        _evt(sid, pub, "publiee", "Pas de cautionnement provisoire : bureaux d'études dispensés.", "Art. 57", "info", utilisateur)
    _evt(sid, pub, "publiee", "Validité des offres : %d jours à compter du lendemain de la date limite." % validite, "Art. 54",
         "conforme", utilisateur)
    return sid


def avis(s, ar=False):
    """Texte de l'avis publie (simulation)."""
    jours, article, hyp = delai_publicite(s["type_procedure"], s["urgence"])
    caution = regles.montant(s["caution_provisoire"]) if s["caution_provisoire"] else ("معفى" if ar else "dispense (art. 57)")
    nom = {"appel_offres": ("appel d'offres", "طلب عروض"), "simplifiee": ("consultation en procédure simplifiée", "طلب عروض بإجراءات مبسطة"),
           "consultation": ("consultation", "استشارة")}[s["type_procedure"]]
    if ar:
        return ["تعتزم الوكالة العقارية الصناعية إجراء %s عدد %s يتعلق بـ: %s." % (nom[1], reference(s), s["objet"]),
                "يمكن الاطلاع على كراس الشروط وتحميله عبر منظومة الشراء العمومي على الخط TUNEPS (محاكاة).",
                "ترسل العروض عبر منظومة TUNEPS في أجل أقصاه %s على الساعة %s، ويعقد فتح العروض في نفس اليوم." % (
                    cal.fr(s["date_limite"]), HEURE_LIMITE),
                "الضمان الوقتي: %s. يبقى المشاركون ملزمين بعروضهم لمدة %d يوما بداية من اليوم الموالي للتاريخ الأقصى "
                "لقبول العروض (الفصل 54)." % (caution, s["validite_jours"])]
    return ["L'Agence Foncière Industrielle lance la %s n° %s relative à : %s." % (nom[0], reference(s), s["objet"]),
            "Le cahier des charges peut être consulté et téléchargé sur TUNEPS (simulation).",
            "Les offres sont transmises par TUNEPS au plus tard le %s à %s ; l'ouverture des offres a lieu le même jour." % (
                cal.fr(s["date_limite"]), HEURE_LIMITE),
            "Cautionnement provisoire : %s. Les soumissionnaires restent engagés par leurs offres pendant %d jours à compter "
            "du lendemain de la date limite de réception des offres (art. 54)." % (caution, s["validite_jours"]),
            "Délai de publicité : %d jours. %s" % (jours, article)]


def generer_offres(sim_id, utilisateur):
    """Avance l'horloge simulee a la date limite et genere les offres d'entreprises fictives (reproductible)."""
    s = charger(sim_id)
    if s["etape"] != "publiee":
        raise Refus("Les offres ont déjà été reçues.")
    if any(o["genere"] for o in offres(sim_id)):
        raise Refus("Offres déjà générées.")
    r = random.Random(s["graine"])
    noms = r.sample(ENTREPRISES[famille(s["nature"])], 7)
    codes = [c for c, _, _ in ANOMALIES]
    r.shuffle(codes)
    profils = [""] + codes  # une offre sans anomalie, puis une anomalie par offre
    r.shuffle(profils)
    limite = cal.en_date(s["date_limite"])
    est = s["estimation_ttc"]
    etudes = s["nature"] in ("etudes", "etudes_tic")
    for i, (nom, anomalie) in enumerate(zip(noms, profils)):
        montant = round(est * r.uniform(0.86, 1.12), 3)
        if anomalie == "anormalement_basse":
            montant = round(est * r.uniform(0.62, 0.70), 3)
        corrige = montant
        if anomalie == "erreur_calcul":
            corrige = round(montant * r.choice([1.018, 1.024, 0.983]), 3)
        if anomalie == "retard":
            arrivee = "%sT10:%02d" % (limite.isoformat(), r.randint(5, 50))
        else:
            jour = limite - datetime.timedelta(days=r.randint(0, 9))
            heure = "%02d:%02d" % (r.randint(8, 9), r.randint(0, 59)) if jour == limite else "%02d:%02d" % (r.randint(8, 16), r.randint(0, 59))
            arrivee = "%sT%s" % (jour.isoformat(), heure)
        pieces = {p: "oui" for p in PIECES}
        if anomalie == "piece_fiscale":
            pieces["fiscale"] = "non"
        db.inserer("sim_offres", {
            "sim_id": s["id"], "lot": 1, "soumissionnaire": nom + " (fictive)", "identifiant": "SIM-%04d" % r.randint(1, 9999),
            "arrivee": arrivee, "montant_lu": montant, "montant_corrige": corrige,
            "validite_offre": max(s["validite_jours"] - 30, 30) if anomalie == "validite_courte" else s["validite_jours"],
            "caution": "dispense" if etudes else ("non" if anomalie == "sans_caution" else "oui"),
            "pieces": json.dumps(pieces), "anomalie_prevue": anomalie, "genere": 1})
    db.modifier("sim_procedures", s["id"], {"date_simulee": limite.isoformat(), "etape": "offres_recues"}, utilisateur)
    _evt(s["id"], limite, "offres_recues", "Date limite atteinte : 7 offres reçues par TUNEPS (entreprises fictives). "
         "Certaines comportent volontairement des anomalies, à repérer lors de l'ouverture et de l'évaluation.",
         "Art. 60", "info", utilisateur)


def ajouter_offre(sim_id, champs, utilisateur):
    """Offre saisie a la main (avant la seance d'ouverture)."""
    s = charger(sim_id)
    if s["etape"] not in ("publiee", "offres_recues"):
        raise Refus("Les offres ne peuvent plus être ajoutées après l'ouverture.")
    nom = (champs.get("soumissionnaire") or "").strip()
    try:
        montant = float(str(champs.get("montant_lu") or "").replace(" ", "").replace(",", "."))
    except ValueError:
        raise Refus("Montant de l'offre invalide.")
    if not nom or montant <= 0:
        raise Refus("Nom de l'entreprise et montant obligatoires.")
    if "(fictive)" not in nom:
        nom += " (fictive)"
    arrivee = champs.get("arrivee") or "%sT09:00" % s["date_limite"]
    pieces = {p: ("non" if champs.get("piece_" + p) == "non" else "oui") for p in PIECES}
    db.inserer("sim_offres", {
        "sim_id": s["id"], "lot": 1, "soumissionnaire": nom, "identifiant": "SIM-MAN", "arrivee": arrivee,
        "montant_lu": montant, "montant_corrige": montant,
        "validite_offre": int(champs.get("validite_offre") or s["validite_jours"]),
        "caution": champs.get("caution") or "oui", "pieces": json.dumps(pieces), "genere": 0}, utilisateur)
    _evt(s["id"], s["date_simulee"], s["etape"], "Offre saisie à la main : %s." % nom, "", "info", utilisateur)


def saisie_controle(s, o):
    """Champs attendus par controles.verifier_offre."""
    pieces = json.loads(o.get("pieces") or "{}")
    res = {"arrivee": o["arrivee"], "limite": "%sT%s" % (s["date_limite"], HEURE_LIMITE), "caution": o["caution"],
           "validite_offre": str(o["validite_offre"] or ""), "validite_exigee": str(s["validite_jours"]),
           "couverture": o["couverture"], "cahier_signe": o["cahier_signe"]}
    res.update({"piece_" + k: v for k, v in pieces.items()})
    return res


def recevabilite(s, o):
    return controles.verifier_offre({"nature": s["nature"]}, saisie_controle(s, o))


def type_commission(s):
    return {"appel_offres": "ouverture", "simplifiee": "achats_simplifiee"}.get(s["type_procedure"], "")


def seance(sim_id, convocation, nb_membres, presents, president, utilisateur):
    """Seance d'ouverture le jour de la date limite (art. 58 ; art. 51 en procedure simplifiee)."""
    s = charger(sim_id)
    if s["etape"] != "offres_recues":
        raise Refus("La séance d'ouverture suit la réception des offres.")
    if not offres(sim_id):
        raise Refus("Aucune offre reçue : la procédure serait déclarée infructueuse.")
    conv = cal.en_date(convocation)
    if not conv or conv > cal.en_date(s["date_limite"]):
        raise Refus("Date de convocation invalide : elle précède la séance.")
    se = {"date": s["date_limite"], "convocation_le": conv.isoformat(), "nb_membres": int(nb_membres),
          "membres_presents": int(presents), "president_present": 1 if president else 0, "pv": "PV simulé",
          "type": type_commission(s)}
    constats = controles.controle_seance(se, {"type": se["type"]}, {"date_limite_offres": s["date_limite"]})
    db.modifier("sim_procedures", s["id"], {"date_convocation": conv.isoformat(), "nb_membres": int(nb_membres),
                                            "membres_presents": int(presents), "president_present": se["president_present"],
                                            "date_ouverture": s["date_limite"], "etape": "ouverture"}, utilisateur)
    for c in constats:
        if c["point"] == "Proces-verbal":
            continue
        _evt(s["id"], s["date_limite"], "ouverture", "%s : %s" % (c["point"], c["detail"]), c["source"],
             {"conforme": "conforme", "anomalie": "ecart"}.get(c["etat"], "info"), utilisateur)
    for o in offres(sim_id):
        r = recevabilite(s, o)
        _evt(s["id"], s["date_limite"], "ouverture", "Offre %s : %s." % (o["soumissionnaire"], r["conclusion"]),
             "Art. 56 à 63", {"danger": "ecart", "attention": "ecart"}.get(r["ton"], "conforme"), utilisateur)
    return constats


def controles_seance(s):
    if not s.get("date_ouverture"):
        return []
    se = {"date": s["date_limite"], "convocation_le": s["date_convocation"], "nb_membres": s["nb_membres"],
          "membres_presents": s["membres_presents"], "president_present": s["president_present"], "pv": "PV simulé",
          "type": type_commission(s)}
    return [c for c in controles.controle_seance(se, {"type": se["type"]}, {"date_limite_offres": s["date_limite"]})
            if c["point"] != "Proces-verbal"]


def accorder_delai(sim_id, oid, jours, utilisateur):
    """Art. 60 : delai pour completer une piece ; la reponse de l'entreprise fictive est simulee (piece fournie)."""
    s = charger(sim_id)
    o = db.ligne("SELECT * FROM sim_offres WHERE id=? AND sim_id=?", int(oid), s["id"])
    if not o or s["etape"] != "ouverture":
        raise Refus("Délai possible seulement après l'ouverture, pour une offre de cette simulation.")
    pieces = json.loads(o["pieces"] or "{}")
    manquantes = [k for k, v in pieces.items() if v == "non"]
    if not manquantes:
        raise Refus("Aucune pièce manquante pour cette offre.")
    jours = max(1, min(int(jours or 5), 15))
    fin, _ = cal.decaler(s["date_limite"], jours, "calendaires", "apres", report_ferie=True)
    for k in manquantes:
        pieces[k] = "oui"
    db.modifier("sim_offres", o["id"], {"pieces": json.dumps(pieces)}, utilisateur)
    if fin > cal.en_date(s["date_simulee"]):
        db.modifier("sim_procedures", s["id"], {"date_simulee": fin.isoformat()}, utilisateur)
    _evt(s["id"], fin, "ouverture", "Délai de %d jours accordé à %s pour compléter : %s. Pièce reçue le %s (réponse simulée)." % (
        jours, o["soumissionnaire"], ", ".join(manquantes), cal.fr(fin)), "Art. 60", "conforme", utilisateur)


def demander_precisions(sim_id, oid, utilisateur):
    """Art. 65 : demande ecrite de precisions pour une offre potentiellement anormalement basse ; reponse simulee."""
    s = charger(sim_id)
    o = db.ligne("SELECT * FROM sim_offres WHERE id=? AND sim_id=?", int(oid), s["id"])
    if not o or s["etape"] != "ouverture":
        raise Refus("Demande possible pendant l'évaluation, pour une offre de cette simulation.")
    texte = ("Réponse simulée : l'entreprise invoque des stocks déjà acquis et une marge réduite, avec des justificatifs "
             "partiels. La commission apprécie si ces justifications sont suffisantes.")
    db.modifier("sim_offres", o["id"], {"precisions": texte}, utilisateur)
    _evt(s["id"], s["date_simulee"], "ouverture", "Précisions demandées par écrit à %s (offre potentiellement anormalement "
         "basse). %s" % (o["soumissionnaire"], texte), "Art. 65", "info", utilisateur)


def decider(sim_id, oid, decision, motif, utilisateur):
    """Decision de la commission (jouee par l'utilisateur) : retenue ou ecartee, motif obligatoire pour ecarter."""
    s = charger(sim_id)
    o = db.ligne("SELECT * FROM sim_offres WHERE id=? AND sim_id=?", int(oid), s["id"])
    if not o or s["etape"] != "ouverture":
        raise Refus("Les décisions sur les offres se prennent après l'ouverture et avant le rapport.")
    if decision not in ("retenue", "ecartee"):
        raise Refus("Décision inconnue.")
    motif = (motif or "").strip()
    if decision == "ecartee" and not motif:
        raise Refus("Aucune offre n'est écartée sans motif écrit de la commission.")
    r = recevabilite(s, o)
    oab = anormalement_basse(s, o["id"])
    if decision == "ecartee" and oab and not o["precisions"] and "bas" in motif.lower():
        raise Refus("Offre potentiellement anormalement basse : demandez d'abord par écrit les précisions utiles, puis "
                    "appréciez les justifications avant de l'écarter (art. 65).")
    if decision == "retenue" and r["ton"] == "danger":
        raise Refus("Offre avec un motif de rejet (%s) : elle ne peut pas être retenue." % r["conclusion"].lower())
    if decision == "retenue" and any(p["resultat"] == "regulariser" for p in r["points"]):
        raise Refus("Pièce ou signature à compléter d'abord : accordez un délai (art. 60) avant de retenir l'offre.")
    db.modifier("sim_offres", o["id"], {"decision": decision, "motif_decision": motif}, utilisateur)
    _evt(s["id"], s["date_simulee"], "ouverture", "Commission : offre %s %s%s." % (
        o["soumissionnaire"], "retenue" if decision == "retenue" else "écartée", (" (motif : %s)" % motif) if motif else ""),
        "Art. 63 à 67", "info", utilisateur)
    if decision == "retenue" and oab and not o["precisions"]:
        _evt(s["id"], s["date_simulee"], "ouverture", "Attention : %s est retenue alors que son prix paraît anormalement bas, "
             "sans demande de précisions. Risque d'inexécution à apprécier (art. 65)." % o["soumissionnaire"], "Art. 65",
             "ecart", utilisateur)


def anormalement_basse(s, oid):
    """Constat de l'indicateur interne (art. 65 ne fixe aucun seuil) pour une offre, ou None."""
    for x in synthese(s):
        for f in x["offres"]:
            if f["offre"]["id"] == oid:
                return next((c["constat"] for c in f["financier"] if "anormalement" in c["point"]), None)
    return None


def _offre_eval(o):
    """Offre au format attendu par le module d'evaluation."""
    pieces = json.loads(o.get("pieces") or "{}")
    adm = {"caution": {"oui": "presente", "non": "manquante", "dispense": "non exigee"}.get(o["caution"], ""),
           "fiscal": "presente" if pieces.get("fiscale") == "oui" else "manquante",
           "cnss": "presente" if pieces.get("sociale") == "oui" else "manquante",
           "faillite": "presente" if pieces.get("faillite") == "oui" else "manquante",
           "rne": "presente" if pieces.get("registre") == "oui" else "manquante",
           "honneur_dons": "presente" if pieces.get("probite") == "oui" else "manquante",
           "honneur_agent": "presente" if pieces.get("ancien_agent") == "oui" else "manquante",
           "autres": "presente" if pieces.get("autres") == "oui" else "manquante"}
    return {"id": o["id"], "lot_numero": o["lot"], "soumissionnaire": o["soumissionnaire"], "montant_lu": o["montant_lu"],
            "montant_corrige": o["montant_corrige"], "pieces_admin": json.dumps(adm), "decision": o["decision"],
            "motif_decision": o["motif_decision"], "conformite_technique": "", "observations": o.get("precisions") or ""}


def _p_eval(s):
    return {"reference": reference(s), "objet": s["objet"], "nature": s["nature"], "estimation_ttc": s["estimation_ttc"],
            "date_limite_offres": s["date_limite"], "date_ouverture": s["date_ouverture"]}


def synthese(s):
    os_ = offres(s["id"])
    return evaluation.synthese(_p_eval(s), [_offre_eval(o) for o in os_], [], [])


def projet_rapport(s):
    return evaluation.projet_rapport(_p_eval(s), [_offre_eval(o) for o in offres(s["id"])], [], [],
                                     "Commission simulée")


def commission_controle(s):
    """Organe de controle competent (art. 164) ; avis sur le rapport simule pour l'appel d'offres seulement."""
    if s["type_procedure"] != "appel_offres":
        return None
    return next((o for o in regles.organes(s["type_procedure"], s["nature"], s["estimation_ttc"])
                 if "contrôle" in o["organe"].lower()), None)


def etablir_rapport(sim_id, date_rapport, utilisateur):
    s = charger(sim_id)
    if s["etape"] != "ouverture":
        raise Refus("Le rapport suit la séance d'ouverture.")
    os_ = offres(sim_id)
    sans = [o["soumissionnaire"] for o in os_ if not o["decision"]]
    if sans:
        raise Refus("Décision de la commission à saisir pour chaque offre (%d restante(s))." % len(sans))
    if not any(o["decision"] == "retenue" for o in os_):
        raise Refus("Aucune offre retenue : la procédure serait déclarée infructueuse (art. 69), non simulé ici.")
    d = cal.en_date(date_rapport)
    if not d or d < cal.en_date(s["date_simulee"]):
        raise Refus("Date du rapport invalide : elle suit l'ouverture.")
    db.modifier("sim_procedures", s["id"], {"date_rapport": d.isoformat(), "date_simulee": d.isoformat(), "etape": "rapport"},
                utilisateur)
    n = cal.ecart_jours(s["date_limite"], d)
    _evt(s["id"], d, "rapport", "Rapport d'évaluation établi le %s, %d jours après l'ouverture. Le délai interne de 15 jours "
         "de l'AFI reste inactif tant que la note de la DG n'est pas fournie." % (cal.fr(d), n), "Art. 67", "info", utilisateur)
    if not commission_controle(charger(sim_id)):
        db.modifier("sim_procedures", s["id"], {"etape": "avis"}, utilisateur)
        _evt(s["id"], d, "avis", "Avis de la commission de contrôle sur le rapport : non simulé pour une %s (hypothèse de "
             "l'application, à vérifier par le référent juridique)." % TYPES[s["type_procedure"]].lower(), "Art. 51 et 164",
             "info", utilisateur)


def enregistrer_avis(sim_id, date_avis, avis_, utilisateur):
    s = charger(sim_id)
    org = commission_controle(s)
    if s["etape"] != "rapport" or not org:
        raise Refus("L'avis de la commission de contrôle suit le rapport d'évaluation (appel d'offres).")
    if avis_ not in ("favorable", "reserves", "defavorable"):
        raise Refus("Avis inconnu.")
    d = cal.en_date(date_avis)
    if not d or d < cal.en_date(s["date_rapport"]):
        raise Refus("Date de l'avis invalide : elle suit la transmission du rapport.")
    limite, _ = cal.decaler(s["date_rapport"], 20, "calendaires", "apres")
    db.modifier("sim_procedures", s["id"], {"date_avis_commission": d.isoformat(), "avis_commission": avis_,
                                            "date_simulee": d.isoformat(), "etape": "avis"}, utilisateur)
    _evt(s["id"], d, "avis", "%s : avis %s le %s. Délai de 20 jours à compter du dossier complet : %s (au plus tard le %s)." % (
        org["organe"], {"favorable": "favorable", "reserves": "favorable avec réserves", "defavorable": "défavorable"}[avis_],
        cal.fr(d), "respecté" if d <= limite else "dépassé", cal.fr(limite)), "Art. 72",
        "conforme" if d <= limite else "ecart", utilisateur)
    if avis_ == "defavorable":
        _evt(s["id"], d, "avis", "Avis défavorable : le conseil d'administration ne peut passer outre que par décision "
             "spéciale approuvée par le ministre de tutelle. La simulation s'arrête ici.", "Art. 163", "ecart", utilisateur)


def validite_jusquau(s):
    return cal.en_date(s["date_limite"]) + datetime.timedelta(days=s["validite_jours"])


def publier_resultat(sim_id, oid, date_pub, utilisateur):
    s = charger(sim_id)
    if s["etape"] != "avis" or s["avis_commission"] == "defavorable":
        raise Refus("Le résultat se publie après le rapport et, en appel d'offres, après un avis non défavorable.")
    o = db.ligne("SELECT * FROM sim_offres WHERE id=? AND sim_id=? AND decision='retenue'", int(oid), s["id"])
    if not o:
        raise Refus("Choisissez une offre retenue par la commission.")
    d = cal.en_date(date_pub)
    if not d or d < cal.en_date(s["date_simulee"]):
        raise Refus("Date de publication invalide.")
    db.modifier("sim_procedures", s["id"], {"attributaire_id": o["id"], "date_publication_resultat": d.isoformat(),
                                            "date_simulee": d.isoformat(), "etape": "attribuee"}, utilisateur)
    syn = synthese(s)
    moins = syn[0]["moins_disante"]["offre"]["id"] if syn and syn[0]["moins_disante"] else None
    _evt(s["id"], d, "attribuee", "Résultat publié sur TUNEPS (simulation) : attributaire %s, %s TTC.%s" % (
        o["soumissionnaire"], regles.montant(o["montant_corrige"] or o["montant_lu"]),
        "" if o["id"] == moins else " Ce n'est pas l'offre la moins disante parmi les offres retenues : la méthodologie du "
                                    "cahier des charges doit le justifier."), "Art. 73",
        "conforme" if o["id"] == moins else "ecart", utilisateur)
    if d > validite_jusquau(s):
        _evt(s["id"], d, "attribuee", "Validité des offres expirée le %s : prorogation à demander aux soumissionnaires." %
             cal.fr(validite_jusquau(s)), "Art. 54", "ecart", utilisateur)


def signer(sim_id, date_sig, utilisateur):
    s = charger(sim_id)
    if s["etape"] != "attribuee":
        raise Refus("La signature suit la publication du résultat.")
    d = cal.en_date(date_sig)
    mini, etapes = cal.decaler(s["date_publication_resultat"], 5, "ouvrables", "apres")
    if not d or d < mini:
        raise Refus("Signature au plus tôt le %s : 5 jours ouvrables après la publication du résultat (art. 74). %s" % (
            cal.fr(mini), " ".join(etapes[1:-1])))
    db.modifier("sim_procedures", s["id"], {"date_signature": d.isoformat(), "date_simulee": d.isoformat(), "etape": "signee"},
                utilisateur)
    _evt(s["id"], d, "signee", "Marché signé le %s (au plus tôt le %s)." % (cal.fr(d), cal.fr(mini)), "Art. 74", "conforme",
         utilisateur)
    if d > validite_jusquau(s):
        _evt(s["id"], d, "signee", "Signature après la fin de validité des offres (%s) : accord écrit de l'attributaire "
             "pour prolonger sa validité indispensable." % cal.fr(validite_jusquau(s)), "Art. 54", "ecart", utilisateur)


def notifier(sim_id, date_notif, utilisateur):
    s = charger(sim_id)
    if s["etape"] != "signee":
        raise Refus("La notification suit la signature.")
    d = cal.en_date(date_notif)
    if not d or d < cal.en_date(s["date_signature"]):
        raise Refus("La notification ne peut pas précéder la signature.")
    db.modifier("sim_procedures", s["id"], {"date_notification": d.isoformat(), "date_simulee": d.isoformat(),
                                            "etape": "notifiee"}, utilisateur)
    _evt(s["id"], d, "notifiee", "Marché notifié au titulaire le %s, avant tout commencement d'exécution. Durée totale de la "
         "passation simulée : %d jours depuis la publication." % (cal.fr(d), cal.ecart_jours(s["date_publication"], d)),
         "Art. 74", "conforme", utilisateur)


def supprimer(sim_id, utilisateur):
    s = charger(sim_id)
    db.executer("DELETE FROM sim_offres WHERE sim_id=?", s["id"])
    db.executer("DELETE FROM sim_evenements WHERE sim_id=?", s["id"])
    db.executer("DELETE FROM sim_procedures WHERE id=?", s["id"])
    db.journaliser(utilisateur, "simulation TUNEPS supprimee", "sim_procedures", s["id"])


def chronologie(sim_id):
    return db.lignes("SELECT * FROM sim_evenements WHERE sim_id=? ORDER BY id", int(sim_id))


def resume(sim_id):
    """Vue compacte pour l'assistant (lecture seule, donnees fictives)."""
    s = charger(sim_id)
    os_ = offres(sim_id)
    res = {"simulation": reference(s), "avertissement": "SIMULATION : entreprises fictives, aucune publication réelle sur TUNEPS.",
           "objet": s["objet"], "nature": regles.NATURES.get(s["nature"]), "procedure": TYPES[s["type_procedure"]],
           "estimation_ttc": s["estimation_ttc"], "etape": LIBELLES_ETAPES.get(s["etape"]), "date_simulee": s["date_simulee"],
           "date_publication": s["date_publication"], "date_limite": s["date_limite"],
           "caution_provisoire": s["caution_provisoire"], "validite_offres_jours": s["validite_jours"],
           "offres": [], "chronologie": [{"date": e["date_simulee"], "etat": e["etat"], "texte": e["texte"], "article": e["article"]}
                                         for e in chronologie(sim_id)][-20:], "lien": "/simulation/%d" % s["id"]}
    if s["etape"] != "publiee":
        fin = {f["offre"]["id"]: f for x in synthese(s) for f in x["offres"]}
        for o in os_:
            r = recevabilite(s, o)
            res["offres"].append({"entreprise": o["soumissionnaire"], "montant_lu": o["montant_lu"],
                                  "montant_corrige": o["montant_corrige"], "recevabilite": r["conclusion"],
                                  "points": [p["point"] + " : " + p["libelle"] for p in r["points"] if p["resultat"] not in ("ok", "sans_objet")],
                                  "verification_financiere": [x["constat"] for x in fin.get(o["id"], {}).get("financier", []) if x["gravite"]],
                                  "decision_commission": o["decision"] or "à prendre", "motif": o["motif_decision"]})
    return res
