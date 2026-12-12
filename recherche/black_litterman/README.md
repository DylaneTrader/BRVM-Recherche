# Le modèle Black-Litterman sur la BRVM

Le modèle de Black et Litterman combine un a priori (les rendements que suppose l'équilibre du marché) et des vues de l'investisseur pour produire des rendements espérés, puis une allocation. L'étude demande si une allocation Black-Litterman fait mieux, nette des frais et exécutée de façon réaliste (J+1 à J+5, limite de ±7,5 %, séances sans échange, participation au volume), que les parts égales et que la pondération par la capitalisation sur les actions de la BRVM, et d'où vient l'écart : de l'a priori, des vues ou de la rotation.

Origine : le tableau de bord et le simulateur de `DylaneTrader/Reporting` allouent par Black-Litterman sur des vues Prophet (code de Scraper-BRVM, `quant/portfolio.py`). Deux évaluations exploratoires de cette implémentation (tableau de bord, 01/11/2026 : 17 % par an contre 29 % pour les parts égales ; moteur de BRVM app, 30/11/2026 : +22,7 % par an contre +38,1 % pour les parts égales achetées et conservées) motivent l'étude ; elles ne la remplacent pas, et les hypothèses ont été figées sans s'y ajuster.

État : **phase 4 terminée, en attente de relecture** (phases 2 à 4 faites par Claude le 12/12/2026 sans validation de l'utilisateur, à sa demande). Hypothèses figées avant tout calcul (empreinte dans [`JOURNAL.md`](JOURNAL.md)). L'article et la déclaration sur l'IA sont en brouillon, hors du dépôt, jusqu'à la relecture.

Résultats (confirmation 2019-2026, 94 mois) : la stratégie de référence (a priori d'équilibre, vues de momentum, bande) n'a pas un ratio de Sharpe supérieur aux parts égales (H1 non concluante) ; elle fait moins bien que la capitalisation (H2 rejetée de justesse, fragile) ; l'a priori d'équilibre fait moins bien que l'a priori neutre (H3 rejetée) ; les vues de momentum dégradent le ratio de Sharpe (H4 rejetée) ; la bande réduit la rotation sans effet sur la performance (H5 non concluante).

## Reproduire

Depuis la racine du dépôt, avec l'environnement `recherche/.venv` (voir [`../README.md`](../README.md)) :

```bash
recherche/.venv/Scripts/python.exe recherche/black_litterman/etude.py
```

Le script lit les données au commit figé de `recherche/sources.json` (aucun code de Scraper-BRVM ni de BRVM app) et écrit dans `sortie/` les tableaux (CSV), les figures (PNG) et `chiffres.json`, d'où viennent tous les nombres de l'article. Durée : moins d'une minute à quelques minutes.

## Fichiers

| Fichier | Rôle |
|---|---|
| `donnees.py` | Cours, valeurs échangées, dividendes nets, rendements dividendes réinvestis, poids de capitalisation, séances liquides |
| `modele.py` | Univers, signaux, covariance rétrécie (Ledoit et Wolf, 2004b), a priori, a posteriori, allocation ; test de Ledoit et Wolf (2008) et correction de Holm |
| `moteur.py` | Moteur d'exécution réaliste commun à toutes les stratégies (J+1 à J+5, participation, limite de variation, frais, dividendes) |
| `etude.py` | Calibration, simulations, tests H1 à H5, décomposition, robustesse, analyses exploratoires, `chiffres.json` |
| `figures.py` | Figures de l'article |
| `sortie/` | Tableaux `t1` à `t9`, séries mensuelles, poids de la stratégie de référence, figures `f1` à `f6`, `chiffres.json` |

Conventions, comme dans [`../fear_greed/`](../fear_greed/README.md) : données lues par `commun/depot.py`, règles de marché de `commun/marche.py`, article construit avec `commun/mise_en_forme.py`. Les textes de recherche (`00_pertinence.md` à `03_relecture.md`, `article.py`, `declaration_ia.py`, `brouillon/`) restent hors du dépôt.
