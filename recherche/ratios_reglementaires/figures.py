"""Figures de l'article (PNG 300 dpi, style de fear_greed/figures.py, nombres à la française)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

ENCRE, BLEU, BLEU_CLAIR, GRIS = "#1F2933", "#1F4E79", "#8DB3D9", "#8A94A6"
BLEU_MOYEN, ORANGE, ROUGE, VERT = "#4F81BD", "#D9822B", "#C0392B", "#2E8B57"

plt.rcParams.update({
    "font.family": ["Calibri", "Carlito", "DejaVu Sans"], "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#9AA5B1", "axes.linewidth": 0.6,
    "xtick.color": "#52606D", "ytick.color": "#52606D", "axes.labelcolor": ENCRE, "axes.titlecolor": ENCRE,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "legend.frameon": False, "legend.fontsize": 8,
    "figure.dpi": 150, "savefig.dpi": 300, "savefig.bbox": "tight", "axes.grid": True, "grid.color": "#E4E7EB",
    "grid.linewidth": 0.5, "axes.axisbelow": True, "axes.formatter.use_mathtext": False,
})


def _fr(x, dec: int = 0, suffixe: str = "") -> str:
    return f"{x:,.{dec}f}".replace(",", " ").replace(".", ",") + suffixe


def pct(dec: int = 0):
    return FuncFormatter(lambda x, _: _fr(x * 100, dec, " %"))


def concentration(compo: pd.DataFrame, sortie: Path) -> None:
    d = compo.reset_index()
    d["date"] = pd.to_datetime(d["date"])
    snts = d[d["titre"] == "SNTS"].set_index("date")["poids_indice"]
    autres = d[d["titre"] != "SNTS"].groupby("date")["poids_indice"].max()
    nplaf = d.groupby("date")["plafonnee"].sum()
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    ax.plot(snts.index, snts, color=BLEU, lw=1.6, label="Sonatel")
    ax.plot(autres.index, autres, color=ORANGE, lw=1.4, label="Plus grande capitalisation après Sonatel")
    ax.axhline(0.10, color=GRIS, lw=0.8, ls="--")
    ax.text(autres.index[len(autres) // 3], 0.085, "10 % : seuil de 20 % au lieu de 15 % (à vérifier sur le texte)", color=GRIS, fontsize=7.5)
    ax.yaxis.set_major_formatter(pct())
    ax.set_ylabel("Poids dans la capitalisation")
    ax2 = ax.twinx()
    ax2.step(nplaf.index, nplaf, where="post", color=GRIS, lw=0.8, alpha=0.8)
    ax2.set_ylim(0, 8)
    ax2.set_ylabel("Lignes plafonnées (gris)")
    ax2.grid(False)
    ax.legend(loc="upper right")
    fig.savefig(sortie / "f1_concentration.png")
    plt.close(fig)


def fiabilite(sortie: Path) -> None:
    t = pd.read_csv(sortie / "t2c_fiabilite.csv", sep=";", decimal=",", encoding="utf-8-sig", index_col=0)
    t = t[t["cas"] > 0]
    fig, ax = plt.subplots(figsize=(4.2, 3.6))
    ax.plot([0, 1], [0, 1], color=GRIS, lw=0.8, ls="--")
    ax.scatter(t["prevue"], t["realisee"], s=20 + 4 * t["cas"], color=BLEU, alpha=0.8)
    for _, r in t.iterrows():
        ax.annotate(f"{int(r['cas'])}", (r["prevue"], r["realisee"]), xytext=(5, 3), textcoords="offset points",
                    fontsize=7.5, color=ENCRE)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.xaxis.set_major_formatter(pct())
    ax.yaxis.set_major_formatter(pct())
    ax.set_xlabel("Probabilité prévue (moyenne de la classe)")
    ax.set_ylabel("Fréquence réalisée")
    fig.savefig(sortie / "f2_fiabilite.png")
    plt.close(fig)


def premier_passage(cdf: pd.DataFrame, sortie: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    for nom, lib, col in (("PF", "Prix et flux", BLEU), ("P", "Prix seuls", ORANGE), ("F", "Flux seuls", GRIS)):
        ax.plot(cdf.index, cdf[nom], color=col, lw=1.6, label=lib)
    ax.yaxis.set_major_formatter(pct())
    ax.set_xlabel("Séances après la constitution")
    ax.set_ylabel("Probabilité d'au moins un dépassement")
    ax.legend()
    fig.savefig(sortie / "f3_premier_passage.png")
    plt.close(fig)


def decomposition(par_date: pd.DataFrame, sortie: Path) -> None:
    d = par_date.copy()
    d["date"] = pd.to_datetime(d["date"])
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    ax.plot(d["date"], d["P_PF"], color=BLEU, lw=1.5, marker="o", ms=2.5, label="Prix et flux")
    ax.plot(d["date"], d["P_P"], color=ORANGE, lw=1.3, marker="o", ms=2.5, label="Prix seuls")
    ax.plot(d["date"], d["P_F"], color=GRIS, lw=1.1, marker="o", ms=2.5, label="Flux seuls")
    ax.yaxis.set_major_formatter(pct())
    ax.set_ylabel("Probabilité de dépassement à 63 séances")
    ax.legend(ncol=3, loc="upper center")
    fig.savefig(sortie / "f4_decomposition.png")
    plt.close(fig)


def delais(histo: dict, sortie: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    bornes = np.arange(0.5, 31.5, 1)
    for nom, lib, col in (("PF_a2", "2 milliards de FCFA", GRIS), ("PF", "10 milliards (base)", BLEU),
                          ("PF_a30", "30 milliards", ORANGE)):
        x = np.minimum(histo[nom], 30)
        if len(x):
            ax.hist(x, bins=bornes, density=True, histtype="step", lw=1.5, color=col, label=lib)
    ax.yaxis.set_major_formatter(pct())
    ax.set_xlabel("Séances entre le premier dépassement et le retour sous le seuil (30 : 30 ou plus)")
    ax.set_ylabel("Part des dépassements")
    ax.legend()
    fig.savefig(sortie / "f5_delais.png")
    plt.close(fig)


def marges(m: pd.DataFrame, sortie: Path) -> None:
    fig, ax = plt.subplots(figsize=(5.2, 3.0))
    ax.plot(m.index, m["P_PF"], color=BLEU, marker="o", lw=1.5, label="Moyenne des dates")
    ax.plot(m.index, m["P_PF_max"], color=ORANGE, marker="o", lw=1.3, label="Date la plus exposée")
    ax.axhline(0.05, color=GRIS, lw=0.8, ls="--")
    ax.yaxis.set_major_formatter(pct())
    ax.set_xlabel("Marge sous le seuil à la constitution (points)")
    ax.set_ylabel("Probabilité de dépassement à 63 séances")
    ax.legend()
    fig.savefig(sortie / "f6_marges.png")
    plt.close(fig)


NOMS_RATIOS = {"r1": "R1 émetteur", "r2": "R2 cumul", "r3": "R3 dépôts", "r4": "R4 emprunt", "r5": "R5 OPC",
               "r6": "R6 État"}


def fcp(t6: pd.DataFrame, sortie: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(7.6, 3.0), gridspec_kw={"width_ratios": [1.6, 1]})
    ax = axes[0]
    variantes = [("base", "Base"), ("illiquide", "Parts illiquides"), ("liq5", "Liquidités 5 %"),
                 ("c10", "Rachat de 10 %"), ("c20", "Rachat de 20 %")]
    ratios = ["r1", "r3", "r4", "r5", "r6"]
    x = np.arange(len(ratios))
    larg = 0.16
    couleurs = [BLEU, BLEU_CLAIR, GRIS, ORANGE, ROUGE]
    for j, ((v, lib), col) in enumerate(zip(variantes, couleurs)):
        if v in t6.index:
            ax.bar(x + (j - 2) * larg, [t6.loc[v, r] for r in ratios], larg, color=col, label=lib)
    ax.set_xticks(x)
    ax.set_xticklabels([NOMS_RATIOS[r] for r in ratios], fontsize=7.5)
    ax.yaxis.set_major_formatter(pct())
    ax.set_ylabel("Probabilité à 20 séances")
    ax.legend(fontsize=7)
    ax = axes[1]
    z = [t6.loc["base", f"z_{k}"] for k in ("flux", "actions", "obligations", "fcp")]
    ax.barh(["Flux", "Actions", "Obligations", "FCP"], z, color=[BLEU, ORANGE, GRIS, BLEU_CLAIR])
    ax.axvline(0, color=ENCRE, lw=0.6)
    ax.set_xlabel("Espérance conditionnelle (écarts-types)")
    fig.savefig(sortie / "f7_fcp.png")
    plt.close(fig)


def stress(sortie: Path) -> None:
    t = pd.read_csv(sortie / "t5_ratios.csv", sep=";", decimal=",", encoding="utf-8-sig", index_col=0)
    variantes = [("PF", "Base"), ("PF_c10", "Rachat 10 %"), ("PF_c20", "Rachat 20 %"),
                 ("PF_c20_g10", "20 %, plafond 10 %"), ("PF_c20_g5", "20 %, plafond 5 %"),
                 ("PF_prorata", "Base, prorata"), ("PF_c20_prorata", "20 %, prorata")]
    ratios = ["r1", "r3", "r4"]
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    x = np.arange(len(variantes))
    larg = 0.26
    for j, (r, col) in enumerate(zip(ratios, (BLEU, GRIS, ORANGE))):
        ax.bar(x + (j - 1) * larg, [t.loc[v, r] for v, _ in variantes], larg, color=col, label=NOMS_RATIOS[r])
    ax.set_xticks(x)
    ax.set_xticklabels([lib for _, lib in variantes], fontsize=7.5)
    ax.yaxis.set_major_formatter(pct())
    ax.set_ylabel("Probabilité à 63 séances")
    ax.legend()
    fig.savefig(sortie / "f8_stress.png")
    plt.close(fig)


def tout(res, compo, cdf, par_date, histo, m, th, t6, contrib, sortie: Path) -> None:
    concentration(compo, sortie)
    fiabilite(sortie)
    premier_passage(cdf, sortie)
    decomposition(par_date, sortie)
    delais(histo, sortie)
    marges(m, sortie)
    fcp(t6, sortie)
    stress(sortie)
