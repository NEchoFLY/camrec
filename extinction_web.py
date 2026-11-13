#!/usr/bin/env python3
"""Recoit la demande d'extinction envoyee par le bouton de la page web.

Ce programme n'eteint rien lui-meme : il depose un fichier que la
surveillance voit, et c'est elle qui arrete proprement la Jetson.
"""

from http.server import BaseHTTPRequestHandler, HTTPServer

# ---------------- Reglages ----------------
ADRESSE = "127.0.0.1"      # la Jetson elle-meme : joignable seulement via nginx
PORT = 8081
FICHIER_DEMANDE = "/home/nicolasmainsant/camrec/demande_extinction"
# ------------------------------------------

PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Extinction</title>
</head>
<body style="font-family:sans-serif; padding:2em;">
<h1>Extinction demandée</h1>
<p>La Jetson s'arrête dans quelques secondes.
Le point d'accès Wi-Fi va disparaître.</p>
</body>
</html>
"""


class Gestionnaire(BaseHTTPRequestHandler):

    def do_POST(self):
        with open(FICHIER_DEMANDE, "w") as fichier:
            fichier.write("demande\n")

        corps = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)


if __name__ == "__main__":
    HTTPServer((ADRESSE, PORT), Gestionnaire).serve_forever()
