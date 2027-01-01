"""Étude « De combien un backtest naïf surestime-t-il une stratégie sur la BRVM ? » : calculs, tableaux,
figures et chiffres de l'article.

    RECHERCHE_SOURCE_BRVM=../Scraper-BRVM recherche/.venv/bin/python recherche/backtest_naif/etude.py

Écrit dans recherche/backtest_naif/sortie/ : tableaux (CSV), figures (PNG) et chiffres.json, d'où viennent
tous les nombres de l'article. Les hypothèses testées sont celles de 02_hypotheses.md, figées le 12/12/2026
avant tout calcul ; les analyses qui n'y figurent pas sont marquées « exploratoire ».
"""
from __future__ import annotations

import itertools
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.api as sm

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import donnees as D  # noqa: E402
import moteur as Mo  # noqa: E402

SORTIE = ICI / "sortie"
SORTIE.mkdir(exist_ok=True)
CHIFFRES: dict = {}
GRAINE, TIRAGES, BLOC, RETARDS = 20261212, 2000, 20, 20
STRATEGIES = {"S1": ("pe",), "S2": ("mom", 252, 21), "S3": ("mm", 50, 200), "S4": ("rev", 5, 8)}
NOMS_S = {"S1": "Parts égales", "S2": "Momentum 12-1", "S3": "Moyennes mobiles 50/200",
          "S4": "Retournement 5 séances"}
VARIANTES = ([("mom", L, s) for L in (63, 126, 189, 252) for s in (0, 21)]
             + [("mm", a, b) for a, b in ((10, 50), (20, 100), (50, 150), (50, 200))]
             + [("rev", L, n) for L in (5, 10, 20) for n in (5, 8)])
C = Mo.CONTRAINTES
TOUTES = frozenset(C)
EXECUTION = ("C1", "C2", "C3", "C4")
SIGNE_PREVU = {"C1": 1, "C2": 1, "C3": 1, "C4": 1, "C5": 1, "C6": 1, "C7": -1, "C8": -1, "C9": 0}


def note(cle: str, valeur) -> None:
    if isinstance(valeur, (np.floating, float)):
        valeur = None if not np.isfinite(valeur) else float(valeur)
    elif isinstance(valeur, np.integer):
        valeur = int(valeur)
    elif isinstance(valeur, np.bool_):
        valeur = bool(valeur)
    CHIFFRES[cle] = valeur


def tableau(nom: str, df: pd.DataFrame) -> pd.DataFrame:
    df.to_csv(SORTIE / f"{nom}.csv", sep=";", decimal=",", encoding="utf-8-sig")
    return df


def date_fr(d) -> str:
    return pd.Timestamp(d).strftime("%d/%m/%Y")


# ---------------------------------------------------------------------------
# Simulations (en parallèle)
# ---------------------------------------------------------------------------

def _une(args):
    spec, p = args
    r = Mo.simuler(spec, p)
    return r.rendement_log.to_numpy(), r.stats


def simuler_lot(taches: list[tuple]) -> list:
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as ex:
        return list(ex.map(_une, taches, chunksize=8))


def sous_ensembles() -> list[frozenset]:
    return [frozenset(x) for n in range(len(C) + 1) for x in itertools.combinations(C, n)]


# ---------------------------------------------------------------------------
# Statistiques
# ---------------------------------------------------------------------------

def indices_bootstrap(n: int, tirages: int = TIRAGES, bloc: int = BLOC, graine: int = GRAINE) -> np.ndarray:
    """Indices du bootstrap stationnaire de Politis et Romano (1994) : blocs de longueur géométrique de
    moyenne ``bloc``, débuts uniformes, série prolongée circulairement."""
    rng = np.random.default_rng(graine)
    nouveau = rng.random((tirages, n)) < 1.0 / bloc
    nouveau[:, 0] = True
    debuts = rng.integers(0, n, size=(tirages, n))
    t = np.broadcast_to(np.arange(n), (tirages, n))
    pos = np.maximum.accumulate(np.where(nouveau, t, 0), axis=1)          # début du bloc courant
    depart = np.take_along_axis(debuts, pos, axis=1)
    return ((depart + t - pos) % n).astype(np.int32)


def test_moyenne(d: np.ndarray, idx: np.ndarray) -> dict:
    """Moyenne annualisée, p unilatérale (moyenne > 0), p bilatérale, par bootstrap centré ; t de
    Newey-West."""
    m = d.mean()
    mb = d[idx].mean(axis=1) - m
    p_uni = float((mb >= m).mean())
    p_bi = float((np.abs(mb) >= abs(m)).mean())
    ols = sm.OLS(d, np.ones_like(d)).fit(cov_type="HAC", cov_kwds={"maxlags": RETARDS})
    return {"ecart": 252 * m, "p_uni": max(p_uni, 1 / len(mb)), "p_bi": max(p_bi, 1 / len(mb)),
            "t_nw": float(ols.tvalues[0]), "ic_bas": 252 * (m - np.quantile(mb, 0.975)),
            "ic_haut": 252 * (m - np.quantile(mb, 0.025))}


def holm(p: np.ndarray) -> np.ndarray:
    p = np.asarray(p, float)
    o = np.argsort(p)
    adj = np.empty_like(p)
    cour = 0.0
    for r, i in enumerate(o):
        cour = max(cour, min(1.0, (len(p) - r) * p[i]))
        adj[i] = cour
    return adj


def benjamini_hochberg(p: np.ndarray) -> np.ndarray:
    p = np.asarray(p, float)
    n = len(p)
    o = np.argsort(p)
    adj = np.empty_like(p)
    cour = 1.0
    for r in range(n - 1, -1, -1):
        i = o[r]
        cour = min(cour, p[i] * n / (r + 1))
        adj[i] = cour
    return adj


def shapley(valeurs: dict[frozenset, float]) -> dict[str, float]:
    """phi_c = somme sur S sans c de |S|! (n-|S|-1)! / n! x (V(S) - V(S + c)) : baisse due à c."""
    n = len(C)
    out = {}
    for c in C:
        tot = 0.0
        for s, v in valeurs.items():
            if c in s:
                continue
            k = len(s)
            poids = math.factorial(k) * math.factorial(n - k - 1) / math.factorial(n)
            tot += poids * (v - valeurs[s | {c}])
        out[c] = tot
    return out


def sharpe_degonfle(series: np.ndarray, choisie: int) -> dict:
    """Ratio de Sharpe dégonflé (Bailey et López de Prado, 2014) de la colonne ``choisie`` parmi K
    colonnes de rendements quotidiens (T x K)."""
    T, K = series.shape
    sr = series.mean(axis=0) / series.std(axis=0, ddof=1)
    g = 0.5772156649015329
    sr0 = math.sqrt(sr.var(ddof=1)) * ((1 - g) * stats.norm.ppf(1 - 1 / K) + g * stats.norm.ppf(1 - 1 / (K * math.e)))
    x = series[:, choisie]
    g3 = stats.skew(x)
    g4 = stats.kurtosis(x, fisher=False)
    s = sr[choisie]
    z = (s - sr0) * math.sqrt(T - 1) / math.sqrt(1 - g3 * s + (g4 - 1) / 4 * s ** 2)
    psr0 = (s) * math.sqrt(T - 1) / math.sqrt(1 - g3 * s + (g4 - 1) / 4 * s ** 2)
    return {"sr": s, "sr_annuel": s * math.sqrt(252), "sr0": sr0, "sr0_annuel": sr0 * math.sqrt(252),
            "dsr": float(stats.norm.cdf(z)), "psr_zero": float(stats.norm.cdf(psr0)), "asymetrie": g3,
            "kurtosis": g4, "T": T, "K": K}


def pbo_cscv(series: np.ndarray, S: int = 16) -> dict:
    """Probabilité de surapprentissage par validation croisée combinatoire symétrique (Bailey et al.,
    2017) : critère, ratio de Sharpe ; blocs contigus de taille égale (reste en fin de série écarté)."""
    T, N = series.shape
    taille = T // S
    X = series[:taille * S].reshape(S, taille, N)
    somme, carre = X.sum(axis=1), (X ** 2).sum(axis=1)
    logits = []
    for comb in itertools.combinations(range(S), S // 2):
        a = np.zeros(S, bool)
        a[list(comb)] = True
        def sr(m):
            n = m.sum() * taille
            mu = somme[m].sum(axis=0) / n
            var = carre[m].sum(axis=0) / n - mu ** 2
            return mu / np.sqrt(var)
        ins, hors = sr(a), sr(~a)
        best = int(np.argmax(ins))
        rang = stats.rankdata(hors)[best]
        w = rang / (N + 1)
        logits.append(math.log(w / (1 - w)))
    logits = np.array(logits)
    return {"pbo": float((logits <= 0).mean()), "logit_median": float(np.median(logits)),
            "combinaisons": len(logits)}


def decote_harvey_liu(sr_annuel: float, T: int, K: int) -> dict:
    """Décote du Sharpe (Harvey et Liu, 2015) : p bilatérale du t = SR x racine du nombre d'années, ajustée
    par Holm (premier rang, soit K x p), reconvertie en Sharpe."""
    annees = T / 252
    t = sr_annuel * math.sqrt(annees)
    p = 2 * (1 - stats.norm.cdf(abs(t)))
    p_adj = min(1.0, K * p)
    t_adj = stats.norm.ppf(1 - p_adj / 2) if p_adj < 1 else 0.0
    sr_adj = t_adj / math.sqrt(annees)
    return {"p": p, "p_holm": p_adj, "sr_corrige": sr_adj,
            "decote": 1 - sr_adj / sr_annuel if sr_annuel > 0 else np.nan}


# ---------------------------------------------------------------------------
# Étapes de l'étude
# ---------------------------------------------------------------------------

def sous_ensembles_reduits() -> list[frozenset]:
    """Naïf, chaque contrainte seule, toutes sauf une, toutes : 20 backtests (robustesse)."""
    return ([frozenset()] + [frozenset({c}) for c in C] + [TOUTES - {c} for c in C] + [TOUTES])


CACHE = ICI / "brouillon" / "cache"


def decomposition(p_base: Mo.Parametres, nom: str, complet: bool = True) -> dict:
    """Backtests de chaque stratégie sous ``p_base`` : les 512 combinaisons (``complet``) ou les 20 de
    ``sous_ensembles_reduits``. Résultats gardés dans brouillon/cache/ (ignoré par git)."""
    import hashlib
    import pickle
    CACHE.mkdir(parents=True, exist_ok=True)
    fichier = CACHE / f"{nom}_{'complet' if complet else 'reduit'}_{hashlib.sha1(repr((p_base, Mo.FRAIS)).encode()).hexdigest()[:12]}.pkl"
    if fichier.exists():
        return pickle.loads(fichier.read_bytes())
    subs = sous_ensembles() if complet else sous_ensembles_reduits()
    taches = [(spec, Mo.Parametres(**{**p_base.__dict__, "contraintes": s}))
              for spec in STRATEGIES.values() for s in subs]
    res = simuler_lot(taches)
    out = {}
    for i, (code, spec) in enumerate(STRATEGIES.items()):
        bloc = res[i * len(subs):(i + 1) * len(subs)]
        out[code] = {"rl": {s: r[0] for s, r in zip(subs, bloc)}, "stats": {s: r[1] for s, r in zip(subs, bloc)}}
    fichier.write_bytes(pickle.dumps(out))
    return out


def mesure(rl: np.ndarray) -> dict:
    return Mo.mesures(pd.Series(rl))


def main() -> None:
    b = Mo.base()
    p0 = Mo.Parametres()
    k0 = int(b.dates.searchsorted(pd.Timestamp(Mo.DEBUT)))
    k1 = int(b.dates.searchsorted(pd.Timestamp(Mo.FIN), side="right")) - 1
    dates = b.dates[k0:k1 + 1]
    T = len(dates)
    note("date_debut", date_fr(dates[0]))
    note("date_fin", date_fr(dates[-1]))
    note("n_seances", T)
    note("n_annees", T / 252)
    note("frais_total", p0.frais)
    note("courtage", Mo.COURTAGE)
    note("participation", p0.participation)
    note("capital_mfcfa", p0.capital / 1e6)
    note("tirages", TIRAGES)
    note("bloc", BLOC)
    note("graine", GRAINE)
    note("K_variantes", len(VARIANTES))
    note("depot_brvm", "DylaneTrader/Scraper-BRVM")
    sources = json.loads((ICI.parent / "sources.json").read_text(encoding="utf-8"))
    note("commit_brvm", sources["brvm"]["commit"][:7])
    note("date_donnees", date_fr(sources["brvm"]["date_donnees"]))

    donnees_descriptives(b, k0, k1)

    print("Bootstrap…", flush=True)
    idx = indices_bootstrap(T)

    print("Décomposition principale (2 048 backtests)…", flush=True)
    dec = decomposition(p0, "principal")

    # ---- H1 ----
    lignes = []
    for code in STRATEGIES:
        rl = dec[code]["rl"]
        d = rl[frozenset()] - rl[TOUTES]
        t = test_moyenne(d, idx)
        mn, mr = mesure(rl[frozenset()]), mesure(rl[TOUTES])
        sn, sr_ = dec[code]["stats"][frozenset()], dec[code]["stats"][TOUTES]
        lignes.append({"strategie": code, "rend_naif": mn["rend_log"], "rend_reel": mr["rend_log"],
                       "compose_naif": mn["rend_compose"], "compose_reel": mr["rend_compose"],
                       "sharpe_naif": mn["sharpe"], "sharpe_reel": mr["sharpe"], "vol_naif": mn["volatilite"],
                       "vol_reel": mr["volatilite"], "perte_naif": mn["perte_max"], "perte_reel": mr["perte_max"],
                       "rotation_naif": sn["rotation"], "rotation_reel": sr_["rotation"], **t})
    h1 = pd.DataFrame(lignes).set_index("strategie")
    h1["p_holm"] = holm(h1["p_uni"].to_numpy())
    h1["verdict"] = np.where(h1["ecart"] <= 0, "rejetée",
                             np.where(h1["p_holm"] < 0.05, "confirmée", "non concluante"))
    tableau("t1_h1_ecart_total", h1)
    for code, x in h1.iterrows():
        for k in ("rend_naif", "rend_reel", "compose_naif", "compose_reel", "sharpe_naif", "sharpe_reel",
                  "ecart", "p_uni", "p_holm", "t_nw", "ic_bas", "ic_haut", "rotation_naif", "rotation_reel",
                  "perte_naif", "perte_reel", "vol_naif", "vol_reel"):
            note(f"h1_{code}_{k}", x[k])
        note(f"h1_{code}_verdict", x["verdict"])
        note(f"h1_{code}_multiple", (1 + x["compose_naif"]) ** (T / 252) / (1 + x["compose_reel"]) ** (T / 252))
    note("h1_n_confirmees", int((h1["verdict"] == "confirmée").sum()))

    # ---- H2a : effets marginaux ----
    lignes = []
    for code in STRATEGIES:
        rl = dec[code]["rl"]
        for c in C:
            d = rl[frozenset()] - rl[frozenset({c})]
            t = test_moyenne(d, idx)
            lignes.append({"strategie": code, "contrainte": c, "delta": t["ecart"], "p_bi": t["p_bi"],
                           "t_nw": t["t_nw"], "ic_bas": t["ic_bas"], "ic_haut": t["ic_haut"]})
    h2 = pd.DataFrame(lignes)
    h2["p_bh"] = benjamini_hochberg(h2["p_bi"].to_numpy())
    h2["signe_prevu"] = h2["contrainte"].map(SIGNE_PREVU)
    sig = h2["p_bh"] < 0.05

    def verdict(x):
        if not x["p_bh"] < 0.05:
            return "non concluante"
        if x["signe_prevu"] == 0:
            return "significatif (sans signe prévu)"
        if x["contrainte"] == "C8":
            return "confirmée" if x["delta"] <= 0 else "rejetée"
        return "confirmée" if np.sign(x["delta"]) == x["signe_prevu"] else "rejetée"
    h2["verdict"] = h2.apply(verdict, axis=1)
    tableau("t2_h2a_effets_marginaux", h2.set_index(["strategie", "contrainte"]))
    for x in h2.itertuples():
        note(f"h2a_{x.strategie}_{x.contrainte}_delta", x.delta)
        note(f"h2a_{x.strategie}_{x.contrainte}_pbh", x.p_bh)
        note(f"h2a_{x.strategie}_{x.contrainte}_gain", -x.delta)
    note("h2a_n_significatifs", int(sig.sum()))
    note("h2a_n_confirmes", int((h2["verdict"] == "confirmée").sum()))
    note("h2a_n_rejetes", int((h2["verdict"] == "rejetée").sum()))
    note("h2a_n_non_concluants", int((h2["verdict"] == "non concluante").sum()))
    note("h2a_n_sans_signe", int((h2["verdict"] == "significatif (sans signe prévu)").sum()))
    note("h2a_n_tests", len(h2))

    # ---- Shapley et H2b ----
    lignes = []
    vals_par_strat = {}
    for code in STRATEGIES:
        rl = dec[code]["rl"]
        v = {s: 252 * x.mean() for s, x in rl.items()}
        vs = {s: mesure(x)["sharpe"] for s, x in rl.items()}
        vals_par_strat[code] = v
        phi = shapley(v)
        phis = shapley(vs)
        G = v[frozenset()] - v[TOUTES]
        for c in C:
            lignes.append({"strategie": code, "contrainte": c, "shapley": phi[c], "part": phi[c] / G if G else np.nan,
                           "shapley_sharpe": phis[c], "delta_seul": v[frozenset()] - v[frozenset({c})],
                           "delta_dernier": v[TOUTES - {c}] - v[TOUTES]})
            note(f"shap_{code}_{c}", phi[c])
            note(f"seul_{code}_{c}", v[frozenset()] - v[frozenset({c})])
            note(f"dernier_{code}_{c}", v[TOUTES - {c}] - v[TOUTES])
            note(f"dernier_{code}_{c}_neg", -(v[TOUTES - {c}] - v[TOUTES]))
            note(f"shap_{code}_{c}_sharpe", phis[c])
        execu = sum(phi[c] for c in EXECUTION)
        note(f"shap_{code}_execution", execu)
        note(f"shap_{code}_somme", sum(phi.values()))
        note(f"shap_{code}_hors_div", sum(phi[c] for c in C if c != "C7"))
        prevu = execu > phi["C6"] if code in ("S3", "S4") else phi["C6"] > execu
        note(f"h2b_{code}_verdict", "confirmée" if prevu else "rejetée")
    shap = pd.DataFrame(lignes)
    tableau("t3_shapley", shap.set_index(["strategie", "contrainte"]))
    note("h2b_n_confirmees", sum(CHIFFRES[f"h2b_{c}_verdict"] == "confirmée" for c in STRATEGIES))

    # ---- statistiques d'exécution du moteur réaliste ----
    lignes = []
    for code in STRATEGIES:
        st = dec[code]["stats"][TOUTES]
        lignes.append({"strategie": code, **{k: float(v) for k, v in st.items()}})
        for k, v in st.items():
            note(f"exec_{code}_{k}", float(v))
        note(f"exec_{code}_part_bloque_c2", st["bloque_c2"] / st["jours_ordre"])
        note(f"exec_{code}_part_bloque_c3", st["bloque_c3"] / st["jours_ordre"])
        note(f"exec_{code}_part_partiel_c4", st["partiel_c4"] / st["jours_ordre"])
        note(f"exec_{code}_frais_par_an", st["frais"] / Mo.Parametres().capital / (T / 252))
    tableau("t4_execution", pd.DataFrame(lignes).set_index("strategie"))

    # ---- séries pour les figures ----
    courbes = pd.DataFrame(index=pd.DatetimeIndex(dates, name="date"))
    for code in STRATEGIES:
        rl = dec[code]["rl"]
        courbes[f"{code}_naif"] = np.exp(np.cumsum(rl[frozenset()]))
        courbes[f"{code}_reel"] = np.exp(np.cumsum(rl[TOUTES]))
        courbes[f"{code}_j1"] = np.exp(np.cumsum(rl[frozenset({"C1"})]))
    tableau("series_valeurs", courbes)

    # ---- H3 : sélection parmi 18 variantes ----
    print("Variantes (H3)…", flush=True)
    taches = [(spec, Mo.Parametres(contraintes=s)) for s in (frozenset(), TOUTES) for spec in [("pe",)] + VARIANTES]
    res = simuler_lot(taches)
    n = len(VARIANTES) + 1
    h3 = {}
    lignes = []
    for i, moteur in enumerate(("naif", "reel")):
        bloc = res[i * n:(i + 1) * n]
        ref = bloc[0][0]
        X = np.column_stack([r[0] - ref for r in bloc[1:]])
        sr = X.mean(axis=0) / X.std(axis=0, ddof=1)
        best = int(np.argmax(sr))
        dsr = sharpe_degonfle(X, best)
        pbo = pbo_cscv(X)
        hl = decote_harvey_liu(dsr["sr_annuel"], T, len(VARIANTES))
        h3[moteur] = {"best": VARIANTES[best], **dsr, **pbo, **{f"hl_{k}": v for k, v in hl.items()}}
        for j, spec in enumerate(VARIANTES):
            lignes.append({"moteur": moteur, "variante": "-".join(map(str, spec)), "sharpe_actif_annuel": sr[j] * np.sqrt(252),
                           "rend_actif": 252 * X[:, j].mean(), "rend_log": 252 * bloc[j + 1][0].mean(),
                           "rotation": bloc[j + 1][1]["rotation"]})
        for k, v in h3[moteur].items():
            if k != "best":
                note(f"h3_{moteur}_{k}", v)
        note(f"h3_{moteur}_meilleure", "-".join(map(str, VARIANTES[best])))
    tableau("t5_h3_variantes", pd.DataFrame(lignes).set_index(["moteur", "variante"]))
    v_naif, v_reel = h3["naif"]["dsr"], h3["reel"]["dsr"]
    note("h3_verdict", "confirmée" if (v_naif >= 0.95 and v_reel < 0.95) else "rejetée")

    # ---- robustesse ----
    print("Robustesse…", flush=True)
    configs = {
        "frais_0_3": dict(frais=0.003), "frais_1_3": dict(frais=0.013),
        "participation_5": dict(participation=0.05), "participation_20": dict(participation=0.20),
        "capital_10m": dict(capital=1e7), "capital_1md": dict(capital=1e9),
        "fige_5": dict(fige=5), "2010_2026": dict(debut="2010-01-04"),
    }
    kd = int(b.dates.searchsorted(pd.Timestamp("2010-01-04")))
    idx_e = indices_bootstrap(k1 - kd + 1)
    lignes, lignes_d = [], []

    def enregistrer(nom: str, rl: dict, code: str, ix: np.ndarray, m=slice(None)) -> None:
        d = (rl[frozenset()] - rl[TOUTES])[m]
        t = test_moyenne(d, ix)
        v = {s_: 252 * x[m].mean() for s_, x in rl.items()}
        lignes.append({"variante": nom, "strategie": code, "ecart": t["ecart"], "p_uni": t["p_uni"],
                       "rend_naif": v[frozenset()], "rend_reel": v[TOUTES]})
        for c in C:
            lignes_d.append({"variante": nom, "strategie": code, "contrainte": c,
                             "delta_seul": v[frozenset()] - v[frozenset({c})],
                             "delta_dernier": v[TOUTES - {c}] - v[TOUTES]})
        note(f"rob_{nom}_{code}_ecart", t["ecart"])

    for nom, kw in configs.items():
        print("  ", nom, flush=True)
        dk = decomposition(Mo.Parametres(**kw), nom, complet=False)
        for code in STRATEGIES:
            enregistrer(nom, dk[code]["rl"], code, idx_e if nom == "2010_2026" else idx)
    # sous-périodes : restriction des séries de la simulation principale
    for nom, (a_, z_) in {"2016_2020": ("2016-01-01", "2020-12-31"), "2021_2026": ("2021-01-01", "2026-12-31")}.items():
        m = (dates >= a_) & (dates <= z_)
        idx_s = indices_bootstrap(int(m.sum()))
        for code in STRATEGIES:
            enregistrer(nom, dec[code]["rl"], code, idx_s, m)
    rob = pd.DataFrame(lignes)
    rob["p_holm"] = rob.groupby("variante")["p_uni"].transform(lambda x: holm(x.to_numpy()))
    tableau("t6_robustesse", rob.set_index(["variante", "strategie"]))
    robd = pd.DataFrame(lignes_d)
    tableau("t6b_robustesse_effets", robd.set_index(["variante", "strategie", "contrainte"]))
    note("rob_n_ecarts_positifs", int((rob["ecart"] > 0).sum()))
    note("rob_n", len(rob))
    note("rob_n_significatifs", int(((rob["ecart"] > 0) & (rob["p_holm"] < 0.05)).sum()))
    for code in STRATEGIES:
        x = rob[rob["strategie"] == code]["ecart"]
        note(f"rob_{code}_min", x.min())
        note(f"rob_{code}_max", x.max())
        note(f"rob_{code}_n_positifs", int((x > 0).sum()))
    note("rob_n_variantes", rob["variante"].nunique())
    # stabilité du signe des effets significatifs de H2a
    sig = h2[h2["p_bh"] < 0.05][["strategie", "contrainte", "delta"]]
    stables, total = 0, 0
    for x in sig.itertuples():
        y = robd[(robd["strategie"] == x.strategie) & (robd["contrainte"] == x.contrainte)]["delta_seul"]
        stables += int((np.sign(y) == np.sign(x.delta)).sum())
        total += len(y)
    note("rob_h2a_signes_stables", stables)
    note("rob_h2a_signes_total", total)
    # S4 : contribution du plafond de volume ajouté en dernier, selon la variante
    s4 = robd[(robd["strategie"] == "S4") & (robd["contrainte"] == "C4")]
    note("rob_S4_C4_dernier_min", s4["delta_dernier"].min())
    note("rob_S4_C4_dernier_max", s4["delta_dernier"].max())
    note("rob_S4_C4_dernier_n_negatifs", int((s4["delta_dernier"] < 0).sum()))

    # ---- descriptif : J+3 partout (convention de règlement-livraison) ----
    print("Analyses descriptives…", flush=True)
    taches = [(spec, Mo.Parametres(contraintes=TOUTES, j3_partout=True)) for spec in STRATEGIES.values()]
    res = simuler_lot(taches)
    m = dates >= pd.Timestamp("2025-12-04")
    lignes = []
    for (code, _), r in zip(STRATEGIES.items(), res):
        reel = dec[code]["rl"][TOUTES]
        diff = 252 * (reel[m].mean() - r[0][m].mean())
        lignes.append({"strategie": code, "gain_j2_periode_j2": diff,
                       "rend_reel": 252 * reel.mean(), "rend_j3_partout": 252 * r[0].mean()})
        note(f"j2_{code}_gain", diff)
        note(f"app_{code}_ecart_j1", CHIFFRES[f"h2a_{code}_C1_delta"])
    tableau("t7_reglement_j2", pd.DataFrame(lignes).set_index("strategie"))
    note("n_seances_j2", int(m.sum()))

    with open(SORTIE / "chiffres.json", "w", encoding="utf-8") as f:
        json.dump(CHIFFRES, f, ensure_ascii=False, indent=1, default=str)

    import figures as F
    F.toutes(dec, h3, dates)
    print("Terminé.", flush=True)


def donnees_descriptives(b: Mo.Base, k0: int, k1: int) -> None:
    """Comptages de données cités dans l'article (période principale)."""
    pub = b.brut[k0:k1 + 1]
    cote = np.isfinite(pub)
    note("n_titres", len(b.tickers))
    note("n_titres_debut", int(cote[:20].any(axis=0).sum()))
    note("n_titres_fin", int(cote[-20:].any(axis=0).sum()))
    prem = D.premiere_cotation()
    note("n_titres_2009", int((prem <= pd.Timestamp("2009-01-07")).sum()))
    note("societes_inscrites_2009", 38)                 # Abidjan.net, séance du 07/01/2009
    ech = b.echangeable[k0:k1 + 1]
    existe = np.arange(len(b.dates))[k0:k1 + 1, None] >= np.where(np.isfinite(b.brut).any(axis=0),
                                                                    np.isfinite(b.brut).argmax(axis=0), 10**9)[None, :]
    note("part_non_echangeable", float(1 - ech[existe].mean()))
    _, px, lim = Mo.cours(True, True)
    l = lim[k0:k1 + 1]
    note("part_limite", float((l[cote] != 0).mean()))
    note("n_aberrants", int(b.aberrant.sum()))
    note("n_aberrants_periode", int(b.aberrant[k0:k1 + 1].sum()))
    ab = pd.DataFrame(b.aberrant, columns=b.tickers).sum()
    note("aberrants_titres", ", ".join(f"{t} ({int(n)})" for t, n in ab[ab > 0].sort_values(ascending=False).head(3).items()))
    dv = D.dividendes()
    note("n_dividendes", len(dv))
    note("premier_dividende", date_fr(dv["Date_Detachement"].min()))
    v = b.valeur[k0:k1 + 1]
    note("valeur_mediane_mfcfa", float(np.median(v[existe & (v > 0)]) / 1e6))
    annuel = pd.DataFrame({"titres_cotes": cote.any(axis=0).sum()}, index=[0])
    lignes = []
    dts = b.dates[k0:k1 + 1]
    for an in sorted(set(dts.year)):
        m = dts.year == an
        ex = existe[m]
        lignes.append({"annee": an, "seances": int(m.sum()), "titres": int(cote[m].any(axis=0).sum()),
                       "part_non_echangeable": float(1 - ech[m][ex].mean()),
                       "part_limite": float((l[m][cote[m]] != 0).mean()),
                       "valeur_echangee_mds": float(v[m].sum() / 1e9),
                       "dividendes": int(((dv["Date_Detachement"].dt.year) == an).sum()),
                       "aberrants": int(b.aberrant[k0:k1 + 1][m].sum())})
    tableau("t0_donnees_par_annee", pd.DataFrame(lignes).set_index("annee"))
    del annuel


if __name__ == "__main__":
    main()
