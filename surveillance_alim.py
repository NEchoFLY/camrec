#!/usr/bin/env python3
"""Surveillance de l'alimentation, de l'espace disque et du Wi-Fi.

Arrete et relance les enregistrements selon la presence du secteur,
eteint la Jetson quand la batterie est faible, fait de la place sur le
disque en effacant les vols des sorties precedentes, lance la fusion
des segments a la fin d'un vol, et n'allume le point d'acces Wi-Fi
qu'une fois le vol termine. Eteint aussi la Jetson a la demande
du bouton de la page web.
"""

import os
import shutil
import subprocess
import time

from ina219 import INA219

# ---------------- Reglages ----------------
I2C_BUS = 7
I2C_ADDR = 0x41

SEUIL_COURANT_A = -0.2     # en dessous : on est sur batterie
SEUIL_TENSION_V = 10.2     # en dessous : batterie faible
SEUIL_DISQUE_GO = 10       # en dessous : il faut faire de la place

PERIODE_S = 0.2                    # intervalle entre deux mesures
MESURES_COUPURE = 3                # 3 x 0.2 s = 0.6 s
MESURES_RETOUR = 50                # 50 x 0.2 s = 10 s
MESURES_BATTERIE_BASSE = 25        # 25 x 0.2 s = 5 s
MESURES_DISQUE = 50                # 50 x 0.2 s = 10 s
MESURES_FIN_VOL = 600              # 600 x 0.2 s = 2 min sans secteur

RACINE = "/home/nicolasmainsant/enregistrements"
FICHIER_PREMIER_VOL = RACINE + "/premier_vol.txt"
FICHIER_SESSION = RACINE + "/session_courante.txt"

FUSION = "/home/nicolasmainsant/camrec/fusion_seg_vid_vol.py"
FICHIER_ATELIER = "/home/nicolasmainsant/camrec/mode_atelier"
FICHIER_DEMANDE = "/home/nicolasmainsant/camrec/demande_extinction"
POINT_ACCES = "hotspot-video"

CAMERAS = ["camera@51.service", "camera@52.service",
           "camera@53.service", "camera@54.service"]
SESSION = "nouvelle-session.service"
# ------------------------------------------


def journal(message):
    print(message, flush=True)


def systemctl(action, services):
    subprocess.run(["systemctl", action] + services, check=False)


# ---------------- Wi-Fi ----------------

def nmcli(arguments):
    """Lance une commande nmcli. Renvoie True si elle a reussi."""
    resultat = subprocess.run(["nmcli"] + arguments, check=False)
    return resultat.returncode == 0


def mode_atelier():
    return os.path.exists(FICHIER_ATELIER)


def couper_wifi():
    if mode_atelier():
        return
    nmcli(["radio", "wifi", "off"])


def allumer_point_acces():
    if mode_atelier():
        journal("Mode atelier : Wi-Fi laisse tel quel")
        return

    nmcli(["radio", "wifi", "on"])
    for essai in range(3):
        time.sleep(3)                  # laisse a la puce le temps de demarrer
        if nmcli(["connection", "up", POINT_ACCES]):
            journal("Point d'acces allume")
            return
    journal("ECHEC de l'allumage du point d'acces")


# ---------------- Fusion de fin de vol ----------------

def dossier_du_vol():
    try:
        with open(FICHIER_SESSION) as fichier:
            return fichier.read().strip()
    except OSError:
        return None


def lancer_fusion(dossier):
    """Lance la fusion en arriere-plan, sans attendre sa fin."""
    if not dossier or not os.path.isdir(dossier):
        return
    journal("Lancement de la fusion de " + dossier)
    subprocess.Popen(["python3", FUSION, dossier],
                     stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


# ---------------- Enregistrement ----------------

def arreter_enregistrement():
    journal("Coupure secteur : arret des enregistrements")
    dossier = dossier_du_vol()
    systemctl("stop", CAMERAS)
    systemctl("stop", [SESSION])
    lancer_fusion(dossier)


def demarrer_enregistrement():
    journal("Nouveau vol : demarrage des enregistrements")
    systemctl("start", CAMERAS)


def arreter_pour_disque_plein():
    # Pas de fusion ici : elle a besoin de place, et c'est ce qui manque.
    journal("Plus rien a effacer : arret des enregistrements")
    systemctl("stop", CAMERAS)
    systemctl("stop", [SESSION])


def eteindre(motif):
    # Pas de fusion ici : l'extinction est imminente.
    journal(motif + " : extinction de la Jetson")
    systemctl("stop", CAMERAS)
    systemctl("stop", [SESSION])
    couper_wifi()                      # pour que le prochain allumage parte Wi-Fi coupe
    time.sleep(5)
    subprocess.run(["shutdown", "-h", "now"], check=False)


# ---------------- Espace disque ----------------

def place_libre_go():
    infos = os.statvfs(RACINE)
    return infos.f_bavail * infos.f_frsize / 1e9


def premier_vol_du_demarrage():
    """Numero du premier vol enregistre depuis la derniere mise sous tension."""
    try:
        with open(FICHIER_PREMIER_VOL) as fichier:
            for ligne in fichier:
                if ligne.startswith("premier_vol="):
                    return int(ligne.split("=")[1])
    except (OSError, ValueError):
        return None
    return None


def vols_effacables():
    """Dossiers de vol des sorties precedentes, du plus ancien au plus recent."""
    limite = premier_vol_du_demarrage()
    if limite is None:
        return []                      # dans le doute, on n'efface rien

    candidats = []
    for nom in os.listdir(RACINE):
        if not nom.startswith("vol") or not nom[3:].isdigit():
            continue
        if not os.path.isdir(os.path.join(RACINE, nom)):
            continue
        if int(nom[3:]) >= limite:
            continue                   # vol de cette sortie : intouchable
        candidats.append(nom)

    return sorted(candidats, key=lambda nom: int(nom[3:]))


def faire_de_la_place():
    """Efface les vieux vols tant que necessaire.
    Renvoie True s'il y a finalement assez de place."""
    while place_libre_go() < SEUIL_DISQUE_GO:
        candidats = vols_effacables()
        if not candidats:
            return False

        vieux = os.path.join(RACINE, candidats[0])
        journal("Disque plein : suppression de " + candidats[0])
        shutil.rmtree(vieux, ignore_errors=True)

        if os.path.isdir(vieux):
            journal("Echec de la suppression de " + candidats[0])
            return False               # evite de tourner en rond
    return True


# ---------------- Boucle principale ----------------

def main():
    capteur = INA219(i2c_bus=I2C_BUS, addr=I2C_ADDR)

    secteur_present = True
    disque_bloque = False
    recuperation = False               # vol termine : plus de reprise automatique
    n_coupure = 0
    n_retour = 0
    n_batterie_basse = 0
    n_disque = 0

    journal("Surveillance demarree")

    # Une demande restee d'une fois precedente ferait s'eteindre la Jetson
    # des le demarrage : on l'efface.
    if os.path.exists(FICHIER_DEMANDE):
        os.remove(FICHIER_DEMANDE)
        journal("Ancienne demande d'extinction effacee")
    if mode_atelier():
        journal("Mode atelier : le Wi-Fi ne sera pas touche")
    else:
        couper_wifi()
        journal("Wi-Fi coupe")

    while True:
        time.sleep(PERIODE_S)

        # --- Extinction demandee depuis la page web ---
        if os.path.exists(FICHIER_DEMANDE):
            os.remove(FICHIER_DEMANDE)
            eteindre("Demande depuis la page web")
            return

        try:
            courant_a = capteur.getCurrent_mA() / 1000.0
            tension_v = capteur.getBusVoltage_V()
        except OSError:
            continue                   # capteur muet : on ne decide rien

        # --- Presence du secteur ---
        if courant_a < SEUIL_COURANT_A:
            n_coupure += 1
            n_retour = 0
        else:
            n_retour += 1
            n_coupure = 0

        if secteur_present and n_coupure >= MESURES_COUPURE:
            secteur_present = False
            n_batterie_basse = 0
            if not recuperation:
                arreter_enregistrement()

        elif not secteur_present and n_retour >= MESURES_RETOUR:
            secteur_present = True
            if recuperation:
                journal("Retour secteur en mode recuperation : pas de nouveau vol")
            elif disque_bloque:
                journal("Retour secteur, mais disque plein : pas de reprise")
            else:
                demarrer_enregistrement()

        # --- Fin de vol : secteur absent depuis assez longtemps ---
        if not secteur_present and not recuperation \
                and n_coupure >= MESURES_FIN_VOL:
            recuperation = True
            journal("Secteur absent depuis 2 min : vol termine, mode recuperation")
            allumer_point_acces()

        # --- Batterie faible (uniquement hors secteur) ---
        if not secteur_present:
            if tension_v < SEUIL_TENSION_V:
                n_batterie_basse += 1
            else:
                n_batterie_basse = 0

            if n_batterie_basse >= MESURES_BATTERIE_BASSE:
                eteindre("Batterie faible")
                return

        # --- Espace disque ---
        n_disque += 1
        if n_disque >= MESURES_DISQUE:
            n_disque = 0
            assez_de_place = faire_de_la_place()

            if not assez_de_place and not disque_bloque:
                disque_bloque = True
                arreter_pour_disque_plein()

            elif assez_de_place and disque_bloque:
                disque_bloque = False
                journal("Place retrouvee : enregistrement de nouveau possible")
                if secteur_present and not recuperation:
                    demarrer_enregistrement()


if __name__ == "__main__":
    main()
