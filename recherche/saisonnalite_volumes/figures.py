"""Figures de l'article (PNG 300 dpi, style de recherche/fear_greed/figures.py, nombres à la française)."""
from __future__ import annotations

import logging
from pathlib import Path

import matplotlib

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

SORTIE = Path(__file__).resolve().parent / "sortie"
ENCRE, BLEU, BLEU_CLAIR, GRIS = "#1F2933", "#1F4E79", "#8DB3D9", "#8A94A6"
BLEU_MOYEN, ORANGE, VERT = "#4F81BD", "#D9822B", "#10B981"
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
JOURS = {"lun": "Lundi", "mar": "Mardi", "jeu": "Jeudi", "ven": "Vendredi"}
NOMS = {"saison": "Saison des dividendes (mai-sept.)", "ramadan": "Ramadan", "findec": "16-31 décembre",
        "fete": "Autour de la Korité et de la Tabaski"}

plt.rcParams.update({
    "font.family": ["Calibri", "Carlito", "DejaVu Sans"], "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#9AA5B1", "axes.linewidth": 0.6,
    "xtick.color": "#52606D", "ytick.color": "#52606D", "axes.labelcolor": ENCRE, "axes.titlecolor": ENCRE,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "legend.frameon": False, "legend.fontsize": 8,
    "figure.dpi": 150, "savefig.dpi": 300, "savefig.bbox": "tight", "axes.grid": True, "grid.color": "#E4E7EB",
    "grid.linewidth": 0.5, "axes.axisbelow": True, "axes.formatter.use_mathtext": False,
})


def _fr(x, dec: int = 0, suffixe: str = "", signe: bool = False) -> str:
    s = f"{x:+,.{dec}f}" if signe else f"{x:,.{dec}f}"
    return s.replace(",", " ").replace(".", ",").replace("-", "−") + suffixe


def pct(dec: int = 0, signe: bool = False):
    return FuncFormatter(lambda x, _: _fr(x * 100, dec, " %", signe))


def _sauver(fig, nom: str) -> None:
    fig.savefig(SORTIE / f"{nom}.png")
    plt.close(fig)


def marche(m: pd.DataFrame, t1: pd.DataFrame) -> None:
    """Valeur échangée par séance (échelle log, moyenne sur 60 séances) et concentration."""
    fig, axes = plt.subplots(2, 1, figsize=(6.3, 4.8), sharex=True, gridspec_kw={"height_ratios": [1.6, 1]})
    ax = axes[0]
    v = m["valeur"].where(m["valeur"] > 0) / 1e6
    ax.scatter(v.index, v, s=0.6, color=BLEU_CLAIR, alpha=0.6, lw=0, label="Séance")
    mm = np.exp(np.log(v).rolling(60, min_periods=20).mean())
    ax.plot(mm.index, mm, color=BLEU, lw=1.1, label="Moyenne géométrique sur 60 séances")
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: _fr(x, 0 if x >= 1 else 1)))
    ax.axvline(pd.Timestamp("2013-09-16"), color=ORANGE, lw=0.9, ls="--")
    ax.text(pd.Timestamp("2013-10-15"), ax.get_ylim()[0] * 3, "cotation en continu", color=ORANGE, fontsize=7.5)
    ax.set_title("a. Valeur échangée par séance (millions de FCFA, échelle logarithmique)")
    ax.legend(loc="upper left", markerscale=8)
    ax = axes[1]
    pm = m["premier_titre"].rolling(60, min_periods=20).mean()
    ax.plot(pm.index, pm, color=ENCRE, lw=1, label="Part du premier titre dans la valeur de la séance")
    pe = m["part_echangee"].rolling(60, min_periods=20).mean()
    ax.plot(pe.index, pe, color=VERT, lw=1, label="Part des titres cotés échangés")
    ax.yaxis.set_major_formatter(pct())
    ax.set_ylim(0, 1)
    ax.set_title("b. Concentration et participation (moyennes sur 60 séances)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2)
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    _sauver(fig, "f1_marche")


def calendrier_identification(h: pd.DataFrame) -> None:
    """Position du Ramadan, des fêtes, de la saison des dividendes et de la fin d'année, année par année."""
    fig, ax = plt.subplots(figsize=(6.3, 3.6))
    for a in range(2008, 2027):
        y0 = a
        ax.barh(y0, 153, left=pd.Timestamp(f"{a}-05-01").dayofyear - 1, height=0.8, color=BLEU_CLAIR, alpha=0.45,
                lw=0)
        ax.barh(y0, 16, left=pd.Timestamp(f"{a}-12-16").dayofyear - 1, height=0.8, color=GRIS, alpha=0.6, lw=0)
    for x in h.itertuples():
        a = x.ramadan.year
        ax.barh(a, (x.korite - x.ramadan).days, left=x.ramadan.dayofyear - 1, height=0.5, color=ORANGE, lw=0)
        for f in (x.korite, x.tabaski):
            ax.plot(f.dayofyear - 1, f.year, marker="v", color=ENCRE, ms=3.5)
    ax.axhspan(2007.5, 2013.5, color="#F5F7FA", zorder=0)
    ax.set_yticks(range(2008, 2027, 2))
    ax.invert_yaxis()
    ax.set_xticks([pd.Timestamp(f"2021-{k:02d}-01").dayofyear - 1 for k in range(1, 13)])
    ax.set_xticklabels(MOIS)
    ax.set_xlim(0, 366)
    ax.grid(axis="y", visible=False)
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    ax.legend(handles=[Patch(color=BLEU_CLAIR, alpha=0.45, label="Saison des dividendes"),
                       Patch(color=ORANGE, label="Ramadan"), Patch(color=GRIS, alpha=0.6, label="16-31 décembre"),
                       Line2D([], [], marker="v", color=ENCRE, lw=0, ms=4, label="Korité, Tabaski")],
              loc="lower center", bbox_to_anchor=(0.5, -0.28), ncol=4)
    ax.set_title("Calendrier des effets étudiés (fond grisé : période du fixing, en annexe)")
    _sauver(fig, "f2_calendrier")


def coefficients(t: pd.DataFrame) -> None:
    """Écarts estimés du modèle commun, avec intervalles à 95 %, pour M1 et M2."""
    ordre = ["lun", "mar", "jeu", "ven", "saison", "ramadan", "findec", "fete"]
    noms = {**{k: f"{v} (contre mercredi)" for k, v in JOURS.items()}, **NOMS}
    fig, ax = plt.subplots(figsize=(6.3, 3.9))
    for j, (mes, c, dy) in enumerate((("M1", BLEU, -0.17), ("M2", ORANGE, 0.17))):
        for i, k in enumerate(ordre):
            x = t.loc[(k, mes)]
            ax.plot([x["ic_bas"], x["ic_haut"]], [i + dy, i + dy], color=c, lw=1.4)
            ax.plot(x["ecart"], i + dy, "o", color=c, ms=4,
                    label=("M1 : valeur du marché" if mes == "M1" else "M2 : rotation par titre") if i == 0 else None)
    ax.axvline(0, color=ENCRE, lw=0.7)
    ax.set_yticks(range(len(ordre)))
    ax.set_yticklabels([noms[k] for k in ordre])
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(pct(0, True))
    ax.set_xlabel("Écart d'activité estimé (intervalle à 95 %, erreurs robustes)")
    ax.legend(loc="lower right")
    ax.grid(axis="y", visible=False)
    _sauver(fig, "f3_modele_commun")


def mois(tm: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(6.3, 2.9))
    x = np.arange(12)
    for mes, c, dx in (("M1", BLEU, -0.15), ("M2", ORANGE, 0.15)):
        g = tm[tm["mesure"] == mes].set_index("mois").reindex(range(1, 13))
        e = g["ecart"].fillna(0.0).to_numpy()
        lo = g["ic_bas"].fillna(0.0).to_numpy()
        hi = g["ic_haut"].fillna(0.0).to_numpy()
        ax.errorbar(x + dx, e, yerr=[e - lo, hi - e], fmt="o", color=c, ms=3.5, lw=1, capsize=0,
                    label="M1 : valeur du marché" if mes == "M1" else "M2 : rotation par titre")
    ax.axhline(0, color=ENCRE, lw=0.7)
    ax.set_xticks(x)
    ax.set_xticklabels(MOIS)
    ax.yaxis.set_major_formatter(pct(0, True))
    ax.set_ylabel("Écart à janvier")
    ax.legend(loc="upper left", ncol=2)
    ax.grid(axis="x", visible=False)
    _sauver(fig, "f4_mois")


def carte_mois(lv: pd.DataFrame) -> None:
    """Écart du log de la valeur mensuelle moyenne à la moyenne de l'année, année par année."""
    fig, ax = plt.subplots(figsize=(6.3, 3.4))
    z = lv.reindex(columns=range(1, 13)).to_numpy()
    lim = np.nanmax(np.abs(z))
    im = ax.imshow(z, aspect="auto", cmap="RdBu", vmin=-lim, vmax=lim)
    ax.set_xticks(range(12))
    ax.set_xticklabels(MOIS)
    ax.set_yticks(range(len(lv.index)))
    ax.set_yticklabels(lv.index)
    ax.grid(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.035, pad=0.02)
    cb.ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: _fr(x, 1, signe=True)))
    cb.set_label("log, écart à l'année", fontsize=8)
    _sauver(fig, "f5_carte_mois")


def robustesse(rb: pd.DataFrame) -> None:
    """Écarts estimés pour H2, H3 et H4 dans chaque variante (M1, M2, M4)."""
    hyps = [("H2", "Saison des dividendes"), ("H3", "Ramadan"), ("H4", "16-31 décembre")]
    g = rb[rb["mesure"].isin(["M1", "M2", "M4"])]
    variantes = list(dict.fromkeys(g["variante"] + " (" + g["mesure"] + ")"))
    fig, axes = plt.subplots(1, 3, figsize=(6.3, 4.6), sharey=True)
    for ax, (h, titre) in zip(axes, hyps):
        x = g[g["hypothese"] == h]
        lab = x["variante"] + " (" + x["mesure"] + ")"
        pos = [variantes.index(v) for v in lab]
        c = [ORANGE if p < 0.05 else GRIS for p in x["p"]]
        ax.scatter(x["ecart"], pos, c=c, s=14, zorder=3)
        ax.axvline(0, color=ENCRE, lw=0.7)
        ax.set_title(titre, fontsize=9)
        ax.xaxis.set_major_formatter(pct(0, True))
        ax.tick_params(axis="x", labelsize=7)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(range(len(variantes)))
    axes[0].set_yticklabels(variantes, fontsize=7)
    axes[0].invert_yaxis()
    _sauver(fig, "f6_robustesse")


def profil_detachement(p: pd.DataFrame, s: pd.DataFrame, k: int = 10) -> None:
    """Rotation moyenne par titre autour de son propre détachement (écart à la moyenne titre-année)."""
    import donnees as D
    sean = D.seances()
    pos = pd.Series(np.arange(len(sean)), index=sean)
    q = p.copy()
    q["r"] = pos.reindex(q["date"]).to_numpy()
    q["dev"] = q["ln_titres"] - q.groupby(["titre", "annee"])["ln_titres"].transform("mean")
    rel = []
    for x in D.detachements().itertuples():
        if not (pd.Timestamp("2016-01-01") <= x.detachement <= sean[-1]):
            continue
        r0 = int(sean.searchsorted(x.detachement))
        g = q[(q["titre"] == x.titre) & (q["r"] >= r0 - k) & (q["r"] <= r0 + k)]
        rel.append(pd.DataFrame({"rel": g["r"] - r0, "dev": g["dev"]}))
    d = pd.concat(rel)
    m = d.groupby("rel")["dev"].agg(["mean", "count", "std"])
    se = m["std"] / np.sqrt(m["count"])
    fig, ax = plt.subplots(figsize=(6.3, 2.6))
    ax.fill_between(m.index, np.exp(m["mean"] - 1.96 * se) - 1, np.exp(m["mean"] + 1.96 * se) - 1,
                    color=BLEU_CLAIR, alpha=0.5, lw=0)
    ax.plot(m.index, np.exp(m["mean"]) - 1, color=BLEU, lw=1.2, marker="o", ms=2.5)
    ax.axvline(0, color=ORANGE, lw=0.9, ls="--")
    ax.axhline(0, color=ENCRE, lw=0.7)
    ax.yaxis.set_major_formatter(pct(0, True))
    ax.set_xticks(range(-k, k + 1, 2))
    ax.set_xlabel("Séances par rapport au détachement du titre (0 : première séance ex-dividende)")
    ax.set_ylabel("Écart de rotation")
    _sauver(fig, "f7_detachement")
    m.to_csv(SORTIE / "t8_profil_detachement.csv", sep=";", decimal=",", encoding="utf-8-sig")
