"""Indice charia de la BRVM : standards, paramètres et effets. Calculs, tableaux, figures et chiffres.

Écrit dans recherche/indice_charia/sortie/ : tableaux (CSV), figures (PNG) et chiffres.json. Données au commit
de la source ``brvm_charia`` (recherche/sources.json) ; aucun code de Scraper-BRVM ni de BRVM Analytics.

Hypothèses figées avant calcul dans 02_hypotheses.md (empreinte dans JOURNAL.md). Analyse principale : minimum
de 5 titres conformes, bilan de moins de 24 mois. Robustesse prévue : minimum de 3 titres, bilan de 36 mois,
sous-périodes, sans Sonatel, dates de publication reportées, capitalisation officielle.

Analyses exploratoires ajoutées le 01/01/2027, après les résultats (``combinaisons.py``) : grille de combinaisons,
activités exclues, purification des dividendes, comparaison au BRVM Composite. Tableaux t14 à t19, clés ``x_``.
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import donnees as D  # noqa: E402
import methode as Me  # noqa: E402
from methode import Variante  # noqa: E402

SORTIE = ICI / "sortie"
SORTIE.mkdir(exist_ok=True)
CHIFFRES: dict = {}
GRAINE = 20261216
N_BOOT = 9999
BLOC = 3


def note(cle: str, valeur) -> None:
    if isinstance(valeur, (np.floating, np.integer)):
        valeur = valeur.item()
    if isinstance(valeur, float) and not np.isfinite(valeur):
        valeur = None
    if isinstance(valeur, pd.Timestamp):
        valeur = valeur.strftime("%Y-%m-%d")
    CHIFFRES[cle] = valeur


def ecrire(df: pd.DataFrame, nom: str, index: bool = False) -> None:
    df.to_csv(SORTIE / f"{nom}.csv", index=index, encoding="utf-8")


# ---------------------------------------------------------------------------
# Mesures
# ---------------------------------------------------------------------------
def mensuels(niveaux: pd.Series) -> pd.Series:
    m = niveaux.groupby([niveaux.index.year, niveaux.index.month]).last()
    m.index = pd.DatetimeIndex([pd.Timestamp(a, b, 1) + pd.offsets.MonthEnd(0) for a, b in m.index])
    return m.pct_change().dropna()


def perte_max(niveaux: pd.Series) -> float:
    return float((niveaux / niveaux.cummax() - 1).min())


def mesures(res: Me.Resultat, marche: pd.Series) -> dict:
    """Univers, concentration, rotation et performance (rendement total) d'un indice, face au marché M0 sur la
    même fenêtre."""
    v = res.variante
    out = {"variante": v.nom, "groupe": v.groupe, "etiquette": v.etiquette, "standard": v.standard,
           "debut": None, "revues": 0}
    if not res.compositions:
        return out
    d0 = res.compositions[0][0]
    n = [len(w) for _, w in res.compositions]
    hhi = [float((w ** 2).sum()) for _, w in res.compositions]
    annees = (D.seances()[-1] - d0).days / 365.25
    rot = sum(r for _, r in res.rotation)
    tr = res.total
    mk = marche[marche.index >= d0]
    mk = mk / mk.iloc[0] * 100
    ri, rm = mensuels(tr), mensuels(mk)
    ri, rm = ri.align(rm, join="inner")
    ex = ri - rm
    beta = float(np.cov(ri, rm)[0, 1] / np.var(rm, ddof=1)) if len(ri) > 2 else np.nan
    an = lambda s: float(s.iloc[-1] / s.iloc[0]) ** (1 / annees) - 1  # noqa: E731
    out.update({
        "debut": d0.strftime("%Y-%m-%d"), "revues": len(res.compositions), "gardee": res.gardee,
        "titres_moyen": float(np.mean(n)), "titres_min": int(min(n)), "titres_max": int(max(n)),
        "n_effectif": float(np.mean([1 / h for h in hhi])), "poids_max": float(np.mean([w.max() for _, w in res.compositions])),
        "rotation_an": rot / annees if annees > 0 else np.nan, "annees": annees, "mois": len(ri),
        "rendement_an": an(tr), "rendement_marche_an": an(mk), "ecart_an": an(tr) - an(mk),
        "volatilite": float(ri.std(ddof=1) * np.sqrt(12)), "volatilite_marche": float(rm.std(ddof=1) * np.sqrt(12)),
        "perte_max": perte_max(tr), "perte_max_marche": perte_max(mk),
        "erreur_suivi": float(ex.std(ddof=1) * np.sqrt(12)), "beta": beta,
        "rendement_prix_an": an(res.prix),
    })
    out["rapport"] = out["rendement_an"] / out["volatilite"] if out["volatilite"] else np.nan
    return out


def bootstrap_indices(n: int, rng: np.random.Generator) -> np.ndarray:
    """Indices du bootstrap stationnaire (Politis et Romano, 1994), blocs de longueur moyenne BLOC."""
    nouveau = rng.random((N_BOOT, n)) < 1 / BLOC
    depart = rng.integers(n, size=(N_BOOT, n))
    idx = np.empty((N_BOOT, n), dtype=int)
    idx[:, 0] = depart[:, 0]
    for k in range(1, n):
        idx[:, k] = np.where(nouveau[:, k], depart[:, k], (idx[:, k - 1] + 1) % n)
    return idx


def tests_performance(ri: pd.Series, rm: pd.Series) -> dict:
    ri, rm = ri.align(rm, join="inner")
    a, b = ri.to_numpy(), rm.to_numpy()
    rng = np.random.default_rng(GRAINE)
    idx = bootstrap_indices(len(a), rng)
    # H4 : log du rapport des variances > 0 (unilatéral), statistique recentrée
    lv = np.log(a.var(ddof=1) / b.var(ddof=1))
    lvb = np.log(a[idx].var(axis=1, ddof=1) / b[idx].var(axis=1, ddof=1))
    p4 = (1 + np.sum(lvb - lv >= lv)) / (N_BOOT + 1)
    # H5 : moyenne des écarts = 0 (bilatéral)
    e = a - b
    m = e.mean()
    mb = e[idx].mean(axis=1)
    p5 = (1 + np.sum(np.abs(mb - m) >= abs(m))) / (N_BOOT + 1)
    ic = np.quantile(mb, [0.025, 0.975]) * 12
    return {"mois": len(a), "rapport_variances": float(np.exp(lv)), "p_h4": float(p4),
            "ecart_moyen_an": float(m * 12), "ic_bas": float(ic[0]), "ic_haut": float(ic[1]), "p_h5": float(p5)}


def holm(p: dict) -> dict:
    cles = sorted(p, key=p.get)
    k, out, prec = len(cles), {}, 0.0
    for i, c in enumerate(cles):
        prec = max(prec, min(1.0, (k - i) * p[c]))
        out[c] = prec
    return out


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else np.nan


def decision(valeur: float, confirme, rejete) -> str:
    if valeur is None or not np.isfinite(valeur):
        return "non testable"
    if confirme(valeur):
        return "confirmée"
    if rejete(valeur):
        return "rejetée"
    return "non concluante"


# ---------------------------------------------------------------------------
# Variantes
# ---------------------------------------------------------------------------
def variantes(min_titres: int, age: int) -> list[Variante]:
    b = Variante("base", min_titres=min_titres, age_max=age, etiquette="SP23_app, capitalisation plafonnée à 20 %",
                 groupe="base")
    vs = [b] + [replace(b, nom=f"std_{s}", standard=s, etiquette=Me.STANDARDS[s].nom, groupe="standard") for s in Me.ORDRE]
    for d, lib in [("cap", "capitalisation du jour"), ("cm12", "moyenne 12 mois"), ("cm24", "moyenne 24 mois"),
                   ("cm36", "moyenne 36 mois"), ("actif", "total de l'actif"), ("cp", "capitaux propres")]:
        vs.append(replace(b, nom=f"den_{d}", denominateur=d, etiquette=f"Dénominateur : {lib}", groupe="denominateur"))
    for p, pl, lib in [("cap", 0.20, "capitalisation plafonnée à 20 %"), ("cap", None, "capitalisation sans plafond"),
                       ("cap", 0.10, "capitalisation plafonnée à 10 %"),
                       ("flottant", 0.20, "capitalisation flottante plafonnée à 20 %"), ("egal", None, "parts égales")]:
        vs.append(replace(b, nom=f"pond_{p}_{pl}", ponderation=p, plafond=pl, etiquette=lib, groupe="ponderation"))
    for f, lib in [("T", "trimestrielle"), ("S", "semestrielle"), ("A", "annuelle")]:
        vs.append(replace(b, nom=f"freq_{f}", frequence=f, etiquette=f"Revue {lib}", groupe="frequence"))
    vs += [
        replace(b, nom="partiel", partiel=True, etiquette="Évaluation partielle des titres incomplets", groupe="construction"),
        replace(b, nom="tampon_sp", tampon="sp", etiquette="Tampon S&P (2 points, 3 revues)", groupe="construction"),
        replace(b, nom="msci_tampon", standard="MSCI", tampon="msci", etiquette="MSCI avec seuils d'entrée et de maintien",
                groupe="construction"),
        replace(b, nom="sp26_tampon", standard="SP26", tampon="sp", etiquette="S&P 2026 avec tampon", groupe="construction"),
        replace(b, nom="strict", strict=True, etiquette="Activités strictes (sans Servair)", groupe="construction"),
        replace(b, nom="revenus_obl", revenus_obligatoires=True, etiquette="Test des revenus obligatoire",
                groupe="construction"),
        replace(b, nom="sp26_partiel", standard="SP26", partiel=True, etiquette="S&P 2026, évaluation partielle",
                groupe="construction"),
        replace(b, nom="aaoifi_partiel", standard="AAOIFI", partiel=True, etiquette="AAOIFI, évaluation partielle",
                groupe="construction"),
    ]
    return vs


def robustesses(min_titres: int, age: int) -> list[Variante]:
    b = Variante("base", min_titres=min_titres, age_max=age)
    out = []
    for s in ("SP23_app", "SP_2023_2026", "SP26", "AAOIFI"):
        bs = replace(b, standard=s)
        out += [replace(bs, nom=f"rob_{s}_sans_snts", sans=("SNTS.sn",), etiquette=f"{s} sans Sonatel", groupe="robustesse"),
                replace(bs, nom=f"rob_{s}_report", report_mois=3, etiquette=f"{s}, dates estimées reportées de 3 mois",
                        groupe="robustesse"),
                replace(bs, nom=f"rob_{s}_officielle", cap_source="officielle",
                        etiquette=f"{s}, capitalisation officielle", groupe="robustesse")]
    return out


# ---------------------------------------------------------------------------
# Étude
# ---------------------------------------------------------------------------
def main() -> None:
    t0 = time.time()
    note("commit_donnees", D.commit())
    note("date_donnees", D.seances()[-1])
    revues = Me.dates_revue()
    note("revues_n", len(revues))
    note("revue_premiere", revues[0])
    note("revue_derniere", revues[-1])
    act = D.activites()
    note("titres_cotes", len(D.cours().columns))
    note("titres_exclus_activite", int((act["statut"] == "exclu").sum()))
    note("titres_admis_activite", int((act["statut"] == "admis").reindex(D.cours().columns).fillna(False).sum()))

    # --- couverture des postes (phase 1) ---
    cov = D.couverture()
    ecrire(cov.reset_index(), "t0_couverture")

    # --- marchés de comparaison ---
    m0 = Me.construire(Variante("M0"), univers="marche")
    m1 = Me.construire(Variante("M1"), univers="admis")
    marche = m0.total
    ecrire(pd.DataFrame({"M0_total": m0.total, "M0_prix": m0.prix, "M1_total": m1.total, "BRVMC": D.brvmc()})
           .reindex(m0.total.index), "series_marches", index=True)
    rp = mensuels(m0.prix)
    rb = mensuels(D.brvmc()[D.brvmc().index >= m0.prix.index[0]])
    rp, rb = rp.align(rb, join="inner")
    note("controle_m0_brvmc_corr", float(np.corrcoef(rp, rb)[0, 1]))

    # --- statuts par standard et par revue (âge 24 et 36 mois) ---
    lignes, listes = [], {}
    for age in (24, 36):
        for s in Me.ORDRE:
            v = Variante(s, standard=s, age_max=age)
            for d in revues:
                ev = Me.evaluer(d, v)
                c = ev["statut"].value_counts()
                lignes.append({"age": age, "standard": s, "date": d, **{k: int(c.get(k, 0)) for k in
                                                                         ("conforme", "non_conforme", "non_evaluable", "exclu")}})
                listes[(age, s, d)] = set(ev.loc[ev["statut"] == "conforme", "ticker"])
    t1 = pd.DataFrame(lignes)
    ecrire(t1, "t1_statuts_par_standard")
    for age in (24, 36):
        g = t1[t1["age"] == age].groupby("standard")
        for s in Me.ORDRE:
            x = g.get_group(s)
            note(f"conformes_moyen_{s}_{age}", float(x["conforme"].mean()))
            note(f"conformes_dernier_{s}_{age}", int(x["conforme"].iloc[-1]))
            note(f"revues_5plus_{s}_{age}", int((x["conforme"] >= 5).sum()))
            note(f"evaluables_moyen_{s}_{age}", float((x["conforme"] + x["non_conforme"]).mean()))
            note(f"non_evaluables_moyen_{s}_{age}", float(x["non_evaluable"].mean()))
            note(f"non_conformes_moyen_{s}_{age}", float(x["non_conforme"].mean()))

    # --- H1 : accord entre standards ---
    resultats_h1 = {}
    for age in (24, 36):
        paires = []
        for a, b in combinations(Me.ORDRE, 2):
            js = [jaccard(listes[(age, a, d)], listes[(age, b, d)]) for d in revues
                  if listes[(age, a, d)] and listes[(age, b, d)]]
            paires.append({"age": age, "a": a, "b": b, "revues": len(js), "jaccard": float(np.mean(js)) if js else np.nan})
        p = pd.DataFrame(paires)
        ecrire(p, f"t2_jaccard_{age}")
        resultats_h1[age] = float(p["jaccard"].mean())
    note("h1_jaccard_moyen", resultats_h1[24])
    note("h1_jaccard_moyen_36", resultats_h1[36])
    note("h1_decision", decision(resultats_h1[24], lambda x: x < 0.70, lambda x: x >= 0.85))
    note("h1_decision_36", decision(resultats_h1[36], lambda x: x < 0.70, lambda x: x >= 0.85))
    # composition au dernier trimestre, par standard
    dern = revues[-1]
    comp = pd.DataFrame({s: {t: 1 for t in listes[(24, s, dern)]} for s in Me.ORDRE}).fillna(0).astype(int)
    ecrire(comp.sort_index(), "t3_conformes_derniere_revue", index=True)

    # --- H2 : non évaluables contre non conformes (SP23_app) ---
    h2 = {}
    for age in (24, 36):
        x = t1[(t1["age"] == age) & (t1["standard"] == "SP23_app")].copy()
        x["plus_non_evaluables"] = x["non_evaluable"] > x["non_conforme"]
        part = float(x["plus_non_evaluables"].mean())
        h2[age] = part
        note(f"h2_part_revues_{age}", part)
        note(f"h2_non_evaluables_moyen_{age}", float(x["non_evaluable"].mean()))
        note(f"h2_non_conformes_moyen_{age}", float(x["non_conforme"].mean()))
    note("h2_decision", decision(h2[24], lambda x: x >= 2 / 3, lambda x: x < 1 / 3))

    # --- H3 : dénominateur et classement ---
    rh3 = []
    for d in revues:
        r = Me.ratios_bruts(d)
        if len(r) >= 6:
            rh3.append({"date": d, "titres": len(r), "spearman": float(stats.spearmanr(r["dette_cm36"], r["dette_actif"])[0])})
    rh3 = pd.DataFrame(rh3)
    ecrire(rh3, "t4_spearman")
    h3 = float(rh3["spearman"].mean()) if len(rh3) else np.nan
    note("h3_spearman_moyen", h3)
    note("h3_revues", len(rh3))
    note("h3_decision", decision(h3, lambda x: x < 0.70, lambda x: x > 0.85))
    if len(rh3):
        note("h3_titres_moyen", float(rh3["titres"].mean()))

    # --- indices : analyse principale (5 titres) et robustesse (3 titres), âges 24 et 36 ---
    tab, res_par = [], {}
    for (mn, age) in [(5, 24), (3, 24), (5, 36), (3, 36)]:
        for v in variantes(mn, age) + (robustesses(mn, age) if (mn, age) in [(5, 24), (3, 24)] else []):
            r = Me.construire(v)
            res_par[(mn, age, v.nom)] = r
            tab.append({"min_titres": mn, "age": age, **mesures(r, marche)})
    t5 = pd.DataFrame(tab)
    ecrire(t5, "t5_variantes")

    # séries des standards (rendement total) pour les figures
    series = {}
    for mn in (5, 3):
        for s in Me.ORDRE:
            r = res_par[(mn, 24, f"std_{s}")]
            if len(r.total):
                series[f"{s}_{mn}"] = r.total
    ecrire(pd.DataFrame(series), "series_standards", index=True)

    def ligne(mn, age, nom):
        x = t5[(t5["min_titres"] == mn) & (t5["age"] == age) & (t5["variante"] == nom)]
        return x.iloc[0] if len(x) else None

    for mn in (5, 3):
        for s in Me.ORDRE:
            x = ligne(mn, 24, f"std_{s}")
            note(f"debut_{s}_{mn}", x["debut"])
            if pd.notna(x["debut"]):
                for k in ("rendement_an", "rendement_marche_an", "ecart_an", "volatilite", "volatilite_marche",
                          "perte_max", "perte_max_marche", "n_effectif", "titres_moyen", "rotation_an", "poids_max",
                          "mois", "beta", "erreur_suivi", "gardee"):
                    note(f"{k}_{s}_{mn}", x[k])

    # --- H4 et H5 : performance de la base face au marché ---
    tests = []
    for mn, age in [(5, 24), (3, 24), (5, 36), (3, 36)]:
        for nom in ("base", "std_SP26", "std_SP_2023_2026", "std_AAOIFI", "std_DJIM26"):
            r = res_par[(mn, age, nom)]
            if not r.compositions:
                tests.append({"min_titres": mn, "age": age, "variante": nom, "mois": 0})
                continue
            mk = marche[marche.index >= r.compositions[0][0]]
            t = tests_performance(mensuels(r.total), mensuels(mk))
            ph = holm({"h4": t["p_h4"], "h5": t["p_h5"]})
            tests.append({"min_titres": mn, "age": age, "variante": nom, **t, "p_h4_holm": ph["h4"], "p_h5_holm": ph["h5"]})
    t6 = pd.DataFrame(tests)
    ecrire(t6, "t6_tests_performance")
    for (mn, age, suf) in [(5, 24, ""), (3, 24, "_3"), (5, 36, "_36"), (3, 36, "_3_36")]:
        x = t6[(t6["min_titres"] == mn) & (t6["age"] == age) & (t6["variante"] == "base")].iloc[0]
        if x["mois"]:
            for k in ("mois", "rapport_variances", "p_h4", "p_h4_holm", "ecart_moyen_an", "ic_bas", "ic_haut", "p_h5",
                      "p_h5_holm"):
                note(f"h45_{k}{suf}", x[k])
            note(f"h4_decision{suf}", "confirmée" if x["p_h4_holm"] < 0.05 else "non confirmée")
            note(f"h5_decision{suf}", "rejetée" if x["p_h5_holm"] < 0.05 else "non rejetée")
        else:
            note(f"h4_decision{suf}", "non testable")
            note(f"h5_decision{suf}", "non testable")
        for nom in ("std_SP26", "std_SP_2023_2026", "std_AAOIFI", "std_DJIM26"):
            y = t6[(t6["min_titres"] == mn) & (t6["age"] == age) & (t6["variante"] == nom)].iloc[0]
            if y["mois"]:
                note(f"h45_{nom}_rapport_variances{suf}", y["rapport_variances"])
                note(f"h45_{nom}_p_h4_holm{suf}", y["p_h4_holm"])
                note(f"h45_{nom}_ecart_moyen_an{suf}", y["ecart_moyen_an"])
                note(f"h45_{nom}_p_h5_holm{suf}", y["p_h5_holm"])

    # --- H6 : construction contre standard, fenêtre commune ---
    h6 = []
    for mn, age in [(5, 24), (3, 24), (5, 36), (3, 36)]:
        std = [res_par[(mn, age, f"std_{s}")] for s in Me.ORDRE]
        pond = [r for (a, b, n), r in res_par.items() if a == mn and b == age and n.startswith("pond_")]
        if any(not r.compositions for r in std + pond):
            h6.append({"min_titres": mn, "age": age, "debut_commun": None,
                       "absents": ", ".join(r.variante.nom for r in std + pond if not r.compositions)})
            continue
        debut = max(r.compositions[0][0] for r in std + pond)
        fin = D.seances()[-1]
        annees = (fin - debut).days / 365.25
        ra = lambda r: float(r.total[fin] / r.total[debut]) ** (1 / annees) - 1  # noqa: E731
        es, ep = np.std([ra(r) for r in std], ddof=1), np.std([ra(r) for r in pond], ddof=1)
        h6.append({"min_titres": mn, "age": age, "debut_commun": debut.strftime("%Y-%m-%d"), "annees": annees,
                   "ecart_type_standards": es, "ecart_type_ponderations": ep, "rapport": ep / es,
                   **{f"r_{r.variante.nom}": ra(r) for r in std + pond}})
    h6 = pd.DataFrame(h6)
    ecrire(h6, "t7_h6_dispersion")
    for (mn, age, suf) in [(5, 24, ""), (3, 24, "_3"), (5, 36, "_36"), (3, 36, "_3_36")]:
        x = h6[(h6["min_titres"] == mn) & (h6["age"] == age)].iloc[0]
        if pd.notna(x["debut_commun"]):
            note(f"h6_debut{suf}", x["debut_commun"])
            note(f"h6_annees{suf}", x["annees"])
            note(f"h6_et_standards{suf}", x["ecart_type_standards"])
            note(f"h6_et_ponderations{suf}", x["ecart_type_ponderations"])
            note(f"h6_decision{suf}", "confirmée" if x["rapport"] > 1 else "rejetée")
        else:
            note(f"h6_decision{suf}", "non testable")
            note(f"h6_absents{suf}", x["absents"])

    # --- H7 : longueur de la moyenne et rotation ---
    h7 = []
    for mn, age in [(5, 24), (3, 24), (5, 36), (3, 36)]:
        rots = {}
        for d in ("cap", "cm12", "cm24", "cm36"):
            r = res_par[(mn, age, f"den_{d}")]
            rots[d] = ligne(mn, age, f"den_{d}")["rotation_an"] if r.compositions else np.nan
        # rotation des listes conformes (statuts), indépendante de l'indice
        chg = {}
        for d in ("cap", "cm12", "cm24", "cm36"):
            v = Variante("x", denominateur=d, age_max=age)
            l = [set(Me.evaluer(r_, v).query("statut == 'conforme'")["ticker"]) for r_ in revues]
            chg[d] = float(np.mean([len(a ^ b) for a, b in zip(l[:-1], l[1:])]))
        h7.append({"min_titres": mn, "age": age, **{f"rotation_{k}": x for k, x in rots.items()},
                   **{f"changements_{k}": x for k, x in chg.items()}})
    h7 = pd.DataFrame(h7)
    ecrire(h7, "t8_h7_rotation")
    for (mn, age, suf) in [(5, 24, ""), (3, 24, "_3"), (5, 36, "_36"), (3, 36, "_3_36")]:
        x = h7[(h7["min_titres"] == mn) & (h7["age"] == age)].iloc[0]
        r = [x[f"rotation_{k}"] for k in ("cap", "cm12", "cm24", "cm36")]
        for k, val in zip(("cap", "cm12", "cm24", "cm36"), r):
            note(f"h7_rotation_{k}{suf}", val)
            note(f"h7_changements_{k}{suf}", x[f"changements_{k}"])
        if not all(np.isfinite(r)):
            note(f"h7_decision{suf}", "non testable")
        elif all(a > b for a, b in zip(r[:-1], r[1:])):
            note(f"h7_decision{suf}", "confirmée")
        elif r[3] >= r[0]:
            note(f"h7_decision{suf}", "rejetée")
        else:
            note(f"h7_decision{suf}", "non concluante")

    # --- grille de seuils de dette (exploratoire) ---
    grille = []
    for s in (0.20, 0.25, 0.30, 0.33, 0.40, 0.50):
        for std in ("SP23_app", "SP_2023_2026", "MSCI"):
            v = Variante("g", standard=std, seuil_dette=s)
            n = [int((Me.evaluer(d, v)["statut"] == "conforme").sum()) for d in revues]
            grille.append({"standard": std, "seuil_dette": s, "conformes_moyen": float(np.mean(n)),
                           "conformes_dernier": n[-1], "revues_5plus": int(sum(x >= 5 for x in n))})
    grille = pd.DataFrame(grille)
    ecrire(grille, "t9_grille_seuils")
    for _, x in grille.iterrows():
        note(f"grille_{x['standard']}_{int(round(x['seuil_dette'] * 100))}", x["conformes_moyen"])

    # --- revenus non conformes et purification (exploratoire) ---
    ev = Me.evaluer(dern, Variante("p", partiel=True, age_max=36))
    pur = ev[["ticker", "statut", "revenus"]].dropna(subset=["revenus"])
    ecrire(pur, "t10_revenus")
    note("revenus_lus_n", len(pur))
    note("revenus_admis_n", int((ev["statut"] != "exclu").sum()))
    if len(pur):
        note("revenus_median", float(pur["revenus"].median()))
        note("revenus_max", float(pur["revenus"].max()))

    # --- sous-périodes (base, 3 titres) ---
    sp = []
    for mn in (5, 3):
        for nom in ("base", "std_SP_2023_2026", "std_SP26", "std_AAOIFI"):
            r = res_par[(mn, 24, nom)]
            if not r.compositions:
                continue
            ri, rm = mensuels(r.total), mensuels(marche)
            ri, rm = ri.align(rm, join="inner")
            for lib, masque in [("avant_2023", ri.index <= "2022-12-31"), ("depuis_2023", ri.index > "2022-12-31")]:
                if masque.sum() >= 6:
                    sp.append({"min_titres": mn, "variante": nom, "periode": lib, "mois": int(masque.sum()),
                               "ecart_an": float((ri[masque] - rm[masque]).mean() * 12),
                               "rapport_volatilites": float(ri[masque].std() / rm[masque].std())})
    ecrire(pd.DataFrame(sp), "t11_sous_periodes")

    # --- composition actuelle (dernière revue) de la base et des standards en vigueur, 3 titres ---
    compo = []
    for mn in (5, 3):
        for nom in ("base", "std_SP26", "std_DJIM26", "std_AAOIFI", "std_SP_2023_2026"):
            r = res_par[(mn, 24, nom)]
            if r.compositions:
                d, w = r.compositions[-1]
                compo += [{"min_titres": mn, "variante": nom, "date": d.strftime("%Y-%m-%d"), "ticker": t,
                           "nom": D.societes()["nom"].get(t, t), "poids": float(x)} for t, x in w.items()]
    ecrire(pd.DataFrame(compo), "t12_compositions")

    # --- chiffres complémentaires cités dans l'article ---
    for f in ("T", "S", "A"):
        x = ligne(3, 24, f"freq_{f}")
        for k in ("rotation_an", "rendement_an", "volatilite", "perte_max", "revues"):
            note(f"freq_{f}_{k}", x[k])
    for nom in ("std_SP26", "sp26_tampon", "sp26_partiel", "partiel", "pond_cap_None", "strict"):
        x = ligne(3, 24, nom)
        if pd.notna(x["debut"]):
            for k in ("rotation_an", "titres_moyen", "rendement_an", "volatilite", "n_effectif", "poids_max", "debut"):
                note(f"var_{nom}_{k}", x[k])
    v26 = Variante("x", standard="SP26")
    l26 = [set(Me.evaluer(d, v26).query("statut == 'conforme'")["ticker"]) for d in revues]
    chg = pd.Series([len(a ^ b) for a, b in zip(l26[:-1], l26[1:])], index=[d.month for d in revues[1:]])
    par_mois = chg.groupby(level=0).sum()
    note("sp26_changements_total", int(par_mois.sum()))
    note("sp26_changements_mars_juin", int(par_mois.get(3, 0) + par_mois.get(6, 0)))
    note("sp26_part_mars_juin", float((par_mois.get(3, 0) + par_mois.get(6, 0)) / par_mois.sum()))
    tj = pd.read_csv(SORTIE / "t2_jaccard_24.csv")
    for _, x in tj.iterrows():
        note(f"jaccard_{x['a']}_{x['b']}", x["jaccard"])
    capi, actif = {"SP23", "SP23_app", "SP_2023_2026", "SP26", "DJIM26", "AAOIFI"}, {"MSCI", "FTSE"}
    croise = tj[(tj["a"].isin(capi) & tj["b"].isin(actif)) | (tj["a"].isin(actif) & tj["b"].isin(capi))]
    note("jaccard_croise_moyen", float(croise["jaccard"].mean()))
    note("seances_n", len(D.seances()))

    # --- standards ajoutés après les résultats (exploratoire) : DJIM avant mars 2023, Bursa Malaysia ---
    expl = []
    for s in Me.EXPLORATOIRES:
        v = Variante(s, standard=s)
        lst = {d: set(Me.evaluer(d, v).query("statut == 'conforme'")["ticker"]) for d in revues}
        n = [len(lst[d]) for d in revues]
        ligne_e = {"standard": s, "conformes_moyen": float(np.mean(n)), "conformes_dernier": n[-1],
                   "revues_5plus": int(sum(x >= 5 for x in n)), "liste_derniere": ", ".join(sorted(lst[revues[-1]]))}
        for o in Me.ORDRE:
            js = [jaccard(lst[d], listes[(24, o, d)]) for d in revues if lst[d] and listes[(24, o, d)]]
            ligne_e[f"jaccard_{o}"] = float(np.mean(js)) if js else np.nan
        expl.append(ligne_e)
        note(f"expl_conformes_moyen_{s}", ligne_e["conformes_moyen"])
        note(f"expl_conformes_dernier_{s}", ligne_e["conformes_dernier"])
        note(f"expl_revues_5plus_{s}", ligne_e["revues_5plus"])
    ecrire(pd.DataFrame(expl), "t13_standards_exploratoires")

    # --- analyses exploratoires du 01/01/2027 : combinaisons, activités, purification, BRVM Composite ---
    import combinaisons
    combinaisons.executer(note, ecrire, tests_performance)

    # --- paramètres figés et contrôle ---
    note("seuil_revenus", Me.SEUIL_REVENUS)
    note("n_bootstrap", N_BOOT)
    note("bloc_moyen", BLOC)
    note("variantes_n", int(t5["variante"].nunique()))
    note("n_chiffres", len(CHIFFRES) + 1)
    with open(SORTIE / "chiffres.json", "w", encoding="utf-8") as f:
        json.dump(CHIFFRES, f, ensure_ascii=False, indent=1, default=str)
    try:
        import figures
        figures.toutes()
    except Exception as e:  # les chiffres restent écrits
        print("figures :", e)
    print(f"{len(CHIFFRES)} chiffres, {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
