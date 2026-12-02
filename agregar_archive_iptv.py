#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
=============================================================================
IMPORTADOR AUTOMÁTICO ARCHIVE.ORG -> GITHUB IPTV (PELÍCULAS Y SERIES COMPLETAS)
Repositorio: https://github.com/flashanaaya18/iptv-pelis
=============================================================================
Detecta automáticamente películas o temporadas completas de series subidas a
Archive.org, saca los nombres oficiales y carátulas HD en español desde TMDB,
ordena Temporadas y Capítulos (S01E01, S01E02, S02E01...) para IPTV Smarters Pro,
TiviMate e IPTV Pro, actualiza peliculas.m3u / series.m3u / iptv_completo.m3u
y hace git push automático.

Ejemplos de uso:
  1) Agregar una Película desde su link de Archive.org:
     python agregar_archive_iptv.py --peli "https://archive.org/details/mi-pelicula-2026" --push

  2) Agregar una Serie completa (con 1 o varias temporadas adentro del mismo link):
     python agregar_archive_iptv.py --serie "Breaking Bad" "https://archive.org/details/breaking-bad-latino" --push

  3) Agregar una Temporada específica si los archivos solo dicen Cap 1, Cap 2...:
     python agregar_archive_iptv.py --serie "Dragon Ball Z" "https://archive.org/details/dbz-temp-2" --temporada 2 --push
=============================================================================
"""

import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

TMDB_API_KEY = "9869fab7c867e72214c8628c6029ec74"
TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p/w500"
DEFAULT_POSTER = "https://i.imgur.com/8QO9y9q.png"


def http_json(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def extraer_identificador_archive(url_or_id: str) -> str:
    s = url_or_id.strip()
    m = re.search(r"archive\.org/(?:details|download|metadata)/([^/?#]+)", s, re.IGNORECASE)
    return m.group(1) if m else s.strip("/")


def obtener_archivos_video_archive(ident: str) -> tuple[dict, list[dict]]:
    data = http_json(f"https://archive.org/metadata/{ident}")
    meta = data.get("metadata", {})
    files = data.get("files", [])

    # Agrupar por nombre base para no duplicar si Archive ya creó derivado .ia.mp4 junto al .mkv original
    originales = [
        f for f in files
        if f.get("source") == "original"
        and f.get("name", "").lower().endswith((".mp4", ".mkv"))
        and not f.get("name", "").lower().endswith("_512kb.mp4")
    ]
    if not originales:
        originales = [
            f for f in files
            if f.get("name", "").lower().endswith((".mp4", ".mkv"))
            and not f.get("name", "").lower().endswith("_512kb.mp4")
        ]
    return meta, originales


def limpiar_titulo_y_anio(raw_name: str) -> tuple[str, str]:
    sin_ext = re.sub(r"\.(mkv|mp4|avi)$", "", raw_name, flags=re.IGNORECASE)
    reemplazado = re.sub(r"[._-]+", " ", sin_ext)
    m_anio = re.search(r"\b(19\d{2}|20\d{2})\b", reemplazado)
    anio = m_anio.group(1) if m_anio else ""
    if m_anio:
        titulo = reemplazado[: m_anio.start()].strip()
    else:
        titulo = re.sub(r"\b(720p|1080p|latino|dual|lat|hd|dvdrip|brrip)\b.*", "", reemplazado, flags=re.IGNORECASE).strip()
    return (titulo or reemplazado.strip()), anio


def tmdb_buscar_peli(titulo: str, anio: str = "") -> tuple[str, str, str]:
    params = {"api_key": TMDB_API_KEY, "language": "es-MX", "query": titulo}
    if anio:
        params["year"] = anio
    data = http_json(f"{TMDB_BASE_URL}/search/movie?{urllib.parse.urlencode(params)}")
    results = data.get("results") or []
    if not results and anio:
        params.pop("year", None)
        data = http_json(f"{TMDB_BASE_URL}/search/movie?{urllib.parse.urlencode(params)}")
        results = data.get("results") or []
    if results:
        r = results[0]
        oficial = r.get("title") or titulo
        fecha = r.get("release_date") or ""
        anio_final = fecha.split("-")[0] if fecha else anio
        poster = f"{TMDB_IMG_BASE}{r['poster_path']}" if r.get("poster_path") else DEFAULT_POSTER
        return oficial, anio_final, poster
    return titulo, anio, DEFAULT_POSTER


def detectar_temporada_y_capitulo(filename: str, temporada_default: int = 1) -> tuple[int, int]:
    """
    Detecta patrones:
      - S01E02 / s1e2 / S01 E02
      - T01E02 / Temp 1 Cap 2
      - 1x02 / 01x02
      - E02 / Cap 02 / Capitulo 2 / Episodio 2 / Parte 2
    """
    patrones_se = [
        r"[Ss](\d{1,2})[\s._-]*[Ee](\d{1,3})",
        r"[Tt](?:emp(?:orada)?)?[\s._-]*(\d{1,2})[\s._-]*(?:[Ee]|[Cc]ap(?:itulo)?)[\s._-]*(\d{1,3})",
        r"\b(\d{1,2})[xX](\d{1,3})\b",
    ]
    for pat in patrones_se:
        m = re.search(pat, filename)
        if m:
            return int(m.group(1)), int(m.group(2))

    patrones_solo_ep = [
        r"(?:[Ee]p(?:isodio)?|[Cc]ap(?:itulo)?|[Ee])\s*[-_.]?\s*(\d{1,3})\b",
        r"(?:^|[\s._-])(\d{1,3})(?=\.(?:mp4|mkv)$)",
    ]
    for pat in patrones_solo_ep:
        m = re.search(pat, filename)
        if m:
            return temporada_default, int(m.group(1))

    return temporada_default, 1


def tmdb_datos_serie(nombre_serie: str) -> tuple[int | None, str, str]:
    params = {"api_key": TMDB_API_KEY, "language": "es-MX", "query": nombre_serie}
    data = http_json(f"{TMDB_BASE_URL}/search/tv?{urllib.parse.urlencode(params)}")
    results = data.get("results") or []
    if results:
        r = results[0]
        sid = r.get("id")
        oficial = r.get("name") or nombre_serie
        poster = f"{TMDB_IMG_BASE}{r['poster_path']}" if r.get("poster_path") else DEFAULT_POSTER
        return sid, oficial, poster
    return None, nombre_serie, DEFAULT_POSTER


def tmdb_mapa_episodios(serie_id: int | None, temporada: int) -> dict[int, str]:
    if not serie_id:
        return {}
    try:
        params = {"api_key": TMDB_API_KEY, "language": "es-MX"}
        data = http_json(f"{TMDB_BASE_URL}/tv/{serie_id}/season/{temporada}?{urllib.parse.urlencode(params)}")
        return {
            int(ep["episode_number"]): (ep.get("name") or f"Episodio {ep['episode_number']}")
            for ep in (data.get("episodes") or [])
            if "episode_number" in ep
        }
    except Exception:
        return {}


def limpiar_ascii_seguro(texto: str) -> str:
    return texto.replace('"', "'").strip()


def insertar_en_m3u(ruta_archivo: str, marcador_seccion: str, bloque_nuevo: str, url_unica: str) -> bool:
    if not os.path.exists(ruta_archivo):
        contenido = "#EXTM3U\n\n" + bloque_nuevo
        with open(ruta_archivo, "w", encoding="utf-8") as f:
            f.write(contenido)
        return True

    with open(ruta_archivo, "r", encoding="utf-8") as f:
        contenido = f.read()

    if url_unica in contenido:
        return False

    if marcador_seccion in contenido:
        partes = contenido.split(marcador_seccion, 1)
        nuevo = partes[0] + marcador_seccion + "\n\n" + bloque_nuevo.strip() + "\n" + partes[1].lstrip("\r\n")
    else:
        nuevo = contenido.rstrip() + "\n\n" + bloque_nuevo.strip() + "\n"

    with open(ruta_archivo, "w", encoding="utf-8") as f:
        f.write(nuevo)
    return True


def importar_pelicula_archive(archive_link: str, titulo_manual: str = "") -> None:
    ident = extraer_identificador_archive(archive_link)
    meta, videos = obtener_archivos_video_archive(ident)
    if not videos:
        raise RuntimeError(f"No hay archivos .mp4 o .mkv en {ident}")

    videos.sort(key=lambda x: int(x.get("size", 0) or 0), reverse=True)
    fname = videos[0]["name"]
    raw_title = titulo_manual or meta.get("title") or fname
    titulo_limpio, anio = limpiar_titulo_y_anio(raw_title)
    oficial, anio_final, poster = tmdb_buscar_peli(titulo_limpio, anio)

    oficial_safe = limpiar_ascii_seguro(oficial)
    grupo = f"Peliculas | {anio_final}" if anio_final else "Peliculas"
    etiqueta_visible = f"{oficial_safe} ({anio_final})" if anio_final else oficial_safe
    stream_url = f"https://archive.org/download/{ident}/{urllib.parse.quote(fname)}?vod=/movie/video.mp4"

    bloque = (
        f'#EXTINF:-1 tvg-type="movie" tvg-name="{oficial_safe}" '
        f'tvg-logo="{poster}" group-title="{grupo}",{etiqueta_visible}\n'
        f"{stream_url}\n"
    )

    base_dir = os.path.dirname(os.path.abspath(__file__))
    marcador = "# ==========================================\n# PELICULAS (CINE)\n# =========================================="
    for nombre_m3u in ("peliculas.m3u", "iptv_completo.m3u"):
        insertar_en_m3u(os.path.join(base_dir, nombre_m3u), marcador, bloque, stream_url)

    print(f"[OK] Película agregada: {etiqueta_visible}")
    print(f"     Stream: {stream_url}")


def importar_serie_archive(nombre_serie: str, archive_link: str, temporada_forzada: int = 1) -> None:
    ident = extraer_identificador_archive(archive_link)
    _, videos = obtener_archivos_video_archive(ident)
    if not videos:
        raise RuntimeError(f"No hay capítulos .mp4 o .mkv en {ident}")

    serie_id, oficial, poster = tmdb_datos_serie(nombre_serie)
    oficial_safe = limpiar_ascii_seguro(oficial)

    # Detectar (temporada, capitulo) de cada archivo y ordenar numéricamente
    caps_detectados = []
    for f in videos:
        fname = f["name"]
        temp_num, cap_num = detectar_temporada_y_capitulo(fname, temporada_forzada)
        caps_detectados.append((temp_num, cap_num, fname))

    caps_detectados.sort(key=lambda x: (x[0], x[1], x[2]))

    cache_nombres_temp: dict[int, dict[int, str]] = {}
    lineas_unificadas = []
    lineas_solo_series = []

    for temp_num, cap_num, fname in caps_detectados:
        if temp_num not in cache_nombres_temp:
            cache_nombres_temp[temp_num] = tmdb_mapa_episodios(serie_id, temp_num)
        ep_nombre = limpiar_ascii_seguro(
            cache_nombres_temp[temp_num].get(cap_num, f"Episodio {cap_num}")
        )

        codigo_se = f"S{temp_num:02d}E{cap_num:02d}"
        stream_url = f"https://archive.org/download/{ident}/{urllib.parse.quote(fname)}?vod=/series/video.mp4"

        lineas_unificadas.append(
            f'#EXTINF:-1 tvg-type="serie" tvg-name="{oficial_safe} {codigo_se}" '
            f'tvg-logo="{poster}" group-title="Series | {oficial_safe}",'
            f"{oficial_safe} - {codigo_se} - {ep_nombre}\n{stream_url}\n"
        )
        lineas_solo_series.append(
            f'#EXTINF:-1 tvg-type="series" tvg-name="{oficial_safe} {codigo_se}" '
            f'tvg-logo="{poster}" group-title="Series | {oficial_safe} (T{temp_num})",'
            f"{oficial_safe} {codigo_se} - {ep_nombre}\n{stream_url}\n"
        )
        print(f"  [+] {oficial_safe} {codigo_se} - {ep_nombre}")

    base_dir = os.path.dirname(os.path.abspath(__file__))
    marcador_series = "# ==========================================\n# SERIES\n# =========================================="
    bloque_uni = "\n".join(lineas_unificadas)
    primera_url = f"https://archive.org/download/{ident}/"

    for nombre_m3u in ("peliculas.m3u", "iptv_completo.m3u"):
        insertar_en_m3u(os.path.join(base_dir, nombre_m3u), marcador_series, bloque_uni, primera_url)

    ruta_series = os.path.join(base_dir, "series.m3u")
    insertar_en_m3u(ruta_series, "#EXTM3U", "\n".join(lineas_solo_series), primera_url)
    print(f"\n[OK] Serie '{oficial_safe}' importada ({len(caps_detectados)} capítulos ordenados).")


def hacer_git_push() -> None:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    subprocess.run(["git", "add", "peliculas.m3u", "series.m3u", "iptv_completo.m3u"], cwd=base_dir, check=False)
    subprocess.run(["git", "commit", "-m", "Actualizar catalogo IPTV desde Archive.org"], cwd=base_dir, check=False)
    subprocess.run(["git", "push", "origin", "main"], cwd=base_dir, check=True)
    print("[OK] Subido a GitHub (flashanaaya18/iptv-pelis) correctamente.")


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return

    push = "--push" in args
    clean_args = [a for a in args if a != "--push"]

    if clean_args[0] == "--peli" and len(clean_args) >= 2:
        link = clean_args[1]
        titulo = clean_args[2] if len(clean_args) >= 3 else ""
        importar_pelicula_archive(link, titulo)
    elif clean_args[0] == "--serie" and len(clean_args) >= 3:
        nombre = clean_args[1]
        link = clean_args[2]
        temp = 1
        if "--temporada" in clean_args:
            idx = clean_args.index("--temporada")
            if idx + 1 < len(clean_args):
                temp = int(clean_args[idx + 1])
        importar_serie_archive(nombre, link, temp)
    else:
        print(__doc__)
        return

    if push:
        hacer_git_push()


if __name__ == "__main__":
    main()
