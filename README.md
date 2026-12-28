# personalos-bahn

Kleine Home-Assistant-Komponente: der passende Zug für einen festen Weg, mit Verspätung und der Uhrzeit zum Losgehen. Privates, nicht kommerzielles Projekt ohne Gewähr.

## Einrichten

1. Ordner `custom_components/personalos_bahn` in den Konfigurationsordner von Home Assistant kopieren.
2. `personalos_bahn.example.json` als `personalos_bahn.json` in denselben Konfigurationsordner legen und anpassen. `uni` nennt je Wochentag (0 = Montag), wann man da sein muss. `takt` ist ein Ersatzfahrplan: Minute der Abfahrt, Fahrzeit, Linie.
3. `personalos_bahn:` in `configuration.yaml` eintragen und Home Assistant neu starten.
4. Aktion `personalos_bahn.zuege` aufrufen, wahlweise mit `tag`.

Ohne `kontakt` wird Transitous nicht gefragt. Bitte die [Nutzungsregeln](https://transitous.org/api/) beachten und sparsam fragen.

## Datenquellen

- [Transitous](https://transitous.org/sources/), mit Daten von [OpenStreetMap](https://www.openstreetmap.org/copyright)
- [DBF](https://dbf.finalrewind.org/) für Abfahrten und Verspätungen in den nächsten Stunden

## Kontakt

Fragen und Hinweise bitte als [Issue](../../issues).
