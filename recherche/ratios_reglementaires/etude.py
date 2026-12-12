"""Étude des ratios réglementaires d'un fonds : calculs, tableaux, figures et chiffres de l'article.

    python recherche/ratios_reglementaires/etude.py

Écrit dans recherche/ratios_reglementaires/sortie/ : tableaux (CSV), figures (PNG 300 dpi) et chiffres.json,
d'où viennent tous les nombres cités dans l'article. Hypothèses, tests et paramètres : 02_hypotheses.md
(figé avant tout calcul ; empreinte dans JOURNAL.md). Les seuils des ratios sont relevés dans des
prospectus de FCP visés par l'AMF-UMOA, à vérifier sur le texte de l'Instruction n° 66/CREPMF/2021.
"""
from __future__ import annotations

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import donnees as D  # noqa: E402
import simulation as S  # noqa: E402
from commun import depot  # noqa: E402

warnings.simplefilter("ignore")
SORTIE = Path(__file__).resolve().parent / "sortie"
SORTIE.mkdir(exist_ok=True)
CHIFFRES: dict = {}

GRAINE = 20261212
N_TRAJ = 2000                 # trajectoires par date (volet empirique)
N_TRAJ_FCP = 100_000          # trajectoires du FCP diversifié
H = 63                        # horizon compté (séances)
H_COURT = 20
T_TOTAL = 126                 # prolongement pour mesurer la régularisation
TAILLE = 10e9                 # actif net de base, FCFA
PARTICIPATION = 0.20
N_BOOT = 5000
BLOC = 4                      # longueur moyenne des blocs (dates)
SEUIL_DELAI = 5               # H5 : une semaine de bourse
MIN_TRAJ_DELAI = 20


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
# Outils statistiques
# ---------------------------------------------------------------------------

def bootstrap_stationnaire(n: int, b: int, bloc: float, rng: np.random.Generator) -> np.ndarray:
    """Indices de ``b`` rééchantillons de longueur ``n`` (Politis et Romano, 1994), blocs circulaires de
    longueur géométrique de moyenne ``bloc``."""
    p = 1.0 / bloc
    out = np.empty((b, n), dtype=int)
    debut = rng.integers(0, n, size=(b, n))
    nouveau = rng.random((b, n)) < p
    out[:, 0] = debut[:, 0]
    for j in range(1, n):
        out[:, j] = np.where(nouveau[:, j], debut[:, j], (out[:, j - 1] + 1) % n)
    return out


def holm(p: dict[str, float]) -> dict[str, float]:
    """p-valeurs ajustées de Holm (1979)."""
    cles = sorted(p, key=lambda k: p[k])
    m = len(cles)
    out, courant = {}, 0.0
    for i, k in enumerate(cles):
        courant = max(courant, min(1.0, (m - i) * p[k]))
        out[k] = courant
    return out


def brier(prob: np.ndarray, issue: np.ndarray) -> float:
    return float(np.mean((prob - issue) ** 2))


# ---------------------------------------------------------------------------
# Construction des fonds
# ---------------------------------------------------------------------------

def fonds_actions(pf: D.Portefeuille, taille: float = TAILLE, marge: float = D.MARGE) -> S.Fonds:
    cibles = pf.cibles if marge == D.MARGE else D.plafonner(
        np.maximum(pf.poids_indice, 1e-6), pf.limites - marge, 1 - D.LIQUIDITES)
    n = len(cibles)
    return S.Fonds(valeurs=cibles * taille, liquidites=D.LIQUIDITES * taille, cibles=cibles,
                   cible_liquidites=D.LIQUIDITES, limites=pf.limites, marges=cibles,
                   dans_cumul=np.ones(n, dtype=bool), groupes=np.zeros(n, dtype=int),
                   part_max=np.full(n, np.inf), delai=np.zeros(n, dtype=int), seuils=D.SEUILS)


def proba_ligne(res: S.Resultat, h: int) -> np.ndarray:
    pl = res.premier_ligne
    return ((pl >= 0) & (pl < h)).mean(0)


def proba_tout(res: S.Resultat, h: int = H) -> float:
    p = res.premier()
    return float(((p >= 0) & (p < h)).mean())


# ---------------------------------------------------------------------------
# Volet empirique
# ---------------------------------------------------------------------------

VARIANTES_ACTIVES = {
    # nom : (marge, taille, participation, flux, prix ?)
    "PF": (0.02, TAILLE, PARTICIPATION, S.Flux(), True),
    "P": (0.02, TAILLE, PARTICIPATION, None, True),
    "F": (0.02, TAILLE, PARTICIPATION, S.Flux(), False),
    "PF_s3": (0.02, TAILLE, PARTICIPATION, S.Flux(ecart_mensuel=0.03), True),
    "F_s3": (0.02, TAILLE, PARTICIPATION, S.Flux(ecart_mensuel=0.03), False),
    "PF_s9": (0.02, TAILLE, PARTICIPATION, S.Flux(ecart_mensuel=0.09), True),
    "F_s9": (0.02, TAILLE, PARTICIPATION, S.Flux(ecart_mensuel=0.09), False),
    "PF_b0": (0.02, TAILLE, PARTICIPATION, S.Flux(beta_moins=0.0, beta_plus=0.0), True),
    "PF_m1": (0.01, TAILLE, PARTICIPATION, S.Flux(), True),
    "P_m1": (0.01, TAILLE, PARTICIPATION, None, True),
    "PF_m3": (0.03, TAILLE, PARTICIPATION, S.Flux(), True),
    "P_m3": (0.03, TAILLE, PARTICIPATION, None, True),
    "PF_m4": (0.04, TAILLE, PARTICIPATION, S.Flux(), True),
    "PF_m5": (0.05, TAILLE, PARTICIPATION, S.Flux(), True),
    "PF_a2": (0.02, 2e9, PARTICIPATION, S.Flux(), True),
    "P_a2": (0.02, 2e9, PARTICIPATION, None, True),
    "PF_a30": (0.02, 30e9, PARTICIPATION, S.Flux(), True),
    "P_a30": (0.02, 30e9, PARTICIPATION, None, True),
    "PF_q10": (0.02, TAILLE, 0.10, S.Flux(), True),
    # exploratoires : chocs de rachat, paiement au prorata, plafonnement des rachats
    "PF_c10": (0.02, TAILLE, PARTICIPATION, S.Flux(choc_initial=0.10), True),
    "PF_c20": (0.02, TAILLE, PARTICIPATION, S.Flux(choc_initial=0.20), True),
    "PF_c20_g10": (0.02, TAILLE, PARTICIPATION, S.Flux(choc_initial=0.20, plafond=0.10), True),
    "PF_c20_g5": (0.02, TAILLE, PARTICIPATION, S.Flux(choc_initial=0.20, plafond=0.05), True),
    "PF_prorata": (0.02, TAILLE, PARTICIPATION, S.Flux(), True),
    "PF_c20_prorata": (0.02, TAILLE, PARTICIPATION, S.Flux(choc_initial=0.20), True),
}


def une_date(k: int, d: pd.Timestamp) -> dict:
    pf = D.portefeuille(d)
    n = len(pf.titres)
    r_fen, v_fen = D.fenetre(pf.pos, pf.titres)
    rng = np.random.default_rng(GRAINE + k)
    r_sim, v_sim, _ = S.simuler_fhs(r_fen, v_fen, N_TRAJ, T_TOTAL, rng)
    r_g = S.simuler_gauss(r_fen, N_TRAJ, H, np.random.default_rng(GRAINE + 1000 + k))
    out = {"date": d, "pos": pf.pos, "titres": pf.titres, "cibles": pf.cibles, "limites": pf.limites,
           "plafonnees": pf.plafonnees, "poids_indice": pf.poids_indice}
    # --- passif : prévision et réalisation (H1, H2) ---
    complet = pf.pos + H < len(D.panneaux()[0].index)
    r_real, _ = D.avenir(pf.pos, pf.titres, H)
    out["complet"] = complet and len(r_real) == H
    for marge in (0.01, 0.02, 0.03):
        f = fonds_actions(pf, marge=marge)
        res = S.simuler_fonds(f, r_sim[:, :H], None, None, rng, H, passif=True)
        out[f"fhs_{marge}"] = proba_ligne(res, H)
        out[f"fhs20_{marge}"] = proba_ligne(res, H_COURT)
        out[f"cap_{marge}"] = f.cibles >= f.limites - marge - 1e-9
        if out["complet"]:
            rr = S.simuler_fonds(f, r_real[None], None, None, rng, H, passif=True)
            out[f"real_{marge}"] = proba_ligne(rr, H)
            out[f"real20_{marge}"] = proba_ligne(rr, H_COURT)
            out[f"real_pmax_{marge}"] = rr.poids_max[0]
        if marge == 0.02:
            rg = S.simuler_fonds(f, r_g, None, None, rng, H, passif=True)
            out["gauss"] = proba_ligne(rg, H)
            out["gauss20"] = proba_ligne(rg, H_COURT)
    # --- actif : prix et flux (H3 à H5, exploratoires) ---
    zero = np.zeros_like(r_sim)
    for nom, (marge, taille, part, flux, prix) in VARIANTES_ACTIVES.items():
        f = fonds_actions(pf, taille=taille, marge=marge)
        rng_f = np.random.default_rng(GRAINE + 5000 + k)          # mêmes chocs de flux pour toutes les variantes
        res = S.simuler_fonds(f, r_sim if prix else zero, part * v_sim, flux, rng_f, H,
                              paiement="prorata" if "prorata" in nom else "waterfall")
        p = res.premier()
        out[f"{nom}_tout"] = float(((p >= 0) & (p < H)).mean())
        out[f"{nom}_cdf"] = np.array([((p >= 0) & (p < s)).mean() for s in range(1, H + 1)])
        out[f"{nom}_r1"] = float(((res.premier_ligne >= 0).any(1)).mean())
        out[f"{nom}_r2"] = float((res.premier_cumul >= 0).mean())
        out[f"{nom}_r3"] = float((res.premier_depot >= 0).mean())
        out[f"{nom}_r4"] = float((res.premier_emprunt >= 0).mean())
        out[f"{nom}_ligne"] = proba_ligne(res, H)
        dl = res.delai_regul[(res.delai_regul >= 0)]
        out[f"{nom}_delais"] = dl
        out[f"{nom}_censure"] = float((~res.regul_atteinte[res.delai_regul >= 0]).mean()) if len(dl) else np.nan
        if nom == "PF":
            out["PF_flux_cum"] = res.flux_cumule
    return out


# ---------------------------------------------------------------------------
# Volet théorique : FCP diversifié
# ---------------------------------------------------------------------------

def fcp_diversifie(pf: D.Portefeuille, liquidites: float = 0.10) -> tuple[S.Fonds, dict]:
    """Actions 30 %, obligations 45 % (État A 25 %, État B 10 %, privés 5 % et 5 %), parts de FCP 15 %
    (8 % et 7 %), liquidités 10 % (5 % en variante : l'écart va aux obligations de l'État A)."""
    act = pf.cibles / pf.cibles.sum() * 0.30
    obl = np.array([0.25 + (0.10 - liquidites), 0.10, 0.05, 0.05])
    opc = np.array([0.08, 0.07])
    cibles = np.concatenate([act, obl, opc])
    n_a = len(act)
    limites = np.concatenate([pf.limites, [D.SEUILS["etat"]] * 2, [D.SEUILS["emetteur"]] * 2, [D.SEUILS["opc"]] * 2])
    dans_cumul = np.concatenate([np.ones(n_a, bool), [False, False, True, True], [False, False]])
    groupes = np.concatenate([np.zeros(n_a, int), np.ones(4, int), np.full(2, 2)])
    part_max = np.concatenate([np.full(n_a, np.inf), np.full(4, 0.02), np.full(2, np.inf)])
    delai = np.concatenate([np.zeros(n_a, int), np.zeros(4, int), np.full(2, 3)])
    f = S.Fonds(valeurs=cibles * TAILLE, liquidites=liquidites * TAILLE, cibles=cibles, cible_liquidites=liquidites,
                limites=limites, marges=cibles, dans_cumul=dans_cumul, groupes=groupes, part_max=part_max,
                delai=delai, seuils=D.SEUILS)
    return f, {"n_actions": n_a, "poids_actions": act, "poids_obl": obl}


def rendements_fcp(r_act: np.ndarray, poids_act: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, dict]:
    """Rendements des 26 lignes du FCP diversifié (hypothèses de travail de 02_hypotheses.md)."""
    P, T, _ = r_act.shape
    commun = rng.standard_normal((P, T, 1))
    propre = rng.standard_normal((P, T, 4))
    dy = 0.0003 * (np.sqrt(0.8) * commun + np.sqrt(0.2) * propre)
    duration = np.array([4.0, 4.0, 3.0, 3.0])
    r_obl = 0.065 / 252 - duration * dy
    r_poche = (r_act * (poids_act / poids_act.sum())).sum(2)
    w_obl = np.array([0.25, 0.10, 0.05, 0.05])
    r_ind_obl = (r_obl * (w_obl / w_obl.sum())).sum(2)
    r_x = 0.5 * r_poche + 0.5 * r_ind_obl
    r_y = np.full((P, T), 0.05 / 252)
    r = np.concatenate([r_act, r_obl, r_x[..., None], r_y[..., None]], axis=2)
    facteurs = {"actions": np.prod(1 + r_poche, axis=1) - 1, "obligations": np.prod(1 + r_ind_obl, axis=1) - 1,
                "fcp": np.prod(1 + r_x, axis=1) - 1}
    return r, facteurs


def volet_theorique(derniere: pd.Timestamp) -> dict:
    pf = D.portefeuille(derniere)
    r_fen, v_fen = D.fenetre(pf.pos, pf.titres)
    out = {}
    variantes = {"base": dict(liq=0.10, flux=S.Flux(), illiquide=False),
                 "illiquide": dict(liq=0.10, flux=S.Flux(), illiquide=True),
                 "liq5": dict(liq=0.05, flux=S.Flux(), illiquide=False),
                 "b0": dict(liq=0.10, flux=S.Flux(beta_moins=0.0, beta_plus=0.0), illiquide=False),
                 "c10": dict(liq=0.10, flux=S.Flux(choc_initial=0.10), illiquide=False),
                 "c20": dict(liq=0.10, flux=S.Flux(choc_initial=0.20), illiquide=False)}
    for nom, v in variantes.items():
        morceaux = []
        for j in range(N_TRAJ_FCP // 20_000):
            rng = np.random.default_rng(GRAINE + 90_000 + j)
            r_act, v_sim, _ = S.simuler_fhs(r_fen, v_fen, 20_000, H_COURT, rng)
            f, info = fcp_diversifie(pf, v["liq"])
            if v["illiquide"]:
                f.part_max = f.part_max.copy()
                f.part_max[-2:] = 0.0
            r, fac = rendements_fcp(r_act, info["poids_actions"], rng)
            n_a = info["n_actions"]
            liq = np.full(r.shape, np.inf)
            liq[:, :, :n_a] = PARTICIPATION * v_sim
            res = S.simuler_fonds(f, r, liq, v["flux"], np.random.default_rng(GRAINE + 95_000 + j), H_COURT)
            pl = res.premier_ligne
            morceaux.append(dict(
                tout=res.premier() >= 0, flux=res.flux_cumule, **fac,
                r1=(pl[:, :n_a] >= 0).any(1) | (pl[:, n_a + 2:n_a + 4] >= 0).any(1),
                r6=(pl[:, n_a:n_a + 2] >= 0).any(1), r5=(pl[:, -2:] >= 0).any(1),
                r2=res.premier_cumul >= 0, r3=res.premier_depot >= 0, r4=res.premier_emprunt >= 0,
                premier=res.premier()))
        out[nom] = {k: np.concatenate([m[k] for m in morceaux]) for k in morceaux[0]}
    return out


def stress_inverse(x: dict, rng: np.random.Generator, n_boot: int = 2000) -> dict:
    """Espérance conditionnelle des facteurs réduits sachant un dépassement (H6) et son bootstrap."""
    noms = ["flux", "actions", "obligations", "fcp"]
    z = np.column_stack([(x[k] - x[k].mean()) / x[k].std() for k in noms])
    m = x["tout"]
    zc = z[m]
    res = {"n": int(m.sum()), "z": dict(zip(noms, zc.mean(0) if len(zc) else [np.nan] * 4))}

    def stat(a):
        mu = a.mean(0)
        return abs(mu[0]) - max(2.0, 2.0 * np.max(np.abs(mu[1:])))
    res["D"] = stat(zc) if len(zc) else np.nan
    if len(zc) >= 2:
        idx = rng.integers(0, len(zc), size=(n_boot, len(zc)))
        boots = np.array([stat(zc[i]) for i in idx])
        res["p"] = float((boots <= 0).mean())
        res["ic"] = (float(np.quantile(boots, 0.025)), float(np.quantile(boots, 0.975)))
    else:
        res["p"], res["ic"] = 1.0, (np.nan, np.nan)
    # plausibilité du scénario (distance de Mahalanobis, Breuer et al., 2009)
    cov = np.cov(z, rowvar=False)
    mu = zc.mean(0) if len(zc) else np.zeros(4)
    res["mahalanobis"] = float(np.sqrt(mu @ np.linalg.solve(cov, mu)))
    return res


# ---------------------------------------------------------------------------
# Programme principal
# ---------------------------------------------------------------------------

def parametres() -> None:
    """Paramètres fixés dans 02_hypotheses.md, écrits dans chiffres.json pour que l'article les cite par clé."""
    fl = S.Flux()
    for k, v in {"n_titres": D.N_TITRES, "anciennete": D.ANCIENNETE, "part_echangee": D.PART_ECHANGEE,
                 "liquidites_cible": D.LIQUIDITES, "marge": D.MARGE, "fenetre": D.FENETRE, "lambda": S.LAMBDA,
                 "limite_jour": S.LIMITE_JOUR, "jours_vl": S.JOURS_VL, "fenetre_perf": S.FENETRE_PERF,
                 "beta_moins": fl.beta_moins, "beta_plus": fl.beta_plus, "ecart_mensuel": fl.ecart_mensuel,
                 "ecart_hebdo": fl.ecart_mensuel / 2, "ddl": fl.ddl, "h_court": H_COURT, "t_total": T_TOTAL,
                 "n_boot": N_BOOT, "bloc": BLOC, "seuil_delai": SEUIL_DELAI, "min_traj_delai": MIN_TRAJ_DELAI,
                 "taille_petite": 2.0, "taille_grande": 30.0, "participation_basse": 0.10, "ecart_bas": 0.03,
                 "ecart_haut": 0.09, "choc_1": 0.10, "choc_2": 0.20, "plafond_1": 0.10, "plafond_2": 0.05,
                 "fcp_actions": 0.30, "fcp_obligations": 0.45, "fcp_etat_a": 0.25, "fcp_etat_b": 0.10,
                 "fcp_prive": 0.05, "fcp_opc": 0.15, "fcp_opc_x": 0.08, "fcp_opc_y": 0.07, "fcp_liquidites": 0.10,
                 "fcp_liquidites_basses": 0.05, "obl_portage": 0.065, "obl_vol_pb": 3.0, "obl_correlation": 0.8,
                 "obl_duration_etat": 4.0, "obl_duration_prive": 3.0, "obl_vente_max": 0.02, "opc_delai": 3,
                 "opc_y_rendement": 0.05, "chen_flux_moyen": 0.0137, "chen_flux_ecart": 0.0896,
                 "chen_beta_liquide": 0.27, "bouveret_mixtes": 0.09, "seuil_h3": 0.5, "seuil_h6": 2.0,
                 "chocs_mfsa_1": 0.05, "chocs_mfsa_2": 0.10, "pastor_seuil": 0.05, "pastor_cumul": 0.50,
                 "france_seuil": 0.05, "france_derogation": 0.10, "france_cumul": 0.40, "alpha": 0.05,
                 "marge_pts": D.MARGE * 100, "poids_titres": 1 - D.LIQUIDITES, "marge_min": 1, "marge_max": 5,
                 "marge_basse": 1, "marge_haute": 3, "annee_ponderations": 2019}.items():
        note(f"param_{k}", v)


def main() -> None:
    t0 = time.time()
    dates = D.dates_constitution()
    s = D.panneaux()[0].index
    note("n_dates", len(dates))
    note("premiere_date", dates[0].strftime("%d/%m/%Y"))
    note("premiere_annee", dates[0].strftime("%Y"))
    note("derniere_date", dates[-1].strftime("%d/%m/%Y"))
    note("date_fin", s[-1].strftime("%d/%m/%Y"))
    note("commit_brvm", depot.sources()["brvm"]["commit"][:7])
    note("depot_brvm", depot.sources()["brvm"]["depot"])
    for k, v in D.SEUILS.items():
        note(f"seuil_{k}", v)
    note("n_traj", N_TRAJ)
    note("n_traj_fcp", N_TRAJ_FCP)
    note("horizon", H)
    note("taille_mds", TAILLE / 1e9)
    note("participation", PARTICIPATION)
    parametres()

    res = []
    for k, d in enumerate(dates):
        res.append(une_date(k, d))
        print(f"{d.date()} ({time.time() - t0:.0f} s)", flush=True)

    # ------------------------------------------------------------- portefeuilles
    lignes = []
    for x in res:
        for t, w, lim, ind, cap in zip(x["titres"], x["cibles"], x["limites"], x["poids_indice"], x["plafonnees"]):
            lignes.append({"date": x["date"].date(), "titre": D.code(t), "cible": w, "limite": lim,
                           "poids_indice": ind, "plafonnee": bool(cap)})
    compo = tableau("t1_compositions", pd.DataFrame(lignes).set_index("date"))
    plaf = compo[compo["plafonnee"]]
    note("n_cas_plafonnes", len(plaf))
    note("n_plafonnees_moy", len(plaf) / len(dates))
    note("part_snts_plafonnee", float((plaf["titre"] == "SNTS").groupby(level=0).any().mean()))
    note("snts_indice_premiere", float(compo[compo["titre"] == "SNTS"]["poids_indice"].iloc[0]))
    note("snts_indice_derniere", float(compo[compo["titre"] == "SNTS"]["poids_indice"].iloc[-1]))
    titres_plaf = plaf.groupby("titre").size().sort_values(ascending=False)
    tableau("t1b_lignes_plafonnees", titres_plaf.to_frame("dates"))
    note("titres_plafonnes", ", ".join(f"{t} ({n})" for t, n in titres_plaf.items()))
    note("n_titres_20", int((compo.groupby(level=0)["limite"].apply(lambda v: (v > 0.15).sum())).max()))

    # ------------------------------------------------------------- H1, H2
    def cas(marge: float, horizon: int, toutes: bool = False, depuis: str | None = None):
        rows = []
        for j, x in enumerate(res):
            if not x["complet"]:
                continue
            if depuis and x["date"] < pd.Timestamp(depuis):
                continue
            m = np.ones(len(x["titres"]), bool) if toutes else x[f"cap_{marge}"]
            suf = "" if horizon == H else "20"
            for i in np.where(m)[0]:
                rows.append({"j": j, "date": x["date"], "fhs": x[f"fhs{suf}_{marge}"][i],
                             "gauss": x[f"gauss{suf}"][i] if marge == 0.02 else np.nan,
                             "issue": x[f"real{suf}_{marge}"][i], "titre": D.code(x["titres"][i])})
        df = pd.DataFrame(rows)
        # fréquence climatologique : issues connues avant la date
        clim = []
        for _, r in df.iterrows():
            connus = df[df["j"].map(lambda jj: res[jj]["pos"] + horizon < res[r["j"]]["pos"])]
            clim.append((connus["issue"].sum() + 0.5) / (len(connus) + 1))
        df["clim"] = clim
        premiere_eval = sorted(df["j"].unique())[4] if df["j"].nunique() > 4 else 0
        return df[df["j"] >= premiere_eval].reset_index(drop=True)

    rng_b = np.random.default_rng(GRAINE + 7)

    def boot_dates(df: pd.DataFrame, stat) -> np.ndarray:
        dates_ = sorted(df["j"].unique())
        groupes = {j: df.index[df["j"] == j].to_numpy() for j in dates_}
        idx = bootstrap_stationnaire(len(dates_), N_BOOT, BLOC, rng_b)
        out = np.empty(N_BOOT)
        for b in range(N_BOOT):
            ii = np.concatenate([groupes[dates_[i]] for i in idx[b]])
            out[b] = stat(df.loc[ii])
        return out

    def bss(df):
        bc = brier(df["clim"].to_numpy(), df["issue"].to_numpy())
        return 1 - brier(df["fhs"].to_numpy(), df["issue"].to_numpy()) / bc if bc > 0 else np.nan

    def diff_gauss(df):
        return brier(df["gauss"].to_numpy(), df["issue"].to_numpy()) - brier(df["fhs"].to_numpy(), df["issue"].to_numpy())

    p_vals = {}
    variantes_h1 = {"base": (0.02, H, False, None), "h20": (0.02, H_COURT, False, None),
                    "m1": (0.01, H, False, None), "m3": (0.03, H, False, None),
                    "toutes": (0.02, H, True, None), "2019": (0.02, H, False, "2019-01-01")}
    rob = []
    for nom, (marge, hor, toutes, depuis) in variantes_h1.items():
        df = cas(marge, hor, toutes, depuis)
        b1 = boot_dates(df, bss)
        v1 = bss(df)
        ligne = {"variante": nom, "cas": len(df), "dates": df["j"].nunique(), "depassements": int(df["issue"].sum()),
                 "frequence": df["issue"].mean(), "prevision_moyenne": df["fhs"].mean(),
                 "brier_fhs": brier(df["fhs"].to_numpy(), df["issue"].to_numpy()),
                 "brier_clim": brier(df["clim"].to_numpy(), df["issue"].to_numpy()),
                 "bss": v1, "bss_ic_bas": np.nanquantile(b1, 0.05), "p_bss": float(np.nanmean(b1 <= 0))}
        if marge == 0.02:
            b2 = boot_dates(df, diff_gauss)
            ligne.update({"brier_gauss": brier(df["gauss"].to_numpy(), df["issue"].to_numpy()),
                          "gauss_moyenne": df["gauss"].mean(),
                          "diff_gauss": diff_gauss(df), "p_gauss": float(np.mean(b2 <= 0))})
        rob.append(ligne)
        if nom == "base":
            df.to_csv(SORTIE / "t2b_cas_h1.csv", sep=";", decimal=",", encoding="utf-8-sig")
            p_vals["H1"], p_vals["H2"] = ligne["p_bss"], ligne["p_gauss"]
            for k_, v_ in ligne.items():
                if k_ != "variante":
                    note(f"h1_{k_}", v_)
            # fiabilité par classes de probabilité
            classes = pd.cut(df["fhs"], [-0.001, 0.05, 0.15, 0.30, 1.0])
            fia = df.groupby(classes, observed=False).agg(cas=("issue", "size"), prevue=("fhs", "mean"),
                                                         realisee=("issue", "mean"))
            tableau("t2c_fiabilite", fia)
            note("h1_titres_depasses", ", ".join(sorted(df.loc[df["issue"] > 0, "titre"].unique())))
    t_h1 = tableau("t2_h1_h2", pd.DataFrame(rob).set_index("variante"))
    for nom in t_h1.index:
        note(f"h1_{nom}_bss", t_h1.loc[nom, "bss"])
        note(f"h1_{nom}_p", t_h1.loc[nom, "p_bss"])
        note(f"h1_{nom}_cas", t_h1.loc[nom, "cas"])
        note(f"h1_{nom}_dep", t_h1.loc[nom, "depassements"])
        if "p_gauss" in t_h1.columns and pd.notna(t_h1.loc[nom].get("p_gauss", np.nan)):
            note(f"h2_{nom}_diff", t_h1.loc[nom, "diff_gauss"])
            note(f"h2_{nom}_p", t_h1.loc[nom, "p_gauss"])

    # réalisations historiques, portefeuille laissé à lui-même (exploratoire)
    real = []
    for x in res:
        if x["complet"]:
            for i, t in enumerate(x["titres"]):
                real.append({"date": x["date"].date(), "titre": D.code(t), "cible": x["cibles"][i],
                             "limite": x["limites"][i], "poids_max": x["real_pmax_0.02"][i],
                             "depasse": x["real_0.02"][i]})
    real = tableau("t3_realisations", pd.DataFrame(real).set_index("date"))
    note("real_n_dates_depassement", int(real.groupby(level=0)["depasse"].max().sum()))
    note("real_n_dates", int(real.index.nunique()))
    note("real_part_dates", float(real.groupby(level=0)["depasse"].max().mean()))

    # ------------------------------------------------------------- H3, H4
    def tot(nom):
        return np.array([x[f"{nom}_tout"] for x in res])

    idx_d = bootstrap_stationnaire(len(res), N_BOOT, BLOC, rng_b)

    def part_flux(pf_, p_):
        return (pf_.sum() - p_.sum()) / pf_.sum()

    def inter(pf_, p_, f_):
        return (pf_ - p_ - f_).sum()

    decomp = []
    for nom_pf, nom_p, nom_f, etiquette in (("PF", "P", "F", "base"), ("PF_s3", "P", "F_s3", "s3"),
                                             ("PF_s9", "P", "F_s9", "s9"), ("PF_b0", "P", "F", "b0"),
                                             ("PF_m1", "P_m1", None, "m1"), ("PF_m3", "P_m3", None, "m3"),
                                             ("PF_a2", "P_a2", None, "a2"), ("PF_a30", "P_a30", None, "a30")):
        a, b = tot(nom_pf), tot(nom_p)
        ligne = {"variante": etiquette, "P_PF": a.mean(), "P_P": b.mean(), "part_flux": part_flux(a, b)}
        bs = np.array([part_flux(a[i], b[i]) for i in idx_d])
        ligne["p_part"] = float((bs <= 0.5).mean())
        ligne["part_ic_bas"] = float(np.quantile(bs, 0.05))
        if nom_f:
            c = tot(nom_f)
            ligne.update({"P_F": c.mean(), "interaction": inter(a, b, c) / len(a)})
            bi = np.array([inter(a[i], b[i], c[i]) for i in idx_d])
            ligne["p_inter"] = float((bi <= 0).mean())
            ligne["inter_ic_bas"] = float(np.quantile(bi, 0.05)) / len(a)
        decomp.append(ligne)
    t_dec = tableau("t4_h3_h4", pd.DataFrame(decomp).set_index("variante"))
    p_vals["H3"] = float(t_dec.loc["base", "p_part"])
    p_vals["H4"] = float(t_dec.loc["base", "p_inter"])
    for nom in t_dec.index:
        for col in t_dec.columns:
            v = t_dec.loc[nom, col]
            if pd.notna(v):
                note(f"h34_{nom}_{col}", v)
    par_date = pd.DataFrame({"date": [x["date"] for x in res], "P_PF": tot("PF"), "P_P": tot("P"), "P_F": tot("F")})
    tableau("t4b_decomposition_dates", par_date.set_index("date"))
    note("h3_max_P_PF", par_date["P_PF"].max())
    note("h3_min_P_PF", par_date["P_PF"].min())
    note("h3_date_max", pd.Timestamp(par_date.loc[par_date["P_PF"].idxmax(), "date"]).strftime("%d/%m/%Y"))

    # par ratio et par horizon
    ratios = []
    for nom in ("PF", "P", "F", "PF_c10", "PF_c20", "PF_c20_g10", "PF_c20_g5", "PF_prorata", "PF_c20_prorata"):
        ratios.append({"variante": nom, "tout": tot(nom).mean(),
                       **{r: np.mean([x[f"{nom}_{r}"] for x in res]) for r in ("r1", "r2", "r3", "r4")}})
    t_rat = tableau("t5_ratios", pd.DataFrame(ratios).set_index("variante"))
    for nom in t_rat.index:
        for col in t_rat.columns:
            note(f"ratio_{nom}_{col}", t_rat.loc[nom, col])
    cdf = pd.DataFrame({nom: np.mean([x[f"{nom}_cdf"] for x in res], axis=0) for nom in ("PF", "P", "F")},
                       index=range(1, H + 1))
    tableau("t6_premier_passage", cdf)
    for s_ in (5, 20, 63):
        for nom in ("PF", "P", "F"):
            note(f"cdf_{nom}_{s_}", cdf.loc[s_, nom])
    # délai médian avant le premier dépassement, sachant un dépassement
    note("pf_part_avant_20", cdf.loc[20, "PF"] / cdf.loc[63, "PF"])

    # positions : part des dépassements de R1 par ligne
    contrib = {}
    for x in res:
        for t, p in zip(x["titres"], x["PF_ligne"]):
            contrib[D.code(t)] = contrib.get(D.code(t), 0.0) + p / len(res)
    contrib = pd.Series(contrib).sort_values(ascending=False)
    tableau("t7_lignes", contrib.to_frame("probabilite_moyenne"))
    note("ligne_1", contrib.index[0])
    note("ligne_1_p", contrib.iloc[0])
    note("ligne_2", contrib.index[1])
    note("ligne_2_p", contrib.iloc[1])
    note("lignes_part_2", contrib.iloc[:2].sum() / contrib.sum())

    # ------------------------------------------------------------- H5
    def stat_delai(nom: str) -> tuple[np.ndarray, np.ndarray]:
        med = np.array([np.median(x[f"{nom}_delais"]) if len(x[f"{nom}_delais"]) >= MIN_TRAJ_DELAI else np.nan
                        for x in res])
        cens = np.array([x[f"{nom}_censure"] for x in res])
        return med, cens

    delais = []
    for nom, etiquette in (("PF", "base"), ("PF_a2", "a2"), ("PF_a30", "a30"), ("PF_q10", "q10"), ("P", "prix")):
        med, cens = stat_delai(nom)
        ok = np.isfinite(med)
        v = float(np.median(med[ok])) if ok.any() else np.nan
        bs = []
        for i in idx_d:
            m_ = med[i]
            m_ = m_[np.isfinite(m_)]
            bs.append(np.median(m_) if len(m_) else np.nan)
        bs = np.array(bs)
        tous = np.concatenate([x[f"{nom}_delais"] for x in res])
        delais.append({"variante": etiquette, "dates": int(ok.sum()), "mediane": v,
                       "p": float(np.nanmean(bs <= SEUIL_DELAI)), "ic_bas": float(np.nanquantile(bs, 0.05)),
                       "q75": float(np.quantile(tous, 0.75)) if len(tous) else np.nan,
                       "q90": float(np.quantile(tous, 0.90)) if len(tous) else np.nan,
                       "censure": float(np.nanmean(cens))})
    t_del = tableau("t8_h5_delais", pd.DataFrame(delais).set_index("variante"))
    p_vals["H5"] = float(t_del.loc["base", "p"])
    for nom in t_del.index:
        for col in t_del.columns:
            note(f"h5_{nom}_{col}", t_del.loc[nom, col])
    histo = {nom: np.concatenate([x[f"{nom}_delais"] for x in res]) for nom in ("PF", "PF_a2", "PF_a30")}

    # marge nécessaire (exploratoire)
    marges = pd.DataFrame({"marge": [1, 2, 3, 4, 5],
                           "P_PF": [tot(n_).mean() for n_ in ("PF_m1", "PF", "PF_m3", "PF_m4", "PF_m5")],
                           "P_PF_max": [tot(n_).max() for n_ in ("PF_m1", "PF", "PF_m3", "PF_m4", "PF_m5")]}
                          ).set_index("marge")
    tableau("t9_marges", marges)
    for m_ in marges.index:
        note(f"marge_{m_}_moy", marges.loc[m_, "P_PF"])
        note(f"marge_{m_}_max", marges.loc[m_, "P_PF_max"])

    # flux simulés : ordre de grandeur
    fc = np.concatenate([x["PF_flux_cum"] for x in res])
    note("flux_cum_ecart", float(fc.std()))
    note("flux_cum_q01", float(np.quantile(fc, 0.01)))
    note("flux_cum_q05", float(np.quantile(fc, 0.05)))

    # ------------------------------------------------------------- H6
    th = volet_theorique(dates[-1])
    rng6 = np.random.default_rng(GRAINE + 66)
    lignes6 = []
    for nom, x in th.items():
        sti = stress_inverse(x, rng6)
        ligne = {"variante": nom, "P_tout": x["tout"].mean(), **{r: x[r].mean() for r in ("r1", "r2", "r3", "r4", "r5", "r6")},
                 "n_depassements": sti["n"], **{f"z_{k}": v for k, v in sti["z"].items()},
                 "D": sti["D"], "p": sti["p"], "ic_bas": sti["ic"][0], "ic_haut": sti["ic"][1],
                 "mahalanobis": sti["mahalanobis"]}
        prem = x["premier"]
        if (prem >= 0).any():
            ordre = {r: x[r].mean() for r in ("r1", "r2", "r3", "r4", "r5", "r6")}
            ligne["ratio_principal"] = max(ordre, key=ordre.get)
        lignes6.append(ligne)
    t6 = tableau("t10_h6_fcp", pd.DataFrame(lignes6).set_index("variante"))
    p_vals["H6"] = float(t6.loc["base", "p"]) if t6.loc["base", "n_depassements"] >= 100 else 1.0
    for nom in t6.index:
        for col in t6.columns:
            v = t6.loc[nom, col]
            if isinstance(v, str) or pd.notna(v):
                note(f"h6_{nom}_{col}", v)

    # ------------------------------------------------------------- Holm
    adj = holm(p_vals)
    for k_, v in p_vals.items():
        note(f"p_{k_}", v)
        note(f"p_holm_{k_}", adj[k_])
    tableau("t11_holm", pd.DataFrame({"p": p_vals, "p_holm": adj}))
    print(json.dumps({k: (round(v, 4), round(adj[k], 4)) for k, v in p_vals.items()}))

    # ------------------------------------------------------------- figures
    import figures as FIG
    FIG.tout(res, compo, cdf, par_date, histo, marges, th, t6, contrib, SORTIE)
    note("duree_s", time.time() - t0)
    with open(SORTIE / "chiffres.json", "w", encoding="utf-8") as fichier:
        json.dump(CHIFFRES, fichier, ensure_ascii=False, indent=1, default=str)
    print(f"Terminé en {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
