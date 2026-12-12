"""Données de l'étude Black-Litterman, tirées de GitHub au commit figé de ``recherche/sources.json``.

Tout est aligné sur les séances du BRVM Composite, colonnes au format des fichiers (``SNTS_sn``) :

- ``cours`` : clôture ajustée des divisions du nominal, manquante les séances où le titre n'a pas coté ;
- ``cours_connu`` : dernier cours connu (valorisation) ;
- ``valeur_echangee`` : valeur échangée en FCFA (à défaut, volume en titres multiplié par la clôture) ;
- ``echange`` : vrai si le titre a coté avec un volume positif ;
- ``rendement_total`` : dernier cours connu, dividendes nets réinvestis à la clôture de la veille du
  détachement (les dividendes de la base commencent en 2016) ;
- ``dividendes`` : dividende net par titre et par séance de détachement (dividendes retenus) ;
- ``poids`` : poids de chaque titre dans la capitalisation (feuille ``Ponderations_totales``) ;
- ``liquide`` : 1 les séances avec échange, 0 les séances illiquides (``Marche.illiquide``).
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


def code(t: str) -> str:
    """``SNTS.sn`` -> ``SNTS_sn``."""
    return t.replace(".", "_", 1)


@lru_cache(maxsize=1)
def panneaux() -> dict:
    cours, valeurs, indice = M.panneaux()
    s = cours.index
    vol = {}
    for f in M.fichiers():
        t = f.name.replace("_historique.csv", "")
        d = M.action(t.replace("_", ".", 1))
        if "Volume_Titres" in d:
            v = pd.to_numeric(d["Volume_Titres"], errors="coerce")
            vol[t] = v[~v.index.duplicated()]
    vol = pd.DataFrame(vol).reindex(index=s, columns=cours.columns).fillna(0.0)
    valeur = valeurs.reindex(columns=cours.columns).fillna(0.0)
    valeur = valeur.where(valeur > 0, vol * cours.fillna(0.0))
    echange = cours.notna() & ((vol > 0) | (valeurs.reindex(columns=cours.columns).fillna(0) > 0))
    connu = cours.ffill()
    illiq = M.illiquide()
    illiq.columns = [code(c) for c in illiq.columns]
    liquide = (1.0 - illiq).reindex(index=s, columns=cours.columns)
    poids = M.poids().reindex(columns=cours.columns).fillna(0.0)
    poids = poids.reindex(poids.index.union(s)).ffill().reindex(s).fillna(0.0)
    return {"cours": cours, "cours_connu": connu, "valeur_echangee": valeur, "echange": echange,
            "liquide": liquide, "poids": poids, "indice": indice}


@lru_cache(maxsize=1)
def dividendes() -> pd.DataFrame:
    """Dividendes nets retenus (montants cohérents avec les cours), au nominal actuel, rangés par séance de
    détachement (première séance à la date annoncée ou après) ; une ligne par séance et par titre."""
    p = panneaux()
    s = p["cours"].index
    d = M.dividendes_retenus().copy()
    d["code"] = d["Ticker"].map(code)
    d = d[d["code"].isin(p["cours"].columns)]
    k = s.searchsorted(pd.to_datetime(d["Date_Detachement"]).to_numpy())
    d = d[k < len(s)].assign(seance=s[k[k < len(s)]])
    tab = d.groupby(["seance", "code"])["Montant_Net_FCFA"].sum().unstack().reindex(index=s, columns=p["cours"].columns)
    return tab.fillna(0.0)


@lru_cache(maxsize=1)
def rendement_total() -> pd.DataFrame:
    """Dernier cours connu, ajusté pour réinvestir chaque dividende net à la clôture de la veille."""
    p = panneaux()
    px = p["cours_connu"].copy()
    div = dividendes()
    for c in px.columns:
        x = px[c].to_numpy(dtype=float)
        dv = div[c].to_numpy(dtype=float)
        facteur = np.ones(len(x))
        for k in np.flatnonzero(dv > 0):
            if k == 0 or not np.isfinite(x[k - 1]) or x[k - 1] <= 0:
                continue
            f = 1 - dv[k] / x[k - 1]
            if 0 < f < 1:
                facteur[:k] *= f
        px[c] = x * facteur
    return px


def fins_de_mois() -> pd.DatetimeIndex:
    """Dernière séance de chaque mois."""
    s = panneaux()["cours"].index
    return pd.DatetimeIndex(pd.Series(s, index=s).groupby([s.year, s.month]).max().to_numpy())
