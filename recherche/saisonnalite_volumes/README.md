# Saisonnalité des volumes échangés à la BRVM

**Question** : les volumes de la BRVM suivent-ils un calendrier ? Effets du jour de la semaine, de la saison des dividendes, du Ramadan et de la fin d'année sur l'activité d'échange, 2014-2026, mesurée de façon robuste aux transactions de blocs et à la concentration (valeur échangée du marché en logarithme ; rotation par titre dans un panel à effets fixes titre-année).

**État** : phase 4 terminée, en attente de relecture. Phases 1 (mise à jour), 2, 3 et 4 faites le 2026-12-12 sans validation intermédiaire de l'utilisateur, à sa demande. Les hypothèses ont été figées avant tout calcul (empreinte dans [`JOURNAL.md`](JOURNAL.md)). Les fiches de recherche (`00_pertinence.md`, `01_revue_litterature.md`, `02_hypotheses.md`, `03_relecture.md`), le script de l'article et le brouillon restent hors du dépôt.

Procédure : skill [`recherche-brvm`](../../.claude/skills/recherche-brvm/SKILL.md). Conventions : celles de [`../README.md`](../README.md).

## Reproduire

Depuis la racine du dépôt, avec l'environnement `recherche/.venv` (voir [`../README.md`](../README.md)) :

```bash
recherche/.venv/Scripts/python.exe recherche/saisonnalite_volumes/etude.py
```

Les données sont lues au commit figé de `recherche/sources.json` (Scraper-BRVM, données au 29/10/2026), sans aucun code de l'application. Le script écrit dans `sortie/` les tableaux (CSV), les figures (PNG) et `chiffres.json`, d'où viennent tous les nombres de l'article.

## Fichiers

| Fichier | Rôle |
|---|---|
| `donnees.py` | Panel titre-séance, série du marché, séances fantômes (jours fériés dupliquant la veille, retirés), calendrier (jours, saison des dividendes, Ramadan, Korité, Tabaski, fin d'année ; dates Umm al-Qura), détachements |
| `etude.py` | Modèle commun (Newey-West, Driscoll-Kraay), tests H1 à H4 et S1 avec correction de Holm, robustesse, mois (descriptif), fixing (annexe), analyses exploratoires |
| `figures.py` | Figures de l'article |
| `sortie/` | `t0` à `t9b` (CSV), `f1` à `f7` (PNG), `chiffres.json` |
