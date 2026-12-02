#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
=============================================================================
ROBOT NUBE 24/7: TELEGRAM -> ARCHIVE.ORG S3 -> GITHUB IPTV (CERO PC PRENDIDA)
=============================================================================
Corre automaticamente en GitHub Actions (o cualquier entorno cloud) sin
necesidad de mantener ninguna PC encendida:
1. Revisa mensajes y comandos nuevos en el grupo privado "Juego panel".
2. Descarga videos nuevos (hasta 2 GB via MTProto Telethon + cryptg) directo
   en la nube a alta velocidad.
3. Los sube directo por S3 a Archive.org con noindex=true y queue-derive=0
   para disponibilidad HTTP 206 inmediata y permanente 24/7.
4. Obtiene caratula HD y metadatos en espanol desde TMDB (Pelicula o Serie
   ordenada por SxxExx) y actualiza peliculas.m3u.
=============================================================================
"""

import asyncio
import json
import os
import random
import re
import string
import time
import unicodedata
import urllib.parse
import requests
from telethon import TelegramClient
from telethon.tl.types import DocumentAttributeFilename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
M3U_PATH = os.path.join(BASE_DIR, "peliculas.m3u")
STATE_PATH = os.path.join(BASE_DIR, ".github", "estado_telegram.json")
TMP_DIR = os.path.join(BASE_DIR, "tmp_downloads")

TG_API_ID = int(os.environ["TG_API_ID"])
TG_API_HASH = os.environ["TG_API_HASH"].strip()
BOT_TOKEN_1 = os.environ["BOT_TOKEN_1"].strip()
BOT_TOKEN_2 = os.environ["BOT_TOKEN_2"].strip()
BOT_TOKEN_3 = os.getenv("BOT_TOKEN_3", "").strip()
MTPROTO_TOKENS = [t for t in (BOT_TOKEN_1, BOT_TOKEN_3) if t]
TARGET_CHAT_ID = int(os.environ["TARGET_CHAT_ID"])
IAS3_ACCESS_KEY = os.environ["IAS3_ACCESS_KEY"].strip()
IAS3_SECRET_KEY = os.environ["IAS3_SECRET_KEY"].strip()
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "9869fab7c867e72214c8628c6029ec74").strip()

TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p/w500"
DEFAULT_POSTER = "https://i.imgur.com/8QO9y9q.png"

MARCADOR_PELIS = "# ==========================================\n# PELICULAS (CINE)\n# =========================================="
MARCADOR_SERIES = "# ==========================================\n# SERIES\n# =========================================="
VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".ts", ".webm", ".m4v")


def cargar_estado() -> dict:
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"last_scanned_msg_id": 0, "last_update_id": 0, "items": {}}


def guardar_estado(estado: dict) -> None:
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(estado, f, indent=2, ensure_ascii=False)


def tg_send_reply(chat_id: int, reply_to_id: int, text: str) -> int | None:
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN_2}/sendMessage",
            json={
                "chat_id": chat_id,
                "reply_to_message_id": reply_to_id,
                "text": text,
                "parse_mode": "Markdown",
                "disable_web_page_preview": True,
            },
            timeout=15,
        ).json()
        return r.get("result", {}).get("message_id")
    except Exception:
        return None


def tg_edit_message(chat_id: int, msg_id: int | None, text: str) -> None:
    if not msg_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN_2}/editMessageText",
            json={
                "chat_id": chat_id,
                "message_id": msg_id,
                "text": text,
                "parse_mode": "Markdown",
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
    except Exception:
        pass


def slugify_ascii(texto: str, max_len: int = 42) -> str:
    norm = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()
    limpio = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    return (limpio[:max_len].strip("-")) or "video"


def limpiar_ascii_seguro(texto: str) -> str:
    return texto.replace('"', "'").replace("\n", " ").replace("\r", " ").strip()


def extraer_nombre_archivo(msg) -> str:
    if getattr(msg, "document", None):
        for attr in msg.document.attributes:
            if isinstance(attr, DocumentAttributeFilename) and attr.file_name:
                return attr.file_name
    return ""


def es_mensaje_video(msg) -> bool:
    if not msg:
        return False
    if getattr(msg, "video", None):
        return True
    doc = getattr(msg, "document", None)
    if not doc:
        return False
    mime = (getattr(doc, "mime_type", "") or "").lower()
    if mime.startswith("video/"):
        return True
    return extraer_nombre_archivo(msg).lower().endswith(VIDEO_EXTS)


def analizar_texto_media(raw_text: str) -> dict:
    sin_ext = re.sub(r"\.(mkv|mp4|avi|mov|ts|webm|m4v)$", "", raw_text.strip(), flags=re.IGNORECASE)
    limpio = re.sub(r"[._]+", " ", sin_ext)
    limpio = re.sub(r"\s+", " ", limpio).strip()
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", limpio) if unicodedata.category(c) != "Mn"
    )

    patrones_se = [
        r"^(.*?)\b[Ss](\d{1,2})[\s._-]*[Ee](\d{1,3})\b",
        r"^(.*?)\b[Tt](?:emp(?:orada)?)?[\s._-]*(\d{1,2})[\s._:-]*(?:[Ee]p?(?:isodio)?|[Cc](?:ap(?:itulo)?)?)[\s._#-]*(\d{1,3})\b",
        r"^(.*?)\b(\d{1,2})[xX](\d{1,3})\b",
    ]
    for pat in patrones_se:
        m = re.search(pat, sin_tildes, flags=re.IGNORECASE)
        if m:
            serie_raw = m.group(1).strip(" -:|")
            serie_raw = re.sub(r"\b(720p|1080p|latino|dual|lat|hd)\b.*", "", serie_raw, flags=re.IGNORECASE).strip(" -:|")
            return {
                "tipo": "serie",
                "titulo": serie_raw or "Serie",
                "temporada": int(m.group(2)),
                "capitulo": int(m.group(3)),
            }

    pat_solo_cap = r"^(.*?)\b(?:[Cc]ap(?:itulo)?|[Ee]pisodio|[Ee]p)[\s._#-]*(\d{1,3})\b"
    m_cap = re.search(pat_solo_cap, sin_tildes, flags=re.IGNORECASE)
    if m_cap and m_cap.group(1).strip(" -:|"):
        return {
            "tipo": "serie",
            "titulo": m_cap.group(1).strip(" -:|"),
            "temporada": 1,
            "capitulo": int(m_cap.group(2)),
        }

    m_anio = re.search(r"\b(19\d{2}|20\d{2})\b", limpio)
    anio = m_anio.group(1) if m_anio else ""
    if m_anio and m_anio.start() > 1:
        titulo = limpio[: m_anio.start()].strip(" -()[]")
    else:
        titulo = re.sub(
            r"\b(720p|1080p|2160p|4k|latino|dual|subtitulado|castellano|lat|hd|web-dl|bluray|brrip|dvdrip)\b.*",
            "",
            limpio,
            flags=re.IGNORECASE,
        ).strip(" -()[]")
    return {"tipo": "movie", "titulo": titulo or limpio, "anio": anio}


def tmdb_buscar_pelicula(titulo: str, anio: str = "") -> tuple[str, str, str]:
    try:
        params = {"api_key": TMDB_API_KEY, "language": "es-MX", "query": titulo}
        if anio:
            params["year"] = anio
        r = requests.get(f"{TMDB_BASE_URL}/search/movie", params=params, timeout=15)
        results = r.json().get("results") or []
        if not results and anio:
            params.pop("year", None)
            r = requests.get(f"{TMDB_BASE_URL}/search/movie", params=params, timeout=15)
            results = r.json().get("results") or []
        if results:
            top = results[0]
            oficial = top.get("title") or titulo
            fecha = top.get("release_date") or ""
            anio_final = fecha.split("-")[0] if fecha else anio
            poster = f"{TMDB_IMG_BASE}{top['poster_path']}" if top.get("poster_path") else DEFAULT_POSTER
            return oficial, anio_final, poster
    except Exception as exc:
        print(f"[WARN] TMDB movie fallback: {exc}")
    return titulo, anio, DEFAULT_POSTER


def tmdb_buscar_serie_y_ep(titulo: str, temporada: int, capitulo: int) -> tuple[str, str, str]:
    oficial = titulo
    poster = DEFAULT_POSTER
    ep_name = f"Episodio {capitulo}"
    try:
        r = requests.get(
            f"{TMDB_BASE_URL}/search/tv",
            params={"api_key": TMDB_API_KEY, "language": "es-MX", "query": titulo},
            timeout=15,
        )
        results = r.json().get("results") or []
        if results:
            top = results[0]
            serie_id = top.get("id")
            oficial = top.get("name") or titulo
            if top.get("poster_path"):
                poster = f"{TMDB_IMG_BASE}{top['poster_path']}"
            if serie_id:
                r_ep = requests.get(
                    f"{TMDB_BASE_URL}/tv/{serie_id}/season/{temporada}",
                    params={"api_key": TMDB_API_KEY, "language": "es-MX"},
                    timeout=15,
                )
                for ep in r_ep.json().get("episodes") or []:
                    if int(ep.get("episode_number", -1)) == capitulo:
                        ep_name = ep.get("name") or ep_name
                        break
    except Exception as exc:
        print(f"[WARN] TMDB serie fallback: {exc}")
    return oficial, poster, ep_name


def subir_a_archive_s3(local_path: str, titulo_visible: str, msg_id: int) -> str:
    ext = ".mkv" if local_path.lower().endswith(".mkv") else ".mp4"
    remote_fname = f"video{ext}"
    suf = "".join(random.choices(string.ascii_lowercase + string.digits, k=4))
    ident = f"velox-{slugify_ascii(titulo_visible)}-m{msg_id}-{suf}"
    ascii_title = unicodedata.normalize("NFKD", titulo_visible).encode("ascii", "ignore").decode("ascii") or ident

    s3_url = f"https://s3.us.archive.org/{ident}/{remote_fname}"
    file_size = os.path.getsize(local_path)
    headers = {
        "Authorization": f"LOW {IAS3_ACCESS_KEY}:{IAS3_SECRET_KEY}",
        "x-archive-auto-make-bucket": "1",
        "x-archive-meta-mediatype": "movies",
        "x-archive-meta-title": ascii_title[:90],
        "x-archive-meta-noindex": "true",
        "x-archive-queue-derive": "0",
        "Content-Type": "video/x-matroska" if ext == ".mkv" else "video/mp4",
        "Content-Length": str(file_size),
    }

    for intento in range(1, 5):
        try:
            print(f"[S3] Subiendo {file_size / (1024*1024):.1f} MB -> {s3_url} (intento {intento}/4)...")
            with open(local_path, "rb") as fh:
                resp = requests.put(s3_url, data=fh, headers=headers, timeout=1800)
            if resp.status_code in (200, 201):
                download_url = f"https://archive.org/download/{ident}/{remote_fname}"
                print(f"[S3 OK] Enlace permanente creado: {download_url}")
                return download_url
            print(f"[S3 WARN] HTTP {resp.status_code}: {resp.text[:200]}")
        except Exception as exc:
            print(f"[S3 ERROR] Intento {intento}: {exc}")
        time.sleep(intento * 8)

    raise RuntimeError(f"Fallo subida S3 a Archive.org tras 4 intentos ({ident})")


def ordenar_seccion_series(contenido: str) -> str:
    if MARCADOR_SERIES not in contenido:
        return contenido
    antes, resto = contenido.split(MARCADOR_SERIES, 1)
    m_next = re.search(r"\n# ={10,}\n", resto)
    if m_next:
        cuerpo_series = resto[: m_next.start()]
        despues = resto[m_next.start() :]
    else:
        cuerpo_series = resto
        despues = ""

    lineas = [l.strip() for l in cuerpo_series.strip().splitlines() if l.strip()]
    pares = []
    i = 0
    while i < len(lineas):
        if lineas[i].startswith("#EXTINF") and i + 1 < len(lineas):
            ext = lineas[i]
            url = lineas[i + 1]
            m_grp = re.search(r'group-title="([^"]+)"', ext)
            grp = m_grp.group(1) if m_grp else ""
            m_se = re.search(r"S(\d{1,2})E(\d{1,3})", ext, re.IGNORECASE)
            s_num = int(m_se.group(1)) if m_se else 99
            e_num = int(m_se.group(2)) if m_se else 999
            pares.append((grp.lower(), s_num, e_num, ext, url))
            i += 2
        else:
            i += 1

    pares.sort(key=lambda x: (x[0], x[1], x[2]))
    bloques = "\n\n".join(f"{ext}\n{url}" for _, _, _, ext, url in pares)
    nuevo_series = f"\n\n{bloques}\n" if bloques else "\n"
    return antes + MARCADOR_SERIES + nuevo_series + despues


def actualizar_m3u_local(msg_id: int, bloque: str, es_serie: bool, url_anterior: str = "") -> None:
    if os.path.exists(M3U_PATH):
        with open(M3U_PATH, "r", encoding="utf-8") as f:
            contenido = f.read()
    else:
        contenido = f"#EXTM3U\n\n{MARCADOR_PELIS}\n\n{MARCADOR_SERIES}\n"

    # Quitar cualquier entrada temporal previa de tunel para el mismo msg_id
    contenido = re.sub(
        rf"#EXTINF:[^\n]*\nhttps?://[^\s/]+/stream/{msg_id}/video\.mp4[^\n]*\n?",
        "",
        contenido,
        flags=re.MULTILINE,
    )
    # Quitar URL anterior si se esta republicando con /subir
    if url_anterior:
        contenido = re.sub(
            rf"#EXTINF:[^\n]*\n{re.escape(url_anterior)}\n?",
            "",
            contenido,
            flags=re.MULTILINE,
        )

    marcador = MARCADOR_SERIES if es_serie else MARCADOR_PELIS
    if marcador in contenido:
        p0, p1 = contenido.split(marcador, 1)
        nuevo = f"{p0}{marcador}\n\n{bloque}\n\n{p1.lstrip()}"
    else:
        nuevo = f"{contenido.rstrip()}\n\n{marcador}\n\n{bloque}\n"

    if es_serie:
        nuevo = ordenar_seccion_series(nuevo)

    nuevo = re.sub(r"\n{3,}", "\n\n", nuevo).strip() + "\n"
    with open(M3U_PATH, "w", encoding="utf-8") as f:
        f.write(nuevo)


def eliminar_de_m3u_local(url_objetivo: str, msg_id: int) -> bool:
    if not os.path.exists(M3U_PATH):
        return False
    with open(M3U_PATH, "r", encoding="utf-8") as f:
        contenido = f.read()
    original = contenido
    if url_objetivo:
        contenido = re.sub(
            rf"#EXTINF:[^\n]*\n{re.escape(url_objetivo)}\n?",
            "",
            contenido,
            flags=re.MULTILINE,
        )
    contenido = re.sub(
        rf"#EXTINF:[^\n]*\nhttps?://[^\s/]+/stream/{msg_id}/video\.mp4[^\n]*\n?",
        "",
        contenido,
        flags=re.MULTILINE,
    )
    if contenido == original:
        return False
    contenido = re.sub(r"\n{3,}", "\n\n", contenido).strip() + "\n"
    with open(M3U_PATH, "w", encoding="utf-8") as f:
        f.write(contenido)
    return True


def revisar_comandos_getupdates(estado: dict) -> tuple[dict[int, str], set[int], int]:
    """
    Lee comandos (/estado, /borrar, /subir) desde la cola HTTP de BOT_TOKEN_2.
    Retorna: (re_subir_titulos, ids_a_borrar, max_msg_id_visto)
    """
    re_subir: dict[int, str] = {}
    a_borrar: set[int] = set()
    max_msg_id = int(estado.get("last_scanned_msg_id", 0))
    offset = int(estado.get("last_update_id", 0)) + 1

    try:
        r = requests.get(
            f"https://api.telegram.org/bot{BOT_TOKEN_2}/getUpdates",
            params={"offset": offset, "limit": 100, "timeout": 2},
            timeout=15,
        ).json()
        for upd in r.get("result") or []:
            estado["last_update_id"] = max(int(estado.get("last_update_id", 0)), int(upd["update_id"]))
            msg = upd.get("message") or upd.get("channel_post")
            if not msg:
                continue
            chat_id = msg.get("chat", {}).get("id")
            if chat_id != TARGET_CHAT_ID:
                continue
            mid = int(msg["message_id"])
            max_msg_id = max(max_msg_id, mid)
            texto = (msg.get("text") or msg.get("caption") or "").strip()
            rep = msg.get("reply_to_message")

            if texto.lower().startswith(("/estado", "/status")):
                total = len(estado.get("items", {}))
                tg_send_reply(
                    TARGET_CHAT_ID,
                    mid,
                    "☁️ **Robot Nube 24/7 Activo (PC Apagada)**\n\n"
                    f"📦 **Videos permanentes procesados:** `{total}`\n"
                    "📺 **Lista IPTV:** `https://raw.githubusercontent.com/flashanaaya18/iptv-pelis/main/peliculas.m3u`\n"
                    "♾️ **Estado:** Todo corre 100% gratis en GitHub Cloud + Archive.org.",
                )
            elif texto.lower().startswith("/borrar") and rep:
                a_borrar.add(int(rep["message_id"]))
                tg_send_reply(TARGET_CHAT_ID, mid, f"🗑️ Eliminando video ID `{rep['message_id']}` de `peliculas.m3u`...")
            elif texto.lower().startswith(("/subir", "/publicar")) and rep:
                titulo_custom = re.sub(r"^/(?:subir|publicar)\s*", "", texto, flags=re.IGNORECASE).strip()
                re_subir[int(rep["message_id"])] = titulo_custom
    except Exception as exc:
        print(f"[WARN] getUpdates check: {exc}")

    return re_subir, a_borrar, max_msg_id


async def ejecutar_robot() -> None:
    estado = cargar_estado()
    items: dict = estado.setdefault("items", {})
    hubo_cambios = False

    re_subir, a_borrar, max_hint_id = revisar_comandos_getupdates(estado)

    for del_id in a_borrar:
        prev = items.pop(str(del_id), None)
        prev_url = prev.get("stream_url", "") if isinstance(prev, dict) else ""
        if eliminar_de_m3u_local(prev_url, del_id):
            hubo_cambios = True

    last_id = int(estado.get("last_scanned_msg_id", 0))
    scan_end = max(last_id + 80, max_hint_id + 10)
    ids_a_consultar = sorted(set(range(last_id + 1, scan_end + 1)) | set(re_subir.keys()))

    os.makedirs(TMP_DIR, exist_ok=True)
    clients: list[TelegramClient] = []
    for idx, tok in enumerate(MTPROTO_TOKENS, 1):
        sp = os.path.join(TMP_DIR, f"cloud_mtproto_bot_{idx}")
        c = TelegramClient(sp, TG_API_ID, TG_API_HASH, request_retries=5, connection_retries=5)
        try:
            await c.start(bot_token=tok)
            clients.append(c)
        except Exception as exc:
            print(f"[WARN] No pudo conectar worker bot #{idx}: {exc}")

    if not clients:
        raise RuntimeError("Ningun bot MTProto disponible")

    client = clients[0]
    dl_turn = 0

    try:
        mensajes = await client.get_messages(TARGET_CHAT_ID, ids=ids_a_consultar)
        max_real_id = last_id

        for msg in mensajes:
            if not msg:
                continue
            max_real_id = max(max_real_id, msg.id)

            if not es_mensaje_video(msg):
                continue

            ya_procesado = str(msg.id) in items and msg.id not in re_subir
            if ya_procesado:
                continue

            fname_orig = extraer_nombre_archivo(msg)
            ext = ".mkv" if fname_orig.lower().endswith(".mkv") else ".mp4"
            caption = (msg.message or "").strip()
            titulo_forzado = re_subir.get(msg.id, "")
            texto_base = titulo_forzado or caption or fname_orig or f"Pelicula {msg.id}"
            peso_mb = round((getattr(msg.file, "size", 0) or 0) / (1024 * 1024), 1)

            print(f"[VIDEO] Procesando msg_id={msg.id} ({peso_mb} MB): {texto_base}")
            aviso_id = tg_send_reply(
                TARGET_CHAT_ID,
                msg.id,
                f"☁️ **Procesando en la Nube 24/7** (`{peso_mb} MB`)\n"
                f"📥 Pasando **{texto_base}** de Telegram a Archive.org sin usar tu PC...",
            )

            local_video = os.path.join(TMP_DIR, f"tg_{msg.id}{ext}")
            try:
                worker = clients[dl_turn % len(clients)]
                dl_turn += 1
                msg_worker = msg if worker is client else await worker.get_messages(TARGET_CHAT_ID, ids=msg.id)
                if not msg_worker:
                    msg_worker = msg
                    worker = client
                await worker.download_media(msg_worker, file=local_video)
                info = analizar_texto_media(texto_base)

                if info["tipo"] == "serie":
                    temp = info["temporada"]
                    cap = info["capitulo"]
                    oficial, poster, ep_name = tmdb_buscar_serie_y_ep(info["titulo"], temp, cap)
                    oficial_s = limpiar_ascii_seguro(oficial)
                    ep_s = limpiar_ascii_seguro(ep_name)
                    codigo = f"S{temp:02d}E{cap:02d}"
                    etiqueta = f"{oficial_s} - {codigo} - {ep_s}"
                    base_dl = subir_a_archive_s3(local_video, f"{oficial_s} {codigo}", msg.id)
                    stream_url = f"{base_dl}?vod=/series/video.mp4"
                    bloque = (
                        f'#EXTINF:-1 tvg-type="serie" tvg-name="{oficial_s} {codigo}" '
                        f'tvg-logo="{poster}" group-title="Series | {oficial_s}",{etiqueta}\n'
                        f"{stream_url}"
                    )
                    es_serie = True
                else:
                    oficial, anio, poster = tmdb_buscar_pelicula(info["titulo"], info["anio"])
                    oficial_s = limpiar_ascii_seguro(oficial)
                    grupo = f"Peliculas | {anio}" if anio else "Peliculas"
                    etiqueta = f"{oficial_s} ({anio})" if anio else oficial_s
                    base_dl = subir_a_archive_s3(local_video, etiqueta, msg.id)
                    stream_url = f"{base_dl}?vod=/movie/video.mp4"
                    bloque = (
                        f'#EXTINF:-1 tvg-type="movie" tvg-name="{oficial_s}" '
                        f'tvg-logo="{poster}" group-title="{grupo}",{etiqueta}\n'
                        f"{stream_url}"
                    )
                    es_serie = False

                prev_url = items.get(str(msg.id), {}).get("stream_url", "")
                actualizar_m3u_local(msg.id, bloque, es_serie, prev_url)
                items[str(msg.id)] = {
                    "etiqueta": etiqueta,
                    "stream_url": stream_url,
                    "fecha": int(time.time()),
                }
                hubo_cambios = True

                tg_edit_message(
                    TARGET_CHAT_ID,
                    aviso_id,
                    f"✅ **Publicado 24/7 (PC Apagada — Nunca Expira)**\n"
                    f"🎬 **{etiqueta}**\n"
                    f"📦 `{peso_mb} MB` | 🆔 `{msg.id}`\n"
                    f"🔗 Permanente: `{stream_url}`",
                )
            except Exception as exc:
                print(f"[ERROR] Fallo procesando msg_id={msg.id}: {exc}")
                tg_edit_message(TARGET_CHAT_ID, aviso_id, f"❌ Error en la nube con ID `{msg.id}`: `{exc}`")
            finally:
                if os.path.exists(local_video):
                    try:
                        os.remove(local_video)
                    except OSError:
                        pass

        if max_real_id > last_id:
            estado["last_scanned_msg_id"] = max_real_id
            hubo_cambios = True
    finally:
        for c in clients:
            await c.disconnect()

    if hubo_cambios or int(estado.get("last_update_id", 0)) > 0:
        guardar_estado(estado)


if __name__ == "__main__":
    asyncio.run(ejecutar_robot())
