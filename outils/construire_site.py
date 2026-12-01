#!/usr/bin/env python3
# © 2026 Sébastien Reyt — licence GPLv3 (voir ../LICENSE)
"""Construit le site des paillasses d'optique (publication : https://optique.cpge-michelet.fr).

    python3 outils/construire_site.py [DEST]      (DEST par défaut : site/)

DEST reçoit :
    index.html, img/, robots.txt     page d'accueil (sources dans pages/)
    modele/, doc.css, sommaire.js, katex/       page de documentation « Modèle physique » (pages/modele.html)
    schemas/                         figures SVG de la page Modèle (pages/schemas/)
    michelson/ goniometre/ banc-optique/  une page par paillasse, l'app en PLEINE FENÊTRE (index.html)
    commun/                          paillasse.css, les JS des paillasses et leurs moteurs, compteur.js, retour.js, pwa.js
    sw.js                            service worker (liste précachée écrite ici, depuis pages/sw-source.js)
    manifest.webmanifest + un par instrument dans son dossier (icônes 192/512/maskable)

Part des SOURCES (src/_app-*.js, src/_style-paillasse.css), pas d'une sortie déjà construite.
Ni app-commun.js ni style.css : les instruments n'en dépendent pas, et `verifier_dependances`
refuse de construire si une page en appelle un.
Commentaires des fichiers servis : ni pointeur interne ni chemin personnel, refusés par
`verifier_commentaires` (motifs INTERDITS ; le copyright, ligne « © », est seul exempté).
La vérification requiert node + acorn (npm i acorn --no-save) ; sans eux elle est sautée,
avec un message.
Les pages posent `est-prof` (bouton « Prof » du Michelson et du goniomètre, matériel au
choix du banc). Diapos du banc : src/_app-banc-diapos.js, régénéré par src/app_banc_diapos.py.
Fichiers versionnés par ?v=<hash> (cache des navigateurs).
Construit à côté puis permute : jamais de site à moitié écrit.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
ROOT = ICI.parent
# Empreintes des icônes, posées par construire() : les manifests les portent en ?v= et sont
# écrits par manifeste(), appelée depuis là.
VC = {}
SRC = ROOT / "src"
PAGES = ROOT / "pages"
# (dossier servi, clé, méta de l'instrument — app/instrument/bac/niveau + titre affiché dans la barre).
APPS = [
    ("michelson", "michelson", {"app": "paillasse", "instrument": "michelson", "niveau": 1,
                                "titre": "Interféromètre de Michelson"}),
    ("goniometre", "goniometre", {"app": "paillasse", "instrument": "goniometre", "niveau": 1,
                                  "titre": "Spectrogoniomètre"}),
    ("banc-optique", "banc", {"app": "paillasse", "instrument": "banc", "bac": "revisions", "niveau": 1,
                              "titre": "Banc d'optique"}),
]
# Ordre du template : moteurs avant la coque et leurs instruments.
JS = ["app-michelson-coeur.js", "app-paillasse.js", "app-paillasse-michelson.js",
      "app-goniometre-coeur.js", "app-paillasse-goniometre.js", "app-banc-coeur.js", "app-paillasse-banc.js"]
EN_PLUS = ["app-banc-diapos.js"]   # chargé à la demande par le banc, à côté de son script, avec son ?v=
BASE = "https://optique.cpge-michelet.fr"
FOND = "#08090b"   # fond de la salle noire : theme_color et background_color des manifests
# PWA : quatre applications installables, une par manifest — le site et chaque instrument.
NOMS = {"accueil": ("Salle noire", "Salle noire"),
        "michelson": ("Interféromètre de Michelson", "Michelson"),
        "goniometre": ("Spectrogoniomètre", "Goniomètre"),
        "banc": ("Banc d'optique", "Banc d'optique")}
IDENTITES = ("accueil", "michelson", "goniometre", "banc")


def icones_pwa(cle):
    """Les trois PNG d'un manifest (192, 512, 512 maskable) ; noms produits par la fabrique
    d'icônes du dépôt de travail."""
    prefixe = "icone-" if cle == "accueil" else f"icone-{cle}-"
    return [f"{prefixe}192.png", f"{prefixe}512.png", f"{prefixe}maskable-512.png"]


def apple_touch(cle):
    """L'icône « Sur l'écran d'accueil » d'iOS : celle de la page, pas celle du favicon."""
    return "apple-touch-icon.png" if cle == "accueil" else f"apple-touch-icon-{cle}.png"


ICONES = (["favicon.svg", "favicon.ico", "favicon-32.png"]
          + [apple_touch(c) for c in IDENTITES]
          + [f for c in IDENTITES for f in icones_pwa(c)])
DESCRIPTION = {
    "accueil": "Simulations en ligne du banc d'optique, du Michelson et du goniomètre de TP de classe "
               "préparatoire, à régler soi-même dans le navigateur. Sans compte, rien à installer.",
    "michelson": "Simulation de l'interféromètre de Michelson à régler comme en TP : compensatrice, franges, "
                 "anneaux, contact optique, lumière blanche.",
    "goniometre": "Simulation du spectrogoniomètre à régler comme en TP : oculaire, autocollimation, "
                  "collimateur, réseau, prisme, vernier.",
    "banc": "Simulation d'un banc d'optique complet : lentilles, images, rayons de construction, Young, "
            "diffraction, filtrage.",
    "modele": "Le modèle optique des trois instruments, ses approximations et ses sources.",
    "prise-en-main": "Gestes, aides et raccourcis du Michelson, du goniomètre et du banc d'optique.",
}
# Bloc « À propos » repliable de la barre des pages instruments. Ouvert, il donne au visiteur
# deux phrases de contexte ; replié, il reste dans le DOM — Google indexe le contenu d'un
# accordéon même fermé (contrairement au texte masqué en CSS, interdit par ses règles anti-spam).
# C'est le seul texte de contexte des instruments, dont la scène est du canvas (illisible aux robots).
APROPOS = {
    "michelson": "<p>Simulation en ligne de l'interféromètre de Michelson des travaux pratiques : rien n'est "
                  "réglé à l'avance. On tourne les vis, on translate le chariot, et l'œil simulé rend "
                  "compte des franges d'égale épaisseur, des anneaux d'égale inclinaison et du contact optique "
                  "en lumière blanche, avec la raie du sodium ou une source étendue.</p>"
                  "<p>Les figures sont calculées à chaque instant, pas pré-enregistrées — voir le "
                  "<a href=\"../modele/\">modèle physique</a>. Gestes et raccourcis : "
                  "<a href=\"../prise-en-main/\">prise en main</a>.</p>",
    "goniometre": "<p>Simulation en ligne du spectrogoniomètre des travaux pratiques : réglage de l'oculaire, "
                  "autocollimation du collimateur, prisme ou réseau, mesures au vernier au dixième de degré — avec "
                  "les raies du sodium ou de l'arc au mercure. Les spectres sont calculés à chaque instant, "
                  "pas pré-enregistrés.</p>"
                  "<p>Modèle et approximations : <a href=\"../modele/\">modèle physique</a>. Gestes et "
                  "raccourcis : <a href=\"../prise-en-main/\">prise en main</a>.</p>",
    "banc": "<p>Simulation en ligne d'un banc d'optique complet : on pose lampes, lentilles, diaphragmes et "
            "écran sur la maquette, on ouvre les fentes de Young, et l'image se forme — rayons de construction, "
            "diffraction et filtrage calculés à chaque instant, pour préparer ou refaire un TP d'optique.</p>"
            "<p>Modèle et approximations : <a href=\"../modele/\">modèle physique</a>. Gestes et raccourcis : "
            "<a href=\"../prise-en-main/\">prise en main</a>.</p>",
}
# <title> et og:title des instruments : le mot-clé « simulation » n'y figurait pas, et le titre
# du méta (affiché dans la barre de l'app) ne doit pas être retouché — d'où ce dédoublement.
TITRE_SEO = {
    "accueil": "Salle noire — simulations d'optique : Michelson, spectrogoniomètre, banc d'optique",
    "michelson": "Simulation de l'interféromètre de Michelson",
    "goniometre": "Simulation du spectrogoniomètre",
    "banc": "Simulation d'un banc d'optique",
}
# Pages de documentation : (dossier servi, source dans pages/, titre, clé de DESCRIPTION).
DOCS = [("modele", "modele.html", "Modèle physique", "modele"),
        ("prise-en-main", "prise-en-main.html", "Prise en main", "prise-en-main")]
# Figures SVG de la page Modèle (référencées ../schemas/<nom>.svg depuis modele/, vérifiées par verifier_dependances).
SCHEMAS_SERVIS = ("spectres", "vision-reponse", "ddm-ordre2", "blanc-bandes", "moyenne-pixel",
                  "pupilles", "etendue-poids", "tirage-rebours", "onde-propagation", "parallaxe")
# Site indexé (Google) : tout est ouvert sauf l'API (compteur, retours), plan du site déclaré.
ROBOTS = f"User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: {BASE}/sitemap.xml\n"


def manifeste(cle, dossier):
    """Le manifest d'une application (le site ou un instrument), avec ses icônes versionsnées.
    GÉNÉRÉ : les slugs et les `?v=` des icônes en dépendent, un fichier écrit à la main les
    contredirait. Une page d'instrument a son propre `start_url`/`scope` : installée depuis
    elle, l'icône porte l'instrument et ouvre directement dessus."""
    nom, court = NOMS[cle]
    debut = f"/{dossier}/" if dossier else "/"
    ico = [{"src": f"/{f}?v={VC[f]}", "sizes": "192x192" if f.endswith("-192.png") else "512x512",
            "type": "image/png", "purpose": "maskable" if "maskable" in f else "any"} for f in icones_pwa(cle)]
    m = {"name": nom, "short_name": court, "description": DESCRIPTION[cle], "lang": "fr",
         "start_url": debut, "scope": debut, "display": "standalone", "orientation": "any",
         "background_color": FOND, "theme_color": FOND, "icons": ico}
    if cle == "accueil":   # appui long sur l'icône du site : les trois instruments
        m["shortcuts"] = [{"name": NOMS[c][0], "url": f"/{d}/",
                           "icons": [{"src": f"/{icones_pwa(c)[0]}?v={VC[icones_pwa(c)[0]]}",
                                      "sizes": "192x192", "type": "image/png"}]} for d, c, _m in APPS]
    return json.dumps(m, ensure_ascii=False, indent=2) + "\n"


def tete(cle, titre, url, image, rac, pwa):
    """Icônes + Open Graph + JSON-LD d'une page ; `rac` = chemin relatif vers la racine du site.

    `titre` sert ici d'intitulé SEO (<title>/og:title/JSON-LD) : pour les instruments, passer
    TITRE_SEO[cle] — la barre de l'app affiche, elle, le titre du méta. `pwa` = (adresse du
    manifest de la page, nom de son apple-touch) : c'est lui qui décide de l'icône installée."""
    manifeste_url, touch = pwa
    ident = cle if cle in NOMS else "accueil"   # les pages de documentation : application du site
    d = html.escape(DESCRIPTION[cle], quote=True)
    t = html.escape(titre, quote=True)
    ld = {"@context": "https://schema.org", "@type": "WebApplication", "name": titre,
          "url": f"{BASE}{url}", "description": DESCRIPTION[cle],
          "applicationCategory": "EducationalApplication", "inLanguage": "fr",
          "browserRequirements": "Requires JavaScript",
          "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"}}
    ld_txt = json.dumps(ld, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return (f'<link rel="canonical" href="{BASE}{url}">\n'
            f'<link rel="icon" href="{rac}favicon.svg" type="image/svg+xml">\n'
            f'<link rel="icon" href="{rac}favicon-32.png" sizes="32x32" type="image/png">\n'
            # Icône installée : le manifest de la page (site ou instrument) et son apple-touch.
            f'<link rel="manifest" href="{manifeste_url}">\n'
            f'<link rel="apple-touch-icon" href="{rac}{touch}">\n'
            f'<meta name="apple-mobile-web-app-capable" content="yes">\n'
            f'<meta name="apple-mobile-web-app-title" content="{html.escape(NOMS[ident][1], quote=True)}">\n'
            # black-translucent : la page passe sous la barre d'état, les marges sûres la rattrapent.
            '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">\n'
            # color-scheme:dark — la page EST sombre ; le déclarer désactive le « mode sombre forcé »
            # d'Android qui recolore le texte (chiffres des pastilles rendus blanc sur or, donc invisibles).
            '<meta name="color-scheme" content="dark">\n'
            f'<meta name="theme-color" content="{FOND}">\n'
            f'<meta name="description" content="{d}">\n'
            f'<meta property="og:type" content="website">\n'
            f'<meta property="og:locale" content="fr_FR">\n'
            f'<meta property="og:title" content="{t}">\n'
            f'<meta property="og:description" content="{d}">\n'
            f'<meta property="og:url" content="{BASE}{url}">\n'
            f'<meta property="og:image" content="{BASE}/img/{image}">\n'
            f'<meta property="og:image:width" content="1200">\n'
            f'<meta property="og:image:height" content="630">\n'
            f'<meta property="og:image:alt" content="{t}">\n'
            f'<meta name="twitter:card" content="summary_large_image">\n'
            f'<script type="application/ld+json">{ld_txt}</script>\n')

PAGE_APP = """<!doctype html>
<!-- © 2026 Sébastien Reyt — page générée, ne pas éditer -->
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="index, follow">
<title>{titre_seo}</title>
{tete}<link rel="stylesheet" href="../commun/paillasse.css?v={v_css}">
<style>
  *, *::before, *::after {{ box-sizing:border-box; }}
  a {{ color:inherit; text-decoration:none; }}
  svg {{ display:block; }}
  @media (prefers-reduced-motion: reduce) {{ * {{ transition:none !important; }} }}
  html, body {{ margin:0; height:100%; background:#08090b; overflow:hidden; }}
  /* viewport-fit=cover : installée, la page occupe tout l'écran, y compris sous l'encoche et
     la barre d'état ; c'est ici que la barre se décale, et les marges sûres du bas sont
     traitées par la feuille des paillasses (env(safe-area-inset-bottom)). */
  .op-barre {{ position:fixed; top:0; left:0; right:0; height:calc(32px + env(safe-area-inset-top)); z-index:10;
    display:flex; align-items:center; gap:14px; padding:env(safe-area-inset-top) 14px 0;
    background:#0c0f13; border-bottom:1px solid #1b1f25; font:13px/1 system-ui, sans-serif; color:#8a939f; }}
  .op-barre a {{ color:#c9cfd8; text-decoration:none; }}
  .op-barre a:hover {{ color:#e0b84c; }}
  .op-barre b {{ color:#eef1f5; font-weight:600; }}
  .op-app {{ position:fixed; top:calc(33px + env(safe-area-inset-top)); left:0; right:0; bottom:0; }}
  .op-app .pl-licence {{ display:none; }}
  .op-barre {{ white-space:nowrap; overflow:hidden; }}
  .op-barre b {{ overflow:hidden; text-overflow:ellipsis; }}
  .op-app {{ background:#08090b; }}
  /* « À propos » repliable : texte de contexte lisible par les robots, discret pour le visiteur.
     Panneau en position:fixed car la barre a overflow:hidden (il serait clippé sinon). */
  .op-barre .op-apropos {{ margin-left:auto; }}
  .op-apropos summary {{ cursor:pointer; list-style:none; user-select:none; white-space:nowrap; color:#6e7783; font-size:12px; }}
  .op-apropos summary::-webkit-details-marker {{ display:none; }}
  .op-apropos[open] summary {{ color:#e0b84c; }}
  .op-apropos-panneau {{ position:fixed; top:calc(33px + env(safe-area-inset-top)); right:10px; width:360px; max-width:calc(100vw - 20px); z-index:9;
    background:#0c0f13; border:1px solid #1b1f25; border-radius:8px; padding:13px 16px 15px;
    font:13.5px/1.55 system-ui, sans-serif; color:#8a939f; text-align:left; white-space:normal; }}
  .op-apropos-panneau a {{ color:#e0b84c; }}
  .op-apropos-panneau a:hover {{ color:#f0d28a; }}
  .op-apropos-panneau p {{ margin:0 0 9px; }}
  .op-apropos-panneau p:last-child {{ margin-bottom:0; }}
  .op-app .atelier-scene {{ display:none; }}
  @media (max-width:700px) {{ .op-barre .op-lic {{ display:none; }} }}
  .op-barre .op-lic {{ margin-left:14px; color:#6e7783; font-size:12px; }}
</style>
</head>
<body class="est-prof" data-app="{cle}">
<header class="op-barre"><a href="../">&larr; Accueil</a><b>{titre}</b><details class="op-apropos"><summary>&Agrave; propos de la simulation</summary><div class="op-apropos-panneau">{apropos}</div></details><a class="op-lic" href="https://github.com/sebreyt/salle-noire/blob/main/LICENSE">&copy; S. Reyt &middot; GPLv3</a></header>
<section class="pane-exp paillasse-on app-signature op-app"><div class="atelier-scene"></div></section>
{scripts}
<script>
(function () {{
  var meta = {meta};
  var esc = function (s) {{ return String(s).replace(/[&<>"']/g, function (c) {{ return "&#" + c.charCodeAt(0) + ";"; }}); }};
  var scene = document.querySelector(".atelier-scene");
  try {{ window.VITRINE_APPS.paillasse.monter({{ scene: scene, meta: meta, esc: esc }}); }}
  catch (e) {{ scene.textContent = "Erreur au chargement de l'instrument : " + (e.message || e); }}
}})();
</script>
<script src="../commun/pwa.js?v={v_pwa}"></script>
<script src="../commun/compteur.js?v={v_cpt}"></script>
<script src="../commun/retour.js?v={v_ret}"></script>
</body>
</html>
"""


def empreinte(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()[:10]


# Motifs refusés dans les commentaires des fichiers servis (le site public est lu par des inconnus) :
# pointeurs vers la doc interne, noms et chemins personnels, reste de l'écosystème. Le copyright (ligne « © »)
# porte le nom de l'auteur, il est seul exempté.
INTERDITS = re.compile(r"SPEC-|\blots? \d|\blot [A-Z]\d|Sébastien|Édouard|/data/|/home/|~/|\b[Vv]itrine\b|Michelet|"
                       r"\batelier\b|maquette-|CLAUDE\.md|LICENCE-|\bTODO\b|_test\.(?:py|js|mjs)\b|_reference\.py|"
                       r"generate\.py|recherche\.py|Nextcloud|Pyodide|\.meta\.yaml|\bskill\b|20\d\d-\d\d-\d\d")
SERVIS_JS = ["src/_" + f for f in JS + EN_PLUS] + [f"pages/{f}" for f in ("compteur.js", "retour.js", "sommaire.js")]
SERVIS_AUTRES = ["src/_style-paillasse.css", "pages/doc.css", "pages/index.html",
                 "pages/modele.html", "pages/prise-en-main.html"]

# Extraction de commentaires (JS : acorn — une chaîne n'est jamais prise pour un commentaire).
NODE_EXTRAIRE = r"""
const acorn = require(process.argv[1] + '/acorn');
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const out = [];
acorn.parse(src, {ecmaVersion: 'latest', sourceType: 'script', allowHashBang: true, locations: true,
  allowReturnOutsideFunction: true,
  onComment: (bloc, texte, debut, fin, l0) => out.push({debut, fin, ligne: l0.line, colonne: l0.column})});
console.log(JSON.stringify(out));
"""


def commentaires(rel: str) -> list[dict]:
    """[{debut, fin, ligne, colonne, texte}] du fichier (offsets en caractères)."""
    p = ROOT / rel
    src = p.read_text(encoding="utf-8")
    if rel.endswith(".js"):
        r = subprocess.run(["node", "-e", NODE_EXTRAIRE, str(ROOT / "node_modules"), str(p)],
                           capture_output=True, text=True, check=True)
        res = json.loads(r.stdout)
    else:
        if rel.endswith(".css"):
            motifs = [r"/\*.*?\*/"]
        else:
            motifs = [r"<!--.*?-->", r"/\*.*?\*/", r"(?<![:\"'\\])//[^\n]*"]
        res = []
        for m in re.finditer("|".join(motifs), src, flags=re.S):
            debut = m.start()
            ligne = src.count("\n", 0, debut) + 1
            colonne = debut - (src.rfind("\n", 0, debut) + 1)
            res.append({"debut": debut, "fin": m.end(), "ligne": ligne, "colonne": colonne})
    for c in res:
        c["texte"] = src[c["debut"]:c["fin"]]
    return res


def verifier_commentaires() -> None:
    """Refuse de construire si un commentaire servi contient un motif d'INTERDITS."""
    if not (shutil.which("node") and (ROOT / "node_modules" / "acorn").exists()):
        print("  (contrôle des commentaires sauté : node/acorn absents — npm i acorn --no-save)")
        return
    fautes = []
    for rel in SERVIS_JS + SERVIS_AUTRES:
        for c in commentaires(rel):
            for k, ligne in enumerate(c["texte"].split("\n")):
                m = None if "©" in ligne else INTERDITS.search(ligne)
                if m:
                    fautes.append(f"  {rel}:{c['ligne'] + k} « {m.group(0)} » : {ligne.strip()[:100]}")
    if fautes:
        sys.exit("Commentaires à nettoyer avant publication (site public) :\n" + "\n".join(fautes))


def liste_precache(v):
    """Ce que le service worker garde dès l'installation : l'accueil, les trois pages
    d'instrument et TOUT ce qu'elles chargent. Les pages de documentation, les figures et les
    images restent en cache à l'usage (l'ordre compte : il fait la version du cache)."""
    pages = [f"/{d}/" for d, _c, _m in APPS]
    liste = ["/", "/index.html"] + [x for page in pages for x in (page, page + "index.html")]
    liste += ["/manifest.webmanifest"] + [f"/{d}/manifest.webmanifest" for d, _c, _m in APPS]
    liste += ["/favicon.svg"] + [f"/{f}" for f in ICONES if f.endswith(".png")]
    liste += [f"/commun/{f}?v={v[f]}" for f in JS + ["paillasse.css", "compteur.js", "retour.js", "pwa.js"]]
    return liste


def sw_texte(liste, source):
    """Le service worker servi (`/sw.js`) : `pages/sw-source.js` avec sa liste précachée et la
    version du cache, empreinte de la liste. `sw.js` change donc d'octets à chaque publication
    qui change un fichier, et le navigateur installe la nouvelle version."""
    version = hashlib.sha1("\n".join(liste).encode("utf-8")).hexdigest()[:10]
    corps = "[\n" + "".join(f'  "{u}",\n' for u in liste) + "]"
    return source.replace("__PRECACHE__", corps).replace("__VERSION__", version)


def verifier_dependances(dest: Path) -> None:
    """Les pages du site ne chargent que ce qu'il contient. Les adresses absolues (`/sw.js`,
    `/manifest.webmanifest`, icônes des manifests) se résolvent depuis la racine du site."""
    for page in dest.rglob("*.html"):
        t = page.read_text(encoding="utf-8")
        for ref in re.findall(r'(?:src|href)="([^"#?]+)', t):
            if ref.startswith(("http:", "https:", "data:", "mailto:")):
                continue
            cible = (dest / ref.lstrip("/")) if ref.startswith("/") else (page.parent / ref)
            if not cible.resolve().exists():
                sys.exit(f"{page.relative_to(dest)} : {ref} introuvable dans le site construit")


def verifier_pwa(dest: Path) -> None:
    """Les quatre manifests, leurs icônes et le service worker : tout est là et cohérent.

    Un fichier servi ajouté sans passer par la liste précachée ne serait pas mis en cache : la
    paillasse ne démarrerait pas hors ligne, sans autre erreur qu'un écran noir."""
    for man in ["manifest.webmanifest"] + [f"{d}/manifest.webmanifest" for d, _c, _m in APPS]:
        p = dest / man
        if not p.exists():
            sys.exit(f"manifest manquant : {man}")
        m = json.loads(p.read_text(encoding="utf-8"))
        for cle in ("name", "short_name", "start_url", "scope", "display", "icons", "lang"):
            if not m.get(cle):
                sys.exit(f"{man} : clé {cle} absente")
        if m["display"] != "standalone" or not {"any", "maskable"} <= {i.get("purpose") for i in m["icons"]}:
            sys.exit(f"{man} : display ou icônes (any + maskable) incorrects")
        for ic in m["icons"] + [i for s in m.get("shortcuts", []) for i in s["icons"]]:
            if not (dest / ic["src"].split("?")[0].lstrip("/")).exists():
                sys.exit(f"{man} : icône {ic['src']} absente du site")
    sw = dest / "sw.js"
    if not sw.exists():
        sys.exit("sw.js absent : le site ne s'installerait ni ne s'ouvrirait hors ligne")
    t = sw.read_text(encoding="utf-8")
    if "__VERSION__" in t or "__PRECACHE__" in t:
        sys.exit("sw.js : liste ou version non substituée")
    for u in re.findall(r'^  "(/[^"]*)",$', t, re.M):
        if not (dest / u.split("?")[0].lstrip("/")).exists():
            sys.exit(f"sw.js : {u} précachée mais absente du site")


def construire(dest: Path) -> None:
    verifier_commentaires()
    neuf = dest.with_name(dest.name + ".new")
    shutil.rmtree(neuf, ignore_errors=True)
    (neuf / "commun").mkdir(parents=True)
    for f in JS + EN_PLUS:
        shutil.copy2(SRC / ("_" + f), neuf / "commun" / f)
    shutil.copy2(SRC / "_style-paillasse.css", neuf / "commun" / "paillasse.css")
    shutil.copy2(PAGES / "compteur.js", neuf / "commun" / "compteur.js")
    shutil.copy2(PAGES / "retour.js", neuf / "commun" / "retour.js")
    shutil.copytree(PAGES / "img", neuf / "img")
    shutil.copytree(PAGES / "katex", neuf / "katex")
    shutil.copy2(PAGES / "doc.css", neuf / "doc.css")
    shutil.copy2(PAGES / "sommaire.js", neuf / "sommaire.js")
    (neuf / "schemas").mkdir()
    for fig in SCHEMAS_SERVIS:
        shutil.copy2(PAGES / "schemas" / (fig + ".svg"), neuf / "schemas" / (fig + ".svg"))
    shutil.copy2(PAGES / "pwa.js", neuf / "commun" / "pwa.js")
    for f in ICONES:
        shutil.copy2(PAGES / f, neuf / f)
    v_docs = {"doc.css": empreinte(neuf / "doc.css"), "sommaire.js": empreinte(neuf / "sommaire.js"),
          "compteur.js": empreinte(neuf / "commun" / "compteur.js")}
    v = {f: empreinte(neuf / "commun" / f) for f in JS + ["paillasse.css", "compteur.js", "retour.js", "pwa.js"]}
    VC.update({f: empreinte(neuf / f) for f in ICONES if f.endswith(".png")})
    (neuf / "manifest.webmanifest").write_text(manifeste("accueil", None), encoding="utf-8")
    for dossier, cle_app, _meta in APPS:   # une application installable par instrument
        (neuf / dossier).mkdir(exist_ok=True)
        (neuf / dossier / "manifest.webmanifest").write_text(manifeste(cle_app, dossier), encoding="utf-8")
    for dossier, src, titre, cle in DOCS:
        page = (PAGES / src).read_text(encoding="utf-8")
        # CSS/JS versionnés : cache heuristique des téléphones sinon (le HTML est no-cache, le CSS non)
        page = page.replace('href="../doc.css"', f'href="../doc.css?v={v_docs["doc.css"]}"')
        page = page.replace('src="../sommaire.js"', f'src="../sommaire.js?v={v_docs["sommaire.js"]}"')
        page = page.replace('src="../commun/compteur.js"', f'src="../commun/compteur.js?v={v_docs["compteur.js"]}"')
        page = page.replace("</head>", tete(cle, titre, f"/{dossier}/", "apercu.jpg", "../",
                                             ("/manifest.webmanifest", apple_touch("accueil"))) + "</head>", 1)
        page = page.replace("</body>", f'<script src="../commun/pwa.js?v={v["pwa.js"]}"></script>\n</body>', 1)
        (neuf / dossier).mkdir()
        (neuf / dossier / "index.html").write_text(page, encoding="utf-8")
    (neuf / "robots.txt").write_text(ROBOTS, encoding="utf-8")
    urls = ["/"] + [f"/{d}/" for d, _, _, _ in DOCS] + [f"/{d}/" for d, _, _ in APPS]
    (neuf / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{BASE}{u}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    accueil = (PAGES / "index.html").read_text(encoding="utf-8")
    accueil = accueil.replace('src="commun/compteur.js"', f'src="commun/compteur.js?v={v["compteur.js"]}"')
    accueil = accueil.replace('src="commun/retour.js"', f'src="commun/retour.js?v={v["retour.js"]}"')
    # Vignettes animées de l'accueil : versionnées comme le reste (sinon le cache heuristique
    # garde les vignettes fixes après qu'elles sont devenues animées, le HTML seul est no-cache).
    for cle in ("michelson", "goniometre", "banc"):
        for nom, attr in ((f"{cle}-fixe", "src"), (cle, "data-anim")):   # fixe d'office, animée au survol
            accueil = accueil.replace(f'{attr}="img/{nom}.webp"',
                                      f'{attr}="img/{nom}.webp?v={empreinte(neuf / "img" / f"{nom}.webp")}"')
    accueil = accueil.replace("</head>", tete("accueil", TITRE_SEO["accueil"], "/", "apercu.jpg", "",
                                              ("/manifest.webmanifest", apple_touch("accueil"))) + "</head>", 1)
    accueil = accueil.replace("</body>", f'<script src="commun/pwa.js?v={v["pwa.js"]}"></script>\n</body>', 1)
    (neuf / "index.html").write_text(accueil, encoding="utf-8")
    scripts = "\n".join(f'<script src="../commun/{f}?v={v[f]}"></script>' for f in JS)
    for dossier, cle, meta in APPS:
        (neuf / dossier).mkdir(exist_ok=True)   # déjà posé par le manifest de l'instrument
        (neuf / dossier / "index.html").write_text(PAGE_APP.format(
            titre_seo=html.escape(TITRE_SEO[cle]), titre=html.escape(meta.get("titre") or cle), cle=cle,
            tete=tete(cle, TITRE_SEO[cle], f"/{dossier}/", f"apercu-{cle}.jpg", "../",
                      (f"/{dossier}/manifest.webmanifest", apple_touch(cle))),
            v_css=v["paillasse.css"], v_cpt=v["compteur.js"], v_ret=v["retour.js"], v_pwa=v["pwa.js"],
            scripts=scripts, meta=json.dumps(meta, ensure_ascii=False), apropos=APROPOS[cle]), encoding="utf-8")
    # Service worker en dernier : sa liste précachée décrit le site complet (pages, scripts
    # versionnés, icônes), et sa version est l'empreinte de cette liste.
    (neuf / "sw.js").write_text(sw_texte(liste_precache(v), (PAGES / "sw-source.js").read_text(encoding="utf-8")),
                                encoding="utf-8")
    verifier_dependances(neuf)
    verifier_pwa(neuf)
    vieux = dest.with_name(dest.name + ".old")
    shutil.rmtree(vieux, ignore_errors=True)
    if dest.exists():
        dest.rename(vieux)
    neuf.rename(dest)
    shutil.rmtree(vieux, ignore_errors=True)


if __name__ == "__main__":
    dest = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else ROOT / "site"
    construire(dest)
    print(f"Site construit dans {dest}")
