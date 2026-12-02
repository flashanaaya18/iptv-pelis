#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
=============================================================================
EXTRACTOR Y CONVERTIDOR DE ENLACES DIRECTOS MP4 PARA IPTV (CERO ARCHIVE.ORG)
Repositorio: https://github.com/flashanaaya18/iptv-pelis
=============================================================================
Convierte cualquier enlace compartido de:
  1. Hugging Face Datasets (/blob/ -> /resolve/...?download=true)
  2. Odysee (resuelve vía JSON-RPC -> player.odycdn.com/.../video.mp4)
  3. Pixeldrain (/u/ID -> /api/file/ID#video.mp4)
  4. Catbox.moe (subida directa hasta 200 MB o enlace files.catbox.moe/*.mp4)
  5. Telegram + FileStreamBot en Hugging Face Spaces (*.hf.space/dl/...)
  6. GitHub Releases / Dropbox
en un ENLACE DIRECTO .MP4 listo para IPTV Smarters Pro, TiviMate, VLC y Velox Play.

Uso rápido:
  python sacar_enlace_mp4.py "https://huggingface.co/datasets/user/repo/blob/main/peli.mp4"
  python sacar_enlace_mp4.py "https://odysee.com/@canal:a/video:b"
  python sacar_enlace_mp4.py "https://pixeldrain.com/u/AbCdEf12"
  python sacar_enlace_mp4.py --subir-catbox "C:\\ruta\\capitulo01.mp4"
  python sacar_enlace_mp4.py --agregar-peli "Deadpool y Wolverine" 2024 "ENLACE"
  python sacar_enlace_mp4.py --agregar-serie "The Last of Us" 1 1 "ENLACE"
=============================================================================
"""

import json
import mimetypes
import os
import re
import sys
import urllib.parse
import urllib.request
import uuid

ODYSEE_API = "https://api.na-backend.odysee.com/api/v1/proxy"
CATBOX_API = "https://catbox.moe/user/api.php"


def resolver_odysee_mp4(odysee_url: str) -> str:
    """Convierte una URL pública de Odysee en su enlace directo CDN .mp4."""
    parsed = urllib.parse.urlparse(odysee_url.strip())
    path = urllib.parse.unquote(parsed.path).strip("/")
    # Limpiar prefijos como $/embed/ o $/download/
    path = re.sub(r"^\$/(embed|download)/", "", path)
    lbry_uri = "lbry://" + path.replace(":", "#")

    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "get",
        "params": {"uri": lbry_uri},
        "id": 1,
    }).encode("utf-8")

    req = urllib.request.Request(
        ODYSEE_API,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    result = data.get("result") or {}
    streaming_url = result.get("streaming_url")
    if streaming_url:
        if not streaming_url.endswith(".mp4") and "m3u8" not in streaming_url:
            streaming_url = streaming_url.rstrip("/") + "/video.mp4"
        return streaming_url

    raise RuntimeError(f"Odysee no devolvió streaming_url para: {lbry_uri} -> {data}")


def convertir_a_enlace_directo_mp4(raw_url: str) -> str:
    """Normaliza un enlace compartido al formato binario directo apto para IPTV."""
    u = raw_url.strip()
    if not u:
        return u

    lower = u.lower()

    # 0. Archive.org: /details/IDENTIFICADOR -> resuelve automáticamente el .mp4 o .mkv directo
    m_ia = re.search(r"archive\.org/details/([^/?#]+)", u, re.IGNORECASE)
    if m_ia:
        ident = m_ia.group(1)
        meta_req = urllib.request.Request(
            f"https://archive.org/metadata/{ident}",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(meta_req, timeout=12) as mr:
            mdata = json.loads(mr.read().decode("utf-8"))
        files = mdata.get("files", [])
        videos = [
            f for f in files
            if f.get("name", "").lower().endswith((".mp4", ".mkv"))
            and not f.get("name", "").lower().endswith("_512kb.mp4")
        ]
        # Preferir el archivo más grande (original o 1080p/720p completo)
        videos.sort(key=lambda x: int(x.get("size", 0) or 0), reverse=True)
        if not videos:
            raise RuntimeError(f"No se encontró archivo .mp4 o .mkv en Archive.org: {ident}")
        fname = videos[0]["name"]
        ext = ".mkv" if fname.lower().endswith(".mkv") else ".mp4"
        return f"https://archive.org/download/{ident}/{urllib.parse.quote(fname)}?vod=/movie/video{ext}"

    # 1. Hugging Face Datasets / Models: /blob/ -> /resolve/ + ?download=true
    if "huggingface.co/" in lower:
        u = re.sub(r"/blob/", "/resolve/", u)
        if "download=" not in u:
            sep = "&" if "?" in u else "?"
            u = f"{u}{sep}download=true"
        return u

    # 2. Pixeldrain: https://pixeldrain.com/u/XXXX -> https://pixeldrain.com/api/file/XXXX#video.mp4
    m_pd = re.match(r"^https?://(?:www\.)?pixeldrain\.com/u/([A-Za-z0-9]+)", u)
    if m_pd:
        file_id = m_pd.group(1)
        return f"https://pixeldrain.com/api/file/{file_id}#video.mp4"

    # 3. Odysee: resolver a player.odycdn.com/.../video.mp4
    if "odysee.com/" in lower and "player.odycdn.com" not in lower:
        return resolver_odysee_mp4(u)

    # 4. Telegram + FileStreamBot en Hugging Face Spaces (/watch/ -> /dl/)
    if ".hf.space/watch/" in lower:
        u = u.replace("/watch/", "/dl/")
        if not u.lower().endswith((".mp4", ".mkv", ".ts")):
            u = u.rstrip("/") + "/video.mp4"
        return u

    # 5. Dropbox: dl=0 -> raw=1
    if "dropbox.com/" in lower:
        u = re.sub(r"[?&]dl=0", "", u)
        sep = "&" if "?" in u else "?"
        return f"{u}{sep}raw=1"

    # 6. Google Drive share link -> Google Drive API v3 (si hay GDRIVE_API_KEY) o drive.usercontent
    m_gd = re.search(r"(?:drive\.google\.com/file/d/|id=)([A-Za-z0-9_-]{20,})", u)
    if m_gd and ("drive.google.com" in lower or "drive.usercontent.google.com" in lower):
        fid = m_gd.group(1)
        api_key = os.environ.get("GDRIVE_API_KEY", "").strip()
        if api_key:
            return f"https://www.googleapis.com/drive/v3/files/{fid}?alt=media&key={api_key}#video.mp4"
        return f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t#video.mp4"

    # Catbox, GitHub Releases, HF Space /dl/, player.odycdn.com o .mp4/.m3u8 directos pasan limpios
    return u


def subir_mp4_a_catbox(ruta_archivo: str) -> str:
    """Sube un archivo <= 200 MB a Catbox.moe gratis y devuelve el enlace .mp4 directo eterno."""
    if not os.path.isfile(ruta_archivo):
        raise FileNotFoundError(f"No existe el archivo: {ruta_archivo}")

    size_mb = os.path.getsize(ruta_archivo) / (1024 * 1024)
    if size_mb > 200:
        raise ValueError(
            f"El archivo pesa {size_mb:.1f} MB (Catbox admite hasta 200 MB). "
            "Para archivos de hasta 2 GB - 50 GB usa Telegram+HF Space, Hugging Face Datasets u Odysee."
        )

    boundary = f"----VeloxBoundary{uuid.uuid4().hex}"
    nombre = os.path.basename(ruta_archivo)
    mime = mimetypes.guess_type(nombre)[0] or "video/mp4"

    with open(ruta_archivo, "rb") as f:
        contenido_bin = f.read()

    partes = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"reqtype\"\r\n\r\nfileupload\r\n".encode("utf-8"),
        (
            f"--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"fileToUpload\"; filename=\"{nombre}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n"
        ).encode("utf-8"),
        contenido_bin,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(partes)

    req = urllib.request.Request(
        CATBOX_API,
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "VeloxIPTVUploader/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        link = resp.read().decode("utf-8").strip()

    if not link.startswith("http"):
        raise RuntimeError(f"Respuesta inesperada de Catbox: {link}")
    return link


def cargar_contenido_json(ruta_json: str) -> dict:
    if os.path.exists(ruta_json):
        with open(ruta_json, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"peliculas": [], "series": []}


def guardar_contenido_json(ruta_json: str, data: dict) -> None:
    with open(ruta_json, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def agregar_pelicula(titulo: str, anio: int, raw_url: str) -> str:
    direct_url = convertir_a_enlace_directo_mp4(raw_url)
    ruta_json = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contenido.json")
    data = cargar_contenido_json(ruta_json)
    pelis = [
        p for p in data.get("peliculas", [])
        if "ejemplo.com" not in p.get("url", "")
    ]
    pelis.append({"titulo": titulo, "anio": int(anio), "url": direct_url})
    data["peliculas"] = pelis
    guardar_contenido_json(ruta_json, data)
    return direct_url


def agregar_episodio(titulo_serie: str, temporada: int, capitulo: int, raw_url: str) -> str:
    direct_url = convertir_a_enlace_directo_mp4(raw_url)
    ruta_json = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contenido.json")
    data = cargar_contenido_json(ruta_json)
    series = []
    for s in data.get("series", []):
        eps_limpios = [e for e in s.get("episodios", []) if "ejemplo.com" not in e.get("url", "")]
        if eps_limpios:
            s["episodios"] = eps_limpios
            series.append(s)

    encontrada = None
    for s in series:
        if s.get("titulo", "").lower() == titulo_serie.lower() and int(s.get("temporada", 1)) == int(temporada):
            encontrada = s
            break

    if encontrada is None:
        encontrada = {"titulo": titulo_serie, "temporada": int(temporada), "episodios": []}
        series.append(encontrada)

    encontrada["episodios"] = [
        e for e in encontrada["episodios"] if int(e.get("capitulo", 0)) != int(capitulo)
    ]
    encontrada["episodios"].append({"capitulo": int(capitulo), "url": direct_url})
    encontrada["episodios"].sort(key=lambda x: int(x.get("capitulo", 0)))
    data["series"] = series
    guardar_contenido_json(ruta_json, data)
    return direct_url


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return

    if args[0] == "--subir-catbox" and len(args) >= 2:
        print("[*] Subiendo MP4 a Catbox.moe (gratis, enlace eterno)...")
        link = subir_mp4_a_catbox(args[1])
        print(f"\n[OK] ENLACE DIRECTO IPTV LISTO:\n{link}")
        return

    if args[0] == "--agregar-peli" and len(args) >= 4:
        titulo, anio, raw_url = args[1], int(args[2]), args[3]
        direct = agregar_pelicula(titulo, anio, raw_url)
        print(f"[OK] Película agregada a contenido.json: {titulo} ({anio})")
        print(f"     Enlace directo: {direct}")
        print("     Ahora ejecuta: python generador_iptv.py --push")
        return

    if args[0] == "--agregar-serie" and len(args) >= 5:
        titulo, temp, cap, raw_url = args[1], int(args[2]), int(args[3]), args[4]
        direct = agregar_episodio(titulo, temp, cap, raw_url)
        print(f"[OK] Episodio agregado a contenido.json: {titulo} S{temp:02d}E{cap:02d}")
        print(f"     Enlace directo: {direct}")
        print("     Ahora ejecuta: python generador_iptv.py --push")
        return

    direct = convertir_a_enlace_directo_mp4(args[0])
    print("\n[OK] ENLACE DIRECTO MP4 LISTO PARA IPTV:")
    print(direct)


if __name__ == "__main__":
    main()
