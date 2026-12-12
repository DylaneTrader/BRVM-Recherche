"""Figures de l'article (PNG 300 dpi, style de ``fear_greed/figures.py``, nombres à la française)."""
from __future__ import annotations

import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
SORTIE = Path(__file__).resolve().parent / "sortie"
ENCRE, BLEU, BLEU_CLAIR, GRIS = "#1F2933", "#1F4E79", "#8DB3D9", "#8A94A6"
BLEU_MOYEN, ORANGE = "#4F81BD", "#D9822B"

plt.rcParams.update({
    "font.family": ["Calibri", "Carlito", "DejaVu Sans"], "font.size": 9, "axes.titlesize": 10,
    "axes.labelsize": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#9AA5B1",
    "axes.linewidth": 0.6, "xtick.color": "#52606D", "ytick.color": "#52606D", "axes.labelcolor": ENCRE,
    "axes.titlecolor": ENCRE, "axes.titleweight": "bold", "axes.titlelocation": "left", "legend.frameon": False,
    "legend.fontsize": 8, "figure.dpi": 150, "savefig.dpi": 300, "savefig.bbox": "tight", "axes.grid": True,
    "grid.color": "#E4E7EB", "grid.linewidth": 0.5, "axes.axisbelow": True, "axes.formatter.use_mathtext": False,
})


def _fr(x, _=None, dec: int = 0, suffixe: str = "") -> str:
    return f"{x:,.{dec}f}".replace(",", " ").replace(".", ",").replace("-", "−") + suffixe


def pct(dec: int = 0):
    return FuncFormatter(lambda x, _: _fr(x * 100, None, dec, " %"))


def nombre(dec: int = 0):
    return FuncFormatter(lambda x, _: _fr(x, None, dec))


def _sauver(fig, nom: str) -> None:
    fig.savefig(SORTIE / f"{nom}.png")
    plt.close(fig)


def rendements(e: pd.DataFrame) -> None:
    """Distribution du rendement du dividende et du rapport de baisse du jour 0."""
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.6))
    ax = axes[0]
    ax.hist(e["y"], bins=np.arange(0, 0.33, 0.01), color=BLEU_MOYEN, edgecolor="white", lw=0.4)
    ax.axvline(0.075, color=ORANGE, lw=1, ls="--", label="Limite de 7,5 %")
    ax.xaxis.set_major_formatter(pct())
    ax.set_title("a. Dividende rapporté au cours de la veille")
    ax.set_ylabel("Événements")
    ax.legend(loc="upper right")
    ax = axes[1]
    x = e["PDR0"].clip(-2, 4)
    h, _, _ = ax.hist(x, bins=np.arange(-2, 4.01, 0.2), color=BLEU_MOYEN, edgecolor="white", lw=0.4)
    ax.set_ylim(0, h.max() * 1.5)
    ax.axvline(1, color=ENCRE, lw=1, ls="--", label="Baisse égale au dividende")
    ax.axvline(e["PDR0"].mean(), color=ORANGE, lw=1.2, label="Moyenne")
    ax.xaxis.set_major_formatter(nombre(1))
    ax.set_title("b. Rapport de baisse du jour 0")
    ax.legend(loc="upper left", fontsize=7)
    _sauver(fig, "f1_rendements_rapport")


def profil(prof: pd.DataFrame) -> None:
    """Rapport de baisse ajusté du marché selon la séance de mesure, par groupe de rendement."""
    fig, ax = plt.subplots(figsize=(6.3, 3.0))
    styles = {"tous": (ENCRE, "Tous les événements"), "au_plus_7_5": (BLEU_MOYEN, "Dividende au plus 7,5 % du cours"),
              "au_dela_7_5": (ORANGE, "Dividende au-delà de 7,5 % du cours")}
    for g, (c, lab) in styles.items():
        d = prof[prof["groupe"] == g].sort_values("k")
        ax.plot(d["k"], d["PDR"], color=c, lw=1.4, marker="o", ms=3, label=lab)
        ax.fill_between(d["k"], d["ic_bas"], d["ic_haut"], color=c, alpha=0.12, lw=0)
    ax.axhline(1, color=GRIS, lw=0.8, ls="--")
    ax.set_xlabel("Séance de mesure k (0 : jour du détachement)")
    ax.set_ylabel("Rapport de baisse PDR(k)")
    ax.yaxis.set_major_formatter(nombre(2))
    ax.set_xticks(range(0, 11))
    ax.set_title("Baisse cumulée du cours rapportée au dividende")
    ax.legend(loc="lower right")
    _sauver(fig, "f2_profil_rapport")


def limite(e: pd.DataFrame) -> None:
    """Rendement brut du jour 0 contre le rendement du dividende (H3)."""
    fig, ax = plt.subplots(figsize=(6.3, 3.2))
    ax.scatter(e["y"], e["r0"], s=9, color=BLEU_MOYEN, alpha=0.7, lw=0)
    x = np.linspace(0, e["y"].max() * 1.02, 50)
    ax.plot(x, -x, color=ENCRE, lw=0.9, ls="--", label="Baisse égale au dividende")
    ax.axhline(-0.075, color=ORANGE, lw=1, label="Limite de −7,5 %")
    ax.xaxis.set_major_formatter(pct())
    ax.yaxis.set_major_formatter(pct())
    ax.set_xlabel("Dividende rapporté au cours de la veille")
    ax.set_ylabel("Variation du cours le jour 0")
    ax.set_title("Variation du cours le jour du détachement")
    ax.legend(loc="lower left")
    _sauver(fig, "f3_limite")


def trajectoire(traj: pd.DataFrame, vol: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.7))
    ax = axes[0]
    for col, c, lab in (("au_plus_7_5", BLEU_MOYEN, "Au plus 7,5 %"), ("au_dela_7_5", ORANGE, "Au-delà de 7,5 %"),
                        ("tous", ENCRE, "Tous")):
        ax.plot(traj.index, traj[col], color=c, lw=1.3, label=lab)
    ax.axvline(0, color=GRIS, lw=0.8, ls=":")
    ax.yaxis.set_major_formatter(pct(1))
    ax.set_xlabel("Séance relative au détachement")
    ax.set_title("a. Rendement anormal cumulé")
    ax.legend(loc="upper center", bbox_to_anchor=(1.1, -0.22), ncol=3)
    ax = axes[1]
    ax.bar(vol.index, vol["tous"], color=BLEU_MOYEN, width=0.7)
    ax.axvline(0, color=GRIS, lw=0.8, ls=":")
    ax.yaxis.set_major_formatter(nombre(2))
    ax.set_xlabel("Séance relative au détachement")
    ax.set_title("b. Volume anormal (log de la valeur)")
    _sauver(fig, "f4_trajectoires")


def clientele(e: pd.DataFrame, horizon: int) -> None:
    """Rapport de baisse sur la fenêtre complète par décile de rendement (H5)."""
    d = e[["y", f"PDR{horizon}", "PDR0"]].dropna().copy()
    d["classe"] = pd.qcut(d["y"], 5, labels=False)
    g = d.groupby("classe").agg(y=("y", "median"), pdr=(f"PDR{horizon}", "mean"), pdr0=("PDR0", "mean"),
                                 et=(f"PDR{horizon}", "std"), n=("y", "size"))
    fig, ax = plt.subplots(figsize=(6.3, 2.8))
    ax.errorbar(g["y"], g["pdr"], yerr=1.96 * g["et"] / np.sqrt(g["n"]), color=ENCRE, marker="o", ms=4, lw=1.2,
                capsize=2, label=f"Après {horizon} séances")
    ax.plot(g["y"], g["pdr0"], color=ORANGE, marker="s", ms=4, lw=1.2, label="Jour 0")
    ax.axhline(1, color=GRIS, lw=0.8, ls="--")
    ax.xaxis.set_major_formatter(pct(1))
    ax.yaxis.set_major_formatter(nombre(2))
    ax.set_xlabel("Rendement du dividende (médiane du quintile)")
    ax.set_ylabel("Rapport de baisse moyen")
    ax.set_title("Rapport de baisse par quintile de rendement du dividende")
    ax.legend(loc="lower right")
    _sauver(fig, "f5_clientele")
