"""Passender Zug für einen festen Weg, mit Verspätung. Eigene Angaben: personalos_bahn.json im Konfigurationsordner.

Heute: dbf.finalrewind.org (Daten der Bahn, etwa drei Stunden voraus). Andere Tage, und wenn das ausfällt:
Transitous, https://transitous.org/sources/ (nur mit offenem Quellcode und Kontaktadresse erlaubt, sparsam fragen).
Hilft beides nicht, gilt der Stundentakt aus den Angaben. Selbst aufrufen: python3 bahn.py [JJJJ-MM-TT]
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ANGABEN = json.loads((Path(__file__).resolve().parents[2] / "personalos_bahn.json").read_text("utf-8"))
VERSION = "1.1.1"
MAX_ANTWORT = 3_000_000  # Bytes
STOERUNG = (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError)
TRANSITOUS = "https://api.transitous.org/api/v1/plan?"
LIVE = "https://dbf.finalrewind.org/{}.json?version=3"
_ablage = {}


class _KeineWeiterleitung(urllib.request.HTTPRedirectHandler):
    """Sonst könnte eine fremde Seite Anfragen auf Geräte im eigenen Netz lenken."""

    def redirect_request(self, *_):
        return None


_netz = urllib.request.build_opener(_KeineWeiterleitung)


def _text(roh, laenge=80):
    """Fremder Text wird vorgelesen und von einer KI gelesen: nur kurze, einfache Wörter durchlassen."""
    return " ".join(re.sub(r"[^\w ,.\-/]", " ", str(roh or "")).split())[:laenge]


def _minuten(wert):
    return max(-60, min(int(wert or 0), 1440))


def _hole(url, sekunden):
    """Kurz merken, damit Echo und Gespräch nicht doppelt fragen."""
    alt = _ablage.get(url)
    if alt and time.monotonic() - alt[0] < sekunden:
        return alt[1]
    anfrage = urllib.request.Request(url, headers={"User-Agent": f"personalos-bahn/{VERSION} ({ANGABEN['kontakt'] or 'privat'})"})
    with _netz.open(anfrage, timeout=15) as r:
        roh = r.read(MAX_ANTWORT + 1)
    if len(roh) > MAX_ANTWORT:
        raise ValueError("Antwort zu groß")
    text = roh.decode("utf-8", "replace")
    if len(_ablage) > 20:
        _ablage.clear()
    _ablage[url] = (time.monotonic(), text)
    return text


def _zeit(tag, hhmm):
    return datetime.combine(tag, datetime.strptime(hhmm, "%H:%M").time())


def _nah(hhmm, jetzt):
    """Die Tafel nennt nur Uhrzeiten. Gemeint ist der Zeitpunkt, der jetzt am nächsten liegt."""
    z = _zeit(jetzt.date(), hhmm)
    return min((z + timedelta(days=n) for n in (-1, 0, 1)), key=lambda x: abs(x - jetzt))


def takt(ziel):
    """Fahrplan der letzten drei Stunden vor der Uni."""
    stunde = ziel.replace(minute=0) - timedelta(hours=3)
    return [{"linie": linie, "ab": ab, "an": ab + timedelta(minutes=dauer), "gleis": "1", "spaet_ab": 0, "spaet_an": 0,
             "faellt_aus": False, "grund": "", "live": False}
            for n in range(4) for minute, dauer, linie in ANGABEN["takt"] if (ab := stunde + timedelta(hours=n, minutes=minute)) < ziel]


def lies_live(abfahrten, ankuenfte, jetzt):
    """Züge der Abfahrtstafel, die am Ziel halten. Gekuppelte Züge zählen als einer."""
    am_ziel = {z["trainNumber"]: z for z in ankuenfte}
    von, nach = ANGABEN["von"], ANGABEN["nach"]
    gruppen = {}
    for z in abfahrten:
        orte = [h["name"] for h in z["route"]]
        if nach in orte and von in orte and orte.index(von) < orte.index(nach) \
                and z["scheduledDeparture"]:
            gruppen.setdefault(z["scheduledDeparture"], []).append(z)
    zuege = []
    for hhmm, teile in gruppen.items():
        faehrt = [z for z in teile if not z["isCancelled"] and not am_ziel.get(z["trainNumber"], {}).get("isCancelled")]
        z = (faehrt or teile)[0]
        dort = am_ziel.get(z["trainNumber"], {})
        ab, spaet_ab, spaet_an = _nah(hhmm, jetzt), z["delayDeparture"], dort.get("delayArrival")
        dauer = next((d for m, d, _ in ANGABEN["takt"] if m == ab.minute), 23)  # falls der Zug am Ziel noch nicht angezeigt wird
        an = _nah(dort["scheduledArrival"], ab) if dort.get("scheduledArrival") else ab + timedelta(minutes=dauer)
        meldung = [m["text"] for m in z["messages"]["delay"]]
        zuege.append({"linie": "/".join(sorted({_text(x["train"].split()[-1], 8) for x in teile})), "ab": ab, "an": an,
                      "spaet_ab": _minuten(spaet_ab), "spaet_an": _minuten(spaet_ab if spaet_an is None else spaet_an),
                      "gleis": _text(z["platform"], 6), "faellt_aus": not faehrt, "grund": _text(meldung[-1]) if meldung else "",
                      "live": spaet_ab is not None and not z.get("missingRealtime")})
    return zuege


def lies_transitous(antwort):
    """Direkte Züge aus einer Transitous-Antwort. Zeiten kommen in UTC."""
    def z(text):
        return datetime.fromisoformat(text).astimezone().replace(tzinfo=None)
    zuege = {}
    for reise in antwort["itineraries"]:
        fahrten = [f for f in reise["legs"] if f["mode"] != "WALK"]
        if len(fahrten) != 1 or "RAIL" not in fahrten[0]["mode"]:
            continue
        f = fahrten[0]
        ab, an = z(f["scheduledStartTime"]), z(f["scheduledEndTime"])
        zuege[ab] = {"linie": _text((f.get("routeShortName") or "Zug").split(" (")[0], 8), "ab": ab, "an": an,
                     "spaet_ab": _minuten((z(f["startTime"]) - ab).total_seconds() / 60),
                     "spaet_an": _minuten((z(f["endTime"]) - an).total_seconds() / 60), "gleis": _text(f["from"].get("track"), 6),
                     "faellt_aus": bool(f.get("cancelled")), "grund": "", "live": bool(f.get("realTime"))}
    return zuege


def transitous(ziel, jetzt):
    """Züge, die vor ziel ankommen. Ohne ziel die nächsten. Leer, solange keine Kontaktadresse eingetragen ist."""
    if not ANGABEN["kontakt"]:
        return {}
    frage = {"fromPlace": ANGABEN["von_ort"], "toPlace": ANGABEN["nach_ort"], "numItineraries": 6, "maxTransfers": 0,
             "time": (ziel or jetzt.replace(second=0, microsecond=0)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "arriveBy": "true" if ziel else "false"}
    dauer = 120 if (ziel or jetzt).date() == jetzt.date() else 3600
    return lies_transitous(json.loads(_hole(TRANSITOUS + urllib.parse.urlencode(frage), dauer)))


def waehle(zuege, ziel, jetzt):
    """Letzter Zug, mit dem man pünktlich ist. Gibt es keinen, dann der, der am frühesten ankommt."""
    def abfahrt(z):
        return z["ab"] + timedelta(minutes=z["spaet_ab"])

    def in_uni(z):
        return z["an"] + timedelta(minutes=z["spaet_an"] + ANGABEN["weg_ziel"])
    moeglich = [z for z in zuege if not z["faellt_aus"] and abfahrt(z) >= jetzt]
    puenktlich = [z for z in moeglich if in_uni(z) <= ziel]
    if puenktlich:
        return max(puenktlich, key=lambda z: z["ab"]), 0
    if moeglich:
        z = min(moeglich, key=in_uni)
        return z, int((in_uni(z) - ziel).total_seconds() // 60)
    return None, 0


def _satz(z):
    """Ein Zug, wie er vorgelesen werden kann."""
    s = f"{z['linie'].replace('/', ' und ')} um {z['ab']:%H:%M}"
    if z["faellt_aus"]:
        return f"{s} fällt aus" + (f" ({z['grund']})" if z["grund"] else "")
    if not z["live"]:
        s += ", Verspätung noch nicht bekannt"
    elif z["spaet_ab"] > 0:
        s += f", {z['spaet_ab']} Minuten später" + (f" ({z['grund']})" if z["grund"] else "")
    else:
        s += ", pünktlich"
    an = z["an"] + timedelta(minutes=z["spaet_an"])
    return f"{s}, Gleis {z['gleis'] or 'unbekannt'}, an {ANGABEN['nach_kurz']} {an:%H:%M}"


def echo_zeile(z, zu_spaet, jetzt):
    """Eine Zeile für „Nachrichten“ auf dem Echo, höchstens drei Stunden vor der Abfahrt."""
    if z is None or z["ab"] - jetzt > timedelta(hours=3):
        return []
    an = z["an"] + timedelta(minutes=z["spaet_an"])
    info = f"Uni: {zu_spaet} Minuten zu spät" if zu_spaet else f"Losfahren um {z['ab'] - timedelta(minutes=ANGABEN["weg_bahnhof"]):%H:%M}"
    # Neue Kennung = Lämpchen leuchtet wieder. Nur alle fünf Minuten Verspätung, sonst blinkt es ständig.
    return [{"id": f"zug-{z['ab']:%m%d%H%M}-{max(z['spaet_ab'], 0) // 5}", "titel": f"Zug {z['ab']:%H:%M}, an {ANGABEN['nach_kurz']} {an:%H:%M}",
             "info": f"{info}, Gleis {z['gleis'] or '?'}", "stand": f"+{z['spaet_ab']}" if z["spaet_ab"] > 0 else "pünktlich" if z["live"] else "Plan"}]


def zuege(tag=None, jetzt=None):
    """Antwort für Claude und den Echo. tag: Datum, sonst heute."""
    jetzt = jetzt or datetime.now()
    tag, uni = tag or jetzt.date(), ANGABEN["uni"]
    heute = tag == jetzt.date()
    ziel = _zeit(tag, uni[str(tag.weekday())]) if tag >= date.fromisoformat(ANGABEN["erster_tag"]) and str(tag.weekday()) in uni else None
    if ziel and ziel < jetzt:
        ziel = None  # Uni hat schon angefangen
    alle, hinweis = {z["ab"]: z for z in takt(ziel)} if ziel else {}, ""
    if heute:
        try:
            tafeln = [json.loads(_hole(LIVE.format(urllib.parse.quote(ort)) + zusatz, 60))["departures"]
                      for ort, zusatz in ((ANGABEN["von"], ""), (ANGABEN["nach"], "&admode=arr"))]
            alle.update({z["ab"]: z for z in lies_live(*tafeln, jetzt)})
        except STOERUNG:
            hinweis = "Verspätungen sind gerade nicht abrufbar" + (", das ist nur der Fahrplan." if alle else ".")
    if not heute and ziel or hinweis:
        try:
            if gefunden := transitous(ziel, jetzt):
                # An einem anderen Tag ersetzt der echte Fahrplan den Takt, sonst blieben gestrichene Züge stehen.
                alle, hinweis = gefunden, "" if any(z["live"] for z in gefunden.values()) or not heute else hinweis
            elif not heute:
                hinweis = "Das ist der normale Takt, Baustellen sind nicht berücksichtigt."
        except STOERUNG:
            hinweis = hinweis or "Das ist der normale Takt, Baustellen sind nicht berücksichtigt."
    elif not heute:
        hinweis = "Fahrzeiten gibt es nur für heute und für Uni-Tage."
    alle = [z for _, z in sorted(alle.items()) if z["ab"] + timedelta(minutes=z["spaet_ab"]) >= jetzt]
    antwort = {"zuege": [_satz(z) for z in alle[:6]], "hinweis": hinweis, "echo": []}
    if ziel:
        z, zu_spaet = waehle(alle, ziel, jetzt)
        if z:
            antwort["uni"] = {"beginnt_um": f"{ziel:%H:%M}", "zug": _satz(z), "minuten_zu_spaet": zu_spaet,
                              "losfahren_um": f"{z['ab'] - timedelta(minutes=ANGABEN["weg_bahnhof"]):%H:%M}"}
            antwort["echo"] = echo_zeile(z, zu_spaet, jetzt)
    return antwort


if __name__ == "__main__":
    print(json.dumps(zuege(date.fromisoformat(sys.argv[1]) if sys.argv[1:] else None), ensure_ascii=False, indent=2))
