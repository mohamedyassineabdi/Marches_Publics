"""Alertes quotidiennes par courriel et dans l'application (T4.7).

Chaque jour ouvrable, chaque utilisateur actif recoit le recapitulatif des alertes qui le concernent : escalades
(Direction Generale, service des marches), echeances depassees, du jour et imminentes, avec la regle, la source et
la date de chaque alerte. Chaque envoi (ou echec) est conserve dans la table notifications, meme sans alerte.
Le serveur SMTP est un parametre ; son mot de passe est lu dans .env (SMTP_MOT_DE_PASSE), jamais affiche.
"""
import datetime
import email.message
import os
import re
import smtplib
import ssl

from . import calendrier as cal
from . import config, db, i18n, moteur

PARAMETRES = [
    ("smtp_hote", "", "Serveur SMTP de l'AFI (vide = alertes dans l'application seulement)"),
    ("smtp_port", "587", "Port SMTP"),
    ("smtp_securite", "starttls", "Securite SMTP : starttls, ssl ou aucune"),
    ("smtp_utilisateur", "", "Compte SMTP (le mot de passe est dans .env : SMTP_MOT_DE_PASSE)"),
    ("smtp_expediteur", "", "Adresse d'expedition des alertes"),
    ("url_application", "http://localhost:8000", "Adresse de l'application (liens dans les courriels)"),
    ("alertes_heure", "8", "Heure d'envoi du recapitulatif quotidien (0-23)"),
]

# Qui recoit quoi. Chaque role recoit les echeances de son metier (phase de la regle, ou regle nommee), a tous les
# niveaux : imminente, du jour, depassee, escalade. Le service des marches recoit tout ; la Direction Generale recoit
# les escalades et les depassements de toutes les echeances ; l'administrateur technique et la consultation seule
# ne recoivent rien.
TOUT, DEPASSEMENTS = "tout", "depassements"
PERIMETRES = {
    "marches": TOUT,
    "dg": DEPASSEMENTS,
    "commission": {"phases": {"Ouverture", "Evaluation", "Controle"}, "codes": {"RD_EXAMEN"}},
    "technique": {"phases": {"Execution"}, "codes": {"CONSTAT_TRAVAUX", "CONSTAT_FOURN"}},
    "financier": {"phases": {"Paiement", "Garanties"}, "codes": set()},
    "juridique": {"phases": {"Controle", "Attribution", "Cloture"}, "codes": set()},
}
ROLES_PHASES = PERIMETRES  # ancien nom


def semer():
    for cle, val, lib in PARAMETRES:
        db.executer("INSERT OR IGNORE INTO parametres(cle, valeur, libelle) VALUES (?,?,?)", cle, val, lib)


def regles_du_role(role, regles=None):
    """Regles dont le role recoit les alertes (None : toutes les regles)."""
    p = PERIMETRES.get(role)
    if p in (TOUT, DEPASSEMENTS):
        return None
    if not p:
        return []
    regles = regles if regles is not None else db.lignes("SELECT * FROM regles ORDER BY phase, code")
    return [r for r in regles if r["phase"] in p["phases"] or r["code"] in p["codes"]]


def perimetre(role):
    """Description lisible de ce que recoit le role."""
    p = PERIMETRES.get(role)
    if p == TOUT:
        return {"resume": "Toutes les échéances des procédures et des marchés.", "regles": [], "dedie": False}
    if p == DEPASSEMENTS:
        return {"resume": "Échéances dépassées et escalades, toutes procédures et tous marchés.", "regles": [],
                "dedie": True}
    if not p:
        return {"resume": "Votre rôle ne reçoit pas d'alertes d'échéance.", "regles": [], "dedie": False}
    regles = [r for r in regles_du_role(role) if r["actif"]]
    phases = sorted({r["phase"] for r in regles})
    return {"resume": "Échéances de votre service : %s." % ", ".join(
        {"Execution": "exécution", "Paiement": "paiement", "Garanties": "garanties", "Ouverture": "ouverture des offres",
         "Evaluation": "évaluation", "Controle": "commission de contrôle", "Attribution": "attribution",
         "Cloture": "clôture"}.get(x, x.lower()) for x in phases),
            "regles": regles, "dedie": True}


def alertes_pour(utilisateur, alertes):
    from . import acces
    alertes = acces.filtrer_alertes(utilisateur, alertes) if utilisateur.get("login") else alertes
    p = PERIMETRES.get(utilisateur["role"])
    if p == TOUT:
        return list(alertes)
    if p == DEPASSEMENTS:
        return [a for a in alertes if a["etat"] in ("escalade", "depassee")]
    if not p:
        return []
    codes = {r["code"] for r in regles_du_role(utilisateur["role"])}
    return [a for a in alertes if a["code"] in codes]


# ------------------------------------------------------------------ cloche de notification (dans l'application)
TONS = {"escalade": "danger", "depassee": "danger", "aujourd'hui": "attention", "imminente": "info"}


def cle(a):
    """Une notification par echeance et par niveau : elle revient si l'echeance change ou s'aggrave."""
    return "%s|%s|%s|%s|%s" % (a["code"], a["objet"], a["objet_id"], a["echeance"], a["etat"])


def quand(a):
    j = a.get("jours") or 0
    if a["etat"] in ("escalade", "depassee"):
        return "En retard de %d jour%s" % (j, "s" if j > 1 else "")
    if a["etat"] == "aujourd'hui":
        return "Aujourd'hui"
    return "Dans %d jour%s" % (j, "s" if j > 1 else "")


def mes_alertes(utilisateur):
    return alertes_pour(utilisateur, moteur.alertes())


def _alertes_de(echeances):
    res = [e for e in echeances if e["etat"] in moteur.ORDRE and e["actif"]]
    res.sort(key=lambda e: (moteur.ORDRE[e["etat"]], e["echeance"] or datetime.date.max))
    return res


# ------------------------------------------------------------------ anciennes notifications
# Reconstituees a partir des echeances calculees : chaque echeance a ete successivement proche (delai de rappel de la
# regle), du jour, depassee, en escalade (parametre escalade_jours), puis tenue a la date saisie. Seuls les niveaux
# atteints avant la date du fait, ou avant aujourd'hui, sont repris ; les echeances sans objet (procedure terminee),
# les simples jalons et les regles inactives sont ecartes.
GRAVITE = {"escalade": 0, "depassee": 1, "aujourd'hui": 2, "imminente": 3, "tenue en retard": 4, "respectee": 5}
TONS_HISTOIRE = dict(TONS, **{"respectee": "ok", "tenue en retard": "attention"})


def _texte_evenement(niveau, echeance, retard, escalade):
    if niveau == "imminente":
        return "Échéance proche, prévue le %s" % cal.fr(echeance)
    if niveau == "aujourd'hui":
        return "Échéance du jour"
    if niveau == "depassee":
        return "Échéance dépassée, prévue le %s" % cal.fr(echeance)
    if niveau == "escalade":
        return "Escalade : plus de %d jours de retard" % escalade
    if niveau == "tenue en retard":
        return "Tenue avec %d jour%s de retard" % (retard, "s" if retard > 1 else "")
    return "Échéance tenue"


def historique(utilisateur, echeances=None, jours=365):
    """Notifications que le role a recues depuis un an (plus recentes d'abord), y compris les niveaux en cours."""
    p = PERIMETRES.get(utilisateur["role"])
    if not p:
        return []
    echeances = moteur.toutes_echeances() if echeances is None else echeances
    if utilisateur.get("login"):
        from . import acces
        echeances = acces.filtrer_alertes(utilisateur, echeances)
    codes = None if p in (TOUT, DEPASSEMENTS) else {r["code"] for r in regles_du_role(utilisateur["role"])}
    rappels = {r["code"]: r["rappel_jours"] or 0 for r in db.lignes("SELECT code, rappel_jours FROM regles")}
    escalade = int(db.parametre("escalade_jours", 10))
    aujourdhui = cal.aujourdhui()
    debut = aujourdhui - datetime.timedelta(days=jours)
    un_jour = datetime.timedelta(days=1)
    res = []
    for e in echeances:
        ech, fait = e["echeance"], e["fait"]
        if not e["actif"] or not ech or e["etat"] in ("sans objet", "jalon passe", "incalculable"):
            continue
        if codes is not None and e["code"] not in codes:
            continue
        rappel = rappels.get(e["code"], 0)
        etapes = ([("imminente", ech - datetime.timedelta(days=rappel))] if rappel > 0 else []) + [
            ("aujourd'hui", ech), ("depassee", ech + un_jour), ("escalade", ech + datetime.timedelta(days=escalade + 1))]
        evenements = [(n, d) for n, d in etapes if d <= aujourdhui and not (fait and d >= fait)]
        if fait and fait <= aujourdhui:
            evenements.append(("respectee" if fait <= ech else "tenue en retard", fait))
        for niveau, d in evenements:
            if p == DEPASSEMENTS and niveau not in ("depassee", "escalade"):
                continue
            if d < debut:
                continue
            retard = (fait - ech).days if fait else 0
            res.append(dict(e, cle="%s|%s|%s|%s|%s" % (e["code"], e["objet"], e["objet_id"], ech, niveau),
                            niveau=niveau, date_notification=d, ton=TONS_HISTOIRE.get(niveau, "info"),
                            quand=_texte_evenement(niveau, ech, retard, escalade)))
    res.sort(key=lambda x: (x["date_notification"], -GRAVITE[x["niveau"]]), reverse=True)
    return res


def cloche(utilisateur, maximum=20, anciennes_max=25):
    echeances = moteur.toutes_echeances()
    sel = alertes_pour(utilisateur, _alertes_de(echeances))
    lues = {r["cle"] for r in db.lignes("SELECT cle FROM notifications_lues WHERE utilisateur=?", utilisateur["login"])}
    elements = [dict(a, cle=cle(a), lu=cle(a) in lues, ton=TONS.get(a["etat"], "info"), quand=quand(a)) for a in sel]
    elements += [dict(a, lu=a["cle"] in lues, ton=TONS.get(a["etat"], "info")) for a in alertes_commissions(utilisateur)]
    elements.sort(key=lambda e: e["lu"])  # non lues d'abord, ordre d'urgence conserve
    en_cours = {e["cle"] for e in elements}
    anciennes = [h for h in historique(utilisateur, echeances) if h["cle"] not in en_cours]
    return {"elements": elements[:maximum], "autres": max(len(elements) - maximum, 0), "total": len(elements),
            "non_lues": sum(1 for e in elements if not e["lu"]), "perimetre": perimetre(utilisateur["role"]),
            "anciennes": anciennes[:anciennes_max], "nb_anciennes": len(anciennes)}


def alertes_commissions(utilisateur):
    """Alertes de l'espace des commissions (membres lies a leur compte, service des marches, escalade DG)."""
    from . import suivi_commissions
    try:
        return suivi_commissions.alertes_taches(utilisateur)
    except Exception as e:  # une erreur de suivi ne doit pas empecher l'affichage des pages
        db.journaliser("systeme", "erreur alertes commissions", "", "", erreur=str(e)[:300])
        return []


def marquer_lues(utilisateur, cles):
    maintenant = db.maintenant()
    for c in cles:
        db.executer("INSERT OR IGNORE INTO notifications_lues(utilisateur, cle, lu_le) VALUES (?,?,?)",
                    utilisateur["login"], c, maintenant)
    limite = (cal.aujourdhui() - datetime.timedelta(days=180)).isoformat()
    db.executer("DELETE FROM notifications_lues WHERE utilisateur=? AND lu_le < ?", utilisateur["login"], limite)


def composer(utilisateur, alertes, commissions=None):
    url = db.parametre("url_application", "http://localhost:8000").rstrip("/")
    jour = cal.fr(cal.aujourdhui())
    n = len(alertes) + len(commissions or [])
    sujet = "[AFI marches] %d alerte(s) au %s" % (n, jour) if n else "[AFI marches] Aucune alerte au %s" % jour
    lignes = ["Bonjour %s," % utilisateur["nom"], "",
              "Récapitulatif des échéances de votre service au %s." % jour, ""]
    groupes = [("escalade", "ESCALADE (Direction Generale)"), ("depassee", "Echeances depassees"),
               ("aujourd'hui", "Echeances du jour"), ("imminente", "Echeances imminentes")]
    for etat, titre in groupes:
        sel = [a for a in alertes if a["etat"] == etat]
        if not sel:
            continue
        lignes += [titre, "-" * len(titre)]
        for a in sel:
            lignes.append("- %s : %s, echeance %s%s" % (a["titre"], a["libelle"], cal.fr(a["echeance"]),
                                                        (" (%s j)" % a["jours"]) if a["jours"] else ""))
            lignes.append("  Regle : %s ; depart : %s ; responsable : %s" % (
                " ".join(x for x in (i18n.epure(a["source"]), i18n.epure(a["article"])) if x), cal.fr(a["depart"]),
                a["responsable"]))
            lignes.append("  %s%s" % (url, a["lien"]))
        lignes.append("")
    if commissions:
        titre = "Commissions : livrables en retard, bloques ou proches de l'echeance"
        lignes += [titre, "-" * len(titre)]
        for a in commissions:
            lignes.append("- %s : %s (%s%s)" % (a["titre"], a["libelle"], a["quand"],
                                                (", echeance %s" % cal.fr(a["echeance"])) if a["echeance"] else ""))
            lignes.append("  %s%s" % (url, a["lien"]))
        lignes.append("")
    if not alertes and not commissions:
        lignes.append("Aucune echeance depassee, du jour ou imminente pour votre perimetre.")
    lignes += ["", "Message automatique : aucune decision n'est prise par l'application. Le detail de chaque calcul est "
               "consultable dans la page Alertes.", "%s/alertes" % url]
    return sujet, "\n".join(lignes)


def envoyer_courriel(adresse, sujet, texte):
    hote = db.parametre("smtp_hote", "")
    if not hote:
        raise RuntimeError("serveur SMTP non configure")
    msg = email.message.EmailMessage()
    msg["From"] = db.parametre("smtp_expediteur", "") or db.parametre("smtp_utilisateur", "")
    msg["To"] = adresse
    msg["Subject"] = sujet
    msg.set_content(texte)
    port = int(db.parametre("smtp_port", "587") or 587)
    securite = db.parametre("smtp_securite", "starttls")
    contexte = ssl.create_default_context()
    serveur = smtplib.SMTP_SSL(hote, port, context=contexte, timeout=30) if securite == "ssl" else smtplib.SMTP(hote, port, timeout=30)
    try:
        if securite == "starttls":
            serveur.starttls(context=contexte)
        compte = db.parametre("smtp_utilisateur", "")
        mdp = mot_de_passe_smtp()
        if compte and mdp:
            serveur.login(compte, mdp)
        serveur.send_message(msg)
    finally:
        try:
            serveur.quit()
        except Exception:
            pass


def mot_de_passe_smtp():
    return os.environ.get("SMTP_MOT_DE_PASSE") or config.reglages().get("SMTP_MOT_DE_PASSE", "")


def etat_smtp():
    """Ce qui manque pour envoyer (le mot de passe n'est jamais lu ici que pour savoir s'il existe)."""
    manque = [lib for cle, lib in (("smtp_hote", "serveur SMTP"), ("smtp_utilisateur", "compte SMTP"))
              if not db.parametre(cle, "")]
    if not mot_de_passe_smtp():
        manque.append("mot de passe SMTP_MOT_DE_PASSE dans le fichier .env")
    return {"pret": not manque, "manque": manque}


def explication_erreur(e):
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return ("Identifiant ou mot de passe refusé par le serveur. Pour Gmail, utilisez un mot de passe d'application "
                "(16 caractères, sans espaces), pas le mot de passe du compte.")
    if isinstance(e, (TimeoutError, OSError)) and not isinstance(e, smtplib.SMTPException):
        return "Serveur injoignable (adresse, port ou connexion Internet) : %s" % str(e)[:150]
    return str(e)[:300]


RE_ADRESSE = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[A-Za-z]{2,}$")


def envoyer_essai(utilisateur, adresse):
    """Envoie a une seule adresse le recapitulatif de l'utilisateur, marque comme essai. Renvoie (ok, message)."""
    adresse = (adresse or "").strip()
    if not RE_ADRESSE.match(adresse):
        return False, "Adresse électronique invalide."
    etat = etat_smtp()
    if not etat["pret"]:
        return False, "Envoi impossible : il manque " + ", ".join(etat["manque"]) + "."
    sujet, texte = composer(utilisateur, mes_alertes(utilisateur))
    sujet = "[ESSAI] " + sujet
    texte = "Courriel d'essai envoyé depuis l'application (réglages du serveur d'envoi).\n\n" + texte
    try:
        envoyer_courriel(adresse, sujet, texte)
        statut, erreur, ok = "envoye", "", True
    except Exception as e:
        statut, erreur, ok = "echec", explication_erreur(e), False
    db.executer("INSERT INTO notifications(date, destinataire, adresse, canal, sujet, contenu, nb_alertes, statut, erreur) "
                "VALUES (?,?,?,?,?,?,?,?,?)", db.maintenant(), utilisateur["login"], adresse, "courriel", sujet, texte,
                0, statut, erreur)
    db.journaliser(utilisateur["login"], "courriel d'essai", "notifications", "", adresse=adresse, statut=statut)
    return ok, ("Courriel d'essai envoyé à %s. Vérifiez la boîte de réception (et les indésirables)." % adresse
                if ok else "Échec de l'envoi : " + erreur)


def envoyer_recapitulatifs(declenche_par="automatique"):
    """Envoie le recapitulatif a chaque utilisateur actif ; renvoie le bilan."""
    alertes = moteur.alertes()
    bilan = {"utilisateurs": 0, "courriels": 0, "echecs": 0, "application": 0}
    for u in db.lignes("SELECT * FROM utilisateurs WHERE actif=1"):
        sel = alertes_pour(u, alertes)
        com = alertes_commissions(u)
        if u["role"] in ("admin", "lecteur") and not sel and not com:
            continue
        bilan["utilisateurs"] += 1
        sujet, texte = composer(u, sel, com)
        canal, statut, erreur = "application", "disponible", ""
        if u.get("email") and u.get("recevoir_alertes", 1) and db.parametre("smtp_hote", ""):
            canal = "courriel"
            try:
                envoyer_courriel(u["email"], sujet, texte)
                statut = "envoye"
                bilan["courriels"] += 1
            except Exception as e:
                statut, erreur = "echec", explication_erreur(e)
                bilan["echecs"] += 1
        else:
            bilan["application"] += 1
        db.executer("INSERT INTO notifications(date, destinataire, adresse, canal, sujet, contenu, nb_alertes, statut, erreur) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", db.maintenant(), u["login"], u.get("email") or "", canal, sujet, texte,
                    len(sel) + len(com), statut, erreur)
    db.executer("INSERT OR REPLACE INTO parametres(cle, valeur, libelle) VALUES ('alertes_dernier_envoi', ?, '')",
                cal.aujourdhui().isoformat())
    db.journaliser(declenche_par, "recapitulatif des alertes", "notifications", "", donnees=bilan)
    return bilan


def a_faire_aujourdhui():
    jour = cal.aujourdhui()
    if not cal.ouvrable(jour):
        return False
    if db.parametre("alertes_dernier_envoi", "") == jour.isoformat():
        return False
    return datetime.datetime.now().hour >= int(db.parametre("alertes_heure", "8") or 8)
