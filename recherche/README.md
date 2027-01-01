# Travaux de recherche

Études sur le marché de la BRVM, destinées à être publiées. Chacune vit dans son dossier, avec son code, ses résultats et son article. Le dossier est passé par `DylaneTrader/Scraper-BRVM` avant de rejoindre, le 01/11/2026, ce dépôt dédié à la recherche (`DylaneTrader/BRVM-Recherche`). Il ne lit que les données de Scraper-BRVM.

Ce dépôt public ne contient que le code de calcul de chaque étude et, une fois l'article achevé, son Word et son PDF. Les textes de recherche (fiches de pertinence, revues de littérature, hypothèses, scripts qui construisent l'article) restent sur le poste de l'auteur.

| Dossier | Travail | État |
|---|---|---|
| [`fear_greed/`](fear_greed/README.md) | Indice de sentiment Fear & Greed BRVM : construction et validation | Article rédigé (Prix de la Recherche des 30 ans de la BRVM) ; `sortie/` et l'article datent de l'ancienne source (voir son README) |
| [`regime_marche/`](regime_marche/README.md) | Régime de marché par les moyennes mobiles et participation des titres | Phase 4 terminée sans validation de l'utilisateur (hypothèses figées par Claude avant calcul, le 12/12/2026) ; en attente de relecture |
| [`saisonnalite_volumes/`](saisonnalite_volumes/README.md) | Saisonnalité des volumes échangés | Phase 4 terminée sans validation de l'utilisateur (hypothèses figées par Claude avant calcul, le 12/12/2026) ; en attente de relecture |
| [`backtest_naif/`](backtest_naif/README.md) | De combien un backtest naïf surestime-t-il une stratégie sur la BRVM ? | Phase 4 terminée sans validation de l'utilisateur (hypothèses figées par Claude avant calcul, le 12/12/2026) ; en attente de relecture |
| [`ratios_reglementaires/`](ratios_reglementaires/README.md) | Prévision probabiliste et stress des ratios réglementaires (portefeuille actions ; FCP à quatre classes d'actifs) | Phase 4 terminée sans validation de l'utilisateur (hypothèses figées par Claude avant calcul, le 12/12/2026) ; en attente de relecture |
| [`black_litterman/`](black_litterman/README.md) | Le modèle Black-Litterman sur la BRVM : a priori d'équilibre, vues et rotation, face aux parts égales | Phase 4 terminée sans validation de l'utilisateur (hypothèses figées par Claude avant calcul, le 12/12/2026) ; en attente de relecture |
| [`detachement_dividende/`](detachement_dividende/README.md) | Comportement des cours autour du détachement du dividende | Phase 4 terminée sans validation de l'utilisateur (hypothèses figées par Claude avant calcul, le 12/12/2026) ; en attente de relecture |
| [`indice_charia/`](indice_charia/README.md) | Indice charia de la BRVM : standards (S&P, DJIM, MSCI, FTSE, AAOIFI), paramètres de construction et effets | Phase 4 (calculs) terminée sans validation de l'auteur (hypothèses figées par Claude avant calcul, le 16/12/2026), complétée le 01/01/2027 par des analyses exploratoires (400 combinaisons, activités, purification, BRVM Composite) ; article en brouillon, en attente de relecture |
| `commun/` | Code partagé : accès aux données, règles de marché, mise en forme Word | |

Étude retirée : `score_risque/` (score de risque des titres et régimes de volatilité), retirée le 12/12/2026 à la demande de l'auteur. Le score composite classait bien les titres, mais n'apportait presque rien de plus que la volatilité seule. Son code reste dans l'historique git du dépôt.

## Procédure

Chaque étude suit cinq phases, chacune validée avant la suivante : pertinence du sujet, revue de littérature, hypothèses figées avant tout calcul, code et rédaction, relectures. Le détail, les livrables et leurs modèles sont dans la skill [`.claude/skills/recherche-brvm/`](../.claude/skills/recherche-brvm/SKILL.md). `fear_greed/`, commencée avant cette procédure, en est à la phase des relectures.

## Principes

- **Indépendance.** Le code de recherche n'importe rien de Scraper-BRVM (`scraper/`, `quant/`, `lecture_donnees.py`…) ni d'aucune application : il n'en lit que les données. Les règles de traitement des données sont réécrites dans `commun/marche.py`, et chaque indice dans le dossier de son étude. Chaque étude est indépendante de tout outil qui pourrait ensuite reprendre sa méthode.
- **Données tirées de GitHub, à un commit figé.** `sources.json` désigne le dépôt, le commit et les seuls fichiers lus. `commun/depot.py` les extrait dans `.donnees/` (ignoré par git) au premier calcul. Un même commit donne toujours les mêmes résultats, quel que soit le jour d'exécution. Source commune, `brvm` : le dépôt de données `DylaneTrader/Scraper-BRVM` (données au 29/10/2026). Toutes les études, `fear_greed/` compris, la lisent depuis le 01/11/2026 ; auparavant, les données venaient d'un ancien dépôt de données (commit `ca9470c`, données au 07/10/2026 ; voir `fear_greed/README.md`). `indice_charia/` lit en plus la source `brvm_charia` (même dépôt, commit plus récent), seule à contenir les postes des états financiers.
- **Chiffres traçables.** Chaque étude écrit ses nombres dans `sortie/chiffres.json`. L'article les cite par leur clé. Un chiffre absent fait échouer la construction du document, comme un renvoi inconnu ou un tiret cadratin.

## Collecte des données

Le dépôt de données `DylaneTrader/Scraper-BRVM` reçoit chaque jour ouvré, après la clôture, les données collectées par GitHub Actions (`.github/workflows/scrape-daily.yml`) :

- cours, volumes et indices de la cote de la BRVM, diffusés par SikaFinance ;
- avis de paiement de dividendes de la BRVM (brvm.org), complétés par SikaFinance.

Toutes les requêtes passent par `scraper/conformite.py` :

- **robots.txt** : le fichier de chaque domaine est lu avant la première requête et interprété selon la RFC 9309. Une adresse interdite n'est jamais demandée.
- **Délai entre deux requêtes** au même domaine : le Crawl-delay du site, avec au moins 0,5 s. La BRVM impose 10 s.
- **Journal** : chaque exécution l'écrit dans `data/sources_conformite.json`, avec par domaine les requêtes faites et les adresses refusées.

Sitemaps : celui de SikaFinance est déclaré dans son robots.txt et liste la page de cotation de chaque titre. La BRVM n'en publie pas.

## Installer et exécuter

```bash
python -m venv recherche/.venv
recherche/.venv/Scripts/python.exe -m pip install -r recherche/requirements.txt
```

Accès aux données :

- **Dépôt privé** : il faut un jeton GitHub en lecture dans la variable `GITHUB_TOKEN`.
- **Hors ligne** : un clone de Scraper-BRVM placé à côté de ce dépôt (`../Scraper-BRVM`) est lu sans réseau ni jeton quand il contient le commit figé ; `RECHERCHE_SOURCE_BRVM` peut désigner un clone situé ailleurs. Le commit figé y est extrait, pas l'état du dossier de travail.

Les commandes de chaque étude sont dans son README.
