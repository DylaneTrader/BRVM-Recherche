"""Données de l'étude des régimes de marché, tirées de GitHub au commit figé de ``recherche/sources.json``.

- BRVM Composite publié (indice de cours), sur ses seules séances ;
- BRVM Composite dividendes réinvestis : rendement publié de l'indice plus le rendement en dividendes du marché
  le jour du détachement (poids de la veille x dividende net / cours de la veille), comme dans l'étude Fear &
  Greed (réécrit ici pour que l'étude reste autonome) ;
- cours des actions (manquants les jours sans échange, jamais inventés), au nominal actuel (``commun.marche``) ;
- séances illiquides par titre (``commun.marche``) ;
- indice des titres liquides : chaque séance, les ``N_LIQUIDES`` titres qui ont eu le moins de séances illiquides
  sur les 250 séances précédentes (parmi ceux cotés depuis au moins 250 séances), pondérés par leur
  capitalisation de la veille.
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
N_LIQUIDES = 10
FENETRE_LIQUIDITE = 250
SAUT_MAX = 0.25


@lru_cache(maxsize=1)
def base() -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """(cours, valeurs FCFA, BRVM Composite) sur les séances publiées de l'indice."""
    return M.panneaux()


def brvmc() -> pd.Series:
    return base()[2].astype(float).rename("brvmc")


@lru_cache(maxsize=1)
def poids() -> pd.DataFrame:
    return M.poids()


@lru_cache(maxsize=1)
def illiquide() -> pd.DataFrame:
    """1 séance illiquide (aucun échange ou cours figé), 0 sinon, NaN avant la première cotation ; colonnes au
    format des fichiers (``SNTS_sn``)."""
    cours, _, _ = base()
    m = M.illiquide()
    m.columns = [c.replace(".", "_") for c in m.columns]
    return m.reindex(index=cours.index, columns=cours.columns)


@lru_cache(maxsize=1)
def rendement_dividendes() -> pd.Series:
    """Rendement en dividendes du marché à chaque séance (0 hors détachement)."""
    cours, _, _ = base()
    px = cours.ffill()
    s = px.index
    w = poids().reindex(s, method="ffill").reindex(columns=px.columns).fillna(0.0).shift(1)
    rd = pd.DataFrame(0.0, index=s, columns=px.columns)
    d = M.dividendes_retenus().copy()
    d["Date_Detachement"] = pd.to_datetime(d["Date_Detachement"])
    for t, g in d.groupby("Ticker"):
        code = t.replace(".", "_")
        if code not in px.columns:
            continue
        for jour, montant in zip(g["Date_Detachement"], g["Montant_Net_FCFA"]):
            k = int(s.searchsorted(jour))
            veille = px[code].iloc[k - 1] if 0 < k < len(s) else np.nan
            if np.isfinite(veille) and veille > 0 and np.isfinite(montant):
                rd.iloc[k, rd.columns.get_loc(code)] += float(montant) / veille
    return (w.fillna(0.0) * rd).sum(axis=1)


def brvmc_rt() -> pd.Series:
    """BRVM Composite dividendes réinvestis (reconstitué), à l'échelle de l'indice publié au départ."""
    ix = brvmc()
    return (ix.iloc[0] * ((1 + ix.pct_change().fillna(0.0)) * (1 + rendement_dividendes())).cumprod()).rename("brvmc_rt")


@lru_cache(maxsize=1)
def liquides() -> pd.DataFrame:
    """1 si le titre fait partie des ``N_LIQUIDES`` plus liquides à la séance, 0 sinon. Classement sur les 250
    séances précédentes (sans la séance elle-même) : part des séances illiquides croissante, puis, à égalité,
    valeur échangée en FCFA décroissante (les égalités sont fréquentes depuis 2021, quand beaucoup de titres
    s'échangent chaque jour)."""
    il = illiquide()
    _, valeurs, _ = base()
    part = il.shift(1).rolling(FENETRE_LIQUIDITE, min_periods=FENETRE_LIQUIDITE).mean()
    val = valeurs.reindex(columns=il.columns).fillna(0.0).shift(1).rolling(FENETRE_LIQUIDITE, min_periods=1).sum()
    cle = part - val.rank(axis=1, pct=True) * 1e-6      # départage par la valeur échangée
    rang = cle.where(part.notna()).rank(axis=1, method="first")
    return ((rang <= N_LIQUIDES) & part.notna()).astype(float)


@lru_cache(maxsize=1)
def indice_liquides() -> pd.Series:
    """Indice de cours des titres liquides, pondéré par les capitalisations de la veille (poids renormalisés sur
    les titres retenus qui ont un cours), base 100 à sa première séance calculable. Un rendement quotidien de
    plus de ``SAUT_MAX`` en valeur absolue, impossible sous la limite de variation de 7,5 % hors opération sur
    titres, est écarté (cours erronés en aller-retour, divisions non intégrées)."""
    cours, _, _ = base()
    px = cours.ffill()
    r = px.pct_change(fill_method=None)
    r = r.where(r.abs() <= SAUT_MAX)                 # erreur de cours ou opération sur titres : rendement écarté
    sel = liquides()
    w = poids().reindex(px.index, method="ffill").reindex(columns=px.columns).fillna(0.0).shift(1)
    w = w.where((sel > 0) & r.notna() & (w > 0), 0.0)
    den = w.sum(axis=1)
    jour = (w.div(den.where(den > 0), axis=0) * r.fillna(0.0)).sum(axis=1)
    debut = den[den > 0].index[0]
    jour = jour.loc[debut:]
    jour.iloc[0] = 0.0
    return (100 * (1 + jour).cumprod()).rename("liquides")


def hebdomadaire(s: pd.Series) -> pd.Series:
    """Dernière valeur de chaque semaine (vendredi)."""
    return s.resample("W-FRI").last().dropna()


def mensuel(s: pd.Series) -> pd.Series:
    return s.resample("ME").last().dropna()


__all__ = ["DATA", "M", "base", "brvmc", "brvmc_rt", "poids", "illiquide", "rendement_dividendes", "liquides",
           "indice_liquides", "hebdomadaire", "mensuel", "N_LIQUIDES"]
