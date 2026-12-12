"""Données de l'étude « backtest naïf », tirées de GitHub au commit figé de ``recherche/sources.json``.

Toutes les matrices sont indexées par les séances du BRVM Composite (calendrier de la bourse) et ont une
colonne par titre (codes ``SNTS.sn``) :

- clôtures publiées brutes (sans l'ajustement de la division de Sonatel) et clôtures ajustées
  (``commun.marche.ajuster_cours``), manquantes les jours où le titre n'a pas de ligne ;
- séances échangeables : titre échangé et hors cours figé (``commun.marche.illiquide``) ;
- valeur échangée en FCFA (0 sans échange) ;
- dividendes retenus par ``commun.marche`` (nets d'IRVM), au nominal ajusté et au nominal brut ;
- cours aberrants (``outils.cours_aberrants``).

Aucun code de l'application de collecte n'est importé : seules ses données sont lues.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ICI = Path(__file__).resolve().parent
RECHERCHE = ICI.parent
for p in (str(RECHERCHE), str(ICI)):
    if p not in sys.path:
        sys.path.insert(0, p)

from commun import depot  # noqa: E402
from commun.marche import OPERATIONS, Marche, ajuster_cours, cours_fige, lire_brut  # noqa: E402
from outils import cours_aberrants  # noqa: E402

DATA = depot.data("brvm")
M = Marche(DATA)


@lru_cache(maxsize=1)
def seances() -> pd.DatetimeIndex:
    return M.seances()


def _sur_seances(series: dict[str, pd.Series]) -> pd.DataFrame:
    s = seances()
    return pd.DataFrame({t: x[~x.index.duplicated(keep="last")].reindex(s) for t, x in series.items()})


@lru_cache(maxsize=1)
def tickers() -> list[str]:
    return M.tickers()


@lru_cache(maxsize=1)
def clotures_brutes() -> pd.DataFrame:
    """Clôtures telles que publiées (lignes à clôture positive), sans ajustement de division."""
    out = {}
    for t in tickers():
        d = lire_brut(M.actions / f"{t.replace('.', '_', 1)}_historique.csv")
        c = pd.to_numeric(d["Cloture"], errors="coerce")
        out[t] = c[c > 0]
    return _sur_seances(out)


@lru_cache(maxsize=1)
def clotures_ajustees() -> pd.DataFrame:
    """Clôtures au nominal le plus récent (division de Sonatel du 26/10/2026)."""
    out = {}
    for t in tickers():
        d = ajuster_cours(lire_brut(M.actions / f"{t.replace('.', '_', 1)}_historique.csv"), t)
        c = pd.to_numeric(d["Cloture"], errors="coerce")
        out[t] = c[c > 0]
    return _sur_seances(out)


@lru_cache(maxsize=1)
def facteur_division() -> pd.DataFrame:
    """Rapport cours ajusté / cours brut (1/10 pour Sonatel avant la division, 1 ailleurs)."""
    f = (clotures_ajustees() / clotures_brutes()).ffill().bfill().fillna(1.0)
    return f.round(10)


@lru_cache(maxsize=4)
def echangeable(fige: int = 3) -> pd.DataFrame:
    """True si le titre a été échangé ce jour-là (volume positif) et n'est pas dans un cours figé
    (plus de ``fige`` clôtures égales de suite)."""
    s = seances()
    out = {}
    for t in tickers():
        a = M.action(t)
        actif = (a["Volume_Titres"].fillna(0) > 0) & ~cours_fige(a["Cloture"], fige)
        out[t] = actif[~actif.index.duplicated()].reindex(s, fill_value=False)
    return pd.DataFrame(out, index=s).astype(bool)


@lru_cache(maxsize=1)
def valeurs_echangees() -> pd.DataFrame:
    """Valeur échangée en FCFA par séance (0 sans ligne ou sans valeur)."""
    out = {}
    for t in tickers():
        d = lire_brut(M.actions / f"{t.replace('.', '_', 1)}_historique.csv")
        out[t] = pd.to_numeric(d.get("Volume_FCFA"), errors="coerce")
    return _sur_seances(out).fillna(0.0)


@lru_cache(maxsize=1)
def dividendes() -> pd.DataFrame:
    """Dividendes retenus (nets d'IRVM au taux du particulier quand le brut est publié), avec les indices
    de séance du détachement et du paiement, et le montant au nominal ajusté et au nominal brut."""
    d = M.dividendes_retenus().copy()
    s = seances()
    d = d[d["Ticker"].isin(tickers())]
    d["k_det"] = s.searchsorted(pd.to_datetime(d["Date_Detachement"]))
    d["k_pai"] = s.searchsorted(pd.to_datetime(d["Date_Paiement"]))
    d = d[(d["k_det"] > 0) & (d["k_det"] < len(s))].copy()
    d["k_pai"] = np.minimum(np.maximum(d["k_pai"], d["k_det"]), len(s) - 1)
    f = facteur_division()
    d["montant_ajuste"] = d["Montant_Net_FCFA"].astype(float)
    d["montant_brut_nominal"] = [m / f.iloc[k - 1][t] for m, k, t in
                                 zip(d["montant_ajuste"], d["k_det"], d["Ticker"])]
    return d.reset_index(drop=True)


def matrice_dividendes(nominal: str = "ajuste") -> np.ndarray:
    """Dividende net par action détaché à chaque séance (séances x titres)."""
    s, cols = seances(), tickers()
    m = np.zeros((len(s), len(cols)))
    col = "montant_ajuste" if nominal == "ajuste" else "montant_brut_nominal"
    j = {t: i for i, t in enumerate(cols)}
    for x in dividendes().itertuples():
        m[x.k_det, j[x.Ticker]] += getattr(x, col)
    return m


@lru_cache(maxsize=1)
def aberrants() -> pd.DataFrame:
    """True pour les cours aberrants (allers-retours impossibles sous la limite de ±7,5 %)."""
    adj = clotures_ajustees()
    det = {t: set(g["k_det"]) for t, g in dividendes().groupby("Ticker")}
    s = seances()
    out = {}
    for t in tickers():
        c = adj[t].dropna()
        k_det = {s[k] for k in det.get(t, set())}
        out[t] = cours_aberrants(c, k_det).reindex(s, fill_value=False)
    return pd.DataFrame(out, index=s).astype(bool)


@lru_cache(maxsize=1)
def premiere_cotation() -> pd.Series:
    return clotures_brutes().apply(lambda x: x.first_valid_index())


__all__ = ["DATA", "M", "OPERATIONS", "seances", "tickers", "clotures_brutes", "clotures_ajustees",
           "facteur_division", "echangeable", "valeurs_echangees", "dividendes", "matrice_dividendes",
           "aberrants", "premiere_cotation"]
