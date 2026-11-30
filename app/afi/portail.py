"""Portail simule des achats publics : site de demonstration, distinct de l'application, ou l'on consulte les avis
publies, les offres recues (apres ouverture) et les resultats.

Il presente deux sources :
- un jeu de donnees statiques (DEMO) : dix avis fictifs, chacun illustrant un cas du decret 2014-1039 (offres
  irrecevables, prix anormalement bas, urgence, prorogation, procedure infructueuse, annulation, allotissement...) ;
- les simulations creees dans l'application (page Simulation TUNEPS).

Ce n'est pas TUNEPS : aucune donnee n'est publiee, les entreprises sont fictives. Les dates des avis de demonstration
sont exprimees en jours par rapport a la date du jour, pour que les etats restent coherents dans le temps. Les
controles de recevabilite et les constats financiers sont calcules par les fonctions de l'application, pas saisis.
"""
import datetime

from . import calendrier as cal
from . import controles, db, evaluation, regles

ACHETEUR = "Agence Foncière Industrielle (AFI)"
HEURE = "10:00"
TYPES = {"appel_offres": "Appel d'offres", "simplifiee": "Procédure simplifiée", "consultation": "Consultation"}
ETATS = {"en_cours": ("Publicité en cours", "info"), "ouvert": ("Offres ouvertes, évaluation en cours", "attention"),
         "attribue": ("Attribué", "ok"), "attribue_partiel": ("Attribué en partie", "ok"),
         "infructueux": ("Infructueux", "danger"), "annule": ("Annulé", "danger")}
PIECES = [c for c, _, _ in controles.PIECES_OFFRE]


def _o(nom, h, lu, corrige=None, validite=None, caution="oui", manque=(), decision="", motif="", lot=1, precisions=""):
    """Offre de demonstration : h = heure d'arrivee en heures par rapport a la date limite (10:00)."""
    return {"nom": nom + " (fictive)", "h": h, "lu": lu, "corrige": lu if corrige is None else corrige, "validite": validite,
            "caution": caution, "manque": list(manque), "decision": decision, "motif": motif, "lot": lot,
            "precisions": precisions}


DEMO = [
    {"code": "D01", "objet": "Acquisition de 40 ordinateurs portables", "nature": "materiel_informatique",
     "type": "simplifiee", "estimation": 100000, "publication": -6, "limite": 9, "validite": 60, "caution": 1000,
     "etat": "en_cours",
     "cas": ("Publicité en cours : les offres restent scellées",
             "Procédure simplifiée (art. 50 : informatique de 100 000 à 200 000 DT). Délai raisonnable fixé par l'acheteur "
             "(art. 51). Les offres déposées sur le système ne sont visibles qu'à l'ouverture, le jour de la date limite.",
             "Art. 50, 51 et 58"),
     "offres": [], "evenements": []},
    {"code": "D02", "objet": "Travaux de voirie de la zone industrielle n° 3 (fictive)", "nature": "travaux",
     "type": "appel_offres", "estimation": 2400000, "publication": -40, "limite": -8, "validite": 60, "caution": 24000,
     "etat": "ouvert",
     "cas": ("Ouverture des offres : six anomalies à repérer",
             "Sept offres reçues. Une est conforme ; les six autres illustrent chacune un cas : offre tardive, cautionnement "
             "absent, attestation fiscale manquante (régularisable), prix anormalement bas, erreur arithmétique, validité "
             "inférieure à celle exigée. La commission apprécie et motive ; rien n'est écarté automatiquement.",
             "Art. 54, 56, 60, 62, 63 et 65"),
     "offres": [_o("Entreprise Bâtir Plus", -48, 2310450.0),
                _o("Société Génie Civil du Centre", 0.42, 2285700.0),
                _o("Travaux et Routes SA", -26, 2352000.0, caution="non"),
                _o("Constructions El Amel", -70, 2398900.0, manque=["fiscale"]),
                _o("Société Aménagement Sud", -5, 1590000.0),
                _o("Entreprise Ouvrages Modernes", -30, 2380000.0, corrige=2437120.0),
                _o("Bâtiment et Infrastructures SARL", -96, 2295400.0, validite=30)],
     "evenements": [(-40, "Avis publié.", "Art. 53"), (-8, "Séance d'ouverture des offres, le jour de la date limite.", "Art. 58")]},
    {"code": "D03", "objet": "Fourniture de mobilier de bureau", "nature": "fournitures_services", "type": "appel_offres",
     "estimation": 350000, "publication": -75, "limite": -45, "validite": 90, "caution": 3500, "etat": "attribue",
     "cas": ("Prix anormalement bas : précisions écrites avant toute éviction",
             "L'offre la moins chère est inférieure de plus de 30 % à l'estimation. La commission a demandé par écrit des "
             "précisions ; les justifications étant insuffisantes, l'offre a été écartée par une décision motivée. Le marché "
             "est attribué à l'offre la moins disante parmi les offres retenues.", "Art. 65, 67, 72 et 73"),
     "offres": [_o("Société Fournitures Générales", -50, 341000.0, decision="retenue"),
                _o("Comptoir des Équipements", -20, 228000.0, decision="ecartee",
                   motif="Prix anormalement bas : justifications écrites insuffisantes (art. 65)",
                   precisions="Précisions demandées le jour J+7 ; réponse : remise exceptionnelle non justifiée par des devis."),
                _o("Équipements Pro SARL", -72, 362500.0, decision="retenue"),
                _o("Distribution Moderne SA", -9, 355900.0, decision="retenue")],
     "resultat": {"lot": 1, "nom": "Société Fournitures Générales (fictive)", "montant": 341000.0, "date": -6},
     "evenements": [(-75, "Avis publié.", "Art. 53"), (-45, "Ouverture des offres.", "Art. 58"),
                    (-38, "Précisions demandées par écrit à Comptoir des Équipements (fictive).", "Art. 65"),
                    (-30, "Rapport d'évaluation établi.", "Art. 67"),
                    (-15, "Avis favorable de la commission interne de contrôle des marchés.", "Art. 72"),
                    (-6, "Résultat publié.", "Art. 73")]},
    {"code": "D04", "objet": "Étude géotechnique du lotissement industriel n° 5 (fictif)", "nature": "etudes",
     "type": "simplifiee", "estimation": 90000, "publication": -60, "limite": -45, "validite": 60, "caution": 0,
     "etat": "attribue",
     "cas": ("Bureaux d'études dispensés du cautionnement provisoire",
             "Procédure simplifiée (art. 50 : études de 50 000 à 100 000 DT). Aucun cautionnement provisoire n'est exigé des "
             "bureaux d'études. Un extrait du registre manquant a été complété dans le délai accordé.", "Art. 50, 57 et 60"),
     "offres": [_o("Bureau d'études Horizon", -30, 84200.0, caution="dispense", decision="retenue"),
                _o("Cabinet Ingénierie Conseil", -55, 88900.0, caution="dispense", decision="retenue"),
                _o("Bureau Technique Sahel", -12, 79600.0, caution="dispense", decision="retenue",
                   precisions="Extrait du registre de commerce complété dans le délai de 5 jours accordé (art. 60).")],
     "resultat": {"lot": 1, "nom": "Bureau Technique Sahel (fictive)", "montant": 79600.0, "date": -12},
     "evenements": [(-60, "Avis publié.", "Art. 51"), (-45, "Ouverture des offres par la commission d'achats.", "Art. 51"),
                    (-42, "Délai de 5 jours accordé à Bureau Technique Sahel (fictive) pour compléter une pièce.", "Art. 60"),
                    (-12, "Résultat publié.", "Art. 73")]},
    {"code": "D05", "objet": "Travaux de réfection de clôtures", "nature": "travaux", "type": "simplifiee",
     "estimation": 450000, "publication": -50, "limite": -35, "validite": 60, "caution": 4500, "etat": "infructueux",
     "cas": ("Procédure infructueuse : aucune offre recevable",
             "Deux offres seulement : l'une est arrivée après l'heure limite, l'autre sans cautionnement provisoire. Aucune "
             "n'étant recevable, la procédure est déclarée infructueuse et une nouvelle mise en concurrence est lancée.",
             "Art. 56, 62 et 69"),
     "offres": [_o("Société Terrassements Nord", 1.5, 438000.0, decision="ecartee",
                   motif="Offre parvenue après la date et l'heure limites (art. 62)"),
                _o("Entreprise Ouvrages Modernes", -40, 442700.0, caution="non", decision="ecartee",
                   motif="Absence de cautionnement provisoire (art. 56)")],
     "evenements": [(-50, "Avis publié.", "Art. 51"), (-35, "Ouverture : aucune offre recevable.", "Art. 51 et 56"),
                    (-28, "Procédure déclarée infructueuse ; nouvelle mise en concurrence à lancer.", "Art. 69")]},
    {"code": "D06", "objet": "Travaux urgents de réparation d'un ouvrage hydraulique", "nature": "travaux",
     "type": "appel_offres", "estimation": 1200000, "publication": -16, "limite": -1, "validite": 60, "caution": 12000,
     "etat": "ouvert", "urgence": "Effondrement partiel d'un dalot menaçant l'accès à la zone (motif écrit conservé).",
     "cas": ("Urgence : délai de publicité réduit à 15 jours",
             "Le délai de 30 jours entre la publication et la date limite est réduit à 15 jours, sur motif écrit d'urgence "
             "conservé au dossier. Trois offres conformes reçues.", "Art. 53 (modifié par le décret 2018-416)"),
     "offres": [_o("Société Génie Civil du Centre", -20, 1185000.0), _o("Constructions El Amel", -3, 1162400.0),
                _o("Travaux et Routes SA", -44, 1219900.0)],
     "evenements": [(-16, "Avis publié en urgence (15 jours).", "Art. 53"), (-1, "Ouverture des offres.", "Art. 58")]},
    {"code": "D07", "objet": "Acquisition de véhicules utilitaires", "nature": "fournitures_services",
     "type": "appel_offres", "estimation": 600000, "publication": -20, "limite": 24, "validite": 90, "caution": 6000,
     "etat": "en_cours",
     "cas": ("Avis rectificatif : date limite reportée",
             "À la suite de questions des candidats sur les caractéristiques techniques, la date limite a été reportée de "
             "14 jours par un avis rectificatif publié par les mêmes voies que l'avis initial. Cette prorogation devra être "
             "justifiée dans le rapport d'évaluation.", "Art. 53 et 67"),
     "offres": [],
     "evenements": [(-20, "Avis publié.", "Art. 53"),
                    (-5, "Avis rectificatif : date limite reportée de 14 jours (questions des candidats, réponse à tous).",
                     "Art. 67 (justification de la prorogation)")]},
    {"code": "D08", "objet": "Fourniture et installation de climatiseurs (2 lots)", "nature": "fournitures_services",
     "type": "appel_offres", "estimation": 520000, "publication": -70, "limite": -40, "validite": 90, "caution": 5200,
     "etat": "attribue_partiel",
     "cas": ("Allotissement : un lot attribué, un lot infructueux",
             "Lot 1 (bâtiment administratif) attribué à l'offre la moins disante. Lot 2 (ateliers) : les deux offres sont "
             "techniquement non conformes, le lot est déclaré infructueux. Les seuils s'apprécient sur le montant total.",
             "Art. 9, 63 et 69"),
     "offres": [_o("Société Approvisionnement Plus", -30, 268000.0, lot=1, decision="retenue"),
                _o("Services Intégrés SARL", -60, 281500.0, lot=1, decision="retenue"),
                _o("Société Approvisionnement Plus", -30, 239000.0, lot=2, decision="ecartee",
                   motif="Puissance frigorifique inférieure au cahier des charges (non conforme techniquement)"),
                _o("Société Logistique Centre", -8, 247300.0, lot=2, decision="ecartee",
                   motif="Absence de fiche technique du matériel proposé (non conforme techniquement)")],
     "resultat": {"lot": 1, "nom": "Société Approvisionnement Plus (fictive)", "montant": 268000.0, "date": -10},
     "evenements": [(-70, "Avis publié.", "Art. 53"), (-40, "Ouverture des offres.", "Art. 58"),
                    (-18, "Lot 2 déclaré infructueux.", "Art. 69"), (-10, "Résultat du lot 1 publié.", "Art. 73")]},
    {"code": "D09", "objet": "Maintenance du réseau informatique", "nature": "logiciels_services_info",
     "type": "simplifiee", "estimation": 180000, "publication": -90, "limite": -75, "validite": 60, "caution": 1800,
     "etat": "attribue",
     "cas": ("Validité des offres dépassée : prorogation",
             "La validité de 60 jours a expiré avant l'attribution. L'acheteur a demandé aux soumissionnaires de proroger "
             "la validité de leur offre ; l'attributaire a donné son accord écrit avant la publication du résultat.",
             "Art. 54"),
     "offres": [_o("Infotech Méditerranée", -26, 171800.0, decision="retenue"),
                _o("Réseaux et Systèmes Plus", -50, 176400.0, decision="retenue")],
     "resultat": {"lot": 1, "nom": "Infotech Méditerranée (fictive)", "montant": 171800.0, "date": -8},
     "evenements": [(-90, "Avis publié.", "Art. 51"), (-75, "Ouverture des offres.", "Art. 51"),
                    (-20, "Prorogation de validité demandée ; accord écrit de l'attributaire reçu.", "Art. 54"),
                    (-8, "Résultat publié.", "Art. 73")]},
    {"code": "D10", "objet": "Aménagement des espaces verts d'une zone industrielle", "nature": "travaux",
     "type": "appel_offres", "estimation": 800000, "publication": -45, "limite": -10, "validite": 60, "caution": 8000,
     "etat": "annule",
     "cas": ("Annulation pour un motif d'intérêt général",
             "Après l'ouverture, le projet a été redéfini (emprise modifiée). L'acheteur a annulé l'appel d'offres pour des "
             "considérations d'intérêt général et en a informé les candidats.", "Art. 69, 3e alinéa"),
     "offres": [_o("Société Aménagement Sud", -6, 776000.0), _o("Entreprise Bâtir Plus", -33, 812300.0)],
     "evenements": [(-45, "Avis publié.", "Art. 53"), (-10, "Ouverture des offres.", "Art. 58"),
                    (-4, "Appel d'offres annulé ; candidats informés.", "Art. 69")]},
]


def _jour(offset):
    return cal.aujourdhui() + datetime.timedelta(days=offset)


def _constats(nature, validite_exigee, limite, offres, estimation):
    """Recevabilite (controles.verifier_offre) et constats financiers (evaluation) de chaque offre."""
    seuil = float(db.parametre("oab_seuil_pct", "20") or 20)
    for o in offres:
        saisie = {"arrivee": o["arrivee"], "limite": "%sT%s" % (limite.isoformat(), HEURE), "caution": o["caution"],
                  "validite_offre": str(o["validite"]), "validite_exigee": str(validite_exigee), "couverture": "totale",
                  "cahier_signe": "oui"}
        saisie.update({"piece_" + p: ("non" if p in o["manque"] else "oui") for p in PIECES})
        o["controle"] = controles.verifier_offre({"nature": nature}, saisie)
        autres = [x["corrige"] for x in offres if x is not o and x["lot"] == o["lot"]]
        lots = {x["lot"] for x in offres}
        o["financier"] = [c for c in evaluation.verification_financiere(
            {"montant_lu": o["lu"], "montant_corrige": o["corrige"]}, estimation if len(lots) == 1 else None, autres, seuil)
            if c["gravite"]]
    return offres


def _demo(d):
    pub, limite = _jour(d["publication"]), _jour(d["limite"])
    etat = "en_cours" if limite > cal.aujourdhui() else d["etat"]
    offres = []
    if etat != "en_cours":
        for x in d["offres"]:
            arrivee = datetime.datetime.combine(limite, datetime.time(10, 0)) + datetime.timedelta(hours=x["h"])
            offres.append(dict(x, arrivee=arrivee.strftime("%Y-%m-%dT%H:%M"), validite=x["validite"] or d["validite"]))
        _constats(d["nature"], d["validite"], limite, offres, d["estimation"])
    res = d.get("resultat")
    return {"id": d["code"], "source": "demo", "reference": "DEMO-%s/%d" % (d["code"][1:], pub.year), "objet": d["objet"],
            "nature": d["nature"], "nature_lib": regles.NATURES.get(d["nature"], d["nature"]), "type": d["type"],
            "type_lib": TYPES[d["type"]], "estimation": d["estimation"], "publication": pub, "limite": limite,
            "validite": d["validite"], "caution": d["caution"], "urgence": d.get("urgence", ""), "etat": etat,
            "etat_lib": ETATS[etat][0], "ton": ETATS[etat][1], "cas": d["cas"],
            "evenements": [(_jour(j), t, a) for j, t, a in d["evenements"] if _jour(j) <= cal.aujourdhui()],
            "offres": offres, "nb_offres": len(d["offres"]) if etat != "en_cours" else None,
            "resultat": dict(res, date=_jour(res["date"])) if res and etat != "en_cours" else None, "lien_app": None}


def _simulation(s):
    from . import simulation
    limite = cal.en_date(s["date_limite"])
    etape = s["etape"]
    if etape in ("attribuee", "signee", "notifiee"):
        etat = "attribue"
    elif etape == "publiee" and limite > cal.en_date(s["date_simulee"]):
        etat = "en_cours"
    else:
        etat = "ouvert"
    offres = []
    if etat != "en_cours":
        for o in simulation.offres(s["id"]):
            r = simulation.recevabilite(s, o)
            offres.append({"nom": o["soumissionnaire"], "arrivee": o["arrivee"], "lu": o["montant_lu"],
                           "corrige": o["montant_corrige"], "validite": o["validite_offre"], "caution": o["caution"],
                           "lot": o["lot"], "decision": o["decision"], "motif": o["motif_decision"],
                           "precisions": o["precisions"], "controle": r, "financier": []})
        fin = {f["offre"]["id"]: f for x in simulation.synthese(s) for f in x["offres"]} if offres else {}
        for o, brut in zip(offres, simulation.offres(s["id"])):
            o["financier"] = [c for c in fin.get(brut["id"], {}).get("financier", []) if c["gravite"]]
    att = db.ligne("SELECT * FROM sim_offres WHERE id=?", s["attributaire_id"]) if s["attributaire_id"] else None
    return {"id": "S%d" % s["id"], "source": "simulation", "reference": simulation.reference(s), "objet": s["objet"],
            "nature": s["nature"], "nature_lib": regles.NATURES.get(s["nature"], s["nature"]), "type": s["type_procedure"],
            "type_lib": TYPES[s["type_procedure"]], "estimation": s["estimation_ttc"],
            "publication": cal.en_date(s["date_publication"]), "limite": limite, "validite": s["validite_jours"],
            "caution": s["caution_provisoire"], "urgence": s["motif_urgence"], "etat": etat, "etat_lib": ETATS[etat][0],
            "ton": ETATS[etat][1],
            "cas": ("Simulation créée dans l'application", "Avis publié depuis la page Simulation TUNEPS (date simulée : %s). "
                    "Les étapes se pilotent dans l'application." % cal.fr(s["date_simulee"]), ""),
            "evenements": [(cal.en_date(e["date_simulee"]), e["texte"], e["article"])
                           for e in simulation.chronologie(s["id"])],
            "offres": offres, "nb_offres": len(offres) if etat != "en_cours" else None,
            "resultat": {"lot": 1, "nom": att["soumissionnaire"], "montant": att["montant_corrige"] or att["montant_lu"],
                         "date": cal.en_date(s["date_publication_resultat"])} if att else None,
            "lien_app": "/simulation/%d" % s["id"], "date_simulee": cal.en_date(s["date_simulee"])}


def avis(u=None):
    """Tous les avis du portail : demonstration puis simulations visibles par l'utilisateur."""
    res = [_demo(d) for d in DEMO]
    sql = "SELECT * FROM sim_procedures ORDER BY id DESC"
    sims = db.lignes(sql)
    if u and u.get("role") not in ("admin", "marches", "juridique", "dg"):
        sims = [s for s in sims if s["cree_par"] == u["login"]]
    res += [_simulation(s) for s in sims]
    return res


def un_avis(ident, u=None):
    ident = str(ident)
    if ident.startswith("D"):
        d = next((x for x in DEMO if x["code"] == ident), None)
        return _demo(d) if d else None
    if ident.startswith("S") and ident[1:].isdigit():
        return next((a for a in avis(u) if a["id"] == ident), None)
    return None


MODES = {"ao": ("Avis A.O", ("appel_offres",)), "consultation": ("Consultations", ("simplifiee", "consultation"))}


def filtrer(liste, q="", etat="", nature="", mode=""):
    """Filtre les avis ; mode = 'ao' (appels d'offres) ou 'consultation' (procedures simplifiees), comme sur TUNEPS."""
    q = (q or "").strip().lower()
    res = []
    for a in liste:
        if etat and not (a["etat"] == etat or (etat == "attribue" and a["etat"] == "attribue_partiel")):
            continue
        if nature and regles.categorie_art5(a["nature"]) != nature:
            continue
        if mode in MODES and a["type"] not in MODES[mode][1]:
            continue
        if q and q not in (a["objet"] + " " + a["reference"]).lower():
            continue
        res.append(a)
    res.sort(key=lambda a: a["publication"], reverse=True)
    return res


def statistiques(liste):
    """Compteurs du bloc Statistiques des marches (donnees de demonstration)."""
    fournisseurs = {o["nom"] for a in liste for o in a["offres"]}
    return {"ao": sum(1 for a in liste if a["type"] in MODES["ao"][1]),
            "consultation": sum(1 for a in liste if a["type"] in MODES["consultation"][1]),
            "ouverts": sum(1 for a in liste if a["etat"] == "en_cours"),
            "attribues": sum(1 for a in liste if a["etat"] in ("attribue", "attribue_partiel")),
            "acheteurs": 1, "fournisseurs": len(fournisseurs)}
