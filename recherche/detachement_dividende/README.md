# Comportement des cours autour du détachement du dividende

De combien le cours d'une action de la BRVM baisse-t-il, rapporté au dividende, le jour du détachement ? La baisse se fait-elle en une séance ou s'étale-t-elle sous l'effet de la limite de variation de ±7,5 % et des séances sans échange ? Observe-t-on des rendements et des volumes anormaux autour de la date, et le rapport de baisse dépend-il du rendement du dividende ?

État : **phase 4 terminée, en attente de relecture**. Toutes les phases ont été menées par Claude sans validation de l'utilisateur, à sa demande du 12/12/2026 (il relira) ; les hypothèses ont été figées avant tout calcul (empreinte dans [`JOURNAL.md`](JOURNAL.md)). Les fiches de pertinence, de revue, d'hypothèses et de relecture, ainsi que les scripts de l'article, sont conservés hors du dépôt.

Résultats, sur 322 détachements de 2016 à 2026 (300 échangés le jour du détachement) : le cours baisse le jour même d'environ 0,55 fois le dividende, ajusté du marché (H1 confirmée), puis continue de baisser sur une dizaine de séances (H2 confirmée) ; la limite de ±7,5 % ne s'applique pas au cours non ajusté du dividende (H3 rejetée) et n'explique pas la lenteur de l'ajustement (H4 rejetée) ; ni la relation avec le rendement du dividende (H5) ni la hausse des volumes autour de la date (H6) ne sont confirmées.

## Reproduire

Toutes les commandes se lancent à la racine du dépôt, avec l'environnement `recherche/.venv` (voir [`../README.md`](../README.md)).

```bash
recherche/.venv/Scripts/python.exe recherche/detachement_dividende/etude.py
```

Le script lit les données au commit figé de `recherche/sources.json` (sans aucun code de l'application de collecte) et écrit dans `sortie/` les tableaux (CSV), les figures (PNG) et `chiffres.json`, d'où viennent tous les nombres de l'article.

## Fichiers

| Fichier | Rôle |
|---|---|
| `donnees.py` | Événements de détachement contrôlés par `commun/marche.py`, clôtures des seules séances échangées, valeurs échangées, marché reconstitué dividendes réinvestis hors titre étudié, taux d'IRVM par pays (analyse E2) |
| `etude.py` | Mesures (rapport de baisse, rendement anormal, volume anormal), hypothèses H1 à H6 avec correction de Holm, robustesse, analyses exploratoires E1 à E5 |
| `figures.py` | Figures de l'article |
| `sortie/` | Tableaux `t*.csv`, figures `f*.png`, `chiffres.json` |

L'article (`Detachement_Dividende_BRVM.docx` et `.pdf`) et la déclaration sur l'usage de l'IA seront ajoutés ici une fois relus et validés par l'auteur.
