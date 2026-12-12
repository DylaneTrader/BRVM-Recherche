"""Étude du comportement des cours autour du détachement du dividende : calculs, tableaux, figures et
chiffres de l'article.

    python recherche/detachement_dividende/etude.py

Écrit dans recherche/detachement_dividende/sortie/ : tableaux (CSV), figures (PNG 300 dpi) et chiffres.json,
d'où viennent tous les nombres de l'article. Les hypothèses H1 à H6 et les analyses exploratoires E1 à E4
suivent la fiche d'hypothèses figée le 12/12/2026 (empreinte SHA-256 dans JOURNAL.md) : définitions,
échantillons, tests unilatéraux, erreurs types groupées par semaine du détachement, correction de Holm.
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
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

sys.path.insert(0, str(Path(__file__).resolve().parent))
import donnees as D  # noqa: E402
import figures as FIG  # noqa: E402

warnings.simplefilter("ignore")
SORTIE = Path(__file__).resolve().parent / "sortie"
SORTIE.mkdir(exist_ok=True)

FEN_MAX = 10              # séances suivies après le jour 0
VEILLE_MAX = 10           # cours de la veille cherché au plus 10 séances avant le jour 0
LIMITE = 0.075            # limite de variation journalière
TOLERANCE = 0.001         # 0,1 point d'arrondi (H3)
SEUIL = 0.05
HORIZON = 5               # fenêtre de rattrapage principale (H2, H4, H5)
GRAINE = 20261212
CHIFFRES: dict = {}


def note(cle: str, valeur) -> None:
    if isinstance(valeur, (np.floating, float)):
        valeur = None if not np.isfinite(valeur) else float(valeur)
    elif isinstance(valeur, (np.integer,)):
        valeur = int(valeur)
    elif isinstance(valeur, np.bool_):
        valeur = bool(valeur)
    CHIFFRES[cle] = valeur


def tableau(nom: str, df: pd.DataFrame) -> pd.DataFrame:
    df.to_csv(SORTIE / f"{nom}.csv", sep=";", decimal=",", encoding="utf-8-sig")
    return df


# ---------------------------------------------------------------------------
# Construction des événements
# ---------------------------------------------------------------------------

def construire() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Une ligne par événement : cours de la veille, cours P(k) pour k = 0..10, rendements de marché
    cumulés, rapports de baisse, rendements anormaux, volumes. Renvoie aussi les trajectoires de -10 à +10
    (rendement anormal cumulé et volume anormal) par événement."""
    ev = D.evenements()
    s = D.seances()
    cl, val = D.echanges()
    px = cl.ffill()
    rm_brvmc = D.brvmc()
    lignes, chemins, volumes = [], {}, {}
    for x in ev.itertuples():
        t = x.Ticker
        if t not in cl.columns:
            continue
        k0 = int(s.searchsorted(x.Date_Detachement))
        c = cl[t].to_numpy(dtype=float)
        avant = [j for j in range(k0 - 1, max(-1, k0 - 1 - VEILLE_MAX), -1) if np.isfinite(c[j])]
        if not avant or k0 >= len(s):
            continue
        j1 = avant[0]
        p1 = c[j1]
        rm = D.rendement_marche_hors(t).to_numpy(dtype=float)
        rb = rm_brvmc.to_numpy(dtype=float)
        lg = {"id": x.id, "ticker": t, "date": x.Date_Detachement, "annee": x.Date_Detachement.year,
              "pays": x.pays, "exercice": x.exercice, "estime": bool(x.estime), "brut_publie": bool(x.brut_publie),
              "D": x.D, "D_brut": x.D_brut, "taux_irvm": x.taux_irvm, "P_veille": p1,
              "ecart_veille": k0 - j1, "echange_veille": j1 == k0 - 1,
              "echange_j0": bool(np.isfinite(c[k0])), "semaine": f"{x.Date_Detachement.isocalendar().year}-"
              f"{x.Date_Detachement.isocalendar().week:02d}"}
        lg["y"] = x.D / p1
        dernier = np.nan
        nb_ech = 0
        for k in range(0, FEN_MAX + 1):
            j = k0 + k
            if j >= len(s):
                lg[f"P{k}"] = np.nan
                continue
            if np.isfinite(c[j]):
                dernier = c[j]
                nb_ech += 1
            lg[f"P{k}"] = dernier
            lg[f"Rm{k}"] = np.prod(1 + rm[k0:j + 1]) - 1
            lg[f"Rb{k}"] = np.prod(1 + rb[k0:j + 1]) - 1
        lg["liquide"] = bool(all(np.isfinite(c[j]) for j in range(k0 - 5, min(len(s), k0 + 6))))
        lg["seances_echangees_0_5"] = int(sum(np.isfinite(c[j]) for j in range(k0, min(len(s), k0 + 6))))
        # volume anormal (H6) : titre coté depuis au moins 60 séances
        v = np.log1p(val[t].to_numpy(dtype=float))
        premiere = int(np.argmax(np.isfinite(c)))
        if k0 - 60 >= premiere and k0 + 5 < len(s):
            norme = v[k0 - 60:k0 - 10].mean()
            lg["AV"] = v[k0 - 3:k0 + 4].mean() - norme
            lg["AV_avant"] = v[k0 - 5:k0].mean() - norme
            lg["AV_apres"] = v[k0:k0 + 6].mean() - norme
            ech = np.isfinite(c)
            lg["AV_part"] = ech[k0 - 3:k0 + 4].mean() - ech[k0 - 60:k0 - 10].mean()
            if k0 + 10 < len(s):
                volumes[x.id] = pd.Series(v[k0 - 10:k0 + 11] - norme, index=range(-10, 11))
        # trajectoire (E3) : rendement anormal cumulé depuis la clôture de la séance -11, dividende compris
        if k0 - 11 >= 0 and k0 + 10 < len(s):
            p = px[t].to_numpy(dtype=float)
            if np.isfinite(p[k0 - 11]) and p[k0 - 11] > 0:
                base = p[k0 - 11]
                cum_m = np.cumprod(1 + rm[k0 - 10:k0 + 11])
                brut = np.array([p[k0 + k] + (x.D if k >= 0 else 0.0) for k in range(-10, 11)]) / base
                chemins[x.id] = pd.Series(brut - cum_m, index=range(-10, 11))
            # alignement (E1) : séance de la plus forte baisse ajustée du marché entre -3 et +3
            ar = [(p[k0 + k] / p[k0 + k - 1] - 1 - rm[k0 + k]) if p[k0 + k - 1] > 0 else np.nan
                  for k in range(-3, 4)]
            lg["jour_plus_forte_baisse"] = int(np.nanargmin(ar)) - 3 if np.isfinite(ar).any() else np.nan
        lignes.append(lg)
    e = pd.DataFrame(lignes)
    for k in range(0, FEN_MAX + 1):
        e[f"PDR{k}"] = (e["P_veille"] * (1 + e[f"Rm{k}"]) - e[f"P{k}"]) / e["D"]
        e[f"PDRbrut{k}"] = (e["P_veille"] - e[f"P{k}"]) / e["D"]
        e[f"PDRb{k}"] = (e["P_veille"] * (1 + e[f"Rb{k}"]) - e[f"P{k}"]) / e["D"]
        e[f"PDRgross{k}"] = (e["P_veille"] * (1 + e[f"Rm{k}"]) - e[f"P{k}"]) / e["D_brut"]
        e[f"AR{k}"] = (e[f"P{k}"] + e["D"]) / e["P_veille"] - 1 - e[f"Rm{k}"]
    e["r0"] = e["P0"] / e["P_veille"] - 1
    e["rattrapage"] = e[f"PDR{HORIZON}"] - e["PDR0"]
    e["grand"] = e["y"] > LIMITE
    return e, pd.DataFrame(chemins).T, pd.DataFrame(volumes).T


# ---------------------------------------------------------------------------
# Statistiques
# ---------------------------------------------------------------------------

def moyenne_groupee(x: pd.Series, g: pd.Series, mu0: float = 0.0, sens: str = "plus") -> dict:
    """Moyenne, erreur type groupée par semaine (sandwich, correction G/(G-1)·(N-1)/(N-1)), t à G-1 degrés
    de liberté, p unilatérale (``sens`` : « plus » pour moyenne > mu0, « moins » pour moyenne < mu0)."""
    m = x.notna() & g.notna()
    x, g = x[m].astype(float), g[m]
    n, G = len(x), g.nunique()
    moy = x.mean()
    u = (x - moy).groupby(g).sum()
    se = np.sqrt(G / (G - 1) * (u ** 2).sum()) / n
    t = (moy - mu0) / se
    p = stats.t.sf(t, G - 1) if sens == "plus" else stats.t.cdf(t, G - 1)
    lo, hi = moy + np.array([-1, 1]) * stats.t.ppf(0.975, G - 1) * se
    return {"n": n, "semaines": G, "moyenne": moy, "mediane": x.median(), "et": x.std(), "se": se, "t": t,
            "p": p, "ic_bas": lo, "ic_haut": hi}


def regression_groupee(y: pd.Series, X: pd.DataFrame, g: pd.Series, coef: str, sens: str = "plus") -> dict:
    m = y.notna() & X.notna().all(axis=1) & g.notna()
    mod = sm.OLS(y[m].astype(float), sm.add_constant(X[m].astype(float))).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(g[m])[0]})
    G = g[m].nunique()
    b, se = mod.params[coef], mod.bse[coef]
    t = b / se
    p = stats.t.sf(t, G - 1) if sens == "plus" else stats.t.cdf(t, G - 1)
    return {"n": int(m.sum()), "semaines": G, "coef": b, "se": se, "t": t, "p": p,
            "constante": mod.params["const"], "r2": mod.rsquared}


def bootstrap_semaines(x: pd.Series, g: pd.Series, tirages: int = 2000) -> tuple[float, float]:
    """Intervalle à 95 % de la moyenne par bootstrap de blocs (semaines tirées avec remise)."""
    m = x.notna()
    x, g = x[m].astype(float), g[m]
    blocs = [v.to_numpy() for _, v in x.groupby(g)]
    rng = np.random.default_rng(GRAINE)
    moy = []
    for _ in range(tirages):
        idx = rng.integers(0, len(blocs), len(blocs))
        tire = np.concatenate([blocs[i] for i in idx])
        moy.append(tire.mean())
    return tuple(np.percentile(moy, [2.5, 97.5]))


def winsor(x: pd.Series, q: float = 0.01) -> pd.Series:
    lo, hi = x.quantile([q, 1 - q])
    return x.clip(lo, hi)


# ---------------------------------------------------------------------------
# Hypothèses
# ---------------------------------------------------------------------------

def variantes(e: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Sous-échantillons et variantes de robustesse (fiche d'hypothèses, lettres a à i)."""
    return {
        "principal": e,
        "a_sans_dates_estimees": e[~e["estime"]],
        "b_2016_2020": e[e["annee"] <= 2020],
        "b_2021_2026": e[e["annee"] >= 2021],
        "h_liquides": e[e["liquide"]],
        "i_rendement_au_plus_7_5": e[~e["grand"]],
    }


def h1(e: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    b = e[e["echange_j0"]]
    res = moyenne_groupee(b["PDR0"], b["semaine"], 1.0, "moins")
    lignes = []
    for nom, v in variantes(b).items():
        r = moyenne_groupee(v["PDR0"], v["semaine"], 1.0, "moins")
        lignes.append({"variante": nom, **r})
    for nom, col in (("c_sans_ajustement_marche", "PDRbrut0"), ("d_brvm_composite", "PDRb0"),
                     ("g_dividende_brut", "PDRgross0")):
        lignes.append({"variante": nom, **moyenne_groupee(b[col], b["semaine"], 1.0, "moins")})
    lignes.append({"variante": "e_winsorise_1_99", **moyenne_groupee(winsor(b["PDR0"]), b["semaine"], 1.0, "moins")})
    w = stats.wilcoxon(b["PDR0"].dropna() - 1, alternative="less")
    bl, bh = bootstrap_semaines(b["PDR0"], b["semaine"])
    lignes.append({"variante": "f_wilcoxon_bootstrap", "n": res["n"], "mediane": res["mediane"], "p": w.pvalue,
                   "ic_bas": bl, "ic_haut": bh, "moyenne": res["moyenne"]})
    return res, pd.DataFrame(lignes).set_index("variante")


def h2(e: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    b = e[e["echange_j0"]]
    res = moyenne_groupee(b["rattrapage"], b["semaine"], 0.0, "plus")
    lignes = []
    for nom, v in variantes(b).items():
        lignes.append({"variante": nom, **moyenne_groupee(v["rattrapage"], v["semaine"], 0.0, "plus")})
    for k in (3, 10):
        lignes.append({"variante": f"fenetre_{k}", **moyenne_groupee(b[f"PDR{k}"] - b["PDR0"], b["semaine"])})
    lignes.append({"variante": "d_brvm_composite", **moyenne_groupee(b[f"PDRb{HORIZON}"] - b["PDRb0"], b["semaine"])})
    lignes.append({"variante": "e_winsorise_1_99", **moyenne_groupee(winsor(b["rattrapage"]), b["semaine"])})
    w = stats.wilcoxon(b["rattrapage"].dropna(), alternative="greater")
    bl, bh = bootstrap_semaines(b["rattrapage"], b["semaine"])
    lignes.append({"variante": "f_wilcoxon_bootstrap", "n": res["n"], "mediane": res["mediane"], "p": w.pvalue,
                   "ic_bas": bl, "ic_haut": bh, "moyenne": res["moyenne"]})
    return res, pd.DataFrame(lignes).set_index("variante")


def h3(e: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    out = {}
    listes = []
    for nom, seuil in (("principal", LIMITE), ("marge_8_5", 0.085)):
        b = e[e["echange_j0"] & (e["y"] > seuil)]
        viol = b["r0"] < -(LIMITE + TOLERANCE)
        lo, hi = proportion_confint(int(viol.sum()), len(b), method="wilson")
        out[nom] = {"n": len(b), "violations": int(viol.sum()), "part": viol.mean(), "ic_bas": lo, "ic_haut": hi,
                    "r0_min": b["r0"].min(), "part_a_la_limite": (b["r0"] <= -(LIMITE - TOLERANCE)).mean()}
        if nom == "principal":
            listes = b[viol][["id", "D", "P_veille", "y", "r0", "estime"]]
    return out, listes


def h4(e: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    b = e[e["echange_j0"]].copy()
    b["grand_i"] = b["grand"].astype(float)
    res = regression_groupee(b["rattrapage"], b[["grand_i"]], b["semaine"], "grand_i")
    lignes = [{"variante": "principal", **res}]
    b["grand85"] = (b["y"] > 0.085).astype(float)
    lignes.append({"variante": "seuil_8_5", **regression_groupee(b["rattrapage"], b[["grand85"]], b["semaine"], "grand85")})
    lignes.append({"variante": "rendement_continu", **regression_groupee(b["rattrapage"], b[["y"]], b["semaine"], "y")})
    for nom, v in variantes(b).items():
        if nom in ("principal", "i_rendement_au_plus_7_5"):
            continue
        lignes.append({"variante": nom, **regression_groupee(v["rattrapage"], v[["grand_i"]], v["semaine"], "grand_i")})
    return res, pd.DataFrame(lignes).set_index("variante")


def h5(e: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    b = e[e["echange_j0"]].copy()
    col = f"PDR{HORIZON}"
    res = regression_groupee(b[col], b[["y"]], b["semaine"], "y")
    lignes = [{"variante": "principal", **res}]
    lignes.append({"variante": "e_winsorise_1_99",
                   **regression_groupee(winsor(b[col]), b[["y"]], b["semaine"], "y")})
    fe = pd.get_dummies(b["annee"], prefix="an", drop_first=True, dtype=float)
    lignes.append({"variante": "effets_fixes_annee",
                   **regression_groupee(b[col], pd.concat([b[["y"]], fe], axis=1), b["semaine"], "y")})
    for nom, v in variantes(b).items():
        if nom in ("principal", "i_rendement_au_plus_7_5"):
            continue
        lignes.append({"variante": nom, **regression_groupee(v[col], v[["y"]], v["semaine"], "y")})
    b["y_brut"] = b["D_brut"] / b["P_veille"]
    lignes.append({"variante": "g_dividende_brut",
                   **regression_groupee(b[f"PDRgross{HORIZON}"], b[["y_brut"]], b["semaine"], "y_brut")})
    return res, pd.DataFrame(lignes).set_index("variante")


def h6(e: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    b = e[e["AV"].notna()]
    res = moyenne_groupee(b["AV"], b["semaine"], 0.0, "plus")
    lignes = [{"variante": "principal", **res}]
    for nom, col in (("avant_-5_-1", "AV_avant"), ("apres_0_5", "AV_apres"), ("part_seances_echangees", "AV_part")):
        lignes.append({"variante": nom, **moyenne_groupee(b[col], b["semaine"])})
    for nom, v in variantes(b).items():
        if nom in ("principal", "h_liquides", "i_rendement_au_plus_7_5"):
            continue
        lignes.append({"variante": nom, **moyenne_groupee(v["AV"], v["semaine"])})
    return res, pd.DataFrame(lignes).set_index("variante")


# ---------------------------------------------------------------------------
# Programme
# ---------------------------------------------------------------------------

def main() -> None:
    t0 = time.time()
    e, chemins, volumes = construire()
    tableau("t0_evenements", e.set_index("id").drop(columns=[c for c in e.columns if c.startswith(("Rm", "Rb"))]))
    ev_tous = D.evenements()
    j0 = e[e["echange_j0"]]

    # -- données --
    note("n_dividendes_dates", len(ev_tous))
    note("n_evenements", len(e))
    note("n_titres", e["ticker"].nunique())
    note("n_echange_j0", len(j0))
    note("n_sans_echange_j0", int((~e["echange_j0"]).sum()))
    note("n_semaines", j0["semaine"].nunique())
    note("n_estimes", int(e["estime"].sum()))
    note("n_estimes_j0", int(j0["estime"].sum()))
    note("n_brut_publie", int(e["brut_publie"].sum()))
    note("n_liquides", int(j0["liquide"].sum()))
    note("n_grands", int(j0["grand"].sum()))
    note("n_petits", int((~j0["grand"]).sum()))
    note("premiere_date", e["date"].min().strftime("%d/%m/%Y"))
    note("derniere_date", e["date"].max().strftime("%d/%m/%Y"))
    note("n_veille_non_echangee", int((~e["echange_veille"]).sum()))
    note("y_mediane", j0["y"].median())
    note("y_q1", j0["y"].quantile(0.25))
    note("y_q3", j0["y"].quantile(0.75))
    note("y_max", j0["y"].max())
    note("D_median", j0["D"].median())
    note("P_veille_median", j0["P_veille"].median())
    desc = pd.DataFrame({
        "evenements": e.groupby("annee").size(),
        "echanges_j0": j0.groupby("annee").size(),
        "rendement_median": j0.groupby("annee")["y"].median(),
        "part_au_dela_7_5": j0.groupby("annee")["grand"].mean(),
        "dates_estimees": e.groupby("annee")["estime"].sum(),
    })
    tableau("t1_evenements_par_annee", desc)
    par_pays = pd.DataFrame({"evenements": e.groupby("pays").size(),
                             "rendement_median": j0.groupby("pays")["y"].median(),
                             "PDR0_moyen": j0.groupby("pays")["PDR0"].mean(),
                             f"PDR{HORIZON}_moyen": j0.groupby("pays")[f"PDR{HORIZON}"].mean()})
    par_pays.index = [D.PAYS[p] for p in par_pays.index]
    tableau("t2_par_pays", par_pays.sort_values("evenements", ascending=False))
    for p, l in par_pays.iterrows():
        note(f"pays_{p}_n", l["evenements"])

    # -- hypothèses --
    r1, t1 = h1(e)
    r2, t2 = h2(e)
    r3, l3 = h3(e)
    r4, t4 = h4(e)
    r5, t5 = h5(e)
    r6, t6 = h6(e)
    tableau("t3_h1_robustesse", t1)
    tableau("t4_h2_robustesse", t2)
    tableau("t5_h3_violations", l3.set_index("id"))
    tableau("t6_h4_robustesse", t4)
    tableau("t7_h5_robustesse", t5)
    tableau("t8_h6_robustesse", t6)
    pv = {"H1": r1["p"], "H2": r2["p"], "H4": r4["p"], "H5": r5["p"], "H6": r6["p"]}
    rej, p_holm, _, _ = multipletests(list(pv.values()), alpha=SEUIL, method="holm")
    synthese = pd.DataFrame({"p": list(pv.values()), "p_holm": p_holm, "retenue": rej}, index=list(pv))
    tableau("t9_holm", synthese)
    for h, l in synthese.iterrows():
        note(f"{h.lower()}_p", l["p"])
        note(f"{h.lower()}_p_holm", l["p_holm"])
        note(f"{h.lower()}_retenue", bool(l["retenue"]))
    for cle, r in (("h1", r1), ("h2", r2), ("h6", r6)):
        for k in ("n", "semaines", "moyenne", "mediane", "et", "se", "t", "ic_bas", "ic_haut"):
            note(f"{cle}_{k}", r[k])
    for cle, r in (("h4", r4), ("h5", r5)):
        for k in ("n", "semaines", "coef", "se", "t", "constante", "r2"):
            note(f"{cle}_{k}", r[k])
    for nom, r in r3.items():
        for k, v in r.items():
            note(f"h3_{nom}_{k}", v)
    h3_retenue = r3["principal"]["part"] <= 0.05
    note("h3_retenue", bool(h3_retenue))
    for tab, cle in ((t1, "h1"), (t2, "h2"), (t6, "h6")):
        for v, l in tab.iterrows():
            for k in ("n", "moyenne", "mediane", "t", "p", "ic_bas", "ic_haut"):
                if k in l and pd.notna(l[k]):
                    note(f"{cle}_rob_{v}_{k}", l[k])
    for tab, cle in ((t4, "h4"), (t5, "h5")):
        for v, l in tab.iterrows():
            for k in ("n", "coef", "t", "p", "constante"):
                note(f"{cle}_rob_{v}_{k}", l[k])

    # moyennes par groupe et par horizon
    prof = []
    for k in range(0, FEN_MAX + 1):
        for nom, g in (("tous", j0), ("au_plus_7_5", j0[~j0["grand"]]), ("au_dela_7_5", j0[j0["grand"]])):
            r = moyenne_groupee(g[f"PDR{k}"], g["semaine"], 1.0, "moins")
            prof.append({"k": k, "groupe": nom, "PDR": r["moyenne"], "ic_bas": r["ic_bas"], "ic_haut": r["ic_haut"],
                         "AR": g[f"AR{k}"].mean(), "n": r["n"]})
    prof = pd.DataFrame(prof)
    tableau("t10_pdr_par_horizon", prof.set_index(["groupe", "k"]))
    for _, l in prof.iterrows():
        if l["k"] in (0, 1, 2, 3, 5, 10):
            note(f"pdr_{l['groupe']}_{int(l['k'])}", l["PDR"])
            note(f"pdr_{l['groupe']}_{int(l['k'])}_bas", l["ic_bas"])
            note(f"pdr_{l['groupe']}_{int(l['k'])}_haut", l["ic_haut"])
            note(f"ar_{l['groupe']}_{int(l['k'])}", l["AR"])
    r5c = moyenne_groupee(j0[f"PDR{HORIZON}"], j0["semaine"], 1.0, "moins")
    note("pdr5_t_contre_1", r5c["t"])
    note("pdr5_p_contre_1_bilateral", 2 * min(r5c["p"], 1 - r5c["p"]))
    ar0 = moyenne_groupee(j0["AR0"], j0["semaine"], 0.0, "plus")
    note("ar0_moyen", ar0["moyenne"])
    note("ar0_t", ar0["t"])
    ar5 = moyenne_groupee(j0[f"AR{HORIZON}"], j0["semaine"], 0.0, "plus")
    note("ar5_moyen", ar5["moyenne"])
    note("ar5_t", ar5["t"])
    for nom, g in (("au_plus_7_5", j0[~j0["grand"]]), ("au_dela_7_5", j0[j0["grand"]])):
        r = moyenne_groupee(g["rattrapage"], g["semaine"])
        note(f"rattrapage_{nom}", r["moyenne"])
        note(f"r0_median_{nom}", g["r0"].median())
        note(f"part_r0_a_la_limite_{nom}", (g["r0"] <= -(LIMITE - TOLERANCE)).mean())
    # part des événements à fort rendement encore à la limite le jour 1
    g = j0[j0["grand"]]
    r1j = g["P1"] / g["P0"] - 1
    note("part_grand_limite_j1", (r1j <= -(LIMITE - TOLERANCE)).mean())

    # -- exploratoire --
    # E1 : alignement
    al = e["jour_plus_forte_baisse"].dropna().astype(int)
    tab_al = pd.crosstab(e.loc[al.index, "jour_plus_forte_baisse"].astype(int), e.loc[al.index, "estime"])
    tab_al.columns = ["date_publiee" if not c else "date_estimee" for c in tab_al.columns]
    tableau("t11_e1_alignement", tab_al)
    note("e1_part_jour0_publiees", (al[~e.loc[al.index, "estime"]] == 0).mean())
    note("e1_part_jour0_estimees", (al[e.loc[al.index, "estime"]] == 0).mean())
    note("e1_part_jour0", (al == 0).mean())
    note("e1_part_jour_moins1", (al == -1).mean())
    note("e1_part_jour1", (al == 1).mean())
    note("e1_n", len(al))
    # E2 : fiscalité
    nb = j0[~j0["brut_publie"]]
    e2 = []
    for p, g in nb.groupby("pays"):
        e2.append({"pays": D.PAYS[p], "n": len(g), "taux_moyen": g["taux_irvm"].mean(),
                   "attendu_brut": 1 - g["taux_irvm"].mean(), f"PDR{HORIZON}_brut": g[f"PDRgross{HORIZON}"].mean(),
                   f"PDR{HORIZON}_net": g[f"PDR{HORIZON}"].mean()})
    e2 = pd.DataFrame(e2).set_index("pays").sort_values("n", ascending=False)
    tableau("t12_e2_fiscalite", e2)
    rg = moyenne_groupee(nb[f"PDRgross{HORIZON}"] - (1 - nb["taux_irvm"]), nb["semaine"], 0.0, "plus")
    note("e2_ecart_brut_attendu", rg["moyenne"])
    note("e2_ecart_brut_attendu_t", rg["t"])
    note("e2_pdr5_brut", nb[f"PDRgross{HORIZON}"].mean())
    note("e2_n", len(nb))
    xr = regression_groupee(nb[f"PDRgross{HORIZON}"], (1 - nb["taux_irvm"]).rename("un_moins_t").to_frame(),
                            nb["semaine"], "un_moins_t")
    note("e2_pente_un_moins_t", xr["coef"])
    note("e2_pente_t", xr["t"])
    # E3 : trajectoire
    ch = chemins.join(e.set_index("id")[["grand", "echange_j0"]])
    ch = ch[ch["echange_j0"]]
    traj = pd.DataFrame({
        "tous": ch[list(range(-10, 11))].mean(),
        "au_plus_7_5": ch[~ch["grand"]][list(range(-10, 11))].mean(),
        "au_dela_7_5": ch[ch["grand"]][list(range(-10, 11))].mean(),
    })
    tableau("t13_e3_trajectoire", traj)
    note("e3_car_moins1", traj.loc[-1, "tous"])
    note("e3_car_plus10", traj.loc[10, "tous"])
    note("e3_n", len(ch))
    vol = volumes.join(e.set_index("id")[["grand"]])
    traj_v = pd.DataFrame({"tous": vol[list(range(-10, 11))].mean(),
                           "au_dela_7_5": vol[vol["grand"]][list(range(-10, 11))].mean(),
                           "au_plus_7_5": vol[~vol["grand"]][list(range(-10, 11))].mean()})
    tableau("t14_volumes_par_jour", traj_v)
    note("vol_pic_jour", int(traj_v["tous"].idxmax()))
    note("vol_pic", traj_v["tous"].max())
    note("vol_jour0", traj_v.loc[0, "tous"])
    note("vol_jour_moins1", traj_v.loc[-1, "tous"])
    # E4 : capture du dividende (gain brut avant frais, ajusté ou non du marché)
    cap = []
    for k in (0, HORIZON):
        brut = (j0[f"P{k}"] + j0["D"]) / j0["P_veille"] - 1
        aj = j0[f"AR{k}"]
        for nom, x in (("brut", brut), ("ajuste", aj)):
            r = moyenne_groupee(x, j0["semaine"])
            cap.append({"sortie": f"jour_{k}", "mesure": nom, "moyenne": r["moyenne"], "mediane": r["mediane"],
                        "t": r["t"], "part_positive": (x > 0).mean()})
            note(f"e4_{nom}_j{k}", r["moyenne"])
            note(f"e4_{nom}_j{k}_t", r["t"])
            note(f"e4_{nom}_j{k}_mediane", r["mediane"])
            note(f"e4_{nom}_j{k}_part_positive", (x > 0).mean())
    tableau("t15_e4_capture", pd.DataFrame(cap).set_index(["sortie", "mesure"]))

    # E5 (exploratoire, non annoncée dans la fiche d'hypothèses ; ajoutée après le rejet de H3) : ouverture et
    # plus bas du jour 0, pour voir si la limite de 7,5 % s'applique à un cours de référence ajusté du dividende
    ohl = []
    for x in j0.itertuples():
        a = D.M.action(x.ticker).loc[x.date]
        ohl.append((a["Ouverture"], a["Plus_Bas"], a["Plus_Haut"]))
    o, lo_, hi_ = (pd.Series([v[i] for v in ohl], index=j0.index) for i in range(3))
    ajuste = j0["P_veille"] - j0["D"]
    e5 = pd.DataFrame({"pdr_ouverture": (j0["P_veille"] - o) / j0["D"], "pdr_plus_bas": (j0["P_veille"] - lo_) / j0["D"],
                       "pdr_cloture": j0["PDRbrut0"], "ouverture_au_cours_ajuste": (o / ajuste - 1).abs() < 0.02,
                       "plus_bas_sous_limite": lo_ / j0["P_veille"] - 1 < -(LIMITE + TOLERANCE),
                       "cours_unique": (o == hi_) & (lo_ == hi_), "grand": j0["grand"]})
    t_e5 = e5.groupby("grand").mean().T
    t_e5.columns = ["au_plus_7_5", "au_dela_7_5"]
    t_e5["tous"] = e5.drop(columns="grand").mean()
    tableau("t16_e5_ouverture", t_e5)
    for k, l in t_e5.iterrows():
        for c in t_e5.columns:
            note(f"e5_{k}_{c}", l[c])

    # -- figures --
    FIG.rendements(j0)
    FIG.profil(prof)
    FIG.limite(j0)
    FIG.trajectoire(traj, traj_v)
    FIG.clientele(j0, HORIZON)

    note("horizon", HORIZON)
    note("seuil_limite", LIMITE)
    note("graine", GRAINE)
    with open(SORTIE / "chiffres.json", "w", encoding="utf-8") as f:
        json.dump(CHIFFRES, f, ensure_ascii=False, indent=1, default=str)
    print(f"{len(CHIFFRES)} chiffres, {time.time() - t0:.0f} s")
    print(synthese)
    print({k: v for k, v in r3.items()})


if __name__ == "__main__":
    main()
