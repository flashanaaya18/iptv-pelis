#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
=============================================================================
GENERADOR Y SINCRONIZADOR IPTV CON TMDB PARA GITHUB (IPTV SMARTERS & IPTV PRO)
=============================================================================
Este script:
1. Lee tu lista de películas y series desde 'contenido.json'.
2. Consulta la API oficial de TheMovieDB (TMDB) para extraer:
   - Título oficial en español
   - Carátula / Póster HD (500px)
   - Género real (Acción, Terror, Comedia, etc.)
   - Año de lanzamiento
   - Nombres de cada capítulo de series (S01E01, S01E02...)
3. Genera automáticamente los archivos M3U8 para tus apps:
   - 'peliculas.m3u'
   - 'series.m3u'
   - 'iptv_completo.m3u'
4. Hace commit y push automático a tu repositorio de GitHub:
   https://github.com/flashanaaya18/iptv-pelis
=============================================================================
"""

import os
import sys
import json
import urllib.request
import urllib.parse
import subprocess

TMDB_API_KEY = "9869fab7c867e72214c8628c6029ec74"
TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"

GENEROS_TMDB = {
    28: "Acción", 12: "Aventura", 16: "Animación", 35: "Comedia",
    80: "Crimen", 99: "Documental", 18: "Drama", 10751: "Familiar",
    14: "Fantasía", 36: "Historia", 27: "Terror", 10402: "Música",
    9648: "Misterio", 10749: "Romance", 878: "Ciencia Ficción",
    10770: "Película de TV", 53: "Suspense", 10752: "Bélica", 37: "Western",
    10759: "Acción & Aventura", 10762: "Kids", 10763: "Noticias",
    10764: "Reality", 10765: "Sci-Fi & Fantasy", 10766: "Soap",
    10767: "Talk", 10768: "War & Politics"
}

def consultar_tmdb(endpoint, params=None):
    if params is None:
        params = {}
    params["api_key"] = TMDB_API_KEY
    params["language"] = "es-MX"
    url = f"{TMDB_BASE_URL}{endpoint}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"  [!] Error al consultar TMDB en {endpoint}: {e}")
        return None

def buscar_pelicula(titulo, anio=None):
    params = {"query": titulo}
    if anio:
        params["year"] = str(anio)
    data = consultar_tmdb("/search/movie", params)
    if data and data.get("results"):
        return data["results"][0]
    return None

def buscar_serie(titulo):
    params = {"query": titulo}
    data = consultar_tmdb("/search/tv", params)
    if data and data.get("results"):
        return data["results"][0]
    return None

def obtener_episodio_nombre(serie_id, temporada, capitulo):
    data = consultar_tmdb(f"/tv/{serie_id}/season/{temporada}")
    if data and data.get("episodes"):
        for ep in data["episodes"]:
            if ep.get("episode_number") == capitulo:
                return ep.get("name", f"Episodio {capitulo}")
    return f"Episodio {capitulo}"

def procesar_contenido():
    directorio_actual = os.path.dirname(os.path.abspath(__file__))
    archivo_json = os.path.join(directorio_actual, "contenido.json")

    if not os.path.exists(archivo_json):
        print(f"[!] No se encontró '{archivo_json}'. Creando plantilla de ejemplo...")
        plantilla = {
            "peliculas": [
                {
                    "titulo": "Deadpool y Wolverine",
                    "anio": 2024,
                    "url": "https://ejemplo.com/deadpool_wolverine.m3u8"
                },
                {
                    "titulo": "Avatar: El Camino del Agua",
                    "anio": 2022,
                    "url": "https://ejemplo.com/avatar_2.m3u8"
                }
            ],
            "series": [
                {
                    "titulo": "The Last of Us",
                    "temporada": 1,
                    "episodios": [
                        {"capitulo": 1, "url": "https://ejemplo.com/tlou_s01e01.m3u8"},
                        {"capitulo": 2, "url": "https://ejemplo.com/tlou_s01e02.m3u8"}
                    ]
                }
            ]
        }
        with open(archivo_json, "w", encoding="utf-8") as f:
            json.dump(plantilla, f, indent=2, ensure_ascii=False)
        print(f"[+] Plantilla creada en '{archivo_json}'. Edítala con tus títulos y enlaces.")

    with open(archivo_json, "r", encoding="utf-8") as f:
        contenido = json.load(f)

    lineas_peliculas = ["#EXTM3U\n"]
    lineas_series = ["#EXTM3U\n"]

    # 1. Procesar Películas
    print("\n--- 🎬 PROCESANDO PELÍCULAS CON TMDB ---")
    peliculas = contenido.get("peliculas", [])
    for p in peliculas:
        titulo_raw = p.get("titulo", "")
        url = p.get("url", "")
        anio_raw = p.get("anio")
        print(f"Buscando: {titulo_raw}...")

        tmdb = buscar_pelicula(titulo_raw, anio_raw)
        if tmdb:
            tmdb_id = tmdb.get("id", "")
            titulo_oficial = tmdb.get("title", titulo_raw)
            fecha = tmdb.get("release_date", "")
            anio = fecha.split("-")[0] if fecha else (anio_raw or "")
            poster_path = tmdb.get("poster_path")
            poster_url = f"{TMDB_IMAGE_BASE}{poster_path}" if poster_path else "https://i.imgur.com/8QO9y9q.png"
            
            genre_ids = tmdb.get("genre_ids", [])
            genero = GENEROS_TMDB.get(genre_ids[0], "Películas") if genre_ids else "Películas"
            
            lineas_peliculas.append(
                f'#EXTINF:-1 tvg-id="tmdb_{tmdb_id}" tvg-name="{titulo_oficial}" tvg-logo="{poster_url}" group-title="{genero}",{titulo_oficial} ({anio})\n{url}\n'
            )
            print(f"  [✓] Encontrada: {titulo_oficial} ({anio}) | Género: {genero}")
        else:
            lineas_peliculas.append(
                f'#EXTINF:-1 tvg-name="{titulo_raw}" group-title="Películas",{titulo_raw}\n{url}\n'
            )
            print(f"  [-] No en TMDB. Agregada como básica: {titulo_raw}")

    # 2. Procesar Series
    print("\n--- 📺 PROCESANDO SERIES CON TMDB ---")
    series = contenido.get("series", [])
    for s in series:
        nombre_serie = s.get("titulo", "")
        temporada = s.get("temporada", 1)
        episodios = s.get("episodios", [])
        print(f"Buscando Serie: {nombre_serie} (Temporada {temporada})...")

        tmdb_s = buscar_serie(nombre_serie)
        serie_id = tmdb_s.get("id") if tmdb_s else None
        nombre_oficial = tmdb_s.get("name", nombre_serie) if tmdb_s else nombre_serie
        poster_path = tmdb_s.get("poster_path") if tmdb_s else None
        poster_url = f"{TMDB_IMAGE_BASE}{poster_path}" if poster_path else "https://i.imgur.com/8QO9y9q.png"
        
        genre_ids = tmdb_s.get("genre_ids", []) if tmdb_s else []
        genero_serie = GENEROS_TMDB.get(genre_ids[0], "Series") if genre_ids else "Series"

        for ep in episodios:
            cap_num = ep.get("capitulo", 1)
            url_ep = ep.get("url", "")
            
            nombre_cap = f"Episodio {cap_num}"
            if serie_id:
                nombre_cap = obtener_episodio_nombre(serie_id, temporada, cap_num)
            
            # Formato estándar reconocido por IPTV Smarters Pro, IPTV Pro y TiviMate:
            tag_name = f"{nombre_oficial} S{temporada:02d}E{cap_num:02d}"
            titulo_display = f"{nombre_oficial} S{temporada:02d}E{cap_num:02d} - {nombre_cap}"
            grupo = f"{nombre_oficial} (T{temporada})"
            
            lineas_series.append(
                f'#EXTINF:-1 tvg-id="tmdb_tv_{serie_id}_{temporada}_{cap_num}" tvg-name="{tag_name}" tvg-logo="{poster_url}" group-title="{grupo}",{titulo_display}\n{url_ep}\n'
            )
            print(f"  [✓] {tag_name}: {nombre_cap}")

    # 3. Guardar archivos M3U
    ruta_pelis = os.path.join(directorio_actual, "peliculas.m3u")
    ruta_series = os.path.join(directorio_actual, "series.m3u")
    ruta_completo = os.path.join(directorio_actual, "iptv_completo.m3u")

    with open(ruta_pelis, "w", encoding="utf-8") as f:
        f.writelines(lineas_peliculas)

    with open(ruta_series, "w", encoding="utf-8") as f:
        f.writelines(lineas_series)

    with open(ruta_completo, "w", encoding="utf-8") as f:
        f.writelines(lineas_peliculas)
        f.write("\n# ==================== SERIES ====================\n\n")
        f.writelines(lineas_series[1:])

    print("\n[+] ¡Archivos generados exitosamente!")
    print(f"  -> {ruta_pelis}")
    print(f"  -> {ruta_series}")
    print(f"  -> {ruta_completo}")

def subir_a_github():
    print("\n--- 🚀 SUBIENDO CAMBIOS A GITHUB (flashanaaya18/iptv-pelis) ---")
    directorio = os.path.dirname(os.path.abspath(__file__))
    comandos = [
        ["git", "init"],
        ["git", "branch", "-M", "main"],
        ["git", "remote", "remove", "origin"],
        ["git", "remote", "add", "origin", "https://github.com/flashanaaya18/iptv-pelis.git"],
        ["git", "add", "."],
        ["git", "commit", "-m", "Actualizar listas IPTV con metadata TMDB"],
        ["git", "push", "-u", "origin", "main"]
    ]
    for cmd in comandos:
        try:
            res = subprocess.run(cmd, cwd=directorio, capture_output=True, text=True)
            if res.returncode != 0 and "remove" not in cmd:
                print(f"  [Info] {' '.join(cmd)}: {res.stderr.strip() or res.stdout.strip()}")
            else:
                print(f"  [OK] {' '.join(cmd)}")
        except Exception as e:
            print(f"  [!] Falló al ejecutar {cmd}: {e}")

if __name__ == "__main__":
    procesar_contenido()
    if "--push" in sys.argv or "-p" in sys.argv:
        subir_a_github()
