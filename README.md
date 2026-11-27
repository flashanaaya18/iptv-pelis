# 📺 Repositorio IPTV Películas y Series (TMDB Auto-Sync)

Listas M3U8 oficiales para **IPTV Smarters Pro**, **IPTV Pro**, **TiviMate** y **VLC**.

---

## 🔗 Enlaces Directos M3U8 para tus Apps de TV y Móvil

Solo copia y pega cualquiera de estos enlaces en **IPTV Smarters Pro** o **IPTV Pro**:

- 🎬 **Solo Películas (con carátulas TMDB y géneros):**
  ```text
  https://raw.githubusercontent.com/flashanaaya18/iptv-pelis/main/peliculas.m3u
  ```

- 📺 **Solo Series (agrupadas por temporada y episodios):**
  ```text
  https://raw.githubusercontent.com/flashanaaya18/iptv-pelis/main/series.m3u
  ```

- 🌟 **Lista Completa (Películas + Series):**
  ```text
  https://raw.githubusercontent.com/flashanaaya18/iptv-pelis/main/iptv_completo.m3u
  ```

---

## 🛠️ ¿Cómo agregar más películas y series?

1. Abre el archivo `contenido.json`.
2. Agrega el título y el enlace de video.
3. Ejecuta en tu terminal:
   ```bash
   python generador_iptv.py --push
   ```
4. El script buscará automáticamente en **TheMovieDB**:
   - Carátula oficial HD
   - Año de estreno
   - Género
   - Nombres de los episodios
5. Y lo subirá a GitHub automáticamente para que se actualice en tu TV y celular.
