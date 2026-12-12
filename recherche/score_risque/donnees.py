"""Données et méthode de l'étude du score de risque, tirées de GitHub au commit figé de ``recherche/sources.json``.

Réécriture indépendante (aucun import du dépôt de collecte ni de l'application) du score de risque décrit dans
``quant/performances.py`` de Scraper-BRVM (fonctions ``mesures_risque``, ``score_risque``, ``liquidite``) :

- cours : clôtures sur les séances du BRVM Composite, dernier cours connu les jours sans échange, rien avant la
  première cotation ; dividendes nets réinvestis à la clôture de la veille du détachement (dividendes retenus de
  ``commun.marche``, connus depuis juin 2016) ; divisions du nominal ajustées (``commun.marche``) ;
- fenêtre : de la dernière séance antérieure ou égale à ``fin`` moins 1, 3 ou 5 ans (``base``) à ``fin`` ; un titre
  sans cours à ``base`` n'a pas de mesure ;
- rendements hebdomadaires : dernier cours de chaque semaine (vendredi) rapporté à celui de la semaine précédente ;
- volatilité : écart-type des rendements hebdomadaires x racine de 52 ; volatilité baissière : racine de la moyenne
  des carrés des écarts négatifs au taux sans risque hebdomadaire (3 % l'an), x racine de 52 ; VaR à 95 % : quantile
  à 5 % des rendements hebdomadaires ; CVaR : moyenne des rendements hebdomadaires inférieurs ou égaux à la VaR ;
- sur les cours de chaque séance : perte maximale (plus fort recul depuis un plus haut) et indice d'ulcère (racine de
  la moyenne des reculs au carré) ;
- score : moyenne des rangs centiles (0 à 100) des cinq mesures orientées dans le sens du risque, s'il en reste au
  moins trois ; titres peu liquides (plus de 40 % de séances illiquides dans la fenêtre) écartés du groupe comparé.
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

TAUX_SANS_RISQUE = 0.03
SEUIL_ILLIQUIDE = 0.40
SEMAINES = 52
MESURES = (("volatilite", 1), ("volatilite_baissiere", 1), ("perte_max", -1), ("cvar95", -1), ("ulcere", 1))
NOMS = {"volatilite": "Volatilité", "volatilite_baissiere": "Volatilité baissière", "perte_max": "Perte maximale",
        "cvar95": "CVaR 95 %", "ulcere": "Indice d'ulcère"}


@lru_cache(maxsize=1)
def base() -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """(cours bruts, valeurs FCFA, BRVM Composite) sur les séances de l'indice ; colonnes ``SNTS_sn``."""
    return M.panneaux()


def seances() -> pd.DatetimeIndex:
    return base()[0].index


@lru_cache(maxsize=1)
def dividendes() -> pd.DataFrame:
    d = M.dividendes_retenus().copy()
    d["Date_Detachement"] = pd.to_datetime(d["Date_Detachement"])
    return d


SEUIL_ANOMALIE = 0.40      # variation d'une séance d'échange à la suivante
RETOUR = 0.10              # aller-retour : la séance suivante revient à moins de 10 % du cours d'avant


@lru_cache(maxsize=1)
def nettoyage() -> tuple[pd.DataFrame, pd.DataFrame]:
    """(cours nettoyés, journal). Sur les séances cotées de chaque titre : une variation de plus de 40 % suivie,
    à la séance cotée suivante, d'un retour à moins de 10 % du cours d'avant est une erreur de saisie (le cours
    est retiré, donc remplacé par le précédent) ; une variation de plus de 40 % restante, sans dividende retenu
    ce jour-là qui explique au moins la moitié de la baisse, est une anomalie (titre écarté des fenêtres qui la
    contiennent). Règle propre à l'étude, à déplacer dans commun/ si elle est retenue."""
    cours = base()[0].copy()
    dv = dividendes()
    journal = []
    for c in cours.columns:
        x = cours[c].dropna()
        for _ in range(3):                       # allers-retours successifs
            r = x / x.shift(1) - 1
            retour = (x.shift(-1) / x.shift(1) - 1).abs()
            faux = (r.abs() > SEUIL_ANOMALIE) & (retour < RETOUR)
            if not faux.any():
                break
            for d in x.index[faux]:
                journal.append({"titre": c, "date": d, "variation": float(r[d]), "type": "aller-retour"})
            x = x[~faux]
        r = x / x.shift(1) - 1
        t = c.replace("_", ".", 1)
        for d in x.index[r.abs() > SEUIL_ANOMALIE]:
            avant, apres = float(x.shift(1)[d]), float(x[d])
            m = dv[(dv["Ticker"] == t) & (dv["Date_Detachement"] == d)]
            explique = len(m) and avant > apres and float(m["Montant_Net_FCFA"].iloc[0]) >= 0.5 * (avant - apres)
            journal.append({"titre": c, "date": d, "variation": float(r[d]),
                            "type": "dividende" if explique else "anomalie"})
        cours[c] = x.reindex(cours.index)
    return cours, pd.DataFrame(journal, columns=["titre", "date", "variation", "type"])


def anomalies() -> pd.DataFrame:
    j = nettoyage()[1]
    return j[j["type"] == "anomalie"]


def titres_anomalie(debut, fin) -> set[str]:
    """Titres ayant une anomalie (variation non expliquée de plus de 40 %) dans ]debut, fin]."""
    a = anomalies()
    a = a[(a["date"] > pd.Timestamp(debut)) & (a["date"] <= pd.Timestamp(fin))]
    return set(a["titre"])


@lru_cache(maxsize=4)
def prix(avec_dividendes: bool = True, nettoye: bool = True) -> pd.DataFrame:
    """Dernier cours connu à chaque séance (rien avant la première cotation), dividendes nets réinvestis si
    demandé : les cours antérieurs au détachement sont multipliés par 1 - dividende / cours de la veille.
    ``nettoye`` : allers-retours retirés (``nettoyage``)."""
    cours = nettoyage()[0] if nettoye else base()[0]
    px = cours.ffill()
    if not avec_dividendes:
        return px
    s = px.index
    for t, g in dividendes().groupby("Ticker"):
        code = t.replace(".", "_", 1)
        if code not in px.columns:
            continue
        x = px[code].to_numpy(dtype=float)
        f_tot = np.ones(len(s))
        for jour, montant in zip(g["Date_Detachement"], g["Montant_Net_FCFA"]):
            k = int(s.searchsorted(jour))
            if k == 0 or k >= len(s) or not np.isfinite(x[k - 1]) or x[k - 1] <= 0 or not np.isfinite(montant):
                continue
            f = 1 - float(montant) / x[k - 1]
            if 0 < f < 1:
                f_tot[:k] *= f
        px[code] = x * f_tot
    return px


@lru_cache(maxsize=1)
def illiquide() -> pd.DataFrame:
    """1 séance sans échange ou à cours figé, 0 sinon, NaN avant la première cotation ; colonnes ``SNTS_sn``."""
    m = M.illiquide()
    m.columns = [c.replace(".", "_", 1) for c in m.columns]
    return m.reindex(seances())


def date_base(fin: pd.Timestamp, ans: int) -> pd.Timestamp | None:
    s = seances()
    avant = s[s <= pd.Timestamp(fin) - pd.DateOffset(years=ans)]
    return avant.max() if len(avant) else None


def liquidite(debut, fin) -> pd.Series:
    """Part des séances illiquides de chaque titre dans ]debut, fin] (depuis sa première cotation)."""
    m = illiquide()
    return m.loc[(m.index > pd.Timestamp(debut)) & (m.index <= pd.Timestamp(fin))].mean()


def hebdomadaires(px: pd.DataFrame, debut, fin) -> pd.DataFrame:
    sub = px.loc[pd.Timestamp(debut):pd.Timestamp(fin)]
    return sub.resample("W-FRI").last().pct_change(fill_method=None).iloc[1:]


def mesures(px: pd.DataFrame, debut, fin, taux: float = TAUX_SANS_RISQUE, frequence: str = "hebdo") -> pd.DataFrame:
    """Les cinq mesures du score (et quelques autres) de chaque titre entre deux séances. ``frequence`` : « hebdo »
    (méthode de l'application) ou « quotidien » (volatilités et CVaR sur les rendements de chaque séance,
    annualisés par racine de 250, pour la comparaison de fréquence)."""
    debut, fin = pd.Timestamp(debut), pd.Timestamp(fin)
    sub = px.loc[debut:fin]
    ok = sub.iloc[0] > 0
    if frequence == "hebdo":
        r, n_an = hebdomadaires(px, debut, fin), SEMAINES
    else:
        r, n_an = sub.pct_change(fill_method=None).iloc[1:], 250
    rf = (1 + taux) ** (1 / n_an) - 1
    dd = sub / sub.cummax() - 1
    out = pd.DataFrame(index=px.columns)
    out["volatilite"] = r.std(ddof=1) * np.sqrt(n_an)
    ecart = (r - rf).clip(upper=0).where(r.notna())
    out["volatilite_baissiere"] = np.sqrt((ecart ** 2).mean()) * np.sqrt(n_an)
    out["perte_max"] = dd.min()
    out["ulcere"] = np.sqrt((dd ** 2).mean())
    out["var95"] = r.quantile(0.05)
    out["cvar95"] = r.where(r.le(out["var95"], axis=1)).mean()
    out["n_rendements"] = r.notna().sum()
    out.loc[~ok] = np.nan
    return out


def centile(s: pd.Series) -> pd.Series:
    """Rang de 0 (la plus faible) à 100 (la plus forte), rangs moyens en cas d'égalité."""
    n = s.notna().sum()
    if n <= 1:
        return pd.Series(np.where(s.notna(), 50.0, np.nan), index=s.index)
    return (s.rank(method="average") - 1) / (n - 1) * 100


def rangs(m: pd.DataFrame, mesures_score=MESURES) -> pd.DataFrame:
    return pd.DataFrame({c: centile(m[c] * sens) for c, sens in mesures_score})


def score(m: pd.DataFrame, mesures_score=MESURES) -> pd.Series:
    """Score de 0 (le moins risqué du groupe) à 100 : moyenne des rangs, s'il y en a au moins trois."""
    r = rangs(m, mesures_score)
    return r.mean(axis=1, skipna=True).where(r.notna().sum(axis=1) >= min(3, len(mesures_score)))


def groupe(fin, ans: int, px: pd.DataFrame | None = None, seuil: float | None = SEUIL_ILLIQUIDE,
           taux: float = TAUX_SANS_RISQUE, exclure_anomalies: bool = True, frequence: str = "hebdo") -> pd.DataFrame:
    """Mesures, part illiquide et score des titres comparés à la date ``fin`` sur ``ans`` années : titres cotés à
    la date de base, au plus ``seuil`` de séances illiquides (None : aucun filtre)."""
    px = prix(True) if px is None else px
    b = date_base(fin, ans)
    if b is None:
        return pd.DataFrame()
    m = mesures(px, b, fin, taux, frequence)
    if exclure_anomalies:
        m = m.drop(index=[c for c in titres_anomalie(b, fin) if c in m.index])
    m["illiquide"] = liquidite(b, fin).reindex(m.index)
    m = m[m["volatilite"].notna()]
    if seuil is not None:
        m = m[m["illiquide"] <= seuil]
    m["score"] = score(m)
    return m


def dates_trimestres(debut=None, fin=None) -> pd.DatetimeIndex:
    """Dernière séance de chaque trimestre civil."""
    s = seances()
    d = pd.Series(s, index=s).groupby(s.to_period("Q")).max()
    d = pd.DatetimeIndex(d.values)
    if debut is not None:
        d = d[d >= pd.Timestamp(debut)]
    if fin is not None:
        d = d[d <= pd.Timestamp(fin)]
    return d
