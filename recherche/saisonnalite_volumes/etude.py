"""Saisonnalité des volumes échangés à la BRVM : calculs, tableaux, figures et chiffres de l'article.

    python recherche/saisonnalite_volumes/etude.py

Écrit dans recherche/saisonnalite_volumes/sortie/ : tableaux (CSV), figures (PNG 300 dpi) et chiffres.json, d'où
viennent tous les nombres cités dans l'article. Les données sont tirées de GitHub au commit figé de
recherche/sources.json (voir commun/depot.py) ; aucun code de l'application de collecte n'est utilisé.

Les hypothèses (H1 à H4, S1), les mesures (M1 : valeur du marché ; M2 : rotation par titre), le modèle, les
erreurs types (Newey-West et Driscoll-Kraay, 20 retards), la correction de Holm, la règle de décision et les
variantes de robustesse ont été figés avant tout calcul (02_hypotheses.md, empreinte dans JOURNAL.md).
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.multitest import multipletests

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import donnees as D  # noqa: E402
from commun import depot  # noqa: E402

warnings.simplefilter("ignore")
SORTIE = ICI / "sortie"
SORTIE.mkdir(exist_ok=True)
RETARDS = 20
JOURS = ["lun", "mar", "jeu", "ven"]                  # mercredi en référence
CAL = JOURS + ["saison", "ramadan", "findec", "fete"]
HYP = {"H1": JOURS, "H2": ["saison"], "H3": ["ramadan"], "H4": ["findec"]}
SENS = {"H1": None, "H2": 1, "H3": -1, "H4": -1}      # sens prévu (H1 : lundi le plus faible, lu à part)
CHIFFRES: dict = {}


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


def ecart(c: float) -> float:
    """Coefficient sur un logarithme -> écart en proportion."""
    return float(np.exp(c) - 1)


# ---------------------------------------------------------------------------
# Estimateurs
# ---------------------------------------------------------------------------

class Resultat:
    """Coefficients, matrice de variance robuste, nombre d'observations."""

    def __init__(self, b: pd.Series, V: pd.DataFrame, n: int, n_dates: int):
        self.b, self.V, self.n, self.n_dates = b, V, n, n_dates

    def se(self, k: str) -> float:
        return float(np.sqrt(self.V.loc[k, k]))

    def t(self, k: str) -> float:
        return float(self.b[k] / self.se(k))

    def p(self, k: str) -> float:
        return float(2 * stats.norm.sf(abs(self.t(k))))

    def wald(self, ks: list[str]) -> tuple[float, float]:
        b = self.b[ks].to_numpy()
        V = self.V.loc[ks, ks].to_numpy()
        w = float(b @ np.linalg.solve(V, b))
        return w, float(stats.chi2.sf(w, len(ks)))


def _nw(h: np.ndarray, lags: int) -> np.ndarray:
    """Matrice de Newey-West (Bartlett) d'une série de vecteurs de scores h (T x k)."""
    S = h.T @ h
    for l in range(1, lags + 1):
        w = 1 - l / (lags + 1)
        G = h[l:].T @ h[:-l]
        S += w * (G + G.T)
    return S


def marche_ols(y: pd.Series, X: pd.DataFrame, effets_annee: bool = True, lags: int = RETARDS) -> Resultat:
    """MCO de la série du marché, effets fixes d'année, erreurs de Newey-West."""
    d = pd.concat([y.rename("y"), X], axis=1).dropna()
    Z = d[X.columns].astype(float)
    if effets_annee:
        an = pd.get_dummies(d.index.year, prefix="a", dtype=float)
        an.index = d.index
        Z = pd.concat([Z, an], axis=1)
    else:
        Z = sm.add_constant(Z)
    r = sm.OLS(d["y"], Z).fit(cov_type="HAC", cov_kwds={"maxlags": lags, "kernel": "bartlett"})
    return Resultat(r.params, r.cov_params(), int(r.nobs), int(r.nobs))


def panel_dk(p: pd.DataFrame, y: str, xs: list[str], groupe: list[str], lags: int = RETARDS) -> Resultat:
    """Effets fixes (``groupe``), erreurs de Driscoll et Kraay : scores sommés par séance, puis Newey-West."""
    d = p[[y, "date", *groupe, *xs]].dropna()
    g = d.groupby(groupe, sort=False)
    Y = (d[y] - g[y].transform("mean")).to_numpy()
    X = np.column_stack([(d[x] - g[x].transform("mean")).to_numpy() for x in xs])
    XtX = X.T @ X
    b = np.linalg.solve(XtX, X.T @ Y)
    e = Y - X @ b
    sc = pd.DataFrame(X * e[:, None]).groupby(d["date"].to_numpy()).sum().sort_index().to_numpy()
    S = _nw(sc, lags)
    A = np.linalg.inv(XtX)
    V = A @ S @ A
    return Resultat(pd.Series(b, index=xs), pd.DataFrame(V, index=xs, columns=xs), len(d), sc.shape[0])


# ---------------------------------------------------------------------------
# Données d'estimation
# ---------------------------------------------------------------------------

def serie_marche(debut=D.DEBUT, fin=None, garder_fantomes: bool = False) -> pd.DataFrame:
    m = D.marche(garder_fantomes)
    m = m.loc[debut:fin] if fin is not None else m.loc[debut:]
    cal = D.calendrier(m.index)
    return pd.concat([m, cal], axis=1)


def donnees_panel(debut=D.DEBUT, fin=None, garder_fantomes: bool = False) -> pd.DataFrame:
    p = D.panel(garder_fantomes)
    p = p[(p["date"] >= debut) & ((p["date"] <= fin) if fin is not None else True)].copy()
    cal = D.calendrier(p["date"])
    for c in cal.columns:
        if c not in ("annee",):
            p[c] = cal[c].to_numpy()
    p["ln_titres"] = np.log(p["titres"])
    p["ln_valeur"] = np.log(p["valeur"])
    return p


def m1(s: pd.DataFrame, col: str = "valeur", xs: list[str] = CAL, **kw) -> Resultat:
    y = np.log(s[col].where(s[col] > 0))
    return marche_ols(y, s[xs], **kw)


def m2(p: pd.DataFrame, xs: list[str] = CAL, y: str = "ln_titres") -> Resultat:
    return panel_dk(p, y, xs, ["titre", "annee"])


# ---------------------------------------------------------------------------
# Tests et décisions
# ---------------------------------------------------------------------------

def test_hyp(r: Resultat, h: str) -> dict:
    ks = HYP[h]
    if h == "H1":
        w, pv = r.wald(ks)
        coefs = {k: float(r.b[k]) for k in ks}
        coefs["mer"] = 0.0
        plus_bas = min(coefs, key=coefs.get)
        return {"stat": w, "p": pv, "coef": float(r.b["lun"]), "t": r.t("lun"), "jour_plus_bas": plus_bas}
    k = ks[0]
    return {"stat": r.t(k), "p": r.p(k), "coef": float(r.b[k]), "t": r.t(k)}


def decision(h: str, t1: dict, t2: dict) -> str:
    rej = [t1["rejet"], t2["rejet"]]
    if h == "H1":
        if not any(rej):
            return "non concluante" if max(abs(ecart(t1["coef"])), abs(ecart(t2["coef"]))) >= 0.05 else "rejetée"
        base = "confirmée" if all(rej) else "partiellement confirmée"
        return base + (", lundi le plus faible" if t1["jour_plus_bas"] == "lun" else ", sens prévu (lundi) rejeté")
    sens = SENS[h]
    signes = [np.sign(t1["coef"]), np.sign(t2["coef"])]
    if any(r and s == -sens for r, s in zip(rej, signes)):
        return "rejetée, sens contraire"
    if all(rej):
        return "confirmée"
    if any(rej):
        return "partiellement confirmée" if signes[0] == signes[1] else "non concluante"
    if signes[0] != signes[1]:
        return "non concluante"
    if max(abs(ecart(t1["coef"])), abs(ecart(t2["coef"]))) < 0.05:
        return "rejetée"
    return "non concluante"


def holm(ps: list[float]) -> np.ndarray:
    return multipletests(ps, alpha=0.05, method="holm")[1]


# ---------------------------------------------------------------------------
# Étude
# ---------------------------------------------------------------------------

def descriptif() -> pd.DataFrame:
    m = D.marche()
    p = D.panel()
    cal = D.calendrier(m.index)
    lignes = []
    for a, g in m.groupby(m.index.year):
        pa = p[p["annee"] == a]
        lignes.append({
            "annee": a, "seances": len(g), "titres_cotes": int(g["titres_cotes"].iloc[-1]),
            "valeur_mds": g["valeur"].sum() / 1e9,
            "valeur_mediane_millions": g["valeur"].median() / 1e6,
            "part_premier_titre": pa.groupby("titre")["valeur"].sum().max() / pa["valeur"].sum(),
            "part_sonatel": pa.loc[pa["titre"] == "SNTS.sn", "valeur"].sum() / pa["valeur"].sum(),
            "part_echangee": g["part_echangee"].mean(), "blocs": int(pa["bloc"].sum()),
            "part_blocs": pa.loc[pa["bloc"], "valeur"].sum() / pa["valeur"].sum(),
            "seances_ramadan": int(cal.loc[g.index, "ramadan"].sum()),
        })
    return pd.DataFrame(lignes).set_index("annee")


def main() -> None:
    s = serie_marche()
    p = donnees_panel()
    cfg = depot.sources()["brvm"]
    note("commit_brvm", cfg["commit"][:7])
    note("depot_brvm", cfg["depot"])
    note("date_fin", D.seances()[-1].strftime("%d/%m/%Y"))
    note("date_debut_principal", s.index[0].strftime("%d/%m/%Y"))
    note("n_seances_total", len(D.seances()))
    note("retards", RETARDS)
    note("seuil_bloc", D.SEUIL_BLOC)
    note("fenetre_fete", D.FENETRE_FETE)
    note("fenetre_detach", 5)
    note("seuil_liquide", 0.8)
    note("fenetre_mm", 251)
    note("n_tests", 8)
    note("n_hypotheses", 4)
    note("n_mois_libres", 11)
    note("n_seances_publiees", len(D.M.seances()))
    fant = D.seances_fantomes()
    note("n_fantomes", len(fant))
    note("n_fantomes_principal", int((fant >= D.DEBUT).sum()))
    note("fantome_premier", fant.min().strftime("%d/%m/%Y"))
    note("n_fantomes_lundi", int((fant.dayofweek == 0).sum()))
    note("n_fantomes_findec", int(((fant.month == 12) & (fant.day >= 16)).sum()))
    pd.DataFrame({"date": fant, "jour": fant.day_name()}).to_csv(SORTIE / "t0_seances_fantomes.csv", sep=";",
                                                               index=False, encoding="utf-8-sig")
    note("n_seances_principal", len(s))
    note("n_seances_fixing", int((D.seances() <= D.FIN_FIXING).sum()))
    note("n_titres", len(D.M.tickers()))
    note("n_titres_2014", int(D.marche().loc["2014", "titres_cotes"].iloc[-1]))
    note("n_obs_panel", len(p))
    note("n_titre_annees", int(p.groupby(["titre", "annee"]).ngroups))
    note("n_seances_nulles", int((s["valeur"] <= 0).sum()))
    note("n_seances_ramadan", int(s["ramadan"].sum()))
    note("n_seances_saison", int(s["saison"].sum()))
    note("n_seances_findec", int(s["findec"].sum()))
    note("n_seances_fete", int(s["fete"].sum()))
    note("ramadan_saison_communes", int((s["ramadan"] * s["saison"]).sum()))
    note("acf1_ln_valeur", float(np.log(s["valeur"].where(s["valeur"] > 0)).autocorr(1)))
    det = D.detachements()
    note("n_detachements", len(det))
    note("part_detachements_mai_sept", float(det["detachement"].dt.month.between(5, 9).mean()))

    # -- Descriptif annuel ---------------------------------------------------
    t1 = tableau("t1_descriptif_annuel", descriptif())
    for a in (2008, 2013, 2014, 2019, 2024, 2025, 2026):
        note(f"valeur_mds_{a}", t1.loc[a, "valeur_mds"])
        note(f"part_premier_{a}", t1.loc[a, "part_premier_titre"])
        note(f"part_echangee_{a}", t1.loc[a, "part_echangee"])
    note("part_sonatel_2013", t1.loc[2013, "part_sonatel"])
    note("part_premier_min_2022", t1.loc[2022:, "part_premier_titre"].min())
    note("part_premier_max_2022", t1.loc[2022:, "part_premier_titre"].max())
    note("n_blocs_principal", int(p["bloc"].sum()))
    note("part_blocs_principal", float(p.loc[p["bloc"], "valeur"].sum() / p["valeur"].sum()))
    jour_max = D.marche()["valeur"].idxmax()
    note("seance_max_date", jour_max.strftime("%d/%m/%Y"))
    note("seance_max_mds", D.marche()["valeur"].max() / 1e9)

    # -- Modèle commun : H1 à H4 et S1 --------------------------------------
    r1, r2 = m1(s), m2(p)
    coef = []
    for k in CAL:
        for nom, r in (("M1", r1), ("M2", r2)):
            coef.append({"variable": k, "mesure": nom, "coef": r.b[k], "se": r.se(k), "t": r.t(k), "p": r.p(k),
                         "ecart": ecart(r.b[k]), "ic_bas": ecart(r.b[k] - 1.96 * r.se(k)),
                         "ic_haut": ecart(r.b[k] + 1.96 * r.se(k))})
            note(f"{nom}_{k}_coef", r.b[k])
            note(f"{nom}_{k}_ecart", ecart(r.b[k]))
            note(f"{nom}_{k}_t", r.t(k))
            note(f"{nom}_{k}_p", r.p(k))
    tableau("t2_modele_commun", pd.DataFrame(coef).set_index(["variable", "mesure"]))
    note("M1_n", r1.n)
    note("M2_n", r2.n)
    note("M2_n_dates", r2.n_dates)

    tests = []
    for h in HYP:
        for nom, r in (("M1", r1), ("M2", r2)):
            tests.append({"hypothese": h, "mesure": nom, **test_hyp(r, h)})
    tt = pd.DataFrame(tests)
    tt["p_holm"] = holm(tt["p"].tolist())
    tt["rejet"] = tt["p_holm"] < 0.05
    dec = {}
    for h in HYP:
        a = tt[(tt["hypothese"] == h) & (tt["mesure"] == "M1")].iloc[0].to_dict()
        b = tt[(tt["hypothese"] == h) & (tt["mesure"] == "M2")].iloc[0].to_dict()
        dec[h] = decision(h, a, b)
        note(f"{h}_decision", dec[h])
    tt["decision"] = tt["hypothese"].map(dec)
    for x in tt.itertuples():
        note(f"{x.hypothese}_{x.mesure}_stat", x.stat)
        note(f"{x.hypothese}_{x.mesure}_p", x.p)
        note(f"{x.hypothese}_{x.mesure}_p_holm", x.p_holm)
        note(f"{x.hypothese}_{x.mesure}_rejet", x.rejet)
    for nom in ("M1", "M2"):
        jb = tt[(tt["hypothese"] == "H1") & (tt["mesure"] == nom)].iloc[0]["jour_plus_bas"]
        note(f"H1_{nom}_jour_plus_bas", {"lun": "lundi", "mar": "mardi", "mer": "mercredi", "jeu": "jeudi",
                                         "ven": "vendredi"}[jb])
    # S1 : fêtes, famille à part
    s1 = [{"hypothese": "S1", "mesure": n, "stat": r.t("fete"), "p": r.p("fete"), "coef": r.b["fete"],
           "t": r.t("fete")} for n, r in (("M1", r1), ("M2", r2))]
    s1 = pd.DataFrame(s1)
    s1["p_holm"] = holm(s1["p"].tolist())
    s1["rejet"] = s1["p_holm"] < 0.05
    for x in s1.itertuples():
        note(f"S1_{x.mesure}_p_holm", x.p_holm)
        note(f"S1_{x.mesure}_rejet", x.rejet)
    tableau("t3_tests", pd.concat([tt, s1], ignore_index=True).set_index(["hypothese", "mesure"]))

    # -- Robustesse ----------------------------------------------------------
    rob = []

    def ajouter(variante: str, mesure: str, r: Resultat, hyps=("H1", "H2", "H3", "H4")) -> None:
        for h in hyps:
            if not set(HYP[h]).issubset(r.b.index):
                continue
            x = test_hyp(r, h)
            rob.append({"variante": variante, "mesure": mesure, "hypothese": h, "coef": x["coef"], "t": x["t"],
                        "p": x["p"], "ecart": ecart(x["coef"]), "stat": x["stat"],
                        "jour_plus_bas": x.get("jour_plus_bas", "")})

    ajouter("Modèle commun", "M1", r1)
    ajouter("Modèle commun", "M2", r2)
    # 0. protocole pris à la lettre : séances fantômes gardées (écart au protocole, voir l'article)
    r1f, r2f = m1(serie_marche(garder_fantomes=True)), m2(donnees_panel(garder_fantomes=True))
    ajouter("Séances fantômes gardées", "M1", r1f)
    ajouter("Séances fantômes gardées", "M2", r2f)
    tl = []
    for h in HYP:
        for nom, r in (("M1", r1f), ("M2", r2f)):
            tl.append({"hypothese": h, "mesure": nom, **test_hyp(r, h)})
    tl = pd.DataFrame(tl)
    tl["p_holm"] = holm(tl["p"].tolist())
    tl["rejet"] = tl["p_holm"] < 0.05
    for h in HYP:
        a = tl[(tl["hypothese"] == h) & (tl["mesure"] == "M1")].iloc[0].to_dict()
        b = tl[(tl["hypothese"] == h) & (tl["mesure"] == "M2")].iloc[0].to_dict()
        note(f"lettre_{h}_decision", decision(h, a, b))
        note(f"lettre_{h}_M1_ecart", ecart(a["coef"]))
        note(f"lettre_{h}_M2_ecart", ecart(b["coef"]))
        note(f"lettre_{h}_M1_p_holm", a["p_holm"])
        note(f"lettre_{h}_M2_p_holm", b["p_holm"])
    # 1. tendance par moyenne mobile centrée de 251 séances
    y = np.log(s["valeur"].where(s["valeur"] > 0))
    tendance = y.rolling(251, center=True, min_periods=251).mean()
    ajouter("Tendance : moyenne mobile centrée", "M1", marche_ols(y - tendance, s[CAL], effets_annee=False))
    # 2. sous-périodes
    for a, b, nom in ((D.DEBUT, "2019-12-31", "2014-2019"), ("2020-01-01", None, "2020-2026")):
        ss = s.loc[a:b] if b else s.loc[a:]
        pp = p[(p["date"] >= pd.Timestamp(a)) & ((p["date"] <= pd.Timestamp(b)) if b else True)]
        ajouter(f"Sous-période {nom}", "M1", m1(ss))
        ajouter(f"Sous-période {nom}", "M2", m2(pp))
    # 3. hors blocs
    ajouter("Hors blocs", "M1", m1(s, "valeur_hors_blocs"))
    ajouter("Hors blocs", "M2", m2(p[~p["bloc"]]))
    # 4. hors Sonatel
    ajouter("Hors Sonatel", "M1", m1(s, "valeur_hors_sonatel"))
    # 5. régression médiane
    d = pd.concat([y.rename("y"), s[CAL]], axis=1).dropna()
    an = pd.get_dummies(d.index.year, prefix="a", dtype=float)
    an.index = d.index
    q = sm.QuantReg(d["y"], pd.concat([d[CAL].astype(float), an], axis=1)).fit(q=0.5)
    rq = Resultat(q.params, q.cov_params(), int(q.nobs), int(q.nobs))
    ajouter("Régression médiane (erreurs indicatives)", "M1", rq)
    # 6. mesures complémentaires
    rp = marche_ols(s["part_echangee"], s[CAL])
    ajouter("Part des titres échangés (points)", "M3", rp)
    s20 = s.loc["2020-01-03":]
    rot = np.log(s20["valeur"].where(s20["valeur"] > 0) / s20["capitalisation_veille"])
    ajouter("Rotation du marché 2020-2026", "M4", marche_ols(rot, s20[CAL]))
    # 7. H3 à mois de l'année donné
    mois = pd.get_dummies(s["mois"], prefix="m", dtype=float).drop(columns="m_1")
    mois.index = s.index
    sm_ = pd.concat([s[JOURS + ["ramadan", "fete"]], mois], axis=1)
    r_m1_mois = marche_ols(y, sm_)
    ajouter("Indicatrices de mois", "M1", r_m1_mois, ("H1", "H3"))
    pm = p.copy()
    for c in mois.columns:
        pm[c] = (pm["mois"] == int(c[2:])).astype(float)
    r_m2_mois = m2(pm, JOURS + ["ramadan", "fete"] + list(mois.columns))
    ajouter("Indicatrices de mois", "M2", r_m2_mois, ("H1", "H3"))
    # 8. dividendes par titre autour de son propre détachement (2016-2026)
    p16 = p[p["date"] >= "2016-01-01"].copy()
    p16["detach"] = D.fenetre_detachement(p16).to_numpy()
    r_det = m2(p16, CAL + ["detach"])
    rob.append({"variante": "Panel 2016-2026 : 5 séances autour du détachement du titre", "mesure": "M2",
                "hypothese": "H2", "coef": r_det.b["detach"], "t": r_det.t("detach"), "p": r_det.p("detach"),
                "ecart": ecart(r_det.b["detach"]), "stat": r_det.t("detach"), "jour_plus_bas": ""})
    note("detach_ecart", ecart(r_det.b["detach"]))
    note("detach_t", r_det.t("detach"))
    note("detach_saison_ecart", ecart(r_det.b["saison"]))
    note("detach_saison_t", r_det.t("saison"))
    note("detach_n_obs", int(p16["detach"].sum()))
    # 9. titres liquides
    nb = p.groupby(["titre", "annee"]).size()
    seances_an = pd.Series(D.seances().year).value_counts()
    debut = D.premieres_cotations()
    possibles = pd.Series({(t, a): int(((D.seances().year == a) & (D.seances() >= debut[t])).sum())
                           for t, a in nb.index})
    liquides = (nb / possibles) >= 0.8
    pl = p.set_index(["titre", "annee"]).loc[liquides[liquides].index].reset_index()
    ajouter("Titres liquides (80 % des séances)", "M2", m2(pl))
    note("n_titre_annees_liquides", int(liquides.sum()))
    rb = pd.DataFrame(rob)
    tableau("t4_robustesse", rb.set_index(["variante", "mesure", "hypothese"]))
    for h in ("H2", "H3", "H4"):
        g = rb[(rb["hypothese"] == h) & (rb["variante"] != "Modèle commun")
               & ~rb["mesure"].isin(["M3"])]
        note(f"rob_{h}_n", len(g))
        note(f"rob_{h}_meme_signe", int((np.sign(g["coef"]) == np.sign(
            rb[(rb["hypothese"] == h) & (rb["variante"] == "Modèle commun") & (rb["mesure"] == "M1")]["coef"].iloc[0])).sum()))
        note(f"rob_{h}_signif", int((g["p"] < 0.05).sum()))
    g = rb[(rb["hypothese"] == "H1") & (rb["variante"] != "Modèle commun")]
    note("rob_H1_n", len(g))
    note("rob_H1_signif", int((g["p"] < 0.05).sum()))
    note("rob_H1_lundi_plus_bas", int((g["jour_plus_bas"] == "lun").sum()))
    for nom, (var, mes) in {"lettre_M1": ("Séances fantômes gardées", "M1"),
                            "lettre_M2": ("Séances fantômes gardées", "M2"), "tendance": ("Tendance : moyenne mobile centrée", "M1"),
                            "hors_blocs_M1": ("Hors blocs", "M1"), "hors_blocs_M2": ("Hors blocs", "M2"), "hors_sonatel": ("Hors Sonatel", "M1"),
                            "mediane": ("Régression médiane (erreurs indicatives)", "M1"),
                            "part": ("Part des titres échangés (points)", "M3"),
                            "rotation": ("Rotation du marché 2020-2026", "M4"),
                            "mois_M1": ("Indicatrices de mois", "M1"), "mois_M2": ("Indicatrices de mois", "M2"),
                            "p1419_M1": ("Sous-période 2014-2019", "M1"), "p2026_M1": ("Sous-période 2020-2026", "M1"),
                            "p1419_M2": ("Sous-période 2014-2019", "M2"), "p2026_M2": ("Sous-période 2020-2026", "M2"),
                            "liquides": ("Titres liquides (80 % des séances)", "M2")}.items():
        for h in ("H1", "H2", "H3", "H4"):
            x = rb[(rb["variante"] == var) & (rb["mesure"] == mes) & (rb["hypothese"] == h)]
            if len(x):
                note(f"rob_{nom}_{h}_ecart", x["ecart"].iloc[0])
                note(f"rob_{nom}_{h}_coef", x["coef"].iloc[0])
                note(f"rob_{nom}_{h}_t", x["t"].iloc[0])
                note(f"rob_{nom}_{h}_p", x["p"].iloc[0])
    # jours dans les variantes complémentaires
    for nom, r in (("part", rp),):
        for k in JOURS:
            note(f"rob_{nom}_{k}_coef", r.b[k])
            note(f"rob_{nom}_{k}_t", r.t(k))

    # -- Descriptif : effet de chaque mois ------------------------------------
    rm1 = marche_ols(y, pd.concat([s[JOURS], mois], axis=1))
    rm2 = m2(pm, JOURS + list(mois.columns))
    lignes = []
    for c in mois.columns:
        for nom, r in (("M1", rm1), ("M2", rm2)):
            lignes.append({"mois": int(c[2:]), "mesure": nom, "coef": r.b[c], "t": r.t(c), "ecart": ecart(r.b[c]),
                           "ic_bas": ecart(r.b[c] - 1.96 * r.se(c)), "ic_haut": ecart(r.b[c] + 1.96 * r.se(c))})
    tm = pd.DataFrame(lignes)
    tableau("t5_mois", tm.set_index(["mois", "mesure"]))
    for nom, r in (("M1", rm1), ("M2", rm2)):
        w, pv = r.wald(list(mois.columns))
        note(f"mois_{nom}_wald", w)
        note(f"mois_{nom}_p", pv)
        x = tm[tm["mesure"] == nom]
        note(f"mois_{nom}_max", int(x.loc[x["coef"].idxmax(), "mois"]))
        note(f"mois_{nom}_min", int(x.loc[x["coef"].idxmin(), "mois"]))
        note(f"mois_{nom}_ecart_max", x["ecart"].max())
        note(f"mois_{nom}_ecart_min", x["ecart"].min())
        note(f"mois_{nom}_n_positifs", int((x["coef"] > 0).sum()))
        note(f"mois_{nom}_n_signif", int((np.abs(x["t"]) > 1.96).sum()))
    # écarts annuels au niveau de l'année (pour la figure) : moyenne mensuelle de ln V moins moyenne de l'année
    lv = y.groupby([y.index.year, y.index.month]).mean()
    lv = lv - lv.groupby(level=0).transform("mean")
    tableau("t5b_mois_par_annee", lv.unstack())

    # -- Annexe : période du fixing --------------------------------------------
    sf = serie_marche(pd.Timestamp("2008-01-02"), D.FIN_FIXING)
    pf = donnees_panel(pd.Timestamp("2008-01-02"), D.FIN_FIXING)
    rf1, rf2 = m1(sf), m2(pf)
    lignes = []
    for h in HYP:
        for nom, r in (("M1", rf1), ("M2", rf2)):
            x = test_hyp(r, h)
            lignes.append({"hypothese": h, "mesure": nom, **x, "ecart": ecart(x["coef"])})
            note(f"fix_{h}_{nom}_ecart", ecart(x["coef"]))
            note(f"fix_{h}_{nom}_p", x["p"])
            note(f"fix_{h}_{nom}_t", x["t"])
    tableau("t6_fixing", pd.DataFrame(lignes).set_index(["hypothese", "mesure"]))
    note("fix_n_seances", rf1.n)
    note("fix_n_obs_panel", rf2.n)

    # -- Exploratoire (ajouté après le gel des hypothèses) : découpage de la fin d'année -----
    fen = pd.DataFrame(index=s.index)
    d_ = s.index
    fen["dec_01_15"] = ((d_.month == 12) & (d_.day <= 15)).astype(float)
    fen["dec_16_23"] = ((d_.month == 12) & (d_.day >= 16) & (d_.day <= 23)).astype(float)
    fen["dec_24_31"] = ((d_.month == 12) & (d_.day >= 24)).astype(float)
    fen["jan_01_15"] = ((d_.month == 1) & (d_.day <= 15)).astype(float)
    xs = JOURS + ["saison", "ramadan", "fete"] + list(fen.columns)
    se_ = pd.concat([s, fen], axis=1)
    re1 = m1(se_, xs=xs)
    pe = p.copy()
    for c in fen.columns:
        pe[c] = fen[c].reindex(pe["date"]).to_numpy()
    re2 = m2(pe, xs)
    lignes = []
    for c in fen.columns:
        for nom, r in (("M1", re1), ("M2", re2)):
            lignes.append({"fenetre": c, "mesure": nom, "ecart": ecart(r.b[c]), "t": r.t(c), "p": r.p(c)})
            note(f"expl_{c}_{nom}_ecart", ecart(r.b[c]))
            note(f"expl_{c}_{nom}_t", r.t(c))
    tableau("t9_exploratoire_fin_annee", pd.DataFrame(lignes).set_index(["fenetre", "mesure"]))
    # nombre de titres échangés et années où la fin de décembre dépasse le reste de l'année
    ann = []
    for a in range(2014, 2026):
        g = y[y.index.year == a]
        c_ = s.loc[g.index, "findec"]
        ann.append({"annee": a, "ecart_median": float(np.exp(g[c_ == 1].median() - g[c_ == 0].median()) - 1)})
    ann = pd.DataFrame(ann).set_index("annee")
    tableau("t9b_fin_annee_par_annee", ann)
    note("expl_findec_annees_hausse", int((ann["ecart_median"] > 0).sum()))
    note("expl_findec_annees", len(ann))
    # concentration de la fin de décembre : part des 16-31 décembre dans la valeur annuelle, médiane des années
    part = [s.loc[str(a)].loc[s.loc[str(a), "findec"] == 1, "valeur"].sum() / s.loc[str(a), "valeur"].sum()
            for a in range(2014, 2026)]
    note("expl_findec_part_valeur_mediane", float(np.median(part)))
    note("expl_findec_part_seances", float(s.loc["2014":"2025", "findec"].mean()))

    # -- Exploratoire : jours de la semaine par sous-période ---------------------
    lignes = []
    for nom, (a, b) in {"2014-2019": (D.DEBUT, "2019-12-31"), "2020-2026": ("2020-01-01", None)}.items():
        ss = s.loc[a:b] if b else s.loc[a:]
        r = m1(ss)
        for k in JOURS:
            lignes.append({"periode": nom, "jour": k, "ecart": ecart(r.b[k]), "t": r.t(k)})
    tableau("t7_jours_sous_periodes", pd.DataFrame(lignes).set_index(["periode", "jour"]))

    # -- Figures ---------------------------------------------------------------
    import figures as F
    F.marche(D.marche(), t1)
    F.calendrier_identification(D.CALENDRIER_HIJRI)
    F.coefficients(pd.read_csv(SORTIE / "t2_modele_commun.csv", sep=";", decimal=",", index_col=[0, 1]))
    F.mois(tm)
    F.carte_mois(lv.unstack())
    F.robustesse(rb)
    F.profil_detachement(p16, s)
    pr = pd.read_csv(SORTIE / "t8_profil_detachement.csv", sep=";", decimal=",", index_col=0)
    note("profil_veille_ecart", ecart(pr.loc[-1, "mean"]))
    note("profil_jour0_ecart", ecart(pr.loc[0, "mean"]))
    note("profil_avant_5_ecart", ecart(pr.loc[-5:-1, "mean"].mean()))
    note("profil_apres_5_ecart", ecart(pr.loc[1:5, "mean"].mean()))
    note("profil_n_detachements", int(pr.loc[0, "count"]))

    (SORTIE / "chiffres.json").write_text(json.dumps(CHIFFRES, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(CHIFFRES)} chiffres ; décisions : {dec}")


if __name__ == "__main__":
    main()
