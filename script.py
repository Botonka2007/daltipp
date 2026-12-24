"""
DalTipp — Offline zene- és metaadat-letöltő (Python 3.10+)
Használat:
    python script.py

Létrehozza a következő mappastruktúrát a szkript mellett:
    music/
      catalog.json
      all/
        001_1975_Queen_Bohemian_Rhapsody.m4a
        ...
      hungarian/
      electronic/
      rockpop/
      modern2000/

Nincs szükség külső csomagokra (csak beépített urllib, json, pathlib, re, time).
"""

from __future__ import annotations

import json
import math
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

# Cél dalkör paklinként (8 évtized × 30 dal = 240 dal a Mindent bele pakliban)
TARGET_PER_DECK = 240
# Szünet az iTunes API kérések között másodpercben (rate limit ellen + véletlen jitter)
REQUEST_DELAY_SEC = 8.0
# Szünet az egyes .m4a / .mp3 fájlok letöltése között (CDN rate limit ellen)
DOWNLOAD_DELAY_SEC = 0.6
# Hány találatot kérjünk egy előadóra (kevesebb API hívás!)
LIMIT_PER_QUERY = 50

OUT_DIR = Path("music")
CATALOG_PATH = OUT_DIR / "catalog.json"

CARD_ACCENTS = ["#FF4F7B", "#2EC4FF", "#12D6A0", "#FFD43B", "#9B5DE5", "#FF7F2A"]

# Tiltott kulcsszavak a dalcímben (remixek, feldolgozások, élő felvételek stb. kiszűrése)
BANNED_TITLE_KEYWORDS = (
    "remix", "rmx", "bootleg", "mashup", "rework", "vip", "edit",
    "karaoke", "instrumental", "tribute", "cover", "lullaby",
    "sped up", "slowed", "nightcore", "8-bit", "acappella", "a cappella",
)

# Minden előadóhoz megadjuk a fő évtizedét: (előadó neve, évtized)
# A szkript ebből automatikusan egyenletes évtizedenkénti kvótát számol!
DECKS: list[dict[str, Any]] = [
    {
        "id": "all",
        "name": "Mindent bele",
        "minYear": 1950,
        "maxYear": 2026,
        "queries": [
            ("Elvis Presley", 1950), ("Chuck Berry", 1950), ("Frank Sinatra", 1950), ("Buddy Holly", 1950), ("Ray Charles", 1950),
            ("The Beatles", 1960), ("The Rolling Stones", 1960), ("Bob Dylan", 1960), ("The Beach Boys", 1960), ("Aretha Franklin", 1960),
            ("ABBA", 1970), ("Queen", 1970), ("Bee Gees", 1970), ("Boney M", 1970), ("Fleetwood Mac", 1970), ("Eagles", 1970), ("Pink Floyd", 1970), ("Bob Marley", 1970), ("Stevie Wonder", 1970), ("Elton John", 1970),
            ("Michael Jackson", 1980), ("Madonna", 1980), ("Whitney Houston", 1980), ("Prince", 1980), ("David Bowie", 1980), ("Cyndi Lauper", 1980), ("George Michael", 1980), ("Bon Jovi", 1980), ("Depeche Mode", 1980), ("a-ha", 1980), ("Modern Talking", 1980), ("Toto", 1980), ("Phil Collins", 1980),
            ("Guns N Roses", 1990), ("Nirvana", 1990), ("Oasis", 1990), ("Spice Girls", 1990), ("Backstreet Boys", 1990), ("Britney Spears", 1990), ("Red Hot Chili Peppers", 1990), ("Eminem", 1990),
            ("Rihanna", 2000), ("Beyonce", 2000), ("Coldplay", 2000), ("Daft Punk", 2000), ("Shakira", 2000), ("Maroon 5", 2000), ("Katy Perry", 2000), ("Justin Timberlake", 2000), ("Alicia Keys", 2000), ("Usher", 2000), ("Linkin Park", 2000),
            ("Lady Gaga", 2010), ("Adele", 2010), ("Ed Sheeran", 2010), ("Bruno Mars", 2010), ("Taylor Swift", 2010), ("The Weeknd", 2010), ("Dua Lipa", 2010),
            ("Billie Eilish", 2020), ("Harry Styles", 2020), ("Miley Cyrus", 2020), ("Olivia Rodrigo", 2020), ("Sabrina Carpenter", 2020), ("Chappell Roan", 2020), ("SZA", 2020),
        ],
    },
    {
        "id": "hungarian",
        "name": "Csak Magyar",
        "minYear": 1950,
        "maxYear": 2026,
        "queries": [
            ("Karády Katalin", 1950), ("Honthy Hanna", 1950), ("Kazal László", 1950),
            ("Illés", 1960), ("Omega", 1960), ("Szécsi Pál", 1960), ("Koncz Zsuzsa", 1960), ("Kovács Kati", 1960),
            ("LGT Locomotiv GT", 1970), ("Piramis", 1970), ("Máté Péter", 1970), ("Cserháti Zsuzsa", 1970), ("Neoton Familia", 1970), ("Demjén Ferenc", 1970),
            ("Edda Művek", 1980), ("Hungária", 1980), ("Dolly Roll", 1980), ("R-GO", 1980), ("Első Emelet", 1980), ("Bikini", 1980),
            ("Republic", 1990), ("Kispál és a Borz", 1990), ("Quimby", 1990), ("Tankcsapda", 1990), ("Ákos", 1990), ("Zorán", 1990),
            ("Caramel", 2000), ("Magna Cum Laude", 2000), ("Rúzsa Magdi", 2000), ("Kowalsky meg a Vega", 2000), ("Presser Gábor", 2000),
            ("Halott Pénz", 2010), ("Wellhello", 2010), ("Punnany Massif", 2010), ("Irie Maffia", 2010), ("Margaret Island", 2010), ("Majka", 2010), ("Follow The Flow", 2010), ("Honeybeast", 2010),
            ("Blahalouisiana", 2020), ("Carson Coma", 2020), ("Krúbi", 2020), ("Beton.Hofi", 2020), ("Azahriah", 2020), ("DESH", 2020), ("Valmar", 2020), ("T. Danny", 2020), ("Dzsúdló", 2020), ("Pogány Induló", 2020),
        ],
    },
    {
        "id": "electronic",
        "name": "Csak Elektronikus",
        "minYear": 1970,
        "maxYear": 2026,
        "queries": [
            ("Kraftwerk", 1970), ("Jean-Michel Jarre", 1970), ("Giorgio Moroder", 1970), ("Tangerine Dream", 1970),
            ("New Order", 1980), ("Depeche Mode", 1980), ("Pet Shop Boys", 1980), ("Soft Cell", 1980), ("Yazoo", 1980),
            ("The Prodigy", 1990), ("The Chemical Brothers", 1990), ("Fatboy Slim", 1990), ("Moby", 1990), ("Faithless", 1990), ("Darude", 1990), ("Eiffel 65", 1990), ("Gigi D Agostino", 1990), ("Scooter", 1990),
            ("Daft Punk", 2000), ("Tiesto", 2000), ("Armin van Buuren", 2000), ("David Guetta", 2000), ("Deadmau5", 2000), ("Pendulum", 2000),
            ("Calvin Harris", 2010), ("Avicii", 2010), ("Swedish House Mafia", 2010), ("Skrillex", 2010), ("Martin Garrix", 2010), ("Kygo", 2010), ("Alan Walker", 2010), ("Zedd", 2010), ("Disclosure", 2010), ("Flume", 2010), ("Robin Schulz", 2010), ("Lost Frequencies", 2010), ("Rudimental", 2010), ("DJ Snake", 2010),
            ("Fred again", 2020), ("Peggy Gou", 2020), ("Fisher", 2020), ("Purple Disco Machine", 2020),
        ],
    },
    {
        "id": "rockpop",
        "name": "Rock & Pop Klasszikusok",
        "minYear": 1950,
        "maxYear": 2026,
        "queries": [
            ("Elvis Presley", 1950), ("Chuck Berry", 1950), ("Little Richard", 1950), ("Buddy Holly", 1950),
            ("The Rolling Stones", 1960), ("The Beatles", 1960), ("The Who", 1960), ("Jimi Hendrix", 1960), ("The Doors", 1960),
            ("Led Zeppelin", 1970), ("AC DC", 1970), ("Queen", 1970), ("Pink Floyd", 1970), ("Black Sabbath", 1970), ("Deep Purple", 1970), ("Aerosmith", 1970), ("ABBA", 1970), ("Fleetwood Mac", 1970), ("Elton John", 1970), ("Blondie", 1970),
            ("Journey", 1980), ("Toto", 1980), ("Dire Straits", 1980), ("U2", 1980), ("The Police", 1980), ("Bruce Springsteen", 1980), ("Bryan Adams", 1980), ("Bon Jovi", 1980), ("Scorpions", 1980), ("Van Halen", 1980), ("Michael Jackson", 1980), ("Madonna", 1980), ("Whitney Houston", 1980), ("Phil Collins", 1980),
            ("Metallica", 1990), ("Guns N Roses", 1990), ("R.E.M.", 1990), ("Radiohead", 1990), ("Pearl Jam", 1990), ("Foo Fighters", 1990), ("Green Day", 1990),
            ("The Killers", 2000), ("Arctic Monkeys", 2000), ("Muse", 2000), ("Coldplay", 2000),
            ("Imagine Dragons", 2010), ("Twenty One Pilots", 2010), ("The Black Keys", 2010),
            ("Måneskin", 2020), ("Olivia Rodrigo", 2020), ("Greta Van Fleet", 2020),
        ],
    },
    {
        "id": "modern2000",
        "name": "2000-től napjainkig",
        "minYear": 2000,
        "maxYear": 2026,
        "queries": [
            ("Eminem", 2000), ("Britney Spears", 2000), ("Nelly Furtado", 2000), ("Justin Timberlake", 2000), ("Rihanna", 2000), ("Beyonce", 2000), ("Coldplay", 2000), ("Maroon 5", 2000), ("Black Eyed Peas", 2000), ("Amy Winehouse", 2000), ("Alicia Keys", 2000), ("Usher", 2000), ("Sean Paul", 2000), ("OneRepublic", 2000),
            ("Katy Perry", 2010), ("Lady Gaga", 2010), ("Adele", 2010), ("Pitbull", 2010), ("Bruno Mars", 2010), ("Taylor Swift", 2010), ("One Direction", 2010), ("Ed Sheeran", 2010), ("Sam Smith", 2010), ("Sia", 2010), ("Shawn Mendes", 2010), ("Ariana Grande", 2010), ("The Weeknd", 2010), ("Post Malone", 2010), ("Drake", 2010), ("Kendrick Lamar", 2010), ("Hozier", 2010),
            ("Dua Lipa", 2020), ("Billie Eilish", 2020), ("Doja Cat", 2020), ("Harry Styles", 2020), ("Olivia Rodrigo", 2020), ("Miley Cyrus", 2020), ("Sabrina Carpenter", 2020), ("Benson Boone", 2020), ("Teddy Swims", 2020),
        ],
    },
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "hu-HU,hu;q=0.9,en-US;q=0.8,en;q=0.7",
}


def safe_filename(text: str, max_len: int = 40) -> str:
    """Biztonságos fájlnév generálása ékezetek és speciális karakterek nélkül."""
    cleaned = re.sub(r"[^\w\s-]", "", text, flags=re.ASCII)
    cleaned = re.sub(r"[\s-]+", "_", cleaned).strip("_")
    return (cleaned or "track")[:max_len]


def is_valid_artist(expected_artist: str, actual_artist: str) -> bool:
    """Ellenőrzi, hogy a visszakapott előadó valóban a keresett előadó-e."""
    exp = expected_artist.lower().strip()
    act = actual_artist.lower().strip()
    if exp == act:
        return True
    # Ha pl. "Queen & David Bowie" vagy "LGT Locomotiv GT" -> minden fontos szó szerepeljen
    exp_words = [w for w in re.split(r"[\s,&.-]+", exp) if len(w) > 1]
    if not exp_words:
        return exp in act
    return all(w in act for w in exp_words)


def is_banned_title(title: str) -> bool:
    """Kiszűri a remixeket, karaoke, tribute és egyéb nem eredeti verziókat."""
    t_low = title.lower()
    return any(kw in t_low for kw in BANNED_TITLE_KEYWORDS)


def http_get_json(url: str) -> dict[str, Any]:
    """JSON lekérése rate limit (429/403) kezeléssel."""
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 403, 503):
                print(f"  [!] HTTP {e.code} (rate limit / tiltás): {url.split('?')[0]}")
                return {"_rate_limited": True}
            print(f"  [!] HTTP hiba ({e.code}): {url}")
            return {}
        except Exception as exc:
            print(f"  [!] Hálózati hiba: {exc}")
            time.sleep(3)
    return {}


def fetch_deezer_fallback(query: str) -> list[dict[str, Any]]:
    """Tartalék keresés a Deezer API-n (50 kérés / 5 mp limit, 30 mp MP3 preview)."""
    params = urllib.parse.urlencode({"q": query, "limit": 25})
    data = http_get_json(f"https://api.deezer.com/search?{params}")
    results: list[dict[str, Any]] = []
    for item in data.get("data", []):
        preview = item.get("preview")
        title = (item.get("title") or "").strip()
        artist = (item.get("artist", {}).get("name") or "").strip()
        album_id = item.get("album", {}).get("id")
        if not (preview and title and artist and album_id):
            continue
        # Megjelenési évszám lekérése az album adataiból
        alb = http_get_json(f"https://api.deezer.com/album/{album_id}")
        rel_date = alb.get("release_date") or ""
        if len(rel_date) < 4:
            continue
        results.append({
            "trackId": f"dz-{item.get('id')}",
            "trackName": title,
            "artistName": artist,
            "releaseDate": rel_date,
            "previewUrl": preview,
            "ext": "mp3",
        })
        time.sleep(0.15)
    return results


def download_file(url: str, dest: Path) -> bool:
    """Egyetlen hangfájl (.m4a vagy .mp3) letöltése."""
    if dest.exists() and dest.stat().st_size > 10_000:
        return True
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read()
                if len(data) < 5_000:
                    return False
                dest.write_bytes(data)
                return True
        except Exception as exc:
            print(f"    [!] Letöltési hiba ({dest.name}): {exc}")
            time.sleep(1.5)
    return False


def load_existing_catalog() -> dict[str, list[dict[str, Any]]]:
    """Meglévő catalog.json betöltése, ha korábban már futott a szkript."""
    if CATALOG_PATH.exists():
        try:
            return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_catalog(catalog: dict[str, list[dict[str, Any]]]) -> None:
    """catalog.json mentése."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def build_deck(deck: dict[str, Any], catalog: dict[str, list[dict[str, Any]]]) -> None:
    """Egyetlen pakli letöltése és metaadatainak mentése egyenletes évtized-eloszlással."""
    deck_id: str = deck["id"]
    deck_dir = OUT_DIR / deck_id
    deck_dir.mkdir(parents=True, exist_ok=True)

    tracks: list[dict[str, Any]] = catalog.get(deck_id, [])
    seen_keys = {
        f"{t['artist'].lower().strip()}__{t['title'].lower().strip()}"
        for t in tracks
    }
    artist_counts: dict[str, int] = {}
    decade_counts: dict[int, int] = {}
    for t in tracks:
        a_key = t["artist"].lower().strip()
        artist_counts[a_key] = artist_counts.get(a_key, 0) + 1
        dec = (int(t["year"]) // 10) * 10
        decade_counts[dec] = decade_counts.get(dec, 0) + 1

    # Előadók csoportosítása évtizedenként a kiegyensúlyozott kvótához
    queries_by_decade: dict[int, list[str]] = {}
    for item in deck["queries"]:
        artist_name, decade = item
        queries_by_decade.setdefault(decade, []).append(artist_name)

    decades = sorted(queries_by_decade.keys())
    num_decades = max(1, len(decades))
    target_per_decade = math.ceil(TARGET_PER_DECK / num_decades)

    # Kiszámoljuk, melyik előadótól hány dalt kérjünk, és körkörösen (round-robin)
    # rendezzük az évtizedeket, hogy minden évtized garantáltan sorra kerüljön!
    per_decade_queues: dict[int, list[tuple[str, int, int]]] = {}
    for dec in decades:
        dec_artists = list(queries_by_decade[dec])
        random.shuffle(dec_artists)
        per_artist_quota = math.ceil(target_per_decade / max(1, len(dec_artists)))
        per_decade_queues[dec] = [(name, dec, per_artist_quota) for name in dec_artists]

    artist_targets: list[tuple[str, int, int]] = []  # (előadó, évtized, max_dal)
    max_len = max((len(v) for v in per_decade_queues.values()), default=0)
    for i in range(max_len):
        for dec in decades:
            if i < len(per_decade_queues[dec]):
                artist_targets.append(per_decade_queues[dec][i])

    print(
        f"\n=== Pakli: {deck['name']} ({deck_id}) — meglévő: {len(tracks)} / {TARGET_PER_DECK} "
        f"(évtizedek: {num_decades}, cél: ~{target_per_decade} dal/évtized) ==="
    )
    if len(tracks) >= TARGET_PER_DECK:
        print("  Már kész, kihagyás.")
        return

    for q, target_decade, max_for_artist in artist_targets:
        if len(tracks) >= TARGET_PER_DECK:
            break
        if decade_counts.get(target_decade, 0) >= target_per_decade:
            continue

        params = urllib.parse.urlencode({
            "term": q,
            "media": "music",
            "entity": "song",
            "attribute": "artistTerm",
            "limit": LIMIT_PER_QUERY,
            "country": "HU",
        })
        url = f"https://itunes.apple.com/search?{params}"
        print(f"  Keresés [{target_decade}s, max {max_for_artist} dal]: {q} ...")
        data = http_get_json(url)
        results = data.get("results", [])

        # Ha az iTunes rate limitet dobott, azonnal átváltunk Deezerre!
        if data.get("_rate_limited") or not results:
            print("    -> iTunes rate limit / üres válasz, átváltás Deezer API-ra...")
            results = fetch_deezer_fallback(q)

        added_here = 0
        for item in results:
            if len(tracks) >= TARGET_PER_DECK:
                break
            if decade_counts.get(target_decade, 0) >= target_per_decade:
                break
            preview_url = item.get("previewUrl")
            release_date = item.get("releaseDate")
            title = (item.get("trackName") or "").strip()
            artist = (item.get("artistName") or "").strip()
            ext = item.get("ext", "m4a")
            if not (preview_url and release_date and title and artist):
                continue

            # Remixek és nem eredeti verziók kiszűrése
            if is_banned_title(title):
                continue

            # Más előadók dalainak kiszűrése (ha csak a dalcímben szerepelt a keresett név)
            if not is_valid_artist(q, artist):
                continue

            try:
                year = int(release_date[:4])
            except ValueError:
                continue
            if year < deck["minYear"] or year > deck["maxYear"]:
                continue

            # Csak az adott előadó cél-évtizedéből fogadjuk el a dalokat,
            # hogy a válogatásalbumok ne töltsék fel a későbbi évtizedek kvótáját!
            song_decade = (year // 10) * 10
            if song_decade != target_decade:
                continue

            key = f"{artist.lower()}__{title.lower()}"
            if key in seen_keys:
                continue

            artist_key = artist.lower().strip()
            if artist_counts.get(artist_key, 0) >= max_for_artist:
                continue

            idx = len(tracks) + 1
            fname = f"{idx:03d}_{year}_{safe_filename(artist, 22)}_{safe_filename(title, 28)}.{ext}"
            file_path = deck_dir / fname

            if download_file(preview_url, file_path):
                seen_keys.add(key)
                artist_counts[artist_key] = artist_counts.get(artist_key, 0) + 1
                decade_counts[song_decade] = decade_counts.get(song_decade, 0) + 1
                tracks.append({
                    "id": str(item.get("trackId") or f"{deck_id}-{idx}"),
                    "title": title,
                    "artist": artist,
                    "year": year,
                    "previewUrl": f"music/{deck_id}/{fname}",
                    "accent": CARD_ACCENTS[(idx - 1) % len(CARD_ACCENTS)],
                })
                added_here += 1
                time.sleep(DOWNLOAD_DELAY_SEC)

        catalog[deck_id] = tracks
        save_catalog(catalog)
        print(f"    -> +{added_here} dal letöltve (összesen: {len(tracks)} / {TARGET_PER_DECK})")
        time.sleep(REQUEST_DELAY_SEC + random.uniform(0.5, 3.0))


def main() -> None:
    catalog = load_existing_catalog()

    try:
        for deck in DECKS:
            build_deck(deck, catalog)
    except KeyboardInterrupt:
        print("\nMegszakítva — az eddig letöltött dalok elmentve a music/catalog.json fájlba!")
    finally:
        save_catalog(catalog)

    print("\nKész! A fájlokat itt találod:", CATALOG_PATH.resolve())
    print("Helyezd a 'music' mappát az 'index.html' mellé!")


if __name__ == "__main__":
    main()