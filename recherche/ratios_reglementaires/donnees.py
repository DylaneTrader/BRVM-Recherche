"""Données de l'étude des ratios réglementaires, tirées de GitHub au commit figé de ``recherche/sources.json``.

- clôtures des actions ajustées des divisions du nominal (``commun.marche``), dernier cours connu les jours
  sans échange (rendement nul ces jours-là), sur les séances du BRVM Composite ;
- valeurs échangées en FCFA par titre et par séance (0 sans échange) ;
- poids de chaque titre dans la capitalisation (``Composition_flottante.xlsx``) ;
- dates de constitution du portefeuille, univers et poids cibles selon la règle fixée dans
  ``02_hypotheses.md`` (avant tout calcul de la variable étudiée).

Aucune VL, aucun flux ni aucune position de fonds n'existe dans les données : le portefeuille est reconstitué.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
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

# ---------------------------------------------------------------------------
# Paramètres fixés dans 02_hypotheses.md
# ---------------------------------------------------------------------------
# Seuils réglementaires : RELEVÉS DANS DES PROSPECTUS DE FCP VISÉS PAR L'AMF-UMOA (NSIA 2025,
# Kaydan 2023 et un troisième de 2024), À VÉRIFIER SUR LE TEXTE de l'Instruction n° 66/CREPMF/2021, qui n'a pas pu être lu.
SEUILS = {
    "emetteur": 0.15,            # R1 : titres d'un même émetteur (actif brut)
    "emetteur_indice": 0.20,     # R1 : action pesant plus de 10 % de la capitalisation de la BRVM
    "poids_indice": 0.10,        # condition du seuil de 20 %
    "cumul_seuil": 0.15,         # R2 : lignes au-delà de 15 %...
    "cumul": 0.50,               # ... au plus 50 % au total
    "depot": 0.20,               # R3 : dépôts auprès d'un même établissement
    "emprunt": 0.10,             # R4 : emprunts d'espèces, en part de l'actif net
    "opc": 0.10,                 # R5 : parts d'un même OPC
    "etat": 0.35,                # R6 : titres d'un même État de l'UMOA
}
PREMIERE_DATE, DERNIERE_DATE = "2015-01-01", "2026-07-31"
N_TITRES = 20                    # univers : les 20 titres les plus échangés
ANCIENNETE = 250                 # séances de cotation exigées
PART_ECHANGEE = 0.5              # échangé au moins une séance sur deux
LIQUIDITES = 0.05                # poche de liquidités cible
MARGE = 0.02                     # plafond = seuil - 2 points
FENETRE = 500                    # séances de la simulation historique filtrée


@lru_cache(maxsize=1)
def panneaux() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.Series]:
    """(cours bruts, cours au dernier connu, valeurs échangées FCFA, poids de capitalisation, BRVM Composite),
    sur les séances du BRVM Composite. Colonnes au format des fichiers (SNTS_sn)."""
    cours, valeurs, indice = M.panneaux()
    px = cours.ffill()
    w = M.poids().reindex(cours.index).ffill().reindex(columns=cours.columns).fillna(0.0)
    return cours, px, valeurs, w, indice


@lru_cache(maxsize=1)
def rendements() -> pd.DataFrame:
    """Rendements quotidiens de prix (cours au dernier connu), NaN avant la première cotation."""
    _, px, _, _, _ = panneaux()
    return px.pct_change(fill_method=None)


def dates_constitution() -> list[pd.Timestamp]:
    """Première séance de chaque trimestre civil, de janvier 2015 à juillet 2026."""
    s = panneaux()[0].index
    s = s[(s >= PREMIERE_DATE) & (s <= DERNIERE_DATE)]
    trim = pd.Series(s, index=s).groupby(s.to_period("Q")).first()
    return [pd.Timestamp(x) for x in trim.values]


@dataclass
class Portefeuille:
    date: pd.Timestamp
    pos: int                      # position de la date dans le calendrier
    titres: list[str]
    cibles: np.ndarray            # poids cibles (actif brut), somme = 1 - LIQUIDITES
    limites: np.ndarray           # seuil R1 de chaque ligne (15 % ou 20 %)
    poids_indice: np.ndarray      # poids de capitalisation de la veille (marché entier)
    plafonnees: np.ndarray        # lignes au plafond (seuil - marge)
    valeur_moyenne: np.ndarray    # valeur échangée moyenne sur 250 séances, FCFA


def plafonner(brut: np.ndarray, plafonds: np.ndarray, total: float) -> np.ndarray:
    """Poids proportionnels à ``brut``, de somme ``total``, chacun au plus son plafond ; l'excédent est
    réparti au prorata des lignes non plafonnées, jusqu'à convergence."""
    w = total * brut / brut.sum()
    fixe = np.zeros(len(w), dtype=bool)
    for _ in range(100):
        dessus = (w > plafonds + 1e-12) & ~fixe
        if not dessus.any():
            break
        fixe |= dessus
        w[fixe] = plafonds[fixe]
        reste = total - w[fixe].sum()
        libres = ~fixe
        w[libres] = reste * brut[libres] / brut[libres].sum()
    return w


def portefeuille(date: pd.Timestamp, marge: float = MARGE, n_titres: int = N_TITRES) -> Portefeuille:
    cours, px, valeurs, w_cap, _ = panneaux()
    s = cours.index
    pos = int(s.get_loc(date))
    fen = slice(pos - ANCIENNETE + 1, pos + 1)
    premiere = cours.apply(lambda c: c.first_valid_index())
    anciens = [t for t in cours.columns if premiere[t] is not None and s.get_loc(premiere[t]) <= pos - ANCIENNETE]
    v = valeurs.iloc[fen][anciens]
    part = (v > 0).mean()
    eligibles = part[part >= PART_ECHANGEE].index
    moy = v[eligibles].mean().sort_values(ascending=False)
    titres = list(moy.index[:n_titres])
    veille = w_cap.iloc[pos - 1]
    cap = veille[titres].to_numpy(dtype=float)
    cap = np.where(cap > 0, cap, 1e-6)
    poids_ind = veille[titres].to_numpy(dtype=float)
    limites = np.where(poids_ind > SEUILS["poids_indice"], SEUILS["emetteur_indice"], SEUILS["emetteur"])
    plafonds = limites - marge
    cibles = plafonner(cap, plafonds, 1 - LIQUIDITES)
    return Portefeuille(pd.Timestamp(date), pos, titres, cibles, limites, poids_ind,
                        cibles >= plafonds - 1e-9, moy[titres].to_numpy(dtype=float))


def fenetre(pos: int, titres: list[str], n: int = FENETRE) -> tuple[np.ndarray, np.ndarray]:
    """(rendements, valeurs échangées) des ``n`` séances jusqu'à ``pos`` inclus, pour ``titres``."""
    r = rendements().iloc[pos - n + 1: pos + 1][titres].fillna(0.0).to_numpy(dtype=float)
    v = panneaux()[2].iloc[pos - n + 1: pos + 1][titres].fillna(0.0).to_numpy(dtype=float)
    return r, v


def avenir(pos: int, titres: list[str], h: int) -> tuple[np.ndarray, np.ndarray]:
    """Rendements et valeurs échangées réalisés des ``h`` séances qui suivent ``pos`` (pour la réalisation)."""
    r = rendements().iloc[pos + 1: pos + 1 + h][titres].fillna(0.0).to_numpy(dtype=float)
    v = panneaux()[2].iloc[pos + 1: pos + 1 + h][titres].fillna(0.0).to_numpy(dtype=float)
    return r, v


def code(t: str) -> str:
    """``SNTS_sn`` -> ``SNTS``."""
    return t.split("_")[0]
