#!/bin/bash

SUFFIXE_IP="$1"
PORT=8080
DUREE_SEGMENT_NS=600000000000   # 10 minutes, en nanosecondes

DOSSIER=$(cat /home/nicolasmainsant/enregistrements/session_courante.txt)

# Combien de fichiers cette caméra a-t-elle déjà écrits dans cette séance ?
DEJA=$(ls "$DOSSIER"/cam${SUFFIXE_IP}_*.mkv 2>/dev/null | wc -l)

exec gst-launch-1.0 -e \
  souphttpsrc location="http://192.168.1.$SUFFIXE_IP:$PORT" is-live=true do-timestamp=true ! \
  multipartdemux ! jpegparse ! \
  splitmuxsink muxer-factory=matroskamux \
    max-size-time=$DUREE_SEGMENT_NS \
    start-index=$DEJA \
    location="$DOSSIER/cam${SUFFIXE_IP}_%04d.mkv"
