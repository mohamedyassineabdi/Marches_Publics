"""Routes de la simulation TUNEPS (donnees fictives, isolees des procedures reelles)."""
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from . import auth
from . import calendrier as cal
from . import db, regles
from . import simulation as sim


# Qui peut faire quoi dans la simulation, comme dans la realite (decret 2014-1039).
DROITS_ETAPES = {"offres": "saisir_passation", "ajouter": "saisir_passation", "seance": "saisir_passation",
                 "delai": "saisir_passation", "precisions": "saisir_passation", "decider": "saisir_passation",
                 "rapport": "saisir_passation", "avis": "saisir_passation",
                 "resultat": "signer_marche", "signer": "signer_marche", "notifier": "signer_marche"}
MOTIFS_ETAPES = {
    "saisir_passation": "Réservé aux commissions et à leur secrétariat (service des marchés) : ouverture, évaluation et "
                        "propositions (art. 51, 58 à 67).",
    "signer_marche": "Réservé à l'acheteur public (Direction Générale) : publication du résultat, signature et "
                     "notification du marché (art. 73 et 74).",
}


def installer(app, page, exiger, retour):

    def voit_tout(u):
        return u["role"] in ("admin", "marches", "juridique", "dg")

    def charger(u, sid):
        try:
            s = sim.charger(sid)
        except sim.Refus:
            raise HTTPException(404, "Simulation introuvable")
        if s["cree_par"] != u["login"] and not voit_tout(u):
            raise HTTPException(403, "Simulation d'un autre utilisateur.")
        return s

    # ------------------------------------------------------------ portail simule (site distinct de l'application)
    def comptes(tous):
        from . import portail
        return {k: sum(1 for a in tous if a["etat"] == k or (k == "attribue" and a["etat"] == "attribue_partiel"))
                for k in portail.ETATS}

    @app.get("/portail", response_class=HTMLResponse)
    def portail_accueil(request: Request, q: str = "", etat: str = "", nature: str = "", mode: str = "", tout: str = ""):
        from . import portail
        u = exiger(request, "assistant")
        tous = portail.avis(u)
        liste = portail.filtrer(tous, q, etat, nature, mode)
        accueil = not (q or etat or nature or mode or tout)
        recents = {m: portail.filtrer(tous, mode=m)[:5] for m in portail.MODES} if accueil else {}
        du_mode = portail.filtrer(tous, mode=mode)  # compteurs des onglets, dans le mode de passation choisi
        return page(request, "portail_liste.html", _u=u, liste=liste, q=q, etat=etat, nature=nature, mode=mode,
                    ETATS=portail.ETATS, MODES=portail.MODES, compte=comptes(tous), total=len(tous), accueil=accueil,
                    recents=recents, stats=portail.statistiques(tous), onglets=comptes(du_mode), total_mode=len(du_mode), ACHETEUR=portail.ACHETEUR, HEURE=portail.HEURE)

    @app.get("/portail/avis/{ident}", response_class=HTMLResponse)
    def portail_avis(request: Request, ident: str):
        from . import portail
        u = exiger(request, "assistant")
        a = portail.un_avis(ident, u)
        if not a:
            raise HTTPException(404, "Avis introuvable")
        lots = sorted({o["lot"] for o in a["offres"]})
        tous = portail.avis(u)
        return page(request, "portail_avis.html", _u=u, a=a, lots=lots, ACHETEUR=portail.ACHETEUR, HEURE=portail.HEURE,
                    ETATS=portail.ETATS, compte=comptes(tous), total=len(tous), stats=portail.statistiques(tous))

    @app.get("/simulation", response_class=HTMLResponse)
    def simulation_liste(request: Request):
        u = exiger(request, "assistant")
        if voit_tout(u):
            sims = db.lignes("SELECT * FROM sim_procedures ORDER BY id DESC")
        else:
            sims = db.lignes("SELECT * FROM sim_procedures WHERE cree_par=? ORDER BY id DESC", u["login"])
        return page(request, "simulation_liste.html", _u=u, sims=sims, ETAPES=sim.LIBELLES_ETAPES, TYPES=sim.TYPES,
                    reference=sim.reference)

    @app.get("/simulation/nouvelle", response_class=HTMLResponse)
    def simulation_nouvelle(request: Request, objet: str = "", montant: str = "", nature: str = "", lots: str = "1",
                            quantite: str = "", prix: str = ""):
        u = exiger(request, "assistant")
        v = {"objet": objet, "montant": montant, "nature": nature or (regles.deduire_nature(objet) if objet else ""),
             "lots": lots or "1", "quantite": quantite, "prix": prix, "date_publication": cal.aujourdhui().isoformat(),
             "validite": "60"}
        return page(request, "simulation_nouvelle.html", _u=u, v=v, NATURES=regles.NATURES)

    def nombre(x):
        x = (x or "").replace(" ", "").replace(" ", "").replace(",", ".")
        return float(x) if x else None

    @app.post("/simulation/nouvelle")
    async def simulation_creer(request: Request):
        u = exiger(request, "publier_avis")  # art. 53 : publication pour l'acheteur public
        f = await request.form()
        try:
            sid = sim.creer(f.get("objet"), u["login"], montant_ttc=nombre(f.get("montant")),
                            quantite=nombre(f.get("quantite")), prix_unitaire_ttc=nombre(f.get("prix")),
                            nature=f.get("nature") or None, lots=int(f.get("lots") or 1), urgence=bool(f.get("urgence")),
                            motif_urgence=f.get("motif_urgence", ""), validite_jours=int(f.get("validite") or 60),
                            date_publication=f.get("date_publication") or None)
        except (sim.Refus, ValueError) as e:
            return retour(request, "/simulation/nouvelle?objet=%s" % (f.get("objet") or ""), str(e))
        return retour(request, "/simulation/%d" % sid, "Avis publié sur TUNEPS (simulation).")

    @app.get("/simulation/{sid}", response_class=HTMLResponse)
    def simulation_fiche(request: Request, sid: int, onglet: str = ""):
        u = exiger(request, "assistant")
        s = charger(u, sid)
        os_ = sim.offres(sid)
        controles_offres = {o["id"]: sim.recevabilite(s, o) for o in os_}
        syn = sim.synthese(s) if os_ and s["etape"] != "publiee" else []
        financier = {f["offre"]["id"]: f for x in syn for f in x["offres"]}
        defaut = {"publiee": "avis", "offres_recues": "offres", "ouverture": "evaluation", "rapport": "attribution",
                  "avis": "attribution", "attribuee": "attribution", "signee": "attribution", "notifiee": "chronologie"}
        jours, article, hyp = sim.delai_publicite(s["type_procedure"], s["urgence"])
        conv_defaut, _ = cal.decaler(s["date_limite"], 5, "ouvrables", "avant")
        sig_mini = cal.decaler(s["date_publication_resultat"], 5, "ouvrables", "apres")[0] if s["date_publication_resultat"] else None
        return page(request, "simulation.html", _u=u, s=s, offres=os_, MOTIFS=MOTIFS_ETAPES, ctrl=controles_offres, financier=financier,
                    syn=syn, onglet=onglet or defaut.get(s["etape"], "avis"), avis_fr=sim.avis(s), avis_ar=sim.avis(s, True),
                    reference=sim.reference(s), TYPES=sim.TYPES, ETAPES=sim.ETAPES, LIB_ETAPES=sim.LIBELLES_ETAPES,
                    ordre=[e for e, _ in sim.ETAPES].index(s["etape"]), chrono=sim.chronologie(sid),
                    constats_seance=sim.controles_seance(s), article_publicite=article, hypothese_publicite=hyp,
                    commission=sim.commission_controle(s), type_commission=sim.type_commission(s),
                    conv_defaut=conv_defaut, sig_mini=sig_mini, validite_fin=sim.validite_jusquau(s),
                    rapport=sim.projet_rapport(s) if s["date_rapport"] else "", ANOMALIES=sim.LIBELLES_ANOMALIES,
                    NATURES=regles.NATURES, PIECES=sim.controles.PIECES_OFFRE,
                    oab={o["id"]: sim.anormalement_basse(s, o["id"]) for o in os_} if syn else {})

    @app.post("/simulation/{sid}/action")
    async def simulation_action(request: Request, sid: int):
        u = exiger(request, "assistant")
        s = charger(u, sid)
        f = await request.form()
        a = f.get("action")
        droit = DROITS_ETAPES.get(a)
        if a == "supprimer":
            if s["cree_par"] != u["login"] and not auth.peut(u, "lancer_procedure"):
                raise HTTPException(403, "Seul l'auteur de la simulation ou le service des marchés peut la supprimer.")
        elif droit and not auth.peut(u, droit):
            raise HTTPException(403, MOTIFS_ETAPES[droit])
        onglet = {"offres": "offres", "ajouter": "offres", "seance": "ouverture", "delai": "evaluation",
                  "precisions": "evaluation", "decider": "evaluation", "rapport": "evaluation", "avis": "attribution",
                  "resultat": "attribution", "signer": "attribution", "notifier": "attribution"}.get(a, "")
        try:
            if a == "offres":
                sim.generer_offres(sid, u["login"])
            elif a == "ajouter":
                sim.ajouter_offre(sid, dict(f), u["login"])
            elif a == "seance":
                sim.seance(sid, f.get("convocation"), int(f.get("nb_membres") or 0), int(f.get("presents") or 0),
                           bool(f.get("president")), u["login"])
            elif a == "delai":
                sim.accorder_delai(sid, f.get("offre"), f.get("jours"), u["login"])
            elif a == "precisions":
                sim.demander_precisions(sid, f.get("offre"), u["login"])
            elif a == "decider":
                sim.decider(sid, f.get("offre"), f.get("decision"), f.get("motif"), u["login"])
            elif a == "rapport":
                sim.etablir_rapport(sid, f.get("date"), u["login"])
            elif a == "avis":
                sim.enregistrer_avis(sid, f.get("date"), f.get("avis"), u["login"])
            elif a == "resultat":
                sim.publier_resultat(sid, f.get("offre"), f.get("date"), u["login"])
            elif a == "signer":
                sim.signer(sid, f.get("date"), u["login"])
            elif a == "notifier":
                sim.notifier(sid, f.get("date"), u["login"])
            elif a == "supprimer":
                sim.supprimer(sid, u["login"])
                return retour(request, "/simulation", "Simulation supprimée.")
            else:
                raise sim.Refus("Action inconnue.")
        except (sim.Refus, ValueError) as e:
            return retour(request, "/simulation/%d?onglet=%s" % (s["id"], onglet), "Refusé : %s" % e)
        return retour(request, "/simulation/%d?onglet=%s" % (s["id"], onglet), "Étape enregistrée (simulation).")
