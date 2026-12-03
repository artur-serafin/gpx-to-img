# GPX to mapa

Narzędzie wiersza poleceń w Pythonie, które:

- wczytuje trasę z punktów `trkpt` lub `rtept` w pliku GPX,
- pobiera i składa kafelki OpenStreetMap,
- rysuje trasę, oznaczenia kilometra, strzałki kierunku oraz punkty startu i mety,
- zapisuje wynik jako JPEG lub PNG.

## Wymagania

- Python 3.8 lub nowszy,
- dostęp do internetu w celu pobrania kafelków mapy,
- zależności z `requirements.txt`.

## Instalacja

```powershell
py -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Szybki start

Plik GPX należy przekazać obowiązkowo przez parametr `--gpx`:

```powershell
python map_generator.py --gpx trasa.gpx
```

Domyślnie program używa `config.json` i zapisuje wynik w bieżącym katalogu:

```text
nazwa-pliku-gpx.jpg
```

Własna nazwa, poziom zoomu i rozmiar strzałek:

```powershell
python map_generator.py --gpx trasa.gpx --zoom 16 --arrow-size 22 --output moja-mapa.png
```

Pełną listę opcji wyświetla polecenie:

```powershell
python map_generator.py --help
```

## Parametry CLI

| Parametr | Opis |
|---|---|
| `--gpx` | Ścieżka do wejściowego pliku GPX. Parametr wymagany. |
| `--zoom` | Poziom przybliżenia mapy, np. `14`, `15` lub `16`. |
| `--padding` | Margines wokół trasy w pikselach. |
| `--arrow-size` | Rozmiar strzałek kierunku w pikselach. |
| `--output` | Nazwa wyjściowego pliku `.jpg`, `.jpeg` lub `.png`. |
| `--config` | Ścieżka do pliku JSON; domyślnie `config.json`. |

## Struktura projektu

```text
gpx-to-img/
├── map_generator.py       # logika aplikacji i wejście CLI
├── config.json            # domyślna konfiguracja mapy
├── requirements.txt       # zależności Python
├── README.md              # podstawowy przewodnik
└── docs/
    ├── CONFIGURATION.md   # opis konfiguracji
    └── DEVELOPMENT.md     # uruchamianie i walidacja
```

Pobrane kafelki są zapisywane w `tile_cache/`. Wygenerowane obrazy i wejściowe pliki GPX są ignorowane przez Git.

## Dokumentacja

- [Konfiguracja](docs/CONFIGURATION.md)
- [Rozwój i walidacja](docs/DEVELOPMENT.md)
