# Dossier d'architecture : Agent IA des marchés publics de l'AFI

> **Mise à jour du 29/11/2026** : la version de référence, avec les schémas, est `Architecture_Agent_IA_AFI.pdf`
> (assistant unique Zayd, modèle de secours Groq, simulation TUNEPS et portail simulé, espace des commissions). Ce fichier
> reste utile pour le modèle de données (section 6) ; les sections 1 et 3 décrivent encore trois assistants, remplacés
> depuis par Zayd seul.

Version du 27/11/2026. Livrable T0.2 / LIV-01, à relire par l'AFI. Le modèle de données (section 6) est généré à partir
de la base par `outils/architecture.py`.

## 1. Vue d'ensemble

Une application web interne unique (un agent, quatre modules : passation, exécution, juridique, pilotage ; trois
assistants : passation, exécution, juridique), en arabe et en français, accessible par navigateur sur ordinateur,
tablette et téléphone.

```
 Navigateur (AR / FR)
        |  HTTP (HTTPS derrière le serveur de l'AFI en production)
 +------v--------------------------------------------------------------+
 | FastAPI / Starlette : pages Jinja, sessions signées, droits, CSRF    |
 |  web.py, extensions.py, extensions2.py                               |
 +----+-----------+-------------+--------------+--------------+--------+
      |           |             |              |              |
  Moteur de    Contrôles    Référentiel    Assistant      Connecteurs
  règles       (dossiers,   (FTS5, versions, (Gemini +      (TUNEPS import,
  (délais,     séances,     dépôts, OCR     outils, filtre  API lecture,
  seuils,      évaluation,  Tesseract)      de non-fuite)   finance, veille)
  pénalités)   parcours)
      |           |             |              |              |
 +----v-----------v-------------v--------------v--------------v--------+
 | SQLite (WAL) : %LOCALAPPDATA%\afi-agent\donnees\afi.db             |
 | Pièces chiffrées (Fernet) : donnees\pieces ; clé : cle_pieces.key   |
 | Sauvegardes quotidiennes : donnees\sauvegardes (30)                 |
 +--------------------------------------------------------------------+
        |                                   |
 Corpus juridique (corpus/, OneDrive)   Service externe : Gemini (HTTPS),
 textes, OCR, manifeste                 portail marchespublics.gov.tn
```

## 2. Principes de conception

| Principe | Mise en œuvre |
|---|---|
| Aucune décision automatique (BF18) | Aucune route ni tâche ne modifie une décision ; données externes en propositions ; test `test_aucune_action_reservee_automatique` |
| Calcul déterministe | `calendrier.py`, `regles.py`, `moteur.py` ; le modèle appelle ces fonctions comme outils |
| Règles modifiables sans développement (TEC-08) | Tables `regles`, `seuils`, `etapes_parcours`, `parametres`, `jours_feries`, `versions_articles` éditables à l'écran, historisées, validées |
| Hiérarchie des sources | Nature et rang de chaque document ; contradictions signalées (`coherence.py`) ; note contraire bloquée |
| Traçabilité | Journal protégé par triggers ; historiques des règles, des échéances, des saisies d'évaluation, des envois |
| Confidentialité | Rôles ; pièces chiffrées ; filtre de non-fuite avant le modèle externe ; API sans données confidentielles |

## 3. Modules applicatifs

| Module | Rôle |
|---|---|
| `config.py` | Chemins, environnement (production, test, formation), lecture du `.env` sans affichage |
| `db.py` | Schéma, migrations automatiques, accès, journal |
| `auth.py` | Comptes (PBKDF2), rôles, droits |
| `calendrier.py` | Jours calendaires et ouvrables, fériés, date de référence |
| `regles.py` | Délais (annexe 2), seuils (art. 5, 50, 164), organes, pénalités |
| `moteur.py` | Échéances, alertes, retard d'exécution, situation à une date |
| `controles.py` | Pièces attendues, clauses (art. 29, 30, 31, 54, 57, 171), dates, séances, parcours |
| `evaluation.py` | Vérifications administratives, techniques et financières ; comparatif ; projet de rapport |
| `programmation.py` | Besoin, procédure proposée, fractionnement, rétroplanning |
| `coherence.py` | Contradictions, versions des articles |
| `referentiel.py`, `textes.py` | Indexation par article, recherche bilingue et dialectale, dépôt, extraction (PDF, Word, Excel, web, scans) |
| `assistant.py`, `confidentialite.py` | Gemini avec outils, citations vérifiées, filtre de non-fuite |
| `pieces.py` | Pièces jointes chiffrées |
| `notifications.py` | Récapitulatifs quotidiens (courriel, application) |
| `scenarios.py`, `pilotage.py` | Scénarios et indicateurs de la Direction Générale |
| `finance.py`, `connecteurs.py`, `veille.py` | Rapprochement financier, TUNEPS, API, veille du portail |
| `import_excel.py` | Import répétable du suivi et du plan, anomalies |
| `documents.py` | Projets de documents AR/FR |

## 4. Flux principaux

1. **Import** : fichiers Excel de l'AFI → `import_excel` → procédures, lots, plan, anomalies.
2. **Saisie** : agents habilités → fiches → journal → recalcul immédiat des échéances (aucune donnée de calcul stockée).
3. **Alertes** : tâche de fond toutes les 15 minutes → sauvegarde quotidienne, veille et récapitulatif (jours ouvrables).
4. **Assistant** : question → filtre de non-fuite → Gemini → appels d'outils (recherche, calculs, données non confidentielles) → citations vérifiées → journal.
5. **Veille** : portail national → nouveautés et retraits → validation par le juriste → dépôt au référentiel.
6. **Référentiel** : dépôt → extraction et OCR local → indexation → inactif jusqu'à validation.

## 5. Sécurité

Voir `POLITIQUE_DONNEES.md` et `RECETTE.md` (section 5). En résumé : sessions de 12 h renouvelées à la connexion,
verrouillage après 5 échecs, refus des requêtes d'une autre origine, en-têtes CSP et anti-cadre, schéma de l'API non
publié, pièces chiffrées avec intégrité vérifiée, journal immuable, dépendances sans vulnérabilité connue (pip-audit).

## 6. Modèle de données

- **anomalies** : id, import_id, fichier, feuille, ligne, colonne, gravite, message, valeur, traite
- **assistant_journal** : id, date, utilisateur, question, reponse, sources, outils, modele, duree, envoi_filtre
- **avancements** : id, marche_id, date, physique_pct, financier_pct, prevu_pct, commentaire
- **avenants** : id, marche_id, numero, objet, montant, delai_supplementaire_jours, avis_requis, date_avis, avis, date_signature, notes
- **besoins** : id, objet, service, nature, estimation_ttc, lots, date_besoin, delai_execution_jours, justification, proposition, statut, plan_ligne_id, procedure_id, cree_par, cree_le
- **commissions** : id, nom, type, fondement, decision_creation, membres, notes
- **connexions_echecs** : login, date
- **correspondances** : id, marche_id, procedure_id, date, sens, correspondant, objet, reponse_attendue_le, repondu_le, piece
- **criteres** : id, procedure_id, libelle, type, ponderation, seuil, cree_le, cree_par
- **decomptes** : id, marche_id, numero, type, date_depot, date_constatation, montant, penalites_indiquees, date_motifs, date_mandatement, date_ordre_paiement, date_paiement, statut, notes
- **documents** : id, titre, categorie, nature, rang, langue, url, editeur, fichier, sha256, date_collecte, date_verification, statut, validation, reference, date_texte, date_effet, remplace_par, modifie_par, notes, qualite_texte, date_fin, depose_par, relecture
- **echeances_historique** : id, objet, objet_id, code, ancienne, nouvelle, motif, date, utilisateur
- **etapes_parcours** : code, type_procedure, ordre, libelle, libelle_ar, categorie, source, article, piece, controle, statut, actif, valide_par, valide_le
- **evenements** : id, procedure_id, marche_id, type, date, piece, commentaire, saisi_par, saisi_le, valide_par, valide_le
- **finance_lignes** : id, import_id, reference, libelle, engage, paye, date, marche_id
- **garanties** : id, marche_id, procedure_id, type, montant, banque, reference, date_emission, date_echeance, date_mainlevee, statut, notes
- **imports** : id, date, utilisateur, fichier, sha256, resume
- **intervenants** : id, marche_id, nom, role, contact, notes
- **journal** : id, date, utilisateur, action, objet, objet_id, details
- **jours_feries** : date, libelle, statut
- **lots** : id, procedure_id, numero, intitule, titulaire, montant_ttc, infructueux, date_soumission_commission, avis_commission, date_signature, date_enregistrement, date_notification, source
- **marches** : id, reference, objet, procedure_id, lot_id, titulaire, nature, montant_ht, montant_ttc, delai_jours, ccag, penalite_fraction, penalite_plafond_pct, penalite_base, date_signature, date_enregistrement, date_notification, date_reception_provisoire, date_reception_definitive, date_depot_reglement, date_dossier_reglement_complet, date_reglement_definitif, avancement_physique, statut, projet_id, notes, cree_le
- **membres_commission** : id, commission_id, nom, qualite, fonction, suppleant, decision, actif
- **notes_internes** : id, reference, date, auteur, objet, texte, regles_liees, statut, valide_par, valide_le, duree_proposee, unite, conflit
- **notifications** : id, date, destinataire, adresse, canal, sujet, contenu, nb_alertes, statut, erreur
- **offres** : id, procedure_id, lot_numero, soumissionnaire, mode_depot, date_depot, montant_lu, montant_corrige, note_technique, pieces_manquantes, observations, confidentiel, pieces_admin, conformite_technique, motif_technique, decision, motif_decision, decision_par
- **ordres_service** : id, marche_id, numero, type, date, objet, piece
- **parametres** : cle, valeur, libelle
- **passages** : id, document_id, page, article, texte, origine
- **pieces** : id, objet, objet_id, type_piece, nom, mime, taille, sha256, confidentiel, fichier, depose_par, depose_le, notes
- **plan_lignes** : id, annee, type, numero, objet, estimation_kdt, delai_jours, mode, procedure, financement, d_cahier, d_annonce, d_ouverture, d_commission_achats, d_transmission_cm, d_reponse_cm, d_publication, d_notification, d_demarrage, projet_id, source
- **points_a_confirmer** : code, sujet, question, impact, responsable, etat, reponse, piece, traite_par, traite_le
- **procedures** : id, reference, numero, annee, objet, nature, type_procedure, forme, estimation_ttc, delai_execution_jours, validite_offres_jours, plan_ligne_id, non_programme, projet_id, date_plan, date_cahier, date_insertion_tuneps, date_limite_offres, date_ouverture, date_envoi_evaluation, date_rapport_evaluation, commission_controle, num_commission, date_soumission_commission, date_dossier_complet, date_avis_commission, avis_commission, num_ca, date_ca, avis_ca, date_publication_resultats, statut, progression, notes, source, cree_le, modifie_le, urgence, cautionnement_provisoire, date_publication_presse, methodologie_publiee
- **projets** : id, nom, gouvernorat, notes
- **projets_documents** : id, procedure_id, marche_id, type, titre, contenu, cree_par, cree_le, statut
- **propositions_externes** : id, source, date, procedure_id, champ, valeur_actuelle, valeur_proposee, reference, statut, traite_par, traite_le
- **questions_onmp** : id, question, faits, theme, procedure_concernee, reference, date_depot, preuve_depot, statut, reponse, date_reponse, portee, source, lien
- **regles** : code, libelle, libelle_ar, phase, categorie, source, article, version, declencheur, piece, duree, unite, sens, report_ferie, responsable, rappel_jours, escalade, date_effet, statut, actif, valide_par, valide_le, commentaire, modifie_le, regle_superieure
- **regles_historique** : id, code, date, utilisateur, avant, apres, motif
- **relectures** : id, document_id, page, etat, corrections, relu_par, relu_le
- **saisies_evaluation** : id, offre_id, critere_id, valeur, appreciation, observation, saisi_par, saisi_le
- **scenarios** : id, titre, type, procedure_id, marche_id, projet_id, hypotheses, resultat, cree_par, cree_le
- **seances** : id, commission_id, procedure_id, date, objet, convocation_le, quorum_atteint, president_present, pv, notes, type, nb_membres, membres_presents, presents, heure
- **seuils** : id, type, nature, libelle, minimum, maximum, organe, source, article, statut, date_effet
- **signalements** : id, date, utilisateur, assistant_id, commentaire, statut, correction, traite_par, traite_le
- **soumissionnaires** : id, nom, identifiant_fiscal, adresse, type, notes
- **suivi_etapes** : id, procedure_id, etape_code, fait_le, piece, conforme, commentaire, saisi_par, saisi_le
- **utilisateurs** : id, login, nom, role, direction, mot_de_passe, langue, actif, cree_le, email, recevoir_alertes
- **veille_nouveautes** : id, releve_id, source, titre, url, detecte_le, categorie, resume, incidence, statut, decision, motif, traite_par, traite_le
- **veille_releves** : id, date, resume, details, declenche_par
- **veille_sources** : id, nom, url, rubrique, empreinte, liens, derniere_verification, statut
- **versions_articles** : id, texte, article, paragraphe, document_id, date_debut, date_fin, resume, extrait, source, statut

## 7. Rôles

- **admin** (Administrateur technique) : voir, importer, gerer_utilisateurs, assistant, voir_journal
- **juridique** (Administrateur juridique) : voir, voir_confidentiel, valider_regles, gerer_referentiel, assistant, voir_journal
- **marches** (Service des marches) : voir, voir_confidentiel, saisir_passation, saisir_execution, saisir_finance, gerer_referentiel, importer, assistant
- **commission** (Membre ou secretariat de commission) : voir, voir_confidentiel, saisir_passation, assistant
- **technique** (Direction technique) : voir, saisir_execution, assistant
- **financier** (Direction financiere) : voir, saisir_execution, saisir_finance, assistant
- **dg** (Direction Generale) : voir, voir_confidentiel, assistant, voir_journal
- **lecteur** (Consultation seule) : voir, assistant

## 8. Environnements et exploitation

| Environnement | Données | Lancement |
|---|---|---|
| Production | `donnees\afi.db` | `Lancer l'application.bat` (port 8000) |
| Test | copie anonymisée `donnees_test` | `outils\anonymiser.py test` puis `--env test` (port 8001) |
| Formation | copie anonymisée `donnees_formation` | `outils\anonymiser.py formation` puis `--env formation` |

Installation sur serveur : `INSTALLATION_SERVEUR.md`. Contrôles : `outils\recette.py`.

## 9. Choix techniques et justification

| Choix | Pourquoi | Alternative écartée |
|---|---|---|
| Modèle de langage (Gemini) **pour comprendre et rédiger**, moteur de règles **pour calculer** | Un délai, un seuil ou une pénalité faux engage l'AFI : ils sont calculés par du code testé (`regles.py`, `moteur.py`), que le modèle appelle comme outils. Le modèle comprend la demande (français, arabe, anglais, dialecte, arabizi), choisit les outils et rédige. | Laisser le modèle calculer : erreurs non reproductibles, invérifiables |
| Recherche documentaire **découpée par article** (SQLite FTS5) avec citations [Sx] vérifiées | Chaque affirmation renvoie à l'article exact ; les références inventées sont retirées automatiquement | Base vectorielle seule : moins précise sur les numéros d'articles, dépendance supplémentaire |
| Glossaire dialectal et arabizi + normalisation arabe | Les agents écrivent en tunisien ; la recherche relie « قداش », « 9adech » aux termes du décret | Traduction systématique par le modèle : coût et latence à chaque requête |
| Filtre de non-fuite avant tout envoi externe | La version gratuite du modèle peut exploiter les données : noms de soumissionnaires et montants d'offres sont masqués | Envoi brut |
| FastAPI + Jinja + SQLite, sans framework JavaScript | Un poste ou un petit serveur suffit ; pages accessibles sans installation ; sauvegarde = un fichier | Architecture micro-services : disproportionnée pour l'AFI |
| Dictée vocale par le navigateur (Web Speech) | Aucun composant à installer ; le texte dicté est relu avant envoi | Moteur de transcription local : lourd à installer et à maintenir |
| Pièces chiffrées (Fernet), journal immuable (triggers) | Confidentialité des offres et traçabilité exigées par le cahier des charges | Fichiers en clair |

## 10. Extensibilité : ajouter un assistant ou un service

L'application est un agent unique dont les capacités sont des **outils** déclarés dans `assistant.py` et des
**modules métier** indépendants. Pour couvrir un nouveau processus (par exemple le foncier, la gestion des
réclamations ou les ressources humaines) :

1. **Module métier** : créer `afi/<processus>.py` avec des fonctions déterministes testables (calculs, contrôles,
   lecture des données). Exemple récent : `scenarios.analyse_avancement` (avancement d'un marché).
2. **Données** : ajouter les tables dans `db.SCHEMA` (ou une migration dans `db.MIGRATIONS`, appliquée automatiquement
   au démarrage) ; les règles paramétrables vont dans `regles`/`parametres`, modifiables à l'écran.
3. **Outil de l'assistant** : déclarer l'outil dans `OUTILS` (nom, description, paramètres) et la méthode `o_<nom>`
   dans `Session` ; ajouter une ligne dans la consigne (section F) pour dire quand l'utiliser.
4. **Documents de référence** : déposer les textes du processus au référentiel (page Référentiel → Déposer) ; ils
   deviennent cherchables et citables après validation.
5. **Écrans** : ajouter les routes dans un fichier `extensions<N>.py` installé par `web.py`, les gabarits dans
   `templates/` et un lien dans le groupe adéquat de la barre latérale (`base.html`) ; les droits dans `auth.DROITS`.
6. **Tests** : un test par règle dans `app/tests/`, et les questions du processus dans `tests/jeu_questions.csv` pour
   mesurer la recherche (`outils/evaluer_recherche.py`) et l'assistant (`outils/evaluer_jury.py`).

Un assistant « spécialisé » distinct n'est qu'une consigne et une sélection d'outils : la fonction
`assistant.repondre` peut recevoir une autre consigne et une autre liste d'outils sans modifier le reste.
