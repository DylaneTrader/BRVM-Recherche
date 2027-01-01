"""Figures de l'étude (PNG 300 dpi, style des autres études de recherche/, nombres à la française)."""
from __future__ import annotations

import json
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
VIOLET, BRUN = "#7B5EA7", "#8C6D46"
COULEURS = {"SP23": BLEU_CLAIR, "SP23_cl": BLEU, "SP_2023_2026": BLEU_MOYEN, "SP26": ROUGE, "DJIM26": ORANGE,
            "MSCI": VERT, "FTSE": VIOLET, "AAOIFI": BRUN}
NOMS = {"SP23": "S&P 2023 (créances)", "SP23_cl": "S&P 2023 (créances + liquidités)", "SP_2023_2026": "S&P 2023-2026 (dette)",
        "SP26": "S&P 2026", "DJIM26": "DJIM 2026", "MSCI": "MSCI", "FTSE": "FTSE Yasaar", "AAOIFI": "AAOIFI"}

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


def _sauver(fig, nom: str) -> None:
    fig.savefig(SORTIE / f"{nom}.png")
    plt.close(fig)


def _lire(nom: str, **kw) -> pd.DataFrame:
    return pd.read_csv(SORTIE / f"{nom}.csv", **kw)


def f1_conformes() -> None:
    t = _lire("t1_statuts_par_standard", parse_dates=["date"])
    t = t[t["age"] == 24]
    fig, ax = plt.subplots(figsize=(6.3, 3.5))
    for s, g in t.groupby("standard", sort=False):
        ax.step(g["date"], g["conforme"], where="post", color=COULEURS[s], lw=1.4 if s in ("SP23_cl", "SP26") else 1.0,
                label=NOMS[s])
    ax.axhline(5, color=GRIS, ls=":", lw=0.8)
    ax.text(t["date"].min(), 5.15, "minimum de 5 titres", color=GRIS, fontsize=7)
    ax.set_title("Titres conformes à chaque revue trimestrielle, selon le standard")
    ax.set_ylabel("Titres conformes")
    ax.xaxis.set_major_locator(mdates.YearLocator(1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(ncol=2, loc="upper left")
    _sauver(fig, "f1_conformes_par_standard")


def f2_statuts() -> None:
    t = _lire("t1_statuts_par_standard", parse_dates=["date"])
    t = t[(t["age"] == 24) & (t["standard"] == "SP23_cl")].set_index("date")
    fig, ax = plt.subplots(figsize=(6.3, 3.3))
    cols = [("conforme", VERT, "Conformes"), ("non_conforme", ORANGE, "Non conformes"),
            ("non_evaluable", GRIS, "Non évaluables (postes non lus)")]
    bas = np.zeros(len(t))
    larg = 60
    for c, coul, lib in cols:
        ax.bar(t.index, t[c], bottom=bas, width=larg, color=coul, label=lib)
        bas += t[c].to_numpy()
    ax.set_title("Sociétés admises par le filtre d'activités, selon leur statut (S&P 2023, créances et liquidités réunies)")
    ax.set_ylabel("Sociétés")
    ax.xaxis.set_major_locator(mdates.YearLocator(1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=3)
    _sauver(fig, "f2_statuts")


def f3_jaccard() -> None:
    p = _lire("t2_jaccard_24")
    ordre = list(NOMS)
    m = pd.DataFrame(np.nan, index=ordre, columns=ordre)
    for _, r in p.iterrows():
        m.loc[r["a"], r["b"]] = m.loc[r["b"], r["a"]] = r["jaccard"]
    for s in ordre:
        m.loc[s, s] = 1.0
    fig, ax = plt.subplots(figsize=(5.6, 4.6))
    im = ax.imshow(m.to_numpy(dtype=float), cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(ordre)), [NOMS[s] for s in ordre], rotation=45, ha="right")
    ax.set_yticks(range(len(ordre)), [NOMS[s] for s in ordre])
    ax.grid(False)
    for i in range(len(ordre)):
        for j in range(len(ordre)):
            x = m.iat[i, j]
            if np.isfinite(x):
                ax.text(j, i, _fr(x, 2), ha="center", va="center", fontsize=7, color="white" if x > 0.6 else ENCRE)
    ax.set_title("Accord entre standards (indice de Jaccard moyen)")
    fig.colorbar(im, ax=ax, shrink=0.75)
    _sauver(fig, "f3_jaccard")


def f4_indices() -> None:
    s = _lire("series_standards", index_col=0, parse_dates=True)
    m = _lire("series_marches", index_col=0, parse_dates=True)
    cols = [c for c in s.columns if c.endswith("_3")]
    if not cols:
        return
    debut = s[cols].dropna(how="all").index.min()
    fig, ax = plt.subplots(figsize=(6.3, 3.6))
    mk = m["M0_total"][m.index >= debut]
    ax.plot(mk.index, 100 * mk / mk.iloc[0], color=ENCRE, lw=1.6, label="Marché (tous les titres)")
    for c in cols:
        x = s[c].dropna()
        x = x[x.index >= debut]
        if x.empty:
            continue
        ref = mk[mk.index >= x.index[0]].iloc[0] / mk.iloc[0] * 100
        st = c[:-2]
        ax.plot(x.index, ref * x / x.iloc[0], color=COULEURS[st], lw=1.0, label=NOMS[st])
    ax.set_title("Indices charia et marché, rendement total (minimum de 3 titres)")
    ax.set_ylabel("Base 100")
    ax.xaxis.set_major_locator(mdates.YearLocator(1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(ncol=2, fontsize=7)
    _sauver(fig, "f4_indices")


def f5_grille() -> None:
    g = _lire("t9_grille_seuils")
    fig, ax = plt.subplots(figsize=(5.6, 3.3))
    for s, c in [("SP23_cl", BLEU), ("SP_2023_2026", BLEU_MOYEN), ("MSCI", VERT)]:
        x = g[g["standard"] == s]
        ax.plot(x["seuil_dette"], x["conformes_moyen"], marker="o", ms=3, color=c, label=NOMS[s])
    ax.xaxis.set_major_formatter(pct())
    ax.set_xlabel("Seuil du ratio de dette")
    ax.set_ylabel("Titres conformes en moyenne")
    ax.set_title("Taille de l'univers selon le seuil de dette")
    ax.legend()
    _sauver(fig, "f5_grille_seuils")


def f6_variantes() -> None:
    t = _lire("t5_variantes")
    t = t[(t["min_titres"] == 3) & (t["age"] == 24) & t["debut"].notna()
          & t["groupe"].isin(["standard", "ponderation", "frequence", "construction", "denominateur"])]
    if t.empty:
        return
    fig, ax = plt.subplots(figsize=(6.3, 4.0))
    couleurs = {"standard": BLEU, "ponderation": ORANGE, "frequence": VERT, "construction": VIOLET,
                "denominateur": BRUN}
    for gp, x in t.groupby("groupe"):
        ax.scatter(x["volatilite"], x["ecart_an"], s=18, color=couleurs[gp], label=gp.capitalize())
    ax.axhline(0, color=GRIS, lw=0.8)
    ax.xaxis.set_major_formatter(pct())
    ax.yaxis.set_major_formatter(pct())
    ax.set_xlabel("Volatilité annualisée")
    ax.set_ylabel("Écart de rendement annuel face au marché")
    ax.set_title("Variantes : risque et écart au marché, chacune sur sa fenêtre (minimum de 3 titres)")
    ax.legend(fontsize=7)
    _sauver(fig, "f6_variantes")


# ---------------------------------------------------------------------------
# Analyses exploratoires du 01/01/2027 (combinaisons.py)
# ---------------------------------------------------------------------------
COULEURS_X = {"SP26": ROUGE, "DJIM26": ORANGE, "AAOIFI": BRUN, "BURSA": VERT, "MSCI": "#2E8B57", "FTSE": VIOLET,
              "SP_2023_2026": BLEU_MOYEN}
NOMS_X = {"SP26": "S&P 2026", "DJIM26": "DJIM 2026", "AAOIFI": "AAOIFI", "BURSA": "Bursa Malaysia", "MSCI": "MSCI",
          "FTSE": "FTSE Yasaar", "SP_2023_2026": "S&P 2023-2026"}


def f7_grille_combinaisons() -> None:
    t = _lire("t14_grille_combinaisons")
    t = t[t["mois"].notna()]
    if t.empty:
        return
    fig, ax = plt.subplots(figsize=(6.3, 4.0))
    for s, x in t.groupby("standard"):
        ax.scatter(x["volatilite"], x["rendement_an"], s=12, alpha=0.75, color=COULEURS_X.get(s, GRIS),
                   label=NOMS_X.get(s, s))
    m = t.iloc[0]
    ax.scatter([m["volatilite_m0"]], [m["rendement_m0_an"]], s=60, marker="*", color=ENCRE, label="Marché (M0)")
    ax.xaxis.set_major_formatter(pct())
    ax.yaxis.set_major_formatter(pct())
    ax.set_xlabel("Volatilité annualisée")
    ax.set_ylabel("Rendement total annualisé")
    ax.set_title("Combinaisons de paramètres, fenêtre commune depuis le 30/12/2022")
    ax.legend(fontsize=7, ncol=2)
    _sauver(fig, "f7_grille_combinaisons")


def f8_effets() -> None:
    a = _lire("t15b_amplitudes").set_index("facteur")
    noms = {"standard": "Standard", "ponderation_lib": "Pondération", "tampon_oui": "Tampon", "frequence": "Fréquence",
            "min_titres": "Minimum de titres", "age": "Ancienneté du bilan"}
    a = a.rename(index=noms).sort_values("rendement_an")
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.9), sharey=True)
    axes[0].barh(a.index, a["rendement_an"], color=BLEU)
    axes[0].xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.04))
    axes[0].xaxis.set_major_formatter(pct())
    axes[0].set_title("Rendement annuel")
    axes[1].barh(a.index, a["rotation_an"], color=ORANGE)
    axes[1].xaxis.set_major_formatter(pct())
    axes[1].set_title("Rotation annuelle")
    fig.suptitle("Écart entre le niveau le plus haut et le plus bas de chaque paramètre", x=0.02, ha="left",
                 fontsize=10, fontweight="bold", color=ENCRE)
    fig.tight_layout()
    _sauver(fig, "f8_effets_parametres")


def f9_comparaison() -> None:
    s = _lire("series_comparaison", index_col=0, parse_dates=True)
    if s.empty:
        return
    cols = [("S&P 2026, tampon (référence)", ROUGE, "S&P 2026 avec tampon (référence)", 1.6),
            ("Première variante selon les critères", BRUN, "AAOIFI, bilans de 36 mois, parts égales", 1.3),
            ("Bursa Malaysia, variante fidèle", VERT, "Bursa Malaysia", 1.0),
            ("M1", GRIS, "Titres admis par le filtre d'activités (M1)", 1.0), ("M0", ENCRE, "Marché, rendement total (M0)", 1.2),
            ("BRVMC", BLEU, "BRVM Composite (prix)", 1.2)]
    fig, ax = plt.subplots(figsize=(6.3, 3.6))
    for c, coul, lib, lw in cols:
        if c in s:
            x = s[c].dropna()
            ax.plot(x.index, x / x.iloc[0] * 100, color=coul, lw=lw, label=lib)
    ax.set_title("Indices charia et marché depuis le 29/12/2023, base 100")
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%Y"))
    ax.legend(fontsize=7)
    _sauver(fig, "f9_comparaison_brvmc")


def f10_annees() -> None:
    t = _lire("t18_annees_civiles").set_index("serie")
    lignes = {"S&P 2026, tampon (référence) (rendement total)": ("S&P 2026 avec tampon", ROUGE),
              "Première variante selon les critères (rendement total)": ("AAOIFI, 36 mois, parts égales", BRUN),
              "M1 : filtre d'activités seul (rendement total)": ("Filtre d'activités seul (M1)", GRIS),
              "M0 : tous les titres (rendement total)": ("Marché, rendement total (M0)", ENCRE),
              "BRVM Composite (prix, publié)": ("BRVM Composite (prix)", BLEU)}
    annees = ["2024", "2025", "2026"]
    fig, ax = plt.subplots(figsize=(6.3, 3.2))
    larg = 0.16
    for i, (k, (lib, coul)) in enumerate(lignes.items()):
        if k in t.index:
            v = [t.at[k, a] for a in annees]
            ax.bar(np.arange(len(annees)) + (i - 2) * larg, v, width=larg, color=coul, label=lib)
    ax.set_xticks(range(len(annees)), ["2024", "2025", "2026 (au 15/12)"])
    ax.yaxis.set_major_formatter(pct())
    ax.axhline(0, color=GRIS, lw=0.6)
    ax.set_title("Rendement par année civile")
    ax.legend(fontsize=7)
    _sauver(fig, "f10_annees_civiles")


def toutes() -> None:
    for f in (f1_conformes, f2_statuts, f3_jaccard, f4_indices, f5_grille, f6_variantes, f7_grille_combinaisons,
              f8_effets, f9_comparaison, f10_annees):
        f()


if __name__ == "__main__":
    toutes()
