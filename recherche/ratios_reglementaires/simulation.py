"""Moteur de simulation des ratios d'un fonds : prix (simulation historique filtrée ou gaussienne), flux de
souscriptions et de rachats, paiement des rachats, régularisation des dépassements sous contrainte de
liquidité, et constat des ratios à chaque clôture.

Conventions (``02_hypotheses.md``) :
- une séance : variation des prix, arrivée des créances (parts de fonds rachetées), exécution des ordres
  décidés à la clôture précédente (J+1) dans la limite de liquidité, flux du jour de valeur liquidative,
  constat des ratios, décision des ordres du lendemain ;
- rachats payés par les liquidités d'abord (« waterfall ») ou au prorata ; le manque est emprunté et
  remboursé par les ventes suivantes, par groupes d'actifs dans l'ordre (actions, obligations, parts) ;
- après un dépassement d'un seuil par ligne, la ligne est vendue jusqu'à sa cible ;
- ratios constatés sur l'actif brut (titres, liquidités, créances), l'emprunt sur l'actif net.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

LAMBDA = 0.94          # moyenne mobile exponentielle des variances (RiskMetrics)
LIMITE_JOUR = 0.075    # variation maximale d'un cours en une séance (BRVM)
JOURS_VL = 5           # valeur liquidative hebdomadaire
FENETRE_PERF = 20      # performance qui guide les flux : 20 séances


# ---------------------------------------------------------------------------
# Prix
# ---------------------------------------------------------------------------

def volatilites(r: np.ndarray, lam: float = LAMBDA) -> np.ndarray:
    """Volatilité prévue de chaque séance (moyenne mobile exponentielle, causale) ; plancher : la moitié de
    la médiane de la volatilité du titre sur la fenêtre (titres longtemps sans échange). Renvoie un tableau
    de taille (n_seances + 1, n_titres) : la dernière ligne est la prévision du lendemain."""
    t, n = r.shape
    s2 = np.empty((t + 1, n))
    s2[0] = np.maximum(np.mean(r[:20] ** 2, axis=0), 1e-8)
    for k in range(t):
        s2[k + 1] = lam * s2[k] + (1 - lam) * r[k] ** 2
    sig = np.sqrt(s2)
    plancher = 0.5 * np.median(sig, axis=0)
    return np.maximum(sig, np.maximum(plancher, 1e-4))


def simuler_fhs(r_fen: np.ndarray, v_fen: np.ndarray, n_traj: int, h: int, rng: np.random.Generator,
                lam: float = LAMBDA, tronquer: bool = True) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Simulation historique filtrée (Barone-Adesi et al., 1999) : (rendements, valeurs échangées, dates
    tirées), de formes (n_traj, h, n), (n_traj, h, n), (n_traj, h). Chaque séance simulée tire une date de
    la fenêtre et le vecteur entier des résidus de tous les titres à cette date, et sa valeur échangée."""
    sig = volatilites(r_fen, lam)
    z = r_fen / sig[:-1]
    idx = rng.integers(0, len(r_fen), size=(n_traj, h))
    zz = z[idx]
    out = np.empty_like(zz)
    s2 = np.repeat(sig[-1][None, :] ** 2, n_traj, axis=0)
    plancher = (0.5 * np.median(sig, axis=0)) ** 2
    for k in range(h):
        x = np.sqrt(s2) * zz[:, k, :]
        if tronquer:
            x = np.clip(x, -LIMITE_JOUR, LIMITE_JOUR)
        out[:, k, :] = x
        s2 = np.maximum(lam * s2 + (1 - lam) * x ** 2, plancher)
    return out, v_fen[idx], idx


def simuler_gauss(r_fen: np.ndarray, n_traj: int, h: int, rng: np.random.Generator) -> np.ndarray:
    """Rendements gaussiens indépendants, covariance de la fenêtre, sans troncature."""
    cov = np.cov(r_fen, rowvar=False)
    mu = np.zeros(r_fen.shape[1])
    return rng.multivariate_normal(mu, cov, size=(n_traj, h), method="eigh")


# ---------------------------------------------------------------------------
# Fonds
# ---------------------------------------------------------------------------

@dataclass
class Flux:
    beta_moins: float = 0.41          # flux mensuel par point de performance mensuelle négative
    beta_plus: float = 0.83           # ... positive
    ecart_mensuel: float = 0.05       # écart-type mensuel de la composante aléatoire
    ddl: float = 3.0                  # loi de Student
    choc_initial: float = 0.0         # rachat ponctuel à la première valeur liquidative (part de l'actif net)
    plafond: float | None = None      # plafonnement des rachats d'une semaine (part de l'actif net)


@dataclass
class Fonds:
    """Description d'un fonds pour la simulation. ``groupes`` : numéro d'ordre de vente de chaque actif."""
    valeurs: np.ndarray                     # positions initiales en FCFA, (n,)
    liquidites: float                       # FCFA
    cibles: np.ndarray                      # poids cibles (actif brut), (n,)
    cible_liquidites: float
    limites: np.ndarray                     # seuil par ligne, (n,)
    marges: np.ndarray                      # cible de régularisation = cible (n,)
    dans_cumul: np.ndarray                  # lignes soumises à R2, (n,) bool
    groupes: np.ndarray                     # ordre de vente, (n,) int
    part_max: np.ndarray                    # vente max par séance en part de la ligne (inf sinon), (n,)
    delai: np.ndarray                       # délai de règlement d'une vente (séances), (n,) int
    seuils: dict = field(default_factory=dict)


@dataclass
class Resultat:
    premier_ligne: np.ndarray       # (P, n) première séance de dépassement de la ligne (-1 sinon)
    premier_cumul: np.ndarray       # (P,) R2
    premier_depot: np.ndarray       # (P,) R3
    premier_emprunt: np.ndarray     # (P,) R4
    delai_regul: np.ndarray         # (P,) délai de retour sous les seuils par ligne après le premier dépassement
    regul_atteinte: np.ndarray      # (P,) bool
    flux_cumule: np.ndarray         # (P,) somme des flux nets sur l'horizon compté (part de l'actif net)
    rendement: np.ndarray           # (P,) rendement de la part sur l'horizon compté
    poids_max: np.ndarray           # (P, n) poids maximal de chaque ligne sur l'horizon compté

    def premier(self) -> np.ndarray:
        """Première séance où au moins un ratio est dépassé (-1 sinon)."""
        tout = np.column_stack([self.premier_ligne, self.premier_cumul, self.premier_depot, self.premier_emprunt])
        tout = np.where(tout < 0, 10 ** 6, tout)
        m = tout.min(axis=1)
        return np.where(m >= 10 ** 6, -1, m)


def _premier(etat: np.ndarray, dessus: np.ndarray, k: int) -> None:
    neuf = (etat < 0) & dessus
    etat[neuf] = k


def simuler_fonds(f: Fonds, r: np.ndarray, liq: np.ndarray | None, flux: Flux | None, rng: np.random.Generator,
                  h_compte: int, passif: bool = False, regulariser: bool = True, paiement: str = "waterfall"
                  ) -> Resultat:
    """Simule le fonds sur ``r`` (P, T, n). ``liq`` (P, T, n) : montant maximal négociable par séance en FCFA
    (None : seule ``part_max`` limite). ``passif`` : aucune opération, aucun flux (portefeuille laissé à
    lui-même). Les dépassements sont comptés sur les ``h_compte`` premières séances ; les trajectoires vont
    jusqu'à T pour mesurer le délai de régularisation."""
    P, T, n = r.shape
    h = np.repeat(f.valeurs[None, :].astype(float), P, axis=0)
    c = np.full(P, float(f.liquidites))
    d = np.zeros(P)
    creances = np.zeros((P, T + 10))
    actif0 = h.sum(1) + c
    part = np.ones((P, T + 1))                       # valeur de la part, base 1
    vente_regul = np.zeros((P, n))
    besoin = np.zeros(P)
    achat = np.zeros(P)
    groupes = sorted(set(int(g) for g in f.groupes))
    prem_l = -np.ones((P, n), dtype=int)
    prem_c, prem_d, prem_e = (-np.ones(P, dtype=int) for _ in range(3))
    debut_regul = -np.ones(P, dtype=int)
    fin_regul = -np.ones(P, dtype=int)
    flux_cum = np.zeros(P)
    pmax = np.zeros((P, n))
    nav_veille = actif0.copy()
    if flux is not None:
        sigma_sem = flux.ecart_mensuel / np.sqrt(4.0)
        echelle_t = np.sqrt((flux.ddl - 2) / flux.ddl)
    for k in range(T):
        h *= 1.0 + r[:, k, :]
        if not passif:
            arrivee = creances[:, k]
            remb = np.minimum(arrivee, d)
            d -= remb
            c += arrivee - remb
            # --- exécution des ordres décidés à la clôture précédente ---
            cap = np.where(np.isfinite(f.part_max)[None, :], np.where(np.isfinite(f.part_max), f.part_max, 0.0)[None, :] * h, np.inf)
            if liq is not None:
                cap = np.minimum(cap, liq[:, k, :])
            cap = np.maximum(cap, 0.0)
            vendu = np.minimum(np.minimum(vente_regul, cap), h)
            cap -= vendu
            reste = besoin.copy()
            for g in groupes:
                m = f.groupes == g
                hg = np.where(m[None, :], h - vendu, 0.0)
                tot = hg.sum(1)
                alloc = np.where(tot[:, None] > 0, hg * (reste / np.where(tot > 0, tot, 1.0))[:, None], 0.0)
                x = np.minimum(alloc, cap)
                vendu += x
                cap -= x
                reste = np.maximum(reste - x.sum(1), 0.0)
            h -= vendu
            produit_immediat = (vendu * (f.delai[None, :] == 0)).sum(1)
            for lag in set(int(x) for x in f.delai if x > 0):
                m = f.delai == lag
                creances[:, min(k + lag, T + 9)] += (vendu * m[None, :]).sum(1)
            remb = np.minimum(produit_immediat, d)
            d -= remb
            c += produit_immediat - remb
            # achats : liquidités au-delà de la cible, sans emprunt
            a = np.minimum(achat, c) * (d <= 0)
            wa = np.where(h.sum(1, keepdims=True) >= 0, f.cibles[None, :], 0.0)
            alloc = a[:, None] * wa / wa.sum()
            x = np.minimum(alloc, cap)
            h += x
            c -= x.sum(1)
        actif_net = h.sum(1) + c + creances[:, k + 1:].sum(1) - d
        part[:, k + 1] = part[:, k] * np.where(nav_veille > 0, actif_net / nav_veille, 1.0)
        # --- flux du jour de valeur liquidative ---
        if flux is not None and not passif and (k % JOURS_VL == JOURS_VL - 1 or (k == 0 and flux.choc_initial)):
            fl = np.zeros(P)
            if k % JOURS_VL == JOURS_VL - 1:
                perf = part[:, k + 1] / part[:, max(k + 1 - FENETRE_PERF, 0)] - 1
                eps = rng.standard_t(flux.ddl, size=P) * echelle_t
                fl = (flux.beta_moins * np.minimum(perf, 0) + flux.beta_plus * np.maximum(perf, 0)) / 4 + sigma_sem * eps
            if k == 0 and flux.choc_initial:
                fl = fl - flux.choc_initial
            if flux.plafond is not None:
                fl = np.maximum(fl, -flux.plafond)
            montant = fl * actif_net
            flux_cum += np.where(k < h_compte, fl, 0.0)
            entree = np.maximum(montant, 0.0)
            sortie = np.maximum(-montant, 0.0)
            c += entree
            if paiement == "prorata":
                part_liq = np.where(h.sum(1) + c > 0, c / (h.sum(1) + c), 1.0)
                de_liq = np.minimum(sortie * part_liq, c)
            else:
                de_liq = np.minimum(sortie, c)
            c -= de_liq
            d += sortie - de_liq
            actif_net = h.sum(1) + c + creances[:, k + 1:].sum(1) - d
        nav_veille = actif_net.copy()
        # --- constat des ratios ---
        brut = h.sum(1) + c + creances[:, k + 1:].sum(1)
        brut = np.where(brut > 0, brut, 1.0)
        w = h / brut[:, None]
        dessus = w > f.limites[None, :] + 1e-12
        cumul = np.where(f.dans_cumul[None, :] & (w > f.seuils.get("cumul_seuil", 0.15)), w, 0.0).sum(1)
        dessus_c = cumul > f.seuils.get("cumul", 0.50) + 1e-12
        dessus_d = c / brut > f.seuils.get("depot", 0.20) + 1e-12
        dessus_e = d / np.where(actif_net > 0, actif_net, 1.0) > f.seuils.get("emprunt", 0.10) + 1e-12
        if k < h_compte:
            for i in range(n):
                _premier(prem_l[:, i], dessus[:, i], k)
            _premier(prem_c, dessus_c, k)
            _premier(prem_d, dessus_d, k)
            _premier(prem_e, dessus_e, k)
            pmax = np.maximum(pmax, w)
            # début d'un épisode de dépassement par ligne
            neuf = (debut_regul < 0) & dessus.any(1)
            debut_regul[neuf] = k
        fini = (debut_regul >= 0) & (fin_regul < 0) & ~dessus.any(1) & (debut_regul < k)
        fin_regul[fini] = k
        # --- ordres du lendemain ---
        if not passif:
            vente_regul = np.where(dessus & regulariser, np.maximum(h - f.marges[None, :] * brut[:, None], 0.0), 0.0)
            manque_liq = np.maximum(f.cible_liquidites * actif_net - c, 0.0)
            en_route = creances[:, k + 1:].sum(1)
            besoin = np.maximum(d + manque_liq - en_route, 0.0)
            achat = np.maximum(c - f.cible_liquidites * actif_net, 0.0) * (d <= 0)
    atteinte = fin_regul >= 0
    delai = np.where(debut_regul >= 0, np.where(atteinte, fin_regul - debut_regul, T - debut_regul), -1)
    return Resultat(prem_l, prem_c, prem_d, prem_e, delai, atteinte, flux_cum,
                    part[:, h_compte] - 1, pmax)
