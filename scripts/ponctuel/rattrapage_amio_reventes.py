#!/usr/bin/env python3
"""Rattrapage ponctuel : cinq remises en vente d'Amio qui n'ont jamais eu lieu.

Le 24 novembre 2026 à 11h14, cinq sessions d'Amio sont passées de complète à
disponible en une minute. Aucune ne s'était vidée : chacune comptait plus
d'inscrits à sa prétendue remise en vente qu'au moment de son complet. Le
lien de liste d'attente, seul signal de complet du script, avait simplement
cessé de figurer dans la page servie pour une partie des cartes, et son
absence valait « disponible ».

La lecture est corrigée ailleurs : son absence ne vaut plus rien. Restent les
traces en base, et elles comptent, car « dispo_le » est le champ sur lequel
repose la règle des 48 heures. En l'état, la base affirme qu'« Anxiété,
pression sociale » était encore ouverte le 30 novembre alors qu'elle est
complète depuis le 17.

On remet donc chaque fiche dans l'état qu'elle avait au passage précédent,
celui du 24 novembre à 10h20, lu dans le commit b2260799 :

- « complet » repasse à vrai ;
- « dispo_le » retrouve sa valeur d'alors, ou disparaît là où il n'y en avait
  pas, ces sessions ayant été découvertes déjà complètes ;
- « rouvert_le » et l'entrée « revente » du journal sont retirés.

« complet_le » et « complet_marge_h » n'ont jamais bougé : ils sont gelés au
premier complet, et les deux marges mesurées, 8,6 et 8,4 heures, restent
celles d'alors.

Les Causeries ont cinq fiches dans la même forme apparente, un « dispo_le »
postérieur au complet. Elles ne sont pas touchées : là, des places sont
réellement revenues, une à trois, reprises dans la journée, et leur base
publie un nombre de places restantes qui le dit.
"""
import json
import os
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(RACINE, "scripts"))
os.chdir(RACINE)

import veille as v

ETAT = "data/amio_seen.json"
BASCULE = "2026-11-24T11:14"

# clé : « dispo_le » tel qu'il était au passage du 24/11 à 10h20
AVANT = {
    "anxiete-monia-djillali": "2026-11-17T13:06",
    "defense-johanic-galode": None,
    "fonds-marins-guillaume-pitron": "2026-11-18T12:56",
    "legiste-nicolas-gmati": None,
    "passage-a-lacte-emma-christiaen-oliveira-2": None,
}


def main():
    etat = v.charger(ETAT) or {}
    refaites, ignorees = [], []
    for cle, dispo in AVANT.items():
        fiche = etat.get(cle)
        if fiche is None:
            print(f"? clé absente de l'état : {cle}", file=sys.stderr)
            continue
        if not (fiche.get("rouvert_le") or "").startswith(BASCULE):
            ignorees.append(cle)
            continue
        fiche["complet"] = True
        if dispo:
            fiche["dispo_le"] = dispo
        else:
            fiche.pop("dispo_le", None)
        fiche.pop("rouvert_le", None)
        fiche["journal"] = [x for x in (fiche.get("journal") or [])
                            if not (len(x) > 1 and x[1] == "revente" and str(x[0]).startswith(BASCULE))]
        refaites.append((cle, dispo, fiche.get("complet_le"), fiche.get("complet_marge_h")))

    if refaites:
        v.sauver(ETAT, etat)
    print(f"{len(refaites)} fiches remises d'aplomb :")
    for cle, dispo, complet_le, marge in refaites:
        print(f"  {cle}")
        print(f"      complet_le={complet_le}  dispo_le={dispo!r}  marge={marge}")
    for cle in ignorees:
        print(f"  = deja d'aplomb, laissee telle quelle : {cle}")


if __name__ == "__main__":
    main()
