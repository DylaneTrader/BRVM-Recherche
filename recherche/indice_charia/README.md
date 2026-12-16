# Indice charia de la BRVM : standards, paramètres et effets

Sur la BRVM, à quel point l'univers conforme et le comportement d'un indice charia dépendent-ils du standard de filtrage (S&P, Dow Jones Islamic Market, MSCI, FTSE Yasaar, AAOIFI) et des choix de construction (dénominateur, seuils, titres non évaluables, tampons, pondération, plafond, fréquence de revue) ? Un indice charia se distingue-t-il du marché en rendement, risque, concentration et rotation ?

Origine : l'indice BRVM Charia indicatif de BRVM Analytics (16/12/2026), construit sur les seuils S&P d'avant septembre 2023. L'étude réécrit tout (aucun code de l'application) et compare 8 standards et une quarantaine de variantes, sans choisir de variante sur sa performance.

État : **phase 4 (calculs) terminée, en attente de relecture** ; phases 1 à 4 faites par Claude le 16/12/2026 sans validation intermédiaire de l'auteur, à sa demande. Hypothèses figées avant tout calcul (empreinte dans [`JOURNAL.md`](JOURNAL.md)). L'article est en brouillon, hors du dépôt, en attente de relecture.

## Standards comparés (textes vérifiés le 16/12/2026)

Filtre d'activités commun : banques et holdings bancaires, crédit-bail, alcool, tabac, jeux de hasard exclus (`activites.csv`). Seuils stricts (un ratio égal au seuil échoue).

| Code | Standard et période de validité | Dénominateur | Dette | Liquidités | Créances | Source |
|---|---|---|---|---|---|---|
| SP23 | S&P Shariah, jusqu'au 17/09/2023 | capitalisation moyenne 36 mois | < 33 % | < 33 % | créances < 49 % | [annonce S&P DJI du 04/08/2023](https://spglobal.com/spdji/en/documents/indexnews/announcements/20230804-1465479/1465479_spshariahindices-8-4-2023.pdf) |
| SP23_app | idem, lecture de BRVM Analytics | idem | < 33 % | < 33 % | créances + liquidités < 49 % | brvm-app, `quant/charia.py` |
| SP_2023_2026 | S&P Shariah, du 18/09/2023 au 20/09/2026 | idem | < 33 % | aucun | aucun | annonce du 04/08/2023 |
| SP26 | S&P Shariah, depuis le 21/09/2026 | idem | < 30 % | < 30 % | aucun | [annonce S&P DJI du 20/08/2026](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20260820-1484595/1484595_sp-shariah-indices-update-20260820.pdf), [méthodologie](https://www.spglobal.com/spdji/en/documents/methodologies/methodology-sp-shariah-indices.pdf) |
| DJIM26 | Dow Jones Islamic Market, depuis le 21/09/2026 | capitalisation moyenne 24 mois | < 30 % | < 30 % | aucun | [annonce S&P DJI du 20/08/2026](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20260820-1484596/1484596_djim-indices-update-20260820.pdf) |
| MSCI | MSCI Islamic Index Series | total de l'actif | < 33,33 % | < 33,33 % | créances + liquidités < 33,33 % | [méthodologie du 30/10/2024](https://www.msci.com/indexes/documents/methodology/2_MSCI_Islamic_Index_Series_Methodology_20241030.pdf) |
| FTSE | FTSE Yasaar Global Equity Shariah | total de l'actif | < 33,333 % | < 33,333 % | créances + liquidités < 50 % | [ground rules](https://www.lseg.com/content/dam/ftse-russell/en_us/documents/ground-rules/ftse-yasaar-global-equity-shariah-index-series-ground-rules.pdf) |
| AAOIFI | Norme charia n° 21 (20/05/2004) | capitalisation à la date de revue | < 30 % | dépôts rémunérés < 30 % | aucun | [norme n° 21](https://documents.pse.com.ph/wp-content/uploads/sites/15/2021/04/AAOIFI-Sharia-Standard-No-21-Financial-Paper-1.pdf) |
| DJIM_2023 | Dow Jones Islamic Market, jusqu'au 16/03/2023 (exploratoire) | capitalisation moyenne 24 mois | < 33 % | < 33 % | créances < 33 % | [méthodologie DJIM, mai 2023, annexe V](https://spglobal.com/spdji/en/documents/methodologies/methodology-dj-islamic-market-indices.pdf) |
| BURSA | Bursa Malaysia, Conseil charia de la Securities Commission (exploratoire) | total de l'actif | < 33 % | < 33 % | aucun | [Securities Commission Malaysia](https://www.sc.com.my/development/icm/shariah-compliant-securities/shariah-compliant-securities-screening-methodology) |

Revenus non conformes < 5 % pour tous (S&P depuis 2023 : intérêts compris ; DJIM : hors intérêts non opérationnels ; Bursa : du revenu total du groupe). Proxy de l'étude : revenus financiers / (chiffre d'affaires + revenus financiers), lu pour 4 sociétés sur 28.

Postes : dette = dettes financières (à défaut, part non courante + part courante) + trésorerie passif ; liquidités = trésorerie actif + titres de placement ; créances = créances clients ; bilan publié sur brvm.org à la date de revue, clôturé depuis moins de 24 mois ; capitalisation = cours x nombre d'actions actuel, moyenne sur au moins 120 séances. Tampons (S&P : 2 points et 3 revues ; MSCI : 30 % à l'entrée, 33,33 % pour rester ; FTSE : bande de 31,667 % à 35 %) testés en variantes, pas dans l'analyse principale.

DJIM_2023 et BURSA ont été ajoutés après les résultats, à la relecture de l'auteur : ils sont hors des hypothèses (`sortie/t13_standards_exploratoires.csv`). Bursa Malaysia garde au moins 5 titres conformes à 21 revues sur 30 (S&P 2026 : 4), avec 6 titres au 30/09/2026.

## Résultats (données du 15/12/2026, revues trimestrielles de mars 2019 à septembre 2026)

Analyse principale : bilan de moins de 24 mois, au moins 5 titres conformes. Robustesse prévue : 3 titres, bilan de 36 mois.

- **H1, les standards ne s'accordent pas : confirmée.** Indice de Jaccard moyen entre les listes conformes : 0,65. Deux familles se dessinent : les standards rapportés à la capitalisation s'accordent entre eux (S&P 2026 et DJIM 2026 : 0,99 ; S&P 2026 et AAOIFI : 0,87), ceux rapportés au total de l'actif aussi (MSCI et FTSE : 0,83), mais les deux familles se recouvrent à 0,5 environ.
- **H2, les données manquantes bornent l'univers : confirmée.** Sur 26 à 28 sociétés admises par le filtre d'activités, 22,5 en moyenne sont non évaluables (un poste du bilan n'est pas lu) contre 2,2 non conformes, à chaque revue.
- **H3, le dénominateur change le classement : non concluante.** Corrélation de rang moyenne de 0,78 entre le ratio de dette sur capitalisation et sur total de l'actif (8 titres en moyenne, 21 revues).
- **H4 et H5, performance face au marché : non testables dans l'analyse principale**, car la variante de base (méthode de BRVM Analytics) n'atteint jamais 5 titres conformes avec des bilans de moins de 24 mois. En robustesse (3 titres, de juin 2022 à décembre 2026, 54 mois) : volatilité de 37 % par an contre 15 % pour le marché (rapport des variances 5,9 ; p de Holm 0,004 : H4 confirmée) ; écart de rendement de +1,4 point par an, intervalle à 95 % de -21 à +34 points (p = 0,93 : H5 non rejetée, sans puissance). Même constat pour S&P 2026, DJIM 2026 et AAOIFI : 2 à 2,5 fois plus volatils que le marché, rendement indiscernable.
- **H6, construction contre standard : rejetée** (3 titres, bilans de 24 mois : écart-type des rendements de 11,6 points entre standards, 2,3 points entre pondérations ; confirmée de justesse avec des bilans de 36 mois). Avec 5 titres ou moins, le plafond de 20 % impose des parts égales : la pondération ne joue presque plus.
- **H7, capitalisation moyenne et rotation : non concluante.** La capitalisation du jour fait tourner l'indice plus que les moyennes (37 % par an contre 30 % pour 12 et 36 mois, 3 titres) ; entre 12, 24 et 36 mois, pas de baisse régulière.
- **Fréquence de revue** (base, 3 titres) : rotation de 30 % par an en trimestriel, 21 % en semestriel, 17 % en annuel, pour des rendements proches (24,7 %, 24,2 % et 23,9 % par an). Les trois quarts des changements de liste tombent aux revues de mars et de juin, quand paraissent les comptes annuels.
- **Revenus non conformes** : lus pour 4 sociétés sur 28 seulement ; le test des 5 % ne peut presque jamais s'appliquer.
- **Composition au 30/09/2026** : S&P 2026 et DJIM 2026 retiennent Servair, Orange CI, Tractafric, Sonatel et Total Sénégal ; AAOIFI 8 titres ; la méthode actuelle de BRVM Analytics 4 titres avec des bilans de moins de 24 mois.

Recommandation (critères fixés avant calcul, sans regarder la performance), retenue par l'auteur et appliquée dans BRVM Analytics le 16/12/2026 : **S&P 2026** (version en vigueur du standard qu'il suit déjà : dette et liquidités < 30 % de la capitalisation moyenne sur 36 mois, ratio de créances retiré), avec le tampon de S&P, une **revue trimestrielle** et la capitalisation plafonnée à 20 %. Le levier principal reste la lecture des états financiers (OCR des rapports scannés, trésorerie et créances).

## Reproduire

Depuis la racine du dépôt, avec l'environnement `recherche/.venv` (voir [`../README.md`](../README.md)) :

```bash
recherche/.venv/Scripts/python.exe recherche/indice_charia/etude.py
```

Données : source `brvm_charia` de `recherche/sources.json` (Scraper-BRVM, commit `b6f0806`, données au 15/12/2026), propre à cette étude parce qu'elle lit les postes des états financiers (`data/rapports_societes/chiffres.csv`) ; les autres études gardent la source `brvm`. Durée : environ une minute et demie.

## Fichiers

| Fichier | Rôle |
|---|---|
| `activites.csv` | Filtre d'activités : une ligne par société, statut et motif |
| `donnees.py` | Cours, rendements totaux, capitalisations, postes des états financiers datés de leur publication |
| `methode.py` | Standards, bilan retenu à une date, ratios, statuts, tampons, pondération, construction des indices |
| `etude.py` | Variantes, tests H1 à H7, robustesse, analyses exploratoires, `chiffres.json` |
| `figures.py` | Figures `f1` à `f6` |
| `sortie/` | Tableaux `t0` à `t12`, séries, figures, `chiffres.json` |

Conventions comme dans les autres études : données lues par `commun/depot.py`, règles de marché de `commun/marche.py`. Les textes de recherche (`00_pertinence.md`, `01_revue_litterature.md`, `02_hypotheses.md`, article) restent hors du dépôt.

## Limites

Univers de 26 à 28 sociétés admises, dont 2 à 10 conformes selon le standard ; historique utile de 4 ans et demi ; nombre d'actions actuel appliqué aux cours passés (écart de moins de 1 % avec la capitalisation officielle depuis 2020) ; titres radiés absents ; liquidités assimilées à des dépôts rémunérés pour AAOIFI. L'indice est un repère calculé sur des données publiques, ni avis ni certification d'un comité charia.
