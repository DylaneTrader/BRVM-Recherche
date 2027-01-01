"""Méthodes de référence auxquelles la méthode de régime étudiée est comparée.

- Datation des phases haussières et baissières de Pagan et Sossounov (2003), dérivée de Bry et Boschan (1971),
  telle que la décrivent Edwards, Biscarri et Pérez de Gracia (2003) : données mensuelles, sommets et creux
  locaux sur une fenêtre de huit mois de part et d'autre, alternance imposée, censure de huit mois aux
  extrémités, cycles d'au moins seize mois, phases d'au moins quatre mois sauf mouvement d'au moins 20 %.
- Modèle de Markov à deux états (Hamilton, 1989), moyenne et variance propres à chaque état, sur rendements
  hebdomadaires (statsmodels ``MarkovRegression``).
- Modèle à sauts statistique (Nystrup, Lindström et Madsen, 2020 ; Shu, Yu et Mulvey, 2024) : deux états,
  centres dans l'espace des caractéristiques, pénalité ``LAMBDA`` par changement d'état, programmation dynamique.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

FENETRE = 8          # mois de part et d'autre d'un sommet ou d'un creux local
CENSURE = 8          # mois éliminés à chaque extrémité
CYCLE_MIN = 16       # mois
PHASE_MIN = 4        # mois
MOUVEMENT = 0.20     # une phase plus courte est gardée si le mouvement atteint 20 %


# ---------------------------------------------------------------------------
# Pagan et Sossounov
# ---------------------------------------------------------------------------

def _alterner(points: list[tuple[int, str]], x: np.ndarray) -> list[tuple[int, str]]:
    """Deux sommets (creux) de suite : garde le plus haut (le plus bas)."""
    out: list[tuple[int, str]] = []
    for i, t in points:
        if out and out[-1][1] == t:
            j = out[-1][0]
            if (t == "P" and x[i] > x[j]) or (t == "T" and x[i] < x[j]):
                out[-1] = (i, t)
        else:
            out.append((i, t))
    return out


def pagan_sossounov(mensuel: pd.Series) -> list[tuple[pd.Timestamp, str]]:
    """Points de retournement (date de fin de mois, « P » sommet ou « T » creux) d'une série mensuelle."""
    x = np.log(mensuel.to_numpy(dtype=float))
    n = len(x)
    pts = []
    for i in range(n):
        a, b = max(0, i - FENETRE), min(n, i + FENETRE + 1)
        if x[i] == x[a:b].max():
            pts.append((i, "P"))
        elif x[i] == x[a:b].min():
            pts.append((i, "T"))
    pts = _alterner(pts, x)
    # censure des extrémités
    pts = [(i, t) for i, t in pts if CENSURE <= i <= n - 1 - CENSURE]
    pts = _alterner(pts, x)
    # premier et dernier points incohérents avec les extrémités de la série
    changement = True
    while changement and pts:
        changement = False
        i, t = pts[0]
        if (t == "P" and x[i] < x[:i].max()) or (t == "T" and x[i] > x[:i].min()):
            pts.pop(0)
            changement = True
        if pts:
            i, t = pts[-1]
            if (t == "P" and x[i] < x[i + 1:].max()) or (t == "T" and x[i] > x[i + 1:].min()):
                pts.pop()
                changement = True
    # phases trop courtes, puis cycles trop courts : on retire la paire de points qui borne la phase la plus
    # faible, jusqu'à ce qu'aucune règle ne soit violée
    while True:
        pts = _alterner(pts, x)
        faute = None
        for k in range(len(pts) - 1):
            (i, _), (j, _) = pts[k], pts[k + 1]
            amplitude = abs(np.exp(x[j] - x[i]) - 1)
            if j - i < PHASE_MIN and amplitude < MOUVEMENT:
                if faute is None or amplitude < faute[1]:
                    faute = (k, amplitude)
        if faute is None:
            for k in range(len(pts) - 2):
                if pts[k + 2][0] - pts[k][0] < CYCLE_MIN:
                    a1 = abs(x[pts[k + 1][0]] - x[pts[k][0]])
                    a2 = abs(x[pts[k + 2][0]] - x[pts[k + 1][0]])
                    kk = k if a1 <= a2 else k + 1
                    am = min(a1, a2)
                    if faute is None or am < faute[1]:
                        faute = (kk, am)
        if faute is None:
            break
        k = faute[0]
        del pts[k:k + 2]
    return [(mensuel.index[i], t) for i, t in pts]


def phases_quotidiennes(points: list[tuple[pd.Timestamp, str]], seances: pd.DatetimeIndex) -> pd.Series:
    """1 phase haussière, 0 phase baissière, à chaque séance : haussière après un creux jusqu'au sommet suivant
    (inclus). Avant le premier point, phase opposée à celui-ci ; après le dernier, phase qu'il ouvre."""
    etat = pd.Series(np.nan, index=seances)
    if not points:
        return etat
    premier = points[0]
    etat[seances <= premier[0]] = 1.0 if premier[1] == "P" else 0.0
    for (d, t), suivant in zip(points, points[1:] + [None]):
        fin = suivant[0] if suivant else seances[-1]
        m = (seances > d) & (seances <= fin)
        etat[m] = 1.0 if t == "T" else 0.0
    return etat


# ---------------------------------------------------------------------------
# Markov à deux états
# ---------------------------------------------------------------------------

def markov(r: pd.Series, graines: int = 20) -> dict:
    """Modèle de Markov à deux états (moyenne et variance propres) sur rendements ``r`` (en %). Plusieurs
    départs aléatoires ; garde la meilleure vraisemblance. L'état haussier est celui de moyenne la plus élevée.
    Renvoie paramètres, probabilités lissées et filtrées de l'état haussier, durées attendues."""
    import statsmodels.api as sm
    y = r.dropna()
    mod = sm.tsa.MarkovRegression(y.to_numpy(), k_regimes=2, trend="c", switching_variance=True)
    meilleur = None
    for g in range(graines):
        try:
            res = mod.fit(search_reps=20, search_reps_seed=g, disp=False) if g else mod.fit(disp=False)
        except Exception:  # noqa: BLE001
            continue
        if meilleur is None or res.llf > meilleur.llf:
            meilleur = res
    res = meilleur
    p = dict(zip(res.model.param_names, res.params))
    mu = [p["const[0]"], p["const[1]"]]
    h = int(np.argmax(mu))
    b = 1 - h
    lisse = pd.Series(res.smoothed_marginal_probabilities[:, h], index=y.index)
    filtre = pd.Series(res.filtered_marginal_probabilities[:, h], index=y.index)
    pr = res.model.regime_transition_matrix(res.params)[:, :, 0]   # pr[i, j] = P(s_t = i | s_{t-1} = j)
    return {"mu_h": mu[h], "mu_b": mu[b], "sigma_h": np.sqrt(p[f"sigma2[{h}]"]), "sigma_b": np.sqrt(p[f"sigma2[{b}]"]),
            "p_hh": pr[h, h], "p_bb": pr[b, b], "duree_h": 1 / (1 - pr[h, h]), "duree_b": 1 / (1 - pr[b, b]),
            "llf": res.llf, "lisse": lisse, "filtre": filtre, "n": len(y)}


# ---------------------------------------------------------------------------
# Modèle à sauts
# ---------------------------------------------------------------------------

LAMBDA = 50.0


def _etats_optimaux(cout: np.ndarray, lam: float) -> np.ndarray:
    """Suite d'états minimisant somme des coûts + lam x nombre de changements (programmation dynamique)."""
    n, k = cout.shape
    v = cout[0].copy()
    arg = np.zeros((n, k), dtype=int)
    for t in range(1, n):
        cand = v[:, None] + lam * (1 - np.eye(k))
        arg[t] = cand.argmin(axis=0)
        v = cand.min(axis=0) + cout[t]
    s = np.zeros(n, dtype=int)
    s[-1] = int(v.argmin())
    for t in range(n - 1, 0, -1):
        s[t - 1] = arg[t, s[t]]
    return s


def caracteristiques(r: pd.Series) -> pd.DataFrame:
    """Caractéristiques hebdomadaires inspirées de Shu, Yu et Mulvey (2024) : écart à la baisse lissé (demi-vie
    2 semaines) et ratios de Sortino lissés (demi-vies 4 et 12 semaines), centrés-réduits."""
    neg = (r.clip(upper=0) ** 2)
    dd = np.sqrt(neg.ewm(halflife=2).mean())
    f = pd.DataFrame({"dd": np.log(dd.replace(0, np.nan))})
    for hl in (4, 12):
        f[f"sortino_{hl}"] = r.ewm(halflife=hl).mean() / np.sqrt(neg.ewm(halflife=hl).mean()).replace(0, np.nan)
    f = f.dropna()
    return (f - f.mean()) / f.std()


def modele_sauts(r: pd.Series, lam: float = LAMBDA, departs: int = 10, graine: int = 0) -> pd.Series:
    """États (1 haussier, 0 baissier) du modèle à sauts à deux états ; l'état haussier est celui dont le
    rendement moyen est le plus élevé."""
    f = caracteristiques(r)
    x = f.to_numpy()
    rng = np.random.default_rng(graine)
    meilleur = None
    for _ in range(departs):
        s = rng.integers(0, 2, len(x))
        for _ in range(100):
            centres = np.array([x[s == k].mean(axis=0) if (s == k).any() else x[rng.integers(len(x))] for k in (0, 1)])
            cout = 0.5 * ((x[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2)
            s_new = _etats_optimaux(cout, lam)
            if (s_new == s).all():
                break
            s = s_new
        obj = cout[np.arange(len(x)), s].sum() + lam * (np.diff(s) != 0).sum()
        if meilleur is None or obj < meilleur[0]:
            meilleur = (obj, s.copy())
    s = pd.Series(meilleur[1], index=f.index)
    rr = r.reindex(f.index)
    haut = int(rr.groupby(s).mean().idxmax())
    return (s == haut).astype(float)
