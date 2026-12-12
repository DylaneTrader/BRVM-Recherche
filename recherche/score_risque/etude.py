"""Étude du score de risque des titres de la BRVM et des régimes de volatilité : calculs, tableaux, figures et
chiffres de l'article.

    RECHERCHE_SOURCE_BRVM=../Scraper-BRVM python recherche/score_risque/etude.py

Écrit dans recherche/score_risque/sortie/ : tableaux (CSV), figures (PNG) et chiffres.json, d'où viennent tous
les nombres cités dans l'article. Les hypothèses testées (H1 à H11) ont été figées avant le premier calcul
(voir JOURNAL.md) ; l'ordre des sections suit celui des hypothèses.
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

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import donnees as D  # noqa: E402
from commun import depot  # noqa: E402

warnings.simplefilter("ignore")
SORTIE = ICI / "sortie"
CACHE = ICI / "brouillon" / "cache"          # ignoré par git
SORTIE.mkdir(exist_ok=True)
CACHE.mkdir(parents=True, exist_ok=True)

FENETRES = (1, 3, 5)
PRINCIPALE = 3
MIN_TITRES = 15
FIN_EVAL = pd.Timestamp("2025-09-30")
CLASSES = (100 / 3, 200 / 3)
RNG = np.random.default_rng(20261212)
CHIFFRES: dict = {}


def note(cle: str, valeur) -> None:
    if isinstance(valeur, (np.floating, float)):
        valeur = None if not np.isfinite(valeur) else float(valeur)
    elif isinstance(valeur, (np.integer,)):
        valeur = int(valeur)
    elif isinstance(valeur, pd.Timestamp):
        valeur = valeur.strftime("%d/%m/%Y")
    CHIFFRES[cle] = valeur


def tableau(nom: str, df: pd.DataFrame) -> pd.DataFrame:
    df.to_csv(SORTIE / f"{nom}.csv", sep=";", decimal=",", encoding="utf-8-sig")
    return df


# ---------------------------------------------------------------------------
# Outils statistiques
# ---------------------------------------------------------------------------

def nw(x, lags: int) -> tuple[float, float, int]:
    """Moyenne, t de Newey-West (noyau de Bartlett) et nombre d'observations."""
    x = pd.Series(x).dropna().to_numpy(dtype=float)
    n = len(x)
    if n < 3:
        return np.nan, np.nan, n
    e = x - x.mean()
    v = e @ e / n
    for k in range(1, min(lags, n - 1) + 1):
        v += 2 * (1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / n
    se = np.sqrt(max(v, 1e-18) / n)
    return float(x.mean()), float(x.mean() / se), n


def p_unilateral(t: float, n: int, sens: int = 1) -> float:
    return float(stats.t.sf(sens * t, df=max(n - 1, 1)))


def p_bilateral(t: float, n: int) -> float:
    return float(2 * stats.t.sf(abs(t), df=max(n - 1, 1)))


def holm(p: dict) -> dict:
    cles = sorted(p, key=lambda k: p[k])
    m, cumul, out = len(cles), 0.0, {}
    for i, k in enumerate(cles):
        cumul = max(cumul, min(1.0, (m - i) * p[k]))
        out[k] = cumul
    return out


def spearman(a: pd.Series, b: pd.Series) -> float:
    d = pd.concat([a, b], axis=1).dropna()
    if len(d) < 5:
        return np.nan
    return float(stats.spearmanr(d.iloc[:, 0], d.iloc[:, 1]).correlation)


def reg_nw(y: pd.Series, X: pd.DataFrame, lags: int):
    d = pd.concat([y, X], axis=1).dropna()
    return sm.OLS(d.iloc[:, 0], sm.add_constant(d.iloc[:, 1:])).fit(cov_type="HAC", cov_kwds={"maxlags": lags})


def bootstrap_stationnaire(n: int, bloc: float, tirages: int) -> list[np.ndarray]:
    """Indices de tirages du bootstrap stationnaire (Politis et Romano, 1994)."""
    out = []
    p = 1 / bloc
    for _ in range(tirages):
        idx = np.empty(n, dtype=int)
        i = RNG.integers(n)
        for k in range(n):
            idx[k] = i
            i = RNG.integers(n) if RNG.random() < p else (i + 1) % n
        out.append(idx)
    return out


def classe(score: pd.Series) -> pd.Series:
    return pd.cut(score, [-1, CLASSES[0] + 1e-9, CLASSES[1] + 1e-9, 101], labels=["Faible", "Modéré", "Élevé"])


def date_suivante(t: pd.Timestamp, mois: int = 12) -> pd.Timestamp:
    s = D.seances()
    return s[s <= t + pd.DateOffset(months=mois)].max()


# ---------------------------------------------------------------------------
# Panneau : score à chaque date, risque des 12 mois suivants
# ---------------------------------------------------------------------------

def panneau(ans: int, px: pd.DataFrame, seuil=D.SEUIL_ILLIQUIDE, exclure=True, frequence="hebdo",
            debut_min: pd.Timestamp | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(lignes titre-date, une ligne par date). Dates : fins de trimestre où le groupe compte au moins 15 titres,
    jusqu'au 30/09/2025."""
    lignes, dates = [], []
    for t in D.dates_trimestres(fin=FIN_EVAL):
        if debut_min is not None and t < debut_min:
            continue
        g = D.groupe(t, ans, px, seuil, exclure_anomalies=exclure, frequence=frequence)
        if len(g) < MIN_TITRES or g["score"].notna().sum() < MIN_TITRES:
            continue
        f = date_suivante(t)
        fut = D.mesures(px, t, f).reindex(g.index)
        if exclure:
            fut.loc[[c for c in D.titres_anomalie(t, f) if c in fut.index]] = np.nan
        g = g.assign(date=t, vol_fut=fut["volatilite"], dd_fut=-fut["perte_max"], cvar_fut=-fut["cvar95"])
        # classe annoncée et classe réalisée (score d'un an sur ]t, t + 12 mois], mêmes titres)
        ok = fut["volatilite"].notna()
        g["score_fut"] = np.nan
        if ok.sum() >= 5:
            g.loc[ok, "score_fut"] = D.score(fut[ok])
        lignes.append(g)
        dates.append(t)
    if not lignes:
        return pd.DataFrame(), pd.DataFrame()
    P = pd.concat(lignes).rename_axis("titre").reset_index()
    rows = []
    for t, g in P.groupby("date"):
        g = g.set_index("titre")
        rv = D.centile(g["volatilite"])
        c0, c1 = classe(g["score"]), classe(g["score_fut"])
        ok = c0.notna() & c1.notna()
        rows.append({
            "date": t, "titres": len(g),
            "rho_vol": spearman(g["score"], g["vol_fut"]), "rho_dd": spearman(g["score"], g["dd_fut"]),
            "rho_cvar": spearman(g["score"], g["cvar_fut"]),
            "rho_vol_seule_vol": spearman(rv, g["vol_fut"]), "rho_vol_seule_dd": spearman(rv, g["dd_fut"]),
            "rho_score_volrang": spearman(g["score"], rv),
            "garde_classe": float((c0[ok] == c1[ok]).mean()) if ok.sum() >= 5 else np.nan,
            "extremes": float(((c0[ok] == "Faible") & (c1[ok] == "Élevé") | (c0[ok] == "Élevé") & (c1[ok] == "Faible")).mean())
            if ok.sum() >= 5 else np.nan,
        })
    R = pd.DataFrame(rows).set_index("date")
    R["d_vol"] = R["rho_vol"] - R["rho_vol_seule_vol"]
    R["d_dd"] = R["rho_dd"] - R["rho_vol_seule_dd"]
    return P, R


def matrice_correlations(P: pd.DataFrame) -> tuple[list[pd.DataFrame], list]:
    mats, dates = [], []
    for t, g in P.groupby("date"):
        r = D.rangs(g.set_index("titre"))
        mats.append(r.corr(method="spearman"))
        dates.append(t)
    return mats, dates


def valeurs_propres(m: pd.DataFrame) -> np.ndarray:
    return np.sort(np.linalg.eigvalsh(m.to_numpy()))[::-1]


# ---------------------------------------------------------------------------
# Étude
# ---------------------------------------------------------------------------

def main() -> None:
    t0 = time.time()
    s = D.seances()
    px = D.prix(True, True)
    cfg = depot.sources()["brvm"]
    note("commit_brvm", cfg["commit"][:8])
    note("depot_brvm", cfg["depot"])
    note("date_debut", s.min())
    note("date_fin", s.max())
    note("n_seances", len(s))
    note("n_titres", px.shape[1])
    import re
    m_ = re.search(r"SHA-256 du fichier : ([0-9a-f]{64})", (ICI / "JOURNAL.md").read_text(encoding="utf-8"))
    note("empreinte_hypotheses", m_.group(1) if m_ else "")
    for cle, v in (("p_seuil_illiquide", D.SEUIL_ILLIQUIDE), ("p_taux", D.TAUX_SANS_RISQUE), ("p_min_titres", MIN_TITRES),
                   ("p_seuil_anomalie", D.SEUIL_ANOMALIE), ("p_retour", D.RETOUR), ("p_h1_seuil", 0.70),
                   ("p_bootstrap", 2000), ("p_bloc", 4), ("p_horizon", 13), ("p_vol_fenetre", 26),
                   ("p_h7_critere", 0.90), ("p_prob", 0.5), ("p_seuil_20", 0.20)):
        note(cle, v)
    j = D.nettoyage()[1]
    note("n_allers_retours", int((j["type"] == "aller-retour").sum()))
    note("n_anomalies", int((j["type"] == "anomalie").sum()))
    note("anomalies_titres", ", ".join(sorted({t.split("_")[0] for t in j.loc[j["type"] == "anomalie", "titre"]})))
    tableau("t0_nettoyage", j.assign(date=j["date"].dt.strftime("%Y-%m-%d")))
    dv = D.dividendes()
    note("n_dividendes", len(dv))
    note("dividendes_debut", dv["Date_Detachement"].min())

    # --- description : liquidité et taille des groupes
    ill = D.illiquide()
    par_an = ill.mean(axis=1).groupby(ill.index.year).mean()
    for a in (2008, 2012, 2016, 2020, 2025):
        note(f"illiquide_{a}", par_an.get(a, np.nan))
    effectifs = []
    for t in D.dates_trimestres():
        ligne = {"date": t}
        for L in FENETRES:
            b = D.date_base(t, L)
            if b is None:
                ligne[f"cotes_{L}"], ligne[f"compares_{L}"] = np.nan, np.nan
                continue
            ok = px.loc[b] > 0
            liq = D.liquidite(b, t)
            ligne[f"cotes_{L}"] = int(ok.sum())
            ligne[f"compares_{L}"] = int((ok & (liq <= D.SEUIL_ILLIQUIDE)).sum())
        effectifs.append(ligne)
    E = tableau("t1_effectifs", pd.DataFrame(effectifs).set_index("date"))
    tableau("t1b_illiquidite_par_an", par_an.to_frame("part_illiquide"))

    # --- panneaux principaux
    panneaux = {}
    for L in FENETRES:
        P, R = panneau(L, px)
        panneaux[L] = (P, R)
        tableau(f"p_titres_{L}", P.assign(date=P["date"].dt.strftime("%Y-%m-%d")).set_index(["date", "titre"]))
        tableau(f"p_dates_{L}", R)
        note(f"n_dates_{L}", len(R))
        note(f"premiere_date_{L}", R.index.min())
        note(f"derniere_date_{L}", R.index.max())
        note(f"titres_med_{L}", R["titres"].median())
        note(f"titres_min_{L}", R["titres"].min())
        note(f"titres_max_{L}", R["titres"].max())
    P3, R3 = panneaux[PRINCIPALE]
    note("n_obs_titres_dates_3", len(P3))
    note("n_titres_distincts_3", P3["titre"].nunique())

    # --- statistiques descriptives des mesures (fenêtre principale, dernière date)
    der = P3[P3["date"] == P3["date"].max()].set_index("titre")
    desc = der[["volatilite", "volatilite_baissiere", "perte_max", "cvar95", "ulcere", "illiquide", "score"]].describe(
        percentiles=[0.25, 0.5, 0.75]).T
    tableau("t2_descriptives_derniere_date", desc)
    note("derniere_date_n", len(der))
    for c in ("volatilite", "perte_max", "cvar95", "ulcere", "volatilite_baissiere"):
        note(f"med_{c}", der[c].median())
    note("semaines_cvar_3ans", float(np.floor(156 * 0.05)))

    # ======================= H1 : une seule dimension ======================
    resultats = {}
    mats, dts = matrice_correlations(P3)
    moy = sum(mats) / len(mats)
    tableau("t3_h1_correlations", moy.rename(index=D.NOMS, columns=D.NOMS))
    vp = valeurs_propres(moy)
    note("h1_lambda1_part", vp[0] / 5)
    note("h1_lambda2", vp[1])
    for i, v in enumerate(vp, 1):
        note(f"h1_lambda{i}", v)
    boot1, boot2 = [], []
    for idx in bootstrap_stationnaire(len(mats), 4, 2000):
        m = sum(mats[i] for i in idx) / len(idx)
        v = valeurs_propres(m)
        boot1.append(v[0] / 5)
        boot2.append(v[1])
    b1 = np.percentile(boot1, [2.5, 97.5])
    b2 = np.percentile(boot2, [2.5, 97.5])
    note("h1_lambda1_part_bas", b1[0])
    note("h1_lambda1_part_haut", b1[1])
    note("h1_lambda2_bas", b2[0])
    note("h1_lambda2_haut", b2[1])
    if b1[0] >= 0.70 and b2[1] < 1:
        verdict_h1 = "confirmée"
    elif b1[1] < 0.70 or b2[0] >= 1:
        verdict_h1 = "rejetée"
    else:
        verdict_h1 = "non concluante"
    note("h1_verdict", verdict_h1)
    w, V = np.linalg.eigh(moy.to_numpy())
    ordre = np.argsort(w)[::-1]
    vec = pd.DataFrame(V[:, ordre[:2]], index=[D.NOMS[c] for c in moy.index], columns=["CP1", "CP2"])
    vec = vec * np.sign(vec.sum())
    tableau("t3b_h1_vecteurs", vec)
    off = moy.where(~np.eye(5, dtype=bool)).stack()
    note("h1_corr_min", off.min())
    note("h1_corr_max", off.max())
    note("h1_corr_moy", off.mean())
    note("h1_score_volrang", R3["rho_score_volrang"].mean())
    note("h1_score_volrang_min", R3["rho_score_volrang"].min())
    # paires citées
    for a, b in (("volatilite", "volatilite_baissiere"), ("perte_max", "ulcere"), ("volatilite", "perte_max"),
                 ("volatilite", "cvar95"), ("cvar95", "perte_max"), ("volatilite_baissiere", "ulcere"),
                 ("volatilite_baissiere", "cvar95")):
        note(f"h1_c_{a}_{b}", moy.loc[a, b])
    # robustesse H1
    rob_h1 = []
    for nom, (P, _) in (("1 an", panneaux[1]), ("3 ans", panneaux[3]), ("5 ans", panneaux[5])):
        m = sum(matrice_correlations(P)[0]) / P["date"].nunique()
        v = valeurs_propres(m)
        rob_h1.append({"variante": nom, "lambda1_part": v[0] / 5, "lambda2": v[1]})

    # ======================= H2, H3, H5 : prévision ========================
    tests = {}

    def unilat(cle: str, x, lags=4, sens=1):
        m, t, n = nw(x, lags)
        p = p_unilateral(t, n, sens)
        tests[cle] = p
        note(f"{cle}_moy", m)
        note(f"{cle}_t", t)
        note(f"{cle}_n", n)
        note(f"{cle}_p", p)
        return m, t, p

    unilat("h2", R3["rho_vol"])
    unilat("h3", R3["rho_dd"])
    note("h2_part_positifs", (R3["rho_vol"] > 0).mean())
    note("h3_part_positifs", (R3["rho_dd"] > 0).mean())
    note("cvar_moy", R3["rho_cvar"].mean())
    note("h2_vol_seule_moy", R3["rho_vol_seule_vol"].mean())
    note("h3_vol_seule_moy", R3["rho_vol_seule_dd"].mean())
    for cle, col in (("h5a", "d_vol"), ("h5b", "d_dd")):
        m, t, n = nw(R3[col], 4)
        p = p_bilateral(t, n)
        tests[cle] = p
        note(f"{cle}_moy", m)
        note(f"{cle}_t", t)
        note(f"{cle}_n", n)
        note(f"{cle}_p", p)

    # ======================= H4 : classes ==================================
    x = R3["garde_classe"] - 1 / 3
    unilat("h4", x)
    note("h4_part_gardee", R3["garde_classe"].mean())
    note("h4_extremes", R3["extremes"].mean())
    mig = pd.crosstab(classe(P3["score"]), classe(P3["score_fut"]), normalize="index")
    mig = mig.reindex(index=["Faible", "Modéré", "Élevé"], columns=["Faible", "Modéré", "Élevé"])
    tableau("t5_h4_migrations", mig)
    for a in ("Faible", "Modéré", "Élevé"):
        note(f"h4_reste_{a}", mig.loc[a, a])
    note("h4_faible_vers_eleve", mig.loc["Faible", "Élevé"])
    note("h4_eleve_vers_faible", mig.loc["Élevé", "Faible"])

    # ======================= robustesse H2-H5 =============================
    rob = []

    def ligne_rob(nom: str, R: pd.DataFrame, lags=4):
        if R.empty:
            return
        d = {"variante": nom, "dates": len(R), "titres": R["titres"].median()}
        for col, cle in (("rho_vol", "h2"), ("rho_dd", "h3"), ("d_vol", "h5a"), ("d_dd", "h5b")):
            m, t, n = nw(R[col], lags)
            d[f"{cle}_moy"], d[f"{cle}_t"] = m, t
        m, t, n = nw(R["garde_classe"] - 1 / 3, lags)
        d["h4_moy"], d["h4_t"] = m + 1 / 3, t
        rob.append(d)

    ligne_rob("Principale (3 ans)", R3)
    ligne_rob("Fenêtre de 1 an", panneaux[1][1])
    ligne_rob("Fenêtre de 5 ans", panneaux[5][1])
    dec = R3[R3.index.month == 12]
    ligne_rob("Dates de décembre seules", dec, lags=0)
    ligne_rob("Dates jusqu'à fin 2020", R3[R3.index <= "2020-12-31"])
    ligne_rob("Dates depuis 2021", R3[R3.index >= "2021-01-01"])
    ligne_rob("Cours bruts (sans nettoyage)", panneau(PRINCIPALE, D.prix(True, False), exclure=False)[1])
    ligne_rob("Sans filtre de liquidité", panneau(PRINCIPALE, px, seuil=None)[1])
    ligne_rob("Seuil de liquidité à 20 %", panneau(PRINCIPALE, px, seuil=0.20)[1])
    ligne_rob("Cours sans dividendes", panneau(PRINCIPALE, D.prix(False, True))[1])
    Pq, Rq = panneau(PRINCIPALE, px, frequence="quotidien")
    ligne_rob("Mesures quotidiennes", Rq)
    tableau("t6_robustesse_prevision", pd.DataFrame(rob).set_index("variante"))
    rb = pd.DataFrame(rob).set_index("variante")
    note("rob_h2_min", rb["h2_moy"].min())
    note("rob_h2_max", rb["h2_moy"].max())
    note("rob_h3_min", rb["h3_moy"].min())
    note("rob_h3_max", rb["h3_moy"].max())
    note("rob_h5a_min_t", rb["h5a_t"].min())
    note("rob_h5a_max_t", rb["h5a_t"].max())
    note("rob_h5b_min_t", rb["h5b_t"].min())
    note("rob_h5b_max_t", rb["h5b_t"].max())
    note("rob_dec_dates", int(rb.loc["Dates de décembre seules", "dates"]))
    note("rob_sansfiltre_titres", rb.loc["Sans filtre de liquidité", "titres"])
    tableau("t3c_h1_robustesse", pd.DataFrame(rob_h1).set_index("variante"))
    # corrélation entre score hebdomadaire et score quotidien (H6, rapporté)
    m = P3.merge(Pq[["date", "titre", "score"]], on=["date", "titre"], suffixes=("", "_q"))
    note("h6_score_hebdo_quot", m.groupby("date").apply(lambda g: spearman(g["score"], g["score_q"])).mean())

    # ======================= H6 et H8 : fréquence, bêta ====================
    rv_rows, beta_rows = [], []
    marche = D.base()[2]
    rm = marche.pct_change()
    for an in range(2009, 2026):
        d0, d1 = pd.Timestamp(f"{an}-01-01"), pd.Timestamp(f"{an}-12-31")
        ss = s[(s >= d0) & (s <= d1)]
        if len(ss) < 100:
            continue
        sous = px.loc[ss]
        prec = s[s < d0].max()
        liq = D.liquidite(prec, ss.max())
        anom = D.titres_anomalie(prec, ss.max())
        hebdo = D.hebdomadaires(px, prec, ss.max())
        seances_sem = pd.Series(1, index=ss).resample("W-FRI").sum()
        k = float(seances_sem[seances_sem > 0].mean())
        rq = px.loc[prec:ss.max()].pct_change(fill_method=None).iloc[1:]
        rmq = rm.reindex(rq.index)
        rmh = marche.loc[prec:ss.max()].resample("W-FRI").last().pct_change().iloc[1:]
        X = pd.concat({f"l{j}": rmq.shift(j) for j in range(-1, 6)}, axis=1)
        for c in px.columns:
            if not (px.loc[prec, c] > 0) or c in anom or sous[c].isna().any():
                continue
            vq, vh = rq[c].var(), hebdo[c].var()
            if not (vq > 0 and vh > 0):
                continue
            rv_rows.append({"annee": an, "titre": c, "illiquide": liq.get(c, np.nan), "rv": vh / (k * vq)})
            dd = pd.concat([rq[c], X], axis=1).dropna()
            b_ols = np.polyfit(dd["l0"], dd[c], 1)[0]
            b_dim = sm.OLS(dd[c], sm.add_constant(dd[X.columns])).fit().params[X.columns].sum()
            dh = pd.concat([hebdo[c], rmh], axis=1).dropna()
            b_h = dh.iloc[:, 0].cov(dh.iloc[:, 1]) / dh.iloc[:, 1].var()
            beta_rows.append({"annee": an, "titre": c, "illiquide": liq.get(c, np.nan), "beta_mco": b_ols,
                              "beta_dimson": b_dim, "beta_hebdo": b_h, "ecart": b_dim - b_ols})
    RV = tableau("t7_h6_rapport_variances", pd.DataFrame(rv_rows).set_index(["annee", "titre"])).reset_index()
    BT = tableau("t8_h8_betas", pd.DataFrame(beta_rows).set_index(["annee", "titre"])).reset_index()
    r6 = RV.groupby("annee").apply(lambda g: spearman(g["illiquide"], g["rv"]))
    r8 = BT.groupby("annee").apply(lambda g: spearman(g["illiquide"], g["ecart"]))
    unilat("h6", r6, lags=1)
    unilat("h8", r8, lags=1)
    note("h6_n_titres_annees", len(RV))
    note("h6_rv_mediane", RV["rv"].median())
    note("h6_part_rv_sup1", (RV["rv"] > 1).mean())
    q = pd.qcut(RV["illiquide"], 3, labels=["Plus liquides", "Intermédiaires", "Moins liquides"])
    tr = RV.groupby(q).agg(illiquide=("illiquide", "median"), rv=("rv", "median"), n=("rv", "size")).rename_axis("tranche")
    tableau("t7b_h6_tranches", tr)
    for i, (k_, v) in enumerate(tr.iterrows()):
        note(f"h6_rv_tranche{i}", v["rv"])
        note(f"h6_ill_tranche{i}", v["illiquide"])
    note("h6_rob_2016", nw(r6[r6.index >= 2016], 1)[0])
    note("h6_rob_2016_t", nw(r6[r6.index >= 2016], 1)[1])
    trb = BT.groupby(pd.qcut(BT["illiquide"], 3, labels=["Plus liquides", "Intermédiaires", "Moins liquides"])).agg(
        illiquide=("illiquide", "median"), beta_mco=("beta_mco", "median"), beta_dimson=("beta_dimson", "median"),
        beta_hebdo=("beta_hebdo", "median"), n=("ecart", "size")).rename_axis("tranche")
    tableau("t8b_h8_tranches", trb)
    # exploratoire : part du bêta de Dimson captée par le bêta contemporain, par tranche (rapport des médianes)
    for i, (k_, v) in enumerate(trb.iterrows()):
        note(f"expl_part_beta_tranche{i}", v["beta_mco"] / v["beta_dimson"])
    r8r = BT.groupby("annee").apply(lambda g: spearman(g["illiquide"], g["beta_mco"] / g["beta_dimson"].where(g["beta_dimson"] > 0.1)))
    note("expl_ratio_beta_rho", nw(r8r, 1)[0])
    note("expl_ratio_beta_t", nw(r8r, 1)[1])
    for i, (k_, v) in enumerate(trb.iterrows()):
        for col in ("beta_mco", "beta_dimson", "beta_hebdo"):
            note(f"h8_{col}_tranche{i}", v[col])
    note("h8_n_titres_annees", len(BT))
    note("h8_corr_hebdo_dimson", spearman(BT["beta_hebdo"], BT["beta_dimson"]))
    note("h8_corr_hebdo_mco", spearman(BT["beta_hebdo"], BT["beta_mco"]))

    # ======================= H7 : lissage (Getmansky, Lo et Makarov) =======
    fichier = CACHE / "xi.csv"
    if fichier.exists():
        XI = pd.read_csv(fichier, parse_dates=["date"])
    else:
        from statsmodels.tsa.arima.model import ARIMA
        rows = []
        for t, g in P3.groupby("date"):
            b = D.date_base(t, PRINCIPALE)
            r = D.hebdomadaires(px, b, t)
            for c in g["titre"]:
                y = r[c].dropna()
                if len(y) < 60 or y.std() == 0:
                    continue
                try:
                    res = ARIMA(y.to_numpy() * 100, order=(0, 0, 2), trend="c").fit()
                    th = res.params[1:3]
                    somme = 1 + th[0] + th[1]
                    xi = (1 + th[0] ** 2 + th[1] ** 2) / somme ** 2 if somme > 0 else np.nan
                    hors = bool(th[0] < 0 or th[1] < 0 or somme <= 0)
                except Exception:  # noqa: BLE001
                    xi, hors = np.nan, True
                rows.append({"date": t, "titre": c, "xi": xi, "hors": hors})
        XI = pd.DataFrame(rows)
        XI.to_csv(fichier, index=False)
    XI["xi_borne"] = XI["xi"].clip(upper=1)
    M7 = P3.merge(XI, on=["date", "titre"], how="left")
    r7 = M7.groupby("date").apply(lambda g: spearman(g["illiquide"], g["xi_borne"]))
    unilat("h7", r7, lags=4, sens=-1)
    note("h7_xi_mediane", M7["xi"].median())
    # exploratoire : autocorrélation d'ordre 1 des rendements hebdomadaires, par tranche d'illiquidité
    ac = []
    for t, g in P3.groupby("date"):
        r = D.hebdomadaires(px, D.date_base(t, PRINCIPALE), t)
        for c, ill_c in zip(g["titre"], g["illiquide"]):
            ac.append({"illiquide": ill_c, "ac1": r[c].autocorr(1)})
    AC = pd.DataFrame(ac)
    note("expl_ac1_mediane", AC["ac1"].median())
    note("expl_ac1_part_negative", (AC["ac1"] < 0).mean())
    tq = AC.groupby(pd.qcut(AC["illiquide"], 3, labels=False))["ac1"].median()
    for i, v in tq.items():
        note(f"expl_ac1_tranche{i}", v)
    note("h7_part_lisse", (M7["xi"] < 1).mean())
    note("h7_part_hors", M7["hors"].mean())
    note("h7_n", int(M7["xi"].notna().sum()))
    # score désenlissé
    corr = []
    for t, g in M7.groupby("date"):
        g = g.set_index("titre").copy()
        f = 1 / np.sqrt(g["xi_borne"].where(g["xi_borne"] > 0).fillna(1.0))
        for c in ("volatilite", "volatilite_baissiere", "cvar95"):
            g[c] = g[c] * f
        corr.append(spearman(g["score"], D.score(g)))
    note("h7_score_desenlisse", float(np.nanmean(corr)))
    note("h7_score_desenlisse_min", float(np.nanmin(corr)))

    # ======================= H9 à H11 : régimes ============================
    regimes(tests)

    # ======================= Holm ==========================================
    ajust = holm(tests)
    verdicts = {}
    sens_ok = {"h2": CHIFFRES["h2_moy"] > 0, "h3": CHIFFRES["h3_moy"] > 0, "h4": CHIFFRES["h4_moy"] > 0,
               "h6": CHIFFRES["h6_moy"] > 0, "h7": CHIFFRES["h7_moy"] < 0, "h8": CHIFFRES["h8_moy"] > 0,
               "h9": CHIFFRES["h9_coef"] > 0, "h10": CHIFFRES["h10_coef"] > 0, "h11": CHIFFRES["h11_coef"] > 0}
    for k, p in ajust.items():
        note(f"{k}_p_holm", p)
        if k in ("h5a", "h5b"):
            if p < 0.05:
                verdicts[k] = "le score fait mieux" if CHIFFRES[f"{k}_moy"] > 0 else "la volatilité seule fait mieux"
            else:
                verdicts[k] = "pas de différence"
        else:
            verdicts[k] = "confirmée" if (p < 0.05 and sens_ok[k]) else "rejetée"
        note(f"{k}_verdict", verdicts[k])
    tab = []
    for k in sorted(ajust, key=lambda z: (int("".join(ch for ch in z[1:] if ch.isdigit())), z)):
        tab.append({"hypothese": k.upper(), "statistique": CHIFFRES.get(f"{k}_moy", CHIFFRES.get(f"{k}_coef")),
                    "t": CHIFFRES[f"{k}_t"], "p": tests[k], "p_holm": ajust[k], "verdict": verdicts[k]})
    tableau("t9_synthese_tests", pd.DataFrame(tab).set_index("hypothese"))
    note("n_tests", len(tests))

    # ======================= exploratoire : classes absolues du SRRI ========
    srri = [0, 0.005, 0.02, 0.05, 0.10, 0.15, 0.25, np.inf]
    g5 = D.groupe(s.max(), 5, px, seuil=None)
    cl = pd.cut(g5["volatilite"], srri, right=False, labels=range(1, 8))
    rep = cl.value_counts().sort_index()
    tableau("t10_exploratoire_srri", rep.to_frame("titres"))
    note("srri_n", int(rep.sum()))
    note("srri_classe7", int(rep.get(7, 0)))
    note("srri_classe6", int(rep.get(6, 0)))
    note("srri_classe5_moins", int(rep[rep.index <= 5].sum()))
    note("srri_date", s.max())

    # ======================= exploratoire : variantes du composite ===========
    expl = []
    for nom, mes in (("Cinq mesures (score)", D.MESURES),
                     ("Mesures hebdomadaires seules", (("volatilite", 1), ("volatilite_baissiere", 1), ("cvar95", -1))),
                     ("Pertes depuis un plus haut seules", (("perte_max", -1), ("ulcere", 1))),
                     ("Volatilité seule", (("volatilite", 1),))):
        rv_, rd_ = [], []
        for t, g in P3.groupby("date"):
            g = g.set_index("titre")
            sc = D.rangs(g, mes).mean(axis=1)
            rv_.append(spearman(sc, g["vol_fut"]))
            rd_.append(spearman(sc, g["dd_fut"]))
        expl.append({"variante": nom, "rho_vol": np.nanmean(rv_), "rho_dd": np.nanmean(rd_)})
    E2 = tableau("t11_exploratoire_variantes", pd.DataFrame(expl).set_index("variante"))
    note("expl_pertes_vol", E2.loc["Pertes depuis un plus haut seules", "rho_vol"])
    note("expl_pertes_dd", E2.loc["Pertes depuis un plus haut seules", "rho_dd"])
    note("expl_hebdo_vol", E2.loc["Mesures hebdomadaires seules", "rho_vol"])
    note("expl_hebdo_dd", E2.loc["Mesures hebdomadaires seules", "rho_dd"])

    (SORTIE / "chiffres.json").write_text(json.dumps(CHIFFRES, ensure_ascii=False, indent=1, sort_keys=True),
                                          encoding="utf-8")
    import figures
    figures.toutes(panneaux, RV, BT)
    print(f"{len(CHIFFRES)} chiffres, {time.time() - t0:.0f} s")


# ---------------------------------------------------------------------------
# Régimes de volatilité du BRVM Composite
# ---------------------------------------------------------------------------

def series_regimes(fin_calibration: str = "2016-12-31", horizon: int = 13) -> pd.DataFrame:
    """Rendements hebdomadaires du BRVM Composite, probabilité filtrée de l'état agité (paramètres estimés sur la
    calibration), volatilité des 26 dernières semaines et volatilité réalisée des ``horizon`` semaines suivantes."""
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression
    ind = D.base()[2]
    r = np.log(ind.resample("W-FRI").last()).diff().dropna() * 100
    cal = r[r.index <= fin_calibration]
    mod_c = MarkovRegression(cal.to_numpy(), k_regimes=2, trend="c", switching_trend=False, switching_variance=True)
    meilleur = None
    for essai in range(10):                     # plusieurs départs : la vraisemblance a des maxima locaux
        try:
            res = mod_c.fit(search_reps=20, disp=False) if essai else mod_c.fit(disp=False)
        except Exception:  # noqa: BLE001
            continue
        if meilleur is None or res.llf > meilleur.llf:
            meilleur = res
    res = meilleur
    noms = list(mod_c.param_names)
    sig = np.array([res.params[noms.index("sigma2[0]")], res.params[noms.index("sigma2[1]")]])
    agite = int(np.argmax(sig))
    mod = MarkovRegression(r.to_numpy(), k_regimes=2, trend="c", switching_trend=False, switching_variance=True)
    filt = mod.filter(res.params)
    prob = pd.Series(np.asarray(filt.filtered_marginal_probabilities)[:, agite], index=r.index)
    rf = r / 100
    vol26 = rf.rolling(26, min_periods=20).std() * np.sqrt(52)
    fut = rf[::-1].rolling(horizon, min_periods=horizon).std()[::-1].shift(-1) * np.sqrt(52)
    out = pd.DataFrame({"r": rf, "prob": prob, "vol26": vol26, "vol_fut": fut})
    p = res.params
    p00, p10 = p[noms.index("p[0->0]")], p[noms.index("p[1->0]")]
    reste = {0: p00, 1: 1 - p10}             # probabilité de rester dans chaque état
    out.attrs.update({"sigma_agite": np.sqrt(sig[agite] / 1e4 * 52), "sigma_calme": np.sqrt(sig[1 - agite] / 1e4 * 52),
                      "p_agite": reste[agite], "p_calme": reste[1 - agite],
                      "llf": res.llf, "fin_calibration": fin_calibration})
    return out


def episodes(indic: pd.Series) -> pd.Series:
    """Durées (semaines) des passages consécutifs à 1."""
    g = (indic != indic.shift()).cumsum()
    d = indic.groupby(g).agg(["first", "size"])
    return d.loc[d["first"] == 1, "size"]


def regimes(tests: dict) -> None:
    S = series_regimes()
    a = S.attrs
    note("reg_sigma_agite", a["sigma_agite"])
    note("reg_sigma_calme", a["sigma_calme"])
    note("reg_p_agite", a["p_agite"])
    note("reg_p_calme", a["p_calme"])
    note("reg_duree_agite", 1 / (1 - a["p_agite"]))
    note("reg_duree_calme", 1 / (1 - a["p_calme"]))
    cal = S[S.index <= "2016-12-31"]
    test = S[S.index > "2016-12-31"]
    note("reg_semaines_calibration", len(cal))
    note("reg_semaines_test", len(test))
    seuil = cal["vol26"].median()
    note("reg_seuil_vol26", seuil)
    test = test.assign(markov=(test["prob"] > 0.5).astype(int), seuil=(test["vol26"] > seuil).astype(int))
    tableau("s_regimes", S.assign(markov=(S["prob"] > 0.5).astype(int), seuil=(S["vol26"] > seuil).astype(int)))
    for cle, col in (("h9", "markov"), ("h10", "seuil")):
        m = reg_nw(test["vol_fut"], test[[col]], 13)
        coef, t = m.params[col], m.tvalues[col]
        p = float(stats.norm.sf(t))
        tests[cle] = p
        note(f"{cle}_coef", coef)
        note(f"{cle}_t", t)
        note(f"{cle}_p", p)
        note(f"{cle}_n", int(m.nobs))
        note(f"{cle}_const", m.params["const"])
        note(f"{cle}_part_agite", test[col].mean())
        ep = episodes(test[col])
        note(f"{cle}_episodes", len(ep))
        note(f"{cle}_duree_moy", ep.mean())
        note(f"{cle}_duree_med", ep.median())
        # volatilité réalisée dans chaque état (hors échantillon)
        note(f"{cle}_vol_agite", test.loc[test[col] == 1, "r"].std() * np.sqrt(52))
        note(f"{cle}_vol_calme", test.loc[test[col] == 0, "r"].std() * np.sqrt(52))
    m = reg_nw(test["vol_fut"], test[["vol26", "prob"]], 13)
    tests["h11"] = float(stats.norm.sf(m.tvalues["prob"]))
    note("h11_coef", m.params["prob"])
    note("h11_t", m.tvalues["prob"])
    note("h11_p", tests["h11"])
    note("h11_coef_vol26", m.params["vol26"])
    note("h11_t_vol26", m.tvalues["vol26"])
    note("h11_r2", m.rsquared)
    note("h11_r2_vol26_seule", reg_nw(test["vol_fut"], test[["vol26"]], 13).rsquared)
    note("reg_corr_prob_vol26", test["prob"].corr(test["vol26"]))
    note("reg_accord", (test["markov"] == test["seuil"]).mean())
    # robustesse des régimes
    rob = []
    for nom, fin_c, h, sp, sq in (("Principale", "2016-12-31", 13, 0.5, 0.5),
                                  ("Calibration jusqu'en 2014", "2014-12-31", 13, 0.5, 0.5),
                                  ("Horizon de 4 semaines", "2016-12-31", 4, 0.5, 0.5),
                                  ("Horizon de 26 semaines", "2016-12-31", 26, 0.5, 0.5),
                                  ("Probabilité > 0,7 ; quartile supérieur", "2016-12-31", 13, 0.7, 0.75)):
        S2 = S if (fin_c, h) == ("2016-12-31", 13) else series_regimes(fin_c, h)
        c2, t2 = S2[S2.index <= fin_c], S2[S2.index > fin_c]
        sl = c2["vol26"].quantile(sq)
        t2 = t2.assign(markov=(t2["prob"] > sp).astype(int), seuil=(t2["vol26"] > sl).astype(int))
        lags = max(h, 4)
        mk = reg_nw(t2["vol_fut"], t2[["markov"]], lags)
        se = reg_nw(t2["vol_fut"], t2[["seuil"]], lags)
        bo = reg_nw(t2["vol_fut"], t2[["vol26", "prob"]], lags)
        rob.append({"variante": nom, "markov_coef": mk.params["markov"], "markov_t": mk.tvalues["markov"],
                    "seuil_coef": se.params["seuil"], "seuil_t": se.tvalues["seuil"],
                    "h11_coef": bo.params["prob"], "h11_t": bo.tvalues["prob"],
                    "sigma_agite": S2.attrs["sigma_agite"], "sigma_calme": S2.attrs["sigma_calme"]})
    RB = tableau("t12_robustesse_regimes", pd.DataFrame(rob).set_index("variante"))
    note("rob_reg_h9_tmin", RB["markov_t"].min())
    note("rob_reg_h9_tmax", RB["markov_t"].max())
    note("rob_reg_h10_tmin", RB["seuil_t"].min())
    note("rob_reg_h10_tmax", RB["seuil_t"].max())
    note("rob_reg_h11_tmin", RB["h11_t"].min())
    note("rob_reg_h11_tmax", RB["h11_t"].max())


if __name__ == "__main__":
    main()
