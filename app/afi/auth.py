"""Comptes, mots de passe (PBKDF2) et habilitations par role."""
import hashlib
import hmac
import secrets

from . import db

ROLES = {
    "admin": "Administrateur technique",
    "juridique": "Administrateur juridique",
    "marches": "Service des marches",
    "commission": "Membre ou secretariat de commission",
    "technique": "Direction technique",
    "financier": "Direction financiere",
    "dg": "Direction Generale",
    "lecteur": "Consultation seule",
}

# Droits : action -> roles autorises. L'administrateur technique n'a pas les droits juridiques.
DROITS = {
    "voir": set(ROLES),
    "voir_confidentiel": {"marches", "commission", "dg", "juridique"},
    "saisir_passation": {"marches", "commission"},
    "saisir_execution": {"marches", "technique", "financier"},
    "saisir_finance": {"financier", "marches"},
    "valider_regles": {"juridique"},
    "gerer_referentiel": {"juridique", "marches"},
    "importer": {"marches", "admin"},
    "gerer_utilisateurs": {"admin"},
    "assistant": set(ROLES),
    "voir_journal": {"admin", "juridique", "dg"},
    # Passation : le decret 2014-1039 confie la preparation, la publication, la signature et la notification a
    # l'acheteur public (art. 28, 53, 74, 87) ; les commissions ouvrent, evaluent et proposent sans decider (art. 58, 63).
    # A l'AFI, l'acheteur public est represente par la Direction Generale ; le service des marches prepare et publie pour
    # son compte. Delegations de signature a confirmer par l'AFI (point CONF-06).
    "lancer_procedure": {"marches"},
    "publier_avis": {"marches", "dg"},
    "signer_marche": {"dg"},
}

# Fondement de chaque droit (affiche dans la matrice des droits).
FONDEMENTS = {
    "lancer_procedure": "Art. 8, 11 et 28 : l'acheteur public prépare le plan, le besoin et le dossier d'appel à la "
                        "concurrence ; à l'AFI, le service des marchés pour son compte. Les commissions n'engagent pas la procédure.",
    "publier_avis": "Art. 53 : l'avis est publié pour l'acheteur public (Direction Générale), par le service des marchés "
                    "habilité sur TUNEPS.",
    "signer_marche": "Art. 73, 74 et 87 : l'acheteur public affiche le résultat, signe et notifie le marché et signe les "
                     "avenants ; délégation de signature éventuelle à confirmer (CONF-06).",
    "saisir_passation": "Art. 51, 58 à 67 : séances, ouverture, évaluation et propositions des commissions, secrétariat "
                        "assuré par le service des marchés.",
}


def hacher(mdp, sel=None):
    sel = sel or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", mdp.encode(), bytes.fromhex(sel), 200_000).hex()
    return "pbkdf2$%s$%s" % (sel, h)


def verifier(mdp, stocke):
    try:
        _, sel, h = stocke.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hacher(mdp, sel).split("$")[2], h)


def creer_utilisateur(login, nom, role, mdp, direction="", langue="fr"):
    if role not in ROLES:
        raise ValueError("role inconnu")
    return db.executer("INSERT INTO utilisateurs(login, nom, role, direction, mot_de_passe, langue) VALUES (?,?,?,?,?,?)",
                       login, nom, role, direction, hacher(mdp), langue)


def authentifier(login, mdp):
    u = db.ligne("SELECT * FROM utilisateurs WHERE login=? AND actif=1", login)
    return u if u and verifier(mdp, u["mot_de_passe"]) else None


def peut(utilisateur, action):
    return bool(utilisateur) and utilisateur["role"] in DROITS.get(action, set())
