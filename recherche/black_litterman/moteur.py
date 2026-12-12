"""Moteur d'exécution réaliste, commun à toutes les stratégies (règles de 02_hypotheses.md).

À chaque décision (clôture de fin de mois), la stratégie donne des poids cibles. Les ordres sont passés sur
les cinq séances suivantes (J+1 à J+5), ventes avant achats ; un ordre ne s'exécute qu'une séance où le
titre a coté, au cours de clôture, dans la limite d'une part de la valeur échangée ce jour-là ; un achat est
impossible à la hausse maximale (+7,4 % ou plus), une vente à la baisse maximale ; le reste est annulé après
J+5. Frais proportionnels aux montants échangés ; dividendes nets versés en liquidités au détachement ;
liquidités non rémunérées ; fractions de titres admises.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

CAPITAL = 500e6
JOURS_EXECUTION = 5
PARTICIPATION = 0.20
LIMITE = 0.074
FRAIS = 0.01
BANDE = 0.02


@dataclass
class Marche:
    """Tableaux numpy alignés sur les séances (lignes) et les titres (colonnes)."""
    seances: pd.DatetimeIndex
    titres: list[str]
    cours: np.ndarray          # NaN sans cotation
    connu: np.ndarray          # dernier cours connu
    echange: np.ndarray        # bool
    valeur: np.ndarray         # valeur échangée (FCFA)
    dividende: np.ndarray      # dividende net par titre à la séance de détachement
    hausse_max: np.ndarray = field(init=False)
    baisse_max: np.ndarray = field(init=False)

    def __post_init__(self):
        veille = np.vstack([np.full((1, self.connu.shape[1]), np.nan), self.connu[:-1]])
        with np.errstate(invalid="ignore", divide="ignore"):
            var = self.cours / veille - 1
        self.hausse_max = np.nan_to_num(var, nan=0.0) >= LIMITE
        self.baisse_max = np.nan_to_num(var, nan=0.0) <= -LIMITE


@dataclass
class Resultat:
    valeur: pd.Series          # valeur du portefeuille à chaque séance
    frais: pd.Series           # frais payés à chaque séance
    echanges: pd.Series        # montant échangé (achats + ventes) à chaque séance
    poids: dict                # poids détenus après exécution, à chaque décision (date -> Series)
    titres_detenus: pd.Series  # nombre de lignes détenues à chaque décision
    execution: pd.DataFrame    # par décision : achats et ventes demandés et exécutés (FCFA), part en liquidités


def simuler(m: Marche, cibles: dict[int, pd.Series], mode: str = "C", frais: float = FRAIS,
            participation: float | None = PARTICIPATION, bande: float = BANDE) -> Resultat:
    """``cibles`` : indice de séance de décision -> poids cibles (index : titres). ``mode`` : C (complet) ou
    B (bande)."""
    n_s, n_t = m.cours.shape
    pos = {t: j for j, t in enumerate(m.titres)}
    actions = np.zeros(n_t)
    cash = CAPITAL
    ordres = np.zeros(n_t)
    fin_ordres = -1
    valeurs = np.full(n_s, np.nan)
    frais_j = np.zeros(n_s)
    ech_j = np.zeros(n_s)
    detenus = {}
    poids_apres = {}
    decisions = sorted(cibles)
    prochaine = {d: (decisions[i + 1] if i + 1 < len(decisions) else n_s) for i, d in enumerate(decisions)}
    k0 = decisions[0]
    derniere_decision = None
    suivi = {}
    for k in range(k0, n_s):
        cash += float(actions @ m.dividende[k])
        if k <= fin_ordres and np.any(ordres):
            ok = m.echange[k]
            px = m.cours[k]
            plafond = np.where(ok, participation * m.valeur[k] / np.where(ok, px, 1.0), 0.0) \
                if participation is not None else np.where(ok, np.inf, 0.0)
            # ventes
            v = (ordres < 0) & ok & ~m.baisse_max[k]
            if v.any():
                q = np.minimum(-ordres[v], plafond[v])
                q = np.minimum(q, actions[v])
                montant = q * px[v]
                actions[v] -= q
                ordres[v] += q
                suivi[derniere_decision]["ventes_executees"] += montant.sum()
                cash += montant.sum() * (1 - frais)
                frais_j[k] += montant.sum() * frais
                ech_j[k] += montant.sum()
            # achats, limités aux liquidités
            a = (ordres > 0) & ok & ~m.hausse_max[k]
            if a.any():
                q = np.minimum(ordres[a], plafond[a])
                cout = (q * px[a]).sum() * (1 + frais)
                if cout > cash:
                    q = q * max(cash, 0.0) / cout
                montant = q * px[a]
                actions[a] += q
                ordres[a] -= q
                suivi[derniere_decision]["achats_executes"] += montant.sum()
                cash -= montant.sum() * (1 + frais)
                frais_j[k] += montant.sum() * frais
                ech_j[k] += montant.sum()
        if k == fin_ordres and derniere_decision is not None:
            v_k = float(np.nansum(actions * m.connu[k]) + cash)
            suivi[derniere_decision]["liquidites_apres"] = cash / v_k
            poids_apres[m.seances[derniere_decision]] = pd.Series(actions * np.nan_to_num(m.connu[k]) / v_k,
                                                                  index=m.titres)
        valeur = float(np.nansum(actions * m.connu[k]) + cash)
        valeurs[k] = valeur
        if k in cibles:
            ordres[:] = 0.0
            w = np.zeros(n_t)
            for t, x in cibles[k].items():
                w[pos[t]] = x
            px = m.connu[k]
            actuel = np.nan_to_num(actions * px)
            delta = w * valeur - actuel
            if mode == "B":
                garder = (np.abs(delta) / valeur <= bande) & ~((w == 0) & (actions > 0))
                delta[garder] = 0.0
            elif mode != "C":
                raise ValueError(mode)
            with np.errstate(invalid="ignore", divide="ignore"):
                ordres = np.where(np.isfinite(px) & (px > 0), delta / px, 0.0)
            ordres[(w == 0) & (actions > 0)] = -actions[(w == 0) & (actions > 0)]
            suivi[k] = {"date": m.seances[k], "valeur": valeur, "liquidites_avant": cash / valeur,
                        "achats_demandes": float(np.nansum(np.where(ordres > 0, ordres * px, 0.0))),
                        "ventes_demandees": float(np.nansum(np.where(ordres < 0, -ordres * px, 0.0))),
                        "achats_executes": 0.0, "ventes_executees": 0.0, "liquidites_apres": np.nan}
            fin_ordres = min(k + JOURS_EXECUTION, prochaine[k] - 1, n_s - 1)
            detenus[m.seances[k]] = int((actuel > 0).sum())
            derniere_decision = k
    idx = m.seances
    ex = pd.DataFrame(list(suivi.values())).set_index("date") if suivi else pd.DataFrame()
    return Resultat(pd.Series(valeurs, idx), pd.Series(frais_j, idx), pd.Series(ech_j, idx), poids_apres,
                    pd.Series(detenus), ex)


def mensuels(res: Resultat, fins: pd.DatetimeIndex) -> pd.DataFrame:
    """Rendements mensuels nets et bruts (frais du mois rajoutés), rotation et frais du mois."""
    v = res.valeur.dropna()
    f = [d for d in fins if d >= v.index[0]]
    vm = v.reindex(f)
    r = vm.pct_change()
    periode = pd.Series(np.searchsorted(np.array(f), v.index, side="left"), index=v.index)
    frais_m = res.frais.reindex(v.index).groupby(periode.to_numpy()).sum()
    ech_m = res.echanges.reindex(v.index).groupby(periode.to_numpy()).sum()
    out = pd.DataFrame({"valeur": vm.to_numpy()}, index=f)
    out["net"] = r.to_numpy()
    fm = pd.Series(frais_m.reindex(range(len(f))).fillna(0.0).to_numpy(), index=f)
    em = pd.Series(ech_m.reindex(range(len(f))).fillna(0.0).to_numpy(), index=f)
    out["frais"] = fm / vm.shift(1)
    out["echanges"] = em / vm.shift(1)
    out["brut"] = out["net"] + out["frais"]
    return out.iloc[1:]
