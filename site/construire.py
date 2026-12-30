"""Construit le site BRVM Recherche (MkDocs Material) à partir des études de recherche/.

    python site/construire.py                      # site sans indice du jour (aperçu rapide)
    python site/construire.py --indice             # recalcule l'indice Fear & Greed (brvm-py)
    python site/construire.py --indice-dir DOSSIER # reprend une sortie déjà calculée de publier.py
    python site/construire.py --apercu-tout        # montre aussi les résultats non publiés (local)

Le registre `site/etudes.yml` décrit chaque étude. Les nombres affichés sont lus dans
`recherche/<dossier>/sortie/chiffres.json` ; une clé absente, un tiret cadratin ou une figure
manquante font échouer la construction. Le site est écrit dans `site/_construit/`.

Adresses gardées de l'ancienne page (racine du site) : `fear_greed.json`, `fear_greed.csv`,
`etude/*.png`. La page complète de l'indice du jour est sous `indice/fear-greed/`.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import yaml

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
RECHERCHE = RACINE / "recherche"
DOCS = ICI / "_docs"
SORTIE = ICI / "_construit"
DEPOT = "https://github.com/DylaneTrader/BRVM-Recherche"
TIRET_CADRATIN = "\u2014"
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
        "octobre", "novembre", "décembre"]


# --------------------------------------------------------------------------------------------
# Mise en forme des nombres (à la française)
# --------------------------------------------------------------------------------------------
def _nombre(x: float, d: int, signe: bool = False) -> str:
    t = f"{x:+,.{d}f}" if signe else f"{x:,.{d}f}"
    t = t.replace(",", "\u202f").replace(".", ",")
    return t.replace("-", "\u2212")


def formater(valeur, fmt: str | None) -> str:
    if fmt is None:
        if isinstance(valeur, float):
            return _nombre(valeur, 2)
        return str(valeur)
    if fmt == "date":
        a, m, j = str(valeur)[:10].split("-")
        return f"{j}/{m}/{a}"
    if valeur is None:
        raise ValueError("valeur absente")
    v = float(valeur)
    if fmt == "int":
        return _nombre(round(v), 0)
    if fmt in ("f1", "f2", "f3"):
        return _nombre(v, int(fmt[1]))
    if fmt in ("pct0", "pct1"):
        return _nombre(100 * v, int(fmt[3])) + "\u202f%"
    if fmt in ("spct0", "spct1"):
        return _nombre(100 * v, int(fmt[4]), signe=True) + "\u202f%"
    if fmt == "pts":
        return _nombre(100 * v, 1, signe=True)
    raise ValueError(f"format inconnu : {fmt}")


def remplir(gabarit: str, chiffres: dict, etude: str) -> str:
    def un(m: re.Match) -> str:
        cle, fmt = m.group(1), m.group(2)
        if cle not in chiffres:
            raise SystemExit(f"{etude} : clé absente de chiffres.json : {cle}")
        try:
            return formater(chiffres[cle], fmt)
        except ValueError as e:
            raise SystemExit(f"{etude} : {cle} : {e}") from e
    return re.sub(r"\{([^{}:]+)(?::([a-z0-9]+))?\}", un, gabarit)


# --------------------------------------------------------------------------------------------
# Lecture des études
# --------------------------------------------------------------------------------------------
def avancement(dossier: Path) -> list[list[str]]:
    """Lignes datées du JOURNAL.md : date, phase, événement."""
    journal = dossier / "JOURNAL.md"
    if not journal.exists():
        return []
    lignes = []
    for ligne in journal.read_text(encoding="utf-8").splitlines():
        if not re.match(r"^\|\s*\d{4}-\d{2}-\d{2}", ligne):
            continue
        cases = [c.strip() for c in ligne.strip().strip("|").split("|")]
        if len(cases) >= 3:
            a, m, j = cases[0].split("-")
            lignes.append([f"{j}/{m}/{a}", cases[1], cases[2]])
    return lignes


def _cellule(t: str) -> str:
    t = re.sub(r"`([^`]*)`", r"\1", t)
    return t.replace("|", "/")


def page_etude(e: dict, themes: dict, sources: dict, apercu_tout: bool) -> str:
    dossier = RECHERCHE / e["dossier"]
    chiffres = json.loads((dossier / "sortie" / "chiffres.json").read_text(encoding="utf-8"))
    src = sources[e.get("source", "brvm")]
    publiee = bool(e.get("publiee"))
    montrer = publiee or apercu_tout
    theme = themes[e["theme"]]

    etat = ('<span class="etat etat-publiee">Publiée</span>' if publiee
            else '<span class="etat etat-relecture">En relecture</span>')
    l = [f"---\ntitle: {e['titre']}\n---\n",
         f"# {e['titre']}\n",
         f'<p class="entete-etude">{etat} <span class="theme-etiquette">{theme["titre"]}</span></p>\n',
         "## Question\n", e["question"].strip() + "\n",
         "## Méthode\n", e["methode"].strip() + "\n"]
    if e.get("avertissement"):
        l += ['!!! warning "À vérifier"', "    " + e["avertissement"].strip() + "\n"]

    l.append("## Résultats\n")
    if montrer:
        if not publiee:
            l += ['!!! danger "Aperçu local"',
                  "    Ces résultats ne sont pas encore relus : ils ne paraissent pas sur le site publié.\n"]
        for r in e.get("resultats", []):
            l.append("- " + remplir(" ".join(r.split()), chiffres, e["dossier"]))
        l.append("")
        cible = DOCS / "etudes" / e["slug"] / "figures"
        for f, legende in e.get("figures", []):
            fichier = dossier / "sortie" / f
            if not fichier.exists():
                raise SystemExit(f"{e['dossier']} : figure absente : {f}")
            cible.mkdir(parents=True, exist_ok=True)
            shutil.copy(fichier, cible / f)
            l.append(f'<figure markdown="span">\n  ![{legende}](figures/{f}){{ loading=lazy }}\n'
                     f"  <figcaption>{html.escape(legende)}</figcaption>\n</figure>\n")
        if e.get("note_donnees"):
            l.append(e["note_donnees"].strip() + "\n")
    else:
        l += ['!!! info "Résultats en relecture"',
              "    Les calculs sont faits et reproductibles. Les résultats et l'article paraîtront ici "
              "une fois relus et validés par l'auteur.\n"]

    l += ["## Données et reproduction\n",
          "| | |", "|---|---|",
          f"| Source | [{src['depot']}](https://github.com/{src['depot']}) |",
          f"| Commit figé | `{src['commit'][:7]}` |",
          f"| Données arrêtées au | {formater(src['date_donnees'], 'date')} |",
          f"| Code de l'étude | [recherche/{e['dossier']}]({DEPOT}/tree/main/recherche/{e['dossier']}) |",
          "", "Pour refaire les calculs, depuis la racine du dépôt :\n",
          f"```bash\npython recherche/{e['dossier']}/etude.py\n```\n"]

    article = e.get("article")
    if article and publiee:
        l.append("## Article\n")
        liens = []
        if article.get("pdf") and (RACINE / article["pdf"]).exists():
            pdf = Path(article["pdf"]).name
            shutil.copy(RACINE / article["pdf"], DOCS / "etudes" / e["slug"] / pdf)
            liens.append(f"[Lire l'article (PDF)]({pdf}){{ .md-button .md-button--primary }}")
        if article.get("word"):
            liens.append(f"[Version Word]({DEPOT}/blob/main/{article['word']}){{ .md-button }}")
        l.append(" ".join(liens) + "\n")

    lignes = [list(x) for x in e.get("avancement_fixe", [])] + avancement(dossier)
    if lignes:
        l += ["## Avancement\n", "| Date | Étape | Événement |", "|---|---|---|"]
        l += [f"| {a} | {_cellule(b)} | {_cellule(c)} |" for a, b, c in lignes]
        l.append("")
    return "\n".join(l)


# --------------------------------------------------------------------------------------------
# Pages communes
# --------------------------------------------------------------------------------------------
def carte(e: dict, themes: dict, prefixe: str) -> str:
    etat = "Publiée" if e.get("publiee") else "En relecture"
    q = " ".join(e["question"].split())
    q = q if len(q) < 190 else q[:187].rsplit(" ", 1)[0] + "…"
    return (f"-   **[{e['titre']}]({prefixe}{e['slug']}/index.md)**\n\n"
            f"    ---\n\n    {q}\n\n"
            f'    <span class="etat {"etat-publiee" if e.get("publiee") else "etat-relecture"}">{etat}</span>'
            f' <span class="theme-etiquette">{themes[e["theme"]]["titre"]}</span>\n')


def page_catalogue(reg: dict, themes: dict) -> str:
    l = ["---\ntitle: Les études\n---\n", "# Les études\n",
         "Chaque étude suit la même procédure : pertinence du sujet, revue de littérature, hypothèses "
         "figées avant tout calcul, code et rédaction, puis relecture. Les résultats ne sont publiés "
         "qu'après la relecture de l'auteur. [Voir la méthode](../methode.md).\n"]
    for t in reg["themes"]:
        es = [e for e in reg["etudes"] if e["theme"] == t["code"]]
        if not es:
            continue
        l += [f"## {t['titre']}\n", t["description"] + "\n", '<div class="grid cards" markdown>\n']
        l += [carte(e, themes, "") for e in es]
        l.append("</div>\n")
    return "\n".join(l)


def bloc_indice(indice: dict | None) -> str:
    if not indice:
        return ('<div class="indice-jour"><p class="surtitre">Indice Fear & Greed BRVM</p>'
                "<p>L'indice du jour est recalculé chaque séance lors de la publication du site.</p>"
                '<p><a class="md-button" href="etudes/fear-greed/index.html">Voir l\'étude</a></p></div>\n')
    a, m, j = indice["date"].split("-")
    jour = f"{int(j)} {MOIS[int(m) - 1]} {a}"
    score = indice["score"]
    couleur = ("#e85d5d" if score < 25 else "#f28c3c" if score < 44 else "#f2ad3a" if score < 55
               else "#7fdcb5" if score < 75 else "#2fb886")
    return (f'<div class="indice-jour" style="--zone:{couleur}">'
            f'<p class="surtitre">Indice Fear & Greed BRVM, séance du {jour}</p>'
            f'<p class="indice-valeur"><span class="score">{_nombre(score, 0)}</span>'
            f'<span class="zone">{html.escape(indice["zone"])}</span></p>'
            '<div class="piste-indice"><i style="width:' + f"{max(2, min(100, score)):.0f}" + '%"></i></div>'
            '<p class="graduation"><span>Peur extrême</span><span>Neutre</span><span>Cupidité extrême</span></p>'
            '<p><a class="md-button md-button--primary" href="indice/fear-greed/index.html">Indice détaillé</a> '
            '<a class="md-button" href="etudes/fear-greed/index.html">L\'étude</a></p></div>\n')


def page_accueil(reg: dict, themes: dict, indice: dict | None) -> str:
    n = len(reg["etudes"])
    np_ = sum(1 for e in reg["etudes"] if e.get("publiee"))
    l = ["---\ntitle: Accueil\nhide:\n  - navigation\n  - toc\n---\n",
         '<div class="accueil-hero" markdown>\n',
         '<div class="accueil-texte" markdown>\n',
         "# Recherche sur la BRVM\n",
         "Études quantitatives sur la Bourse Régionale des Valeurs Mobilières : sentiment, régimes de "
         "marché, liquidité, gestion de portefeuille et réglementation des fonds. Chaque calcul est "
         "reproductible à partir de données publiques figées.\n",
         f"**{n} études**, dont {np_} publiée{'s' if np_ > 1 else ''} et {n - np_} en relecture.\n",
         "[Toutes les études](etudes/index.md){ .md-button .md-button--primary } "
         "[La méthode](methode.md){ .md-button }\n",
         "</div>\n", bloc_indice(indice), "</div>\n"]
    for t in reg["themes"]:
        es = [e for e in reg["etudes"] if e["theme"] == t["code"]]
        if not es:
            continue
        l += [f"## {t['titre']}\n", '<div class="grid cards" markdown>\n']
        l += [carte(e, themes, "etudes/") for e in es]
        l.append("</div>\n")
    l += ["## Outils et données\n", "Les études s'appuient sur des données ouvertes et des outils "
          "publiés à part. [Voir les outils](outils.md).\n"]
    return "\n".join(l)


def page_outils(reg: dict) -> str:
    l = ["---\ntitle: Outils et données\n---\n", "# Outils et données\n",
         "Ces projets ont leur propre dépôt et, pour certains, leur propre page. Ils restent à part "
         "parce que d'autres programmes lisent leurs adresses.\n"]
    for o in reg.get("outils", []):
        l.append(f"## {o['titre']}\n\n{o['description']}\n")
        liens = [f"[Dépôt]({o['depot']}){{ .md-button }}"]
        if o.get("page"):
            liens.insert(0, f"[Page]({o['page']}){{ .md-button .md-button--primary }}")
        l.append(" ".join(liens) + "\n")
    return "\n".join(l)


# --------------------------------------------------------------------------------------------
def indice_du_jour(args) -> dict | None:
    """Copie la page de l'indice et ses fichiers ; rend la dernière valeur, ou None."""
    dossier = None
    if args.indice:
        dossier = ICI / "_indice"
        if dossier.exists():
            shutil.rmtree(dossier)
        subprocess.run([sys.executable, str(RECHERCHE / "fear_greed" / "page" / "publier.py"),
                        "--sortie", str(dossier)], check=True)
    elif args.indice_dir:
        dossier = Path(args.indice_dir)
    if not dossier or not (dossier / "fear_greed.json").exists():
        return None
    cible = DOCS / "indice" / "fear-greed"
    shutil.copytree(dossier, cible)
    # Adresses de l'ancienne page, gardées à la racine
    for f in ("fear_greed.json", "fear_greed.csv"):
        shutil.copy(dossier / f, DOCS / f)
    if (dossier / "etude").exists():
        shutil.copytree(dossier / "etude", DOCS / "etude")
    return json.loads((dossier / "fear_greed.json").read_text(encoding="utf-8"))


def verifier(dossier: Path) -> None:
    fautes = [p for p in dossier.rglob("*.md") if TIRET_CADRATIN in p.read_text(encoding="utf-8")]
    if fautes:
        raise SystemExit("Tiret cadratin dans : " + ", ".join(str(p) for p in fautes))


def main(argv=None) -> None:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--indice", action="store_true", help="recalcule l'indice du jour avec brvm-py")
    a.add_argument("--indice-dir", help="sortie de publier.py déjà calculée")
    a.add_argument("--apercu-tout", action="store_true", help="montre les résultats non publiés")
    a.add_argument("--sans-mkdocs", action="store_true", help="écrit les pages sans construire")
    args = a.parse_args(argv)

    reg = yaml.safe_load((ICI / "etudes.yml").read_text(encoding="utf-8"))
    sources = json.loads((RECHERCHE / "sources.json").read_text(encoding="utf-8"))
    themes = {t["code"]: t for t in reg["themes"]}

    if DOCS.exists():
        shutil.rmtree(DOCS)
    shutil.copytree(ICI / "pages", DOCS)
    shutil.copytree(ICI / "statique", DOCS, dirs_exist_ok=True)

    indice = indice_du_jour(args)
    for e in reg["etudes"]:
        (DOCS / "etudes" / e["slug"]).mkdir(parents=True, exist_ok=True)
        texte = page_etude(e, themes, sources, args.apercu_tout)
        (DOCS / "etudes" / e["slug"] / "index.md").write_text(texte, encoding="utf-8")
    (DOCS / "etudes" / "index.md").write_text(page_catalogue(reg, themes), encoding="utf-8")
    (DOCS / "index.md").write_text(page_accueil(reg, themes, indice), encoding="utf-8")
    (DOCS / "outils.md").write_text(page_outils(reg), encoding="utf-8")
    verifier(DOCS)

    nav = [{"Accueil": "index.md"}]
    etudes = [{"Toutes les études": "etudes/index.md"}]
    for t in reg["themes"]:
        es = [{e["titre"]: f"etudes/{e['slug']}/index.md"} for e in reg["etudes"] if e["theme"] == t["code"]]
        if es:
            etudes.append({t["titre"]: es})
    nav += [{"Études": etudes}, {"Méthode": "methode.md"}, {"Outils et données": "outils.md"}]
    config = {"INHERIT": "mkdocs.yml", "docs_dir": "_docs", "site_dir": "_construit", "nav": nav,
              "copyright": f"© {date.today().year} Dylane NDOUDY-BAMOUENIZO. Les études ne constituent "
                           "pas un conseil en investissement."}
    genere = ICI / "_mkdocs.yml"
    genere.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
    if not args.sans_mkdocs:
        subprocess.run([sys.executable, "-m", "mkdocs", "build", "--strict", "-f", str(genere)],
                       check=True, cwd=ICI)
        print(f"Site écrit dans {SORTIE}")


if __name__ == "__main__":
    main()
