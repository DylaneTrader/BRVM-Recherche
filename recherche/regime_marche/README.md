# Régime de marché de la BRVM

Question : la méthode de régime de l'application (`mm_50_200_filtre` : six états définis par le prix, la MM50 et la MM200, filtrés par une bande de 1 % et trois séances de confirmation, et participation MM200) sépare-t-elle ce qui suit sur la BRVM, ses états intermédiaires et la participation ajoutent-ils une information, et retrouve-t-elle les phases des méthodes de référence (datation de Pagan et Sossounov, modèle de Markov à deux états) ?

État : **phase 4 terminée, en attente de relecture** (12/12/2026). Hypothèses figées avant tout calcul (empreinte dans le journal), 9 tests avec correction de Holm ; phases 2 à 4 faites sans validation de l'utilisateur, à sa demande. Suivi : [`JOURNAL.md`](JOURNAL.md).

## Reproduire

À la racine du dépôt, avec l'environnement `recherche/.venv` (voir [`../README.md`](../README.md)) :

```bash
recherche/.venv/Scripts/python.exe recherche/regime_marche/etude.py
```

Le script lit les données au commit figé de `recherche/sources.json` (sans aucun code de l'application) et écrit dans `sortie/` les tableaux (CSV), les figures (PNG) et `chiffres.json`, d'où viennent tous les nombres du texte. Durée : environ deux minutes (bootstrap de 999 trajectoires sous trois modèles nuls).

Le texte de l'article et ses fiches de travail (revue, hypothèses, relecture) restent hors du dépôt ; l'article final sera publié en Word et en PDF après relecture.

## Fichiers

| Fichier | Rôle |
|---|---|
| `methode.py` | Méthode de régime de l'application, réécrite à l'identique : six états, filtre bande et confirmation, participation MM200 |
| `references.py` | Méthodes de référence : datation de Pagan et Sossounov, Markov à deux états, modèle à sauts |
| `donnees.py` | BRVM Composite publié et dividendes réinvestis, cours des titres, séances illiquides, indice des titres liquides |
| `etude.py` | Description des régimes, tests H1 à H5 (bootstrap sous modèles nuls, Newey-West, concordance), Holm, robustesse, analyses exploratoires |
| `figures.py` | Figures de l'article |
| `sortie/` | Tableaux, figures, distributions simulées et `chiffres.json` |

Conventions, comme dans [`../fear_greed/`](../fear_greed/README.md) : données lues par `commun/depot.py`, règles de marché de `commun/marche.py`, article construit avec `commun/mise_en_forme.py`.
