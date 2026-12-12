"""Données de l'étude du détachement du dividende, tirées de GitHub au commit figé de ``recherche/sources.json``.

- calendrier des séances (BRVM Composite), cours de clôture des seules séances où le titre a été échangé
  (une séance sans échange n'a pas de ligne : son cours n'est jamais inventé), valeurs échangées en FCFA ;
- dividendes datés et contrôlés par ``commun.marche`` (montant net, au nominal actuel), avec le pays de
  cotation de la société, la nature du montant publié et le brut reconstitué (analyse E2) ;
- marché reconstitué pondéré par les capitalisations de la veille, dividendes nets réinvestis, dont on
  retire le titre de chaque événement (rendement « hors titre ») ; BRVM Composite publié pour la robustesse.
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

# IRVM sur les dividendes par pays de cotation et par exercice (hypothèse de travail de l'analyse E2) :
# Sika Finance, « Dividendes/coupons à la BRVM : les différents taux d'imposition pour chaque pays de
# l'UEMOA », 13/08/2019. Niger absent de la source : 10 % par hypothèse signalée. Togo : taux des personnes
# physiques (3 %) depuis l'exercice 2018, 10 % avant. Les bruts ivoiriens publiés (exercices 2024 et
# suivants) sont pris tels quels.
PAYS = {"ci": "Côte d'Ivoire", "sn": "Sénégal", "bf": "Burkina Faso", "bj": "Bénin", "ml": "Mali",
        "ne": "Niger", "tg": "Togo"}


def taux_irvm(pays: str, exercice: int) -> float:
    """Taux d'IRVM (fraction) retenu à la source sur un dividende publié net."""
    if pays == "ci":
        return 0.10
    if pays == "sn":
        return 0.10
    if pays == "bf":
        return 0.125
    if pays == "ml":
        return 0.10 if exercice <= 2016 else 0.07
    if pays == "bj":
        return 0.07 if exercice <= 2017 else 0.05
    if pays == "tg":
        return 0.10 if exercice <= 2017 else 0.03
    if pays == "ne":
        return 0.10
    raise ValueError(pays)


@lru_cache(maxsize=1)
def seances() -> pd.DatetimeIndex:
    return M.seances()


@lru_cache(maxsize=1)
def evenements() -> pd.DataFrame:
    """Dividendes datés, de montant positif, avec un cours la veille (``controle_dividendes``), sans
    sélection sur la baisse du cours."""
    d = M.controle_dividendes().copy()
    d = d[~d["statut"].isin(["sans_cours", "apres_fin"])].copy()
    d["pays"] = d["Ticker"].str.split(".").str[1]
    d["exercice"] = pd.to_numeric(d["Exercice"], errors="coerce").astype(int)
    d["estime"] = d["Detachement_Estime"].astype(str).str.lower().isin(["true", "1"])
    d["brut_publie"] = d["Nature_Montant"].eq("brut")
    taux = np.array([taux_irvm(p, e) for p, e in zip(d["pays"], d["exercice"])])
    d["taux_irvm"] = np.where(d["brut_publie"], np.nan, taux)
    d["D"] = d["Montant_Net_FCFA"].astype(float)
    d["D_brut"] = np.where(d["brut_publie"], d["Montant_Brut_FCFA"], d["D"] / (1 - taux))
    d["taux_implicite"] = 1 - d["D"] / d["D_brut"]
    d = d.sort_values(["Date_Detachement", "Ticker"]).reset_index(drop=True)
    d["id"] = d["Ticker"] + " " + d["Date_Detachement"].dt.strftime("%Y-%m-%d")
    return d


@lru_cache(maxsize=1)
def echanges() -> tuple[pd.DataFrame, pd.DataFrame]:
    """(clôtures, valeurs échangées en FCFA) sur le calendrier des séances, colonnes ``SNTS.sn`` : clôture
    manquante et valeur nulle quand le titre n'a pas été échangé (aucun titre, ou ligne absente)."""
    s = seances()
    cl, val = {}, {}
    for t in M.tickers():
        a = M.action(t)
        if a.empty:
            continue
        ech = a["Volume_Titres"].fillna(0) > 0
        cl[t] = a["Cloture"].where(ech).reindex(s)
        v = a["Volume_FCFA"] if "Volume_FCFA" in a else a["Volume_Titres"] * a["Cloture"]
        val[t] = v.where(ech, 0.0).reindex(s).fillna(0.0)
    return pd.DataFrame(cl), pd.DataFrame(val)


@lru_cache(maxsize=1)
def rendements_reinvestis() -> pd.DataFrame:
    """Rendements journaliers par titre, dividendes nets réinvestis (dividendes retenus par ``commun``),
    calculés sur le dernier cours connu : rendement nul une séance sans échange."""
    cl, _ = echanges()
    px = cl.ffill()
    r = px.pct_change(fill_method=None)
    s = px.index
    for x in M.dividendes_retenus().itertuples():
        if x.Ticker not in px.columns:
            continue
        k = int(s.searchsorted(x.Date_Detachement))
        if 0 < k < len(s):
            veille = px[x.Ticker].iloc[k - 1]
            if np.isfinite(veille) and veille > 0:
                r.iloc[k, r.columns.get_loc(x.Ticker)] += float(x.Montant_Net_FCFA) / veille
    return r


@lru_cache(maxsize=1)
def poids_veille() -> pd.DataFrame:
    """Poids de capitalisation de la veille, colonnes ``SNTS.sn``, nuls là où le rendement est inconnu."""
    w = M.poids()
    w.columns = [c.replace("_", ".", 1) for c in w.columns]
    r = rendements_reinvestis()
    w = w.reindex(r.index, method="ffill").reindex(columns=r.columns).fillna(0.0).shift(1)
    return w.where(r.notna() & (w > 0), 0.0)


@lru_cache(maxsize=1)
def marche_somme() -> tuple[pd.Series, pd.Series]:
    """(somme des poids x rendements, somme des poids) par séance : le rendement du marché hors titre i
    vaut (S - w_i r_i) / (W - w_i)."""
    r = rendements_reinvestis().fillna(0.0)
    w = poids_veille()
    return (w * r).sum(axis=1), w.sum(axis=1)


def rendement_marche_hors(ticker: str) -> pd.Series:
    """Rendement journalier du marché reconstitué (dividendes réinvestis) sans le titre ``ticker``."""
    S, W = marche_somme()
    r = rendements_reinvestis()[ticker].fillna(0.0) if ticker in rendements_reinvestis() else 0.0
    w = poids_veille()[ticker] if ticker in poids_veille() else 0.0
    den = W - w
    return ((S - w * r) / den.where(den > 0)).fillna(0.0)


@lru_cache(maxsize=1)
def brvmc() -> pd.Series:
    """Rendement journalier du BRVM Composite publié (indice de cours)."""
    ind = M.indice("BRVMC")["Cloture"].reindex(seances())
    return ind.pct_change(fill_method=None).fillna(0.0)


__all__ = ["DATA", "M", "PAYS", "taux_irvm", "seances", "evenements", "echanges", "rendements_reinvestis",
           "rendement_marche_hors", "brvmc"]
