# Agent IA des marchés publics de l'AFI

Application web interne de l'**Agence Foncière Industrielle (AFI, Tunisie)** pour la passation, l'exécution, le suivi
et le pilotage des marchés publics, conforme au **décret n° 2014-1039**. Elle comprend un assistant conversationnel,
**Zayd**, qui répond en arabe et en français en citant ses sources.

> Dépôt privé : il contient des documents internes de l'AFI. Ne pas le rendre public.

---

## Sommaire

1. [Ce que fait l'application](#1-ce-que-fait-lapplication)
2. [Technologies](#2-technologies)
3. [Organisation du dépôt](#3-organisation-du-dépôt)
4. [Installation (poste Windows)](#4-installation-poste-windows)
5. [Lancer l'application](#5-lancer-lapplication)
6. [Première connexion](#6-première-connexion)
7. [Options de lancement et environnements](#7-options-de-lancement-et-environnements)
8. [Tests](#8-tests)
9. [Installation sur un serveur de l'AFI](#9-installation-sur-un-serveur-de-lafi)
10. [Où sont les données et les secrets](#10-où-sont-les-données-et-les-secrets)
11. [Dépannage](#11-dépannage)
12. [Documentation complémentaire](#12-documentation-complémentaire)

---

## 1. Ce que fait l'application

| Domaine | Fonctions |
|---|---|
| **Programmation** | Plan prévisionnel, besoins des services, classement automatique (nature, procédure, seuils, organes compétents) |
| **Passation** | Suivi des procédures étape par étape, délais calculés selon le décret, commissions, contrôle des offres, évaluation, projets de documents (avis, PV, rapports) |
| **Exécution** | Échéancier, pénalités de retard, ordres de service, rapprochement financier |
| **Alertes** | Échéances dépassées ou proches, tableau de bord, récapitulatifs par courriel |
| **Référentiel juridique** | Décret 2014-1039, CCAG, guides, avec recherche plein texte et versions des articles |
| **Assistant Zayd** | Questions en langage naturel, 17 outils (calculs, recherche, lecture des procédures), citations vérifiées, masquage des données confidentielles avant tout envoi au modèle |
| **Simulation TUNEPS** | Portail simulé des achats publics : publication, offres fictives, ouverture, évaluation, attribution, notification. Aucune publication réelle |
| **Veille** | Surveillance quotidienne du portail national marchespublics.gov.tn |
| **Administration** | 8 rôles, droits par page, journal non modifiable, sauvegardes quotidiennes, API JSON en lecture seule |

Interface bilingue arabe / français, mode clair et sombre.

## 2. Technologies

- **Python 3.11** avec **FastAPI** (sur Starlette) et **Uvicorn** : serveur web asynchrone, réponses de l'assistant en flux continu.
- **Jinja2** : pages générées côté serveur, sans framework JavaScript ; rien à installer sur les postes.
- **SQLite** : une seule base (59 tables), recherche plein texte FTS5, journal protégé par déclencheurs.
- **Gemini** (Google) comme modèle principal de l'assistant, **Groq** en secours.
- `cryptography` (chiffrement Fernet des pièces jointes), `openpyxl` (import Excel), `pypdf` / `pypdfium2` / `python-docx` (documents).

Le détail et les schémas sont dans [Architecture_Agent_IA_AFI.pdf](Architecture_Agent_IA_AFI.pdf).

## 3. Organisation du dépôt

```
Marches_Publics/
├── app/                       Application
│   ├── lancer.py              Point d'entrée (python lancer.py)
│   ├── requirements.txt       Dépendances Python
│   ├── GUIDE.md               Guide d'utilisation et d'administration
│   ├── afi/                   Code (42 modules) : web.py, assistant.py, regles.py, db.py, ...
│   │   ├── templates/         Pages HTML (Jinja)
│   │   ├── static/            CSS, JavaScript, images
│   │   └── traductions_ar.json  Libellés arabes de l'interface
│   └── tests/                 191 tests automatisés (pytest)
├── corpus/                    Référentiel documentaire (textes, CCAG, guides, modèles), indexé au démarrage
├── outils/                    Scripts d'exploitation : OCR, anonymisation, recette, tâche planifiée
├── depot_manuel/              Documents déposés à la main pour le référentiel
├── donnees/afi.db             Copie de la base de données (voir section 4, étape 4)
├── as .xlsx, المخطط التقديري ….xlsx   Fichiers Excel de suivi et plan prévisionnel, importés au premier lancement
├── Lancer l'application.bat   Lanceur Windows (double-clic)
├── .env.exemple               Modèle du fichier de configuration (sans valeurs)
└── *.md, *.pdf                Documentation (voir section 12)
```

## 4. Installation (poste Windows)

### Prérequis

| Logiciel | Obligatoire | Usage |
|---|---|---|
| Windows 10 ou 11 | Oui | Le lanceur `.bat` et les chemins par défaut supposent Windows. L'application tourne aussi sous Linux en lançant `python lancer.py` |
| [Python 3.11](https://www.python.org/downloads/) | Oui | Cocher « Add python.exe to PATH » pendant l'installation |
| Git | Pour cloner | Sinon, télécharger le ZIP depuis GitHub |
| Clé API Gemini | Pour l'assistant | Créée sur [Google AI Studio](https://aistudio.google.com/apikey). Sans clé, tout fonctionne sauf Zayd |
| Clé API Groq | Non | Modèle de secours et transcription vocale |
| Tesseract 5 (arabe + français) | Non | Lecture des documents scannés déposés dans le référentiel |

### Étape 1 : récupérer le code

```powershell
git clone -b agent-ia-afi https://github.com/mohamedyassineabdi/Marches_Publics.git
cd Marches_Publics
```

> Évitez de placer l'environnement Python et la base dans un dossier synchronisé (OneDrive) : la synchronisation peut
> corrompre une base SQLite ouverte. Par défaut, l'application range déjà ses données hors du dossier du projet
> (voir section 10).

### Étape 2 : créer l'environnement Python

Le lanceur attend l'environnement dans `%LOCALAPPDATA%\afi-agent\venv` :

```powershell
py -3.11 -m venv "$env:LOCALAPPDATA\afi-agent\venv"
& "$env:LOCALAPPDATA\afi-agent\venv\Scripts\python.exe" -m pip install --upgrade pip
& "$env:LOCALAPPDATA\afi-agent\venv\Scripts\python.exe" -m pip install -r app\requirements.txt
```

### Étape 3 : configurer les clés

```powershell
Copy-Item .env.exemple .env
notepad .env
```

Renseigner au minimum `GEMINI_API_KEY`. Les variables possibles :

| Variable | Rôle |
|---|---|
| `GEMINI_API_KEY` | Clé Gemini, modèle principal de l'assistant |
| `GEMINI_MODEL` | Facultatif : imposer un modèle Gemini précis |
| `GROQ_API_KEY` | Facultatif : modèle de secours si Gemini est indisponible |
| `SMTP_MOT_DE_PASSE` | Facultatif : mot de passe SMTP pour les alertes par courriel (le serveur et le compte se règlent dans l'application, page « Alertes par courriel ») |

Le fichier `.env` est exclu du dépôt par `.gitignore`. Ne jamais le versionner ni le partager. Les variables
d'environnement Windows du même nom ont priorité sur `.env`.

### Étape 4 : reprendre la base de données fournie (facultatif)

Le dépôt contient `donnees/afi.db`, une copie de la base du 30/11/2026 : 38 procédures, 51 lots, 5 comptes
utilisateurs, 5 simulations, le journal et l'historique de l'assistant. Pour démarrer avec ces données plutôt
qu'avec une base vide, la copier **avant le premier lancement** à l'emplacement attendu par l'application :

```powershell
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\afi-agent\donnees" | Out-Null
Copy-Item donnees\afi.db "$env:LOCALAPPDATA\afi-agent\donnees\afi.db"
```

L'application travaille sur cette copie, jamais sur le fichier du dépôt. Sans cette étape, elle crée une base neuve et
importe les fichiers Excel.

À savoir sur cette copie :
- le secret de session en a été retiré ; un nouveau est créé automatiquement au premier démarrage ;
- les comptes existants sont conservés avec leurs mots de passe (hachés). Le fichier `premier_mot_de_passe.txt`
  n'est pas créé, puisque des comptes existent déjà : se connecter avec un compte connu ;
- aucune pièce jointe ni clé de chiffrement n'est fournie.

## 5. Lancer l'application

**Méthode simple :** double-cliquer sur **`Lancer l'application.bat`**. Une fenêtre noire s'ouvre (la laisser ouverte)
et le navigateur s'ouvre sur http://localhost:8000.

**En ligne de commande :**

```powershell
cd app
& "$env:LOCALAPPDATA\afi-agent\venv\Scripts\python.exe" -X utf8 lancer.py
```

Au **premier lancement**, l'application :
1. crée la base `%LOCALAPPDATA%\afi-agent\donnees\afi.db` et ses 59 tables ;
2. charge les règles du décret, les jours fériés, les commissions et les modèles de documents ;
3. importe les fichiers Excel de la racine du projet ;
4. indexe le référentiel documentaire `corpus/` (une à deux minutes) ;
5. crée le compte administrateur (section 6).

Si la base fournie a été reprise (section 4, étape 4), seule l'étape 2 s'exécute : la base contient déjà les tables,
les données importées, l'index et les comptes.

Les lancements suivants sont immédiats. Pour arrêter : fermer la fenêtre ou `Ctrl+C`.

## 6. Première connexion

1. Ouvrir http://localhost:8000.
2. Compte **`admin`** ; le mot de passe, généré au hasard, est écrit dans
   `%LOCALAPPDATA%\afi-agent\donnees\premier_mot_de_passe.txt`.
3. Changer ce mot de passe aussitôt (menu « Mon compte »), puis **supprimer ce fichier**.
4. Créer les comptes des agents (menu « Utilisateurs ») avec leur rôle et leur adresse électronique.

Les 8 rôles : administrateur technique, administrateur juridique, service des marchés, membre ou secrétariat de
commission, direction technique, direction financière, Direction Générale, consultation seule. Après 5 échecs de connexion en 15 minutes, le compte est bloqué temporairement.

## 7. Options de lancement et environnements

```powershell
python -X utf8 lancer.py [--reseau] [--port 8000] [--reindexer] [--reimporter] [--env test|formation]
```

| Option | Effet |
|---|---|
| `--reseau` | Écoute sur toutes les interfaces : accès depuis d'autres postes via `http://<adresse-du-poste>:8000`. Réseau interne de confiance uniquement ; en production, passer par HTTPS (section 9) |
| `--port N` | Change le port (8000 par défaut, 8001 hors production) |
| `--reindexer` | Reconstruit l'index du référentiel (après ajout de documents dans `corpus/`) |
| `--reimporter` | Réimporte les fichiers Excel |
| `--env test` / `--env formation` | Environnement séparé avec sa propre base `donnees_test` ou `donnees_formation`, bandeau visible, ni courriels ni veille |

Préparer d'abord la base anonymisée d'un environnement de test ou de formation :

```powershell
& "$env:LOCALAPPDATA\afi-agent\venv\Scripts\python.exe" -I outils\anonymiser.py formation
```

Le lanceur accepte les mêmes options : `"Lancer l'application.bat" --env formation`.

En production uniquement, une tâche de fond tourne toutes les 15 minutes : sauvegarde quotidienne de la base
(30 dernières copies conservées), veille du portail national, récapitulatifs par courriel.

## 8. Tests

```powershell
cd app
& "$env:LOCALAPPDATA\afi-agent\venv\Scripts\python.exe" -X utf8 -m pytest tests -q -p no:warnings
```

191 tests, sans appel réseau. Les 9 tests de recette de l'Annexe 3 du cahier des charges se lancent seuls avec
`-m recette` ; leurs résultats commentés sont dans [Rapport_Recette_Annexe3.pdf](Rapport_Recette_Annexe3.pdf).

## 9. Installation sur un serveur de l'AFI

Procédure complète : [INSTALLATION_SERVEUR.md](INSTALLATION_SERVEUR.md). En résumé :

1. Copier le projet sur le serveur (par exemple `D:\afi-agent`), créer l'environnement Python et installer les dépendances.
2. Placer les données hors du dossier du code : `setx AFI_DONNEES "D:\afi-donnees" /M`.
3. Placer la clé de chiffrement des pièces sur un autre support : `setx AFI_CLE_PIECES "E:\cles\cle_pieces.key" /M`,
   et en garder une copie dans le coffre de l'AFI.
4. Créer `.env` avec des droits NTFS limités au compte de service.
5. Démarrage automatique : `outils\installer_tache.ps1 -Dossier D:\afi-agent -Compte "AFI\svc-marches"`.
6. Publier en **HTTPS** par IIS (ARR) ou Nginx en proxy inverse vers `http://127.0.0.1:8000`, en transmettant
   l'en-tête `Host`. Ne pas utiliser `--reseau` en production.
7. Organiser une copie régulière des sauvegardes vers un autre support.

## 10. Où sont les données et les secrets

| Élément | Emplacement par défaut | Dans le dépôt ? |
|---|---|---|
| Code, corpus, documentation | Dossier du projet | Oui |
| Base SQLite `afi.db` en service | `%LOCALAPPDATA%\afi-agent\donnees\` (ou `AFI_DONNEES`) | **Non** |
| Copie de la base au 30/11/2026, sans secret de session | `donnees/afi.db` | Oui |
| Pièces jointes chiffrées | `…\donnees\pieces\` | **Non** |
| Clé de chiffrement des pièces | `…\donnees\cle_pieces.key` (ou `AFI_CLE_PIECES`) | **Non** |
| Sauvegardes quotidiennes | `…\donnees\sauvegardes\` (30 dernières) | **Non** |
| Clés API, mot de passe SMTP | `.env` à la racine du projet | **Non** (`.gitignore`) |
| Mot de passe administrateur initial | `…\donnees\premier_mot_de_passe.txt` | **Non** |

Données confidentielles (soumissionnaires, montants des offres) : elles sont masquées avant tout envoi au modèle d'IA.
Le message vocal fait exception, car le son est transmis à Gemini pour transcription : ne pas dicter de données
confidentielles. Voir [POLITIQUE_DONNEES.md](POLITIQUE_DONNEES.md).

## 11. Dépannage

| Symptôme | Cause probable et solution |
|---|---|
| Le `.bat` se ferme aussitôt ou indique « python.exe introuvable » | Environnement absent de `%LOCALAPPDATA%\afi-agent\venv` : refaire l'étape 2 de la section 4 |
| `Address already in use` / port occupé | Une autre instance tourne déjà : la fermer, ou lancer avec `--port 8002` |
| Zayd répond « assistant indisponible » | `GEMINI_API_KEY` absente ou invalide dans `.env`, ou quota épuisé. Vérifier la clé avec `python -I outils\ocr.py test`. Avec `GROQ_API_KEY`, le secours prend le relais |
| Caractères arabes illisibles dans la console | Lancer avec `-X utf8` (le `.bat` le fait déjà) |
| Mot de passe administrateur perdu | Un autre administrateur technique lui attribue un nouveau mot de passe (page « Utilisateurs ») |
| Base « locked » ou corrompue | Vérifier que les données ne sont pas dans un dossier OneDrive ; restaurer la dernière sauvegarde (procédure dans `app/GUIDE.md`, section 6) |
| Recherche du référentiel vide | Relancer avec `--reindexer` |

## 12. Documentation complémentaire

| Document | Contenu |
|---|---|
| [app/GUIDE.md](app/GUIDE.md) | Guide d'utilisation, règles, paramètres, administration, sécurité |
| [Architecture_Agent_IA_AFI.pdf](Architecture_Agent_IA_AFI.pdf) | Dossier d'architecture : 6 schémas commentés, choix techniques, modules |
| [Documentation_Agent_IA_AFI.pdf](Documentation_Agent_IA_AFI.pdf) | Documentation générale illustrée |
| [Rapport_Recette_Annexe3.pdf](Rapport_Recette_Annexe3.pdf) | Tests de recette de l'Annexe 3 : résultats et explications |
| [INSTALLATION_SERVEUR.md](INSTALLATION_SERVEUR.md) | Installation sur un serveur de l'AFI |
| [POLITIQUE_DONNEES.md](POLITIQUE_DONNEES.md) | Données traitées, confidentialité, conservation |
| [CONNECTEURS.md](CONNECTEURS.md) | TUNEPS, API, système financier |
| [MANUEL_PROCEDURES.md](MANUEL_PROCEDURES.md) | Parcours de chaque procédure |
| [FORMATION.md](FORMATION.md) | Exercices par profil d'utilisateur |
| [RECETTE.md](RECETTE.md), [registre_anomalies.csv](registre_anomalies.csv) | Recette technique et anomalies |
| [exigences.csv](exigences.csv), [PLAN_DETAILLE.md](PLAN_DETAILLE.md), [ROADMAP.md](ROADMAP.md) | Exigences du cahier des charges et avancement |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Ancienne note d'architecture (le PDF fait foi) |

La vidéo de démonstration (`demo .mp4`, 139 Mo) n'est pas dans le dépôt : elle dépasse la limite de 100 Mo de GitHub.
