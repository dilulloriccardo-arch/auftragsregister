"""Search Console in sola lettura (scope webmasters.readonly) con service account; solo stdlib + openssl.
Chiave: ~/.jarvis/gsc-sa.json (permessi 600, mai nel repo). Scrive dati/search_console/{giorni,query,pagine}.csv
con gli ultimi 16 mesi. Uso: /usr/bin/python3 search_console.py
"""
import base64, csv, json, os, subprocess, tempfile, time, urllib.parse, urllib.request
from datetime import date, timedelta
from pathlib import Path

CHIAVE = Path.home() / ".jarvis/gsc-sa.json"
SITO = "sc-domain:auftragsregister.ch"
OUT = Path(__file__).parent / "dati/search_console"


def b64(x):
    return base64.urlsafe_b64encode(x).rstrip(b"=")


def token():
    k = json.loads(CHIAVE.read_text())
    ora = int(time.time())
    testa = b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    corpo = b64(json.dumps({"iss": k["client_email"], "scope": "https://www.googleapis.com/auth/webmasters.readonly",
                            "aud": "https://oauth2.googleapis.com/token", "iat": ora, "exp": ora + 3600}).encode())
    with tempfile.NamedTemporaryFile("w", delete=False) as f:
        os.chmod(f.name, 0o600)
        f.write(k["private_key"])
    try:
        firma = subprocess.run(["openssl", "dgst", "-sha256", "-sign", f.name], input=testa + b"." + corpo,
                               capture_output=True, check=True).stdout
    finally:
        os.unlink(f.name)
    jwt = testa + b"." + corpo + b"." + b64(firma)
    dati = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                   "assertion": jwt.decode()}).encode()
    return json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", dati, timeout=30))["access_token"]


def query(tok, sito, dims):
    fine = date.today() - timedelta(days=2)
    righe, start = [], 0
    while True:
        corpo = {"startDate": str(fine - timedelta(days=486)), "endDate": str(fine), "dimensions": dims,
                 "rowLimit": 25000, "startRow": start}
        req = urllib.request.Request(
            f"https://www.googleapis.com/webmasters/v3/sites/{urllib.parse.quote(sito, safe='')}/searchAnalytics/query",
            json.dumps(corpo).encode(), {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(req, timeout=60)).get("rows", [])
        righe += r
        if len(r) < 25000:
            return righe
        start += 25000


def main():
    tok = token()
    sito = SITO
    try:
        query(tok, sito, ["date"])
    except urllib.error.HTTPError:
        sito = "https://auftragsregister.ch/"  # proprietà a prefisso URL
    OUT.mkdir(parents=True, exist_ok=True)
    for nome, dims in (("giorni", ["date"]), ("query", ["query"]), ("pagine", ["page"])):
        with open(OUT / f"{nome}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(dims + ["clic", "impressioni", "ctr", "posizione"])
            for r in query(tok, sito, dims):
                w.writerow(r["keys"] + [r["clicks"], r["impressions"], round(r["ctr"], 4), round(r["position"], 1)])
    print("ok", sito)


if __name__ == "__main__":
    main()
