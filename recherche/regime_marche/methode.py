"""Méthode de régime étudiée, réécrite à l'identique de l'application (``mm_50_200_filtre``), sans l'importer.

Trois comparaisons, chacune filtrée par une bande de 1 % et trois séances de confirmation :
- direction : prix et MM200 (tendance de fond) ;
- structure : MM50 et MM200 ;
- court terme : prix et MM50.

| Direction | MM50 et MM200 | Prix et MM50 | Régime               |
|-----------|---------------|--------------|----------------------|
| haussière | au-dessus     | au-dessus    | Strong Bull          |
| haussière | au-dessus     | en dessous   | Correction           |
| haussière | en dessous    | indifférent  | Transition haussière |
| baissière | au-dessus     | indifférent  | Transition baissière |
| baissière | en dessous    | au-dessus    | Rebond               |
| baissière | en dessous    | en dessous   | Strong Bear          |

La participation MM200 est la part des titres cotés depuis au moins 200 séances dont le dernier cours dépasse
leur propre MM200 ; zones : faible (au plus 40 %), mitigée, large (au moins 60 %).

Les noms des régimes restent ceux de l'application, en anglais pour les deux extrêmes.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MM_MOYEN, MM_LONG = 50, 200
BANDE = 0.01
CONFIRMATION = 3
PART_BAS, PART_HAUT = 40, 60
ORDRE = ["Strong Bull", "Correction", "Transition haussière", "Transition baissière", "Rebond", "Strong Bear"]
HAUSSIER = {r: i < 3 for i, r in enumerate(ORDRE)}
CODE = {"Strong Bull": "sbu", "Correction": "cor", "Transition haussière": "trh", "Transition baissière": "trb",
        "Rebond": "reb", "Strong Bear": "sbe"}


def au_dessus(x: pd.Series, y: pd.Series, bande: float = BANDE, confirmation: int = CONFIRMATION) -> pd.Series:
    """État « x au-dessus de y » (1 ou 0). Il ne bascule que si x dépasse y de plus de ``bande`` (dans un sens
    ou dans l'autre) pendant ``confirmation`` séances consécutives ; sinon l'état précédent est conservé. Départ :
    position brute à la première séance où y est calculable. Manquant tant que y ne l'est pas."""
    haut = (x > y * (1 + bande)).astype(int).rolling(confirmation).min() == 1
    bas = (x < y * (1 - bande)).astype(int).rolling(confirmation).min() == 1
    etat = pd.Series(np.nan, index=x.index)
    etat[haut] = 1.0
    etat[bas] = 0.0
    valide = x.notna() & y.notna()
    etat = etat.where(valide)
    if valide.any():
        debut = valide.idxmax()
        if pd.isna(etat[debut]):
            etat[debut] = float(x[debut] > y[debut])
    return etat.ffill().where(valide)


def classer(indice: pd.Series, mm_moyen: int = MM_MOYEN, mm_long: int = MM_LONG, bande: float = BANDE,
            confirmation: int = CONFIRMATION) -> pd.DataFrame:
    """Colonnes : prix, mm_moyen, mm_long, direction, structure, court_terme, regime (manquant avant ``mm_long``
    séances)."""
    p = indice.dropna().sort_index().astype(float)
    mm, ml = p.rolling(mm_moyen).mean(), p.rolling(mm_long).mean()
    d = au_dessus(p, ml, bande, confirmation)
    s = au_dessus(mm, ml, bande, confirmation)
    c = au_dessus(p, mm, bande, confirmation)
    r = pd.Series(np.nan, index=p.index, dtype=object)
    r[(d == 1) & (s == 1) & (c == 1)] = "Strong Bull"
    r[(d == 1) & (s == 1) & (c == 0)] = "Correction"
    r[(d == 1) & (s == 0)] = "Transition haussière"
    r[(d == 0) & (s == 1)] = "Transition baissière"
    r[(d == 0) & (s == 0) & (c == 1)] = "Rebond"
    r[(d == 0) & (s == 0) & (c == 0)] = "Strong Bear"
    return pd.DataFrame({"prix": p, "mm_moyen": mm, "mm_long": ml, "direction": d, "structure": s,
                         "court_terme": c, "regime": r})


def classer_rapide(prix: np.ndarray, mm_moyen: int = MM_MOYEN, mm_long: int = MM_LONG, bande: float = BANDE,
                   confirmation: int = CONFIRMATION) -> np.ndarray:
    """Même classement que ``classer`` sur un tableau numpy (simulations) : codes 0 à 5 dans l'ordre de
    ``ORDRE``, -1 avant la première séance calculable. Vérifié égal à ``classer`` dans ``etude.py``."""
    s = pd.Series(prix)
    t = classer(s, mm_moyen, mm_long, bande, confirmation)
    code = {r: i for i, r in enumerate(ORDRE)}
    return t["regime"].map(code).fillna(-1).astype(int).to_numpy()


def episodes(regimes: pd.Series) -> pd.DataFrame:
    """Une ligne par épisode (suite de séances consécutives dans le même régime) : régime, début, fin, durée."""
    r = regimes.dropna()
    seg = (r != r.shift()).cumsum()
    g = r.groupby(seg)
    return pd.DataFrame({"regime": g.first(), "debut": g.apply(lambda x: x.index[0]),
                         "fin": g.apply(lambda x: x.index[-1]), "duree": g.size()}).reset_index(drop=True)


def participation(cours: pd.DataFrame, n: int = MM_LONG) -> pd.Series:
    """Part (en %) des titres cotés depuis au moins ``n`` séances dont le dernier cours dépasse leur MM ``n`` (au
    moins 90 % de la fenêtre renseignée), comme dans l'application."""
    cf = cours.ffill()
    cote = cf.notna().rolling(n).sum() >= n
    mm = cf.rolling(n, min_periods=int(n * 0.9)).mean()
    return ((cf > mm) & cote).sum(axis=1) / cote.sum(axis=1).replace(0, np.nan) * 100


def zone_participation(pct: pd.Series) -> pd.Series:
    z = pd.Series("Mitigée", index=pct.index, dtype=object)
    z[pct >= PART_HAUT] = "Large"
    z[pct <= PART_BAS] = "Faible"
    return z.where(pct.notna())
