"""Espace des commissions : missions, livrables, echeances, avancement declare et alertes par commission.

Chaque procedure peut etre rattachee, mission par mission, a la commission qui en est chargee (ouverture, evaluation,
controle, approbation). Pour chaque mission, l'application connait le livrable attendu (PV, rapport, avis, decision),
l'echeance et son fondement, l'etat (en attente, a faire, en cours, bloquee, en retard, remis) et l'historique de
l'avancement declare par la commission. Le depot du livrable enregistre la date dans la fiche de la procedure : les
echeances et les alertes sont alors recalculees comme pour toute autre saisie.

Rien n'est decide par l'application : elle suit les delais et les formes, jamais le contenu des offres ou du rapport.
"""
import datetime

from . import calendrier as cal
from . import db, regles

MISSIONS = {
    "ouverture": {"libelle": "Ouverture des offres", "livrable": "Procès-verbal d'ouverture des offres",
                  "type_piece": "pv_ouverture", "champ": "date_ouverture", "types": ("ouverture", "achats_simplifiee"),
                  "article": "Art. 58 à 61", "ordre": 1},
    "evaluation": {"libelle": "Évaluation des offres", "livrable": "Rapport d'évaluation des offres",
                   "type_piece": "rapport_evaluation", "champ": "date_rapport_evaluation",
                   "types": ("evaluation", "achats_simplifiee"), "article": "Art. 63 à 67", "ordre": 2},
    "controle": {"libelle": "Avis sur le rapport d'évaluation", "livrable": "Avis de la commission de contrôle",
                 "type_piece": "avis_commission", "champ": "date_avis_commission",
                 "types": ("controle_interne", "controle_superieure"), "article": "Art. 72 et 165", "ordre": 3},
    "conseil": {"libelle": "Approbation", "livrable": "Décision du conseil d'administration", "type_piece": "decision_ca",
                "champ": "date_ca", "types": ("conseil",), "article": "Art. 163", "ordre": 4},
}
AVIS = {"controle": ("avis_commission", ["favorable", "favorable avec réserves", "défavorable"]),
        "conseil": ("avis_ca", ["approbation", "approbation avec réserves", "refus", "passer outre (art. 163)"])}
ETATS = {"en_attente": ("En attente de l'étape précédente", "info"), "a_faire": ("À faire", "info"),
         "en_cours": ("En cours", "info"), "bloque": ("Bloquée", "attention"), "en_retard": ("En retard", "danger"),
         "remis": ("Livrable remis", "ok"), "remis_en_retard": ("Livrable remis en retard", "attention")}
JOURS_IMMINENT = 3
ROLES_TOUT = ("admin", "marches", "juridique", "dg")


class Refus(ValueError):
    """Saisie contraire a une regle : rien n'est enregistre."""


def missions_pour(p):
    t = p.get("type_procedure") or "appel_offres"
    if t == "consultation":
        return []
    return ["ouverture", "evaluation", "controle", "conseil"]


def proposer(p):
    """Commission proposee pour chaque mission, d'apres le type de procedure et les organes competents (art. 164)."""
    coms = db.lignes("SELECT * FROM commissions ORDER BY id")
    simplifiee = p.get("type_procedure") == "simplifiee"
    organes = " ".join(o["organe"].lower() for o in regles.organes(p.get("type_procedure") or "appel_offres",
                                                                   p.get("nature") or "travaux", p.get("estimation_ttc")))
    res = {}
    for m in missions_pour(p):
        if m in ("ouverture", "evaluation"):
            voulu = ["achats_simplifiee"] if simplifiee else [m]
        elif m == "controle":
            voulu = ["controle_superieure"] if "supérieure" in organes else ["controle_interne"]
        else:
            voulu = ["conseil"]
        c = next((c for c in coms if c["type"] in voulu), None)
        if c:
            res[m] = c["id"]
    return res


def affecter(pid, mission, cid, utilisateur):
    p = db.ligne("SELECT * FROM procedures WHERE id=?", int(pid))
    c = db.ligne("SELECT * FROM commissions WHERE id=?", int(cid))
    if not p or not c or mission not in MISSIONS:
        raise Refus("Procédure, commission ou mission inconnue.")
    if c["type"] not in MISSIONS[mission]["types"]:
        raise Refus("La %s ne peut pas être chargée de la mission « %s »." % (c["nom"], MISSIONS[mission]["libelle"]))
    t = db.ligne("SELECT * FROM commission_taches WHERE procedure_id=? AND mission=?", p["id"], mission)
    if t:
        db.modifier("commission_taches", t["id"], {"commission_id": c["id"]}, utilisateur)
        return t["id"]
    return db.inserer("commission_taches", {"procedure_id": p["id"], "commission_id": c["id"], "mission": mission,
                                            "statut": "a_faire", "cree_par": utilisateur, "cree_le": db.maintenant()},
                      utilisateur)


def affecter_proposition(pid, utilisateur):
    p = db.ligne("SELECT * FROM procedures WHERE id=?", int(pid))
    n = 0
    for m, cid in proposer(p).items():
        if not db.ligne("SELECT id FROM commission_taches WHERE procedure_id=? AND mission=?", p["id"], m):
            affecter(p["id"], m, cid, utilisateur)
            n += 1
    return n


def _regle(code):
    return db.ligne("SELECT * FROM regles WHERE code=?", code)


def echeance(mission, p, lots=None):
    """(date ou None, fondement). Les delais internes non valides ne sont pas presentes comme obligatoires."""
    if mission == "ouverture":
        d = p.get("date_limite_offres") or p.get("date_ouverture")
        return cal.en_date(d), "Séance le jour de la date limite de réception des offres (art. 58) ; PV d'ouverture (art. 61)."
    if mission == "evaluation":
        r = _regle("EVAL_RAPPORT")
        depart = p.get("date_envoi_evaluation")
        if r and r["actif"] and depart and r["duree"]:
            d, _ = cal.decaler(depart, int(r["duree"]), r["unite"])
            return d, "Délai interne de l'AFI : %s jours %s après l'envoi pour évaluation (%s)." % (
                r["duree"], r["unite"], r["source"] or "note de la DG")
        return None, ("Aucun délai fixé par le décret. Le délai interne de l'AFI reste inactif tant que la note de la DG "
                      "n'est pas validée : la fin prévue déclarée par la commission sert d'objectif.")
    if mission == "controle":
        if lots is None:
            lots = db.lignes("SELECT date_soumission_commission FROM lots WHERE procedure_id=?", p["id"])
        depart = p.get("date_dossier_complet") or p.get("date_soumission_commission") or next(
            (l["date_soumission_commission"] for l in lots if l.get("date_soumission_commission")), None)
        r = _regle("AVIS_CONTROLE") or {"duree": 20, "unite": "calendaires"}
        if depart:
            d, _ = cal.decaler(depart, int(r["duree"] or 20), r["unite"] or "calendaires")
            return d, "Art. 72 : avis dans les %s jours à compter du dossier complet (%s)." % (r["duree"] or 20, cal.fr(depart))
        return None, "Art. 72 : 20 jours à compter du dossier complet ; date de transmission du dossier non saisie."
    return None, "Aucun délai fixé par le décret pour l'approbation (art. 163)."


def prerequis(mission, p):
    """(atteint, explication)."""
    if mission == "ouverture":
        ok = bool(p.get("date_limite_offres") or p.get("date_ouverture"))
        return ok, "" if ok else "Date limite de réception des offres non saisie."
    if mission == "evaluation":
        d = cal.en_date(p.get("date_ouverture"))
        ok = bool(d and d <= cal.aujourdhui())
        return ok, "" if ok else "Les offres ne sont pas encore ouvertes."
    if mission == "controle":
        ok = bool(p.get("date_rapport_evaluation"))
        return ok, "" if ok else "Rapport d'évaluation non encore remis."
    ok = bool(p.get("date_avis_commission") or p.get("avis_commission"))
    return ok, "" if ok else "Avis de la commission de contrôle non encore rendu."


def etat(t, p, aujourdhui=None):
    """Etat calcule d'une tache : code, libelle, ton, echeance, objectif, jours, fondement, explication."""
    jour = aujourdhui or cal.aujourdhui()
    m = MISSIONS[t["mission"]]
    ech, fondement = echeance(t["mission"], p)
    fait = cal.en_date(t.get("date_livrable")) or cal.en_date(p.get(m["champ"]))
    if fait and fait > jour and not t.get("date_livrable"):
        fait = None  # date prevue (ex. ouverture a venir), pas un livrable remis
    objectif = ech or cal.en_date(t.get("fin_prevue"))
    res = {"echeance": ech, "objectif": objectif, "fondement": fondement, "fait": fait, "jours": None, "explication": ""}
    if fait:
        code = "remis_en_retard" if objectif and fait > objectif else "remis"
        if code == "remis_en_retard":
            res["jours"] = (fait - objectif).days
    else:
        ok, expl = prerequis(t["mission"], p)
        if not ok:
            code, res["explication"] = "en_attente", expl
        elif objectif and objectif < jour:
            code, res["jours"] = "en_retard", (jour - objectif).days
        elif t.get("statut") == "bloque":
            code = "bloque"
        elif t.get("statut") == "en_cours":
            code = "en_cours"
        else:
            code = "a_faire"
        if code in ("a_faire", "en_cours", "bloque") and objectif:
            res["jours"] = (objectif - jour).days
    res.update(code=code, libelle=ETATS[code][0], ton=ETATS[code][1],
               imminent=code in ("a_faire", "en_cours", "bloque") and objectif is not None and 0 <= (objectif - jour).days <= JOURS_IMMINENT)
    return res


def _enrichir(t, procs, coms):
    p = procs[t["procedure_id"]]
    c = coms.get(t["commission_id"], {})
    return dict(t, procedure=p, commission=c, mission_info=MISSIONS[t["mission"]], etat=etat(t, p),
                titre="%s %s" % (p.get("reference") or "AO sans référence", (p.get("objet") or "")[:70]))


def taches(commission_ids=None, procedure_id=None, vis=None):
    """Taches enrichies, filtrees par commission, procedure et perimetre (acces.visibles)."""
    sql, args = "SELECT * FROM commission_taches WHERE 1=1", []
    if commission_ids is not None:
        if not commission_ids:
            return []
        sql += " AND commission_id IN (%s)" % ",".join("?" * len(commission_ids))
        args += list(commission_ids)
    if procedure_id:
        sql += " AND procedure_id=?"
        args.append(int(procedure_id))
    rs = db.lignes(sql, *args)
    if vis is not None:
        rs = [t for t in rs if t["procedure_id"] in vis.get("procedure", set())]
    if not rs:
        return []
    ids = sorted({t["procedure_id"] for t in rs})
    procs = {p["id"]: p for p in db.lignes("SELECT * FROM procedures WHERE id IN (%s)" % ",".join("?" * len(ids)), *ids)}
    coms = {c["id"]: c for c in db.lignes("SELECT * FROM commissions")}
    res = [_enrichir(t, procs, coms) for t in rs if t["procedure_id"] in procs]
    ordre = {"en_retard": 0, "bloque": 1, "en_cours": 2, "a_faire": 3, "en_attente": 4, "remis_en_retard": 5, "remis": 6}
    res.sort(key=lambda t: (ordre[t["etat"]["code"]], t["etat"]["objectif"] or datetime.date.max, t["mission_info"]["ordre"]))
    return res


def tache(tid):
    t = db.ligne("SELECT * FROM commission_taches WHERE id=?", int(tid))
    if not t:
        raise Refus("Tâche introuvable.")
    return next(x for x in taches(procedure_id=t["procedure_id"]) if x["id"] == t["id"])


def commissions_du_membre(login):
    return [r["commission_id"] for r in db.lignes("SELECT DISTINCT commission_id FROM membres_commission WHERE login=? AND actif=1",
                                                  login)] if login else []


def peut_agir(u, t):
    from . import auth
    return auth.peut(u, "saisir_passation") or t["commission_id"] in commissions_du_membre(u["login"])


def historique(tid):
    return db.lignes("SELECT * FROM commission_avancements WHERE tache_id=? ORDER BY id DESC", int(tid))


def declarer(tid, utilisateur, statut, avancement_pct=None, blocage="", fin_prevue=None, commentaire=""):
    """Avancement declare par la commission (etat, pourcentage, blocage, fin prevue), historise."""
    t = db.ligne("SELECT * FROM commission_taches WHERE id=?", int(tid))
    if not t:
        raise Refus("Tâche introuvable.")
    if t["depose_le"]:
        raise Refus("Livrable déjà remis : l'avancement n'est plus modifiable.")
    if statut not in ("a_faire", "en_cours", "bloque"):
        raise Refus("État inconnu.")
    blocage = (blocage or "").strip()
    if statut == "bloque" and not blocage:
        raise Refus("Décrivez le blocage (pièce attendue, membre absent, question en suspens…).")
    try:
        pct = int(avancement_pct) if avancement_pct not in (None, "") else (t["avancement_pct"] or 0)
    except ValueError:
        raise Refus("Avancement : un nombre entre 0 et 100.")
    if not 0 <= pct <= 100:
        raise Refus("Avancement : un nombre entre 0 et 100.")
    fin = cal.en_date(fin_prevue) if fin_prevue else None
    if fin_prevue and not fin:
        raise Refus("Date de fin prévue invalide.")
    d = {"statut": statut, "avancement_pct": pct, "blocage": blocage if statut == "bloque" else "",
         "fin_prevue": fin.isoformat() if fin else t["fin_prevue"]}
    db.modifier("commission_taches", t["id"], d, utilisateur)
    db.executer("INSERT INTO commission_avancements(tache_id, date, utilisateur, statut, avancement_pct, blocage, fin_prevue, "
                "commentaire) VALUES (?,?,?,?,?,?,?,?)", t["id"], db.maintenant(), utilisateur, statut, pct, d["blocage"],
                d["fin_prevue"], (commentaire or "").strip())


def deposer(tid, utilisateur, nom, contenu, date_livrable, avis="", confidentiel=False):
    """Depot du livrable : piece chiffree, date reportee dans la fiche de la procedure (echeances recalculees)."""
    from . import pieces
    t = db.ligne("SELECT * FROM commission_taches WHERE id=?", int(tid))
    if not t:
        raise Refus("Tâche introuvable.")
    p = db.ligne("SELECT * FROM procedures WHERE id=?", t["procedure_id"])
    m = MISSIONS[t["mission"]]
    ok, expl = prerequis(t["mission"], p)
    if not ok and t["mission"] != "ouverture":
        raise Refus("Étape précédente non terminée : %s" % expl)
    d = cal.en_date(date_livrable)
    if not d or d > cal.aujourdhui():
        raise Refus("Date du livrable invalide : elle ne peut pas être postérieure à aujourd'hui.")
    limite = cal.en_date(p.get("date_limite_offres"))
    if t["mission"] == "ouverture" and limite and d < limite:
        raise Refus("Le PV d'ouverture ne peut pas précéder la date limite de réception des offres (%s, art. 58)." % cal.fr(limite))
    if t["mission"] in AVIS and avis not in AVIS[t["mission"]][1]:
        raise Refus("Indiquez le sens de l'avis ou de la décision.")
    if not contenu:
        raise Refus("Joignez le document signé.")
    try:
        pid = pieces.deposer("procedure", p["id"], nom, contenu, m["type_piece"], confidentiel, utilisateur,
                             notes="%s (espace des commissions)" % m["livrable"])
    except ValueError as e:
        raise Refus(str(e))
    maj = {m["champ"]: d.isoformat()}
    if t["mission"] in AVIS:
        maj[AVIS[t["mission"]][0]] = avis
    db.modifier("procedures", p["id"], maj, utilisateur)
    db.modifier("commission_taches", t["id"], {"statut": "remis", "avancement_pct": 100, "blocage": "", "piece_id": pid,
                                               "date_livrable": d.isoformat(), "depose_par": utilisateur,
                                               "depose_le": db.maintenant()}, utilisateur)
    db.executer("INSERT INTO commission_avancements(tache_id, date, utilisateur, statut, avancement_pct, commentaire) "
                "VALUES (?,?,?,?,?,?)", t["id"], db.maintenant(), utilisateur, "remis", 100,
                "%s remis (daté du %s)%s." % (m["livrable"], cal.fr(d), (" : " + avis) if avis else ""))
    return pid


# ------------------------------------------------------------------ indicateurs et alertes
def indicateurs(liste):
    """Indicateurs d'une liste de taches (une commission, ou toutes)."""
    remis = [t for t in liste if t["etat"]["code"] in ("remis", "remis_en_retard")]
    avec_objectif = [t for t in remis if t["etat"]["objectif"]]
    a_temps = [t for t in avec_objectif if t["etat"]["code"] == "remis"]
    retards = [t["etat"]["jours"] for t in liste if t["etat"]["code"] == "en_retard"]
    return {"total": len(liste), "en_cours": sum(1 for t in liste if t["etat"]["code"] in ("a_faire", "en_cours")),
            "en_attente": sum(1 for t in liste if t["etat"]["code"] == "en_attente"),
            "bloquees": sum(1 for t in liste if t["etat"]["code"] == "bloque"), "en_retard": len(retards),
            "retard_max_jours": max(retards) if retards else 0, "remis": len(remis),
            "taux_a_temps": round(100 * len(a_temps) / len(avec_objectif)) if avec_objectif else None,
            "methode": "Taux à temps : livrables remis au plus tard à l'échéance (ou à la fin prévue déclarée), parmi les "
                       "livrables remis qui avaient une échéance."}


def par_commission(liste):
    res = {}
    for t in liste:
        res.setdefault(t["commission_id"], []).append(t)
    coms = {c["id"]: c for c in db.lignes("SELECT * FROM commissions ORDER BY id")}
    return [{"commission": coms[cid], "taches": ts, "indicateurs": indicateurs(ts)} for cid, ts in res.items() if cid in coms]


def alertes_taches(u):
    """Alertes de commission pour un utilisateur : ses commissions (membre lie a son compte) ; tous les retards et
    blocages pour le service des marches ; escalade a la Direction Generale au-dela de escalade_jours de retard."""
    from . import acces
    escalade = int(db.parametre("escalade_jours", 10) or 10)
    vis = acces.visibles(u)
    mes = set(commissions_du_membre(u.get("login")))
    res = []
    for t in taches(vis=vis):
        e = t["etat"]
        membre = t["commission_id"] in mes
        pertinent = (membre and (e["code"] in ("en_retard", "bloque") or e["imminent"])) or \
            (u.get("role") == "marches" and e["code"] in ("en_retard", "bloque")) or \
            (u.get("role") == "dg" and e["code"] == "en_retard" and (e["jours"] or 0) >= escalade)
        if not pertinent:
            continue
        if e["code"] == "en_retard":
            etat_ = "escalade" if (e["jours"] or 0) >= escalade else "depassee"
            quand = "En retard de %d jour%s" % (e["jours"], "s" if e["jours"] > 1 else "")
        elif e["code"] == "bloque":
            etat_, quand = "imminente", "Bloquée : %s" % (t["blocage"] or "motif non précisé")[:60]
        else:
            etat_ = "aujourd'hui" if e["jours"] == 0 else "imminente"
            quand = "Aujourd'hui" if e["jours"] == 0 else "Dans %d jour%s" % (e["jours"], "s" if e["jours"] > 1 else "")
        res.append({"code": "COMM_" + t["mission"], "objet": "commission_tache", "objet_id": t["id"],
                    "titre": t["titre"], "libelle": "%s : %s" % (t["commission"].get("nom", "Commission"), t["mission_info"]["livrable"]),
                    "echeance": e["objectif"], "etat": etat_, "jours": e["jours"], "quand": quand,
                    "lien": "/commissions/taches/%d" % t["id"], "source": t["mission_info"]["article"], "article": "",
                    "depart": None, "responsable": t["commission"].get("nom", ""),
                    "cle": "COMM|%d|%s|%s" % (t["id"], e["objectif"] or "", e["code"])})
    return res


def resume(u, commission_id=None, procedure_id=None):
    """Vue de l'assistant (lecture seule) : etats, echeances, retards, blocages ; jamais le contenu des livrables."""
    from . import acces
    vis = acces.visibles(u) if u else None
    liste = taches([int(commission_id)] if commission_id else None, procedure_id, vis=vis)
    return {"methode": "États calculés par l'application à partir des dates saisies et des échéances réglementaires ; "
                       "l'avancement en pourcentage et les blocages sont déclarés par les commissions.",
            "commissions": [{"commission": x["commission"]["nom"], "indicateurs": x["indicateurs"]} for x in par_commission(liste)],
            "taches": [{"procedure": t["titre"], "procedure_id": t["procedure_id"], "commission": t["commission"].get("nom"),
                        "mission": t["mission_info"]["libelle"], "livrable": t["mission_info"]["livrable"],
                        "etat": t["etat"]["libelle"], "echeance": cal.fr(t["etat"]["echeance"]) or None,
                        "fin_prevue_declaree": cal.fr(t["fin_prevue"]) or None, "fondement": t["etat"]["fondement"],
                        "jours": t["etat"]["jours"], "avancement_declare_pct": t["avancement_pct"],
                        "blocage": t["blocage"] or None, "livrable_remis_le": cal.fr(t["etat"]["fait"]) or None,
                        "attente": t["etat"]["explication"] or None, "lien": "/commissions/taches/%d" % t["id"]}
                       for t in liste][:40] or "aucune mission de commission enregistree (page Commissions chargees d'une procedure)"}
