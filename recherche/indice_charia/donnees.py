"""Données de l'étude sur l'indice charia, tirées de GitHub au commit de la source ``brvm_charia``.

Source propre à l'étude (``recherche/sources.json``) : elle contient, en plus des cours, les postes des
états financiers lus dans les rapports publiés sur brvm.org (``data/rapports_societes/chiffres.csv``).

Tout est aligné sur les séances du BRVM Composite, colonnes au format ``SNTS.sn`` :

- ``cours`` : dernier cours connu, ajusté des divisions du nominal (aucun cours avant la première cotation) ;
- ``rendement_total`` : idem, dividendes nets retenus réinvestis à la clôture de la veille du détachement ;
- ``capitalisation`` : cours x nombre d'actions actuel, en millions de FCFA ;
- ``capitalisation_officielle`` : poids publiés x capitalisation de la BRVM (CAPIBRVM) depuis 2020, la
  précédente avant (contrôle de robustesse) ;
- ``postes`` : postes de bilan et de résultat par société, exercice et période, avec date de publication.
"""
from __future__ import annotations

import json
import re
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

SOURCE = "brvm_charia"
DATA = depot.data(SOURCE)
M = Marche(DATA)
DOSSIER = Path(__file__).resolve().parent

INDICATEURS = ["dettes_financieres", "dettes_fin_non_courantes", "dettes_fin_courantes", "tresorerie_passif",
               "tresorerie_actif", "titres_placement", "creances_clients", "total_bilan", "capitaux_propres",
               "revenus_financiers", "chiffre_affaires"]
# date de publication manquante : (années après l'exercice, mois, jour)
PUBLICATION_ESTIMEE = {"A": (1, 4, 30), "S1": (0, 9, 30)}
CLOTURE = {"A": (12, 31), "S1": (6, 30)}


def commit() -> str:
    return depot.sources()[SOURCE]["commit"]


@lru_cache(maxsize=1)
def seances() -> pd.DatetimeIndex:
    return M.seances()


@lru_cache(maxsize=1)
def brvmc() -> pd.Series:
    return M.indice("BRVMC")["Cloture"].astype(float)


@lru_cache(maxsize=1)
def cours() -> pd.DataFrame:
    """Dernier cours connu à chaque séance, rien avant la première cotation."""
    return M.sur_seances(M.clotures().sort_index())


@lru_cache(maxsize=1)
def societes() -> pd.DataFrame:
    """Nombre d'actions et flottant actuels (``data/societes``)."""
    lignes = []
    for f in sorted((DATA / "societes").glob("*_societe.json")):
        d = json.loads(f.read_text(encoding="utf-8"))

        def nombre(x):
            try:
                return float(re.sub(r"\s", "", str(x)).replace(",", ".").rstrip("%"))
            except ValueError:
                return np.nan
        lignes.append({"ticker": d.get("ticker"), "nom": d.get("Nom"), "actions": nombre(d.get("Nombre_Actions")),
                       "flottant": nombre(d.get("Flottant_Pct")) / 100})
    return pd.DataFrame(lignes).set_index("ticker")


@lru_cache(maxsize=1)
def capitalisation() -> pd.DataFrame:
    """Cours x nombre d'actions actuel, en millions de FCFA."""
    px = cours()
    nb = societes()["actions"].reindex(px.columns)
    return px.mul(nb, axis=1) / 1e6


@lru_cache(maxsize=1)
def capitalisation_officielle() -> pd.DataFrame:
    """Poids publiés x capitalisation de la BRVM, là où les deux existent (depuis 2020) ; ailleurs ``capitalisation``."""
    cap = capitalisation()
    w = pd.read_excel(DATA / "Composition_flottante.xlsx", sheet_name="Ponderations_totales")
    w["Date"] = pd.to_datetime(w["Date"], errors="coerce")
    w = w.dropna(subset=["Date"]).set_index("Date").sort_index()
    codes = {t.split(".")[0]: t for t in cap.columns}
    w = w.rename(columns=codes)[[c for c in w.columns if c in codes.values()]]
    total = M.indice("CAPIBRVM")["Cloture"].astype(float) / 1e6
    off = w.reindex(cap.index).mul(total.reindex(cap.index), axis=0)
    off = off.reindex(columns=cap.columns)
    return off.where(off > 0).combine_first(cap)


@lru_cache(maxsize=1)
def dividendes() -> pd.DataFrame:
    """Dividende net par titre, rangé à la séance de détachement (dividendes retenus)."""
    s = seances()
    d = M.dividendes_retenus().copy()
    k = s.searchsorted(pd.to_datetime(d["Date_Detachement"]).to_numpy())
    d = d[k < len(s)].assign(seance=s[k[k < len(s)]])
    tab = d.groupby(["seance", "Ticker"])["Montant_Net_FCFA"].sum().unstack()
    return tab.reindex(index=s, columns=cours().columns).fillna(0.0)


@lru_cache(maxsize=1)
def rendement_total() -> pd.DataFrame:
    """Cours ajusté pour réinvestir chaque dividende net à la clôture de la veille du détachement."""
    px = cours().copy()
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


@lru_cache(maxsize=1)
def activites() -> pd.DataFrame:
    return pd.read_csv(DOSSIER / "activites.csv", dtype=str, keep_default_na=False).set_index("ticker")


@lru_cache(maxsize=4)
def postes(report_mois: int = 0) -> pd.DataFrame:
    """Une ligne par société, exercice, période (A, S1) et poste : valeur (millions de FCFA), statut du
    document, date de clôture et date de publication du rapport où le poste a été lu. Date manquante :
    30 avril de l'exercice suivant (annuel) ou 30 septembre (semestre), décalée de ``report_mois`` (robustesse)."""
    c = pd.read_csv(DATA / "rapports_societes" / "chiffres.csv")
    c = c[c["periode"].isin(["A", "S1"]) & c["indicateur"].isin(INDICATEURS) & c["valeur"].notna()].copy()
    c["exercice"] = c["exercice"].astype(int)
    lue = pd.to_datetime(c["date_publication"], errors="coerce")
    est, clo = [], []
    for ex, per in zip(c["exercice"], c["periode"]):
        a, m, j = PUBLICATION_ESTIMEE[per]
        est.append(pd.Timestamp(ex + a, m, j) + pd.DateOffset(months=report_mois))
        mm, jj = CLOTURE[per]
        clo.append(pd.Timestamp(ex, mm, jj))
    c["publiee"] = lue.fillna(pd.Series(est, index=c.index))
    c["date_lue"] = lue.notna()
    c["cloture"] = clo
    c["audite"] = c["statut"].eq("audite")
    return c[["ticker", "exercice", "periode", "indicateur", "valeur", "audite", "publiee", "date_lue",
              "cloture"]].reset_index(drop=True)


def couverture() -> pd.DataFrame:
    """Postes lus par société et exercice annuel (phase 1) : 1 si lu."""
    p = postes()
    p = p[p["periode"] == "A"]
    return p.pivot_table(index=["ticker", "exercice"], columns="indicateur", values="valeur",
                         aggfunc="size").notna().astype(int).reindex(columns=INDICATEURS, fill_value=0)
