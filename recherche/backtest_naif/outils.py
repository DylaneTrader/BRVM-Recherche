"""Règles de marché propres à l'étude, candidates à ``commun/`` (signalées dans le rapport) :

- ``cours_aberrants`` : allers-retours impossibles sous la limite de variation de ±7,5 % ;
- ``LIMITE``, ``SEUIL_LIMITE`` et ``limite_atteinte`` : séance à la limite de variation ;
- ``delai_reglement`` : cycle de règlement-livraison (J+3, puis J+2 depuis le 04/12/2025) ;
- ``FRAIS_BRVM``, ``FRAIS_DCBR`` : commissions publiées par la BRVM.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LIMITE = 0.075                      # limite de variation des actions par séance (hypothèse de travail)
SEUIL_LIMITE = 0.074                # limite atteinte à 0,1 point près
SEUIL_ABERRANT = 0.076              # au-delà de la limite, avec une marge de 0,1 point
PAS = 1.0                           # une variation d'un franc CFA au plus ne compte jamais
FRAIS_BRVM, FRAIS_DCBR = 0.002, 0.001
DATE_J2 = pd.Timestamp("2025-12-04")


def cours_aberrants(cloture: pd.Series, detachements: set) -> pd.Series:
    """True pour chaque cours aberrant d'une série de clôtures publiées (séances cotées seulement).

    Un cours k est aberrant s'il s'écarte de plus de 7,6 % et de plus d'un franc du cours précédent, hors
    détachement d'un dividende, et si l'une des deux cotations suivantes, par un mouvement de sens contraire
    lui aussi supérieur à 7,6 % et à un franc, ramène le cours à moins de 7,5 % du cours d'avant le saut :
    deux variations successives au-delà de la limite et de sens contraires sont impossibles. Les cours entre
    le saut et le retour sont marqués."""
    v = cloture.to_numpy(dtype=float)
    idx = cloture.index
    flag = np.zeros(len(v), dtype=bool)

    def saut(a: float, b: float) -> bool:
        return abs(b / a - 1) > SEUIL_ABERRANT and abs(b - a) > PAS

    for k in range(1, len(v) - 1):
        if flag[k] or not saut(v[k - 1], v[k]) or idx[k] in detachements:
            continue
        for j in (k + 1, k + 2):
            if j >= len(v):
                break
            if (saut(v[j - 1], v[j]) and np.sign(v[j] - v[j - 1]) != np.sign(v[k] - v[k - 1])
                    and abs(v[j] / v[k - 1] - 1) <= LIMITE):
                flag[k:j] = True
                break
    return pd.Series(flag, index=idx)


def limite_atteinte(cloture: np.ndarray, reference: np.ndarray, dividende: np.ndarray) -> np.ndarray:
    """+1 si la séance est à la limite haute, -1 à la limite basse, 0 sinon. Variation de la clôture sur le
    cours de référence (dernier cours coté), dividende détaché ce jour rajouté ; une variation d'un franc
    au plus n'est jamais une limite."""
    with np.errstate(invalid="ignore", divide="ignore"):
        var = (cloture + dividende) / reference - 1
        ecart = np.abs(cloture + dividende - reference)
    out = np.zeros_like(var)
    ok = np.isfinite(var) & (ecart > PAS)
    out[ok & (var >= SEUIL_LIMITE)] = 1
    out[ok & (var <= -SEUIL_LIMITE)] = -1
    return out


def delai_reglement(jour: pd.Timestamp) -> int:
    """Nombre de séances entre la négociation et le règlement-livraison."""
    return 2 if jour >= DATE_J2 else 3
