# main.py — OpenMV N6 CAM 3 : serveur MJPEG sur Ethernet
# VERSION 17 — aligne sur l'exemple officiel 09-WiFi/mjpeg_streamer.py
import csi
import time
import network
import socket

# ---------- Configuration ----------
ADDR4 = "192.168.1.53/24"   # SEULE ligne a changer par camera
GW4   = "192.168.1.1"
HOST  = ""                  # premiere interface disponible
PORT  = 8080

# ---------- Journal (demarrage et exceptions uniquement) ----------
def log(msg):
    try:
        with open("/flash/trace.txt", "a") as f:
            f.write(msg + "\n")
    except:
        pass

log("--- demarrage v17 --- t=%d" % time.ticks_ms())

# ---------- Capteur (ordre de l'exemple officiel) ----------
csi0 = csi.CSI()
csi0.reset()
csi0.framesize(csi.VGA)
csi0.pixformat(csi.RGB565)

# ---------- Reseau ----------
lan = network.LAN()
lan.active(True)
lan.ipconfig(addr4=ADDR4, gw4=GW4)

while not lan.isconnected():
    print("attente du lien Ethernet...")
    time.sleep_ms(1000)

print("Ethernet OK", lan.ipconfig("addr4"))
log("reseau pret t=%d" % time.ticks_ms())

# ---------- Socket serveur ----------
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, True)
s.bind([HOST, PORT])
s.listen(5)
s.setblocking(True)

log("socket pret t=%d" % time.ticks_ms())


def start_streaming(s):
    print("Waiting for connections..")
    client, addr = s.accept()
    client.settimeout(5.0)
    log("A client %s t=%d" % (addr[0], time.ticks_ms()))

    client.recv(1024)            # requete lue puis ignoree

    client.sendall(
        "HTTP/1.1 200 OK\r\n"
        "Server: OpenMV\r\n"
        "Content-Type: multipart/x-mixed-replace;boundary=openmv\r\n"
        "Cache-Control: no-cache\r\n"
        "Pragma: no-cache\r\n\r\n"
    )
    log("B header t=%d" % time.ticks_ms())

    while True:
        frame = csi0.snapshot()
        cframe = frame.to_jpeg(quality=80, copy=True)
        header = (
            "\r\n--openmv\r\n"
            "Content-Type: image/jpeg\r\n"
            "Content-Length:" + str(cframe.size()) + "\r\n\r\n"
        )
        client.sendall(header)
        client.sendall(cframe)


while True:
    try:
        start_streaming(s)
    except OSError as e:
        log("E OSError %s t=%d" % (e, time.ticks_ms()))
    except Exception as e:
        log("E %s: %s t=%d" % (type(e).__name__, e, time.ticks_ms()))
