"""Étude des régimes de marché de la BRVM : calculs, tests, tableaux, figures et chiffres de l'article.

    python recherche/regime_marche/etude.py

Écrit dans recherche/regime_marche/sortie/ : tableaux (CSV), figures (PNG 300 dpi) et chiffres.json, d'où
viennent tous les nombres cités dans l'article. Données tirées de GitHub au commit figé de
recherche/sources.json ; la méthode de l'application est réécrite dans methode.py, sans import de son code.

Les tests suivent les hypothèses figées le 12/12/2026 (02_hypotheses.md, empreinte dans JOURNAL.md) :
H1a, H1b, H2, H3a, H3b, H4a, H4b, H5a, H5b, correction de Holm sur les 9 tests. Le reste est de la
robustesse ou de l'exploration, signalé comme tel.
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from scipy.optimize import minimize

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import donnees as D  # noqa: E402
import figures as FIG  # noqa: E402
import methode as R  # noqa: E402
import references as F  # noqa: E402
from commun import depot  # noqa: E402

warnings.simplefilter("ignore")
import logging  # noqa: E402

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
SORTIE = ICI / "sortie"
SORTIE.mkdir(exist_ok=True)
GRAINE = 20261212
N_SIM = 999
ORDRE_AR = 5
CHIFFRES: dict = {}
SOUS_PERIODES = {"tout": (None, None), "p2008_2016": (None, "2016-12-31"), "p2017_2026": ("2017-01-01", None),
                 "depuis_2012": ("2012-01-01", None)}


def note(cle: str, valeur) -> None:
    if isinstance(valeur, (np.floating, float)):
        valeur = None if not np.isfinite(valeur) else float(valeur)
    elif isinstance(valeur, (np.integer,)):
        valeur = int(valeur)
    elif isinstance(valeur, (np.bool_,)):
        valeur = bool(valeur)
    CHIFFRES[cle] = valeur


def tableau(nom: str, df: pd.DataFrame) -> pd.DataFrame:
    df.to_csv(SORTIE / f"{nom}.csv", sep=";", decimal=",", encoding="utf-8-sig")
    return df


def holm(p: dict[str, float]) -> dict[str, float]:
    """Valeurs p ajustées de Holm (1979)."""
    cles = sorted(p, key=lambda k: p[k])
    m = len(cles)
    out, courant = {}, 0.0
    for i, k in enumerate(cles):
        courant = max(courant, min(1.0, (m - i) * p[k]))
        out[k] = courant
    return out


# ---------------------------------------------------------------------------
# Rendements suivants et statistiques des régimes
# ---------------------------------------------------------------------------

def futur(prix: np.ndarray, debut: int, fin: int) -> np.ndarray:
    """ln(P_{t+fin} / P_{t+debut}), NaN si l'horizon dépasse l'échantillon."""
    lp = np.log(prix)
    out = np.full(len(lp), np.nan)
    n = len(lp)
    out[: n - fin] = lp[fin:] - lp[debut: n - fin + debut] if debut else lp[fin:] - lp[: n - fin]
    return out


def ecart(codes: np.ndarray, f: np.ndarray, masque: np.ndarray | None = None, a: int = 0, b: int = 5) -> float:
    """Rendement moyen suivant le régime ``a`` moins celui qui suit le régime ``b`` (codes de methode.ORDRE)."""
    m = np.isfinite(f) if masque is None else (np.isfinite(f) & masque)
    xa, xb = f[m & (codes == a)], f[m & (codes == b)]
    if len(xa) == 0 or len(xb) == 0:
        return np.nan
    return float(xa.mean() - xb.mean())


def masques(index: pd.DatetimeIndex) -> dict[str, np.ndarray]:
    out = {}
    for k, (a, b) in SOUS_PERIODES.items():
        m = np.ones(len(index), bool)
        if a:
            m &= index >= pd.Timestamp(a)
        if b:
            m &= index <= pd.Timestamp(b)
        out[k] = m
    return out


def statistiques(prix: np.ndarray, index: pd.DatetimeIndex, bande: float = R.BANDE,
                 confirmation: int = R.CONFIRMATION) -> dict[str, float]:
    """Écarts Strong Bull moins Strong Bear calculés sur une trajectoire de prix : 20 et 60 séances (toutes
    périodes de SOUS_PERIODES), 60 séances après un délai de 5 et 10 séances."""
    codes = R.classer_rapide(prix, bande=bande, confirmation=confirmation)
    f20, f60 = futur(prix, 0, 20), futur(prix, 0, 60)
    out = {}
    for k, m in masques(index).items():
        out[f"d20_{k}"] = ecart(codes, f20, m)
        out[f"d60_{k}"] = ecart(codes, f60, m)
    out["d60_delai5"] = ecart(codes, futur(prix, 5, 65))
    out["d60_delai10"] = ecart(codes, futur(prix, 10, 70))
    return out


# ---------------------------------------------------------------------------
# Modèles nuls
# ---------------------------------------------------------------------------

def ar(r: np.ndarray, p: int = ORDRE_AR) -> tuple[np.ndarray, np.ndarray]:
    """AR(p) par moindres carrés : (coefficients [c, phi_1..phi_p], résidus)."""
    X = np.column_stack([np.ones(len(r) - p)] + [r[p - i - 1: len(r) - i - 1] for i in range(p)])
    y = r[p:]
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    return b, y - X @ b


def _garch_nll(q, e):
    omega, alpha, beta = q
    s2 = np.empty_like(e)
    s2[0] = e.var()
    for t in range(1, len(e)):
        s2[t] = omega + alpha * e[t - 1] ** 2 + beta * s2[t - 1]
    s2 = np.maximum(s2, 1e-12)
    return 0.5 * np.sum(np.log(s2) + e ** 2 / s2)


def garch(e: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """GARCH(1,1) gaussien par quasi-maximum de vraisemblance sur les résidus ``e`` : (paramètres, résidus
    standardisés)."""
    v = e.var()
    res = minimize(_garch_nll, [v * 0.05, 0.08, 0.9], args=(e,), method="L-BFGS-B",
                   bounds=[(1e-12, None), (0, 1), (0, 0.9999)])
    omega, alpha, beta = res.x
    s2 = np.empty_like(e)
    s2[0] = v
    for t in range(1, len(e)):
        s2[t] = omega + alpha * e[t - 1] ** 2 + beta * s2[t - 1]
    return res.x, e / np.sqrt(s2)


def simuler(r: np.ndarray, p0: float, modele: str, rng: np.random.Generator) -> np.ndarray:
    """Trajectoire de prix de même longueur que ``r`` + 1 sous le modèle nul : « ar5 » (résidus rééchantillonnés),
    « ma » (marche aléatoire : rendements rééchantillonnés), « garch » (AR(5)-GARCH(1,1), résidus standardisés
    rééchantillonnés)."""
    n = len(r)
    if modele == "ma":
        rs = rng.choice(r, n, replace=True)
    else:
        b, e = PARAM_AR[id(r)]
        if modele == "ar5":
            eps = rng.choice(e, n, replace=True)
        else:
            (omega, alpha, beta), z = PARAM_GARCH[id(r)]
            zs = rng.choice(z, n, replace=True)
            eps = np.empty(n)
            s2 = e.var()
            prec = 0.0
            for t in range(n):
                s2 = omega + alpha * prec ** 2 + beta * s2 if t else s2
                eps[t] = np.sqrt(s2) * zs[t]
                prec = eps[t]
        rs = np.empty(n)
        rs[:ORDRE_AR] = r[:ORDRE_AR]
        phi = b[1:]
        for t in range(ORDRE_AR, n):
            rs[t] = b[0] + phi @ rs[t - ORDRE_AR: t][::-1] + eps[t]
    return p0 * np.exp(np.concatenate([[0.0], np.cumsum(rs)]))


PARAM_AR: dict = {}
PARAM_GARCH: dict = {}


def distribution_nulle(indice: pd.Series, modele: str, n_sim: int = N_SIM, graine: int = GRAINE, **kw) -> pd.DataFrame:
    """Statistiques de ``statistiques`` sur ``n_sim`` trajectoires simulées sous le modèle nul."""
    ix = indice.dropna()
    r = np.diff(np.log(ix.to_numpy()))
    if modele != "ma" and id(r) not in PARAM_AR:
        PARAM_AR[id(r)] = ar(r)
        if modele == "garch":
            PARAM_GARCH[id(r)] = garch(PARAM_AR[id(r)][1])
    rng = np.random.default_rng(graine)
    lignes = []
    for _ in range(n_sim):
        lignes.append(statistiques(simuler(r, float(ix.iloc[0]), modele, rng), ix.index, **kw))
    PARAM_AR.pop(id(r), None)
    PARAM_GARCH.pop(id(r), None)
    return pd.DataFrame(lignes)


def p_boot(obs: float, sims: pd.Series) -> float:
    """Valeur p unilatérale (écart positif attendu)."""
    s = sims.dropna()
    return float((1 + (s >= obs).sum()) / (len(s) + 1))


# ---------------------------------------------------------------------------
# Régressions HAC
# ---------------------------------------------------------------------------

def regression_etats(f: pd.Series, etats: pd.Series, lags: int, ordre: list[str]):
    """f sur les indicatrices des états (sans constante), covariance de Newey-West."""
    d = pd.concat([f.rename("f"), etats.rename("e")], axis=1).dropna()
    X = pd.get_dummies(d["e"]).reindex(columns=ordre).fillna(0).astype(float)
    X = X.loc[:, X.sum() > 0]
    return sm.OLS(d["f"], X).fit(cov_type="HAC", cov_kwds={"maxlags": lags}), X


def contraste(res, X: pd.DataFrame, a: str, b: str):
    c = np.zeros(X.shape[1])
    c[list(X.columns).index(a)], c[list(X.columns).index(b)] = 1, -1
    t = res.t_test(c)
    return float(np.asarray(t.effect).ravel()[0]), float(np.asarray(t.tvalue).ravel()[0])


# ---------------------------------------------------------------------------
# Concordance
# ---------------------------------------------------------------------------

def concordance(s: np.ndarray, r: np.ndarray) -> float:
    return float(np.mean(s * r + (1 - s) * (1 - r)))


def test_concordance(s: pd.Series, r: pd.Series, marge: int = 12) -> dict:
    d = pd.concat([s.rename("s"), r.rename("r")], axis=1).dropna()
    a, b = d["s"].to_numpy(), d["r"].to_numpy()
    c = concordance(a, b)
    n = len(a)
    nulles = np.array([concordance(a, np.roll(b, k)) for k in range(marge, n - marge + 1)])
    return {"concordance": c, "p": float((nulles >= c - 1e-12).mean()), "n": n, "n_decalages": len(nulles),
            "moyenne_nulle": float(nulles.mean()), "q95_nulle": float(np.quantile(nulles, 0.95)),
            "part_haussiere_s": float(a.mean()), "part_haussiere_r": float(b.mean())}


# ---------------------------------------------------------------------------
# Programme
# ---------------------------------------------------------------------------

def main() -> None:
    t0 = time.time()
    cfg = depot.sources()["brvm"]
    note("commit_brvm", cfg["commit"][:12])
    note("depot_brvm", cfg["depot"])
    note("date_donnees", cfg["date_donnees"])

    # paramètres de la méthode et des tests (cités dans l'article)
    for k, v in (("param_mm_moyen", R.MM_MOYEN), ("param_mm_long", R.MM_LONG), ("param_bande", R.BANDE),
                 ("param_confirmation", R.CONFIRMATION), ("param_part_bas", R.PART_BAS / 100),
                 ("param_part_haut", R.PART_HAUT / 100), ("param_n_sim", N_SIM), ("param_ordre_ar", ORDRE_AR),
                 ("param_n_liquides", D.N_LIQUIDES), ("param_fenetre_liquidite", D.FENETRE_LIQUIDITE),
                 ("param_saut_max", D.SAUT_MAX), ("param_n_tests", 9), ("param_seuil_concordance", 0.75),
                 ("param_ps_fenetre", F.FENETRE), ("param_ps_cycle", F.CYCLE_MIN), ("param_ps_phase", F.PHASE_MIN),
                 ("param_ps_mouvement", F.MOUVEMENT), ("param_graine", GRAINE)):
        note(k, v)
    ix = D.brvmc()
    cours, valeurs, _ = D.base()
    c = R.classer(ix)
    reg = c["regime"]
    direction = c["direction"]
    note("n_seances", len(ix))
    note("date_debut", f"{ix.index[0]:%d/%m/%Y}")
    note("date_fin", f"{ix.index[-1]:%d/%m/%Y}")
    note("debut_regime", f"{reg.dropna().index[0]:%d/%m/%Y}")
    note("n_seances_classees", int(reg.notna().sum()))
    note("n_titres", int(cours.notna().any().sum()))
    note("n_titres_fin", int(cours.iloc[-60:].notna().any().sum()))
    # vérification : classer_rapide reproduit classer
    code = {r: i for i, r in enumerate(R.ORDRE)}
    assert (R.classer_rapide(ix.to_numpy()) == reg.map(code).fillna(-1).astype(int).to_numpy()).all()

    # --- marché et illiquidité ---
    il = D.illiquide()
    lr = np.log(ix).diff()
    an = pd.DataFrame({
        "rendement": ix.resample("YE").last().pct_change().reindex(ix.resample("YE").last().index),
        "volatilite": lr.resample("YE").std() * np.sqrt(252),
        "seances_illiquides": il.mean(axis=1).resample("YE").mean(),
        "titres": cours.notna().resample("YE").sum().gt(0).sum(axis=1),
    })
    an.loc[an.index[0], "rendement"] = ix.resample("YE").last().iloc[0] / ix.iloc[0] - 1
    an.index = an.index.year
    tableau("t0_marche_par_annee", an)
    note("illiq_2008_2012", il.loc[:"2012"].mean(axis=1).mean())
    note("illiq_2016_2020", il.loc["2016":"2020"].mean(axis=1).mean())
    note("illiq_2025", il.loc["2025"].mean(axis=1).mean())
    L = D.liquides()
    note("illiq_liquides_2008_2012", ((il * L).sum(axis=1) / L.sum(axis=1).replace(0, np.nan)).loc[:"2012"].mean())
    note("vol_annuelle", lr.std() * np.sqrt(252))
    note("sd_60", np.log(ix).diff(60).std())
    note("sd_20", np.log(ix).diff(20).std())
    # puissance (comptage préalable aux hypothèses) : écart minimal détectable entre régimes extrêmes à 60 séances,
    # puissance de 80 %, test unilatéral, avec le nombre d'épisodes du régime extrême le moins fréquent
    n_ep = min((R.episodes(reg)["regime"] == x).sum() for x in ("Strong Bull", "Strong Bear"))
    sd60 = np.log(ix).diff(60).std()
    for nom, alpha in (("5", 0.05), ("holm", 0.05 / 9)):
        note(f"puissance_mde_{nom}", (stats.norm.isf(alpha) + stats.norm.isf(0.2)) * sd60 * np.sqrt(2 / n_ep))
    for k in (1, 2, 5):
        note(f"autocorr_q_{k}", lr.autocorr(k))
    wk = np.log(D.hebdomadaire(ix)).diff()
    note("autocorr_h_1", wk.autocorr(1))

    # --- 1. Description des régimes ---
    ep = R.episodes(reg)
    ep.to_csv(SORTIE / "episodes.csv", sep=";", encoding="utf-8-sig", index=False)
    r_ = reg.dropna()
    f20 = pd.Series(futur(ix.to_numpy(), 0, 20), index=ix.index)
    f60 = pd.Series(futur(ix.to_numpy(), 0, 60), index=ix.index)
    desc = pd.DataFrame({
        "part_temps": r_.value_counts(normalize=True),
        "seances": r_.value_counts(),
        "episodes": ep["regime"].value_counts(),
        "duree_mediane": ep.groupby("regime")["duree"].median(),
        "duree_max": ep.groupby("regime")["duree"].max(),
        "f20_moyen": f20.groupby(reg).mean(),
        "f20_part_hausse": (f20.dropna() > 0).groupby(reg).mean(),
        "f60_moyen": f60.groupby(reg).mean(),
        "f60_part_hausse": (f60.dropna() > 0).groupby(reg).mean(),
        "vol_jour_annualisee": lr.shift(-1).groupby(reg).std() * np.sqrt(252),
    }).reindex(R.ORDRE)
    tableau("t1_regimes", desc)
    for nom, l in desc.iterrows():
        k = R.CODE[nom]
        for col in desc.columns:
            note(f"reg_{k}_{col}", l[col])
    note("changements_par_an", (len(ep) - 1) / (len(r_) / 252))
    ed = R.episodes(direction)
    note("dir_episodes_haussiers", int((ed["regime"] == 1).sum()))
    note("dir_episodes_baissiers", int((ed["regime"] == 0).sum()))
    note("dir_duree_med_haussiere", ed.loc[ed["regime"] == 1, "duree"].median())
    note("dir_duree_med_baissiere", ed.loc[ed["regime"] == 0, "duree"].median())
    note("dir_part_haussiere", float(direction.dropna().mean()))
    # matrice de transition entre épisodes (exploratoire)
    tr = pd.crosstab(ep["regime"].iloc[:-1].to_numpy(), ep["regime"].iloc[1:].to_numpy())
    tr = tr.reindex(index=R.ORDRE, columns=R.ORDRE).fillna(0).astype(int)
    tableau("t2_transitions", tr)
    note("trans_cor_vers_sbu", tr.loc["Correction", "Strong Bull"] / tr.loc["Correction"].sum())
    note("trans_reb_vers_sbe", tr.loc["Rebond", "Strong Bear"] / tr.loc["Rebond"].sum())
    note("trans_trh_vers_sbu", tr.loc["Transition haussière"].get("Strong Bull", 0) / max(tr.loc["Transition haussière"].sum(), 1))
    note("trans_trb_vers_sbe", tr.loc["Transition baissière"].get("Strong Bear", 0) / max(tr.loc["Transition baissière"].sum(), 1))

    # --- 2. H1 et H5b : bootstrap sous les modèles nuls ---
    obs = statistiques(ix.to_numpy(), ix.index)
    for k, v in obs.items():
        note(f"obs_{k}", v)
    nulles = {}
    for modele in ("ar5", "ma", "garch"):
        nulles[modele] = distribution_nulle(ix, modele)
        nulles[modele].to_csv(SORTIE / f"nulle_{modele}.csv", sep=";", decimal=",", index=False)
    b, _ = ar(np.diff(np.log(ix.to_numpy())))
    note("ar5_coefficients", [round(float(x), 4) for x in b[1:]])
    note("ar5_somme_phi", float(b[1:].sum()))
    lignes = []
    for stat in obs:
        l = {"statistique": stat, "observe": obs[stat]}
        for modele, s in nulles.items():
            l[f"moyenne_{modele}"] = s[stat].mean()
            l[f"q95_{modele}"] = s[stat].quantile(0.95)
            l[f"p_{modele}"] = p_boot(obs[stat], s[stat])
        lignes.append(l)
    boot = tableau("t3_bootstrap", pd.DataFrame(lignes).set_index("statistique"))
    for stat, l in boot.iterrows():
        for col in boot.columns:
            note(f"boot_{stat}_{col}", l[col])

    # compléments HAC de H1 et épisodes
    hac = {}
    for h, f in ((20, f20), (60, f60)):
        res, X = regression_etats(f, reg, h, R.ORDRE)
        e, t = contraste(res, X, "Strong Bull", "Strong Bear")
        hac[h] = (e, t)
        note(f"h1_hac_ecart_{h}", e)
        note(f"h1_hac_t_{h}", t)

    # --- 3. H5a : indice des titres liquides ---
    li = D.indice_liquides()
    obs_li = statistiques(li.to_numpy(), li.index)
    nul_li = distribution_nulle(li, "ar5", graine=GRAINE + 1)
    note("h5a_ecart", obs_li["d60_tout"])
    note("h5a_ecart_20", obs_li["d20_tout"])
    note("h5a_p", p_boot(obs_li["d60_tout"], nul_li["d60_tout"]))
    note("h5a_moyenne_nulle", nul_li["d60_tout"].mean())
    note("liquides_debut", f"{li.index[0]:%d/%m/%Y}")
    rl = np.diff(np.log(li.to_numpy()))
    note("liquides_autocorr_q_1", pd.Series(rl).autocorr(1))
    note("liquides_corr_brvmc", float(pd.concat([pd.Series(rl, index=li.index[1:]), lr], axis=1).dropna().corr().iloc[0, 1]))
    cl = R.classer(li)
    epl = R.episodes(cl["regime"])
    note("liquides_changements_par_an", (len(epl) - 1) / (cl["regime"].notna().sum() / 252))
    for nom in ("Strong Bull", "Strong Bear"):
        note(f"liquides_episodes_{R.CODE[nom]}", int((epl["regime"] == nom).sum()))
    # robustesse : 5 et 20 titres
    rob_li = []
    for n_t in (5, 10, 20):
        D.N_LIQUIDES = n_t
        D.liquides.cache_clear()
        D.indice_liquides.cache_clear()
        lin = D.indice_liquides()
        o = statistiques(lin.to_numpy(), lin.index)["d60_tout"]
        p = p_boot(o, nul_li["d60_tout"]) if n_t == 10 else p_boot(o, distribution_nulle(lin, "ar5", n_sim=499, graine=GRAINE + n_t)["d60_tout"])
        rob_li.append({"titres": n_t, "ecart_60": o, "p_ar5": p})
    D.N_LIQUIDES = 10
    D.SAUT_MAX = np.inf                              # sans écarter les sauts de cours : version brute
    D.liquides.cache_clear()
    D.indice_liquides.cache_clear()
    lin = D.indice_liquides()
    o = statistiques(lin.to_numpy(), lin.index)["d60_tout"]
    rob_li.append({"titres": "10_brut", "ecart_60": o,
                   "p_ar5": p_boot(o, distribution_nulle(lin, "ar5", n_sim=499, graine=GRAINE + 99)["d60_tout"])})
    note("liquides_brut_autocorr_q_1", pd.Series(np.diff(np.log(lin.to_numpy()))).autocorr(1))
    D.SAUT_MAX = 0.25
    D.liquides.cache_clear()
    D.indice_liquides.cache_clear()
    rob_li = tableau("t9_robustesse_liquides", pd.DataFrame(rob_li).set_index("titres"))
    for n_t, l in rob_li.iterrows():
        note(f"liq{n_t}_ecart", l["ecart_60"])
        note(f"liq{n_t}_p", l["p_ar5"])

    # --- 4. H2 : états intermédiaires ---
    h2 = {}
    for h, f in ((60, f60), (20, f20)):
        res, X = regression_etats(f, reg, h, R.ORDRE)
        Rm = np.zeros((4, 6))
        cols = list(X.columns)
        for i, (a_, b_) in enumerate((("Strong Bull", "Correction"), ("Strong Bull", "Transition haussière"),
                                       ("Strong Bear", "Rebond"), ("Strong Bear", "Transition baissière"))):
            Rm[i, cols.index(a_)], Rm[i, cols.index(b_)] = 1, -1
        w = res.wald_test(Rm, scalar=True)
        h2[h] = (float(w.statistic), float(w.pvalue), res)
        note(f"h2_wald_{h}", float(w.statistic))
        note(f"h2_p_{h}", float(w.pvalue))
        for nom in R.ORDRE:
            note(f"h2_moy_{R.CODE[nom]}_{h}", float(res.params[nom]))
            note(f"h2_t_{R.CODE[nom]}_{h}", float(res.tvalues[nom]))
        for a_, b_ in (("Strong Bull", "Correction"), ("Strong Bull", "Transition haussière"),
                       ("Strong Bear", "Rebond"), ("Strong Bear", "Transition baissière"),
                       ("Correction", "Rebond")):
            e, t = contraste(res, X, a_, b_)
            note(f"h2_ecart_{R.CODE[a_]}_{R.CODE[b_]}_{h}", e)
            note(f"h2_tecart_{R.CODE[a_]}_{R.CODE[b_]}_{h}", t)
    # sans recouvrement : une séance sur 60, pour chaque décalage
    stats_nr, ps_nr = [], []
    d = pd.concat([f60.rename("f"), reg.rename("e")], axis=1).dropna()
    for dec in range(60):
        s = d.iloc[dec::60]
        X = pd.get_dummies(s["e"]).reindex(columns=R.ORDRE).fillna(0).astype(float)
        X = X.loc[:, X.sum() > 0]
        if X.shape[1] < 6:
            continue
        res = sm.OLS(s["f"], X).fit(cov_type="HC1")
        cols = list(X.columns)
        Rm = np.zeros((4, 6))
        for i, (a_, b_) in enumerate((("Strong Bull", "Correction"), ("Strong Bull", "Transition haussière"),
                                       ("Strong Bear", "Rebond"), ("Strong Bear", "Transition baissière"))):
            Rm[i, cols.index(a_)], Rm[i, cols.index(b_)] = 1, -1
        w = res.wald_test(Rm, scalar=True)
        stats_nr.append(float(w.statistic))
        ps_nr.append(float(w.pvalue))
    note("h2_nr_p_median", float(np.median(ps_nr)))
    note("h2_nr_part_p05", float(np.mean(np.array(ps_nr) < 0.05)))
    note("h2_nr_n", len(ps_nr))
    note("h2_nr_obs", int(len(d) / 60))

    # --- 5. H3 : concordance avec les méthodes de référence ---
    mens = D.mensuel(ix)
    pts = F.pagan_sossounov(mens)
    pd.DataFrame(pts, columns=["date", "type"]).to_csv(SORTIE / "points_pagan_sossounov.csv", sep=";", index=False)
    note("ps_points", len(pts))
    note("ps_liste", [f"{'sommet' if t == 'P' else 'creux'} {d_:%m/%Y}" for d_, t in pts])
    ps_m = F.phases_quotidiennes(pts, mens.index)
    ps_j = F.phases_quotidiennes(pts, ix.index)
    dir_m = direction.resample("ME").last()
    # Markov sur rendements hebdomadaires en %
    hebdo = D.hebdomadaire(ix)
    rh = (np.log(hebdo).diff() * 100).dropna()
    mk = F.markov(rh)
    for k in ("mu_h", "mu_b", "sigma_h", "sigma_b", "p_hh", "p_bb", "duree_h", "duree_b", "n"):
        note(f"markov_{k}", mk[k])
    mk_m = (mk["lisse"] > 0.5).astype(float).resample("ME").last()
    mk_f_m = (mk["filtre"] > 0.5).astype(float).resample("ME").last()
    note("markov_part_haussiere", float((mk["lisse"] > 0.5).mean()))
    note("markov_changements", int(((mk["lisse"] > 0.5).astype(int).diff().abs() > 0).sum()))
    h3a = test_concordance(dir_m, ps_m)
    h3b = test_concordance(dir_m, mk_m)
    for nom, t in (("h3a", h3a), ("h3b", h3b)):
        for k, v in t.items():
            note(f"{nom}_{k}", v)
    # robustesse et exploration : quotidien, filtré, PS contre Markov, modèle à sauts
    mk_j = (mk["lisse"] > 0.5).astype(float).reindex(ix.index, method="bfill")
    mk_fj = (mk["filtre"] > 0.5).astype(float).reindex(ix.index, method="bfill")
    note("conc_direction_markov_variance_faible", 1 - h3b["concordance"])
    grille_sauts = []
    for lam in (2.0, 5.0, 10.0, 20.0, 50.0):
        sj = F.modele_sauts(rh, lam=lam)
        sm_ = sj.resample("ME").last()
        dd_ = pd.concat([dir_m.rename("d"), ps_m.rename("p"), sm_.rename("s")], axis=1).dropna()
        grille_sauts.append({"lambda": lam, "changements": int((sj.diff().abs() > 0).sum()),
                             "part_haussiere": float(sj.mean()),
                             "rendement_haussier": float(rh.reindex(sj.index)[sj == 1].mean()),
                             "rendement_baissier": float(rh.reindex(sj.index)[sj == 0].mean()),
                             "concordance_direction": concordance(dd_["d"].to_numpy(), dd_["s"].to_numpy()),
                             "concordance_ps": concordance(dd_["p"].to_numpy(), dd_["s"].to_numpy())})
    gs = tableau("t13_modele_sauts", pd.DataFrame(grille_sauts).set_index("lambda"))
    for lam, l in gs.iterrows():
        for col in gs.columns:
            note(f"sauts_{int(lam)}_{col}", l[col])
    sauts = F.modele_sauts(rh, lam=10.0)
    note("sauts_changements", int((sauts.diff().abs() > 0).sum()))
    note("sauts_part_haussiere", float(sauts.mean()))
    sauts_m = sauts.resample("ME").last()
    sauts_j = sauts.reindex(ix.index, method="bfill")
    lignes = []
    for nom, a_, b_ in (("direction_ps_mensuel", dir_m, ps_m), ("direction_markov_mensuel", dir_m, mk_m),
                        ("direction_ps_quotidien", direction, ps_j), ("direction_markov_quotidien", direction, mk_j),
                        ("direction_markov_filtre_mensuel", dir_m, mk_f_m), ("ps_markov_mensuel", ps_m, mk_m),
                        ("direction_sauts_mensuel", dir_m, sauts_m), ("ps_sauts_mensuel", ps_m, sauts_m),
                        ("markov_sauts_mensuel", mk_m, sauts_m)):
        d_ = pd.concat([a_.rename("a"), b_.rename("b")], axis=1).dropna()
        d_ = d_.loc[d_.index >= reg.dropna().index[0] - pd.offsets.MonthEnd(1)] if "direction" in nom else d_
        lignes.append({"comparaison": nom, "concordance": concordance(d_["a"].to_numpy(), d_["b"].to_numpy()),
                       "n": len(d_)})
    conc = tableau("t5_concordances", pd.DataFrame(lignes).set_index("comparaison"))
    for k, l in conc.iterrows():
        note(f"conc_{k}", l["concordance"])
    # délais : du jour de l'extremum de chaque point de Pagan et Sossounov au changement de direction suivant
    delais = []
    dj = direction.dropna()
    for d_, t in pts:
        mois = ix.loc[d_ - pd.offsets.MonthBegin(1): d_]
        jour = mois.idxmax() if t == "P" else mois.idxmin()
        cible = 0.0 if t == "P" else 1.0
        apres = dj.loc[jour:]
        bascule = apres[(apres == cible) & (apres.shift(1) != cible)]
        deja = dj.loc[:jour].iloc[-1] == cible if len(dj.loc[:jour]) else False
        if len(bascule):
            k = ix.index.get_loc(bascule.index[0]) - ix.index.get_loc(jour)
            delais.append({"point": f"{d_:%m/%Y}", "type": "sommet" if t == "P" else "creux",
                           "jour_extremum": f"{jour:%d/%m/%Y}", "bascule": f"{bascule.index[0]:%d/%m/%Y}",
                           "delai_seances": k, "deja_dans_la_direction": bool(deja),
                           "mouvement_jusqu_a_bascule": float(ix.loc[bascule.index[0]] / ix.loc[jour] - 1)})
    delais = tableau("t6_delais", pd.DataFrame(delais).set_index("point"))
    note("delai_median", float(delais["delai_seances"].median()))
    note("delai_min", int(delais["delai_seances"].min()))
    note("delai_max", int(delais["delai_seances"].max()))
    note("delai_mouvement_median", float(delais["mouvement_jusqu_a_bascule"].abs().median()))
    note("delai_n", len(delais))

    # --- 6. H4 : participation ---
    part = R.participation(cours)
    zone = R.zone_participation(part)
    note("part_derniere", float(part.dropna().iloc[-1]))
    note("part_correlation_direction", float(pd.concat([part, direction], axis=1).dropna().corr().iloc[0, 1]))
    cellule = pd.Series(np.nan, index=ix.index, dtype=object)
    haut = direction == 1
    bas = direction == 0
    cellule[haut & (part >= R.PART_HAUT)] = "h_large"
    cellule[haut & (part < R.PART_HAUT)] = "h_non_large"
    cellule[bas & (part <= R.PART_BAS)] = "b_faible"
    cellule[bas & (part > R.PART_BAS)] = "b_non_faible"
    ordre_c = ["h_large", "h_non_large", "b_faible", "b_non_faible"]
    lignes_h4 = []
    for h, f in ((60, f60), (20, f20)):
        res, X = regression_etats(f, cellule, h, ordre_c)
        ea, ta = contraste(res, X, "h_large", "h_non_large")
        eb, tb = contraste(res, X, "b_faible", "b_non_faible")
        lignes_h4.append({"horizon": h, "seuils": "40/60", "ecart_haussier": ea, "t_haussier": ta,
                          "ecart_baissier": eb, "t_baissier": tb})
        if h == 60:
            note("h4a_ecart", ea)
            note("h4a_t", ta)
            note("h4a_p", float(stats.norm.sf(ta)))
            note("h4b_ecart", eb)
            note("h4b_t", tb)
            note("h4b_p", float(stats.norm.cdf(tb)))
            for k in ordre_c:
                note(f"h4_moy_{k}", float(res.params[k]))
                note(f"h4_n_{k}", int((cellule == k).sum()))
            ce = cellule.dropna()
            sg = ce.groupby((ce != ce.shift()).cumsum()).first().value_counts()
            for k in ordre_c:
                note(f"h4_episodes_{k}", int(sg.get(k, 0)))
    # seuil de 50 %
    c50 = pd.Series(np.nan, index=ix.index, dtype=object)
    c50[haut & (part >= 50)] = "h_large"
    c50[haut & (part < 50)] = "h_non_large"
    c50[bas & (part <= 50)] = "b_faible"
    c50[bas & (part > 50)] = "b_non_faible"
    res, X = regression_etats(f60, c50, 60, ordre_c)
    ea, ta = contraste(res, X, "h_large", "h_non_large")
    eb, tb = contraste(res, X, "b_faible", "b_non_faible")
    lignes_h4.append({"horizon": 60, "seuils": "50", "ecart_haussier": ea, "t_haussier": ta, "ecart_baissier": eb,
                      "t_baissier": tb})
    note("h4_50_ecart_h", ea)
    note("h4_50_t_h", ta)
    note("h4_50_ecart_b", eb)
    note("h4_50_t_b", tb)
    # participation continue, par direction (pente pour 10 points de participation)
    for nom, m in (("h", haut), ("b", bas)):
        dd = pd.concat([f60.rename("f"), (part / 10).rename("p")], axis=1)[m].dropna()
        rr = sm.OLS(dd["f"], sm.add_constant(dd["p"])).fit(cov_type="HAC", cov_kwds={"maxlags": 60})
        note(f"h4_pente_{nom}", float(rr.params["p"]))
        note(f"h4_pente_t_{nom}", float(rr.tvalues["p"]))
    tableau("t7_h4_participation", pd.DataFrame(lignes_h4))

    # --- 7. Holm sur les 9 tests ---
    p = {"H1a": boot.loc["d20_tout", "p_ar5"], "H1b": boot.loc["d60_tout", "p_ar5"], "H2": h2[60][1],
         "H3a": h3a["p"], "H3b": h3b["p"], "H4a": CHIFFRES["h4a_p"], "H4b": CHIFFRES["h4b_p"],
         "H5a": CHIFFRES["h5a_p"], "H5b": boot.loc["d60_delai5", "p_ar5"]}
    pa = holm(p)
    effet = {"H1a": obs["d20_tout"], "H1b": obs["d60_tout"], "H2": h2[60][0], "H3a": h3a["concordance"],
             "H3b": h3b["concordance"], "H4a": CHIFFRES["h4a_ecart"], "H4b": CHIFFRES["h4b_ecart"],
             "H5a": CHIFFRES["h5a_ecart"], "H5b": obs["d60_delai5"]}
    sens = {"H1a": effet["H1a"] > 0, "H1b": effet["H1b"] > 0, "H2": True, "H3a": True, "H3b": True,
            "H4a": effet["H4a"] > 0, "H4b": effet["H4b"] < 0, "H5a": effet["H5a"] > 0, "H5b": effet["H5b"] > 0}
    lignes = []
    for k in p:
        ok = pa[k] < 0.05 and sens[k]
        if k in ("H3a", "H3b"):
            verdict = "confirmée" if ok and effet[k] >= 0.75 else ("non concluante" if ok else "rejetée")
        else:
            verdict = "confirmée" if ok else "rejetée"
        lignes.append({"test": k, "effet": effet[k], "p": p[k], "p_holm": pa[k], "verdict": verdict})
        note(f"{k}_p", p[k])
        note(f"{k}_p_holm", pa[k])
        note(f"{k}_verdict", verdict)
    tableau("t4_tests", pd.DataFrame(lignes).set_index("test"))

    # --- 8. Robustesse de H1 ---
    # rendements dividendes réinvestis (régime sur l'indice de cours, comme l'application)
    rt = D.brvmc_rt()
    lignes = []
    for h in (20, 60):
        f_rt = pd.Series(futur(rt.to_numpy(), 0, h), index=rt.index)
        res, X = regression_etats(f_rt, reg, h, R.ORDRE)
        e, t = contraste(res, X, "Strong Bull", "Strong Bear")
        lignes.append({"variante": f"dividendes_reinvestis_{h}", "ecart": e, "t_hac": t})
        note(f"rob_rt_{h}_ecart", e)
        note(f"rob_rt_{h}_t", t)
    # hebdomadaire : régime du vendredi, rendement des 12 semaines suivantes
    reg_h = reg.resample("W-FRI").last()
    fh = np.log(hebdo.shift(-12) / hebdo)
    res, X = regression_etats(fh, reg_h, 12, R.ORDRE)
    e, t = contraste(res, X, "Strong Bull", "Strong Bear")
    lignes.append({"variante": "hebdomadaire_12_semaines", "ecart": e, "t_hac": t})
    note("rob_hebdo_ecart", e)
    note("rob_hebdo_t", t)
    tableau("t8_robustesse_h1", pd.DataFrame(lignes).set_index("variante"))
    # réglages : bande et confirmation
    grille = []
    for bande in (0.0, 0.01, 0.02):
        for conf in (1, 3, 5):
            o = statistiques(ix.to_numpy(), ix.index, bande=bande, confirmation=conf)
            cc = R.classer(ix, bande=bande, confirmation=conf)["regime"].dropna()
            chg = ((cc != cc.shift()).sum() - 1) / (len(cc) / 252)
            if bande == R.BANDE and conf == R.CONFIRMATION:
                pv = boot.loc["d60_tout", "p_ar5"]
            else:
                pv = p_boot(o["d60_tout"], distribution_nulle(ix, "ar5", n_sim=499, bande=bande,
                                                              confirmation=conf)["d60_tout"])
            grille.append({"bande": bande, "confirmation": conf, "ecart_60": o["d60_tout"], "ecart_20": o["d20_tout"],
                           "changements_par_an": chg, "p_ar5_60": pv})
    grille = tableau("t10_reglages", pd.DataFrame(grille))
    note("grille_ecart_min", grille["ecart_60"].min())
    note("grille_ecart_max", grille["ecart_60"].max())
    note("grille_p_min", grille["p_ar5_60"].min())
    note("grille_p_max", grille["p_ar5_60"].max())
    note("grille_chg_min", grille["changements_par_an"].min())
    note("grille_chg_max", grille["changements_par_an"].max())
    note("grille_n_p05", int((grille["p_ar5_60"] < 0.05).sum()))

    # --- 9. Exploratoire : prévision hors échantillon (esprit de Kole et van Dijk) ---
    debut_oos = pd.Timestamp("2014-01-01")
    prob_f = pd.Series(np.nan, index=rh.index)
    for annee in range(debut_oos.year, rh.index[-1].year + 1):
        train = rh.loc[: f"{annee - 1}-12-31"]
        m_ = F.markov(train, graines=5)
        # filtrage de l'année avec les paramètres estimés jusqu'à la fin de l'année précédente ; état 0 haussier
        y_all = rh.loc[: f"{annee}-12-31"]
        mod = sm.tsa.MarkovRegression(y_all.to_numpy(), k_regimes=2, trend="c", switching_variance=True)
        params = np.array([m_["p_hh"], 1 - m_["p_bb"], m_["mu_h"], m_["mu_b"], m_["sigma_h"] ** 2, m_["sigma_b"] ** 2])
        fr_ = mod.filter(params)
        pf = pd.Series(fr_.filtered_marginal_probabilities[:, 0], index=y_all.index)
        prob_f.loc[f"{annee}-01-01": f"{annee}-12-31"] = pf.loc[f"{annee}-01-01": f"{annee}-12-31"]
    fut4 = (np.log(hebdo.shift(-4) / hebdo) * 100).reindex(rh.index)
    dir_h = direction.resample("W-FRI").last().reindex(rh.index)
    oos = pd.DataFrame({"f4": fut4, "direction": dir_h, "markov": (prob_f > 0.5).astype(float).where(prob_f.notna())})
    oos = oos.loc[debut_oos:].dropna()
    lignes = []
    for sig in ("direction", "markov"):
        rr = sm.OLS(oos["f4"], sm.add_constant(oos[sig])).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
        lignes.append({"signal": sig, "ecart_haussier_baissier": float(rr.params[sig]), "t_hac": float(rr.tvalues[sig]),
                       "part_haussiere": float(oos[sig].mean()), "n": len(oos)})
        note(f"oos_{sig}_ecart", float(rr.params[sig]))
        note(f"oos_{sig}_t", float(rr.tvalues[sig]))
        note(f"oos_{sig}_part", float(oos[sig].mean()))
    note("oos_n", len(oos))
    note("oos_accord", float((oos["direction"] == oos["markov"]).mean()))
    tableau("t11_prevision", pd.DataFrame(lignes).set_index("signal"))

    # --- 10. Exploratoire : stratégie de suivi de tendance (J+1, frais) ---
    rq = rt.pct_change().fillna(0.0)
    pos = direction.shift(2).fillna(0.0)          # signal à la clôture de t, exécuté à la clôture de t+1
    debut_s = reg.dropna().index[0]
    rq, pos = rq.loc[debut_s:], pos.loc[debut_s:]
    lignes = []
    courbes = {"Achat-conservation": (1 + rq).cumprod()}
    for frais in (0.0, 0.005, 0.01):
        chg = pos.diff().abs().fillna(0.0)
        rs = pos * rq - chg * frais
        courbes[f"Direction, frais {frais:.1%}"] = (1 + rs).cumprod()
    for nom, cb in courbes.items():
        rs = cb.pct_change().fillna(cb.iloc[0] - 1)
        ans = len(cb) / 252
        lignes.append({"strategie": nom, "rendement_annuel": cb.iloc[-1] ** (1 / ans) - 1,
                       "volatilite": rs.std() * np.sqrt(252), "perte_max": float((cb / cb.cummax() - 1).min()),
                       "part_investie": float(pos.mean()) if nom != "Achat-conservation" else 1.0})
    strat = tableau("t12_strategie", pd.DataFrame(lignes).set_index("strategie"))
    note("strat_transactions_par_an", float(pos.diff().abs().sum() / (len(pos) / 252)))
    for i, (nom, l) in enumerate(strat.iterrows()):
        for col in strat.columns:
            note(f"strat_{i}_{col}", l[col])
    FIG.strategie(courbes)

    # --- 11. État à la dernière séance ---
    der = reg.dropna().index[-1]
    epd = ep.iloc[-1]
    note("dernier_regime", reg.loc[der])
    note("dernier_depuis", f"{epd['debut']:%d/%m/%Y}")
    note("dernier_duree", int(epd["duree"]))
    note("dernier_participation", float(part.loc[der]))
    note("dernier_zone", zone.loc[der])

    # --- Figures ---
    FIG.regimes(c, part, il.mean(axis=1))
    FIG.rendements_par_regime(desc)
    FIG.nulle(nulles["ar5"]["d60_tout"], obs["d60_tout"], nulles["ma"]["d60_tout"])
    FIG.references(direction, ps_j, mk["lisse"], sauts_j, ix)
    FIG.reglages(grille)
    FIG.participation(pd.DataFrame(lignes_h4))

    with open(SORTIE / "chiffres.json", "w", encoding="utf-8") as fichier:
        json.dump(CHIFFRES, fichier, ensure_ascii=False, indent=1, default=str)
    print(f"{len(CHIFFRES)} chiffres, {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
