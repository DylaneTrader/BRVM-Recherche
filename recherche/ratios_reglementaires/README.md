# Prévision probabiliste et stress des ratios réglementaires

Question : quels mouvements de marché et quels flux pourraient faire dépasser chaque ratio réglementaire, avec quelle probabilité, dans quel délai et sur quelles positions ? Volet empirique sur un portefeuille actions de la BRVM ; volet théorique sur un FCP à quatre classes d'actifs (actions, obligations, liquidités, parts d'autres FCP), dans le même article (choix fait sans l'utilisateur, à sa demande du 12/12/2026).

Cadre réglementaire : Instruction n° 66/CREPMF/2021 de l'AMF-UMOA et ses circulaires d'application.

État : phase 3, hypothèses figées le 12/12/2026 sans validation de l'utilisateur, à sa demande (`02_hypotheses.md`, conservé hors du dépôt ; empreinte dans le journal). Suivi : [`JOURNAL.md`](JOURNAL.md).

Conventions, à suivre comme dans [`../fear_greed/`](../fear_greed/README.md) : données lues par `commun/depot.py`, règles de marché de `commun/marche.py`, article construit avec `commun/mise_en_forme.py`, chiffres écrits dans `sortie/chiffres.json`.
