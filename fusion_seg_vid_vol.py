#!/usr/bin/env python3
"""Fusionne les segments video d'un vol, camera par camera.

Usage : python3 fusion_seg_vid_vol.py /home/nicolasmainsant/enregistrements/vol007

Les segments reellement continus sont fusionnes en un seul fichier, ecrit
dans un sous-dossier fusion/. Une interruption du flux coupe la serie :
on obtient alors un fichier par troncon continu, suffixe _A, _B, etc.
Un rapport texte est ecrit a cote, et les segments d'origine ne sont
effaces que si tout s'est bien passe pour la camera concernee.
"""

import os
import re
import subprocess
import sys

# ---------------- Reglages ----------------
FFMPEG = "/home/nicolasmainsant/camrec/bin/ffmpeg"

NOM_SOUS_DOSSIER = "fusion"

TOLERANCE_CONTINUITE_S = 5.0   # ecart admis entre deux segments continus
TOLERANCE_DUREE_S = 2.0        # ecart admis sur la duree du fichier fusionne
MARGE_DISQUE_GO = 1.0          # place libre exigee en plus du fichier produit

MOTIF_SEGMENT = re.compile(r"^cam(\d+)_(\d+)\.mkv$")
# ------------------------------------------


def duree_s(chemin):
    """Duree du fichier en secondes, ou None s'il est illisible."""
    resultat = subprocess.run(
        ["ffprobe", "-v", "error",
         "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1",
         chemin],
        capture_output=True, text=True, check=False)
    try:
        return float(resultat.stdout.strip())
    except ValueError:
        return None


def place_libre_go(chemin):
    infos = os.statvfs(chemin)
    return infos.f_bavail * infos.f_frsize / 1e9


def segments_par_camera(dossier):
    """{ '51': [nom_fichier, ...] } trie par numero de segment."""
    par_camera = {}
    for nom in os.listdir(dossier):
        trouve = MOTIF_SEGMENT.match(nom)
        if trouve:
            par_camera.setdefault(trouve.group(1), []).append(nom)

    for camera in par_camera:
        par_camera[camera].sort(key=lambda nom: int(MOTIF_SEGMENT.match(nom).group(2)))
    return par_camera


def inspecter(dossier, noms):
    """Retourne (segments_valides, noms_ecartes).

    Un segment valide est un dictionnaire : nom, duree, fermeture, taille.
    """
    valides = []
    ecartes = []
    for nom in noms:
        chemin = os.path.join(dossier, nom)
        duree = duree_s(chemin)
        if duree is None or duree <= 0:
            ecartes.append(nom)
            continue
        valides.append({
            "nom": nom,
            "duree": duree,
            "fermeture": os.path.getmtime(chemin),
            "taille": os.path.getsize(chemin),
        })
    return valides, ecartes


def grouper_en_troncons(segments):
    """Coupe la liste des segments a chaque interruption du flux.

    Deux segments se suivent si l'ecart entre leurs instants de fermeture
    correspond a la duree du second. Sinon il y a eu un trou.
    Retourne (troncons, interruptions).
    """
    if not segments:
        return [], []

    troncons = [[segments[0]]]
    interruptions = []

    for precedent, courant in zip(segments, segments[1:]):
        ecart = courant["fermeture"] - precedent["fermeture"]
        trou = ecart - courant["duree"]

        if trou > TOLERANCE_CONTINUITE_S:
            interruptions.append({
                "apres": precedent["nom"],
                "avant": courant["nom"],
                "duree_trou": trou,
            })
            troncons.append([courant])
        else:
            troncons[-1].append(courant)

    return troncons, interruptions


def fusionner(dossier, segments, sortie):
    """Fusionne les segments en un seul fichier. Retourne True si c'est fait."""
    if os.path.exists(sortie):
        return True                      # deja fait lors d'un passage precedent

    liste = sortie + ".liste.txt"
    with open(liste, "w") as fichier:
        for segment in segments:
            chemin = os.path.join(dossier, segment["nom"])
            fichier.write("file '%s'\n" % chemin)

    partiel = sortie + ".partiel.mkv"
    resultat = subprocess.run(
        [FFMPEG, "-v", "error", "-y",
         "-f", "concat", "-safe", "0", "-i", liste,
         "-c", "copy", partiel],
        check=False)
    os.remove(liste)

    if resultat.returncode != 0 or not os.path.exists(partiel):
        if os.path.exists(partiel):
            os.remove(partiel)
        return False

    os.replace(partiel, sortie)
    return True


def traiter_camera(dossier, sortie_dossier, prefixe_vol, camera, noms, rapport):
    """Traite une camera. Retourne la liste des segments a effacer."""
    rapport.append("")
    rapport.append("=== Camera %s ===" % camera)

    segments, ecartes = inspecter(dossier, noms)

    for nom in ecartes:
        rapport.append("  ECARTE (illisible, conserve) : %s" % nom)

    if not segments:
        rapport.append("  Aucun segment exploitable.")
        return []

    troncons, interruptions = grouper_en_troncons(segments)

    for trou in interruptions:
        rapport.append("  INTERRUPTION de %.1f s entre %s et %s"
                       % (trou["duree_trou"], trou["apres"], trou["avant"]))

    suffixes = [""] if len(troncons) == 1 else \
        ["_" + chr(ord("A") + i) for i in range(len(troncons))]

    a_effacer = []
    tout_va_bien = not ecartes

    for troncon, suffixe in zip(troncons, suffixes):
        nom_sortie = "%s_cam%s%s.mkv" % (prefixe_vol, camera, suffixe)
        sortie = os.path.join(sortie_dossier, nom_sortie)
        attendue = sum(segment["duree"] for segment in troncon)
        taille_go = sum(segment["taille"] for segment in troncon) / 1e9

        if not os.path.exists(sortie):
            libre = place_libre_go(dossier)
            if libre < taille_go + MARGE_DISQUE_GO:
                rapport.append("  PLACE INSUFFISANTE pour %s : %.1f Go libres, "
                               "%.1f Go necessaires" % (nom_sortie, libre, taille_go))
                tout_va_bien = False
                continue

        if not fusionner(dossier, troncon, sortie):
            rapport.append("  ECHEC de la fusion vers %s" % nom_sortie)
            tout_va_bien = False
            continue

        obtenue = duree_s(sortie)
        if obtenue is None or abs(obtenue - attendue) > TOLERANCE_DUREE_S:
            rapport.append("  DUREE INCOHERENTE pour %s : %s s au lieu de %.1f s"
                           % (nom_sortie, obtenue, attendue))
            tout_va_bien = False
            continue

        rapport.append("  %s : %d segments, %.1f s" % (nom_sortie, len(troncon), obtenue))
        a_effacer.extend(segment["nom"] for segment in troncon)

    if not tout_va_bien:
        rapport.append("  Segments d'origine conserves (un probleme est survenu).")
        return []

    return a_effacer


def main():
    if len(sys.argv) != 2:
        print("Usage : fusion_seg_vid_vol.py <dossier du vol>")
        return 1

    dossier = os.path.abspath(sys.argv[1])
    if not os.path.isdir(dossier):
        print("Dossier introuvable : " + dossier)
        return 1

    prefixe_vol = os.path.basename(dossier)
    par_camera = segments_par_camera(dossier)

    if not par_camera:
        print("Aucun segment a fusionner dans " + dossier)
        return 0

    sortie_dossier = os.path.join(dossier, NOM_SOUS_DOSSIER)
    os.makedirs(sortie_dossier, exist_ok=True)

    rapport = ["Rapport de fusion : " + prefixe_vol]
    total_efface = 0

    for camera in sorted(par_camera):
        a_effacer = traiter_camera(dossier, sortie_dossier, prefixe_vol,
                                   camera, par_camera[camera], rapport)
        # Effacement camera par camera : libere la place pour la suivante.
        for nom in a_effacer:
            os.remove(os.path.join(dossier, nom))
        total_efface += len(a_effacer)

    rapport.append("")
    rapport.append("Segments d'origine effaces : %d" % total_efface)

    texte = "\n".join(rapport) + "\n"
    with open(os.path.join(sortie_dossier, prefixe_vol + "_rapport.txt"), "w") as fichier:
        fichier.write(texte)

    print(texte)
    return 0


if __name__ == "__main__":
    sys.exit(main())
