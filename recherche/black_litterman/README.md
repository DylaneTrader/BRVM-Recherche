# Le modèle Black-Litterman sur la BRVM

Le modèle de Black et Litterman combine un a priori (les rendements que suppose l'équilibre du marché) et des vues de l'investisseur pour produire des rendements espérés, puis une allocation. L'étude demande si une allocation Black-Litterman fait mieux, nette des frais et exécutée de façon réaliste (J+1, limite de ±7,5 %, séances sans échange, participation au volume), que les parts égales et que la pondération par la capitalisation sur les actions de la BRVM, et d'où vient l'écart : de l'a priori, des vues ou de la rotation.

Origine : le tableau de bord et le simulateur de `DylaneTrader/Reporting` allouent par Black-Litterman sur des vues Prophet (code de Scraper-BRVM, `quant/portfolio.py`). Deux évaluations exploratoires de cette implémentation (tableau de bord, 01/11/2026 : 17 % par an contre 29 % pour les parts égales ; moteur de BRVM app, 30/11/2026 : +22,7 % par an contre +38,1 % pour les parts égales achetées et conservées) motivent l'étude ; elles ne la remplacent pas, et les hypothèses ont été figées sans s'y ajuster.

État : phase 3, hypothèses figées le 12/12/2026 (sans validation de l'utilisateur, à sa demande). Suivi : [`JOURNAL.md`](JOURNAL.md).

Conventions, à suivre comme dans [`../fear_greed/`](../fear_greed/README.md) :

- données lues par `commun/depot.py`, au commit de `../sources.json` ;
- règles de marché de `commun/marche.py` ;
- aucun import de Scraper-BRVM ni de BRVM app : le modèle est réécrit dans ce dossier ;
- article construit avec `commun/mise_en_forme.py` ;
- chiffres écrits dans `sortie/chiffres.json`.
