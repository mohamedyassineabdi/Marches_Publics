"""Application web (FastAPI, pages generees cote serveur, arabe de droite a gauche et francais)."""
import csv
import datetime
import io
import json
import re
import secrets
import pathlib
import shutil
import threading
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from . import acces, assistant, auth, traduction, calendrier as cal, config, db, documents, i18n, import_excel, installation
from . import coherence, controles, execution, extensions, extensions2, extensions3, extensions4, moteur, notifications, pilotage, referentiel, regles, veille

TPL = Jinja2Templates(directory=str(config.PAQUET / "templates"))


def rendu_markdown(texte):
    """Rendu minimal et sur (texte echappe d'abord) : titres, gras, listes, references [Sx]."""
    import html as h
    import re
    from markupsafe import Markup
    lignes, sortie, liste = h.escape(texte or "").split("\n"), [], False
    tableau = []

    def vider_tableau():
        if not tableau:
            return
        cellules = [[c.strip() for c in t.strip().strip("|").split("|")] for t in tableau]
        corps = [c for c in cellules if not all(re.fullmatch(r":?-{2,}:?", x or "-") for x in c)]
        html = ["<div class='table-boite'><table class='md'>"]
        for i, c in enumerate(corps):
            balise = "th" if i == 0 and len(corps) > 1 else "td"
            html.append("<tr>%s</tr>" % "".join("<%s>%s</%s>" % (balise, x, balise) for x in c))
        html.append("</table></div>")
        sortie.append("".join(html))
        tableau.clear()

    for l in lignes:
        l2 = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", l)
        l2 = re.sub(r"\[S(\d+)\]", r"<sup><b>[S\1]</b></sup>", l2)
        if l2.strip().startswith("|") and l2.strip().count("|") >= 2:
            if liste:
                sortie.append("</%s>" % liste)
                liste = False
            tableau.append(l2)
            continue
        vider_tableau()
        m = re.match(r"\s*([-*•]|\d+[.)])\s+(.*)", l2)
        if m:
            genre = "ol" if m.group(1)[0].isdigit() else "ul"
            if liste != genre:
                if liste:
                    sortie.append("</%s>" % liste)
                sortie.append("<%s>" % genre)
                liste = genre
            sortie.append("<li>%s</li>" % m.group(2))
            continue
        if liste:
            sortie.append("</%s>" % liste)
            liste = False
        if re.match(r"#{1,4}\s", l2):
            sortie.append("<h3>%s</h3>" % l2.lstrip("# "))
        elif l2.startswith("&gt; "):
            sortie.append("<div class='avert'>%s</div>" % l2[5:])
        elif l2.strip():
            sortie.append("<p>%s</p>" % l2)
    vider_tableau()
    if liste:
        sortie.append("</%s>" % liste)
    return Markup("\n".join(sortie))


TPL.env.filters["md"] = rendu_markdown
TPL.env.globals["libelle"] = traduction.valeur
TPL.env.globals["phrase"] = traduction.phrase
TPL.env.globals["epure"] = i18n.epure
TPL.env.globals["MODELES_MARCHE"] = documents.MODELES_MARCHE

# Interface arabe : memes gabarits, textes fixes traduits au chargement (traduction.py) ; globaux et filtres partages.
TPL_AR = Jinja2Templates(directory=str(config.PAQUET / "templates"))
TPL_AR.env.loader = traduction.ChargeurArabe(str(config.PAQUET / "templates"))
TPL_AR.env.globals = TPL.env.globals
TPL_AR.env.filters = TPL.env.filters


def gabarits(langue):
    return TPL_AR if langue == "ar" else TPL

# --------------------------------------------------------------- formulaires (champ, libelle, type, options)

NATURES = list(regles.NATURES.items())
TYPES_PROC = [("appel_offres", "Appel d'offres (procedure normale)"), ("simplifiee", "Procedure simplifiee (art. 50-51)"),
              ("consultation", "Consultation (sous le seuil, art. 5)"), ("negociation", "Negociation directe"),
              ("concours", "Concours")]
F_PROCEDURE = [
    ("reference", "Reference", "text"), ("objet", "Objet", "textarea"), ("nature", "Nature", "select", NATURES),
    ("type_procedure", "Type de procedure", "select", TYPES_PROC), ("forme", "Forme (cadre, a commandes...)", "text"),
    ("estimation_ttc", "Estimation TTC (DT)", "number"), ("delai_execution_jours", "Delai d'execution (jours)", "number"),
    ("validite_offres_jours", "Validite des offres (jours)", "number"),
    ("validite_confirmee", "Duree de validite reprise du cahier des charges", "check"),
    ("cautionnement_provisoire", "Cautionnement provisoire (DT)", "number"),
    ("urgence", "Urgence dument justifiee (delai de publicite de 15 jours, art. 53)", "check"),
    ("date_cahier", "Cahier des charges pret le", "date"), ("date_insertion_tuneps", "Insertion TUNEPS", "date"),
    ("date_publication_presse", "Publication par voie de presse", "date"),
    ("date_limite_offres", "Date limite de reception", "datetime"), ("date_ouverture", "Ouverture des offres", "datetime"),
    ("date_envoi_evaluation", "Envoi pour evaluation", "date"), ("date_rapport_evaluation", "Rapport d'evaluation recu", "date"),
    ("commission_controle", "Commission de controle saisie", "text"), ("num_commission", "N de seance de la commission", "text"),
    ("date_soumission_commission", "Soumission a la commission", "date"),
    ("date_dossier_complet", "Dossier complet constate le", "date"), ("date_avis_commission", "Date de l'avis", "date"),
    ("avis_commission", "Avis de la commission", "text"), ("num_ca", "N du conseil d'administration", "text"),
    ("date_ca", "Date du CA", "date"), ("avis_ca", "Decision du CA", "text"),
    ("date_publication_resultats", "Publication des resultats (art. 73)", "date"),
    ("statut", "Statut force", "select", [("", "(calcule)"), ("annule", "Annulee")]),
    ("direction", "Direction gestionnaire", "text"),
    ("notes", "Notes", "textarea"),
]
F_LOT = [("numero", "N du lot", "number"), ("intitule", "Intitule", "text"), ("titulaire", "Titulaire", "text"),
         ("montant_ttc", "Montant TTC", "number"), ("infructueux", "Infructueux", "check"),
         ("date_soumission_commission", "Soumission commission", "date"), ("avis_commission", "Avis commission", "text"),
         ("date_signature", "Signature", "date"), ("date_enregistrement", "Enregistrement", "date"),
         ("date_notification", "Notification", "date")]
F_EVT = [("type", "Evenement", "select", [(x, x) for x in (
    "publication", "question d'un soumissionnaire", "reponse / eclaircissement", "additif", "prorogation de la date limite",
    "convocation de la commission", "seance d'ouverture", "demande de pieces manquantes", "reception de pieces",
    "transmission a la commission", "dossier declare complet", "reserves de la commission", "levee des reserves",
    "avis de la commission", "decision du CA", "publication des resultats",
    "information des soumissionnaires ecartes", "restitution des cautions provisoires", "notification", "autre")]),
         ("date", "Date", "date"),
         ("date_limite", "Date limite fixee (pieces manquantes, reponse a une question, levee des reserves)", "date"),
         ("piece", "Piece justificative (reference)", "text"), ("commentaire", "Commentaire", "textarea")]
F_OFFRE = [("soumissionnaire", "Soumissionnaire", "text"), ("lot_numero", "Lot", "number"),
           ("mode_depot", "Depot", "select", [("tuneps", "TUNEPS"), ("papier", "Papier"), ("mixte", "Mixte")]),
           ("date_depot", "Date de depot", "datetime"), ("montant_lu", "Montant lu (TTC)", "number"),
           ("montant_corrige", "Montant corrige", "number"), ("note_technique", "Note technique", "number"),
           ("pieces_manquantes", "Pieces manquantes", "text"), ("observations", "Observations", "textarea")]
F_CRITERE = [("libelle", "Critere (repris du cahier des charges)", "text"),
             ("type", "Type", "select", [("conformite", "Conformite"), ("eliminatoire", "Eliminatoire"), ("note", "Note ponderee")]),
             ("ponderation", "Ponderation (%)", "number"), ("seuil", "Seuil", "number")]
REGIMES_GARANTIE = [(k, v) for k, v in execution.REGIMES_GARANTIE if k]
F_MARCHE = [("reference", "Reference du marche", "text"), ("objet", "Objet", "textarea"), ("titulaire", "Titulaire", "text"),
            ("nature", "Nature", "select", NATURES), ("montant_ht", "Montant HT", "number"), ("montant_ttc", "Montant TTC", "number"),
            ("delai_jours", "Delai d'execution (jours)", "number"),
            ("ccag", "CCAG applicable", "select", [("", ""), ("travaux_2011", "CCAG travaux (arrete du 23/08/2011)"),
                                                   ("etudes_1994", "CCAG etudes (arrete du 11/10/1994)"),
                                                   ("fournitures_1996", "CCAG fournitures et services (arrete du 25/09/1996)")]),
            ("penalite_fraction", "Penalite : fraction journaliere (ex. 1000 pour 1/1000)", "number"),
            ("penalite_plafond_pct", "Plafond des penalites (%)", "number"),
            ("limite_variation_pct", "Limite de variation dans la masse du cahier des charges (%, vide = 20 %, art. 84)", "number"),
            ("regime_garantie", "Regime de garantie (restitution du cautionnement, art. 108)", "select", REGIMES_GARANTIE),
            ("mod_batiment_civil", "Batiment civil realise par maitre d'ouvrage delegue (mandatement en 45 jours, art. 103)", "check"),
            ("direction", "Direction gestionnaire", "text"),
            ("date_signature", "Signature", "date"), ("date_enregistrement", "Enregistrement", "date"),
            ("date_notification", "Notification", "date"), ("date_reception_provisoire", "Reception provisoire", "date"),
            ("date_reception_definitive", "Reception definitive", "date"),
            ("date_depot_reglement", "Reglement definitif soumis a la commission", "date"),
            ("date_dossier_reglement_complet", "Dossier de reglement complet le", "date"),
            ("date_reglement_definitif", "Reglement definitif examine le", "date"),
            ("statut", "Statut", "select", [("en cours", "En cours"), ("suspendu", "Suspendu"), ("receptionne", "Receptionne"),
                                            ("clos", "Clos"), ("resilie", "Resilie")]), ("notes", "Notes", "textarea")]
SOUS = {
    "ordres_service": ("Ordres de service", [("numero", "N", "text"), ("type", "Type", "select", [
        ("commencement", "Commencement"), ("arret", "Arret"), ("reprise", "Reprise"), ("autre", "Autre")]),
        ("date", "Date", "date"), ("objet", "Objet", "text"), ("piece", "Piece", "text")]),
    "decomptes": ("Decomptes et paiements", [("numero", "N", "text"), ("type", "Type", "select", [
        ("provisoire", "Provisoire"), ("final", "Final"), ("facture", "Facture")]), ("date_depot", "Depot", "date"),
        ("date_constatation", "Constatation", "date"), ("montant", "Montant", "number"),
        ("date_regularisation", "Dossier regularise par le titulaire (apres motifs)", "date"),
        ("penalites_indiquees", "Penalites indiquees (non deduites)", "number"), ("date_motifs", "Motifs notifies", "date"),
        ("date_mandatement", "Mandatement", "date"), ("date_ordre_paiement", "Ordre de paiement recu", "date"),
        ("date_paiement", "Paiement", "date"), ("statut", "Statut", "select", [("depose", "Depose"), ("constate", "Constate"),
                                                                               ("bloque", "Bloque"), ("mandate", "Mandate"), ("paye", "Paye")])]),
    "avenants": ("Avenants", [("numero", "N", "text"), ("objet", "Objet", "text"), ("montant", "Montant", "number"),
                              ("delai_supplementaire_jours", "Delai supplementaire (jours)", "number"),
                              ("avis_requis", "Avis prealable requis", "check"),
                              ("changement_nature", "Changement dans la nature des prestations (art. 85)", "check"), ("date_avis", "Date de l'avis", "date"),
                              ("avis", "Avis", "text"), ("date_signature", "Signature", "date")]),
    "garanties": ("Garanties", [("type", "Type", "select", [("provisoire", "Provisoire"), ("definitive", "Definitive"),
                                                           ("retenue", "Retenue de garantie"), ("avance", "Restitution d'avance")]),
                                ("montant", "Montant", "number"), ("banque", "Banque", "text"), ("reference", "Reference", "text"),
                                ("date_emission", "Emission", "date"), ("date_echeance", "Echeance", "date"),
                                ("date_mainlevee", "Mainlevee (decision humaine)", "date"),
                                ("statut", "Statut", "select", [("en cours", "En cours"), ("restituee", "Restituee"),
                                                                ("liberee", "Liberee"), ("saisie", "Saisie")])]),
    "avancements": ("Avancement physique et financier", [("date", "Date", "date"), ("physique_pct", "Physique (%)", "number"),
                                                         ("financier_pct", "Financier (%)", "number"), ("prevu_pct", "Prevu (%)", "number"),
                                                         ("commentaire", "Commentaire", "text")]),
    "intervenants": ("Bureaux d'etudes et entreprises", [("nom", "Nom", "text"), ("role", "Role", "select", [
        ("entreprise", "Entreprise"), ("bureau d'etudes", "Bureau d'etudes"), ("controle", "Bureau de controle"),
        ("sous-traitant", "Sous-traitant")]), ("contact", "Contact", "text"), ("notes", "Notes", "text")]),
    "correspondances": ("Correspondances", [("date", "Date", "date"), ("sens", "Sens", "select", [("sortant", "Sortant"),
                                                                                                ("entrant", "Entrant")]),
                                            ("correspondant", "Correspondant", "text"), ("objet", "Objet", "text"),
                                            ("reponse_attendue_le", "Reponse attendue le", "date"), ("repondu_le", "Repondu le", "date")]),
}
F_ONMP = [("question", "Question", "textarea"), ("faits", "Faits propres au dossier", "textarea"), ("theme", "Theme", "select",
          [(x, x) for x in ("delais", "garanties", "procedure simplifiee", "evaluation", "commissions", "avenants",
                            "reception", "paiement", "reglement definitif", "autre")]),
          ("procedure_concernee", "Procedure concernee", "text"), ("reference", "Reference du courrier", "text"),
          ("date_depot", "Date de depot", "date"), ("preuve_depot", "Preuve de depot", "text"),
          ("statut", "Statut", "select", [(x, x) for x in ("en preparation", "deposee", "en attente", "repondue", "classee")]),
          ("reponse", "Reponse recue", "textarea"), ("date_reponse", "Date de la reponse", "date"),
          ("portee", "Portee (cas particulier, general...)", "text"), ("lien", "Lien", "text")]
F_NOTE = [("reference", "Reference", "text"), ("date", "Date", "date"), ("auteur", "Auteur", "text"), ("objet", "Objet", "text"),
          ("texte", "Texte", "textarea"), ("regles_liees", "Regles liees (codes)", "text"),
          ("duree_proposee", "Duree fixee par la note (jours)", "number"),
          ("unite", "Unite", "select", [("calendaires", "Jours calendaires"), ("ouvrables", "Jours ouvrables")])]
TABLES_SUPPRIMABLES = {"lots", "evenements", "offres", "ordres_service", "decomptes", "avenants", "garanties", "avancements",
                       "intervenants", "correspondances", "criteres", "questions_onmp"}


def valeurs_formulaire(form, spec):
    d = {}
    for f in spec:
        nom, type_ = f[0], f[2]
        v = form.get(nom)
        if type_ == "check":
            d[nom] = 1 if v else 0
        elif type_ == "number":
            v = (v or "").replace(" ", "").replace(",", ".")
            d[nom] = float(v) if v not in ("", None) else None
            if d[nom] is not None and d[nom].is_integer() and nom.endswith(("jours", "numero", "fraction", "lot_numero")):
                d[nom] = int(d[nom])
        else:
            d[nom] = (v or "").strip() or None
    return d


def contexte_page(chemin):
    """Fiche consultee, pour que l'assistant comprenne "ce marche". Seuls l'identifiant et la reference sont transmis."""
    m = re.match(r"^/(procedures|marches)/(\d+)(?:/|$)", chemin or "")
    if not m:
        return None
    table, ident = m.group(1), int(m.group(2))
    x = db.ligne("SELECT id, reference FROM %s WHERE id=?" % ("procedures" if table == "procedures" else "marches"), ident)
    if not x:
        return None
    nom, ce = ("procédure", "cette procédure") if table == "procedures" else ("marché", "ce marché")
    ref = x["reference"] or "sans référence"
    return {"chemin": "/%s/%d" % (table, ident), "libelle": "%s %s" % (nom, ref), "ce": ce,
            "consigne": "l'utilisateur consulte la fiche du %s (identifiant interne %d, reference %s) ; une question sur "
                        "\"ce marche\" ou \"cette procedure\" la designe." % (
                            "dossier de procedure" if table == "procedures" else "marche", ident, ref)}


# --------------------------------------------------------------- application

def creer_app():
    installation.initialiser()
    app = FastAPI(title="Agent marches publics AFI", docs_url=None, redoc_url=None, openapi_url=None)

    # Habilitation par direction et par dossier. Declare avant SessionMiddleware pour s'executer a l'interieur
    # (la session est alors disponible) ; couvre toutes les pages d'une fiche, ses documents et ses pieces.
    @app.middleware("http")
    async def controle_acces(request: Request, appel_suivant):
        objet, oid = acces.objet_du_lien(request.url.path)
        if not objet and request.url.path.startswith("/documents/"):
            q = request.query_params
            if q.get("marche_id", "0").isdigit() and int(q.get("marche_id") or 0):
                objet, oid = "marche", int(q["marche_id"])
            elif q.get("procedure_id", "0").isdigit() and int(q.get("procedure_id") or 0):
                objet, oid = "procedure", int(q["procedure_id"])
        elif not objet and re.match(r"^/pieces/\d+$", request.url.path):
            pc = db.ligne("SELECT objet, objet_id FROM pieces WHERE id=?", int(request.url.path.split("/")[2]))
            if pc and pc["objet"] in ("procedure", "marche"):
                objet, oid = pc["objet"], pc["objet_id"]
        if objet and "session" in request.scope:
            u = utilisateur(request)
            if u and not acces.peut_voir(u, objet, oid):
                db.journaliser(u["login"], "acces refuse (hors perimetre)", objet, oid)
                return page(request, "erreur.html", _u=u, code=403, _code=403,
                            detail="Ce dossier n'appartient pas à votre direction et ne vous a pas été attribué.")
        return await appel_suivant(request)

    app.add_middleware(SessionMiddleware, secret_key=db.parametre("secret_session"), max_age=12 * 3600,
                       same_site="strict")
    extensions.securiser(app)
    import mimetypes
    mimetypes.add_type("font/woff2", ".woff2")  # police Figtree du theme Astryx
    app.mount("/static", StaticFiles(directory=str(config.PAQUET / "static")), name="static")

    def utilisateur(request):
        uid = request.session.get("uid")
        return db.ligne("SELECT * FROM utilisateurs WHERE id=? AND actif=1", uid) if uid else None

    def page(request, gabarit, **ctx):
        code = ctx.pop("_code", 200)
        u = ctx.pop("_u", None) or utilisateur(request)
        langue = request.session.get("langue") or (u or {}).get("langue") or "fr"
        if u:
            request.session.setdefault("fil", secrets.token_hex(8))
        ctx.setdefault("contexte_chat", contexte_page(request.url.path))
        ctx.setdefault("conversation", [])
        ctx.setdefault("mode_chat", "bulle")
        if u and "notif" not in ctx:
            try:
                ctx["notif"] = notifications.cloche(u)
            except Exception:  # la cloche ne doit jamais empecher l'affichage d'une page
                ctx["notif"] = None
        ctx.update(request=request, u=u, langue=langue, t=lambda x: i18n.traduire(x, langue), peut=lambda a: auth.peut(u, a),
                   fr=cal.fr, montant=regles.montant, ROLES=auth.ROLES, NATURES=regles.NATURES,
                   STATUTS=moteur.STATUTS_PROCEDURE, CATEGORIES=regles.CATEGORIES, message=request.session.pop("message", None),
                   aujourdhui=cal.aujourdhui(), ENV=config.ENV)
        traduction.LANGUE.set(langue)
        return gabarits(langue).TemplateResponse(request, gabarit, ctx, status_code=code)

    def traducteur(request, u):
        langue = request.session.get("langue") or (u or {}).get("langue") or "fr"
        return lambda x: i18n.traduire(x, langue)

    def exiger(request, action="voir"):
        u = utilisateur(request)
        if not u:
            raise HTTPException(status_code=303, headers={"Location": "/login"})
        if not auth.peut(u, action):
            raise HTTPException(status_code=403, detail="Action non autorisee pour votre role (%s)." % auth.ROLES[u["role"]])
        return u

    def retour(request, url, message=None):
        if message:
            request.session["message"] = message
        return RedirectResponse(url, status_code=303)

    @app.exception_handler(HTTPException)
    async def erreur_http(request, exc):
        if exc.status_code == 303:
            return RedirectResponse(exc.headers["Location"], status_code=303)
        return page(request, "erreur.html", code=exc.status_code, detail=exc.detail, _code=exc.status_code)

    # Routes des modules ajoutes : enregistrees avant les routes generiques (/procedures/{pid}/{sous}...).
    extensions.installer(app, page, exiger, retour, utilisateur, valeurs_formulaire, TPL)
    extensions2.installer(app, page, exiger, retour, TPL)
    extensions3.installer(app, page, exiger, retour)
    extensions4.installer(app, page, exiger, retour)

    # ---------------- connexion
    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        return page(request, "login.html")

    @app.post("/login")
    async def login(request: Request):
        f = await request.form()
        login_ = (f.get("login", "") or "")[:80]
        if extensions.verrouillage(login_):
            db.journaliser(login_, "connexion refusee (compte verrouille 15 minutes)")
            return page(request, "login.html", erreur="Trop d'echecs : reessayez dans 15 minutes.", _code=429)
        u = auth.authentifier(login_, f.get("mot_de_passe", ""))
        db.journaliser(login_, "connexion" if u else "connexion refusee")
        if not u:
            extensions.echec_connexion(login_)
            time.sleep(1)
            return page(request, "login.html", erreur="Identifiant ou mot de passe incorrect.")
        extensions.reussite_connexion(login_)
        request.session.clear()
        request.session["uid"] = u["id"]
        request.session["langue"] = u["langue"]
        return retour(request, "/")

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return retour(request, "/login")

    @app.get("/langue/{l}")
    def langue(request: Request, l: str):
        request.session["langue"] = "ar" if l == "ar" else "fr"
        return RedirectResponse(request.headers.get("referer") or "/", status_code=303)

    @app.get("/compte", response_class=HTMLResponse)
    def compte(request: Request):
        return page(request, "compte.html", _u=exiger(request))

    @app.post("/compte")
    async def compte_post(request: Request):
        u = exiger(request)
        f = await request.form()
        if not auth.verifier(f.get("actuel", ""), u["mot_de_passe"]):
            return retour(request, "/compte", "Mot de passe actuel incorrect.")
        if len(f.get("nouveau", "")) < 10:
            return retour(request, "/compte", "Le nouveau mot de passe doit faire au moins 10 caracteres.")
        db.executer("UPDATE utilisateurs SET mot_de_passe=?, langue=? WHERE id=?", auth.hacher(f["nouveau"]),
                    f.get("langue", "fr"), u["id"])
        db.journaliser(u["login"], "changement de mot de passe", "utilisateurs", u["id"])
        return retour(request, "/", "Mot de passe modifie.")

    # ---------------- tableau de bord
    @app.get("/", response_class=HTMLResponse)
    def tableau(request: Request):
        u = exiger(request)
        perim = notifications.perimetre(u["role"])
        toutes = acces.filtrer_alertes(u, moteur.alertes())
        mes = notifications.alertes_pour(u, toutes) if perim["dedie"] else toutes
        return page(request, "tableau.html", _u=u, I=pilotage.indicateurs(), alertes=mes[:12], alertes_dediees=perim["dedie"],
                    chrono=pilotage.chronologie(), projets=pilotage.par_projet()[:12],
                    critiques=pilotage.critiques(5, alertes=mes, retards=u["role"] in ("marches", "dg", "technique")
                                                 or not perim["dedie"]))

    @app.get("/projets", response_class=HTMLResponse)
    def projets(request: Request):
        u = exiger(request)
        return page(request, "projets.html", _u=u, projets=pilotage.par_projet())

    # ---------------- procedures
    @app.get("/procedures", response_class=HTMLResponse)
    def procedures(request: Request, statut: str = "", filtre: str = "", q: str = "", nature: str = ""):
        u = exiger(request)
        lignes = []
        for p in acces.filtrer(u, db.lignes("SELECT p.*, pl.numero AS plan_numero FROM procedures p LEFT JOIN plan_lignes pl "
                                            "ON pl.id=p.plan_ligne_id ORDER BY p.annee DESC, p.numero"), "procedure"):
            lots = moteur.lots_de(p["id"])
            p["statut_calcule"] = moteur.statut_procedure(p, lots)
            p["lots"] = lots
            p["montant"] = sum(l["montant_ttc"] or 0 for l in lots if not l["infructueux"])
            ech = moteur.echeances_procedure(p, lots=lots)
            p["alertes"] = [e for e in ech if e["etat"] in moteur.ORDRE and e["actif"]]
            if statut and p["statut_calcule"] != statut:
                continue
            if nature and p["nature"] != nature:
                continue
            if q and q.lower() not in ((p["reference"] or "") + " " + p["objet"] + " " +
                                       " ".join(l["titulaire"] or "" for l in lots)).lower():
                continue
            if filtre == "non_programme" and not (p["non_programme"] or not p["plan_ligne_id"]):
                continue
            if filtre == "lancees" and not p["date_insertion_tuneps"]:
                continue
            if filtre == "infructueux" and not any(l["infructueux"] for l in lots):
                continue
            if filtre == "attribues" and not any(l["titulaire"] and not l["infructueux"] for l in lots):
                continue
            if filtre == "evaluation" and not p["date_envoi_evaluation"]:
                continue
            if filtre == "evaluation_longue" and not (p["date_envoi_evaluation"] and (cal.ecart_jours(
                    p["date_envoi_evaluation"], p["date_rapport_evaluation"] or cal.aujourdhui()) or 0) > 15):
                continue
            lignes.append(p)
        return page(request, "procedures.html", _u=u, procedures=lignes, statut=statut, filtre=filtre, q=q, nature=nature)

    @app.get("/procedures/nouvelle", response_class=HTMLResponse)
    def procedure_nouvelle(request: Request, plan: int = 0):
        u = exiger(request, "lancer_procedure")
        v = {"validite_offres_jours": 120, "annee": cal.aujourdhui().year}
        if plan:
            l = db.ligne("SELECT * FROM plan_lignes WHERE id=?", plan)
            if l:
                v.update(objet=l["objet"], estimation_ttc=(l["estimation_kdt"] or 0) * 1000,
                         delai_execution_jours=l["delai_jours"], nature=regles.deduire_nature(l["objet"]),
                         type_procedure="simplifiee" if "مبسط" in (l["procedure"] or "") else "appel_offres")
        return page(request, "formulaire.html", _u=u, titre="Nouvelle procedure", spec=F_PROCEDURE, v=v,
                    action="/procedures/nouvelle" + ("?plan=%d" % plan if plan else ""))

    @app.post("/procedures/nouvelle")
    async def procedure_creer(request: Request, plan: int = 0):
        u = exiger(request, "lancer_procedure")
        d = valeurs_formulaire(await request.form(), F_PROCEDURE)
        if not d["objet"]:
            return retour(request, "/procedures/nouvelle", "L'objet est obligatoire.")
        d.update(plan_ligne_id=plan or None, annee=cal.aujourdhui().year, source="saisie")
        if plan:
            d["projet_id"] = db.valeur("SELECT projet_id FROM plan_lignes WHERE id=?", plan)
        pid = db.inserer("procedures", d, u["login"])
        db.inserer("lots", {"procedure_id": pid, "numero": 1}, u["login"])
        return retour(request, "/procedures/%d" % pid, "Procedure creee.")

    @app.get("/procedures/{pid}", response_class=HTMLResponse)
    def procedure(request: Request, pid: int):
        u = exiger(request)
        p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
        if not p:
            raise HTTPException(404, "Procedure introuvable")
        lots = moteur.lots_de(pid)
        ech = moteur.echeances_procedure(p, lots=lots)
        plan = db.ligne("SELECT * FROM plan_lignes WHERE id=?", p["plan_ligne_id"]) if p["plan_ligne_id"] else None
        montant = p["estimation_ttc"] or (plan["estimation_kdt"] * 1000 if plan and plan["estimation_kdt"] else None)
        seuil = regles.verifier_seuil(p["nature"], montant) if p["nature"] else None
        org = regles.organes(p["type_procedure"] or "appel_offres", p["nature"] or "travaux", montant)
        confid = auth.peut(u, "voir_confidentiel")
        limite = cal.en_date(p["date_limite_offres"] or p["date_ouverture"])
        return page(request, "procedure.html", _u=u, p=p, lots=lots, echeances=ech, plan=plan, seuil=seuil, organes=org,
                    statut=moteur.statut_procedure(p, lots), montant_ref=montant,
                    evenements=db.lignes("SELECT * FROM evenements WHERE procedure_id=? ORDER BY date DESC, id DESC", pid),
                    offres=db.lignes("SELECT * FROM offres WHERE procedure_id=? ORDER BY lot_numero, montant_lu", pid) if confid else None,
                    criteres=db.lignes("SELECT * FROM criteres WHERE procedure_id=?", pid),
                    criteres_figes=bool(limite and limite <= cal.aujourdhui()),
                    marches=db.lignes("SELECT * FROM marches WHERE procedure_id=?", pid),
                    plans=db.lignes("SELECT id, numero, objet FROM plan_lignes WHERE type='AO' ORDER BY numero"),
                    F_PROCEDURE=F_PROCEDURE, F_LOT=F_LOT, F_EVT=F_EVT, F_OFFRE=F_OFFRE, F_CRITERE=F_CRITERE,
                    modeles=documents.MODELES, ecarts=controles_procedure(p, lots, plan),
                    validite=moteur.validite_offres(p))

    def controles_procedure(p, lots, plan):
        res = []
        if plan and p["delai_execution_jours"] and plan["delai_jours"] and int(plan["delai_jours"]) != int(p["delai_execution_jours"]):
            res.append("Delai d'execution different du plan (%s jours au plan, %s jours dans le suivi)." % (
                int(plan["delai_jours"]), int(p["delai_execution_jours"])))
        if plan and p["type_procedure"] and (("مبسط" in (plan["procedure"] or "")) != (p["type_procedure"] == "simplifiee")):
            res.append("Procedure differente du plan (plan : %s ; suivi : %s)." % (plan["procedure"], p["type_procedure"]))
        if p["avis_commission"] and not p["date_avis_commission"]:
            res.append("Avis de la commission enregistre sans date : delai de l'art. 72 non verifiable.")
        if p["date_soumission_commission"] and not p["date_dossier_complet"]:
            res.append("Completude du dossier non constatee par un agent habilite (annexe 2.5).")
        if p["avis_ca"] and not any(l["date_signature"] for l in lots) and not all(l["infructueux"] for l in lots):
            res.append("Decision du CA enregistree mais aucune date de signature.")
        types = {e["type"] for e in db.lignes("SELECT type FROM evenements WHERE procedure_id=?", p["id"])}
        attribuee = p["date_publication_resultats"] or any(l["titulaire"] and not l["infructueux"] for l in lots)
        if attribuee and "information des soumissionnaires ecartes" not in types:
            res.append("Information écrite des soumissionnaires écartés sur les motifs du rejet non enregistrée "
                       "(art. 62 : dans un délai raisonnable).")
        cautions = db.valeur("SELECT COUNT(*) FROM garanties WHERE procedure_id=? AND type='provisoire' "
                             "AND statut='en cours'", p["id"])
        if attribuee and cautions and "restitution des cautions provisoires" not in types:
            res.append("%d cautionnement(s) provisoire(s) encore en cours après le choix du titulaire : restitution à "
                       "décider pour les offres non retenues, et pour le titulaire après constitution du cautionnement "
                       "définitif (art. 76)." % cautions)
        for e in db.lignes("SELECT * FROM evenements WHERE procedure_id=? AND type IN (?,?,?) AND "
                           "(date_limite IS NULL OR date_limite='')", p["id"], *moteur.DELAIS_IMPARTIS):
            res.append("« %s » du %s sans date limite : saisir le délai fixé pour suivre l'échéance." % (
                e["type"], cal.fr(e["date"])))
        return res

    @app.post("/procedures/{pid}")
    async def procedure_maj(request: Request, pid: int):
        u = exiger(request, "saisir_passation")
        f = await request.form()
        d = valeurs_formulaire(f, F_PROCEDURE)
        if f.get("plan_ligne_id") is not None:
            d["plan_ligne_id"] = int(f["plan_ligne_id"]) if f.get("plan_ligne_id") else None
        avant = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
        d["modifie_le"] = db.maintenant()
        db.modifier("procedures", pid, d, u["login"])
        for champ in ("date_ouverture", "date_envoi_evaluation", "date_soumission_commission", "date_dossier_complet"):
            if (avant.get(champ) or None) != (d.get(champ) or None) and avant.get(champ):
                db.executer("INSERT INTO echeances_historique(objet, objet_id, code, ancienne, nouvelle, motif, date, utilisateur) "
                            "VALUES (?,?,?,?,?,?,?,?)", "procedure", pid, champ, avant.get(champ), d.get(champ),
                            f.get("motif") or "modification de la date declencheur", db.maintenant(), u["login"])
        return retour(request, "/procedures/%d" % pid, "Procedure enregistree.")

    def page_verifier_offre(request, pid, saisie=None):
        u = exiger(request)
        p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
        if not p:
            raise HTTPException(404, "Procedure introuvable")
        jours, lue = moteur.validite_offres(p)
        res = controles.verifier_offre(p, saisie) if saisie is not None else None
        if saisie is None:
            saisie = {"limite": (p["date_limite_offres"] or p["date_ouverture"] or "")[:16],
                      "validite_exigee": str(jours) if lue else "",
                      "piece_ancien_agent": "so" if p["nature"] == "travaux" else ""}
        return page(request, "verifier_offre.html", _u=u, p=p, s=saisie, res=res, validite_lue=lue,
                    PIECES_OFFRE=controles.PIECES_OFFRE)

    @app.get("/procedures/{pid}/verifier-offre", response_class=HTMLResponse)
    def verifier_offre_formulaire(request: Request, pid: int):
        return page_verifier_offre(request, pid)

    # Declaree avant la route generique /procedures/{pid}/{sous}. La saisie n'est ni enregistree ni transmise.
    @app.post("/procedures/{pid}/verifier-offre", response_class=HTMLResponse)
    async def verifier_offre_resultat(request: Request, pid: int):
        f = await request.form()
        return page_verifier_offre(request, pid, {k: str(v) for k, v in f.items()})

    @app.post("/procedures/{pid}/{sous}")
    async def procedure_sous(request: Request, pid: int, sous: str):
        f = await request.form()
        if sous == "lots":
            u = exiger(request, "saisir_passation")
            d = valeurs_formulaire(f, F_LOT)
            d["procedure_id"] = pid
            if f.get("id"):
                db.modifier("lots", int(f["id"]), d, u["login"])
            else:
                db.inserer("lots", d, u["login"])
        elif sous == "evenements":
            u = exiger(request, "saisir_passation")
            d = valeurs_formulaire(f, F_EVT)
            d.update(procedure_id=pid, saisi_par=u["login"])
            if not d["date"]:
                return retour(request, "/procedures/%d#evenements" % pid, "La date est obligatoire.")
            db.inserer("evenements", d, u["login"])
            if d["type"] == "dossier declare complet":
                db.modifier("procedures", pid, {"date_dossier_complet": d["date"]}, u["login"])
        elif sous == "offres":
            u = exiger(request, "voir_confidentiel")
            d = valeurs_formulaire(f, F_OFFRE)
            d["procedure_id"] = pid
            db.inserer("offres", d, u["login"])
            if d["soumissionnaire"]:
                db.executer("INSERT OR IGNORE INTO soumissionnaires(nom) VALUES (?)", d["soumissionnaire"])
        elif sous == "criteres":
            u = exiger(request, "saisir_passation")
            p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
            limite = cal.en_date(p["date_limite_offres"] or p["date_ouverture"])
            if limite and limite <= cal.aujourdhui():
                db.journaliser(u["login"], "ajout de critere refuse (apres la date limite)", "procedures", pid)
                return retour(request, "/procedures/%d#evaluation" % pid,
                              "Refuse : aucun critere ne peut etre cree apres la date limite de reception des offres (BF09).")
            d = valeurs_formulaire(f, F_CRITERE)
            d.update(procedure_id=pid, cree_par=u["login"])
            db.inserer("criteres", d, u["login"])
        elif sous == "marche":
            u = exiger(request, "saisir_execution")
            lot = db.ligne("SELECT * FROM lots WHERE id=?", int(f["lot_id"]))
            p = db.ligne("SELECT * FROM procedures WHERE id=?", pid)
            tva = float(db.parametre("tva_defaut_pct", 19))
            mid = db.inserer("marches", {
                "reference": "%s%s" % (p["reference"] or "AO", " lot %s" % lot["numero"] if lot["numero"] else ""),
                "objet": p["objet"], "procedure_id": pid, "lot_id": lot["id"], "titulaire": lot["titulaire"],
                "nature": p["nature"], "montant_ttc": lot["montant_ttc"],
                "montant_ht": round(lot["montant_ttc"] / (1 + tva / 100), 3) if lot["montant_ttc"] else None,
                "delai_jours": p["delai_execution_jours"], "date_signature": lot["date_signature"],
                "projet_id": p["projet_id"],
                "ccag": {"travaux": "travaux_2011", "etudes": "etudes_1994"}.get(p["nature"], "fournitures_1996"),
                "notes": "Montant HT estime avec une TVA de %s %% : a corriger d'apres le marche." % tva}, u["login"])
            return retour(request, "/marches/%d" % mid, "Fiche marche creee : completez le taux de penalite et les dates.")
        else:
            raise HTTPException(404)
        return retour(request, "/procedures/%d#%s" % (pid, sous), "Enregistre.")

    @app.post("/supprimer/{table}/{ident}")
    async def supprimer(request: Request, table: str, ident: int):
        u = exiger(request, "saisir_passation" if table in ("lots", "evenements", "offres", "criteres") else "saisir_execution")
        if table not in TABLES_SUPPRIMABLES:
            raise HTTPException(403)
        f = await request.form()
        db.supprimer(table, ident, u["login"])
        return retour(request, f.get("retour") or "/", "Element supprime (trace conservee dans le journal).")

    # ---------------- plan
    @app.get("/plan", response_class=HTMLResponse)
    def plan(request: Request, type: str = "", lien: str = ""):
        u = exiger(request)
        lignes = db.lignes("SELECT pl.*, pr.nom AS projet FROM plan_lignes pl LEFT JOIN projets pr ON pr.id=pl.projet_id "
                           "ORDER BY type, numero")
        procs = db.lignes("SELECT id, reference, plan_ligne_id, date_insertion_tuneps, date_ouverture FROM procedures")
        for l in lignes:
            l["procedures"] = [p for p in procs if p["plan_ligne_id"] == l["id"]]
            nature = regles.deduire_nature(l["objet"])
            l["nature"] = nature
            l["seuil"] = regles.verifier_seuil(nature, (l["estimation_kdt"] or 0) * 1000) if l["estimation_kdt"] else None
        if type:
            lignes = [l for l in lignes if l["type"] == type]
        if lien == "oui":
            lignes = [l for l in lignes if l["procedures"]]
        elif lien == "non_lance":
            lignes = [l for l in lignes if l["type"] == "AO" and not any(p["date_insertion_tuneps"] for p in l["procedures"])]
        return page(request, "plan.html", _u=u, lignes=lignes, type=type, lien=lien)

    # ---------------- alertes
    @app.get("/alertes", response_class=HTMLResponse)
    def alertes(request: Request, etat: str = "", inactives: int = 0, vue: str = ""):
        u = exiger(request)
        perim = notifications.perimetre(u["role"])
        vue = vue if vue in ("moi", "toutes") else ("moi" if perim["dedie"] else "toutes")
        toutes = acces.filtrer_alertes(u, moteur.alertes(inclure_inactives=bool(inactives)))
        mes = notifications.alertes_pour(u, toutes)
        a = mes if vue == "moi" else toutes
        if etat:
            a = [x for x in a if x["etat"] == etat]
        return page(request, "alertes.html", _u=u, alertes=a, etat=etat, inactives=inactives, vue=vue, perimetre=perim,
                    nb_mes=len(mes), nb_toutes=len(toutes))

    def notification_de(u, c):
        return next((a for a in notifications.mes_alertes(u) if notifications.cle(a) == c), None) or \
            next((a for a in notifications.alertes_commissions(u) if a["cle"] == c), None) or \
            next((h for h in notifications.historique(u) if h["cle"] == c), None)

    @app.get("/alertes/historique", response_class=HTMLResponse)
    def notifications_historique(request: Request):
        u = exiger(request)
        return page(request, "notifications_historique.html", _u=u, evenements=notifications.historique(u),
                    perimetre=notifications.perimetre(u["role"]))

    @app.get("/notifications/ouvrir")
    def notification_ouvrir(request: Request, cle: str = ""):
        """Marque la notification comme lue et ouvre la fiche concernee (cible calculee, jamais lue dans l'URL)."""
        u = exiger(request)
        a = notification_de(u, cle)
        if not a:
            return RedirectResponse("/alertes?vue=moi", status_code=303)
        notifications.marquer_lues(u, [cle])
        return RedirectResponse(a["lien"] or "/alertes?vue=moi", status_code=303)

    @app.post("/notifications/tout-lu")
    async def notifications_tout_lu(request: Request):
        u = exiger(request)
        f = await request.form()
        notifications.marquer_lues(u, [notifications.cle(a) for a in notifications.mes_alertes(u)] +
                                   [a["cle"] for a in notifications.alertes_commissions(u)])
        retour_ = str(f.get("retour") or "/")
        if not retour_.startswith("/") or retour_.startswith("//") or "\\" in retour_:
            retour_ = "/"
        return RedirectResponse(retour_, status_code=303)

    @app.get("/echeancier", response_class=HTMLResponse)
    def echeancier(request: Request):
        u = exiger(request)
        ech = [e for e in moteur.toutes_echeances() if e["echeance"] and e["etat"] in ("a venir", "imminente", "aujourd'hui")]
        ech.sort(key=lambda e: e["echeance"])
        return page(request, "echeancier.html", _u=u, echeances=ech)

    # ---------------- marches
    @app.get("/marches", response_class=HTMLResponse)
    def marches(request: Request, filtre: str = ""):
        u = exiger(request)
        ms = acces.filtrer(u, db.lignes("SELECT * FROM marches ORDER BY id DESC"), "marche")
        for m in ms:
            m["retard"] = moteur.retard_execution(m)
        if filtre == "retard":
            ms = [m for m in ms if (m["retard"] or {}).get("retard")]
        return page(request, "marches.html", _u=u, marches=ms)

    @app.get("/marches/nouveau", response_class=HTMLResponse)
    def marche_nouveau(request: Request):
        u = exiger(request, "saisir_execution")
        return page(request, "formulaire.html", _u=u, titre="Nouveau marche", spec=F_MARCHE,
                    v={"penalite_plafond_pct": db.parametre("penalite_plafond_pct", 5)}, action="/marches/nouveau")

    @app.post("/marches/nouveau")
    async def marche_creer(request: Request):
        u = exiger(request, "saisir_execution")
        d = valeurs_formulaire(await request.form(), F_MARCHE)
        if not d["reference"] or not d["objet"]:
            return retour(request, "/marches/nouveau", "Reference et objet obligatoires.")
        return retour(request, "/marches/%d" % db.inserer("marches", d, u["login"]), "Marche cree.")

    @app.get("/marches/{mid}", response_class=HTMLResponse)
    def marche(request: Request, mid: int):
        u = exiger(request)
        m = db.ligne("SELECT * FROM marches WHERE id=?", mid)
        if not m:
            raise HTTPException(404)
        r = moteur.retard_execution(m)
        pen = None
        if r and m["penalite_fraction"] and m["montant_ht"]:
            pen = regles.penalite(m["montant_ht"], m["penalite_fraction"], r["retard"], m["penalite_plafond_pct"])
        sous = {k: (lib, spec, db.lignes("SELECT * FROM %s WHERE marche_id=? ORDER BY id" % k, mid)) for k, (lib, spec) in SOUS.items()}
        return page(request, "marche.html", _u=u, m=m, retard=r, penalite=pen, sous=sous, F_MARCHE=F_MARCHE,
                    interets=execution.interets_moratoires(m), variations=execution.variations_masse(m),
                    echeances=moteur.echeances_marche(m), controles=moteur.controles_marche(m), modeles=documents.MODELES,
                    historique=db.lignes("SELECT * FROM echeances_historique WHERE objet='marche' AND objet_id=? ORDER BY id DESC", mid))

    @app.post("/marches/{mid}")
    async def marche_maj(request: Request, mid: int):
        u = exiger(request, "saisir_execution")
        m = db.ligne("SELECT * FROM marches WHERE id=?", mid)
        avant = moteur.retard_execution(m)
        db.modifier("marches", mid, valeurs_formulaire(await request.form(), F_MARCHE), u["login"])
        historiser_fin(mid, avant, u, "modification de la fiche marche")
        return retour(request, "/marches/%d" % mid, "Marche enregistre.")

    def historiser_fin(mid, avant, u, motif):
        apres = moteur.retard_execution(db.ligne("SELECT * FROM marches WHERE id=?", mid))
        a, b = (avant or {}).get("fin"), (apres or {}).get("fin")
        if a != b:
            db.executer("INSERT INTO echeances_historique(objet, objet_id, code, ancienne, nouvelle, motif, date, utilisateur) "
                        "VALUES (?,?,?,?,?,?,?,?)", "marche", mid, "EXEC_FIN", a and a.isoformat(), b and b.isoformat(),
                        motif, db.maintenant(), u["login"])

    @app.post("/marches/{mid}/{sous}")
    async def marche_sous(request: Request, mid: int, sous: str):
        if sous not in SOUS:
            raise HTTPException(404)
        u = exiger(request, "saisir_finance" if sous in ("decomptes", "garanties") else "saisir_execution")
        f = await request.form()
        d = valeurs_formulaire(f, SOUS[sous][1])
        d["marche_id"] = mid
        avant = moteur.retard_execution(db.ligne("SELECT * FROM marches WHERE id=?", mid))
        if f.get("id"):
            db.modifier(sous, int(f["id"]), d, u["login"])
        else:
            db.inserer(sous, d, u["login"])
        if sous in ("ordres_service", "avenants"):
            historiser_fin(mid, avant, u, "%s : %s" % (SOUS[sous][0], d.get("type") or d.get("numero") or ""))
        if sous == "avancements" and d.get("physique_pct") is not None:
            db.modifier("marches", mid, {"avancement_physique": d["physique_pct"]}, u["login"])
        return retour(request, "/marches/%d#%s" % (mid, sous), "Enregistre.")

    # ---------------- outils de calcul
    @app.get("/outils", response_class=HTMLResponse)
    def outils(request: Request, nature: str = "", montant: str = "", type_procedure: str = "appel_offres",
               base: str = "", fraction: str = "", jours: str = "", final: str = "", depart: str = "", duree: str = "",
               unite: str = "calendaires", sens: str = "apres"):
        u = exiger(request)
        num = lambda x: float(x.replace(" ", "").replace(",", ".")) if x else None
        res = {}
        if nature and montant:
            res["seuil"] = regles.verifier_seuil(nature, num(montant))
            res["organes"] = regles.organes(type_procedure, nature, num(montant))
        if base and fraction and jours:
            res["penalite"] = regles.penalite(num(base), int(num(fraction)), int(num(jours)), None, num(final))
        if depart and duree:
            d, etapes = cal.decaler(depart, int(num(duree)), unite, sens)
            res["delai"] = {"date": d, "etapes": etapes}
        return page(request, "outils.html", _u=u, res=res, q=dict(request.query_params), TYPES_PROC=TYPES_PROC)

    # ---------------- assistant
    def conversation_de(fil, u):
        if not fil:
            return []
        return db.lignes("SELECT * FROM assistant_journal WHERE fil=? AND utilisateur=? ORDER BY id DESC LIMIT 10",
                         fil, u["login"])[::-1]

    def conversation(request, u):
        res = []
        for x in conversation_de(request.session.get("fil"), u):
            sources = json.loads(x["sources"] or "[]")
            res.append(dict(x, sources=sources, outils=json.loads(x["outils"] or "[]"),
                            reponse=assistant.epurer_reponse(x["reponse"], sources)))
        return res

    @app.get("/assistant", response_class=HTMLResponse)
    def assistant_page(request: Request):
        u = exiger(request, "assistant")
        return page(request, "assistant.html", _u=u, conversation=conversation(request, u))

    def traiter_question(u, fil, q, fichier, contexte, confidentiel=False, progres=None):
        """Execute hors de la boucle du serveur (appel au modele, OCR) : renvoie un message d'erreur ou None.
        L'echange est rattache au fil ici, pour qu'il reste visible meme si la page a ete quittee entre-temps."""
        document = None
        if fichier:
            from . import textes
            nom, contenu = fichier
            try:
                texte_doc = textes.texte_complet(textes.extraire(nom, contenu, ocr=True))
            except ValueError as e:
                return "Document refusé : %s" % e
            if len(texte_doc.strip()) < 20:
                return "Document sans texte exploitable (scan illisible ?)."
            document = (nom, texte_doc)
            q = q or "Analyse ce document : résumé, points de contrôle au regard du décret, anomalies et clauses manquantes."
            from . import confidentialite
            if confidentiel or confidentialite.document_confidentiel(texte_doc):
                r = assistant.analyse_locale(nom, texte_doc, q, u["login"])
                db.executer("UPDATE assistant_journal SET fil=? WHERE id=?", fil, r["id"])
                return None
        hist = [(x["question"], x["reponse"], json.loads(x["outils"] or "[]")) for x in conversation_de(fil, u)]
        r = assistant.repondre(q, u["login"], hist, document=document, contexte=contexte, progres=progres)
        if r.get("erreur"):
            return "Assistant indisponible : %s" % r["erreur"]
        ajout = "\n\n> " + "\n> ".join(r["avertissements"]) if r.get("avertissements") else ""
        db.executer("UPDATE assistant_journal SET fil=?, reponse=reponse || ? WHERE id=?", fil, ajout, r["id"])
        return None

    async def lire_question(request):
        """Champs du formulaire de l'assistant : (fil, question, fichier, consigne de la page, confidentiel) ou None."""
        f = await request.form()
        if f.get("effacer"):
            request.session["fil"] = secrets.token_hex(8)
            return None
        q = (f.get("question") or "").strip()
        fichier = f.get("document")
        if fichier is not None and getattr(fichier, "filename", ""):
            contenu = await fichier.read()
            fichier = (fichier.filename, contenu) if contenu else None
        else:
            fichier = None
        if not q and not fichier:
            return None
        ctx = contexte_page(f.get("page") or "")
        fil = request.session.setdefault("fil", secrets.token_hex(8))
        return fil, q, fichier, ctx["consigne"] if ctx else None, bool(f.get("confidentiel"))

    async def recevoir_question(request, u):
        lue = await lire_question(request)
        if lue is None:
            return None
        fil, q, fichier, consigne, confidentiel = lue
        return await run_in_threadpool(traiter_question, u, fil, q, fichier, consigne, confidentiel)

    @app.post("/assistant")
    async def assistant_post(request: Request):
        u = exiger(request, "assistant")
        erreur = await recevoir_question(request, u)
        return retour(request, "/assistant", erreur)

    @app.post("/assistant/envoyer")
    async def assistant_envoyer(request: Request):
        u = exiger(request, "assistant")
        erreur = await recevoir_question(request, u)
        if erreur:
            return JSONResponse({"ok": False, "erreur": erreur})
        langue = request.session.get("langue") or u.get("langue") or "fr"
        traduction.LANGUE.set(langue)
        html = gabarits(langue).env.get_template("_echanges.html").render(
            conversation=conversation(request, u), t=traducteur(request, u), peut=lambda a: auth.peut(u, a))
        return JSONResponse({"ok": True, "html": html})

    @app.post("/assistant/flux")
    async def assistant_flux(request: Request):
        """Meme traitement que /assistant/envoyer, avec suivi en direct (une ligne JSON par evenement) : etapes
        ("outil"), texte au fil de la redaction ("texte"), puis l'echange final mis en forme ("fin") ou "erreur".
        Si la page est quittee, le traitement continue et l'echange reste enregistre dans le fil."""
        import asyncio
        import queue
        u = exiger(request, "assistant")
        lue = await lire_question(request)
        langue = request.session.get("langue") or u.get("langue") or "fr"
        file = queue.Queue()

        def travail():
            try:
                erreur = traiter_question(u, *lue, progres=lambda t, v: file.put({"type": t, "valeur": v})) if lue else None
            except Exception as e:  # erreur inattendue : signalee a l'ecran plutot qu'un flux coupe
                erreur = "Erreur interne : %s" % e.__class__.__name__
            file.put({"type": "_termine", "valeur": erreur})

        threading.Thread(target=travail, daemon=True).start()

        async def lignes():
            while True:
                ev = await asyncio.to_thread(file.get)
                if ev["type"] == "_termine":
                    if ev["valeur"]:
                        yield json.dumps({"type": "erreur", "valeur": ev["valeur"]}, ensure_ascii=False) + "\n"
                    else:
                        traduction.LANGUE.set(langue)
                        html = gabarits(langue).env.get_template("_echanges.html").render(
                            conversation=conversation(request, u), t=traducteur(request, u), peut=lambda a: auth.peut(u, a))
                        yield json.dumps({"type": "fin", "html": html}, ensure_ascii=False) + "\n"
                    return
                yield json.dumps(ev, ensure_ascii=False) + "\n"

        return StreamingResponse(lignes(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    @app.post("/assistant/vocal")
    async def assistant_vocal(request: Request):
        """Message vocal : transcription par le modele, puis la question suit le circuit normal (/assistant/envoyer)."""
        exiger(request, "assistant")
        f = await request.form()
        audio = f.get("audio")
        if audio is None or not hasattr(audio, "read"):
            return JSONResponse({"ok": False, "erreur": "Aucun son reçu."})
        contenu = await audio.read()
        r = await run_in_threadpool(assistant.transcrire, contenu, getattr(audio, "content_type", "") or "audio/webm")
        if r.get("erreur"):
            return JSONResponse({"ok": False, "erreur": r["erreur"]})
        return JSONResponse({"ok": True, "texte": r["texte"]})

    @app.get("/assistant/fil", response_class=HTMLResponse)
    def assistant_fil(request: Request):
        u = exiger(request, "assistant")
        return page(request, "_echanges.html", _u=u, conversation=conversation(request, u))

    @app.post("/assistant/signaler/{aid}")
    async def signaler(request: Request, aid: int):
        u = exiger(request, "assistant")
        f = await request.form()
        db.inserer("signalements", {"date": db.maintenant(), "utilisateur": u["login"], "assistant_id": aid,
                                    "commentaire": f.get("commentaire", "")}, u["login"])
        return retour(request, "/assistant", "Merci : le signalement est enregistre pour correction.")

    @app.get("/signalements", response_class=HTMLResponse)
    def signalements(request: Request):
        u = exiger(request, "voir_journal")
        return page(request, "signalements.html", _u=u, lignes=db.lignes(
            "SELECT s.*, a.question, a.reponse FROM signalements s LEFT JOIN assistant_journal a ON a.id=s.assistant_id "
            "ORDER BY s.id DESC"))

    @app.post("/signalements/{sid}")
    async def signalement_traiter(request: Request, sid: int):
        u = exiger(request, "valider_regles")
        f = await request.form()
        db.modifier("signalements", sid, {"statut": f.get("statut", "traite"), "correction": f.get("correction", ""),
                                          "traite_par": u["login"], "traite_le": db.maintenant()}, u["login"])
        return retour(request, "/signalements", "Signalement mis a jour.")

    # ---------------- referentiel
    @app.get("/referentiel", response_class=HTMLResponse)
    def referentiel_page(request: Request, q: str = "", nature: str = "", abroges: int = 0):
        u = exiger(request)
        res = referentiel.rechercher(q, 20, natures=[nature] if nature else None, inclure_abroges=bool(abroges)) if q else []
        docs = db.lignes("SELECT d.*, (SELECT COUNT(*) FROM passages p WHERE p.document_id=d.id) AS passages "
                         "FROM documents d ORDER BY rang, categorie, titre")
        return page(request, "referentiel.html", _u=u, q=q, nature=nature, resultats=res, documents=docs,
                    NATURES_DOC=referentiel.NATURES, abroges=abroges)

    @app.post("/referentiel-reindexer")
    async def reindexer(request: Request):
        u = utilisateur(request)
        if not (auth.peut(u, "valider_regles") or auth.peut(u, "gerer_utilisateurs")):
            raise HTTPException(403, "Action reservee aux administrateurs.")
        threading.Thread(target=referentiel.indexer, args=(lambda *a: None,), daemon=True).start()
        db.journaliser(u["login"], "reindexation", "documents")
        return retour(request, "/referentiel", "Reindexation lancee (environ 10 secondes).")

    @app.get("/referentiel/{doc}", response_class=HTMLResponse)
    def document(request: Request, doc: str, article: str = ""):
        u = exiger(request)
        d = db.ligne("SELECT * FROM documents WHERE id=?", doc)
        if not d:
            raise HTTPException(404)
        ps = db.lignes("SELECT * FROM passages WHERE document_id=?" + (" AND article=?" if article else "") + " ORDER BY id",
                       *([doc, article] if article else [doc]))
        return page(request, "document.html", _u=u, d=d, passages=ps[:400], article=article,
                    NATURES_DOC=referentiel.NATURES, non_indexe=referentiel.NON_INDEXES.get(doc))

    @app.post("/referentiel/{doc}")
    async def document_maj(request: Request, doc: str):
        u = exiger(request, "valider_regles")
        f = await request.form()
        d = {k: f.get(k) for k in ("statut", "nature", "reference", "date_texte", "date_effet", "remplace_par", "modifie_par", "notes")}
        if f.get("valider"):
            d.update(validation="validee par %s le %s" % (u["login"], cal.aujourdhui().isoformat()), date_verification=db.maintenant())
        db.modifier("documents", doc, d, u["login"], cle="id")
        return retour(request, "/referentiel/%s" % doc, "Qualification enregistree.")

    @app.get("/original/{doc}")
    def original(request: Request, doc: str):
        exiger(request)
        d = db.ligne("SELECT * FROM documents WHERE id=?", doc)
        if not d:
            raise HTTPException(404)
        chemin = (config.PROJET / d["fichier"]).resolve()
        depots = (config.DONNEES / "depots").resolve()
        if not ((config.PROJET.resolve() in chemin.parents or depots in chemin.parents) and chemin.exists()):
            raise HTTPException(404)
        types = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".png": "image/png", ".docx": "application/octet-stream"}
        return Response(chemin.read_bytes(), media_type=types.get(chemin.suffix.lower(), "application/octet-stream"))

    # ---------------- regles et delais
    @app.get("/regles", response_class=HTMLResponse)
    def regles_page(request: Request):
        u = exiger(request)
        return page(request, "regles.html", _u=u, regles=db.lignes("SELECT * FROM regles ORDER BY phase, code"),
                    seuils=db.lignes("SELECT * FROM seuils ORDER BY type, nature"),
                    parametres=db.lignes("SELECT * FROM parametres WHERE libelle<>'' ORDER BY cle"),
                    feries=db.lignes("SELECT * FROM jours_feries WHERE date>=? ORDER BY date",
                                     str(cal.aujourdhui().year - 1)),
                    historique=db.lignes("SELECT * FROM regles_historique ORDER BY id DESC LIMIT 30"))

    @app.post("/regles/{code}")
    async def regle_maj(request: Request, code: str):
        u = exiger(request, "valider_regles")
        f = await request.form()
        avant = db.ligne("SELECT * FROM regles WHERE code=?", code)
        d = {k: f.get(k) for k in ("libelle", "source", "article", "version", "declencheur", "unite", "sens",
                                   "responsable", "escalade", "date_effet", "commentaire") if f.get(k) is not None}
        for k in ("duree", "rappel_jours"):
            if f.get(k) not in (None, ""):
                d[k] = int(f[k])
        d["report_ferie"] = 1 if f.get("report_ferie") else 0
        d["actif"] = 1 if f.get("actif") else 0
        if code == "EVAL_RAPPORT" and d["actif"] and not db.valeur(
                "SELECT COUNT(*) FROM notes_internes WHERE statut='validee' AND regles_liees LIKE '%EVAL_RAPPORT%'"):
            d["actif"] = 0
            request.session["message"] = ("Activation refusee : le delai interne de 15 jours exige une note de la DG "
                                          "validee et liee (annexe 3).")
        if f.get("valider"):
            d.update(statut="validee", valide_par=u["login"], valide_le=db.maintenant())
        elif any(str(avant.get(k)) != str(v) for k, v in d.items()):
            d["statut"] = "non validee" if avant["statut"] != "validee" else "modifiee, a revalider"
        d["modifie_le"] = db.maintenant()
        db.modifier("regles", code, d, u["login"], cle="code")
        db.executer("INSERT INTO regles_historique(code, date, utilisateur, avant, apres, motif) VALUES (?,?,?,?,?,?)",
                    code, db.maintenant(), u["login"], json.dumps(avant, ensure_ascii=False, default=str),
                    json.dumps(d, ensure_ascii=False, default=str), f.get("motif", ""))
        return retour(request, "/regles#%s" % code, request.session.get("message") or "Regle enregistree.")

    @app.post("/seuils/{sid}")
    async def seuil_maj(request: Request, sid: int):
        u = exiger(request, "valider_regles")
        f = await request.form()
        d = {"minimum": float(f["minimum"]) if f.get("minimum") else None,
             "maximum": float(f["maximum"]) if f.get("maximum") else None, "date_effet": f.get("date_effet")}
        d["statut"] = "validee" if f.get("valider") else "non validee"
        db.modifier("seuils", sid, d, u["login"])
        return retour(request, "/regles#seuils", "Seuil enregistre.")

    @app.post("/parametres")
    async def parametres_maj(request: Request):
        u = exiger(request)
        finance_seule = not auth.peut(u, "valider_regles")
        if finance_seule and not auth.peut(u, "saisir_finance"):
            raise HTTPException(403)
        f = await request.form()
        for k, v in f.items():
            if finance_seule and not k.startswith(("tmm_", "interets_")):
                continue  # la direction financiere ne regle que le taux des interets moratoires
            if db.valeur("SELECT COUNT(*) FROM parametres WHERE cle=? AND libelle<>''", k):
                db.modifier("parametres", k, {"valeur": v}, u["login"], cle="cle")
        return retour(request, "/regles#parametres", "Parametres enregistres.")

    @app.post("/feries")
    async def feries(request: Request):
        u = exiger(request, "valider_regles")
        f = await request.form()
        if f.get("supprimer"):
            db.executer("DELETE FROM jours_feries WHERE date=?", f["supprimer"])
            db.journaliser(u["login"], "suppression", "jours_feries", f["supprimer"])
        elif f.get("date"):
            db.executer("INSERT OR REPLACE INTO jours_feries(date, libelle, statut) VALUES (?,?,?)", f["date"],
                        f.get("libelle", ""), "confirme" if f.get("confirme") else "a confirmer")
            db.journaliser(u["login"], "jour ferie", "jours_feries", f["date"], libelle=f.get("libelle"))
        return retour(request, "/regles#feries", "Calendrier mis a jour.")

    @app.get("/notes", response_class=HTMLResponse)
    def notes(request: Request):
        u = exiger(request)
        return page(request, "notes.html", _u=u, notes=db.lignes("SELECT * FROM notes_internes ORDER BY date DESC"), spec=F_NOTE)

    @app.post("/notes")
    async def notes_post(request: Request):
        f = await request.form()
        if f.get("valider"):
            u = exiger(request, "valider_regles")
            note = db.ligne("SELECT * FROM notes_internes WHERE id=?", int(f["valider"]))
            conflit = coherence.conflit_note(note)
            if conflit:
                db.modifier("notes_internes", note["id"], {"statut": "bloquee", "conflit": conflit}, u["login"])
                db.journaliser(u["login"], "validation refusee : note contraire a un texte superieur", "notes_internes", note["id"])
                return retour(request, "/notes", "Validation bloquee : %s" % conflit)
            db.modifier("notes_internes", note["id"], {"statut": "validee", "valide_par": u["login"],
                                                       "valide_le": db.maintenant(), "conflit": ""}, u["login"])
            return retour(request, "/notes", "Note validee : les regles liees peuvent etre activees.")
        u = exiger(request, "gerer_referentiel")
        d = valeurs_formulaire(f, F_NOTE)
        if d.get("duree_proposee") is not None:
            d["duree_proposee"] = int(d["duree_proposee"])
        d["conflit"] = coherence.conflit_note(d)
        if d["conflit"]:
            d["statut"] = "bloquee"
        db.inserer("notes_internes", d, u["login"])
        return retour(request, "/notes", ("Note enregistree mais BLOQUEE : %s" % d["conflit"]) if d["conflit"]
                      else "Note enregistree (a valider par l'administrateur juridique).")

    # ---------------- import
    @app.get("/import", response_class=HTMLResponse)
    def import_page(request: Request, import_id: int = 0, gravite: str = ""):
        u = exiger(request)
        imports = db.lignes("SELECT * FROM imports ORDER BY id DESC LIMIT 20")
        dernier = import_id or (imports[0]["id"] if imports else 0)
        ids = [i["id"] for i in imports[:2]] if not import_id else [import_id]
        an = db.lignes("SELECT * FROM anomalies WHERE import_id IN (%s)%s ORDER BY CASE gravite WHEN 'erreur' THEN 0 "
                       "WHEN 'attention' THEN 1 ELSE 2 END, import_id, ligne" % (",".join(map(str, ids or [0])),
                                                                                   " AND gravite=?" if gravite else ""),
                       *([gravite] if gravite else []))
        return page(request, "import.html", _u=u, imports=imports, anomalies=an, dernier=dernier, gravite=gravite)

    @app.get("/import/modele-execution.xlsx")
    def modele_execution(request: Request):
        exiger(request)
        from . import import_execution
        return Response(import_execution.generer_modele(),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": "attachment; filename=modele_marches_execution.xlsx"})

    @app.post("/import")
    async def import_post(request: Request):
        u = exiger(request)
        f = await request.form()
        if not (auth.peut(u, "importer") or (f.get("type") == "execution" and auth.peut(u, "saisir_execution"))):
            raise HTTPException(403, "Import non autorise pour votre role.")
        fichier = f.get("fichier")
        if f.get("reimporter"):
            res = import_excel.tout_importer(u["login"])
            return retour(request, "/import", "Reimport effectue : %s" % json.dumps(res, ensure_ascii=False))
        if not fichier or not getattr(fichier, "filename", ""):
            return retour(request, "/import", "Choisissez un fichier .xlsx.")
        dossier = config.DONNEES / "imports"
        dossier.mkdir(parents=True, exist_ok=True)
        nom = "%s_%s" % (datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), pathlib.Path(fichier.filename).name)
        chemin = dossier / nom
        chemin.write_bytes(await fichier.read())
        type_ = f.get("type", "suivi")
        try:
            if type_ == "execution":
                from . import import_execution
                res = import_execution.importer_execution(chemin, u["login"], simulation=bool(f.get("simulation")))
                return retour(request, "/import?import_id=%d" % res["import_id"], "%s : %s" % (
                    "Simulation terminée (rien n'a été enregistré)" if f.get("simulation") else "Import terminé",
                    json.dumps(res["resume"]["feuilles"], ensure_ascii=False)))
            res = import_excel.importer_plan(chemin, u["login"]) if type_ == "plan" else import_excel.importer_suivi(chemin, u["login"])
            import_excel.rapprocher(u["login"])
        except Exception as e:
            return retour(request, "/import", "Import impossible : %s" % e)
        return retour(request, "/import?import_id=%d" % res["import_id"], "Import termine : %s" % json.dumps(res["resume"], ensure_ascii=False))

    # ---------------- veille, questions ONMP
    @app.get("/veille", response_class=HTMLResponse)
    def veille_page(request: Request):
        u = exiger(request)
        return page(request, "veille.html", _u=u, sources=db.lignes("SELECT id, nom, url, rubrique, derniere_verification, statut FROM veille_sources"),
                    faq=db.ligne("SELECT d.date_collecte, COUNT(p.id) AS n FROM documents d LEFT JOIN passages p "
                                 "ON p.document_id=d.id WHERE d.id='onmp_faq_ar' GROUP BY d.id"),
                    releves=db.lignes("SELECT * FROM veille_releves ORDER BY id DESC LIMIT 30"),
                    nouveautes=db.lignes("SELECT * FROM veille_nouveautes ORDER BY id DESC LIMIT 200"))

    @app.post("/veille/faq")
    async def veille_faq(request: Request):
        u = exiger(request, "gerer_referentiel")
        from . import faq_onmp
        try:
            bilan = await run_in_threadpool(faq_onmp.mettre_a_jour, u["login"])
        except Exception as e:
            return retour(request, "/veille", "Mise à jour de la FAQ impossible : %s" % str(e)[:200])
        return retour(request, "/veille", "FAQ de l'ONMP à jour : %(questions)d questions, dont %(nouvelles_ou_modifiees)d "
                                          "nouvelles ou modifiées." % bilan)

    @app.post("/veille")
    async def veille_post(request: Request):
        f = await request.form()
        if f.get("nouveaute"):
            u = exiger(request, "valider_regles")
            db.modifier("veille_nouveautes", int(f["nouveaute"]), {
                "statut": f.get("statut"), "decision": f.get("decision", ""), "motif": f.get("motif", ""),
                "resume": f.get("resume", ""), "incidence": f.get("incidence", ""), "traite_par": u["login"],
                "traite_le": db.maintenant()}, u["login"])
            return retour(request, "/veille", "Decision enregistree.")
        u = exiger(request, "gerer_referentiel")
        threading.Thread(target=veille.releve, args=(u["login"],), daemon=True).start()
        return retour(request, "/veille", "Releve lance ; actualisez la page dans une minute.")

    @app.get("/onmp", response_class=HTMLResponse)
    def onmp(request: Request, theme: str = "", q: str = ""):
        u = exiger(request)
        rs = db.lignes("SELECT * FROM questions_onmp ORDER BY id DESC")
        if theme:
            rs = [r for r in rs if r["theme"] == theme]
        if q:
            rs = [r for r in rs if q.lower() in (r["question"] + " " + (r["reponse"] or "")).lower()]
        faq = referentiel.rechercher(q, 10, natures=["faq"]) if q else []
        return page(request, "onmp.html", _u=u, questions=rs, spec=F_ONMP, theme=theme, q=q, faq=faq)

    @app.post("/onmp")
    async def onmp_post(request: Request):
        u = exiger(request, "gerer_referentiel")
        f = await request.form()
        d = valeurs_formulaire(f, F_ONMP)
        if f.get("id"):
            db.modifier("questions_onmp", int(f["id"]), d, u["login"])
        else:
            db.inserer("questions_onmp", d, u["login"])
        return retour(request, "/onmp", "Question enregistree.")

    # ---------------- documents (projets)
    @app.get("/documents/{type_}", response_class=HTMLResponse)
    def document_projet(request: Request, type_: str, procedure_id: int = 0, marche_id: int = 0, langue: str = "ar",
                        soumissionnaire: str = "", pieces: str = ""):
        u = exiger(request)
        if type_ not in documents.MODELES:
            raise HTTPException(404)
        titre, contenu = documents.generer(type_, procedure_id or None, marche_id or None, langue, soumissionnaire, pieces)
        db.journaliser(u["login"], "projet de document", type_, procedure_id or marche_id, langue=langue)
        return page(request, "projet_document.html", _u=u, titre=titre, contenu=contenu, langue_doc=langue, type_doc=type_,
                    procedure_id=procedure_id, marche_id=marche_id, soumissionnaire=soumissionnaire, pieces=pieces)

    # ---------------- journal, utilisateurs
    @app.get("/journal", response_class=HTMLResponse)
    def journal(request: Request, q: str = "", objet: str = ""):
        u = exiger(request, "voir_journal")
        sql, args = "SELECT * FROM journal WHERE 1=1", []
        if q:
            sql += " AND (utilisateur LIKE ? OR action LIKE ? OR details LIKE ?)"
            args += ["%" + q + "%"] * 3
        if objet:
            sql += " AND objet=?"
            args.append(objet)
        return page(request, "journal.html", _u=u, lignes=db.lignes(sql + " ORDER BY id DESC LIMIT 500", *args), q=q, objet=objet,
                    questions=db.lignes("SELECT id, date, utilisateur, question, modele, duree FROM assistant_journal ORDER BY id DESC LIMIT 100"))

    @app.get("/utilisateurs", response_class=HTMLResponse)
    def utilisateurs(request: Request):
        u = exiger(request, "gerer_utilisateurs")
        lignes = db.lignes("SELECT * FROM utilisateurs ORDER BY login")
        for l in lignes:
            l["dossiers"] = acces.references_attribuees(l["login"])
            l["global"] = l["role"] in acces.GLOBAUX
        return page(request, "utilisateurs.html", _u=u, lignes=lignes)

    @app.post("/utilisateurs")
    async def utilisateurs_post(request: Request):
        u = exiger(request, "gerer_utilisateurs")
        f = await request.form()
        if f.get("id"):
            d = {"role": f.get("role"), "actif": 1 if f.get("actif") else 0, "nom": f.get("nom"), "direction": f.get("direction", ""),
                 "email": f.get("email", "").strip(), "acces_restreint": 1 if f.get("acces_restreint") else 0}
            if f.get("mot_de_passe"):
                d["mot_de_passe"] = auth.hacher(f["mot_de_passe"])
            db.modifier("utilisateurs", int(f["id"]), d, u["login"])
            cible = db.valeur("SELECT login FROM utilisateurs WHERE id=?", int(f["id"]))
            if f.get("dossiers") is not None and (f.get("dossiers") or "").strip() != acces.references_attribuees(cible):
                inconnues = acces.enregistrer_attributions(cible, f.get("dossiers"), u["login"])
                if inconnues:
                    return retour(request, "/utilisateurs", "Utilisateur enregistré ; références introuvables : %s" %
                                  ", ".join(inconnues))
        else:
            if len(f.get("mot_de_passe", "")) < 10:
                return retour(request, "/utilisateurs", "Mot de passe initial : 10 caracteres minimum.")
            try:
                i = auth.creer_utilisateur(f["login"].strip(), f["nom"].strip(), f["role"], f["mot_de_passe"], f.get("direction", ""))
            except Exception as e:
                return retour(request, "/utilisateurs", "Creation impossible : %s" % e)
            if f.get("email"):
                db.executer("UPDATE utilisateurs SET email=? WHERE id=?", f["email"].strip(), i)
            db.journaliser(u["login"], "creation", "utilisateurs", i, login=f["login"], role=f["role"])
        return retour(request, "/utilisateurs", "Utilisateur enregistre.")

    # ---------------- exports
    @app.get("/export/procedures.csv")
    def export(request: Request):
        exiger(request)
        out = io.StringIO()
        w = csv.writer(out, delimiter=";")
        w.writerow(["reference", "objet", "nature", "type", "statut", "insertion_tuneps", "ouverture", "envoi_evaluation",
                    "rapport", "soumission_commission", "avis", "ca", "titulaires", "montant_attribue_ttc"])
        u = utilisateur(request)
        for p in acces.filtrer(u, db.lignes("SELECT * FROM procedures ORDER BY annee, numero"), "procedure"):
            lots = moteur.lots_de(p["id"])
            w.writerow([p["reference"], p["objet"], p["nature"], p["type_procedure"], moteur.statut_procedure(p, lots),
                        p["date_insertion_tuneps"], p["date_ouverture"], p["date_envoi_evaluation"], p["date_rapport_evaluation"],
                        p["date_soumission_commission"], p["avis_commission"], p["date_ca"],
                        " | ".join(l["titulaire"] for l in lots if l["titulaire"]),
                        sum(l["montant_ttc"] or 0 for l in lots if not l["infructueux"])])
        return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=procedures.csv"})

    @app.get("/sauvegarde")
    def sauvegarde(request: Request):
        u = exiger(request, "gerer_utilisateurs")
        chemin = sauvegarder()
        db.journaliser(u["login"], "sauvegarde", "", "", fichier=str(chemin))
        return retour(request, "/utilisateurs", "Sauvegarde creee : %s" % chemin)

    return app


def sauvegarder():
    """Copie coherente de la base (API de sauvegarde SQLite) ; conserve les 30 dernieres."""
    import sqlite3
    dossier = config.DONNEES / "sauvegardes"
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / ("afi_%s.db" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    dest = sqlite3.connect(cible)
    db.connexion().backup(dest)
    dest.close()
    for ancien in sorted(dossier.glob("afi_*.db"))[:-30]:
        ancien.unlink()
    return cible


def taches_de_fond():
    """Sauvegarde quotidienne et releve de veille chaque jour ouvrable."""
    while True:
        try:
            dossier = config.DONNEES / "sauvegardes"
            if not any(f.name.startswith("afi_%s" % datetime.date.today().strftime("%Y%m%d")) for f in dossier.glob("afi_*.db")):
                sauvegarder()
            if veille.a_faire_aujourdhui():
                veille.releve("automatique")
            if notifications.a_faire_aujourdhui():
                notifications.envoyer_recapitulatifs("automatique")
        except Exception as e:
            db.journaliser("systeme", "erreur tache de fond", "", "", erreur=str(e)[:300])
        time.sleep(900)
