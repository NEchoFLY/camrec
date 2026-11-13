#!/bin/bash
set -e

RACINE="/home/nicolasmainsant/enregistrements"
FICHIER_COMPTEUR="$RACINE/compteur.txt"
FICHIER_SESSION="$RACINE/session_courante.txt"
FICHIER_PREMIER_VOL="$RACINE/premier_vol.txt"

mkdir -p "$RACINE"

if [ -f "$FICHIER_COMPTEUR" ]; then
    n=$(cat "$FICHIER_COMPTEUR")
else
    n=0
fi
n=$((n + 1))

echo "$n" > "$FICHIER_COMPTEUR"

dossier=$(printf "%s/vol%03d" "$RACINE" "$n")
mkdir -p "$dossier"
echo "$dossier" > "$FICHIER_SESSION"

# Premier vol de cet allumage ?
boot_id=$(cat /proc/sys/kernel/random/boot_id)
ancien_boot=""
if [ -f "$FICHIER_PREMIER_VOL" ]; then
    ancien_boot=$(grep '^boot_id=' "$FICHIER_PREMIER_VOL" | cut -d= -f2)
fi

if [ "$ancien_boot" != "$boot_id" ]; then
    printf 'premier_vol=%d\nboot_id=%s\n' "$n" "$boot_id" > "$FICHIER_PREMIER_VOL"
fi

sync
