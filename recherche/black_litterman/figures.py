"""Figures de l'article (PNG 300 dpi, style de fear_greed/figures.py, nombres à la française)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

SORTIE = Path(__file__).resolve().parent / "sortie"
ENCRE, BLEU, BLEU_CLAIR, GRIS = "#1F2933", "#1F4E79", "#8DB3D9", "#8A94A6"
BLEU_MOYEN, ORANGE, VERT, ROUGE = "#4F81BD", "#D9822B", "#10B981", "#C0392B"
COULEURS = {"EW": ORANGE, "CAP": GRIS, "BL-N-M-C": ROUGE, "BL-E-0-C": BLEU_CLAIR, "BL-E-M-C": BLEU_MOYEN,
            "BL-E-M-B": BLEU}
STYLES = {"EW": "-", "CAP": "-", "BL-N-M-C": "--", "BL-E-0-C": ":", "BL-E-M-C": "-.", "BL-E-M-B": "-"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#9AA5B1", "axes.linewidth": 0.6,
    "xtick.color": "#52606D", "ytick.color": "#52606D", "axes.labelcolor": ENCRE, "axes.titlecolor": ENCRE,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "legend.frameon": False, "legend.fontsize": 8,
    "figure.dpi": 150, "savefig.dpi": 300, "savefig.bbox": "tight", "axes.grid": True, "grid.color": "#E4E7EB",
    "grid.linewidth": 0.5, "axes.axisbelow": True, "axes.formatter.use_mathtext": False,
})


def _fr(x, dec: int = 0, suffixe: str = "") -> str:
    return f"{x:,.{dec}f}".replace(",", " ").replace(".", ",").replace("-", "−") + suffixe


def pct(dec: int = 0):
    return FuncFormatter(lambda x, _: _fr(x * 100, dec, " %"))


def nombre(dec: int = 0):
    return FuncFormatter(lambda x, _: _fr(x, dec))


def _sauver(fig, nom: str) -> None:
    fig.savefig(SORTIE / f"{nom}.png")
    plt.close(fig)


def cumuls(series: pd.DataFrame, debut: pd.Timestamp, noms: dict) -> None:
    s = series[series.index >= debut]
    fig, ax = plt.subplots(figsize=(6.3, 3.6))
    for c in s.columns:
        v = 100 * (1 + s[c]).cumprod()
        v = pd.concat([pd.Series([100.0], index=[debut - pd.offsets.MonthEnd(1)]), v])
        ax.plot(v.index, v, color=COULEURS[c], ls=STYLES[c], lw=1.6 if c in ("BL-E-M-B", "EW") else 1.0,
                label=noms[c])
    ax.set_title("Valeur nette de frais, base 100 fin 2018 (échantillon de confirmation)")
    ax.yaxis.set_major_formatter(nombre())
    ax.xaxis.set_major_locator(mdates.YearLocator(1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left", ncol=2)
    _sauver(fig, "f1_valeur_confirmation")


def cumuls_total(series: pd.DataFrame, noms: dict) -> None:
    fig, ax = plt.subplots(figsize=(6.3, 3.4))
    for c in series.columns:
        v = 100 * (1 + series[c].fillna(0)).cumprod()
        ax.plot(v.index, v, color=COULEURS[c], ls=STYLES[c], lw=1.4 if c in ("BL-E-M-B", "EW") else 0.9,
                label=noms[c])
    ax.axvline(pd.Timestamp("2018-12-31"), color=GRIS, lw=0.8)
    ax.text(pd.Timestamp("2019-02-28"), ax.get_ylim()[1] * 0.97, "confirmation", va="top", fontsize=8, color=GRIS)
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(nombre())
    ax.yaxis.set_minor_formatter(FuncFormatter(lambda *_: ""))
    ax.set_title("Valeur nette de frais sur toute la période (échelle logarithmique)")
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left", ncol=2)
    _sauver(fig, "f2_valeur_totale")


def rotation(perf: pd.DataFrame, noms: dict) -> None:
    p = perf.xs("confirmation", level="periode")
    ordre = list(p.index)
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.9))
    y = np.arange(len(ordre))
    axes[0].barh(y, p["rotation"], color=[COULEURS[c] for c in ordre])
    axes[0].set_yticks(y, [noms[c] for c in ordre])
    axes[0].invert_yaxis()
    axes[0].xaxis.set_major_formatter(nombre(1))
    axes[0].set_title("a. Rotation annuelle (fois le portefeuille)")
    axes[1].barh(y, p["rendement_brut_annuel"] - p["rendement_annuel"], color=[COULEURS[c] for c in ordre])
    axes[1].set_yticks(y, [""] * len(ordre))
    axes[1].invert_yaxis()
    axes[1].xaxis.set_major_formatter(pct(1))
    axes[1].set_title("b. Coût annuel des frais")
    fig.tight_layout()
    _sauver(fig, "f3_rotation_frais")


def ic_mensuels(ic: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(6.3, 2.8))
    for sig, col in (("momentum", BLEU), ("dividende", ORANGE)):
        g = ic[ic["signal"] == sig].set_index("date")["ic"]
        ax.plot(g.index, g, color=col, lw=0.6, alpha=0.6)
        ax.plot(g.index, g.rolling(12, min_periods=6).mean(), color=col, lw=1.6,
                label=f"{sig.capitalize()} (moyenne sur 12 mois)")
    ax.axhline(0, color=ENCRE, lw=0.6)
    ax.yaxis.set_major_formatter(nombre(1))
    ax.set_title("Coefficient d'information mensuel (corrélation de rang), échantillon de réglage")
    ax.legend(loc="lower left")
    _sauver(fig, "f4_coefficients_information")


def poids(poids_ref: pd.DataFrame, marche: pd.DataFrame) -> None:
    p = poids_ref.fillna(0.0)
    top = p.mean().sort_values(ascending=False).index[:6]
    autres = p.drop(columns=top).sum(axis=1)
    fig, ax = plt.subplots(figsize=(6.3, 3.2))
    couleurs = [BLEU, BLEU_MOYEN, BLEU_CLAIR, ORANGE, VERT, ROUGE]
    ax.stackplot(p.index, *[p[c] for c in top], autres, colors=couleurs + ["#D5DBE1"],
                 labels=[c.split("_")[0] for c in top] + ["Autres"], lw=0)
    ax.yaxis.set_major_formatter(pct())
    ax.set_ylim(0, 1)
    ax.set_title("Poids détenus par la stratégie de référence après chaque rééquilibrage")
    ax.legend(loc="upper left", ncol=4, fontsize=7)
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    _sauver(fig, "f5_poids_reference")


def ecarts(t: pd.DataFrame, noms: dict) -> None:
    fig, ax = plt.subplots(figsize=(6.3, 2.6))
    y = np.arange(len(t))
    ax.errorbar(t["diff_annuelle"], y, xerr=[t["diff_annuelle"] - t["ic_bas_annuel"],
                                             t["ic_haut_annuel"] - t["diff_annuelle"]],
                fmt="o", color=BLEU, ecolor=BLEU_CLAIR, capsize=3)
    ax.axvline(0, color=ENCRE, lw=0.6)
    ax.set_yticks(y, [f"{h} : {noms[a].split(',')[0] if a in ('EW', 'CAP') else a} moins {b}"
                      for h, a, b in zip(t["hypothese"], t["strategie"], t["temoin"])])
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(nombre(1))
    ax.set_title("Écart de ratio de Sharpe annualisé et intervalle à 95 % (2019-2026)")
    _sauver(fig, "f6_ecarts_sharpe")
