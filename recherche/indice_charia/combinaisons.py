"""Analyses exploratoires du 01/01/2027 : combinaisons de paramètres, activités exclues, purification des
dividendes et comparaison au BRVM Composite.

Ajoutées après les hypothèses figées et après les résultats du 16/12/2026 : rien ici ne confirme ni ne rejette
une hypothèse. Mêmes données (source ``brvm_charia``), même code de filtrage et de construction (``methode.py``).

Critères de choix de la méthode, écrits avant le calcul de la grille et sans regarder la performance :

- C1, standard en vigueur : S&P 2026, DJIM 2026, MSCI, FTSE Yasaar, AAOIFI ou Bursa Malaysia (la règle S&P de
  2023 à 2026 et les versions plus anciennes ne s'appliquent plus) ;
- C2, fidélité au standard : le tampon et la fréquence de revue que le standard prévoit (tampon S&P pour S&P et
  DJIM, seuils d'entrée et de maintien pour MSCI, aucun tampon pour les autres, revue trimestrielle pour tous) ;
- C3, historique : indice calculable dès le 31/12/2022 au plus tard (au moins quatre ans), minimum de 5 titres ;
- C4, continuité : composition précédente gardée faute de titres à au plus 10 % des revues ;
- C5, diversification : nombre effectif de titres moyen d'au moins 4,5.

Parmi les variantes qui passent C1 à C5, l'ordre est : moins de postes de bilan demandés, puis plus de revues à
au moins 5 titres conformes, puis rotation la plus faible. La performance n'entre pas dans le choix.
"""
from __future__ import annotations

from dataclasses import replace
from itertools import product

import numpy as np
import pandas as pd

import donnees as D
import methode as Me
from methode import Variante

DEBUT_COMMUN = pd.Timestamp("2022-12-30")          # dernière séance de 2022 : fenêtre commune de la grille
DEBUT_REFERENCE = pd.Timestamp("2023-12-29")       # premier jour de l'indice de référence : fenêtre des comparaisons
STANDARDS_GRILLE = ["SP26", "DJIM26", "AAOIFI", "BURSA", "MSCI", "FTSE", "SP_2023_2026"]
EN_VIGUEUR = {"SP26", "DJIM26", "AAOIFI", "BURSA", "MSCI", "FTSE"}
TAMPON_STANDARD = {"SP26": "sp", "DJIM26": "sp", "MSCI": "msci"}
PONDERATIONS = [("cap", 0.20, "capitalisation plafonnée à 20 %"), ("cap", 0.10, "capitalisation plafonnée à 10 %"),
                ("cap", None, "capitalisation sans plafond"), ("flottant", 0.20, "flottant plafonné à 20 %"),
                ("egal", None, "parts égales")]
# postes de bilan demandés par standard (le cours est toujours demandé)
POSTES = {"SP26": 2, "DJIM26": 2, "AAOIFI": 2, "SP_2023_2026": 1, "BURSA": 3, "MSCI": 4, "FTSE": 4}
NOMS = {"SP26": "S&P 2026", "DJIM26": "DJIM 2026", "AAOIFI": "AAOIFI", "BURSA": "Bursa Malaysia", "MSCI": "MSCI",
        "FTSE": "FTSE Yasaar", "SP_2023_2026": "S&P 2023-2026"}
REFERENCE = Variante("ref", standard="SP26", tampon="sp", ponderation="cap", plafond=0.20, frequence="T",
                     min_titres=5, age_max=24)
ACTIVITES = [((), "filtre d'activités de l'étude"), (("ABJC.ci",), "sans Servair (boissons à bord)"),
             (("NEIC.ci",), "sans NEI-CEDA (édition)"), (("ABJC.ci", "NEIC.ci"), "sans Servair ni NEI-CEDA")]


# ---------------------------------------------------------------------------
# Mesures sur une fenêtre
# ---------------------------------------------------------------------------
def _mensuels(niveaux: pd.Series) -> pd.Series:
    m = niveaux.groupby([niveaux.index.year, niveaux.index.month]).last()
    m.index = pd.DatetimeIndex([pd.Timestamp(a, b, 1) + pd.offsets.MonthEnd(0) for a, b in m.index])
    return m.pct_change().dropna()


def _annualise(s: pd.Series) -> float:
    annees = (s.index[-1] - s.index[0]).days / 365.25
    return float(s.iloc[-1] / s.iloc[0]) ** (1 / annees) - 1 if annees > 0 else np.nan


def fenetre(total: pd.Series, prix: pd.Series, m0: pd.Series, brvmc: pd.Series, debut: pd.Timestamp) -> dict:
    """Performance et risque d'un indice sur [debut, fin], face au marché reconstitué M0 (rendement total) et au
    BRVM Composite (indice de prix publié)."""
    if total.empty or total.index[0] > debut:
        return {}
    t, p = total[total.index >= debut], prix[prix.index >= debut]
    m, b = m0[m0.index >= debut], brvmc[brvmc.index >= debut].dropna()
    ri, rm = _mensuels(t).align(_mensuels(m), join="inner")
    rp, rb = _mensuels(p).align(_mensuels(b), join="inner")
    ex = ri - rm
    te = float(ex.std(ddof=1) * np.sqrt(12))
    return {
        "mois": len(ri), "rendement_an": _annualise(t), "rendement_m0_an": _annualise(m),
        "ecart_m0_an": _annualise(t) - _annualise(m), "rendement_prix_an": _annualise(p),
        "rendement_brvmc_an": _annualise(b), "ecart_brvmc_an": _annualise(p) - _annualise(b),
        "volatilite": float(ri.std(ddof=1) * np.sqrt(12)), "volatilite_m0": float(rm.std(ddof=1) * np.sqrt(12)),
        "perte_max": float((t / t.cummax() - 1).min()), "perte_max_m0": float((m / m.cummax() - 1).min()),
        "beta": float(np.cov(ri, rm)[0, 1] / np.var(rm, ddof=1)), "correlation": float(np.corrcoef(ri, rm)[0, 1]),
        "correlation_brvmc": float(np.corrcoef(rp, rb)[0, 1]), "erreur_suivi": te,
        "ratio_information": float(ex.mean() * 12 / te) if te > 0 else np.nan,
    }


def structure(res: Me.Resultat, debut: pd.Timestamp | None = None) -> dict:
    """Univers, concentration et rotation, sur toute la vie de l'indice ou depuis ``debut``."""
    comp = [(d, w) for d, w in res.compositions if debut is None or d >= debut]
    if not comp:
        return {}
    d0 = comp[0][0]
    annees = (D.seances()[-1] - d0).days / 365.25
    rot = sum(r for d, r in res.rotation if d > d0)
    return {"titres_moyen": float(np.mean([len(w) for _, w in comp])),
            "n_effectif": float(np.mean([1 / float((w ** 2).sum()) for _, w in comp])),
            "poids_max": float(np.mean([w.max() for _, w in comp])),
            "rotation_an": rot / annees if annees > 0 else np.nan}


# ---------------------------------------------------------------------------
# Rendement total avec dividendes purifiés
# ---------------------------------------------------------------------------
def rendement_total_purifie(part: pd.Series) -> pd.DataFrame:
    """Comme ``D.rendement_total``, mais chaque dividende net est réduit de la part ``part[ticker]`` à reverser
    (purification des revenus non conformes)."""
    px = D.cours().copy()
    div = D.dividendes()
    for c in px.columns:
        x = px[c].to_numpy(dtype=float)
        dv = div[c].to_numpy(dtype=float) * (1 - float(part.get(c, 0.0)))
        facteur = np.ones(len(x))
        for k in np.flatnonzero(dv > 0):
            if k == 0 or not np.isfinite(x[k - 1]) or x[k - 1] <= 0:
                continue
            f = 1 - dv[k] / x[k - 1]
            if 0 < f < 1:
                facteur[:k] *= f
        px[c] = x * facteur
    return px


def _niveaux(panel: pd.DataFrame, compositions: list) -> pd.Series:
    return Me._niveaux(panel, compositions, panel.index[-1])


# ---------------------------------------------------------------------------
# Analyses
# ---------------------------------------------------------------------------
def grille() -> list[Variante]:
    vs = []
    for s, tp, (pd_, pl, lib), f, mn, age in product(STANDARDS_GRILLE, ("aucun", "standard"), PONDERATIONS,
                                                   ("T", "S"), (5, 3), (24, 36)):
        tampon = TAMPON_STANDARD.get(s) if tp == "standard" else None
        if tp == "standard" and tampon is None:
            continue                                    # pas de tampon prévu : même variante que « aucun »
        nom = f"{s}|{tampon or '-'}|{pd_}_{pl}|{f}|{mn}|{age}"
        vs.append(Variante(nom, standard=s, tampon=tampon, ponderation=pd_, plafond=pl, frequence=f,
                           min_titres=mn, age_max=age, etiquette=lib, groupe="grille"))
    return vs


def executer(note, ecrire, tests=None) -> None:
    """Calcule les tableaux t14 à t19 et leurs chiffres (préfixe ``x_``). ``tests`` : fonction de tests
    bootstrap de ``etude.py`` (rapport des variances, écart moyen), appliquée à l'indice de référence."""
    m0r = Me.construire(Variante("M0"), univers="marche")
    m0, m0p, brvmc = m0r.total, m0r.prix, D.brvmc()
    fin = D.seances()[-1]
    note("x_debut_commun", DEBUT_COMMUN)
    note("x_debut_reference", DEBUT_REFERENCE)
    note("x_fin", fin)

    # revues à au moins 5 titres conformes (statut brut, avant tampon), par standard et ancienneté
    revues = Me.dates_revue()
    couv = {}
    for s, age in product(STANDARDS_GRILLE, (24, 36)):
        v = Variante("c", standard=s, age_max=age)
        couv[(s, age)] = int(sum((Me.evaluer(d, v)["statut"] == "conforme").sum() >= 5 for d in revues))

    # --- t14 : grille des combinaisons ---
    lignes, resultats = [], {}
    for v in grille():
        r = Me.construire(v)
        resultats[v.nom] = r
        s, tp, pond, f, mn, age = v.nom.split("|")
        lig = {"variante": v.nom, "standard": s, "tampon": tp, "ponderation": pond, "ponderation_lib": v.etiquette,
               "frequence": f, "min_titres": int(mn), "age": int(age), "postes": POSTES[s],
               "revues_5plus": couv[(s, int(age))], "revues": len(r.compositions), "gardee": r.gardee,
               "debut": r.compositions[0][0].strftime("%Y-%m-%d") if r.compositions else None}
        lig.update({f"vie_{k}": x for k, x in structure(r).items()})
        lig.update(structure(r, DEBUT_COMMUN))
        lig.update(fenetre(r.total, r.prix, m0, brvmc, DEBUT_COMMUN))
        lignes.append(lig)
    t14 = pd.DataFrame(lignes)
    t14["part_gardee"] = t14["gardee"] / t14["revues"].where(t14["revues"] > 0)
    t14["c1_en_vigueur"] = t14["standard"].isin(EN_VIGUEUR)
    t14["c2_fidele"] = (t14["frequence"] == "T") & (t14["tampon"] == t14["standard"].map(TAMPON_STANDARD).fillna("-"))
    t14["c3_historique"] = (t14["min_titres"] == 5) & t14["debut"].notna() & \
        (pd.to_datetime(t14["debut"]) <= DEBUT_COMMUN)
    t14["c4_continuite"] = t14["part_gardee"] <= 0.10
    t14["c5_diversification"] = t14["vie_n_effectif"] >= 4.5
    t14["retenue"] = t14[["c1_en_vigueur", "c2_fidele", "c3_historique", "c4_continuite", "c5_diversification"]].all(axis=1)
    # sensibilité ajoutée après lecture de la grille (post hoc) : historique de trois ans au lieu de quatre, parce que
    # le tampon S&P retarde le départ des indices S&P 2026 et DJIM 2026 à décembre 2023
    t14["c3b_historique_3ans"] = (t14["min_titres"] == 5) & t14["debut"].notna() & \
        (pd.to_datetime(t14["debut"]) <= DEBUT_REFERENCE)
    t14["retenue_3ans"] = t14[["c1_en_vigueur", "c2_fidele", "c3b_historique_3ans", "c4_continuite",
                               "c5_diversification"]].all(axis=1)
    t14 = t14.sort_values(["retenue", "postes", "revues_5plus", "vie_rotation_an"], ascending=[False, True, False, True])
    t14["rang"] = np.where(t14["retenue"], np.arange(1, len(t14) + 1), np.nan)
    r3 = t14[t14["retenue_3ans"]].sort_values(["postes", "revues_5plus", "vie_rotation_an"], ascending=[True, False, True])
    ecrire(r3, "t14c_retenues_3ans")
    note("x_grille_retenues_3ans", len(r3))
    for i, (_, x) in enumerate(r3.head(8).iterrows(), 1):
        note(f"x_retenue3ans{i}_variante", x["variante"])
    ecrire(t14, "t14_grille_combinaisons")
    note("x_grille_n", len(t14))
    note("x_grille_calculables", int(t14["debut"].notna().sum()))
    note("x_grille_fenetre_commune", int(t14["mois"].notna().sum()))
    note("x_grille_retenues", int(t14["retenue"].sum()))
    for c in ("c1_en_vigueur", "c2_fidele", "c3_historique", "c4_continuite", "c5_diversification"):
        note(f"x_grille_{c}", int(t14[c].sum()))
    premiere = t14[t14["retenue"]].head(8)
    ecrire(premiere, "t14b_variantes_retenues")
    for i, (_, x) in enumerate(premiere.iterrows(), 1):
        note(f"x_retenue{i}_variante", x["variante"])

    # --- t15 : effets principaux sur la fenêtre commune (variantes calculables au 30/12/2022) ---
    g = t14[t14["mois"].notna()].copy()
    g["tampon_oui"] = np.where(g["tampon"] == "-", "sans tampon", "tampon du standard")
    effets = []
    for facteur in ("standard", "ponderation_lib", "tampon_oui", "frequence", "min_titres", "age"):
        moy = g.groupby(facteur)[["rendement_an", "volatilite", "perte_max", "erreur_suivi", "titres_moyen",
                                  "n_effectif", "rotation_an"]].mean()
        for niveau, x in moy.iterrows():
            effets.append({"facteur": facteur, "niveau": niveau, "variantes": int((g[facteur] == niveau).sum()), **x})
    effets = pd.DataFrame(effets)
    ecrire(effets, "t15_effets_principaux")
    amplitude = effets.groupby("facteur")[["rendement_an", "volatilite", "rotation_an", "n_effectif"]].agg(
        lambda x: x.max() - x.min())
    ecrire(amplitude.reset_index(), "t15b_amplitudes")
    note("x_effets_variantes", len(g))
    for f, x in amplitude.iterrows():
        for k in ("rendement_an", "volatilite", "rotation_an", "n_effectif"):
            note(f"x_amplitude_{f}_{k}", x[k])
    note("x_dispersion_rendement_min", float(g["rendement_an"].min()))
    note("x_dispersion_rendement_max", float(g["rendement_an"].max()))
    note("x_part_sous_m0", float((g["ecart_m0_an"] < 0).mean()))
    note("x_grille_m0_rendement_an", float(g["rendement_m0_an"].iloc[0]))
    note("x_grille_m0_volatilite", float(g["volatilite_m0"].iloc[0]))
    note("x_part_vol_sup_m0", float((g["volatilite"] > g["volatilite_m0"]).mean()))

    # --- t16 : filtre d'activités (référence S&P 2026 avec tampon) et décomposition M0 -> M1 -> charia ---
    m1 = Me.construire(Variante("M1"), univers="admis")
    act = []
    base_ref = {}
    for mn, age in ((5, 24), (3, 24), (5, 36)):
        for sans, lib in ACTIVITES:
            v = replace(REFERENCE, nom=f"act_{'_'.join(sans) or 'base'}_{mn}_{age}", sans=sans, min_titres=mn,
                        age_max=age, etiquette=lib)
            r = Me.construire(v)
            if not sans:
                base_ref[(mn, age)] = r
            act.append({"min_titres": mn, "age": age, "activites": lib, "exclus_en_plus": ", ".join(sans),
                        "debut": r.compositions[0][0].strftime("%Y-%m-%d") if r.compositions else None,
                        **structure(r, DEBUT_REFERENCE), **fenetre(r.total, r.prix, m0, brvmc, DEBUT_REFERENCE)})
    for nom, r in (("M1 : filtre d'activités seul", m1), ("M0 : tous les titres", m0r)):
        act.append({"min_titres": None, "age": None, "activites": nom, "exclus_en_plus": "",
                    "debut": r.compositions[0][0].strftime("%Y-%m-%d"), **structure(r, DEBUT_REFERENCE),
                    **fenetre(r.total, r.prix, m0, brvmc, DEBUT_REFERENCE)})
    t16 = pd.DataFrame(act)
    ecrire(t16, "t16_activites")
    for _, x in t16.iterrows():
        if x["activites"].startswith("M1"):
            cle = "m1"
        elif x["activites"].startswith("M0"):
            cle = "m0"
        else:
            cle = (f"{x['exclus_en_plus'].replace('.ci', '').replace(', ', '_') or 'base'}_"
                   f"{int(x['min_titres'])}_{int(x['age'])}")
        for k in ("rendement_an", "volatilite", "perte_max", "titres_moyen", "rotation_an", "ecart_m0_an",
                  "rendement_prix_an", "ecart_brvmc_an"):
            if k in x and pd.notna(x[k]):
                note(f"x_act_{cle}_{k}", x[k])

    # --- t17 : purification des dividendes (indice de référence) ---
    ref = base_ref[(5, 24)]
    assert ref.compositions[0][0] == DEBUT_REFERENCE, "la référence doit démarrer au début de la fenêtre des comparaisons"
    rev = ref.statuts.dropna(subset=["revenus"]).groupby("ticker")["revenus"].mean() \
        if "revenus" in ref.statuts else pd.Series(dtype=float)
    detenus = sorted({t for _, w in ref.compositions for t in w.index})
    pur = []
    brut = _niveaux(D.rendement_total(), ref.compositions)
    prix = _niveaux(D.cours(), ref.compositions)
    for scen, lib, inconnu in (("lue", "part lue, 0 si non lue", 0.0), ("plafond", "part lue, 5 % si non lue", 0.05),
                               ("cinq", "5 % pour tous (borne haute)", None)):
        part = pd.Series({t: (0.05 if inconnu is None else float(rev.get(t, inconnu))) for t in detenus})
        net = _niveaux(rendement_total_purifie(part), ref.compositions)
        debut = ref.compositions[0][0]
        pur.append({"scenario": scen, "hypothese": lib, "titres_detenus": len(detenus),
                    "titres_part_lue": int(sum(t in rev.index for t in detenus)),
                    "part_moyenne": float(part.mean()), "rendement_brut_an": _annualise(brut[brut.index >= debut]),
                    "rendement_purifie_an": _annualise(net[net.index >= debut]),
                    "rendement_prix_an": _annualise(prix[prix.index >= debut])})
    t17 = pd.DataFrame(pur)
    t17["cout_pb_an"] = (t17["rendement_brut_an"] - t17["rendement_purifie_an"]) * 1e4
    t17["rendement_dividendes_an"] = t17["rendement_brut_an"] - t17["rendement_prix_an"]
    ecrire(t17, "t17_purification")
    ecrire(rev.rename("part_revenus_non_conformes").reset_index(), "t17b_parts_lues")
    note("x_pur_debut", ref.compositions[0][0])
    note("x_pur_titres_detenus", len(detenus))
    for _, x in t17.iterrows():
        for k in ("cout_pb_an", "rendement_purifie_an", "part_moyenne", "titres_part_lue"):
            note(f"x_pur_{x['scenario']}_{k}", x[k])
    note("x_pur_rendement_brut_an", float(t17["rendement_brut_an"].iloc[0]))
    note("x_pur_rendement_dividendes_an", float(t17["rendement_dividendes_an"].iloc[0]))

    # --- t18 : rendements par année civile face au BRVM Composite ---
    choix = {"S&P 2026, tampon (référence)": ref, "S&P 2026, tampon, 3 titres": base_ref[(3, 24)],
             "S&P 2026, tampon, bilans 36 mois": base_ref[(5, 36)]}
    for s in ("DJIM26", "AAOIFI", "BURSA"):
        nom = f"{s}|{TAMPON_STANDARD.get(s, '-')}|cap_0.2|T|5|24"
        choix[f"{NOMS[s]}, variante fidèle"] = resultats[nom]
    premiere_3ans = t14[t14["retenue_3ans"]].sort_values(["postes", "revues_5plus", "vie_rotation_an"],
                                                         ascending=[True, False, True]).iloc[0]["variante"]
    choix["Première variante selon les critères"] = resultats[premiere_3ans]
    ans = []

    def par_an(s: pd.Series) -> pd.Series:
        fins = s.groupby(s.index.year).last()
        r = fins.pct_change()
        r.iloc[0] = fins.iloc[0] / s.iloc[0] - 1            # première année : depuis le début de la série
        return r

    series = {f"{k} (rendement total)": r.total for k, r in choix.items()}
    series.update({"M1 : filtre d'activités seul (rendement total)": m1.total,
                   "M0 : tous les titres (rendement total)": m0, "M0 : tous les titres (prix)": m0p,
                   "BRVM Composite (prix, publié)": brvmc[brvmc.index >= pd.Timestamp("2019-06-28")]})
    for k, s in series.items():
        if s.empty:
            continue
        r = par_an(s)
        ans.append({"serie": k, "debut": s.index[0].strftime("%Y-%m-%d"),
                    **{str(a): (float(x) if s.index[0].year < a else np.nan) for a, x in r.items()}})
    t18 = pd.DataFrame(ans)
    ecrire(t18, "t18_annees_civiles")
    for _, x in t18.iterrows():
        cle = {"S&P 2026, tampon (référence) (rendement total)": "ref", "BRVM Composite (prix, publié)": "brvmc",
               "M0 : tous les titres (rendement total)": "m0", "M1 : filtre d'activités seul (rendement total)": "m1",
               "Première variante selon les critères (rendement total)": "prem"}
        if x["serie"] in cle:
            for a in ("2023", "2024", "2025", "2026"):
                if a in x and pd.notna(x[a]):
                    note(f"x_an_{cle[x['serie']]}_{a}", x[a])
    comp = []
    for k, r in choix.items():
        comp.append({"indice": k, **structure(r, DEBUT_REFERENCE),
                     **fenetre(r.total, r.prix, m0, brvmc, DEBUT_REFERENCE)})
    t18b = pd.DataFrame(comp)
    ecrire(t18b, "t18b_comparaison")
    if tests is not None:
        tt = []
        for k, r in choix.items():
            ri = _mensuels(r.total[r.total.index >= DEBUT_REFERENCE])
            tt.append({"indice": k, **tests(ri, _mensuels(m0[m0.index >= DEBUT_REFERENCE]))})
        tt = pd.DataFrame(tt)
        ecrire(tt, "t18c_tests_exploratoires")
        for k in ("mois", "rapport_variances", "p_h4", "ecart_moyen_an", "ic_bas", "ic_haut", "p_h5"):
            note(f"x_ref_test_{k}", tt.iloc[0][k])
            note(f"x_prem_test_{k}", tt.iloc[-1][k])
    for i, cle in ((0, "ref"), (len(t18b) - 1, "prem")):
        x = t18b.iloc[i]
        for k in ("rendement_an", "rendement_m0_an", "ecart_m0_an", "rendement_prix_an", "rendement_brvmc_an",
                  "ecart_brvmc_an", "volatilite", "volatilite_m0", "perte_max", "perte_max_m0", "beta", "correlation",
                  "correlation_brvmc", "erreur_suivi", "ratio_information", "mois", "titres_moyen", "n_effectif",
                  "rotation_an"):
            note(f"x_{cle}_{k}", x[k])
    ecrire(pd.DataFrame({k: r.total for k, r in choix.items()} | {"M0": m0, "M1": m1.total, "BRVMC": brvmc})
           .loc[DEBUT_REFERENCE:], "series_comparaison", index=True)

    # --- t19 : composition de l'indice de référence à la dernière revue ---
    d, w = ref.compositions[-1]
    act_ = D.activites()
    t19 = pd.DataFrame({"ticker": w.index, "nom": [D.societes()["nom"].get(t, t) for t in w.index],
                        "activite": [act_.at[t, "activite"] if t in act_.index else "" for t in w.index],
                        "poids": w.to_numpy()}).sort_values("poids", ascending=False)
    t19.insert(0, "date", d.strftime("%Y-%m-%d"))
    ecrire(t19, "t19_composition_reference")
    note("x_ref_derniere_revue", d)
    note("x_ref_titres_dernier", len(w))
    note("x_ref_debut", ref.compositions[0][0])
