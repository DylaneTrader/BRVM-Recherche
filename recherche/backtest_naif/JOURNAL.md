# Journal : surestimation des backtests naïfs

| Date | Phase | Événement | Décision ou corrections |
|---|---|---|---|
| 2026-10-23 | 1. Pertinence | Non rédigée | À la demande de l'utilisateur, l'étude commence par la revue de littérature |
| 2026-10-23 | 2. Revue | Brouillon remis (`01_revue_litterature.md`) | En attente de validation ; l'utilisateur fournira ensuite ses hypothèses |
| 2026-12-12 | 2. Revue | Vérifiée et complétée par Claude sans validation de l'utilisateur, à sa demande du 12/12/2026 (il relira) | Chaque référence retrouvée par sa notice (DOI) ; corrections : Harvey et Liu (2015) au volume 42(1), Kim et Rhee (1997) p. 885-901, Bailey et al. (2017) ; source presse du passage à J+2 remplacée (AIP, Fraternité Matin, intitulé de l'instruction n° 03/BRVM/2025) ; ajouts : frais BRVM et DC/BR, Règles de négociation, Politis et Romano, Shorrocks, López de Prado et Bailey (2021) ; à confirmer : texte de la limite de ±7,5 %, Holm (1979) |
| 2026-12-12 | 3. Hypothèses | Figées par Claude sans validation de l'utilisateur, à sa demande du 12/12/2026 (il relira) | Empreinte SHA-256 du fichier : 65381318e7b7fd242af3a1078b0d97ecdcb9e0a22f67802a9368f47ea71d1d16 ; 3 hypothèses, 40 tests (et 2 règles de décision sur le ratio de Sharpe dégonflé) |
| 2026-12-12 | 4. Code et rédaction | Article remis par Claude sans validation de l'utilisateur, à sa demande du 12/12/2026 (il relira) | Commit des données : be980d4 (Scraper-BRVM, données au 29/10/2026) ; H1 confirmée pour S4 seulement (écart de 33,0 points par an), non concluante pour S2, rejetée pour S1 et S3 (dividendes) ; H2a : 11 effets significatifs, tous du signe prévu ; H2b rejetée ; H3 rejetée (DSR naïf 0,746) ; analyse de l'interaction frais et volume signalée comme exploratoire |
