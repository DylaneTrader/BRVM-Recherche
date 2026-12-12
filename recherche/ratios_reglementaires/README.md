# Prévision probabiliste et stress des ratios réglementaires

Question : quels mouvements de marché et quels flux pourraient faire dépasser chaque ratio réglementaire d'un FCP, avec quelle probabilité, dans quel délai et sur quelles positions ? Volet empirique sur un portefeuille actions de la BRVM reconstitué selon une règle fixée d'avance (20 titres les plus échangés, pondérés par la capitalisation et plafonnés, 47 dates trimestrielles de 2015 à 2026) ; volet théorique sur un FCP simulé à quatre classes d'actifs (actions, obligations, liquidités, parts d'autres FCP). Les deux volets forment un seul article (choix fait sans l'utilisateur, à sa demande du 12/12/2026).

Cadre réglementaire : Instruction n° 66/CREPMF/2021 de l'AMF-UMOA et ses circulaires. **Le texte n'a pas pu être lu** (PDF numérisé sans texte) : les seuils des ratios (`SEUILS` dans `donnees.py`) sont relevés dans des prospectus de FCP visés par l'AMF-UMOA et sont **à vérifier sur le texte**. Aucune VL, aucun flux ni aucune position de fonds n'existe dans les données : les flux sont simulés (hypothèses de travail).

État : **phase 4 terminée, en attente de relecture** (12/12/2026). Revue de littérature, hypothèses (figées avant tout calcul, empreinte dans le journal), code et article faits sans validation de l'utilisateur, à sa demande. Résultat : les six hypothèses sont rejetées après correction de Holm (détail dans l'article et dans `03_relecture.md`, conservé hors du dépôt). Suivi : [`JOURNAL.md`](JOURNAL.md).

## Reproduire

```bash
export RECHERCHE_SOURCE_BRVM=../Scraper-BRVM        # facultatif : clone local du dépôt de données
recherche/.venv/bin/python recherche/ratios_reglementaires/etude.py     # environ 7 minutes
```

`etude.py` écrit dans `sortie/` les tableaux (CSV), les figures (PNG) et `chiffres.json`, d'où viennent tous les nombres de l'article. Graines aléatoires fixes : deux exécutions donnent les mêmes chiffres. L'article (`article.py`) et la déclaration sur l'IA (`declaration_ia.py`) restent sur le poste de l'auteur et écrivent dans `brouillon/`.

## Fichiers

| Fichier | Contenu |
|---|---|
| `donnees.py` | Lecture des cours, valeurs échangées et pondérations (via `commun/`) ; seuils des ratios ; dates de constitution, univers et poids cibles |
| `simulation.py` | Simulation historique filtrée et gaussienne ; moteur du fonds (flux, paiement des rachats, liquidité, régularisation, constat des ratios) |
| `etude.py` | Volet empirique (H1 à H5), volet théorique (H6), robustesse, analyses exploratoires, correction de Holm |
| `figures.py` | Figures de l'article |
| `sortie/` | `t1` compositions ; `t2` H1 et H2 ; `t3` réalisations ; `t4` H3 et H4 ; `t5` ratios par scénario ; `t6` premier passage ; `t7` lignes ; `t8` H5 ; `t9` marges ; `t10` H6 ; `t11` Holm ; `f1` à `f8` ; `chiffres.json` |

Conventions, comme dans [`../fear_greed/`](../fear_greed/README.md) : données lues par `commun/depot.py`, règles de marché de `commun/marche.py`, article construit avec `commun/mise_en_forme.py`.
