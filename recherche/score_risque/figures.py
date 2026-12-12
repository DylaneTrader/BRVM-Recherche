"""Figures de l'article (PNG 300 dpi, style de recherche/fear_greed/figures.py, nombres à la française).
Lues dans les tableaux de sortie/ écrits par etude.py."""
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
BLEU_MOYEN, ORANGE, ROUGE = "#4F81BD", "#D9822B", "#C0392B"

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


def nombre(dec: int = 1):
    return FuncFormatter(lambda x, _: _fr(x, dec))


def lire(nom: str, **k) -> pd.DataFrame:
    return pd.read_csv(SORTIE / f"{nom}.csv", sep=";", decimal=",", encoding="utf-8-sig", **k)


def _sauver(fig, nom: str) -> None:
    fig.savefig(SORTIE / f"{nom}.png")
    plt.close(fig)


def f1_effectifs() -> None:
    e = lire("t1_effectifs", index_col=0, parse_dates=True)
    a = lire("t1b_illiquidite_par_an", index_col=0)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 3.2), gridspec_kw={"width_ratios": [1.6, 1]})
    for L, c in ((1, BLEU_CLAIR), (3, BLEU), (5, ORANGE)):
        ax1.plot(e.index, e[f"compares_{L}"], color=c, lw=1.4, label=f"Fenêtre de {L} an{'s' if L > 1 else ''}")
    ax1.plot(e.index, e["cotes_3"], color=GRIS, lw=1, ls="--", label="Titres cotés depuis 3 ans")
    ax1.axhline(15, color=ROUGE, lw=0.8, ls=":")
    ax1.set_title("Titres comparés par le score, fin de trimestre")
    ax1.legend(loc="upper left")
    ax1.xaxis.set_major_locator(mdates.YearLocator(3))
    ax1.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax2.bar(a.index, a["part_illiquide"], color=BLEU, width=0.7)
    ax2.yaxis.set_major_formatter(pct())
    ax2.set_title("Part moyenne des séances illiquides")
    ax2.set_xticks([2008, 2012, 2016, 2020, 2024])
    _sauver(fig, "f1_effectifs")


def f2_correlations() -> None:
    m = lire("t3_h1_correlations", index_col=0)
    fig, ax = plt.subplots(figsize=(5.4, 4.2))
    im = ax.imshow(m.to_numpy(), cmap="Blues", vmin=0.4, vmax=1)
    ax.set_xticks(range(5), m.columns, rotation=30, ha="right")
    ax.set_yticks(range(5), m.index)
    ax.grid(False)
    for i in range(5):
        for j in range(5):
            v = m.iloc[i, j]
            ax.text(j, i, _fr(v, 2), ha="center", va="center", color="white" if v > 0.8 else ENCRE, fontsize=8)
    fig.colorbar(im, ax=ax, fraction=0.04)
    ax.set_title("Corrélations de rang moyennes entre les mesures")
    _sauver(fig, "f2_h1_correlations")


def f3_prevision() -> None:
    r = lire("p_dates_3", index_col=0, parse_dates=True)
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.2), sharey=True)
    for ax, col, ref, titre in ((axes[0], "rho_vol", "rho_vol_seule_vol", "Volatilité des 12 mois suivants"),
                                (axes[1], "rho_dd", "rho_vol_seule_dd", "Perte maximale des 12 mois suivants")):
        ax.plot(r.index, r[col], color=BLEU, lw=1.5, marker="o", ms=2.5, label="Score")
        ax.plot(r.index, r[ref], color=ORANGE, lw=1.1, ls="--", label="Volatilité passée seule")
        ax.axhline(0, color=GRIS, lw=0.8)
        ax.set_title(titre)
        ax.yaxis.set_major_formatter(nombre(1))
        ax.xaxis.set_major_locator(mdates.YearLocator(2))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    axes[0].set_ylabel("Corrélation de rang à chaque date")
    axes[0].legend(loc="lower right")
    _sauver(fig, "f3_h2_h3_prevision")


def f4_migrations() -> None:
    m = lire("t5_h4_migrations", index_col=0)
    fig, ax = plt.subplots(figsize=(4.4, 3.4))
    im = ax.imshow(m.to_numpy(), cmap="Blues", vmin=0, vmax=0.7)
    ax.set_xticks(range(3), m.columns)
    ax.set_yticks(range(3), m.index)
    ax.set_xlabel("Classe sur les 12 mois suivants")
    ax.set_ylabel("Classe annoncée (3 ans)")
    ax.grid(False)
    for i in range(3):
        for j in range(3):
            v = m.iloc[i, j]
            ax.text(j, i, _fr(v * 100, 0, " %"), ha="center", va="center", color="white" if v > 0.45 else ENCRE)
    fig.colorbar(im, ax=ax, fraction=0.05, format=pct())
    ax.set_title("Migrations entre classes de risque")
    _sauver(fig, "f4_h4_migrations")


def f5_illiquidite() -> None:
    rv = lire("t7_h6_rapport_variances")
    b = lire("t8b_h8_tranches", index_col=0)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 3.3))
    ax1.scatter(rv["illiquide"], rv["rv"], s=6, color=BLEU, alpha=0.35, lw=0)
    ax1.set_yscale("log")
    ax1.axhline(1, color=GRIS, lw=0.8)
    ax1.xaxis.set_major_formatter(pct())
    ax1.yaxis.set_major_formatter(nombre(1))
    ax1.yaxis.set_minor_formatter(FuncFormatter(lambda *_: ""))
    ax1.set_xlabel("Part des séances illiquides dans l'année")
    ax1.set_title("Rapport des variances hebdomadaire et quotidienne")
    x = np.arange(len(b))
    for k, (col, c, nom) in enumerate((("beta_mco", BLEU_CLAIR, "Quotidien contemporain"),
                                        ("beta_dimson", BLEU, "Dimson (une avance, cinq retards)"),
                                        ("beta_hebdo", ORANGE, "Hebdomadaire (application)"))):
        ax2.bar(x + (k - 1) * 0.26, b[col], width=0.26, color=c, label=nom)
    ax2.set_xticks(x, b.index)
    ax2.yaxis.set_major_formatter(nombre(1))
    ax2.set_title("Bêta médian par tranche d'illiquidité")
    ax2.legend(loc="upper right")
    _sauver(fig, "f5_h6_h8_illiquidite")


def f6_regimes() -> None:
    s = lire("s_regimes", index_col=0, parse_dates=True)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9.5, 4.6), sharex=True, gridspec_kw={"height_ratios": [1.3, 1]})
    ax1.bar(s.index, s["r"], width=6, color=BLEU)
    ax1.yaxis.set_major_formatter(pct())
    ax1.set_title("Rendements hebdomadaires du BRVM Composite")
    ax2.fill_between(s.index, 0, s["prob"], color=ORANGE, alpha=0.5, lw=0, label="Probabilité filtrée de l'état agité")
    ax2.plot(s.index, s["seuil"] * 1.0, color=BLEU, lw=0.8, drawstyle="steps-post",
             label="Règle de seuil (volatilité sur 26 semaines)")
    ax2.set_ylim(0, 1.05)
    ax2.yaxis.set_major_formatter(nombre(1))
    for ax in (ax1, ax2):
        ax.axvline(pd.Timestamp("2017-01-01"), color=ROUGE, lw=0.9, ls="--")
    ax2.text(pd.Timestamp("2017-03-01"), 0.93, "début du test", color=ROUGE, fontsize=8)
    ax2.legend(loc="upper left", bbox_to_anchor=(0.6, 0.98))
    ax2.xaxis.set_major_locator(mdates.YearLocator(2))
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    _sauver(fig, "f6_h9_h11_regimes")


def toutes(*_args) -> None:
    f1_effectifs()
    f2_correlations()
    f3_prevision()
    f4_migrations()
    f5_illiquidite()
    f6_regimes()


if __name__ == "__main__":
    toutes()
