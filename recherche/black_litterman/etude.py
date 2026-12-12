"""Étude Black-Litterman sur la BRVM : calculs, tableaux, figures et chiffres de l'article.

    python recherche/black_litterman/etude.py

Écrit dans recherche/black_litterman/sortie/ : tableaux (CSV), figures (PNG) et chiffres.json, d'où viennent
tous les nombres cités dans l'article. Données au commit figé de recherche/sources.json ; aucun code de
Scraper-BRVM ni de BRVM app n'est importé. Les règles appliquées sont celles de 02_hypotheses.md, figées le
12/12/2026 avant tout calcul (empreinte SHA-256 dans JOURNAL.md).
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import donnees as D  # noqa: E402
import modele as BL  # noqa: E402
import moteur as MO  # noqa: E402

warnings.simplefilter("ignore")
SORTIE = Path(__file__).resolve().parent / "sortie"
SORTIE.mkdir(exist_ok=True)
CHIFFRES: dict = {}

FIN_REGLAGE = pd.Timestamp("2018-12-31")
DEBUT_CONFIRMATION = pd.Timestamp("2019-01-01")
DIVIDENDE_DEBUT = pd.Timestamp("2017-01-01")
PREMIERE_DECISION = pd.Timestamp("2009-12-01")
DERNIERE_DECISION = pd.Timestamp("2026-09-30")
RF_MENSUEL = (1 + BL.RF_ANNUEL) ** (1 / 12) - 1
IC_FIXE = 0.05
STRATEGIES = ["EW", "CAP", "BL-N-M-C", "BL-E-0-C", "BL-E-M-C", "BL-E-M-B"]
NOMS = {"EW": "Parts égales", "CAP": "Capitalisation", "BL-N-M-C": "BL, a priori neutre, vues, complet",
        "BL-E-0-C": "BL, équilibre, vues nulles, complet", "BL-E-M-C": "BL, équilibre, vues, complet",
        "BL-E-M-B": "BL, équilibre, vues, bande (référence)",
        "BL-E-Mom-C": "BL, équilibre, momentum seul", "BL-E-Div-C": "BL, équilibre, dividende seul",
        "BL-N-0-C": "BL, a priori neutre, vues nulles", "EW-BH": "Parts égales achetées et conservées"}
HYPOTHESES = {"H1": ("BL-E-M-B", "EW"), "H2": ("BL-E-M-B", "CAP"), "H3": ("BL-E-M-C", "BL-N-M-C"),
              "H4": ("BL-E-M-C", "BL-E-0-C"), "H5": ("BL-E-M-B", "BL-E-M-C")}
CONFIGS = {"principale": {}, "frais_05": {"frais": 0.005}, "frais_15": {"frais": 0.015},
           "sans_participation": {"participation": None}, "ic_fixes": {"ic_fixe": True},
           "seuil_50": {"seuil": 0.50}}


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


def date_fr(d: pd.Timestamp) -> str:
    mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
            "novembre", "décembre"]
    return f"{d.day} {mois[d.month - 1]} {d.year}"


# ---------------------------------------------------------------------------
# Préparation : univers, covariances, signaux à chaque décision
# ---------------------------------------------------------------------------

def preparer(seuil: float) -> dict:
    p = D.panneaux()
    tr = D.rendement_total()
    div = D.dividendes()
    s = p["cours"].index
    fins = D.fins_de_mois()
    decisions = [d for d in fins if PREMIERE_DECISION <= d <= DERNIERE_DECISION]
    out = {}
    for d in decisions:
        k = int(s.get_loc(d))
        titres = BL.univers(k, p["cours"], p["liquide"], p["poids"], seuil)
        if len(titres) < 2:
            continue
        sigma, intensite = BL.covariance(k, tr, titres)
        w_m = p["poids"].iloc[k][titres]
        w_m = w_m / w_m.sum()
        mom = BL.momentum(k, tr, titres)
        dy = BL.rendement_dividende(k, div, p["cours_connu"], titres) if d >= DIVIDENDE_DEBUT else None
        out[k] = {"date": d, "titres": titres, "sigma": sigma, "w_m": w_m, "intensite": intensite,
                  "mom": mom, "dy": dy, "z_m": BL.score_rang(mom).reindex(titres).fillna(0.0),
                  "z_d": BL.score_rang(dy).reindex(titres).fillna(0.0) if dy is not None else None}
    # rendement du mois suivant (pour la calibration des coefficients d'information)
    ks = sorted(out)
    for i, k in enumerate(ks):
        k2 = int(s.get_loc(fins[fins.get_loc(out[k]["date"]) + 1])) if out[k]["date"] < fins[-1] else None
        out[k]["suivant"] = (tr.iloc[k2][out[k]["titres"]] / tr.iloc[k][out[k]["titres"]] - 1) if k2 else None
    return out


def calibrer(prep: dict) -> tuple[dict, pd.DataFrame]:
    """Coefficients d'information sur l'échantillon de réglage : corrélation de rang moyenne entre le signal
    et le rendement du mois suivant (le mois suivant doit finir au plus tard fin 2018)."""
    lignes = []
    for k, x in prep.items():
        if x["suivant"] is None or x["date"] >= pd.Timestamp("2018-12-01"):
            continue
        r = x["suivant"]
        lignes.append({"date": x["date"], "signal": "momentum", "ic": x["mom"].corr(r, method="spearman"),
                       "n": len(r)})
        if x["dy"] is not None:
            lignes.append({"date": x["date"], "signal": "dividende", "ic": x["dy"].corr(r, method="spearman"),
                           "n": len(r)})
    ic = pd.DataFrame(lignes)
    res = {}
    for sig, g in ic.groupby("signal"):
        y = g["ic"].dropna()
        hac = sm.OLS(y.to_numpy(), np.ones(len(y))).fit(cov_type="HAC", cov_kwds={"maxlags": 3})
        res[sig] = {"ic_estime": float(y.mean()), "t_hac": float(hac.tvalues[0]), "mois": int(len(y)),
                    "debut": g["date"].min(), "fin": g["date"].max(),
                    "ic_retenu": float(min(max(y.mean(), 0.0), BL.IC_MAX))}
    return res, ic


# ---------------------------------------------------------------------------
# Poids cibles
# ---------------------------------------------------------------------------

def cibles(prep: dict, ic_m: float, ic_d: float) -> dict[str, dict]:
    out = {nom: {} for nom in STRATEGIES + ["BL-E-Mom-C", "BL-E-Div-C", "BL-N-0-C"]}
    for k, x in prep.items():
        t = x["titres"]
        sig = x["sigma"].to_numpy()
        w_m = x["w_m"].to_numpy()
        vol = np.sqrt(np.diag(sig))
        z_d = x["z_d"].to_numpy() if x["z_d"] is not None else np.zeros(len(t))
        alpha = {"M": vol * (ic_m * x["z_m"].to_numpy() + ic_d * z_d), "0": None,
                 "Mom": vol * ic_m * x["z_m"].to_numpy(), "Div": vol * ic_d * z_d}
        out["EW"][k] = pd.Series(1 / len(t), index=t)
        out["CAP"][k] = pd.Series(w_m, index=t)
        for nom, (prior, vues) in {"BL-N-M-C": ("N", "M"), "BL-E-0-C": ("E", "0"), "BL-E-M-C": ("E", "M"),
                                   "BL-E-Mom-C": ("E", "Mom"), "BL-E-Div-C": ("E", "Div"),
                                   "BL-N-0-C": ("N", "0")}.items():
            post = BL.posterior(BL.a_priori(sig, w_m, prior), sig, alpha[vues])
            out[nom][k] = pd.Series(BL.allocation(post, depart=w_m), index=t)
        out["BL-E-M-B"][k] = out["BL-E-M-C"][k]
    return out


def marche() -> MO.Marche:
    p = D.panneaux()
    titres = list(p["cours"].columns)
    return MO.Marche(p["cours"].index, titres, p["cours"].to_numpy(float), p["cours_connu"].to_numpy(float),
                     p["echange"].to_numpy(bool), p["valeur_echangee"].to_numpy(float),
                     D.dividendes()[titres].to_numpy(float))


def lancer(m: MO.Marche, cib: dict, frais: float = MO.FRAIS, participation=MO.PARTICIPATION,
           noms: list[str] | None = None) -> dict:
    fins = D.fins_de_mois()
    out = {}
    for nom in noms or STRATEGIES:
        mode = "B" if nom.endswith("-B") else "C"
        res = MO.simuler(m, cib[nom], mode=mode, frais=frais, participation=participation)
        out[nom] = {"res": res, "mois": MO.mensuels(res, fins)}
    return out


# ---------------------------------------------------------------------------
# Mesures
# ---------------------------------------------------------------------------

def mesures(mo: pd.DataFrame, res: MO.Resultat | None = None) -> dict:
    r = mo["net"].dropna()
    v = (1 + r).cumprod()
    perte = float((v / v.cummax() - 1).min())
    ans = len(r) / 12
    e = r - RF_MENSUEL
    out = {"rendement_annuel": float(v.iloc[-1] ** (1 / ans) - 1),
           "rendement_brut_annuel": float((1 + mo.loc[r.index, "brut"]).prod() ** (1 / ans) - 1),
           "volatilite": float(r.std(ddof=1) * np.sqrt(12)),
           "sharpe": float(e.mean() / e.std(ddof=1) * np.sqrt(12)),
           "perte_max": perte,
           "rotation": float(mo.loc[r.index, "echanges"].mean() / 2 * 12),
           "frais_annuels": float(mo.loc[r.index, "frais"].mean() * 12),
           "mois": int(len(r))}
    if res is not None and len(res.execution):
        ex = res.execution[(res.execution.index >= r.index[0] - pd.offsets.MonthEnd(1)) &
                           (res.execution.index < r.index[-1])]
        if len(ex) and ex["achats_demandes"].sum() > 0:
            out["achats_executes"] = float(ex["achats_executes"].sum() / ex["achats_demandes"].sum())
            out["ventes_executees"] = float(ex["ventes_executees"].sum() / max(ex["ventes_demandees"].sum(), 1e-9))
            out["liquidites"] = float(ex["liquidites_avant"].mean())
    if res is not None and res.poids:
        pp = pd.DataFrame(res.poids).T
        pp = pp[(pp.index >= r.index[0] - pd.offsets.MonthEnd(1)) & (pp.index <= r.index[-1])]
        if len(pp):
            out["lignes"] = float((pp > 0.001).sum(axis=1).mean())
            out["poids_max"] = float(pp.max(axis=1).mean())
            out["titres_effectifs"] = float((1 / (pp ** 2).sum(axis=1)).mean())
    return out


def periode(mo: pd.DataFrame, debut=None, fin=None) -> pd.DataFrame:
    i = mo.index
    m = np.ones(len(i), bool)
    if debut is not None:
        m &= i >= debut
    if fin is not None:
        m &= i <= fin
    return mo[m]


def tests(sims: dict, blocs=(6,), n_boot: int = 4999, avec_h4: bool = True) -> pd.DataFrame:
    lignes = []
    for b in blocs:
        p = {}
        for h, (a, c) in HYPOTHESES.items():
            if h == "H4" and not avec_h4:
                continue
            ra = periode(sims[a]["mois"], DEBUT_CONFIRMATION)["net"].to_numpy()
            rc = periode(sims[c]["mois"], DEBUT_CONFIRMATION)["net"].to_numpy()
            t = BL.test_sharpe(ra, rc, RF_MENSUEL, bloc=b, n_boot=n_boot)
            p[h] = t["p"]
            lignes.append({"bloc": b, "hypothese": h, "strategie": a, "temoin": c, **t})
        ph = BL.holm(p)
        for l in lignes:
            if l["bloc"] == b:
                l["p_holm"] = ph[l["hypothese"]]
    df = pd.DataFrame(lignes)

    def verdict(l):
        if l["p_holm"] < 0.05:
            return "confirmée" if l["diff_mensuelle"] > 0 else "rejetée"
        return "non concluante"
    df["verdict"] = df.apply(verdict, axis=1)
    return df


# ---------------------------------------------------------------------------
# Programme principal
# ---------------------------------------------------------------------------

def main() -> None:
    t0 = time.time()
    import figures as FIG
    p = D.panneaux()
    s = p["cours"].index
    note("commit_brvm", D.depot.sources()["brvm"]["commit"][:8])
    note("depot_brvm", D.depot.sources()["brvm"]["depot"])
    note("date_debut", date_fr(s[0]))
    note("date_fin", date_fr(s[-1]))
    note("n_seances", len(s))
    note("n_titres", p["cours"].shape[1])

    m = marche()
    preps = {0.25: preparer(0.25)}
    prep = preps[0.25]
    print(f"préparation : {len(prep)} décisions, {time.time() - t0:.0f} s")
    ks = sorted(prep)
    note("premiere_decision", date_fr(prep[ks[0]]["date"]))
    note("derniere_decision", date_fr(prep[ks[-1]]["date"]))
    note("n_decisions", len(ks))

    # --- univers et marché ---
    u = pd.DataFrame({"date": [prep[k]["date"] for k in ks], "titres": [len(prep[k]["titres"]) for k in ks],
                      "poids_max_marche": [prep[k]["w_m"].max() for k in ks],
                      "titre_max": [prep[k]["w_m"].idxmax() for k in ks],
                      "titres_effectifs_marche": [1 / (prep[k]["w_m"] ** 2).sum() for k in ks],
                      "intensite_retrecissement": [prep[k]["intensite"] for k in ks]}).set_index("date")
    ua = u.groupby(u.index.year).agg({"titres": "mean", "poids_max_marche": "mean", "titres_effectifs_marche": "mean",
                                      "intensite_retrecissement": "mean"})
    tableau("t1_univers_par_annee", ua)
    note("univers_min", u["titres"].min())
    note("univers_max", u["titres"].max())
    note("univers_2010", ua.loc[2010, "titres"])
    note("univers_2018", ua.loc[2018, "titres"])
    note("univers_2026", ua.loc[2026, "titres"])
    note("univers_confirmation_moyen", u.loc[u.index >= "2018-12-01", "titres"].mean())
    note("poids_max_marche_2010", ua.loc[2010, "poids_max_marche"])
    note("poids_max_marche_2018", ua.loc[2018, "poids_max_marche"])
    note("poids_max_marche_2026", ua.loc[2026, "poids_max_marche"])
    note("titres_effectifs_marche_2026", ua.loc[2026, "titres_effectifs_marche"])
    note("titres_effectifs_marche_2010", ua.loc[2010, "titres_effectifs_marche"])
    note("intensite_moyenne", u["intensite_retrecissement"].mean())
    note("intensite_min", u["intensite_retrecissement"].min())
    note("intensite_max", u["intensite_retrecissement"].max())
    note("part_plafond_marche", float((u["poids_max_marche"] > BL.PLAFOND).mean()))
    note("dernier_plafond_marche", date_fr(u.index[u["poids_max_marche"] > BL.PLAFOND].max())
         if (u["poids_max_marche"] > BL.PLAFOND).any() else "aucun")

    # --- calibration ---
    cal, ic = calibrer(prep)
    tableau("t2_calibration", pd.DataFrame(cal).T)
    tableau("t2b_ic_mensuels", ic.set_index("date"))
    for sig, c in cal.items():
        for cle in ("ic_estime", "t_hac", "mois", "ic_retenu"):
            note(f"cal_{sig}_{cle}", c[cle])
        note(f"cal_{sig}_debut", date_fr(c["debut"]))
        note(f"cal_{sig}_fin", date_fr(c["fin"]))
    ic_m, ic_d = cal["momentum"]["ic_retenu"], cal["dividende"]["ic_retenu"]
    avec_h4 = (ic_m > 0) or (ic_d > 0)
    note("h4_testable", avec_h4)
    note("n_tests", 5 if avec_h4 else 4)
    print(f"IC : momentum {ic_m:.4f}, dividende {ic_d:.4f}")

    # --- simulations principales ---
    cib = cibles(prep, ic_m, ic_d)
    sims = lancer(m, cib)
    print(f"simulations principales : {time.time() - t0:.0f} s")

    lignes = []
    for nom in STRATEGIES:
        for per, (a, b) in {"confirmation": (DEBUT_CONFIRMATION, None), "reglage": (None, FIN_REGLAGE),
                            "totale": (None, None)}.items():
            mm = mesures(periode(sims[nom]["mois"], a, b), sims[nom]["res"])
            lignes.append({"strategie": nom, "periode": per, **mm})
            for cle, v in mm.items():
                note(f"{per}_{nom}_{cle}", v)
    perf = tableau("t3_performances", pd.DataFrame(lignes).set_index(["strategie", "periode"]))
    conf = periode(sims["EW"]["mois"], DEBUT_CONFIRMATION)
    note("confirmation_debut", date_fr(conf.index[0]))
    note("confirmation_fin", date_fr(conf.index[-1]))
    note("confirmation_mois", len(conf))
    reg = periode(sims["EW"]["mois"], None, FIN_REGLAGE)
    note("reglage_premier_mois", date_fr(reg.index[0]))

    # --- tests H1 à H5 ---
    tt = tests(sims, blocs=(6, 3, 12), avec_h4=avec_h4)
    tableau("t4_tests", tt.set_index(["bloc", "hypothese"]))
    for _, l in tt.iterrows():
        suf = "" if l["bloc"] == 6 else f"_b{l['bloc']}"
        for cle in ("diff_annuelle", "ic_bas_annuel", "ic_haut_annuel", "p", "p_holm"):
            note(f"{l['hypothese']}{suf}_{cle}", l[cle])
        note(f"{l['hypothese']}{suf}_verdict", l["verdict"])
    principal = tt[tt["bloc"] == 6]
    note("n_confirmees", int((principal["verdict"] == "confirmée").sum()))
    note("n_rejetees", int((principal["verdict"] == "rejetée").sum()))
    note("n_non_concluantes", int((principal["verdict"] == "non concluante").sum()))

    # --- décomposition ---
    def ecart(a, b, cle):
        return CHIFFRES[f"confirmation_{a}_{cle}"] - CHIFFRES[f"confirmation_{b}_{cle}"]
    deco = []
    for etape, (a, b) in {"a_priori": ("BL-E-M-C", "BL-N-M-C"), "vues": ("BL-E-M-C", "BL-E-0-C"),
                          "rotation": ("BL-E-M-B", "BL-E-M-C"), "reference_ew": ("BL-E-M-B", "EW"),
                          "reference_cap": ("BL-E-M-B", "CAP"), "application_ew": ("BL-N-M-C", "EW")}.items():
        d = {"etape": etape, "strategie": a, "temoin": b}
        for cle in ("rendement_annuel", "rendement_brut_annuel", "sharpe", "rotation", "frais_annuels"):
            d[cle] = ecart(a, b, cle)
            note(f"deco_{etape}_{cle}", d[cle])
        deco.append(d)
    tableau("t5_decomposition", pd.DataFrame(deco).set_index("etape"))

    # --- robustesse ---
    rob = []
    for nom_cfg, cfg in CONFIGS.items():
        if nom_cfg == "principale":
            continue
        if "seuil" in cfg:
            preps[cfg["seuil"]] = preparer(cfg["seuil"])
            c_cal, _ = calibrer(preps[cfg["seuil"]])
            cb = cibles(preps[cfg["seuil"]], c_cal["momentum"]["ic_retenu"], c_cal["dividende"]["ic_retenu"])
            note(f"rob_{nom_cfg}_ic_momentum", c_cal["momentum"]["ic_retenu"])
            note(f"rob_{nom_cfg}_ic_dividende", c_cal["dividende"]["ic_retenu"])
        elif cfg.get("ic_fixe"):
            cb = cibles(prep, IC_FIXE, IC_FIXE)
        else:
            cb = cib
        sm_ = lancer(m, cb, frais=cfg.get("frais", MO.FRAIS),
                     participation=cfg.get("participation", MO.PARTICIPATION) if "participation" in cfg
                     else MO.PARTICIPATION)
        t = tests(sm_, blocs=(6,), avec_h4=True)
        for _, l in t.iterrows():
            rob.append({"configuration": nom_cfg, "hypothese": l["hypothese"], "diff_annuelle": l["diff_annuelle"],
                        "p": l["p"], "p_holm": l["p_holm"], "verdict": l["verdict"]})
            note(f"rob_{nom_cfg}_{l['hypothese']}_diff", l["diff_annuelle"])
            note(f"rob_{nom_cfg}_{l['hypothese']}_p", l["p"])
            note(f"rob_{nom_cfg}_{l['hypothese']}_verdict", l["verdict"])
        for nom in STRATEGIES:
            mm = mesures(periode(sm_[nom]["mois"], DEBUT_CONFIRMATION), sm_[nom]["res"])
            rob.append({"configuration": nom_cfg, "hypothese": nom, "sharpe": mm["sharpe"],
                        "rendement_annuel": mm["rendement_annuel"], "rotation": mm["rotation"]})
            note(f"rob_{nom_cfg}_{nom}_sharpe", mm["sharpe"])
            note(f"rob_{nom_cfg}_{nom}_rendement_annuel", mm["rendement_annuel"])
        print(f"robustesse {nom_cfg} : {time.time() - t0:.0f} s", flush=True)
    robd = tableau("t6_robustesse", pd.DataFrame(rob))
    hyp = robd[robd["hypothese"].str.startswith("H")]
    note("rob_n_verdicts_differents", int(sum(
        (hyp["verdict"] != hyp["hypothese"].map(lambda h: CHIFFRES[f"{h}_verdict"])).to_numpy())))
    note("rob_n_comparaisons", len(hyp))
    for h in HYPOTHESES:
        x = hyp[hyp["hypothese"] == h]["diff_annuelle"]
        note(f"rob_{h}_diff_min", x.min())
        note(f"rob_{h}_diff_max", x.max())
        note(f"rob_{h}_signe_constant", bool((np.sign(x) == np.sign(CHIFFRES[f"{h}_diff_annuelle"])).all()))

    # --- analyses exploratoires ---
    expl = lancer(m, cib, noms=["BL-E-Mom-C", "BL-E-Div-C", "BL-N-0-C"])
    k_bh = max(k for k in prep if prep[k]["date"] < DEBUT_CONFIRMATION)
    bh = MO.simuler(m, {k_bh: cib["EW"][k_bh]}, mode="C", participation=None)
    expl["EW-BH"] = {"res": bh, "mois": MO.mensuels(bh, D.fins_de_mois())}
    ex = []
    for nom, x in expl.items():
        mm = mesures(periode(x["mois"], DEBUT_CONFIRMATION), x["res"])
        ex.append({"strategie": nom, **mm})
        for cle, v in mm.items():
            note(f"expl_{nom}_{cle}", v)
    tableau("t7_exploratoire", pd.DataFrame(ex).set_index("strategie"))
    for nom in ("BL-E-Mom-C", "BL-E-Div-C"):
        t = BL.test_sharpe(periode(expl[nom]["mois"], DEBUT_CONFIRMATION)["net"].to_numpy(),
                           periode(sims["BL-E-0-C"]["mois"], DEBUT_CONFIRMATION)["net"].to_numpy(), RF_MENSUEL)
        note(f"expl_{nom}_vs_E0_diff", t["diff_annuelle"])
        note(f"expl_{nom}_vs_E0_p", t["p"])

    # --- exploratoire : portefeuilles « sur le papier » (sans frais ni exécution : poids cibles appliqués aux
    # rendements dividendes réinvestis de la fin du mois à la fin du mois suivant, cours du dernier échange) ---
    pap = []
    for k, x in prep.items():
        if x["suivant"] is None:
            continue
        pap.append({"date": x["date"], **{nom: float((cib[nom][k] * x["suivant"].reindex(cib[nom][k].index)).sum())
                                          for nom in STRATEGIES if nom != "BL-E-M-B"}})
    pap = pd.DataFrame(pap).set_index("date")
    pap = pap[pap.index >= pd.Timestamp("2018-12-01")]
    lp = []
    for nom in pap.columns:
        x = pap[nom]
        mm = {"rendement_papier": float((1 + x).prod() ** (12 / len(x)) - 1),
              "sharpe_papier": float((x.mean() - RF_MENSUEL) / x.std(ddof=1) * np.sqrt(12)),
              "rendement_realiste": CHIFFRES[f"confirmation_{nom}_rendement_annuel"],
              "sharpe_realiste": CHIFFRES[f"confirmation_{nom}_sharpe"]}
        mm["ecart"] = mm["rendement_papier"] - mm["rendement_realiste"]
        lp.append({"strategie": nom, **mm})
        for cle, v in mm.items():
            note(f"papier_{nom}_{cle}", v)
    tableau("t8_papier_realiste", pd.DataFrame(lp).set_index("strategie"))
    # coefficients d'information sur la confirmation (exploratoire)
    icc = []
    for k, x in prep.items():
        if x["suivant"] is not None and x["date"] >= pd.Timestamp("2018-12-01"):
            icc.append({"mom": x["mom"].corr(x["suivant"], method="spearman"),
                        "dy": x["dy"].corr(x["suivant"], method="spearman")})
    icc = pd.DataFrame(icc)
    for c, nom in (("mom", "momentum"), ("dy", "dividende")):
        y = icc[c].dropna()
        hac = sm.OLS(y.to_numpy(), np.ones(len(y))).fit(cov_type="HAC", cov_kwds={"maxlags": 3})
        note(f"ic_confirmation_{nom}", y.mean())
        note(f"ic_confirmation_{nom}_t", hac.tvalues[0])
    # exécution : part des ordres exécutés
    tableau("t9_execution", pd.DataFrame({nom: {c: CHIFFRES.get(f"{per}_{nom}_{c}") for per in ("confirmation",)
                                                for c in ("achats_executes", "ventes_executees", "liquidites")}
                                          for nom in STRATEGIES}).T)

    # --- séries et figures ---
    series = pd.DataFrame({nom: sims[nom]["mois"]["net"] for nom in STRATEGIES})
    tableau("series_mensuelles", series)
    poids_ref = pd.DataFrame(sims["BL-E-M-B"]["res"].poids).T
    tableau("poids_reference", poids_ref.loc[:, (poids_ref > 0.001).any()])
    FIG.cumuls(series, DEBUT_CONFIRMATION, NOMS)
    FIG.cumuls_total(series, NOMS)
    FIG.rotation(perf, NOMS)
    FIG.ic_mensuels(ic)
    FIG.poids(poids_ref, D.panneaux()["poids"])
    FIG.ecarts(tt[tt["bloc"] == 6], NOMS)
    # --- paramètres figés (02_hypotheses.md) et chiffres de motivation, cités dans le texte ---
    import hashlib
    for cle, v in {"plafond": BL.PLAFOND, "bande": MO.BANDE, "frais": MO.FRAIS, "frais_bas": 0.005,
                   "frais_haut": 0.015, "capital_millions": MO.CAPITAL / 1e6, "participation": MO.PARTICIPATION,
                   "delta": BL.DELTA, "tau_inverse": 1 / BL.TAU, "semaines": BL.SEMAINES, "age": BL.AGE_MIN,
                   "recent": BL.RECENT, "fenetre_liq": BL.FENETRE_LIQ, "seuil_liq": BL.SEUIL_LIQ, "seuil_liq_haut": 0.5,
                   "ic_max": BL.IC_MAX, "ic_fixe": IC_FIXE, "rf": BL.RF_ANNUEL, "jours_execution": MO.JOURS_EXECUTION,
                   "limite": MO.LIMITE, "limite_reglementaire": 0.075, "bloc": 6, "bloc_court": 3, "bloc_long": 12,
                   "n_boot": 4999, "nettoyage": BL.NETTOYAGE, "mom_debut": BL.MOM_DEBUT, "mom_fin": BL.MOM_FIN,
                   "irvm": 0.12, "commission_brvm": 0.002, "commission_dcbr": 0.001, "seuil_test": 0.05}.items():
        note(f"param_{cle}", v)
    # évaluations exploratoires de l'application, connues avant l'étude (motivation seulement)
    for cle, v in {"reporting_bl": 0.17, "reporting_ew": 0.29, "reporting_rotation": 6.9,
                   "app_bl": 0.227, "app_ew_bh": 0.381}.items():
        note(f"motivation_{cle}", v)
    h = Path(__file__).resolve().parent / "02_hypotheses.md"
    note("empreinte_hypotheses", hashlib.sha256(h.read_bytes()).hexdigest() if h.exists() else "non disponible")
    note("n_chiffres", len(CHIFFRES) + 1)

    with open(SORTIE / "chiffres.json", "w", encoding="utf-8") as f:
        json.dump(CHIFFRES, f, ensure_ascii=False, indent=1, default=str)
    print(f"{len(CHIFFRES)} chiffres, {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
