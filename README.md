# GPX Route Map Generator

Narzędzie w Pythonie do generowania obrazów PNG z mapą OpenStreetMap oraz narysowaną trasą z pliku GPX.

## Instalacja

Upewnij się, że masz zainstalowanego Pythona (3.8+), a następnie zainstaluj wymagane biblioteki:

```bash
pip install -r requirements.txt
```

## Użycie

Najprostsze uruchomienie (korzysta z wartości domyślnych z pliku `config.json`):

```bash
python map_generator.py --gpx Wtorek_na_Bulwarach.gpx
```

Uruchomienie z nadpisaniem parametrów:

```bash
python map_generator.py --gpx trasa.gpx --zoom 16 --arrow-size 22 --output moja_mapa.png
```

### Dostępne flagi z linii poleceń:
* `--gpx` – ścieżka do pliku GPX (domyślnie pobierana z `config.json`, jeśli nie podano).
* `--zoom` – poziom przybliżenia mapy (np. `14`, `15`, `16`), max 19. 
* `--arrow-size` – rozmiar strzałek kierunku w pikselach.
* `--output` – nazwa pliku wyjściowego PNG (domyślnie jpg).
* `--config` – ścieżka do pliku konfiguracyjnego (domyślnie `config.json`).
* '--padding' - padding od brzegu strony, domyślnie 120, lub to co w config.json.


## Konfiguracja (`config.json`)

Wszystkie kolory, grubości linii, marginesy (`padding_px`), limity (`max_image_size_px`), gęstość strzałek, interwał znaczników kilometrów oraz czas ważności pamięci podręcznej kafelków (`cache_days`: 100 dni) można dowolnie edytować w pliku `config.json`.
