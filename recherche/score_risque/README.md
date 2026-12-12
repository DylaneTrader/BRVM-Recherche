# Score de risque et régimes de volatilité

Question : le score de risque des titres de l'application (moyenne des rangs de cinq mesures : volatilité et volatilité baissière hebdomadaires, CVaR à 95 % d'une semaine, perte maximale et indice d'ulcère, sur 1, 3 ou 5 ans, titres peu liquides écartés) mesure-t-il une ou plusieurs dimensions du risque, classe-t-il de façon stable, annonce-t-il la volatilité et les pertes futures hors échantillon, l'illiquidité fausse-t-elle la mesure, et des régimes de volatilité du marché tiennent-ils hors échantillon ?

État : **phase 4 terminée, en attente de relecture** (12/12/2026). Revue de littérature vérifiée, hypothèses figées avant tout calcul (empreinte dans le journal), code et article écrits par Claude sans validation de l'utilisateur, à sa demande. Suivi : [`JOURNAL.md`](JOURNAL.md).

## Reproduire

Depuis la racine du dépôt, avec un clone de Scraper-BRVM contenant le commit de `recherche/sources.json` :

```bash
export RECHERCHE_SOURCE_BRVM=../Scraper-BRVM
recherche/.venv/bin/python recherche/score_risque/etude.py      # tableaux, figures, chiffres.json (sortie/)
recherche/.venv/bin/python recherche/score_risque/figures.py    # figures seules, depuis les tableaux
```

L'article (`article.py`) et la déclaration sur l'IA (`declaration_ia.py`) sont construits en local, dans `brouillon/` (ignoré par git), à partir de `sortie/` ; seuls le Word et le PDF finaux seront publiés.

## Fichiers

- `donnees.py` : lecture des données au commit figé, nettoyage des cours (allers-retours et anomalies), réécriture indépendante des mesures et du score de l'application.
- `etude.py` : tests des hypothèses H1 à H11, robustesse, analyses exploratoires, régimes de Markov ; écrit `sortie/`.
- `figures.py` : figures de l'article (PNG 300 dpi).
- `sortie/` : `chiffres.json` (tous les nombres cités), tableaux `t*.csv`, panneaux `p_*.csv` (titre-date et date), série des régimes `s_regimes.csv`, figures `f*.png`.

Conventions, comme dans [`../fear_greed/`](../fear_greed/README.md) : données lues par `commun/depot.py`, règles de marché de `commun/marche.py`, article construit avec `commun/mise_en_forme.py`, chiffres écrits dans `sortie/chiffres.json`.
