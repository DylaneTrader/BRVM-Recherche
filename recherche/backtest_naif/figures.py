"""Figures de l'article (PNG 300 dpi, style de ``fear_greed/figures.py``, nombres à la française)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

import moteur as Mo  # noqa: E402

SORTIE = Path(__file__).resolve().parent / "sortie"
ENCRE, BLEU, BLEU_CLAIR, GRIS = "#1F2933", "#1F4E79", "#8DB3D9", "#8A94A6"
BLEU_MOYEN, ORANGE, ROUGE, VERT = "#4F81BD", "#D9822B", "#C0392B", "#2E8B57"
NOMS_S = {"S1": "S1. Parts égales (mensuel)", "S2": "S2. Momentum 12-1 (mensuel)",
          "S3": "S3. Moyennes mobiles 50/200 (hebdomadaire)", "S4": "S4. Retournement 5 séances (hebdomadaire)"}

plt.rcParams.update({
    "font.family": ["Calibri", "Carlito", "DejaVu Sans"], "font.size": 9, "axes.titlesize": 10,
    "axes.labelsize": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#9AA5B1",
    "axes.linewidth": 0.6, "xtick.color": "#52606D", "ytick.color": "#52606D", "axes.labelcolor": ENCRE,
    "axes.titlecolor": ENCRE, "axes.titleweight": "bold", "axes.titlelocation": "left", "legend.frameon": False,
    "legend.fontsize": 8, "figure.dpi": 150, "savefig.dpi": 300, "savefig.bbox": "tight", "axes.grid": True,
    "grid.color": "#E4E7EB", "grid.linewidth": 0.5, "axes.axisbelow": True, "axes.formatter.use_mathtext": False,
})


def _fr(x, dec: int = 0, suffixe: str = "") -> str:
    return f"{x:,.{dec}f}".replace(",", " ").replace(".", ",").replace("-", "−") + suffixe


def pct(dec: int = 0):
    return FuncFormatter(lambda x, _: _fr(x * 100, dec, " %"))


def nombre(dec: int = 0):
    return FuncFormatter(lambda x, _: _fr(x, dec))


def _annees(ax) -> None:
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))


def _sauver(fig, nom: str) -> None:
    fig.savefig(SORTIE / f"{nom}.png")
    plt.close(fig)


def courbes(c: pd.DataFrame) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(6.5, 5.2), sharex=True)
    for ax, code in zip(axes.ravel(), NOMS_S):
        ax.plot(c.index, c[f"{code}_naif"], color=ORANGE, lw=1, label="Naïf")
        ax.plot(c.index, c[f"{code}_j1"], color=BLEU_CLAIR, lw=0.9, label="Naïf exécuté en J+1")
        ax.plot(c.index, c[f"{code}_reel"], color=BLEU, lw=1.1, label="Réaliste (neuf contraintes)")
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(nombre(1))
        ax.yaxis.set_minor_formatter(FuncFormatter(lambda *_: ""))
        ax.set_title(NOMS_S[code], fontsize=9)
        _annees(ax)
    axes[0, 0].legend(loc="upper left")
    fig.supylabel("Valeur du portefeuille (base 1, échelle logarithmique)", fontsize=9)
    fig.tight_layout()
    _sauver(fig, "f1_courbes")


def shapley(t: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 4, figsize=(7.2, 3.4), sharey=True)
    ordre = list(Mo.CONTRAINTES)
    for ax, code in zip(axes, NOMS_S):
        x = t.loc[code].reindex(ordre)["shapley"] * 100
        coul = [ORANGE if v > 0 else BLEU for v in x]
        ax.barh(range(len(ordre)), x.to_numpy(), color=coul, height=0.65)
        ax.axvline(0, color=GRIS, lw=0.6)
        ax.set_title(code, fontsize=9)
        ax.xaxis.set_major_formatter(nombre(0))
        ax.set_xlabel("points par an")
    axes[0].set_yticks(range(len(ordre)))
    axes[0].set_yticklabels([f"{c} {Mo.NOMS[c]}" for c in ordre], fontsize=8)
    axes[0].invert_yaxis()
    fig.tight_layout()
    _sauver(fig, "f2_shapley")


def effets(h2: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 4, figsize=(7.2, 3.4), sharey=True)
    ordre = list(Mo.CONTRAINTES)
    for ax, code in zip(axes, NOMS_S):
        x = h2.loc[code].reindex(ordre)
        y = np.arange(len(ordre))
        sig = x["p_bh"] < 0.05
        ax.errorbar(x["delta"] * 100, y, xerr=[(x["delta"] - x["ic_bas"]) * 100, (x["ic_haut"] - x["delta"]) * 100],
                    fmt="none", ecolor=GRIS, elinewidth=0.8)
        ax.scatter(x["delta"][sig] * 100, y[sig.to_numpy()], color=BLEU, s=14, zorder=3, label="Significatif (BH 5 %)")
        ax.scatter(x["delta"][~sig] * 100, y[~sig.to_numpy()], facecolor="white", edgecolor=BLEU, s=14, zorder=3,
                   label="Non significatif")
        ax.axvline(0, color=GRIS, lw=0.6)
        ax.set_title(code, fontsize=9)
        ax.set_xlabel("points par an")
    axes[0].set_yticks(range(len(ordre)))
    axes[0].set_yticklabels([f"{c} {Mo.NOMS[c]}" for c in ordre], fontsize=8)
    axes[0].invert_yaxis()
    axes[-1].legend(loc="lower right", fontsize=7)
    fig.tight_layout()
    _sauver(fig, "f3_effets_marginaux")


def variantes(t: pd.DataFrame) -> None:
    n = t.loc["naif"]
    r = t.loc["reel"].reindex(n.index)
    fig, ax = plt.subplots(figsize=(4.6, 4.0))
    familles = {"mom": (BLEU, "Momentum"), "mm": (VERT, "Moyennes mobiles"), "rev": (ORANGE, "Retournement")}
    for f, (coul, nom) in familles.items():
        m = n.index.str.startswith(f)
        ax.scatter(n["sharpe_actif_annuel"][m], r["sharpe_actif_annuel"][m], color=coul, s=18, label=nom)
    lo = min(n["sharpe_actif_annuel"].min(), r["sharpe_actif_annuel"].min()) - 0.1
    hi = max(n["sharpe_actif_annuel"].max(), r["sharpe_actif_annuel"].max()) + 0.1
    ax.plot([lo, hi], [lo, hi], color=GRIS, lw=0.6, ls="--")
    ax.axhline(0, color=GRIS, lw=0.5)
    ax.axvline(0, color=GRIS, lw=0.5)
    ax.set_xlabel("Sharpe actif annualisé, moteur naïf")
    ax.set_ylabel("Sharpe actif annualisé, moteur réaliste")
    ax.xaxis.set_major_formatter(nombre(1))
    ax.yaxis.set_major_formatter(nombre(1))
    ax.legend(loc="upper left")
    _sauver(fig, "f4_variantes")


def ecart_cumule(c: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(6.3, 2.8))
    coul = {"S1": GRIS, "S2": BLEU, "S3": VERT, "S4": ORANGE}
    for code in NOMS_S:
        ax.plot(c.index, np.log(c[f"{code}_naif"] / c[f"{code}_reel"]), color=coul[code], lw=1, label=code)
    ax.axhline(0, color=GRIS, lw=0.6)
    ax.set_ylabel("Log(naïf / réaliste)")
    ax.yaxis.set_major_formatter(nombre(1))
    _annees(ax)
    ax.legend(loc="upper left", ncol=4)
    _sauver(fig, "f5_ecart_cumule")


def toutes(dec: dict, h3: dict, dates) -> None:
    lire = lambda n: pd.read_csv(SORTIE / f"{n}.csv", sep=";", decimal=",", encoding="utf-8-sig")  # noqa: E731
    c = pd.read_csv(SORTIE / "series_valeurs.csv", sep=";", decimal=",", encoding="utf-8-sig", index_col=0)
    c.index = pd.to_datetime(c.index)
    courbes(c)
    ecart_cumule(c)
    shapley(lire("t3_shapley").set_index(["strategie", "contrainte"]))
    effets(lire("t2_h2a_effets_marginaux").set_index(["strategie", "contrainte"]))
    variantes(lire("t5_h3_variantes").set_index(["moteur", "variante"]))
