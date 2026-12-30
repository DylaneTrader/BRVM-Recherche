---
title: Méthode
---

# Méthode

Toutes les études suivent la même procédure, pensée pour qu'un résultat ne soit jamais choisi après coup.

## Cinq phases

1. **Pertinence.** Avant tout calcul : les données suffisent-elles, le sujet est-il déjà traité ailleurs, combien d'observations indépendantes l'étude aura-t-elle vraiment ?
2. **Revue de littérature.** Chaque référence est retrouvée à sa source (DOI ou notice).
3. **Hypothèses figées.** Les hypothèses, leurs tests, leurs seuils et leurs critères de rejet sont écrits avant le premier calcul. L'empreinte du fichier est notée dans le journal de l'étude, dans un commit antérieur au code.
4. **Code et rédaction.** Toute analyse ajoutée après coup est présentée comme exploratoire.
5. **Relecture.** Les résultats ne paraissent sur ce site qu'après la relecture de l'auteur.

## Principes

- **Données figées.** Chaque étude lit les données du dépôt [Scraper-BRVM](https://github.com/DylaneTrader/Scraper-BRVM) à un commit précis. Un même commit donne toujours les mêmes résultats, quel que soit le jour du calcul.
- **Chiffres traçables.** Chaque étude écrit ses nombres dans `sortie/chiffres.json`. Les articles et ce site les citent par leur clé : un chiffre absent fait échouer la construction.
- **Indépendance.** Le code de recherche n'importe rien des applications : les règles de marché sont réécrites dans `recherche/commun/`.
- **Tests multiples.** Quand une étude teste plusieurs hypothèses, les p-valeurs sont corrigées (Holm ou Benjamini-Hochberg).

## Collecte des données

Les cours, volumes et indices de la BRVM, diffusés par Sika Finance, et les avis de dividendes de la BRVM sont collectés chaque jour ouvré après la clôture. Les règles robots.txt de chaque site sont respectées, avec un délai entre deux requêtes d'au moins celui que fixe le site.

## Reproduire une étude

```bash
git clone https://github.com/DylaneTrader/BRVM-Recherche.git
cd BRVM-Recherche
python -m venv recherche/.venv
recherche/.venv/bin/pip install -r recherche/requirements.txt
recherche/.venv/bin/python recherche/regime_marche/etude.py
```

Les données sont téléchargées au premier calcul, au commit indiqué dans `recherche/sources.json`.
