"""Modèle de Black et Litterman réécrit pour l'étude (aucun import de Scraper-BRVM ni d'aucune application).

- univers d'investissement à une date ;
- covariance rétrécie vers la corrélation constante (Ledoit et Wolf, 2004b) ;
- a priori d'équilibre (optimisation inverse) ou neutre ;
- vues absolues par titre, converties par la règle de Grinold (alpha = volatilité x IC x score) ;
- a posteriori et allocation moyenne-variance sous contraintes (positivité, plafond, somme à 1) ;
- test de différence des ratios de Sharpe de Ledoit et Wolf (2008) et correction de Holm (1979).

Toutes les constantes sont celles de 02_hypotheses.md (figées le 12/12/2026).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import optimize, stats

# --- constantes figées (02_hypotheses.md) ---------------------------------
AGE_MIN = 504            # séances depuis le premier cours
RECENT = 63              # au moins un cours dans les 63 dernières séances
FENETRE_LIQ = 250        # séances pour la part des séances avec échange
SEUIL_LIQ = 0.25         # part minimale des séances avec échange
SEMAINES = 104           # fenêtre de covariance (rendements hebdomadaires)
MENSUEL = 52 / 12        # passage de l'horizon hebdomadaire à l'horizon mensuel
DELTA = 2.5              # aversion au risque
TAU = 1 / 24             # incertitude de l'a priori (Meucci : tau ~ 1/T, T = 24 mois)
PLAFOND = 0.25           # poids maximal par titre
NETTOYAGE = 0.001        # poids inférieurs mis à zéro
IC_MAX = 0.10            # plafond des coefficients d'information calibrés
MOM_DEBUT, MOM_FIN = 252, 21   # momentum : de t - 252 à t - 21 séances
RF_ANNUEL = 0.03


# ---------------------------------------------------------------------------
# Univers et signaux
# ---------------------------------------------------------------------------

def univers(k: int, cours: pd.DataFrame, liquide: pd.DataFrame, poids: pd.DataFrame,
            seuil: float = SEUIL_LIQ) -> list[str]:
    """Titres investissables à la séance d'indice k (règle de 02_hypotheses.md)."""
    c = cours.iloc[: k + 1]
    premier = c.notna().to_numpy().argmax(axis=0)
    jamais = ~c.notna().to_numpy().any(axis=0)
    age_ok = (k - premier >= AGE_MIN) & ~jamais
    recent_ok = c.iloc[-RECENT:].notna().any().to_numpy()
    liq = liquide.iloc[max(0, k - FENETRE_LIQ + 1): k + 1].fillna(0.0).mean().to_numpy()
    w_ok = poids.iloc[k].to_numpy() > 0
    ok = age_ok & recent_ok & (liq >= seuil) & w_ok
    return list(cours.columns[ok])


def score_rang(x: pd.Series) -> pd.Series:
    """Score normal du rang : Phi^-1((rang - 0,5) / N)."""
    x = x.dropna()
    if len(x) < 2:
        return pd.Series(0.0, index=x.index)
    r = x.rank(method="average")
    return pd.Series(stats.norm.ppf((r - 0.5) / len(x)), index=x.index)


def momentum(k: int, tr: pd.DataFrame, titres: list[str]) -> pd.Series:
    a, b = tr.iloc[k - MOM_FIN][titres], tr.iloc[k - MOM_DEBUT][titres]
    return a / b - 1


def rendement_dividende(k: int, div: pd.DataFrame, connu: pd.DataFrame, titres: list[str]) -> pd.Series:
    s = div.index
    debut = s[k] - pd.Timedelta(days=365)
    somme = div.loc[(s > debut) & (s <= s[k]), titres].sum()
    return somme / connu.iloc[k][titres]


# ---------------------------------------------------------------------------
# Covariance
# ---------------------------------------------------------------------------

def ledoit_wolf_correlation_constante(x: np.ndarray) -> tuple[np.ndarray, float]:
    """Covariance rétrécie vers la cible à corrélation constante (Ledoit et Wolf, 2004b) ; renvoie la
    matrice et l'intensité de rétrécissement."""
    t, n = x.shape
    x = x - x.mean(axis=0)
    s = x.T @ x / t
    var = np.diag(s).copy()
    sd = np.sqrt(var)
    sd[sd == 0] = 1e-12
    corr = s / np.outer(sd, sd)
    rbar = (corr.sum() - n) / (n * (n - 1)) if n > 1 else 0.0
    f = rbar * np.outer(sd, sd)
    np.fill_diagonal(f, var)
    y = x ** 2
    pi_mat = y.T @ y / t - s ** 2
    pi_hat = pi_mat.sum()
    theta = (x ** 3).T @ x / t - var[:, None] * s       # theta[i, j] = E[(x_i^2 - s_ii)(x_i x_j - s_ij)]
    rho_diag = np.trace(pi_mat)
    ratio = np.outer(1 / sd, sd)                          # sqrt(s_jj / s_ii)
    rho_off = rbar / 2 * ((ratio * theta) + (ratio.T * theta.T)).sum()
    rho_off -= rbar / 2 * 2 * np.trace(theta)            # retirer les termes i = j
    rho_hat = rho_diag + rho_off
    gamma = ((f - s) ** 2).sum()
    kappa = (pi_hat - rho_hat) / gamma if gamma > 0 else 0.0
    d = float(max(0.0, min(1.0, kappa / t)))
    return d * f + (1 - d) * s, d


def covariance(k: int, tr: pd.DataFrame, titres: list[str]) -> tuple[pd.DataFrame, float]:
    """Covariance mensuelle des titres à la séance k : rendements hebdomadaires (dernière séance de chaque
    semaine, la semaine en cours s'arrêtant à k : aucune donnée postérieure) des 104 dernières semaines."""
    h = tr.iloc[max(0, k - 900): k + 1][titres]
    h = h.groupby(h.index.to_period("W-FRI")).last()
    r = h.pct_change().iloc[-SEMAINES:].fillna(0.0).to_numpy()
    c, d = ledoit_wolf_correlation_constante(r)
    return pd.DataFrame(c * MENSUEL, index=titres, columns=titres), d


# ---------------------------------------------------------------------------
# Black-Litterman
# ---------------------------------------------------------------------------

@dataclass
class Posterior:
    mu: np.ndarray
    sigma: np.ndarray


def a_priori(sigma: np.ndarray, w_m: np.ndarray, genre: str) -> np.ndarray:
    pi_e = DELTA * sigma @ w_m
    if genre == "E":
        return pi_e
    if genre == "N":
        return np.full(len(w_m), float(w_m @ pi_e))
    raise ValueError(genre)


def posterior(pi: np.ndarray, sigma: np.ndarray, alpha: np.ndarray | None) -> Posterior:
    """Vues absolues q = pi + alpha (P = I), Omega = diag(tau Sigma)."""
    ts = TAU * sigma
    if alpha is None or not np.any(alpha):
        return Posterior(pi, (1 + TAU) * sigma)
    omega = np.diag(np.diag(ts))
    mu = pi + ts @ np.linalg.solve(ts + omega, alpha)
    m = np.linalg.inv(np.linalg.inv(ts) + np.linalg.inv(omega))
    return Posterior(mu, sigma + m)


def allocation(post: Posterior, depart: np.ndarray | None = None, plafond: float = PLAFOND) -> np.ndarray:
    """max w'mu - delta/2 w' Sigma w, somme 1, 0 <= w <= plafond ; petits poids nettoyés."""
    n = len(post.mu)
    haut = max(plafond, 1.0 / n)
    mu, sig = post.mu, post.sigma

    def f(w):
        return -(w @ mu - DELTA / 2 * w @ sig @ w), -(mu - DELTA * sig @ w)

    w0 = np.clip(depart if depart is not None else np.full(n, 1 / n), 0, haut)
    w0 = w0 / w0.sum()
    res = optimize.minimize(f, w0, jac=True, method="SLSQP", bounds=[(0, haut)] * n,
                            constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1, "jac": lambda w: np.ones(n)}],
                            options={"maxiter": 500, "ftol": 1e-12})
    w = np.clip(res.x, 0, None)
    w[w < NETTOYAGE] = 0.0
    return w / w.sum()


# ---------------------------------------------------------------------------
# Inférence
# ---------------------------------------------------------------------------

def sharpe(r: np.ndarray, rf: float) -> float:
    e = r - rf
    return float(e.mean() / e.std(ddof=1))


def _gradient(m1, m2, g1, g2):
    v1, v2 = g1 - m1 ** 2, g2 - m2 ** 2
    return np.array([g1 / v1 ** 1.5, -g2 / v2 ** 1.5, -m1 / (2 * v1 ** 1.5), m2 / (2 * v2 ** 1.5)])


def _delta_se(y: np.ndarray, bloc: int) -> tuple[float, float]:
    """Différence des ratios de Sharpe (excès) et son erreur type, la covariance de (r1, r2, r1^2, r2^2)
    étant estimée par des moyennes de blocs (Ledoit et Wolf, 2008, section 3.2)."""
    t = len(y)
    m1, m2 = y[:, 0].mean(), y[:, 1].mean()
    g1, g2 = (y[:, 0] ** 2).mean(), (y[:, 1] ** 2).mean()
    d = m1 / np.sqrt(g1 - m1 ** 2) - m2 / np.sqrt(g2 - m2 ** 2)
    v = np.column_stack([y[:, 0] - m1, y[:, 1] - m2, y[:, 0] ** 2 - g1, y[:, 1] ** 2 - g2])
    nb = t // bloc
    z = v[: nb * bloc].reshape(nb, bloc, 4).sum(axis=1) / np.sqrt(bloc)
    psi = z.T @ z / nb
    grad = _gradient(m1, m2, g1, g2)
    return float(d), float(np.sqrt(max(grad @ psi @ grad, 1e-18) / t))


def _delta_se_lot(y: np.ndarray, bloc: int) -> tuple[np.ndarray, np.ndarray]:
    """Version vectorisée de _delta_se pour un lot d'échantillons y de forme (B, T, 2)."""
    t = y.shape[1]
    m1, m2 = y[:, :, 0].mean(1), y[:, :, 1].mean(1)
    g1, g2 = (y[:, :, 0] ** 2).mean(1), (y[:, :, 1] ** 2).mean(1)
    d = m1 / np.sqrt(g1 - m1 ** 2) - m2 / np.sqrt(g2 - m2 ** 2)
    v = np.stack([y[:, :, 0] - m1[:, None], y[:, :, 1] - m2[:, None], y[:, :, 0] ** 2 - g1[:, None],
                  y[:, :, 1] ** 2 - g2[:, None]], axis=2)
    nb = t // bloc
    z = v[:, : nb * bloc].reshape(len(y), nb, bloc, 4).sum(axis=2) / np.sqrt(bloc)
    psi = np.einsum("bki,bkj->bij", z, z) / nb
    grad = _gradient(m1, m2, g1, g2).T                                   # (B, 4)
    var = np.einsum("bi,bij,bj->b", grad, psi, grad)
    return d, np.sqrt(np.maximum(var, 1e-18) / t)


def test_sharpe(r1: np.ndarray, r2: np.ndarray, rf: float, bloc: int = 6, n_boot: int = 4999,
                graine: int = 20261212) -> dict:
    """Test bilatéral de l'égalité des ratios de Sharpe (bootstrap par blocs circulaires studentisé de
    Ledoit et Wolf, 2008), sur les rendements mensuels excédentaires ; intervalle de confiance studentisé
    symétrique à 95 %."""
    y = np.column_stack([r1 - rf, r2 - rf])
    t = len(y)
    d, se = _delta_se(y, bloc)
    rng = np.random.default_rng(graine)
    nb = int(np.ceil(t / bloc))
    debuts = rng.integers(0, t, (n_boot, nb))
    idx = ((debuts[:, :, None] + np.arange(bloc)[None, None, :]).reshape(n_boot, -1)[:, :t]) % t
    db, seb = _delta_se_lot(y[idx], bloc)
    stats_b = np.abs(db - d) / seb
    p = (np.sum(stats_b >= abs(d) / se) + 1) / (n_boot + 1)
    q = np.quantile(stats_b, 0.95)
    return {"diff_mensuelle": d, "se": se, "p": float(p), "ic_bas": d - q * se, "ic_haut": d + q * se,
            "diff_annuelle": d * np.sqrt(12), "ic_bas_annuel": (d - q * se) * np.sqrt(12),
            "ic_haut_annuel": (d + q * se) * np.sqrt(12), "n": t}


def holm(p: dict[str, float]) -> dict[str, float]:
    """p-valeurs ajustées de Holm (1979)."""
    cles = sorted(p, key=p.get)
    m = len(cles)
    out, courant = {}, 0.0
    for i, c in enumerate(cles):
        courant = max(courant, min(1.0, (m - i) * p[c]))
        out[c] = courant
    return out
