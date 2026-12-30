# Site BRVM Recherche

Site unique des études, construit avec [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) et publié sur GitHub Pages à l'adresse `https://dylanetrader.github.io/BRVM-Recherche/`. Il remplace l'ancienne page Fear & Greed, qui devient l'accueil (indice du jour) et la page `indice/fear-greed/`.

## Arborescence du site

```
/                          accueil : indice du jour, études par thème
/etudes/                   catalogue des études par thème
/etudes/<etude>/           question, méthode, résultats (si publiés), données, avancement
/indice/fear-greed/        page complète de l'indice du jour (celle de publier.py)
/methode/                  procédure en cinq phases et principes
/outils/                   brvm-py, brvm-mcp, Scraper-BRVM
/fear_greed.json, .csv     mêmes adresses qu'avant
/etude/*.png               mêmes adresses qu'avant
```

## Publier les résultats d'une étude

Dans `etudes.yml`, passer `publiee: true` pour l'étude relue, puis pousser sur `main`. Tant qu'une étude n'est pas publiée, sa page montre la question, la méthode, les données et l'avancement, sans résultats ni figures. Les nombres affichés sont lus dans `recherche/<etude>/sortie/chiffres.json` par leur clé.

## Construire en local

```bash
python -m venv site/.venv
site/.venv/bin/pip install -r site/requirements.txt
site/.venv/bin/python site/construire.py                 # sans l'indice du jour
site/.venv/bin/python site/construire.py --apercu-tout   # avec tous les résultats, pour relire
site/.venv/bin/mkdocs serve -f site/_mkdocs.yml          # aperçu sur http://127.0.0.1:8000
```

Avec l'indice du jour (installe aussi brvm-py) :

```bash
site/.venv/bin/pip install pandas numpy "brvm-py @ git+https://github.com/DylaneTrader/brvm-py"
site/.venv/bin/python site/construire.py --indice
```

La construction échoue si une clé de `chiffres.json` manque, si une figure manque, si un lien est cassé (mode strict) ou si un tiret cadratin apparaît.

## Publication

Le workflow `.github/workflows/site.yml` reconstruit le site à chaque poussée sur `main` qui touche `site/` ou `recherche/`, et chaque jour de séance à 19 h 47 UTC (indice du jour). Il remplace `fear_greed_page.yml`. Réglage GitHub : Settings > Pages > Source : « GitHub Actions » (déjà le cas pour l'ancienne page).
