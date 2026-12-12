"""Figures de l'article (PNG 300 dpi, style de l'étude Fear & Greed, nombres à la française)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

import methode as R  # noqa: E402

SORTIE = Path(__file__).resolve().parent / "sortie"
ENCRE, BLEU, BLEU_CLAIR, GRIS = "#1F2933", "#1F4E79", "#8DB3D9", "#8A94A6"
BLEU_MOYEN, ORANGE = "#4F81BD", "#D9822B"
COULEURS = {"Strong Bull": "#10B981", "Correction": "#F59E0B", "Transition haussière": "#3B82F6",
            "Transition baissière": "#8B5CF6", "Rebond": "#FB923C", "Strong Bear": "#EF4444"}

plt.rcParams.update({
    "font.family": ["Calibri", "Carlito", "DejaVu Sans"], "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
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


def _annees(ax, pas: int = 2) -> None:
    ax.xaxis.set_major_locator(mdates.YearLocator(pas))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))


def _sauver(fig, nom: str) -> None:
    fig.savefig(SORTIE / f"{nom}.png")
    plt.close(fig)


def _bandes(ax, etat: pd.Series, couleurs: dict, alpha: float = 0.25) -> None:
    """Fond coloré selon l'état de chaque séance."""
    e = etat.dropna()
    seg = (e != e.shift()).cumsum()
    for _, g in e.groupby(seg):
        v = g.iloc[0]
        if v in couleurs:
            ax.axvspan(g.index[0], g.index[-1], color=couleurs[v], alpha=alpha, lw=0)


def regimes(c: pd.DataFrame, part: pd.Series, illiquide: pd.Series) -> None:
    fig, axes = plt.subplots(3, 1, figsize=(6.3, 6.6), sharex=True, gridspec_kw={"height_ratios": [2.4, 1, 0.8]})
    ax = axes[0]
    _bandes(ax, c["regime"], COULEURS)
    ax.plot(c.index, c["prix"], color=ENCRE, lw=0.8, label="BRVM Composite")
    ax.plot(c.index, c["mm_moyen"], color=BLEU_MOYEN, lw=0.7, label="MM50")
    ax.plot(c.index, c["mm_long"], color=ORANGE, lw=0.7, label="MM200")
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(nombre())
    ax.yaxis.set_minor_formatter(FuncFormatter(lambda *_: ""))
    ax.set_yticks([100, 150, 200, 300, 400, 500])
    ax.set_title("a. BRVM Composite, moyennes mobiles et régimes (échelle logarithmique)")
    h1, l1 = ax.get_legend_handles_labels()
    h2 = [Patch(color=COULEURS[r], alpha=0.5) for r in R.ORDRE]
    ax.legend(h1 + h2, l1 + R.ORDRE, loc="upper left", ncol=3, fontsize=7)
    ax = axes[1]
    ax.plot(part.index, part, color=BLEU, lw=0.7)
    ax.axhline(R.PART_HAUT, color=GRIS, lw=0.6, ls="--")
    ax.axhline(R.PART_BAS, color=GRIS, lw=0.6, ls="--")
    ax.set_ylim(0, 100)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: _fr(x, 0, " %")))
    ax.set_title("b. Participation MM200 (seuils de 40 % et 60 %)")
    ax = axes[2]
    ax.plot(illiquide.index, illiquide.rolling(60, min_periods=20).mean(), color=GRIS, lw=0.8)
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(pct())
    ax.set_title("c. Part des séances illiquides (moyenne des titres, 60 séances)")
    _annees(ax)
    _sauver(fig, "f1_regimes")


def rendements_par_regime(desc: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.8), sharey=False)
    for ax, col, titre in ((axes[0], "f20_moyen", "a. 20 séances"), (axes[1], "f60_moyen", "b. 60 séances")):
        v = desc[col].reindex(R.ORDRE)
        ax.barh(range(6), v.to_numpy(), color=[COULEURS[r] for r in R.ORDRE])
        ax.set_yticks(range(6))
        ep = desc["episodes"].reindex(R.ORDRE)
        ax.set_yticklabels([f"{r} ({int(n)} ép.)" for r, n in zip(R.ORDRE, ep)] if ax is axes[0] else [""] * 6)
        ax.invert_yaxis()
        ax.axvline(0, color=ENCRE, lw=0.6)
        ax.xaxis.set_major_formatter(pct(0))
        ax.set_title(titre)
    fig.suptitle("Rendement logarithmique moyen qui suit une séance de chaque régime", x=0.02, ha="left",
                 fontsize=10, fontweight="bold", color=ENCRE)
    fig.tight_layout()
    _sauver(fig, "f2_rendements_par_regime")


def nulle(sims_ar: pd.Series, obs: float, sims_ma: pd.Series) -> None:
    fig, ax = plt.subplots(figsize=(6.3, 2.8))
    bins = np.linspace(min(sims_ar.min(), sims_ma.min(), obs) - 0.01, max(sims_ar.max(), sims_ma.max(), obs) + 0.01, 50)
    ax.hist(sims_ma.dropna(), bins=bins, color=GRIS, alpha=0.5, label="Marche aléatoire")
    ax.hist(sims_ar.dropna(), bins=bins, color=BLEU_CLAIR, alpha=0.8, label="AR(5), modèle nul principal")
    ax.axvline(obs, color=ORANGE, lw=1.4, label="Écart observé")
    ax.xaxis.set_major_formatter(pct(0))
    ax.set_xlabel("Écart Strong Bull moins Strong Bear, rendement des 60 séances suivantes")
    ax.set_ylabel("Trajectoires simulées")
    ax.legend(loc="upper right")
    ax.set_title("Distribution de l'écart sous les modèles nuls (999 trajectoires)")
    _sauver(fig, "f3_nulle")


def references(direction: pd.Series, ps: pd.Series, prob: pd.Series, sauts: pd.Series, ix: pd.Series) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(6.3, 4.6), sharex=True, gridspec_kw={"height_ratios": [2, 1.4]})
    ax = axes[0]
    _bandes(ax, ps.map({1.0: "h", 0.0: "b"}), {"h": "#10B981", "b": "#EF4444"}, alpha=0.18)
    ax.plot(ix.index, ix, color=ENCRE, lw=0.8)
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(nombre())
    ax.yaxis.set_minor_formatter(FuncFormatter(lambda *_: ""))
    ax.set_yticks([100, 150, 200, 300, 400, 500])
    ax.set_title("a. BRVM Composite et phases de Pagan et Sossounov (vert : haussière)")
    ax = axes[1]
    d = direction.dropna()
    ax.fill_between(d.index, 1.1, 1.1 + d.to_numpy() * 0.3, step="post", color=BLEU_MOYEN, alpha=0.6, lw=0,
                    label="Direction du régime (haussière)")
    ax.plot(prob.index, prob, color=ENCRE, lw=0.6, label="Markov : probabilité lissée de l'état à moyenne la plus élevée")
    ax.set_ylim(0, 1.5)
    ax.set_yticks([0, 0.5, 1])
    ax.yaxis.set_major_formatter(nombre(1))
    ax.legend(loc="upper center", ncol=2, fontsize=7, bbox_to_anchor=(0.5, -0.12))
    ax.set_title("b. Direction du régime et modèle de Markov à deux états")
    _annees(ax)
    _sauver(fig, "f4_references")


def reglages(g: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(4.2, 2.6))
    m = g.pivot(index="bande", columns="confirmation", values="ecart_60")
    p = g.pivot(index="bande", columns="confirmation", values="p_ar5_60")
    im = ax.imshow(m.to_numpy() * 100, cmap="Blues", aspect="auto")
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            ax.text(j, i, _fr(m.iloc[i, j] * 100, 1, " pts") + f"\np = {_fr(p.iloc[i, j], 3)}", ha="center",
                    va="center", fontsize=7, color=ENCRE)
    ax.set_xticks(range(m.shape[1]))
    ax.set_xticklabels([f"{c} séance{'s' if c > 1 else ''}" for c in m.columns])
    ax.set_yticks(range(m.shape[0]))
    ax.set_yticklabels([_fr(b * 100, 0, " %") for b in m.index])
    ax.set_xlabel("Confirmation")
    ax.set_ylabel("Bande")
    ax.grid(False)
    ax.set_title("Écart Strong Bull moins Strong Bear à 60 séances")
    fig.colorbar(im, ax=ax, shrink=0.8).ax.tick_params(labelsize=7)
    _sauver(fig, "f5_reglages")


def participation(t: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(6.3, 2.4))
    x = t[t["seuils"] == "40/60"].set_index("horizon")
    lab = ["Haussière : large moins non large", "Baissière : faible moins non faible"]
    for i, h in enumerate((20, 60)):
        v = [x.loc[h, "ecart_haussier"], x.loc[h, "ecart_baissier"]]
        ax.barh([j + i * 0.38 for j in range(2)], v, height=0.36, color=[BLEU_CLAIR, BLEU][i],
                label=f"{h} séances")
    ax.set_yticks([0.19, 1.19])
    ax.set_yticklabels(lab)
    ax.axvline(0, color=ENCRE, lw=0.6)
    ax.xaxis.set_major_formatter(pct(0))
    ax.legend(loc="lower right")
    ax.set_title("Écart de rendement suivant selon la participation MM200, à direction donnée")
    _sauver(fig, "f6_participation")


def strategie(courbes: dict) -> None:
    fig, ax = plt.subplots(figsize=(6.3, 2.8))
    styles = [(ENCRE, "-"), (BLEU, "-"), (BLEU_MOYEN, "--"), (ORANGE, ":")]
    for (nom, cb), (col, ls) in zip(courbes.items(), styles):
        ax.plot(cb.index, cb * 100, color=col, ls=ls, lw=0.9, label=nom.replace(".", ","))
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(nombre())
    ax.yaxis.set_minor_formatter(FuncFormatter(lambda *_: ""))
    ax.set_yticks([60, 80, 100, 150, 200, 300, 400, 600, 800])
    ax.legend(loc="upper left")
    ax.set_title("Analyse exploratoire : investi en direction haussière, exécution en J+1 (base 100)")
    _annees(ax)
    _sauver(fig, "f7_strategie")
