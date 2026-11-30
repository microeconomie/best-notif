#!/usr/bin/env python3
"""Veille des sessions d'Amio (amioclub.com).

Le site est rendu par JavaScript : la page téléchargée contient bien les
liens de réservation de toutes les sessions, mais ni le badge COMPLET ni le
nombre de places restantes, que la page calcule elle-même après avoir
interrogé une fonction publique. On refait ici le même calcul.

Cette fonction renvoie, par date, le nombre de billets individuels (counts)
et le nombre de billets vendus en pack (packs). Leur somme donne le nombre
d'inscrits, qui est sûr et que l'on enregistre.

Le complet se lit à deux endroits, et jamais en le déduisant d'une capacité
inventée.

D'abord le lien de liste d'attente, que le site pose sur les sessions
pleines. Quand il est là, la session est pleine. Mais il ne figure dans la
page servie que pour une partie des cartes : les autres ne le reçoivent
qu'une fois le JavaScript exécuté, hors de portée d'ici. Son absence ne
prouve donc rien, et surtout pas qu'il reste des places. Le 30 novembre
2026, le site affichait quatre sessions pleines sur sept et la page servie
n'en marquait que deux.

Ensuite la jauge. La fonction qui renvoie les billets vendus publie aussi,
sous « jauges », la capacité de certaines dates et leur limite de mise en
vente. Quand elle est là, elle tranche. Elle ne couvrait qu'une date sur
sept ce jour-là, les salles changeant à chaque soirée.

Faute de ces deux signaux, la session reste indéterminée : ni complète, ni
disponible. C'est la seule réponse honnête, et elle protège la règle des 48
heures. Réaffirmer « disponible » à chaque passage sur une session pleine
que nous ne savons pas lire finit par faire dire à la base qu'elle était
encore ouverte douze jours après son complet, et par inventer des remises
en vente qui n'ont jamais eu lieu.
"""
import html
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import veille as v

SITE = "https://amioclub.com"
PAGE = SITE + "/upcoming-sessions"
DISPOS = "https://iwodklhrgkftorthbqxl.supabase.co/functions/v1/get-event-availability"
ETAT = "data/amio_seen.json"
ORGANISATEUR = "Amio"

LIEN = re.compile(r'href="(/checkout\?[^"]+)"', re.IGNORECASE)
BUNDLE = re.compile(r'/assets/(index-[A-Za-z0-9_-]+\.js)')
CLE = re.compile(r"sb_[A-Za-z0-9_-]{20,}")


def catalogue(page):
    """Les sessions annoncées, lues dans les liens de réservation.

    Les apostrophes des titres sont encodées « &#x27; » dans le HTML. Sans
    décodage préalable, le dièse ouvre un fragment d'URL et tout ce qui suit,
    dont l'identifiant de la session, est perdu : les sessions dont le titre
    contient une apostrophe disparaissaient purement et simplement.
    """
    sessions = {}
    for href in LIEN.findall(page):
        lien = html.unescape(href)
        params = urllib.parse.parse_qs(urllib.parse.urlparse(lien).query)
        prendre = lambda k: v.propre(params.get(k, [""])[0])
        cle, titre = prendre("event"), prendre("title")
        if not cle or not titre or cle in sessions:
            continue
        sessions[cle] = {
            "titre": titre,
            # le lien de liste d'attente prouve le complet ; son absence ne
            # prouve pas la disponibilité, d'où None et non False
            "complet": True if "liste-attente" in lien else None,
            "date": prendre("date").split("·")[0].strip(),
            "etiquette_date": prendre("date"),
            "lieu": prendre("venue").split(",")[0][:60],
            "url": SITE + lien,
            "intervenant": " ".join(m.capitalize() for m in cle.split("-")[-2:]) or None,
        }
    return sessions


def cle_api(page):
    """La clé publique d'accès, extraite du code du site."""
    for nom in BUNDLE.findall(page)[:3]:
        try:
            trouve = CLE.search(v.fetch(f"{SITE}/assets/{nom}", essais=2))
        except Exception:
            continue
        if trouve:
            return trouve.group(0)
    return None


def occupation(cle, etiquettes):
    """Inscrits et jauges, par étiquette de date.

    « counts » et « packs » donnent les billets vendus, dont la somme est le
    nombre d'inscrits. « jauges », que ce script ignorait, donne pour les
    dates où le site en publie une sa capacité et sa limite de mise en vente.
    """
    if not cle or not etiquettes:
        return {}, {}
    try:
        rep = json.loads(v.fetch(DISPOS, essais=2, donnees={"dates": etiquettes},
                                 entetes={"Authorization": f"Bearer {cle}"}))
    except Exception as erreur:
        print(f"Compteur d'inscrits indisponible ({type(erreur).__name__}).", file=sys.stderr)
        return {}, {}
    if not rep.get("success"):
        return {}, {}
    comptes, packs = rep.get("counts") or {}, rep.get("packs") or {}
    inscrits = {e: comptes[e] + packs.get(e, 0) for e in comptes if isinstance(comptes[e], int)}
    jauges = {e: j for e, j in (rep.get("jauges") or {}).items() if isinstance(j, dict)}
    return inscrits, jauges


def main():
    page = v.fetch(PAGE)
    sessions = catalogue(page)
    if not sessions:
        print("Aucune session trouvée : site en panne ou structure modifiée ?", file=sys.stderr)
        sys.exit(1)

    occupees, jauges = occupation(cle_api(page),
                                  [s["etiquette_date"] for s in sessions.values()])
    if not occupees:
        print("Pas de nombre d'inscrits ce passage : suivi limité au catalogue.", file=sys.stderr)

    for s in sessions.values():
        etiquette = s.pop("etiquette_date")
        prises = occupees.get(etiquette)
        s["inscrits"] = prises if isinstance(prises, int) else None
        limite = (jauges.get(etiquette) or {}).get("limitePublic")
        if s["complet"] is None and isinstance(limite, int) and isinstance(prises, int):
            # la jauge tranche dans les deux sens : au-delà de la limite mise
            # en vente la session est pleine, en dessous elle a vraiment des
            # places, et c'est la seule occasion de l'affirmer
            s["complet"] = prises >= limite

    etat = v.charger(ETAT)
    premier = etat is None
    etat = etat or {}
    nouveaux, _rouverts, _derniers = v.fusionner(etat, sessions, premier_passage=premier)
    v.sauver(ETAT, etat)

    if premier:
        print(f"Initialisation : {len(sessions)} sessions enregistrées, aucune alerte.")
        return
    v.alerter(ORGANISATEUR, PAGE, [
        ("JUST DROPPED", nouveaux, v.accord(len(nouveaux), "nouvelle session", "nouvelles sessions"), "beer"),
    ])
    connus = sum(1 for s in sessions.values() if s["inscrits"] is not None)
    flous = sum(1 for s in sessions.values() if s["complet"] is None)
    print(v.resumer(ORGANISATEUR, etat, sessions)
          + f", {connus} avec compteur d'inscrits"
          + f", {len(jauges)} avec jauge"
          + (f", {flous} indéterminées" if flous else ""))
    for f in nouveaux.values():
        print("  nouveau :", v.decrire(f))


if __name__ == "__main__":
    main()
