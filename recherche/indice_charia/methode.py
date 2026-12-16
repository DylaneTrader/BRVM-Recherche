"""Filtres de conformité charia et construction des indices (réécrits pour l'étude, sans code d'application).

Standards (textes vérifiés le 16/12/2026, voir README) : chaque standard fixe un dénominateur et des ratios
plafonnés. Une variante (``Variante``) ajoute les choix de construction : traitement des titres non
évaluables, tampons, pondération, plafond, fréquence de revue, minimum de titres, activités.

Postes (millions de FCFA), lus dans le bilan retenu à la date de revue :
- dette = dettes financières (à défaut, part non courante + part courante) + trésorerie passif ;
- liquidités = trésorerie actif + titres de placement (0 s'ils ne sont pas lus) ;
- créances = créances clients ; total de l'actif ; capitaux propres ;
- revenus non conformes = revenus financiers / (chiffre d'affaires + revenus financiers), comptes annuels.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import lru_cache

import numpy as np
import pandas as pd

import donnees as D

SEUIL_REVENUS = 0.05
PART_REVENUS_PLAUSIBLE = 0.30      # revenus financiers au-delà de 30 % du chiffre d'affaires : ligne mal lue
ECHELLE_BILAN = 20                 # poste au-delà de 20 fois le chiffre d'affaires : unité mal lue
MIN_SEANCES = 120                  # capitalisation moyenne : au moins 120 séances

# ratio : (numérateur)
RATIOS = ("dette", "liquidites", "creances", "creances_liquidites")


@dataclass(frozen=True)
class Standard:
    code: str
    nom: str
    denominateur: str                       # cap, cm12, cm24, cm36, actif, cp
    seuils: tuple                           # ((ratio, seuil), ...)
    entree: tuple = ()                      # seuils d'entrée (MSCI), mêmes ratios


STANDARDS = {
    "SP23": Standard("SP23", "S&P Shariah avant septembre 2023", "cm36",
                     (("dette", .33), ("liquidites", .33), ("creances", .49))),
    "SP23_app": Standard("SP23_app", "S&P 2023, lecture de BRVM Analytics", "cm36",
                         (("dette", .33), ("liquidites", .33), ("creances_liquidites", .49))),
    "SP_2023_2026": Standard("SP_2023_2026", "S&P Shariah de septembre 2023 à septembre 2026", "cm36",
                             (("dette", .33),)),
    "SP26": Standard("SP26", "S&P Shariah depuis septembre 2026", "cm36", (("dette", .30), ("liquidites", .30))),
    "DJIM26": Standard("DJIM26", "Dow Jones Islamic Market depuis septembre 2026", "cm24",
                       (("dette", .30), ("liquidites", .30))),
    "MSCI": Standard("MSCI", "MSCI Islamic", "actif",
                     (("dette", 1 / 3), ("liquidites", 1 / 3), ("creances_liquidites", 1 / 3)),
                     entree=(("dette", .30), ("liquidites", .30), ("creances_liquidites", .30))),
    "FTSE": Standard("FTSE", "FTSE Yasaar Shariah", "actif",
                     (("dette", 1 / 3), ("liquidites", 1 / 3), ("creances_liquidites", .50))),
    "AAOIFI": Standard("AAOIFI", "AAOIFI, norme n° 21", "cap", (("dette", .30), ("liquidites", .30))),
}
ORDRE = list(STANDARDS)
# Ajoutés après les résultats, à la relecture de l'auteur (16/12/2026) : exploratoires, hors des hypothèses
STANDARDS.update({
    "DJIM_2023": Standard("DJIM_2023", "Dow Jones Islamic Market avant mars 2023", "cm24",
                          (("dette", .33), ("liquidites", .33), ("creances", .33))),
    "BURSA": Standard("BURSA", "Bursa Malaysia (Conseil charia de la SC)", "actif",
                      (("dette", .33), ("liquidites", .33))),
})
EXPLORATOIRES = ["DJIM_2023", "BURSA"]


@dataclass(frozen=True)
class Variante:
    nom: str
    standard: str = "SP23_app"
    denominateur: str | None = None         # remplace celui du standard
    seuil_dette: float | None = None        # grille exploratoire
    partiel: bool = False                   # évaluation partielle des titres incomplets
    tampon: str | None = None               # None, "sp" (2 points, 3 périodes), "msci" (entrée / maintien)
    ponderation: str = "cap"                # cap, flottant, egal
    plafond: float | None = 0.20
    frequence: str = "T"                    # T, S, A
    strict: bool = False                    # activités strictes
    min_titres: int = 5
    age_max: int = 24                       # mois depuis la clôture du bilan
    report_mois: int = 0                    # dates de publication estimées décalées
    revenus_obligatoires: bool = False
    sans: tuple = ()                        # titres retirés (robustesse)
    cap_source: str = "cours"               # cours, officielle
    debut: str = "2019-03-31"
    etiquette: str = ""
    groupe: str = ""

    def seuils(self) -> tuple:
        s = STANDARDS[self.standard].seuils
        if self.seuil_dette is not None:
            s = tuple((r, self.seuil_dette if r == "dette" else v) for r, v in s)
        return s

    def denom(self) -> str:
        return self.denominateur or STANDARDS[self.standard].denominateur


# ---------------------------------------------------------------------------
# Dates de revue
# ---------------------------------------------------------------------------
def dates_revue(frequence: str = "T", debut: str = "2019-03-31") -> list[pd.Timestamp]:
    s = D.seances()
    fins = pd.Series(s, index=s).groupby(s.to_period("Q")).max()
    mois = {"T": (3, 6, 9, 12), "S": (6, 12), "A": (6,)}[frequence]
    return [d for d in fins if d >= pd.Timestamp(debut) and d.month in mois and d < s[-1]]


# ---------------------------------------------------------------------------
# Capitalisations
# ---------------------------------------------------------------------------
def _cap(source: str) -> pd.DataFrame:
    return D.capitalisation_officielle() if source == "officielle" else D.capitalisation()


@lru_cache(maxsize=4096)
def denominateur_marche(date: pd.Timestamp, genre: str, source: str = "cours") -> pd.Series:
    """Capitalisation du jour ou moyenne sur 12, 24, 36 mois (millions de FCFA), par titre."""
    cap = _cap(source)
    c = cap[cap.index <= date]
    if genre == "cap":
        return c.iloc[-1]
    mois = int(genre[2:])
    f = c[c.index > date - pd.DateOffset(months=mois)]
    n = f.notna().sum()
    return f.mean().where(n >= MIN_SEANCES)


# ---------------------------------------------------------------------------
# Bilans publiés à une date
# ---------------------------------------------------------------------------
@lru_cache(maxsize=512)
def bilans_publies(date: pd.Timestamp, age_max: int = 24, report_mois: int = 0) -> pd.DataFrame:
    """Postes publiés au plus tard à ``date`` (une ligne par société, exercice, période), clôture de moins de
    ``age_max`` mois. Pour un poste lu dans plusieurs rapports : l'audité, sinon le plus récent publié."""
    p = D.postes(report_mois)
    p = p[(p["publiee"] <= date) & (p["cloture"] >= date - pd.DateOffset(months=age_max))]
    if p.empty:
        return pd.DataFrame()
    p = p.sort_values(["audite", "publiee"], ascending=[False, False])
    p = p.drop_duplicates(["ticker", "exercice", "periode", "indicateur"])
    v = p.pivot_table(index=["ticker", "exercice", "periode"], columns="indicateur", values="valeur",
                      aggfunc="first").reindex(columns=D.INDICATEURS)
    v["cloture"] = p.groupby(["ticker", "exercice", "periode"])["cloture"].first()
    return v.reset_index()


def _agreger(v: dict) -> dict:
    """Postes calculés d'une période (NaN si non lu), avec les contrôles d'échelle."""
    g = lambda k: v.get(k, np.nan)  # noqa: E731
    if np.isfinite(g("dettes_financieres")):
        dette = abs(g("dettes_financieres"))
    elif np.isfinite(g("dettes_fin_non_courantes")) or np.isfinite(g("dettes_fin_courantes")):
        dette = np.nansum([abs(g("dettes_fin_non_courantes")), abs(g("dettes_fin_courantes"))])
    else:
        dette = np.nan
    if np.isfinite(dette) and np.isfinite(g("tresorerie_passif")):
        dette += abs(g("tresorerie_passif"))
    liq = abs(g("tresorerie_actif")) + (abs(g("titres_placement")) if np.isfinite(g("titres_placement")) else 0.0) \
        if np.isfinite(g("tresorerie_actif")) else np.nan
    out = {"dette": dette, "liquidites": liq, "creances": abs(g("creances_clients")),
           "actif": abs(g("total_bilan")), "cp": g("capitaux_propres"), "ca": g("chiffre_affaires")}
    ca = out["ca"]
    if np.isfinite(ca) and ca > 0:
        for k in ("dette", "liquidites", "creances", "actif"):
            if np.isfinite(out[k]) and out[k] > ECHELLE_BILAN * ca:
                out[k] = np.nan
    out["creances_liquidites"] = out["creances"] + out["liquidites"]
    if not (np.isfinite(out["cp"]) and out["cp"] > 0):
        out["cp"] = np.nan
    return out


def _revenus(tab: pd.DataFrame, ticker: str, exercice: int, periode: str) -> float:
    """Revenus financiers / (chiffre d'affaires + revenus financiers), comptes annuels (d'un semestre : ceux de
    l'exercice précédent). NaN si non lus ou hors d'échelle."""
    ex = exercice if periode == "A" else exercice - 1
    a = tab[(tab["ticker"] == ticker) & (tab["exercice"] == ex) & (tab["periode"] == "A")]
    if a.empty:
        return np.nan
    ca, rf = a["chiffre_affaires"].iloc[0], a["revenus_financiers"].iloc[0]
    if not (np.isfinite(ca) and ca > 0 and np.isfinite(rf)) or abs(rf) > PART_REVENUS_PLAUSIBLE * ca:
        return np.nan
    return abs(rf) / (ca + abs(rf))


def besoins(seuils: tuple, denom: str) -> set:
    b = {r for r, _ in seuils}
    b |= {"creances", "liquidites"} if "creances_liquidites" in b else set()
    b.discard("creances_liquidites")
    if denom in ("actif", "cp"):
        b.add(denom)
    return b


# ---------------------------------------------------------------------------
# Évaluation à une date
# ---------------------------------------------------------------------------
def evaluer(date: pd.Timestamp, v: Variante) -> pd.DataFrame:
    """Une ligne par titre : statut (exclu, non_evaluable, non_conforme, conforme), ratios, revenus, bilan retenu."""
    cle = (v.standard, v.denominateur, v.seuil_dette, v.partiel, v.strict, v.age_max, v.report_mois,
           v.revenus_obligatoires, v.sans, v.cap_source)
    return _evaluer(date, cle).copy()


@lru_cache(maxsize=20000)
def _evaluer(date: pd.Timestamp, cle: tuple) -> pd.DataFrame:
    v = Variante("cache", **dict(zip(("standard", "denominateur", "seuil_dette", "partiel", "strict", "age_max",
                                      "report_mois", "revenus_obligatoires", "sans", "cap_source"), cle)))
    act = D.activites()
    tab = bilans_publies(date, v.age_max, v.report_mois)
    seuils = v.seuils()
    denom = v.denom()
    req = besoins(seuils, denom)
    dm = denominateur_marche(date, denom, v.cap_source) if denom not in ("actif", "cp") else None
    px = D.cours()
    lignes = []
    for t in px.columns:
        if t in v.sans or not np.isfinite(px.at[date, t]):
            continue
        a = act.loc[t] if t in act.index else None
        exclu = a is None or a["statut"] == "exclu" or (v.strict and t == "ABJC.ci")
        lig = {"ticker": t, "statut": "exclu" if exclu else None, "exercice": None, "periode": None}
        if exclu:
            lignes.append(lig)
            continue
        candidats = tab[tab["ticker"] == t].sort_values("cloture", ascending=False) if len(tab) else tab
        retenu, postes_ = None, None
        for _, r in candidats.iterrows():
            ag = _agreger(r.to_dict())
            ok = all(np.isfinite(ag[k]) for k in req) if not v.partiel else np.isfinite(ag["dette"]) and \
                (denom not in ("actif", "cp") or np.isfinite(ag[denom]))
            if ok:
                retenu, postes_ = r, ag
                break
        if retenu is None:
            lig["statut"] = "non_evaluable"
            lignes.append(lig)
            continue
        base = postes_[denom] if denom in ("actif", "cp") else dm.get(t, np.nan)
        lig.update(exercice=int(retenu["exercice"]), periode=retenu["periode"], denominateur=base)
        if not (np.isfinite(base) and base > 0):
            lig["statut"] = "non_evaluable"
            lignes.append(lig)
            continue
        for r_, s in seuils:
            lig[r_] = postes_[r_] / base if np.isfinite(postes_[r_]) else np.nan
        lig["revenus"] = _revenus(tab, t, int(retenu["exercice"]), retenu["periode"])
        vals = [(lig[r_], s) for r_, s in seuils]
        depasse = any(np.isfinite(x) and x >= s for x, s in vals)
        rev_ko = np.isfinite(lig["revenus"]) and lig["revenus"] >= SEUIL_REVENUS
        if depasse or rev_ko:
            lig["statut"] = "non_conforme"
        elif v.revenus_obligatoires and not np.isfinite(lig["revenus"]):
            lig["statut"] = "non_evaluable"
        else:
            lig["statut"] = "conforme"
        lignes.append(lig)
    return pd.DataFrame(lignes)


def ratios_bruts(date: pd.Timestamp) -> pd.DataFrame:
    """Ratio de dette rapporté à la capitalisation moyenne 36 mois et au total de l'actif, même bilan (H3)."""
    tab = bilans_publies(date)
    cm = denominateur_marche(date, "cm36")
    act = D.activites()
    out = []
    for t, g in tab.groupby("ticker"):
        if t not in act.index or act.at[t, "statut"] == "exclu":
            continue
        for _, r in g.sort_values("cloture", ascending=False).iterrows():
            ag = _agreger(r.to_dict())
            if np.isfinite(ag["dette"]) and np.isfinite(ag["actif"]):
                c = cm.get(t, np.nan)
                if np.isfinite(c) and c > 0:
                    out.append({"ticker": t, "dette_cm36": ag["dette"] / c, "dette_actif": ag["dette"] / ag["actif"]})
                break
    return pd.DataFrame(out)


# ---------------------------------------------------------------------------
# Tampons
# ---------------------------------------------------------------------------
def appliquer_tampon(ev: pd.DataFrame, v: Variante, etat: dict) -> pd.DataFrame:
    """Statut conforme après tampon. ``etat`` : {ticker: (conforme, compteur)} mis à jour.

    sp : un titre conforme dont un ratio dépasse reste conforme s'il est à moins de 2 points au-dessus du seuil,
    sort après trois dépassements consécutifs, ou tout de suite au-delà du tampon ; un titre non conforme
    redevient conforme après trois revues conformes. msci : seuils d'entrée pour un nouveau titre, seuils de
    maintien pour un titre déjà conforme."""
    seuils = v.seuils()
    entree = STANDARDS[v.standard].entree or seuils
    ev = ev.copy()
    premiere = not etat
    for i, r in ev.iterrows():
        t = r["ticker"]
        avant, n = etat.get(t, (False, 0))
        if r["statut"] in ("exclu", "non_evaluable") or (np.isfinite(r.get("revenus", np.nan))
                                                        and r["revenus"] >= SEUIL_REVENUS):
            etat[t] = (False, 0)
            if r["statut"] == "conforme":
                ev.at[i, "statut"] = "non_conforme"
            continue
        x = {k: r.get(k, np.nan) for k, _ in seuils}
        passe = lambda ss, marge=0.0: all(not np.isfinite(x[k]) or x[k] < s + marge for k, s in ss)  # noqa: E731
        if v.tampon == "msci":
            ok = passe(seuils) if avant else passe(entree)
            etat[t] = (ok, 0)
        else:
            if premiere:                                    # première revue : statut brut
                ok, n2 = passe(seuils), 0
            elif avant:
                if not passe(seuils, 0.02):
                    ok, n2 = False, 0
                elif not passe(seuils):
                    n2 = n + 1
                    ok = n2 < 3
                    n2 = n2 if ok else 0
                else:
                    ok, n2 = True, 0
            else:
                if passe(seuils):
                    n2 = n + 1
                    ok = n2 >= 3
                    n2 = 0 if ok else n2
                else:
                    ok, n2 = False, 0
            etat[t] = (ok, n2)
        ev.at[i, "statut"] = "conforme" if etat[t][0] else "non_conforme"
    return ev


# ---------------------------------------------------------------------------
# Pondération
# ---------------------------------------------------------------------------
def plafonner(poids: pd.Series, plafond: float | None) -> pd.Series:
    w = poids.clip(lower=0)
    w = w / w.sum()
    if plafond is None:
        return w
    if len(w) * plafond < 1:
        return pd.Series(1 / len(w), index=w.index)
    for _ in range(200):
        haut = w > plafond + 1e-12
        if not haut.any():
            break
        surplus = (w[haut] - plafond).sum()
        w[haut] = plafond
        libres = w < plafond - 1e-12
        w[libres] += surplus * w[libres] / w[libres].sum()
    return w


def poids(titres: list, date: pd.Timestamp, v: Variante) -> pd.Series:
    cap = _cap(v.cap_source).loc[date, titres].astype(float)
    if v.ponderation == "egal":
        base = pd.Series(1.0, index=titres)
    elif v.ponderation == "flottant":
        base = cap * D.societes()["flottant"].reindex(titres).fillna(1.0)
    else:
        base = cap
    return plafonner(base, v.plafond)


# ---------------------------------------------------------------------------
# Indice
# ---------------------------------------------------------------------------
@dataclass
class Resultat:
    variante: Variante
    prix: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    total: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    compositions: list = field(default_factory=list)       # (date, poids)
    statuts: pd.DataFrame = field(default_factory=pd.DataFrame)
    rotation: list = field(default_factory=list)            # (date, rotation simple)
    gardee: int = 0                                         # revues où la composition précédente est gardée


def _niveaux(panel: pd.DataFrame, compositions: list, fin: pd.Timestamp) -> pd.Series:
    morceaux, niveau = [], 100.0
    for i, (d, w) in enumerate(compositions):
        f = compositions[i + 1][0] if i + 1 < len(compositions) else fin
        p = panel.loc[d:f, w.index]
        rel = p / p.iloc[0]
        s = niveau * (rel * w).sum(axis=1)
        if morceaux:
            s = s.iloc[1:]
        morceaux.append(s)
        niveau = float(s.iloc[-1])
    return pd.concat(morceaux) if morceaux else pd.Series(dtype=float)


def construire(v: Variante, univers: str = "charia") -> Resultat:
    """Indice d'une variante. ``univers`` : charia ; marche (tous les titres) ; admis (filtre d'activités seul)."""
    res = Resultat(v)
    px, tr = D.cours(), D.rendement_total()
    revues = dates_revue(v.frequence, v.debut)
    etat: dict = {}
    statuts = []
    for d in revues:
        if univers == "marche":
            elig = [t for t in px.columns if np.isfinite(px.at[d, t]) and t not in v.sans]
        elif univers == "admis":
            ev = evaluer(d, replace(v, partiel=True))
            elig = ev.loc[ev["statut"] != "exclu", "ticker"].tolist()
        else:
            ev = evaluer(d, v)
            if v.tampon:
                ev = appliquer_tampon(ev, v, etat)
            ev["date"] = d
            statuts.append(ev)
            elig = ev.loc[ev["statut"] == "conforme", "ticker"].tolist()
        cap = _cap(v.cap_source)
        elig = [t for t in elig if np.isfinite(cap.at[d, t])]
        if len(elig) < v.min_titres:
            if not res.compositions:
                continue
            elig = [t for t in res.compositions[-1][1].index if np.isfinite(cap.at[d, t])]
            res.gardee += 1
        w = poids(elig, d, v)
        if res.compositions:
            dp, wp = res.compositions[-1]
            rel = px.loc[d, wp.index] / px.loc[dp, wp.index]
            derive = wp * rel / (wp * rel).sum()
            res.rotation.append((d, float((w.reindex(w.index.union(derive.index), fill_value=0)
                                           - derive.reindex(w.index.union(derive.index), fill_value=0)).abs().sum() / 2)))
        res.compositions.append((d, w))
    if res.compositions:
        res.prix = _niveaux(px, res.compositions, px.index[-1])
        res.total = _niveaux(tr, res.compositions, tr.index[-1])
    if statuts:
        res.statuts = pd.concat(statuts, ignore_index=True)
    return res
