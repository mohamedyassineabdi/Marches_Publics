# Agent IA des marchés publics de l'AFI : guide

Version 3 du 27/11/2026. Application web interne en arabe et en français pour la passation, l'exécution, le référentiel juridique et le pilotage des marchés publics.

Documents associés (racine du projet) : `ARCHITECTURE.md`, `POLITIQUE_DONNEES.md`, `INSTALLATION_SERVEUR.md`, `PROJET_MANUEL_PROCEDURE_SIMPLIFIEE.md` (projet à adopter), `MANUEL_PROCEDURES.md` (parcours de chaque procédure, dont l'art. 51), `CONNECTEURS.md` (TUNEPS, API, finance), `FORMATION.md` (exercices par profil), `RECETTE.md` et `registre_anomalies.csv` (recette technique), `exigences.csv` (avancement par exigence).

## 1. Démarrer

1. Double-cliquer sur **Lancer l'application.bat** (dossier du projet). Une fenêtre noire s'ouvre : la laisser ouverte.
2. Ouvrir http://localhost:8000.
3. Première connexion : compte `admin`, mot de passe dans `%LOCALAPPDATA%\afi-agent\donnees\premier_mot_de_passe.txt`. Le changer aussitôt (« Mon compte »), puis supprimer ce fichier.
4. Créer les comptes (menu « Utilisateurs »), dont au moins un **administrateur juridique**, avec leur adresse électronique pour les alertes.

Accès depuis d'autres postes : `Lancer l'application.bat --reseau`, puis `http://<adresse-du-poste>:8000`, sur un réseau interne de confiance seulement (section 7).

## 2. Ce que fait l'application

| Menu | Usage | Exigences |
|---|---|---|
| Tableau de bord | Indicateurs définis et cliquables, procédures par étape, plan contre réel, alertes, projets | BF16, CBF 3.4 |
| Plan annuel | Lignes du plan, dates prévues, contrôle du seuil, rattachement aux procédures | CBF 3.1 |
| Procédures | Fiche : échéances calculées, organes, seuil, lots, événements, critères figés, offres confidentielles, pièces jointes chiffrées, projets de documents | BF04-BF11 |
| Contrôle du dossier (depuis la fiche) | Parcours propre au type de procédure (dont art. 51), pièces attendues, mentions et clauses (art. 29, 30, 31, 54, 57, 171), dates (art. 53, 54, 57, 58, 74), séances | BF06, BF07, T6.2, T6.3 |
| Marchés | Ordres de service, décomptes, avenants, garanties, avancement, intervenants, correspondances, retard, pénalités, pièces | BF12-BF15 |
| Alertes / échéancier | Échéances dépassées, du jour, imminentes, escalade, avec le détail du calcul | CC VI |
| Assistant | Questions en français, arabe, anglais, tunisien ou arabizi, au clavier ou dictées (bouton « Dicter », Edge ou Chrome) ; réponses sourcées [S1]…, calculs par le moteur, version d'un article à la date des faits ; demande de précisions si la demande est incomplète ; refus poli hors périmètre ; mémoire des objets consultés (« ce même marché ») ; tableaux sur demande ; analyse d'un document joint (PDF, Word, Excel, image) avec contrôles du décret ; préparation d'un marché, analyse d'avancement (% réalisé / % du délai), marchés critiques pour la DG | BF01-BF03 |
| Référentiel | 90 documents qualifiés, recherche bilingue et dialectale, **dépôt de documents** (PDF, Word, Excel, web, scans) | BF17, T1.6, T1.7 |
| Outils | Seuil et organes, pénalités, calcul de délai | BF04, BF05, BF14 |
| Règles et délais | Délais modifiables sans développement, seuils, paramètres, fériés, validation | Annexe 2 |
| Évaluation assistée (depuis la fiche, rôles habilités) | Pièces de l'art. 56, conformité technique, notes pondérées, contrôle des calculs, offres anormalement basses (art. 65), décision motivée de la commission, projet de rapport (art. 67) | T6.4, BF09 |
| Plus → Besoins et programmation | Besoin, procédure proposée, fractionnement (art. 9), rétroplanning, inscription au plan | T6.1 |
| Marchés → Espace des commissions | Missions de chaque commission par procédure (ouverture, évaluation, contrôle, approbation) : livrable attendu, échéance et fondement (art. 58, 72…), état calculé (en attente, à faire, en cours, bloquée, en retard, remis), avancement et blocage déclarés avec historique, dépôt du livrable signé qui reporte la date dans la fiche de la procédure. Rattachement depuis la fiche procédure (« Commissions chargées », proposition automatique). Membres liés à leur compte (fiche commission, colonne « Compte ») : « Mes tâches », alertes dans la cloche et le récapitulatif quotidien ; retards et blocages au service des marchés ; escalade à la DG au-delà du paramètre escalade_jours. L'assistant lit ce suivi (outil suivi_commissions), sans accès aux offres ni au contenu des rapports | BF08, BF10, T4.4, T4.5 |
| Marchés → Portail simulé (s'ouvre dans un nouvel onglet, /portail) | Site distinct de l'application, sans sa barre latérale : liste des avis (recherche, filtres par état et nature), fiche de chaque avis (données, historique, offres reçues après ouverture avec contrôles de recevabilité et constats financiers calculés, décisions, résultat). Dix avis de démonstration illustrent chacun un cas : offres scellées avant ouverture, six anomalies à repérer, prix anormalement bas (art. 65), dispense de cautionnement des bureaux d'études (art. 57), procédure infructueuse et annulation (art. 69), urgence (art. 53), report de la date limite, allotissement, validité dépassée (art. 54). Les simulations créées dans l'application y apparaissent aussi | Formation |
| Marchés → Simulation TUNEPS | Exercice de passation sans accès à TUNEPS : avis publié (simulation), 7 offres d'entreprises fictives dont 6 avec une anomalie (retard, cautionnement absent, pièce manquante, prix anormalement bas, erreur de calcul, validité courte), séance d'ouverture (art. 51 ou 58), délai art. 60, précisions art. 65, décisions motivées, projet de rapport (art. 67), avis de la commission de contrôle (art. 72), résultat (art. 73), signature après 5 jours ouvrables et notification (art. 74). Ouverte depuis le bouton « Simuler la publication sur TUNEPS » sous une réponse de l'assistant. Données isolées : absentes du tableau de bord, des alertes et de l'API | T6.1 à T6.5 (formation) |
| Plus → Commissions | Membres, décisions, séances, convocation et quorum contrôlés | T2.6, T4.4, T4.5 |
| Plus → Calendrier des commissions | Séances, échéances des commissions, fériés, responsables | DON-04 |
| Plus → Entreprises | Annuaire et fiche par entreprise : lots, marchés, retards, correspondances | T2.6, T7.9 |
| Plus → Parcours et manuel art. 51 | Étapes de chaque type de procédure, modifiables et validables | T4.2, T6.3, PS-07 |
| Plus → Cohérence et versions | Contradictions (notes, règles, seuils, sources) ; version d'un article à une date | T3.9, annexe 3 |
| Plus → Historique | Situation des alertes à une date passée, recalculs, modifications de règles, validations | T3.3, REC-08 |
| Plus → Scénarios DG | Retard d'une procédure, glissement d'un marché, relance, hypothèses affichées | T7.10 |
| Plus → Rapprochement financier | Import de l'export financier, écarts listés | T7.11 |
| Plus → Alertes par courriel | Récapitulatif quotidien par rôle, historique des envois, serveur SMTP | T4.7 |
| Plus → Connecteurs et API | Import TUNEPS en propositions, API JSON en lecture seule | T8.3, T8.4 |
| Plus → Relecture des transcriptions | Pages OCR à relire, priorité Tesseract, suivi de la relecture | T1.1 |
| Plus → Points à confirmer | Registre de 20 points attendus de l'AFI, responsable, état, réponse | T0.4 |
| Plus → Droits et classification | Matrice des droits par rôle, classes de données | T0.3 |
| Questions ONMP, Veille, Import Excel, Journal | Questions et réponses, veille du portail, import répétable, journal non modifiable | Annexe 1, CBF 4, CC XI |

## 3. Règles de fonctionnement

- **Aucune décision automatique.** L'application n'attribue, n'élimine, n'approuve, ne signe, ne notifie ni ne paie (BF18). Les données venues de TUNEPS restent des propositions jusqu'à validation.
- **Calculs déterministes** par le moteur de règles ; l'assistant appelle ce moteur.
- **Toutes les règles et étapes sont « non validées »** tant que l'administrateur juridique ne les a pas confirmées ; toute modification les repasse à revalider.
- **Délai interne de 15 jours** inactif sans note de la DG validée et liée à `EVAL_RAPPORT`.
- **Note interne contraire à un texte supérieur : bloquée** (ex. une note fixant 30 jours pour l'avis de la commission, contre 20 jours à l'art. 72).
- **Document déposé** : inactif pour l'assistant et sans effet sur les règles tant qu'il n'est pas validé. Les formules d'instruction cachées dans un document sont signalées et traitées comme données.
- **Critères d'évaluation figés** à la date limite ; **projets de documents** marqués « projet à valider ».
- **Confidentialité** : offres et pièces confidentielles réservées aux rôles habilités, jamais transmises à l'assistant ni à l'API. Avant chaque envoi au modèle externe, les noms des soumissionnaires non attributaires et les montants des offres sont masqués (filtre de non-fuite, journalisé).
- **Évaluation** : aucune offre n'est écartée sans motif écrit de la commission ; l'indicateur d'offre anormalement basse (paramètre interne, 20 % par défaut) déclenche seulement une demande de précisions (art. 65).

## 4. Valeurs paramétrées et leur source

Vérifiées sur le texte publié du décret 2014-1039 (JORT n° 22 du 18/03/2014) et du décret 2018-416 (JORT n° 38 du 11/05/2018) :

| Règle | Valeur | Article |
|---|---|---|
| Marché écrit obligatoire (TTC) | travaux 200 000 DT ; informatique 100 000 ; fournitures et services 100 000 ; études 50 000 | Art. 5 |
| Procédure simplifiée (TTC) | travaux 200-500 kDT ; informatique 100-200 ; fournitures et services 100-300 ; études 50-100 | Art. 50 |
| Commission d'achats | au moins 4 membres dont le président, réunion en présence de tous (le guide HAICOP indique la majorité : à confirmer, P-19) | Art. 51 |
| Publicité | 30 jours au moins avant la date limite (15 en urgence), TUNEPS, presse et site | Art. 53 (par. 1 à 3 remplacés en 2018) |
| Validité des offres | 60 jours par défaut, 120 au plus | Art. 54 |
| Cautionnement provisoire | 0,5 % à 1,5 % de l'estimation | Art. 57 |
| Commission d'ouverture | 3 membres ; invitation **3 jours ouvrables** avant ; quorum : majorité dont le président ; séance le jour de la date limite | Art. 58 |
| Avis sur le rapport d'évaluation | 20 jours à compter du dossier complet | Art. 72 et 168 |
| Signature | au plus tôt 5 jours ouvrables après l'avis d'attribution ; notification avant tout commencement | Art. 73 et 74 |
| Constatation, motifs, mandatement, paiement | 8 / 15 ; 15 ; 30 (45) ; 15 jours | Art. 101 à 103 |
| Règlement définitif | 90 jours puis examen en 20 jours | Art. 104 |
| Commission interne de contrôle | jusqu'à 10 M (travaux), 7 M (fournitures et services), 4 M (matériel informatique), 2 M (logiciels), 300 kDT (études) | Art. 164 |
| Transmission aux commissions de contrôle | 3 jours ouvrables avant la réunion | Art. 165 |
| Pénalités | plafond 5 % du montant définitif sauf dérogation du cahier des charges ; taux 1/400 à 1/1000 (note AFI) | Art. 171 |

**À confirmer par le juriste** : le cahier des charges attribue à l'art. 51 l'invitation de la commission d'achats 3 jours ouvrables avant l'ouverture ; ce délai ne figure pas dans le texte initial de l'art. 51 (règle `CONV_ACHATS` marquée « à vérifier »). Validité J60/J90/J120 et rappel J-45 : fichier Excel de l'AFI. Fêtes religieuses 2026-2027 estimées.

## 5. Limites connues

Le registre complet est dans `registre_anomalies.csv`. Principales réserves :

| Limite | Que faire |
|---|---|
| Aucune note DG, manuel de l'art. 51, décision de commission ni dossier réel fourni | Les déposer (Référentiel, Notes, Commissions) puis valider |
| Version consolidée du décret absente (seules les modifications 2018 des art. 53 et 77 sont enregistrées) | Le référent juridique saisit les autres versions |
| Textes arabes issus de la reconnaissance de caractères, non relus | Relire en priorité CCAG et circulaires |
| Recherche : article attendu dans les 5 premiers résultats pour 83 % (fr), 76 % (ar), 66 % (tunisien), glossaire ajusté sur ce jeu | Relire et enrichir le jeu de questions avec des questions nouvelles ; vérifier les sources |
| Gemini gratuit (quotas, données exploitables) | Offre payante ou modèle autorisé ; aucune donnée confidentielle |
| TUNEPS sans API | Import d'export manuel ; demander un accès |
| Hébergement sur un poste | Serveur interne derrière HTTPS ; test d'intrusion |

## 6. Administration et maintenance

- **Données** : `%LOCALAPPDATA%\afi-agent\donnees\afi.db` (hors OneDrive). Sauvegarde quotidienne automatique dans `donnees\sauvegardes` (30 conservées) et bouton « Créer une sauvegarde ». Restaurer : arrêter l'application, remplacer `afi.db`.
- **Clé de chiffrement des pièces** : `donnees\cle_pieces.key`, créée au premier dépôt. **À sauvegarder à part** (sans elle les pièces sont illisibles) ; emplacement modifiable par la variable `AFI_CLE_PIECES`.
- **Mise à jour de la base** : les nouvelles colonnes et tables sont ajoutées automatiquement au démarrage.
- **Environnements séparés** : `python -I outils\anonymiser.py test` (ou `formation`) crée une copie anonymisée ; `Lancer l'application.bat --env test` la lance sur le port 8001 avec un bandeau, sans courriels ni veille.
- **Alertes par courriel** : page Alertes par courriel (administrateur technique) : serveur, port, sécurité, expéditeur ; mot de passe dans `.env` (`SMTP_MOT_DE_PASSE=`). Envoi chaque jour ouvrable à l'heure choisie.
- **Après de nouvelles transcriptions** : « Réindexer le corpus » (Référentiel) ou `--reindexer` ; les documents déposés sont conservés.
- **Tests** : `"%LOCALAPPDATA%\afi-agent\venv\Scripts\python.exe" -m pytest app\tests -q` (191 tests).
- **Guide du jury** : `python -I outils\evaluer_jury.py` pose les questions du guide d'évaluation à l'assistant réel, sur une copie de la base → `EVALUATION_JURY.md`.
- **Recette technique** : `python -I outils\recette.py` (tests, jeu de 90 questions, bandit, pip-audit) → `RECETTE.md`, `registre_anomalies.csv`.
- **Jeu de questions** : `python -I outils\evaluer_recherche.py [--assistant 10]`.
- **Manuel des procédures** : `python -I outils\manuel.py` → `MANUEL_PROCEDURES.md`.
- **Dépendances** : `app\requirements.txt` (versions sans vulnérabilité connue au 27/11/2026). Installation : Python 3.11, `python -m venv`, `pip install -r app\requirements.txt` (`--use-feature=truststore` si un antivirus intercepte HTTPS). Contrôler régulièrement avec pip-audit.

## 7. Sécurité

- Mots de passe PBKDF2 ; sessions de 12 heures renouvelées à la connexion ; verrouillage 15 minutes après 5 échecs.
- Droits par rôle ; pièces chiffrées, intégrité vérifiée, accès confidentiels journalisés.
- Journal d'audit protégé par la base ; requêtes d'une autre origine refusées ; en-têtes de sécurité (CSP, anti-cadre).
- API en lecture seule par jeton (empreinte seule conservée).
- En mode `--reseau`, le trafic n'est pas chiffré : réseau interne seulement, ou derrière un serveur HTTPS de l'AFI.
- Avant la production : test d'intrusion indépendant, hébergement validé (décret-loi 2023-17), politique sur les données envoyées au modèle externe.

## 8. Architecture

```
app/
  lancer.py            lancement (--reseau, --port, --env, --reindexer, --reimporter)
  afi/
    config.py          chemins, environnement, lecture du .env sans affichage
    db.py              schéma SQLite et migrations, journal immuable
    calendrier.py      jours calendaires/ouvrables, fériés, date de référence (situation passée)
    regles.py          délais, seuils (art. 5, 50, 164), organes, pénalités
    moteur.py          échéances, alertes, situation à une date
    controles.py       pièces attendues, clauses, dates, séances, parcours (art. 51)
    coherence.py       contradictions, notes bloquées, versions des articles
    referentiel.py     qualification, découpage par article, recherche FTS5 bilingue et dialectale, dépôt
    textes.py          extraction PDF/Word/Excel/web/scans (Tesseract local), détection d'instructions cachées
    pieces.py          pièces jointes chiffrées
    assistant.py       Gemini avec outils, citations vérifiées, document joint, contexte de conversation
    notifications.py   récapitulatifs quotidiens par courriel
    scenarios.py       scénarios de la Direction Générale
    finance.py         rapprochement financier
    connecteurs.py     import TUNEPS en propositions, jeton d'API
    evaluation.py      evaluation assistee des offres, projet de rapport
    programmation.py   besoins, procedure proposee, fractionnement, retroplanning
    confidentialite.py filtre de non-fuite vers le modele externe
    extensions2.py     routes : evaluation, besoins, registre, relecture, entreprises, calendrier, droits
    pilotage.py, documents.py, veille.py, auth.py, import_excel.py, i18n.py
    extensions.py      routes des modules ajoutés, sécurité HTTP
    web.py             pages et routes principales (FastAPI)
  tests/               113 tests (conftest.py, test_application.py, test_modules.py, test_lot2.py, jeu_questions.csv)
outils/                ocr.py, collecte.py, recette.py, evaluer_recherche.py, anonymiser.py, manuel.py, architecture.py, installer_tache.ps1
```
