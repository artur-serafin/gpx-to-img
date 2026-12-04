# Konfiguracja

Domyślne ustawienia znajdują się w `config.json`. Alternatywny plik JSON można wskazać parametrem `--config`.

Interfejs okienkowy pokazuje wszystkie ustawienia z tego pliku: najczęściej
używane opcje są w sekcji **Basic settings**, a pozostałe w **Advanced
settings**. Przycisk **Save defaults** zapisuje zmiany do `config.json`.
W gotowej aplikacji EXE plik ten znajduje się obok programu, dzięki czemu
ustawienia pozostają edytowalne bez przebudowywania aplikacji.

## Serwer map i pamięć podręczna

| Klucz | Znaczenie |
|---|---|
| `tile_server_url` | Szablon adresu kafelków OpenStreetMap. |
| `user_agent` | Nagłówek identyfikujący lokalne zastosowanie programu. |
| `request_delay_sec` | Przerwa między pobraniami kafelków. |
| `cache_dir` | Katalog pamięci podręcznej; domyślnie `tile_cache`. |
| `cache_ttl_days` | Czas ważności pobranego kafelka w dniach. |

## Rozmiar i format obrazu

| Klucz | Znaczenie |
|---|---|
| `default_zoom` | Domyślny poziom przybliżenia. |
| `padding_px` | Margines wokół granic trasy. |
| `max_image_size_px` | Maksymalny dopuszczalny wymiar obrazu. |
| `antialias_scale` | Współczynnik renderowania przed wygładzeniem. |
| `output_format` | Domyślne rozszerzenie wyniku: `jpg` lub `png`. |
| `jpg_quality` | Jakość kompresji JPEG w zakresie 0-100. |

Jeżeli wyliczony obraz przekracza `max_image_size_px`, program nie zapisuje pliku i sugeruje niższy zoom.

## Styl trasy i oznaczeń

Kolejne klucze określają:

- kolor, grubość i obrys trasy,
- kolor i rozmiar strzałek kierunku,
- odległość znaczników kilometrów,
- wygląd znacznika kilometra,
- wygląd etykiet startu i mety,
- próg łączący bliskie punkty startu i mety.

Kolory należy podawać jako wartości CSS, np. `"#E52421"`. Rozmiary liczbowe są wyrażane w pikselach.
