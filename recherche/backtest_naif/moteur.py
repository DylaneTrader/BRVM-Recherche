"""Moteur de backtest de l'étude : un même moteur, auquel on ajoute neuf contraintes de marché.

    C1 exécution en J+1            C2 séances sans échange et cours figés    C3 limite de ±7,5 %
    C4 participation au volume     C5 règlement-livraison (J+3, puis J+2)     C6 frais
    C7 dividendes nets d'IRVM      C8 divisions du nominal                    C9 cours aberrants

Sans contrainte, le moteur est le backtest naïf : signal et exécution au même cours de clôture, cours
publiés tels quels (dernier cours connu reporté), ni frais, ni dividendes, ni délai. Les règles sont celles
de ``02_hypotheses.md`` (figé le 12/12/2026).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
import pandas as pd

import donnees as D
from outils import FRAIS_BRVM, FRAIS_DCBR, delai_reglement, limite_atteinte

CONTRAINTES = ("C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9")
NOMS = {"C1": "Exécution en J+1", "C2": "Séances sans échange", "C3": "Limite de ±7,5 %",
        "C4": "Participation au volume", "C5": "Règlement-livraison", "C6": "Frais",
        "C7": "Dividendes nets", "C8": "Division du nominal", "C9": "Cours aberrants"}
COURTAGE = 0.005                       # courtage SGI, hypothèse de travail
FRAIS = FRAIS_BRVM + FRAIS_DCBR + COURTAGE
DEBUT, FIN = "2016-01-04", "2026-10-29"
HISTORIQUE_MIN, FENETRE_COTATION = 260, 20
ORDRE_MIN = 0.001                      # ordre inférieur à 0,1 % du portefeuille : non passé


@dataclass(frozen=True)
class Parametres:
    contraintes: frozenset = frozenset()
    frais: float = FRAIS
    participation: float = 0.10
    capital: float = 1e8
    debut: str = DEBUT
    fin: str = FIN
    fige: int = 3
    j3_partout: bool = False             # règlement en J+3 sur toute la période (analyse descriptive)

    def a(self, c: str) -> bool:
        return c in self.contraintes


# ---------------------------------------------------------------------------
# Données du moteur (tableaux numpy, séances x titres)
# ---------------------------------------------------------------------------

@dataclass
class Base:
    dates: pd.DatetimeIndex
    tickers: list
    brut: np.ndarray
    ajuste: np.ndarray
    aberrant: np.ndarray
    echangeable: np.ndarray
    valeur: np.ndarray
    div_ajuste: np.ndarray
    div_brut: np.ndarray
    paiements: dict = field(default_factory=dict)   # k_det -> [(j, k_pai, montant ajusté, montant brut)]
    eligible: np.ndarray | None = None
    delai: np.ndarray | None = None


@lru_cache(maxsize=4)
def base(fige: int = 3) -> Base:
    s = D.seances()
    cols = D.tickers()
    brut = D.clotures_brutes()[cols].to_numpy(float)
    b = Base(dates=s, tickers=cols, brut=brut, ajuste=D.clotures_ajustees()[cols].to_numpy(float),
             aberrant=D.aberrants()[cols].to_numpy(bool), echangeable=D.echangeable(fige)[cols].to_numpy(bool),
             valeur=D.valeurs_echangees()[cols].to_numpy(float), div_ajuste=D.matrice_dividendes("ajuste"),
             div_brut=D.matrice_dividendes("brut"))
    j = {t: i for i, t in enumerate(cols)}
    for x in D.dividendes().itertuples():
        b.paiements.setdefault(int(x.k_det), []).append((j[x.Ticker], int(x.k_pai), float(x.montant_ajuste),
                                                         float(x.montant_brut_nominal)))
    # éligibilité : première cotation au moins 260 séances plus tôt, une cotation dans les 20 dernières
    cote = np.isfinite(brut)
    premiere = np.where(cote.any(axis=0), cote.argmax(axis=0), len(s))
    k = np.arange(len(s))[:, None]
    recent = pd.DataFrame(cote).rolling(FENETRE_COTATION, min_periods=1).max().to_numpy() > 0
    b.eligible = (k - premiere[None, :] >= HISTORIQUE_MIN) & recent
    b.delai = np.array([delai_reglement(d) for d in s])
    return b


@lru_cache(maxsize=8)
def cours(c8: bool, c9: bool, fige: int = 3) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(cours publiés retenus, dernier cours connu, séance à la limite) pour une variante de données."""
    b = base(fige)
    pub = (b.ajuste if c8 else b.brut).copy()
    if c9:
        pub[b.aberrant] = np.nan
    px = pd.DataFrame(pub).ffill().to_numpy()
    ref = np.vstack([np.full((1, px.shape[1]), np.nan), px[:-1]])
    div = b.div_ajuste if c8 else b.div_brut
    lim = limite_atteinte(np.where(np.isfinite(pub), pub, ref), ref, np.where(np.isfinite(pub), div, 0.0))
    return pub, px, lim


# ---------------------------------------------------------------------------
# Stratégies : poids cibles à chaque date de rééquilibrage
# ---------------------------------------------------------------------------

def dates_reequilibrage(frequence: str, debut: int, fin: int, dates: pd.DatetimeIndex) -> list[int]:
    d = pd.Series(np.arange(len(dates)), index=dates)
    cle = dates.to_period("M") if frequence == "mois" else dates.to_period("W")
    derniers = d.groupby(cle).max().to_numpy()
    return sorted({debut, *[int(k) for k in derniers if debut <= k <= fin]})


def frequence(spec: tuple) -> str:
    return "mois" if spec[0] in ("pe", "mom") else "semaine"


@lru_cache(maxsize=256)
def poids_cibles(spec: tuple, c8: bool, c9: bool, debut: int, fin: int, fige: int = 3) -> dict:
    """Poids cibles {séance: vecteur} de la stratégie ``spec`` sur la série de cours de la variante.

    ("pe",) parts égales ; ("mom", L, saut) tiers supérieur du rendement entre L et ``saut`` séances avant ;
    ("mm", court, long) moyenne mobile courte au-dessus de la longue ; ("rev", L, n) les n plus faibles
    rendements sur L séances. Parts égales entre les titres retenus."""
    b = base(fige)
    _, px, _ = cours(c8, c9, fige)
    m = px.shape[1]
    if spec[0] == "mm":
        mc = pd.DataFrame(px).rolling(spec[1], min_periods=spec[1]).mean().to_numpy()
        ml = pd.DataFrame(px).rolling(spec[2], min_periods=spec[2]).mean().to_numpy()
    out = {}
    for k in dates_reequilibrage(frequence(spec), debut, fin, b.dates):
        el = b.eligible[k] & np.isfinite(px[k])
        w = np.zeros(m)
        if spec[0] == "pe":
            choix = np.flatnonzero(el)
        elif spec[0] == "mom":
            L, saut = spec[1], spec[2]
            r = px[k - saut] / px[k - L] - 1
            ok = el & np.isfinite(r)
            n = int(np.ceil(ok.sum() / 3))
            ordre = np.argsort(-np.where(ok, r, -np.inf), kind="stable")
            choix = ordre[:n]
        elif spec[0] == "mm":
            ok = el & np.isfinite(mc[k]) & np.isfinite(ml[k])
            choix = np.flatnonzero(ok & (mc[k] > ml[k]))
        elif spec[0] == "rev":
            L, n = spec[1], spec[2]
            r = px[k] / px[k - L] - 1
            ok = el & np.isfinite(r)
            ordre = np.argsort(np.where(ok, r, np.inf), kind="stable")
            choix = ordre[:min(n, int(ok.sum()))]
        else:
            raise ValueError(spec)
        if len(choix):
            w[choix] = 1.0 / len(choix)
        out[k] = w
    return out


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

@dataclass
class Resultat:
    valeur: pd.Series
    rendement_log: pd.Series
    stats: dict


def simuler(spec: tuple, p: Parametres = Parametres()) -> Resultat:
    b = base(p.fige)
    c = {x: p.a(x) for x in CONTRAINTES}
    pub, px, lim = cours(c["C8"], c["C9"], p.fige)
    k0 = int(b.dates.searchsorted(pd.Timestamp(p.debut)))
    k1 = int(b.dates.searchsorted(pd.Timestamp(p.fin), side="right")) - 1
    cibles = poids_cibles(spec, c["C8"], c["C9"], k0, k1, p.fige)
    frais = p.frais if c["C6"] else 0.0
    m = px.shape[1]
    paiements = b.paiements if c["C7"] else {}

    cash, recevable = p.capital, 0.0
    titres = np.zeros(m)
    bloques = np.zeros(m)
    ordres = np.zeros(m)
    especes_attente: dict[int, float] = {}
    liberations: dict[int, np.ndarray] = {}
    versements: dict[int, float] = {}
    valeurs = np.empty(k1 - k0 + 1)
    st = dict(echange=0.0, jours_ordre=0, bloque_c2=0, bloque_c3=0, partiel_c4=0, executions=0,
              ordres_annules=0, frais=0.0, dividendes=0.0)

    def valeur_portefeuille(k: int) -> float:
        en_titres = np.nansum(titres * np.where(np.isfinite(px[k]), px[k], 0.0))
        return cash + sum(especes_attente.values()) + recevable + en_titres

    def executer(k: int) -> None:
        nonlocal cash
        actifs = ordres != 0
        if not actifs.any():
            return
        prix = px[k]
        possible = actifs & np.isfinite(prix)
        st["jours_ordre"] += int(actifs.sum())
        if c["C2"]:
            st["bloque_c2"] += int((possible & ~b.echangeable[k]).sum())
            possible &= b.echangeable[k]
        plafond = np.full(m, np.inf)
        if c["C4"]:
            plafond = p.participation * b.valeur[k] / np.where(prix > 0, prix, np.nan)
            plafond = np.where(np.isfinite(plafond), plafond, 0.0)
        delai = 3 if p.j3_partout else int(b.delai[k])
        # ventes
        v = possible & (ordres < 0)
        if c["C3"]:
            st["bloque_c3"] += int((v & (lim[k] == -1)).sum())
            v &= lim[k] != -1
        if v.any():
            dispo = titres - (bloques if c["C5"] else 0.0)
            q = np.minimum(np.minimum(-ordres, np.maximum(dispo, 0.0)), plafond)
            q = np.where(v, q, 0.0)
            st["partiel_c4"] += int((v & (plafond < -ordres)).sum())
            produit = float(np.sum(q * np.nan_to_num(prix)))
            if produit > 0:
                titres[:] -= q
                ordres[:] += q
                net = produit * (1 - frais)
                st["frais"] += produit * frais
                st["echange"] += produit
                st["executions"] += int((q > 0).sum())
                if c["C5"]:
                    especes_attente[k + delai] = especes_attente.get(k + delai, 0.0) + net
                else:
                    cash += net
        # achats
        a = possible & (ordres > 0)
        if c["C3"]:
            st["bloque_c3"] += int((a & (lim[k] == 1)).sum())
            a &= lim[k] != 1
        if a.any() and cash > 0:
            q = np.where(a, np.minimum(ordres, plafond), 0.0)
            st["partiel_c4"] += int((a & (plafond < ordres)).sum())
            cout = q * np.nan_to_num(prix) * (1 + frais)
            total = float(cout.sum())
            if total > 0:
                if total > cash:
                    q *= cash / total
                    total = cash
                titres[:] += q
                ordres[:] -= q
                cash -= total
                st["frais"] += total * frais / (1 + frais)
                st["echange"] += total / (1 + frais)
                st["executions"] += int((q > 0).sum())
                if c["C5"]:
                    bloques[:] += q
                    liberations[k + delai] = liberations.get(k + delai, np.zeros(m)) + q
        ordres[np.abs(ordres * np.nan_to_num(prix)) < 1.0] = 0.0      # reliquats inférieurs à 1 FCFA

    for i, k in enumerate(range(k0, k1 + 1)):
        cash += especes_attente.pop(k, 0.0)
        if k in liberations:
            bloques -= liberations.pop(k)
        for j, k_pai, mt_adj, mt_brut in paiements.get(k, ()):
            montant = titres[j] * (mt_adj if c["C8"] else mt_brut)
            if montant > 0:
                recevable += montant
                versements[k_pai] = versements.get(k_pai, 0.0) + montant
                st["dividendes"] += montant
        if k in versements:
            x = versements.pop(k)
            cash += x
            recevable -= x
        executer(k)                      # ordres en attente des signaux précédents
        if k in cibles:
            if ordres.any():
                st["ordres_annules"] += int((ordres != 0).sum())
            v = valeur_portefeuille(k)
            prix = px[k]
            cible = np.where(np.isfinite(prix) & (prix > 0), cibles[k] * v / np.where(prix > 0, prix, 1.0), 0.0)
            ordres[:] = cible - titres
            ordres[np.abs(ordres * np.nan_to_num(prix)) < ORDRE_MIN * v] = 0.0
            if not c["C1"]:
                executer(k)
        valeurs[i] = valeur_portefeuille(k)

    dates = b.dates[k0:k1 + 1]
    serie = pd.Series(valeurs, index=dates)
    rl = np.log(serie / serie.shift(1)).fillna(np.log(valeurs[0] / p.capital))
    annees = len(dates) / 252
    st["rotation"] = st["echange"] / 2 / float(serie.mean()) / annees
    return Resultat(serie, rl, st)


def mesures(r: pd.Series) -> dict:
    """Rendement logarithmique annualisé, rendement composé, volatilité, Sharpe, perte maximale."""
    n = len(r)
    v = np.exp(r.cumsum())
    perte = float((v / v.cummax() - 1).min())
    vol = float(r.std(ddof=1) * np.sqrt(252))
    rl = float(r.mean() * 252)
    return {"rend_log": rl, "rend_compose": float(np.exp(rl) - 1), "volatilite": vol,
            "sharpe": rl / vol if vol > 0 else np.nan, "perte_max": perte, "n": n}
