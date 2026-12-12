# De combien un backtest naïf surestime-t-il une stratégie sur la BRVM ?

Un moteur de backtest est un outil, pas un résultat. L'étude mesure l'écart entre la performance simulée naïvement et la performance réalisable de quatre stratégies simples sur la BRVM (parts égales, momentum 12-1, croisement de moyennes mobiles 50/200, retournement sur 5 séances), du 04/01/2016 au 29/10/2026, et la part de chacune de neuf contraintes : exécution en J+1, séances sans échange et cours figés, limite de variation de ±7,5 %, participation au volume, règlement-livraison (J+3, puis J+2 depuis le 4 décembre 2025), frais, dividendes nets d'IRVM, division du nominal et cours aberrants. L'écart est décomposé par la valeur de Shapley sur les 512 combinaisons de contraintes ; le biais de sélection parmi 18 variantes est jugé par le ratio de Sharpe dégonflé et la probabilité de surapprentissage.

Le moteur est réécrit dans ce dossier ; `quant/backtest.py` de Scraper-BRVM (le même que celui de BRVM app) a été lu pour la comparaison, sans être importé.

État : **phase 4 terminée, en attente de relecture** (12/12/2026). Revue vérifiée, hypothèses figées avant tout calcul, code et article rédigés par Claude sans validation de l'utilisateur, à sa demande ; l'utilisateur relira l'ensemble. Suivi : [`JOURNAL.md`](JOURNAL.md).

## Reproduire

```bash
export RECHERCHE_SOURCE_BRVM=../Scraper-BRVM        # facultatif : clone local du dépôt de données
recherche/.venv/bin/python recherche/backtest_naif/etude.py
```

`etude.py` lance les 2 048 backtests de la décomposition, les tests, les variantes et les robustesses (quelques minutes sur quatre cœurs), écrit `sortie/` et garde ses simulations dans `brouillon/cache/` (ignoré par git). L'article et la déclaration sur l'IA sont construits par `article.py` et `declaration_ia.py`, conservés hors du dépôt.

## Fichiers

| Fichier | Contenu |
|---|---|
| `donnees.py` | Matrices séances x titres : clôtures brutes et ajustées, séances échangeables, valeurs échangées, dividendes, cours aberrants (via `commun/`) |
| `outils.py` | Règles propres à l'étude, candidates à `commun/` : cours aberrants, limite de variation, délai de règlement, commissions BRVM et DC/BR |
| `moteur.py` | Le moteur de backtest et ses neuf contraintes ; les stratégies |
| `etude.py` | Décomposition, tests (bootstrap stationnaire, Holm, Benjamini-Hochberg), DSR, PBO, robustesse, `chiffres.json` |
| `figures.py` | Figures de l'article |
| `sortie/` | Tableaux CSV (`t0` à `t7`), séries, figures PNG, `chiffres.json` |

Conventions, comme dans [`../fear_greed/`](../fear_greed/README.md) : données lues par `commun/depot.py` au commit figé, règles de marché de `commun/marche.py`, article construit avec `commun/mise_en_forme.py`, chiffres cités depuis `sortie/chiffres.json`.
