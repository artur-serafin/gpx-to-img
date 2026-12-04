# Rozwój i walidacja

## Środowisko

Zainstaluj zależności:

```powershell
python -m pip install -r requirements.txt
```

## Generowanie obrazu

Minimalna walidacja może użyć dowolnego poprawnego pliku GPX:

```powershell
python map_generator.py --gpx .\przyklad.gpx --output wynik.png
```

Do sprawdzenia interfejsu bez przetwarzania danych:

```powershell
python map_generator.py --help
```

GUI można uruchomić bezpośrednio z Pythona:

```powershell
python map_generator_gui.py
```

## Budowanie aplikacji Windows

Zainstaluj zależności budowania i uruchom skrypt PyInstaller:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
```

Folder `dist/GPXRouteMapper/` zawiera EXE oraz wymagane pliki aplikacji. Plik
`config.json` pozostaje obok EXE i przechowuje ustawienia interfejsu. Foldery
`output/` i `tile_cache/` są tworzone w folderze aplikacji.

## Walidacja kodu

Prosty test składni wykonywany bez dodatkowych narzędzi:

```powershell
python -m compileall -q map_generator.py
```

## Polityka danych

- `tile_cache/` zawiera pobrane kafelki i może zostać ponownie pobrany.
- `*.gpx` i wygenerowane obrazy nie powinny trafiać do repozytorium, chyba że są świadomie dołączanym przykładem.
- Program korzysta z zewnętrznego serwera kafelków i powinien respektować jego zasady użycia oraz limitowanie częstotliwości.
