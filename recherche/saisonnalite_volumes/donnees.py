"""Données de l'étude sur la saisonnalité des volumes, tirées de GitHub au commit figé de ``recherche/sources.json``.

- panel titre-séance : valeur échangée en FCFA et nombre de titres échangés (division du nominal de Sonatel
  ajustée par ``commun.marche``), sur les seules séances où le titre a été échangé ;
- série du marché : valeur échangée totale par séance, reconstruite depuis les titres (les volumes du BRVM
  Composite sont nuls avant août 2014), part des titres cotés échangés, rotation du marché (2020-2026) ;
- calendrier : jour de la semaine, saison des dividendes, Ramadan, fêtes (Korité, Tabaski), fin d'année ;
- détachements de dividendes retenus (contrôle de ``commun.marche``).

Dates islamiques : calendrier Umm al-Qura, d'après la table de R. H. van Gent (Université d'Utrecht),
« The Umm al-Qura calendar of Saudi Arabia: principal Islamic observances »,
https://webspace.science.uu.nl/~gent0113/islam/ummalqura_principal.htm (consultée le 12/12/2026).
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

RECHERCHE = Path(__file__).resolve().parents[1]
if str(RECHERCHE) not in sys.path:
    sys.path.insert(0, str(RECHERCHE))

from commun import depot  # noqa: E402
from commun.marche import Marche  # noqa: E402

DATA = depot.data("brvm")
M = Marche(DATA)

CONTINU = pd.Timestamp("2013-09-16")       # passage du fixing à la cotation en continu
DEBUT = pd.Timestamp("2014-01-02")         # début de la période principale
FIN_FIXING = pd.Timestamp("2013-09-13")    # dernière séance de fixing retenue en annexe
FENETRE_FETE = 3                           # jours calendaires autour de la Korité et de la Tabaski
SEUIL_BLOC = 20.0                          # bloc : valeur > 20 fois la médiane du titre sur l'année

# Calendrier Umm al-Qura (van Gent) : 1er Ramadan, 1er Chawwal (Korité), 10 Dhou al-hijja (Tabaski).
CALENDRIER_HIJRI = pd.DataFrame([
    (1429, "2008-09-01", "2008-10-01", "2008-12-08"),
    (1430, "2009-08-22", "2009-09-20", "2009-11-27"),
    (1431, "2010-08-11", "2010-09-10", "2010-11-16"),
    (1432, "2011-08-01", "2011-08-30", "2011-11-06"),
    (1433, "2012-07-20", "2012-08-19", "2012-10-26"),
    (1434, "2013-07-09", "2013-08-08", "2013-10-15"),
    (1435, "2014-06-28", "2014-07-28", "2014-10-04"),
    (1436, "2015-06-18", "2015-07-17", "2015-09-23"),
    (1437, "2016-06-06", "2016-07-06", "2016-09-11"),
    (1438, "2017-05-27", "2017-06-25", "2017-09-01"),
    (1439, "2018-05-16", "2018-06-15", "2018-08-21"),
    (1440, "2019-05-06", "2019-06-04", "2019-08-11"),
    (1441, "2020-04-24", "2020-05-24", "2020-07-31"),
    (1442, "2021-04-13", "2021-05-13", "2021-07-20"),
    (1443, "2022-04-02", "2022-05-02", "2022-07-09"),
    (1444, "2023-03-23", "2023-04-21", "2023-06-28"),
    (1445, "2024-03-11", "2024-04-10", "2024-06-16"),
    (1446, "2025-03-01", "2025-03-30", "2025-06-06"),
    (1447, "2026-02-18", "2026-03-20", "2026-05-27"),
], columns=["hijri", "ramadan", "korite", "tabaski"])
for _c in ("ramadan", "korite", "tabaski"):
    CALENDRIER_HIJRI[_c] = pd.to_datetime(CALENDRIER_HIJRI[_c])


@lru_cache(maxsize=1)
def panel_brut() -> pd.DataFrame:
    """Une ligne par titre et par séance d'échange (titres échangés > 0), sur toutes les dates du calendrier
    publié du BRVM Composite, séances fantômes comprises."""
    s = M.seances()
    lignes = []
    for t in M.tickers():
        a = M.action(t)
        a = a[a.index.isin(s)]
        d = pd.DataFrame({"date": a.index, "titre": t, "valeur": a["Volume_FCFA"].to_numpy(dtype=float),
                          "titres": a["Volume_Titres"].to_numpy(dtype=float),
                          "cloture": a["Cloture"].to_numpy(dtype=float)})
        lignes.append(d[(d["titres"] > 0) & (d["valeur"] > 0)])
    p = pd.concat(lignes, ignore_index=True)
    p["annee"] = p["date"].dt.year
    return p.sort_values(["date", "titre"]).reset_index(drop=True)


@lru_cache(maxsize=1)
def seances_fantomes() -> pd.DatetimeIndex:
    """Dates du calendrier publié où chaque titre échangé reproduit exactement (titres échangés et valeur) la
    séance précédente : jours fériés (Noël, 1er janvier, Korité, Tabaski, fêtes nationales...) remplis par la
    collecte avec les données de la veille. Ce ne sont pas des séances : elles sont retirées."""
    p = panel_brut()
    cle = p.groupby("date").apply(lambda g: tuple(sorted(zip(g["titre"], g["valeur"].round(0), g["titres"]))))
    cle = cle.reindex(M.seances())
    prec = cle.shift(1)
    m = [isinstance(a, tuple) and len(a) > 0 and a == b for a, b in zip(cle, prec)]
    return pd.DatetimeIndex(cle.index[m])


@lru_cache(maxsize=2)
def seances(garder_fantomes: bool = False) -> pd.DatetimeIndex:
    """Calendrier de l'étude : séances du BRVM Composite, séances fantômes retirées (sauf demande)."""
    s = M.seances()
    return s if garder_fantomes else s.difference(seances_fantomes())


@lru_cache(maxsize=2)
def panel(garder_fantomes: bool = False) -> pd.DataFrame:
    """Une ligne par titre et par séance d'échange (titres échangés > 0) : date, titre, valeur (FCFA),
    titres échangés, clôture, année ; ``bloc`` : valeur > 20 fois la médiane du titre sur ses séances de l'année."""
    p = panel_brut()
    p = p[p["date"].isin(seances(garder_fantomes))].copy()
    med = p.groupby(["titre", "annee"])["valeur"].transform("median")
    p["bloc"] = p["valeur"] > SEUIL_BLOC * med
    return p.reset_index(drop=True)


@lru_cache(maxsize=1)
def premieres_cotations() -> pd.Series:
    return pd.Series({t: M.action(t).index.min() for t in M.tickers()})


@lru_cache(maxsize=2)
def marche(garder_fantomes: bool = False) -> pd.DataFrame:
    """Série du marché par séance : valeur totale, valeur hors blocs, valeur hors Sonatel, nombre de titres
    échangés, nombre de titres cotés, part échangée, capitalisation de la veille (2020-2026)."""
    s = seances(garder_fantomes)
    p = panel(garder_fantomes)
    g = p.groupby("date")
    out = pd.DataFrame(index=s)
    out["valeur"] = g["valeur"].sum().reindex(s).fillna(0.0)
    out["valeur_hors_blocs"] = p[~p["bloc"]].groupby("date")["valeur"].sum().reindex(s).fillna(0.0)
    out["valeur_hors_sonatel"] = p[p["titre"] != "SNTS.sn"].groupby("date")["valeur"].sum().reindex(s).fillna(0.0)
    out["valeur_sonatel"] = p[p["titre"] == "SNTS.sn"].groupby("date")["valeur"].sum().reindex(s).fillna(0.0)
    out["titres_echanges"] = g["titre"].nunique().reindex(s).fillna(0).astype(int)
    debut = premieres_cotations()
    out["titres_cotes"] = [int((debut <= d).sum()) for d in s]
    out["part_echangee"] = out["titres_echanges"] / out["titres_cotes"]
    cap = M.indice("CAPIBRVM")["Cloture"].astype(float) * 1e6        # en millions de FCFA dans le fichier
    out["capitalisation_veille"] = cap.reindex(cap.index.union(s)).ffill().reindex(s).shift(1)
    out["premier_titre"] = p.groupby("date")["valeur"].max().reindex(s) / out["valeur"].replace(0, np.nan)
    return out


def calendrier(dates: pd.DatetimeIndex | pd.Series) -> pd.DataFrame:
    """Variables de calendrier des hypothèses (02_hypotheses.md) pour des dates de séance."""
    d = pd.DatetimeIndex(dates)
    out = pd.DataFrame(index=d)
    jours = ["lun", "mar", "mer", "jeu", "ven"]
    for k, j in enumerate(jours):
        out[j] = (d.dayofweek == k).astype(float)
    out["saison"] = ((d.month >= 5) & (d.month <= 9)).astype(float)
    ram = np.zeros(len(d))
    fete = np.zeros(len(d))
    for x in CALENDRIER_HIJRI.itertuples():
        ram[(d >= x.ramadan) & (d < x.korite)] = 1.0
        for f in (x.korite, x.tabaski):
            fete[np.abs((d - f).days) <= FENETRE_FETE] = 1.0
    out["ramadan"] = ram
    out["fete"] = fete
    out["findec"] = ((d.month == 12) & (d.day >= 16)).astype(float)
    out["mois"] = d.month
    out["annee"] = d.year
    return out


@lru_cache(maxsize=1)
def detachements() -> pd.DataFrame:
    """Dividendes retenus : titre et date de détachement."""
    d = M.dividendes_retenus()[["Ticker", "Date_Detachement"]].dropna().copy()
    d["Date_Detachement"] = pd.to_datetime(d["Date_Detachement"])
    return d.rename(columns={"Ticker": "titre", "Date_Detachement": "detachement"})


def fenetre_detachement(p: pd.DataFrame, k: int = 5) -> pd.Series:
    """1 si la séance du couple titre-séance est à ``k`` séances au plus d'un détachement du titre."""
    s = seances()
    pos = pd.Series(np.arange(len(s)), index=s)
    rang = pos.reindex(p["date"]).to_numpy()
    out = np.zeros(len(p))
    det = detachements()
    for t, g in det.groupby("titre"):
        m = (p["titre"] == t).to_numpy()
        if not m.any():
            continue
        rd = np.array([int(s.searchsorted(x)) for x in g["detachement"] if s[0] <= x <= s[-1]])
        if not len(rd):
            continue
        r = rang[m]
        proche = (np.abs(r[:, None] - rd[None, :]) <= k).any(axis=1)
        out[m] = proche.astype(float)
    return pd.Series(out, index=p.index)


__all__ = ["DATA", "M", "CONTINU", "DEBUT", "FIN_FIXING", "CALENDRIER_HIJRI", "SEUIL_BLOC", "seances", "seances_fantomes", "panel_brut", "panel",
           "marche", "calendrier", "detachements", "fenetre_detachement", "premieres_cotations"]
