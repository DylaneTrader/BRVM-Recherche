# Journal : indice charia de la BRVM

| Date | Phase | Événement | Décision ou corrections |
|---|---|---|---|
| 2026-12-16 | 1. Pertinence | Fiche remise par Claude sans validation de l'auteur, à sa demande du 16/12/2026 (« Fais-en un sujet d'étude de BRVM-recherche. Je te laisse travailler dessus et tester plusieurs paramètres et/ou combinaisons de paramètres ») | Poursuivre, recadré sur la sensibilité méthodologique ; performance en second plan. Découverte : l'indice de BRVM Analytics suit les seuils S&P d'avant septembre 2023 |
| 2026-12-16 | 2. Revue | Références et textes des standards vérifiés à la source par Claude, sans validation de l'auteur | 7 textes de standards (S&P, DJIM, MSCI, FTSE, AAOIFI) et 11 références |
| 2026-12-16 | 3. Hypothèses | Figées par Claude sans validation de l'auteur, avant tout calcul de ratio, de liste ou de rendement | Empreinte SHA-256 du fichier : 3b6e74e3dc66b05a5cac0a1e8dd927f1f3a8573ae97169bdfba9b403d7215640 ; 7 hypothèses, 2 tests (Holm) |
| 2026-12-16 | 4. Code | Code et résultats remis par Claude sans validation de l'auteur | Données : Scraper-BRVM `b6f0806` (source `brvm_charia`, ajoutée sans toucher la source `brvm`) ; H1 confirmée, H2 confirmée, H3 non concluante, H4 et H5 non testables dans l'analyse principale (robustesse à 3 titres : H4 confirmée, H5 non rejetée), H6 rejetée (confirmée de justesse à 36 mois), H7 non concluante |

| 2026-12-16 | 5. Relecture | L'auteur demande les filtres exacts et joint un tableau de quatre méthodologies (FTSE, DJIMI, S&P, Bursa Malaysia) | Filtres détaillés dans le README avec leur source ; ajout exploratoire, hors hypothèses, de DJIM avant mars 2023 et de Bursa Malaysia |
| 2026-12-16 | 5. Relecture | L'auteur retient S&P 2026 pour BRVM Analytics et demande l'article | Indice de BRVM Analytics passé à S&P 2026 avec tampon, revue trimestrielle, capitalisation plafonnée à 20 % (brvm-app 766e70d) ; article Word en brouillon, hors du dépôt |
| 2026-12-16 | 5. Relecture | L'auteur demande de refaire l'étude après la lecture par OCR des rapports scannés (Scraper-BRVM jusqu'à `c4bb6ac`) | Source `brvm_charia` avancée de `b6f0806` à `c4bb6ac` ; hypothèses, variantes et code inchangés. H1 confirmée (Jaccard 0,65 vers 0,47), H2 confirmée (non évaluables 22,5 vers 21,4, non conformes 2,2 vers 2,9), H3 non concluante devient confirmée (Spearman 0,78 vers 0,68), H4 et H5 toujours non testables en principal (robustesse : H4 confirmée, H5 non rejetée), H6 rejetée (aussi à 36 mois, où elle était confirmée), H7 non concluante. S&P 2026 : 5 titres au moins à 16 revues sur 30 (4 avant), 9 titres au 30/09/2026 (5 avant). Avec des bilans de 36 mois, l'étude retrouve les 11 titres de BRVM Analytics. Article Word mis à jour |

## Écarts au plan

- La variante de base (méthode de BRVM Analytics) n'atteint jamais 5 titres conformes avec des bilans de moins de 24 mois : H4, H5, H6 et H7 se lisent dans la robustesse prévue à 3 titres, signalée comme telle.
- Avec 5 titres ou moins, le plafond de 20 % impose des parts égales : les variantes plafonnées (10 %, 20 %, flottant) et les parts égales coïncident ; seule la capitalisation sans plafond diffère.
- La robustesse « capitalisation officielle » donne les mêmes listes que la capitalisation calculée (écart de moins de 1 %).
- Ajout exploratoire, après les résultats : répartition des changements de liste par mois de revue, pour justifier la fréquence.
- Article en brouillon local (`article.py`, hors du dépôt). La lecture par OCR des rapports scannés (Scraper-BRVM) peut élargir l'univers et demandera de relancer `etude.py` sur un nouveau commit, puis l'article.
