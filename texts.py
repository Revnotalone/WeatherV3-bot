# -*- coding: utf-8 -*-
"""Semua string user-facing, ID + EN. Satu sumber, tanpa string liar di handler.

Aturan:
  - Key harus ada di KEDUA bahasa (dites otomatis di tests/test_texts.py).
  - Placeholder memakai str.format; kalau key/argumen kurang, t() tidak
    melempar error — mengembalikan template apa adanya supaya bot tidak crash.
  - HTML di-escape oleh pemanggil (core/safe.py) sebelum masuk ke sini.
"""
from __future__ import annotations

from typing import Any

TEXTS: dict[str, dict[str, str]] = {
    "id": {
        # ---------------------------------------------------------- umum --
        "app_title": "🌦️ <b>WeatherBot</b>",
        "app_subtitle": "Cuaca · Kualitas Udara · Gempa · Laut",
        "welcome": (
            "👋 <b>Halo, {name}!</b>\n\n"
            "Saya <b>WeatherBot</b> — asisten cuaca Indonesia dengan <b>{n_models} model "
            "prakiraan</b> yang dibandingkan silang, data resmi <b>BMKG</b>, kualitas "
            "udara, gempa, laut, banjir, dan radar hujan.\n\n"
            "Semua data gratis, tanpa API key. Ketik nama kota langsung, atau pilih menu."
        ),
        "main_menu": "🏠 <b>Menu Utama</b>\nMau cek apa hari ini?",
        "btn_weather": "🌤️ Cek Cuaca",
        "btn_favorites": "⭐ Favorit",
        "btn_notifications": "🔔 Notifikasi",
        "btn_settings": "⚙️ Pengaturan",
        "btn_help": "❓ Bantuan",
        "btn_about": "ℹ️ Tentang",
        "btn_back": "◀️ Kembali",
        "btn_home": "🏠 Menu",
        "btn_refresh": "🔄 Segarkan",
        "btn_share": "📤 Bagikan",
        "btn_close": "✖️ Tutup",
        "btn_more": "➕ Selengkapnya",
        "btn_less": "➖ Ringkas",
        "btn_chart": "📊 Grafik",
        "btn_chart_daily": "📈 Grafik 7 Hari",
        "btn_chart_model": "🧪 Grafik Model",
        "btn_forecast": "📅 7 Hari",
        "btn_compare": "🧪 Banding Model",
        "btn_map": "🗺️ Peta Radar",
        "btn_aqi": "🌫️ Udara",
        "btn_export": "📄 Ekspor",
        "btn_alert": "🚨 Peringatan",
        "btn_nowcast": "⏱️ 6 Jam",
        "btn_marine": "🌊 Laut",
        "btn_flood": "🌊 Banjir",
        "btn_quake": "🌍 Gempa",
        "btn_radius": "🧭 Radius",
        "btn_addfav": "⭐ Simpan",
        "btn_delfav": "🗑️ Hapus",
        "back": "Kembali",
        "cancel": "Dibatalkan.",
        "yes": "Ya",
        "no": "Tidak",
        "on": "✅ Aktif",
        "off": "⭕ Nonaktif",
        "unknown": "tidak diketahui",
        "na": "–",
        "loading": "{spinner} {label} {bar} {pct}%",
        "loading_done": "✅ Selesai",
        "loading_stage_geo": "Mencari lokasi",
        "loading_stage_forecast": "Mengambil prakiraan",
        "loading_stage_models": "Membandingkan model",
        "loading_stage_bmkg": "Data resmi BMKG",
        "loading_stage_air": "Kualitas udara",
        "loading_stage_quake": "Data gempa",
        "loading_stage_render": "Menyusun laporan",
        # ------------------------------------------------------ input kota --
        "ask_city": "🔍 Ketik nama kota yang ingin dicek:",
        "ask_city_examples": "Contoh: <code>Jakarta</code>, <code>Bandung</code>, <code>Denpasar</code>, atau kirim 📍 lokasi.",
        "search_prompt": (
            "🔍 <b>Mau cek cuaca kota apa?</b>\n"
            "Ketik nama kota langsung di chat, atau pilih dari tombol di bawah.\n"
            "<i>Bisa juga kirim 📍 lokasi lewat tombol lampiran.</i>"
        ),
        "btn_last_city": "🕘 {city}",
        "btn_search_city": "🔍 Ganti Kota",
        "btn_send_location": "📍 Pakai Lokasi Saya",
        "geo_hint": "📍 Kirim lokasi lewat tombol lampiran (📎) → Lokasi.",
        "city_empty": "❌ Nama kota tidak boleh kosong.",
        "city_too_long": "❌ Nama kota terlalu panjang (maksimal 80 karakter).",
        "city_invalid_chars": "❌ Nama kota mengandung karakter tidak valid.",
        "city_not_found": "❌ Kota <b>{city}</b> tidak ditemukan.\nCoba ejaan lain atau kirim 📍 lokasi.",
        "city_ambiguous": "🤔 Ada beberapa kemungkinan untuk <b>{city}</b>. Pilih salah satu:",
        "coords_invalid": "❌ Koordinat tidak valid (lat -90..90, lon -180..180).",
        "location_prompt": "📍 Kirim lokasi kamu untuk cuaca di posisi persis.",
        "location_btn": "📍 Kirim Lokasi Saya",
        "location_received": "📍 Lokasi diterima: <b>{name}</b>",
        "using_your_location": "Menggunakan lokasi terakhir: <b>{name}</b>",
        # ---------------------------------------------------------- kartu --
        "weather_title": "{icon} <b>{city}</b>",
        "weather_now": "Sekarang {time}",
        "temp_line": "🌡️ <b>{temp}</b> · terasa {feels}",
        "condition_line": "{icon} {desc}",
        "humidity_line": "💧 {humidity} · titik embun {dew}",
        "wind_line": "🍃 {speed} {dir} ({beaufort})",
        "gust_line": "💨 Hembusan {gust}",
        "pressure_line": "🧭 {pressure}",
        "cloud_line": "☁️ Tutupan awan {pct}",
        "uv_line": "☀️ UV {uv} ({uv_label})",
        "visibility_line": "👁️ Jarak pandang {vis}",
        "rain_now_line": "🌧️ Curah hujan {mm}",
        "sun_line": "🌅 {sunrise} · 🌇 {sunset} · siang {daylight}",
        "moon_line": "🌙 Fase bulan: {phase}",
        "consensus_line": "🧪 Konsensus {n} model: <b>{median}</b> ({spread} spread, {agree}% sepakat)",
        "consensus_rain": "🌧️ Peluang hujan {prob}% · keyakinan {conf}%",
        "consensus_rain_ens": "🌧️ Peluang hujan {prob}% ({members}/{total} anggota ensemble)",
        "bmkg_line": "🇮🇩 BMKG {village}: {temp} · {desc}",
        "aqi_line": "{icon} AQI {aqi} — <b>{label}</b>",
        "aqi_detail": "PM2.5 {pm25} · PM10 {pm10} · NO₂ {no2} · O₃ {o3}",
        "aqi_advice": "💡 {advice}",
        "quake_near": "🌍 Gempa terdekat: M{mag} · {dist} · {region}",
        "quake_recent": "🌍 Gempa terbaru: M{mag} · {region}",
        "marine_line": "🌊 Ombak {wave} · periode {period} · SST {sst}",
        "flood_line": "🌊 Debit sungai {discharge} ({trend})",
        "nowcast_line": "⏱️ Hujan terdekat: {when} ({prob}%)",
        "nowcast_none": "⏱️ Tidak ada hujan signifikan dalam 6 jam ke depan.",
        "stale_note": "\n\n⚠️ <i>Sebagian data dari cache — sumber sedang bermasalah.</i>",
        "source_note": "\n<i>Sumber: {sources}</i>",
        "failed_note": "\n<i>Gagal: {sources}</i>",
        "generated": "🕒 {time} {tz}",
        # -------------------------------------------------------- alert --
        "alert_banner": "🚨 <b>WASPADA</b>",
        "alert_none": "✅ Kondisi normal, tidak ada peringatan khusus.",
        "alert_heat": "🌡️ Suhu ekstrem {temp}",
        "alert_heat_detail": "Perbanyak minum, hindari aktivitas berat pukul 10–16.",
        "alert_cold": "🥶 Suhu sangat dingin {temp}",
        "alert_cold_detail": "Gunakan pakaian berlapis, jaga tubuh tetap hangat.",
        "alert_uv": "☀️ UV sangat tinggi ({uv})",
        "alert_uv_detail": "Pakai tabir surya SPF 30+, topi, dan kacamata.",
        "alert_wind": "🍃 Angin kencang {speed}",
        "alert_wind_detail": "Waspadai pohon tumbang dan baliho; hindari area terbuka.",
        "alert_gust": "💨 Hembusan ekstrem {gust}",
        "alert_rain": "🌧️ Hujan sangat lebat {mm}",
        "alert_rain_detail": "Risiko genangan/banjir lokal; hindari jalan rendah.",
        "alert_thunder": "⛈️ Badai petir",
        "alert_thunder_detail": "Hindari area terbuka, berteduh di bangunan kokoh.",
        "alert_aqi": "🌫️ Udara tidak sehat (AQI {aqi})",
        "alert_fog": "🌫️ Jarak pandang rendah ({vis})",
        "alert_fog_detail": "Berkendara pelan, nyalakan lampu kabut.",
        "alert_quake": "🌍 Gempa M{mag} dalam {dist}",
        "alert_quake_detail": "{region} · kedalaman {depth}",
        "alert_quake_tsunami": "🌊 Berpotensi tsunami — ikuti arahan BMKG!",
        "alert_flood": "🌊 Debit sungai naik {pct}%",
        "alert_flood_detail": "Pantau ketinggian air di sekitar; siapkan evakuasi.",
        "alert_marine": "🌊 Gelombang tinggi {wave}",
        "alert_marine_detail": "Nelayan & kapal kecil sebaiknya tidak melaut.",
        "alert_nowcast": "⏱️ Hujan mulai {when}",
        "alert_nowcast_detail": "Peluang {prob}% — siapkan payung/jas hujan.",
        # ------------------------------------------------------- prakiraan --
        "forecast_title": "📅 <b>Prakiraan 7 Hari — {city}</b>",
        "forecast_day": "{icon} <b>{day}</b> {date}\n   {tmin} … {tmax} · 💧{prob}% · ☀️UV {uv}\n   {desc}",
        "forecast_rain": "🌧️ {mm} mm",
        "hourly_title": "⏱️ <b>Per Jam — {city}</b>",
        "hourly_row": "{time} {icon} {temp} · {prob}% · {wind}",
        "nowcast_title": "⏱️ <b>6 Jam ke Depan — {city}</b>",
        "nowcast_row": "{time} {icon} {temp} · hujan {prob}%",
        "compare_title": "🧪 <b>Perbandingan Model — {city}</b>",
        "compare_row": "{model}: {temp} · {desc} · hujan {prob}%",
        "compare_summary": (
            "📊 <b>Ringkasan</b>\n"
            "Suhu: {tmin}–{tmax} (median {tmedian}, spread {spread})\n"
            "Model sepakat: {agree}%\n"
            "Peluang hujan (ensemble): {rainprob}%"
        ),
        "compare_agree_high": "Tinggi — prakiraan sangat dapat diandalkan.",
        "compare_agree_mid": "Sedang — ada perbedaan antar-model, pantau update.",
        "compare_agree_low": "Rendah — model tidak sepakat, prakiraan kurang pasti.",
        # ----------------------------------------------------------- grafik --
        "chart_temp_title": "Suhu & Peluang Hujan per Jam — {city}",
        "chart_temp_y": "Suhu ({unit})",
        "chart_rain_y": "Peluang hujan (%)",
        "chart_rain_label": "Peluang hujan",
        "chart_temp_label": "Suhu",
        "chart_range_7d": "7 hari",
        "chart_daily_title": "7 Hari — {city}",
        "chart_daily_range": "Rentang suhu",
        "chart_daily_max": "Maks",
        "chart_daily_min": "Min",
        "chart_daily_rain_label": "Hujan (mm)",
        "chart_daily_rain_y": "Curah hujan (mm)",
        "chart_model_title": "Sebaran Antar-Model — {city}",
        "chart_model_x": "Jam ke depan",
        "chart_no_data": "❌ Data grafik tidak tersedia untuk kota ini.",
        "chart_caption": "📊 {city} · {range} · dibuat {time}",
        # ------------------------------------------------------------- peta --
        "map_title": "🗺️ Radar hujan — {city}",
        "map_caption": "🛰️ Radar {time} · {city}\nWarna: hijau ringan → merah lebat.",
        "map_failed": "❌ Gagal membuat peta radar. Coba lagi nanti.",
        "map_legend": "🟢 ringan 🟡 sedang 🟠 lebat 🔴 sangat lebat",
        # ------------------------------------------------------------ gempa --
        "quake_title": "🌍 <b>Informasi Gempa</b>",
        "quake_latest": (
            "<b>Terbaru</b>\n"
            "M{mag} · kedalaman {depth}\n"
            "{region}\n"
            "🕒 {time}\n"
            "⚠️ {potential}"
        ),
        "quake_m5": "<b>Gempa M5+ Terkini</b>",
        "quake_felt": "<b>Dirasakan Warga</b>",
        "quake_row": "• M{mag} — {region} ({time})",
        "quake_row_near": "• M{mag} — {region} · {dist} ({time})",
        "quake_none": "Tidak ada data gempa signifikan.",
        "quake_empty": "🌍 Tidak ada gempa signifikan dalam periode ini.",
        "quake_filter_radius": "Radius {km} km dari lokasi",
        "quake_filter_all": "Seluruh Indonesia",
        "quake_usgs": "Sumber tambahan: USGS (M4.5+)",
        "quake_detail_btn": "🔗 Detail BMKG",
        "quake_map_btn": "🗺️ Peta",
        "quake_set_radius": "Pilih radius pemantauan gempa:",
        "quake_set_mag": "Pilih ambang magnitudo minimum:",
        "quake_radius_saved": "✅ Radius gempa: {km} km",
        "quake_mag_saved": "✅ Ambang gempa: M{mag}",
        # -------------------------------------------------------- notifikasi --
        "notif_title": "🔔 <b>Notifikasi</b>",
        "notif_desc": "Pilih jenis notifikasi yang ingin diterima:",
        "notif_daily": "Ramalan Harian",
        "notif_daily_desc": "Ringkasan pagi setiap hari",
        "notif_quake": "Alert Gempa",
        "notif_quake_desc": "Gempa di radius & magnitudo pilihan",
        "notif_nowcast": "Alert Hujan 6 Jam",
        "notif_nowcast_desc": "Peringatan sebelum hujan turun",
        "notif_extreme": "Alert Cuaca Ekstrem",
        "notif_extreme_desc": "Panas ekstrem, angin kencang, badai",
        "notif_aqi": "Alert Kualitas Udara",
        "notif_aqi_desc": "Saat AQI melewati ambang",
        "notif_daily_on": "✅ Ramalan harian aktif untuk <b>{city}</b> pukul <b>{hour:02d}:{minute:02d}</b> {tz}.",
        "notif_daily_off": "⭕ Ramalan harian dinonaktifkan.",
        "notif_quake_on": "✅ Alert gempa aktif: M≥{mag} dalam {km} km.",
        "notif_quake_off": "⭕ Alert gempa dinonaktifkan.",
        "notif_nowcast_on": "✅ Alert hujan aktif untuk <b>{city}</b> (ambang {pct}%).",
        "notif_nowcast_off": "⭕ Alert hujan dinonaktifkan.",
        "notif_extreme_on": "✅ Alert cuaca ekstrem aktif untuk <b>{city}</b>.",
        "notif_extreme_off": "⭕ Alert cuaca ekstrem dinonaktifkan.",
        "notif_aqi_on": "✅ Alert udara aktif untuk <b>{city}</b> (AQI ≥ {aqi}).",
        "notif_aqi_off": "⭕ Alert udara dinonaktifkan.",
        "notif_need_city": "⚠️ Cek cuaca satu kota dulu supaya saya tahu lokasinya.",
        "notif_need_fav": "⚠️ Belum ada kota favorit. Tambahkan dulu dari kartu cuaca.",
        "notif_pick_city": "Pilih kota untuk notifikasi ini:",
        "notif_pick_time": "Pilih jam pengiriman ({tz}):",
        "notif_pick_type_city": "✍️ Ketik nama kota lain",
        "notif_daily_preview": "Contoh isi: ringkasan suhu, hujan, UV, dan peringatan.",
        "notif_summary_title": "📋 <b>Ringkasan Notifikasi Kamu</b>",
        "notif_summary_row": "{icon} {name}: {status}",
        "notif_saved": "✅ Tersimpan.",
        # -------------------------------------------------------- push msg --
        "push_daily_title": "☀️ <b>Ramalan Hari Ini — {city}</b>",
        "push_quake_title": "🚨 <b>GEMPA BARU</b>",
        "quake_potential_none": "Tidak berpotensi tsunami",
        "quake_potential_tsunami": "Berpotensi tsunami",
        "push_nowcast_title": "🌧️ <b>Hujan Akan Datang — {city}</b>",
        "push_extreme_title": "🚨 <b>CUACA EKSTREM — {city}</b>",
        "push_aqi_title": "🌫️ <b>KUALITAS UDARA — {city}</b>",
        "push_footer": "\n\n<i>Kelola notifikasi: /notif</i>",
        # ---------------------------------------------------------- setelan --
        "settings_title": "⚙️ <b>Pengaturan</b>",
        "settings_lang": "🌐 Bahasa: <b>{value}</b>",
        "settings_unit": "🌡️ Satuan suhu: <b>{value}</b>",
        "settings_wind": "🍃 Satuan angin: <b>{value}</b>",
        "settings_rain": "🌧️ Satuan hujan: <b>{value}</b>",
        "settings_timezone": "🕒 Zona waktu: <b>{value}</b>",
        "settings_compact": "📱 Mode ringkas: <b>{value}</b>",
        "settings_saved": "✅ {label} → <b>{value}</b>",
        "settings_reset": "♻️ Reset semua pengaturan",
        "settings_reset_confirm": "⚠️ Yakin reset semua pengaturan ke default? Favorit & notifikasi juga dihapus.",
        "settings_reset_done": "✅ Pengaturan direset.",
        "settings_lang_changed": "✅ Bahasa diganti ke <b>{value}</b>.",
        "settings_unit_changed": "✅ Satuan suhu: <b>{value}</b>.",
        "settings_wind_changed": "✅ Satuan angin: <b>{value}</b>.",
        "settings_rain_changed": "✅ Satuan hujan: <b>{value}</b>.",
        "settings_tz_changed": "✅ Zona waktu: <b>{value}</b>.",
        "settings_compact_changed": "✅ Mode ringkas: <b>{value}</b>.",
        "pick_lang": "Pilih bahasa:",
        "pick_unit": "Pilih satuan suhu:",
        "pick_wind": "Pilih satuan angin:",
        "pick_rain": "Pilih satuan hujan:",
        "pick_timezone": "Pilih zona waktu:",
        # ---------------------------------------------------------- favorit --
        "fav_title": "⭐ <b>Kota Favorit</b>",
        "fav_empty": "⭐ Belum ada kota favorit.\nCek cuaca lalu tekan <b>Simpan</b>.",
        "fav_added": "✅ <b>{city}</b> disimpan ke favorit.",
        "fav_removed": "🗑️ <b>{city}</b> dihapus dari favorit.",
        "fav_exists": "ℹ️ <b>{city}</b> sudah ada di favorit.",
        "fav_limit": "⚠️ Maksimal 20 kota favorit.",
        "fav_tap": "Ketuk kota untuk cek cepat:",
        # ------------------------------------------------------------ ekspor --
        "export_title": "📄 <b>Ekspor Laporan</b>",
        "export_desc": "Pilih format:",
        "export_txt": "📃 Teks (.txt)",
        "export_json": "🧾 JSON (.json)",
        "export_csv": "📊 CSV per jam (.csv)",
        "export_preparing": "📄 Menyiapkan {fmt}...",
        "fmt_chart": "grafik",
        "fmt_radar": "peta radar",
        "export_ready": "📄 Laporan {city} ({fmt})",
        # ------------------------------------------------------------ bantuan --
        "help_text": (
            "❓ <b>Cara Pakai WeatherBot</b>\n\n"
            "<b>Perintah</b>\n"
            "/start — menu utama\n"
            "/cuaca [kota] — cek cuaca\n"
            "/gempa — info gempa\n"
            "/aqi [kota] — kualitas udara\n"
            "/prakiraan [kota] — 7 hari\n"
            "/banding [kota] — banding model\n"
            "/radar [kota] — peta radar\n"
            "/favorit — kota favorit\n"
            "/notif — atur notifikasi\n"
            "/setelan — pengaturan\n"
            "/bantuan — bantuan ini\n\n"
            "<b>Tips</b>\n"
            "• Ketik nama kota langsung tanpa perintah juga bisa\n"
            "• Kirim 📍 lokasi untuk cuaca di posisi persis\n"
            "• Inline: <code>@{bot_username} bandung</code> di chat mana pun\n"
            "• Tekan tombol di kartu cuaca untuk grafik, model, radar, ekspor\n\n"
            "<b>Sumber data</b>: Open-Meteo ({n_models} model), BMKG, MET Norway, "
            "USGS, OpenStreetMap, RainViewer. Semua gratis."
        ),
        "about_text": (
            "ℹ️ <b>Tentang WeatherBot</b> v{version}\n\n"
            "<b>Kenapa akurat?</b>\n"
            "• {n_models} model prakiraan dibandingkan silang, bukan satu sumber\n"
            "• Ensemble 51 anggota untuk probabilitas hujan\n"
            "• Data resmi BMKG per desa (adm4) bila tersedia\n"
            "• Cross-check gempa: BMKG + USGS\n"
            "• Cache cerdas + fallback saat sumber down\n\n"
            "<b>Privasi</b>: lokasi hanya dipakai untuk query cuaca, tidak dijual.\n"
            "Data user disimpan lokal di file JSON milikmu."
        ),
        "stats_text": (
            "📈 <b>Statistik</b>\n"
            "Pengguna: {users}\n"
            "Favorit tersimpan: {favorites}\n"
            "Permintaan diproses: {requests}\n"
            "Request HTTP: {http}\n"
            "Cache: {cache_files} file ({cache_size})\n"
            "Cache hit: {hits} · stale: {stale} · miss: {misses}\n"
            "Uptime: {uptime}"
        ),
        # ------------------------------------------------------------- error --
        "err_generic": "❌ Terjadi kesalahan. Sudah dicatat di log — coba lagi sebentar.",
        "err_provider": "❌ Sumber data <b>{source}</b> sedang bermasalah. Coba lagi nanti.",
        "err_all_providers": "❌ Semua sumber data gagal dihubungi. Periksa koneksi server.",
        "err_timeout": "⏱️ Permintaan terlalu lama. Coba lagi.",
        "err_rate_limit": "⏳ Terlalu banyak permintaan. Tunggu beberapa detik.",
        "err_bad_callback": "⚠️ Tombol sudah kedaluwarsa. Kirim /start untuk mulai lagi.",
        "err_unsupported": "❌ Fitur ini tidak tersedia untuk lokasi tersebut.",
        "err_no_location": "❌ Belum ada lokasi. Cek cuaca satu kota dulu.",
        "err_admin_only": "🔒 Perintah ini hanya untuk admin.",
        "err_admin_not_configured": "🔒 Perintah admin belum aktif. Isi <code>ADMIN_IDS</code> di <code>config.py</code> dulu.",
        "err_export_failed": "❌ Gagal membuat file ekspor.",
        # -------------------------------------------------------------- admin --
        "admin_title": "🛠️ <b>Panel Admin</b>",
        "admin_broadcast_prompt": "📢 Kirim pesan yang akan di-broadcast ke semua user:",
        "admin_broadcast_confirm": "📢 Broadcast ke {n} user?",
        "admin_broadcast_started": "📢 Broadcast dimulai ke {n} user.",
        "admin_broadcast_done": "✅ Broadcast selesai: {ok} terkirim, {fail} gagal.",
        "admin_cache_cleared": "🧹 Cache dibersihkan: {n} file dihapus.",
        "admin_reload_done": "♻️ Konfigurasi dimuat ulang.",
        "admin_no_users": "Tidak ada user.",
        "btn_admin_stats": "📈 Statistik",
        "btn_admin_cache": "🧹 Bersihkan Cache",
        "btn_admin_broadcast": "📢 Broadcast",
        "btn_admin_reload": "♻️ Muat Ulang",
        "btn_admin_panel": "🛠️ Panel Admin",
        "btn_admin_send": "✅ Kirim Sekarang",
        "btn_admin_cancel": "✖️ Batal",
        "admin_panel_hint": (
            "Pilih tindakan. Semua tombol di sini hanya bekerja untuk admin "
            "yang terdaftar di <code>ADMIN_IDS</code>."
        ),
        "admin_broadcast_preview": (
            "📢 <b>Pratinjau broadcast</b>\n"
            "Penerima: {n} user\n\n"
            "<blockquote>{text}</blockquote>\n"
            "Kirim sekarang?"
        ),
        "admin_broadcast_empty": "⚠️ Pesan kosong — broadcast dibatalkan.",
        "admin_broadcast_cancelled": "✖️ Broadcast dibatalkan.",
        "admin_broadcast_no_users": "⚠️ Belum ada user yang bisa dikirimi.",
        "admin_broadcast_running": "📢 Mengirim ke {n} user…",
        "admin_broadcast_result": "✅ Selesai: {ok} terkirim, {fail} gagal.",
        "admin_reload_unsupported": "ℹ️ Tidak ada yang bisa dimuat ulang saat bot berjalan.",
        # ------------------------------------------------ tambahan v2.0.1 --
        "quake_within": "🔴 <b>{n} gempa dalam radius</b>",
        "quake_none_within": "✅ Tidak ada gempa signifikan dalam radius.",
        "quake_distance": "📍 {city}: {dist} km",
        "quake_felt_note": "🙋 {felt}",
        "aqi_title": "🌫️ <b>Kualitas Udara — {city}</b>",
        "aqi_trend": "📈 <b>Tren 12 jam</b>",
        "aqi_eaqi": "{icon} EAQI {aqi} — {label}",
        "marine_title": "🌊 <b>Gelombang Laut — {city}</b>",
        "marine_swell": "〰️ Swell {wave}",
        "marine_dir": "🧭 Arah gelombang {dir}",
        "marine_sst": "🌡️ Suhu permukaan laut {sst}",
        "marine_inland": (
            "ℹ️ Lokasi ini jauh dari laut — angka di atas adalah perkiraan "
            "perairan terdekat, bukan kondisi di kota."
        ),
        "flood_title": "🌊 <b>Debit Sungai — {city}</b>",
        "flood_unit": "{date} {bar} {value} m³/s",
        "inline_hint_title": "🌦️ Ketik nama kota",
        "inline_hint_desc": "Jakarta · Bandung · Denpasar · Tokyo",
        "inline_not_found": "❌ Kota tidak ditemukan",
        "chart_range_hours": "24 jam",
        "day_today": "Hari ini",
        "nowcast_push_body": (
            "Mulai sekitar <b>{time}</b> dengan peluang <b>{prob}%</b> — siapkan payung."
        ),
        "extreme_push_title": "🚨 <b>Cuaca Ekstrem — {city}</b>",
        "extreme_push_footer": "\n\n<i>Kelola: /notif</i>",
    },
    "en": {
        "app_title": "🌦️ <b>WeatherBot</b>",
        "app_subtitle": "Weather · Air Quality · Earthquakes · Marine",
        "welcome": (
            "👋 <b>Hi, {name}!</b>\n\n"
            "I'm <b>WeatherBot</b> — an Indonesia-focused weather assistant that "
            "cross-checks <b>{n_models} forecast models</b>, official <b>BMKG</b> data, "
            "air quality, earthquakes, marine, flood, and rain radar.\n\n"
            "All data is free, no API keys. Type a city name, or pick a menu."
        ),
        "main_menu": "🏠 <b>Main Menu</b>\nWhat would you like to check?",
        "btn_weather": "🌤️ Weather",
        "btn_favorites": "⭐ Favorites",
        "btn_notifications": "🔔 Alerts",
        "btn_settings": "⚙️ Settings",
        "btn_help": "❓ Help",
        "btn_about": "ℹ️ About",
        "btn_back": "◀️ Back",
        "btn_home": "🏠 Menu",
        "btn_refresh": "🔄 Refresh",
        "btn_share": "📤 Share",
        "btn_close": "✖️ Close",
        "btn_more": "➕ More",
        "btn_less": "➖ Less",
        "btn_chart": "📊 Charts",
        "btn_chart_daily": "📈 7-Day Chart",
        "btn_chart_model": "🧪 Model Chart",
        "btn_forecast": "📅 7 Days",
        "btn_compare": "🧪 Compare Models",
        "btn_map": "🗺️ Radar Map",
        "btn_aqi": "🌫️ Air",
        "btn_export": "📄 Export",
        "btn_alert": "🚨 Alerts",
        "btn_nowcast": "⏱️ 6 Hours",
        "btn_marine": "🌊 Marine",
        "btn_flood": "🌊 Flood",
        "btn_quake": "🌍 Quakes",
        "btn_radius": "🧭 Radius",
        "btn_addfav": "⭐ Save",
        "btn_delfav": "🗑️ Remove",
        "back": "Back",
        "cancel": "Cancelled.",
        "yes": "Yes",
        "no": "No",
        "on": "✅ On",
        "off": "⭕ Off",
        "unknown": "unknown",
        "na": "–",
        "loading": "{spinner} {label} {bar} {pct}%",
        "loading_done": "✅ Done",
        "loading_stage_geo": "Locating",
        "loading_stage_forecast": "Fetching forecast",
        "loading_stage_models": "Comparing models",
        "loading_stage_bmkg": "Official BMKG data",
        "loading_stage_air": "Air quality",
        "loading_stage_quake": "Earthquake data",
        "loading_stage_render": "Building report",
        "ask_city": "🔍 Type the city name to check:",
        "ask_city_examples": "e.g. <code>Jakarta</code>, <code>Bandung</code>, <code>Denpasar</code>, or send 📍 location.",
        "search_prompt": (
            "🔍 <b>Which city's weather?</b>\n"
            "Type a city name right here, or pick one below.\n"
            "<i>You can also send 📍 location via the attachment button.</i>"
        ),
        "btn_last_city": "🕘 {city}",
        "btn_search_city": "🔍 Change City",
        "btn_send_location": "📍 Use My Location",
        "geo_hint": "📍 Send your location via the attachment button (📎) → Location.",
        "city_empty": "❌ City name cannot be empty.",
        "city_too_long": "❌ City name too long (max 80 characters).",
        "city_invalid_chars": "❌ City name contains invalid characters.",
        "city_not_found": "❌ City <b>{city}</b> not found.\nTry another spelling or send 📍 location.",
        "city_ambiguous": "🤔 Several matches for <b>{city}</b>. Pick one:",
        "coords_invalid": "❌ Invalid coordinates (lat -90..90, lon -180..180).",
        "location_prompt": "📍 Send your location for weather at your exact position.",
        "location_btn": "📍 Send My Location",
        "location_received": "📍 Location received: <b>{name}</b>",
        "using_your_location": "Using last location: <b>{name}</b>",
        "weather_title": "{icon} <b>{city}</b>",
        "weather_now": "Now {time}",
        "temp_line": "🌡️ <b>{temp}</b> · feels {feels}",
        "condition_line": "{icon} {desc}",
        "humidity_line": "💧 {humidity} · dew point {dew}",
        "wind_line": "🍃 {speed} {dir} ({beaufort})",
        "gust_line": "💨 Gusts {gust}",
        "pressure_line": "🧭 {pressure}",
        "cloud_line": "☁️ Cloud cover {pct}",
        "uv_line": "☀️ UV {uv} ({uv_label})",
        "visibility_line": "👁️ Visibility {vis}",
        "rain_now_line": "🌧️ Precipitation {mm}",
        "sun_line": "🌅 {sunrise} · 🌇 {sunset} · daylight {daylight}",
        "moon_line": "🌙 Moon phase: {phase}",
        "consensus_line": "🧪 {n}-model consensus: <b>{median}</b> ({spread} spread, {agree}% agree)",
        "consensus_rain": "🌧️ Rain chance {prob}% · confidence {conf}%",
        "consensus_rain_ens": "🌧️ Rain chance {prob}% ({members}/{total} ensemble members)",
        "bmkg_line": "🇮🇩 BMKG {village}: {temp} · {desc}",
        "aqi_line": "{icon} AQI {aqi} — <b>{label}</b>",
        "aqi_detail": "PM2.5 {pm25} · PM10 {pm10} · NO₂ {no2} · O₃ {o3}",
        "aqi_advice": "💡 {advice}",
        "quake_near": "🌍 Nearest quake: M{mag} · {dist} · {region}",
        "quake_recent": "🌍 Latest quake: M{mag} · {region}",
        "marine_line": "🌊 Waves {wave} · period {period} · SST {sst}",
        "flood_line": "🌊 River discharge {discharge} ({trend})",
        "nowcast_line": "⏱️ Nearest rain: {when} ({prob}%)",
        "nowcast_none": "⏱️ No significant rain in the next 6 hours.",
        "stale_note": "\n\n⚠️ <i>Some data is cached — sources are having issues.</i>",
        "source_note": "\n<i>Sources: {sources}</i>",
        "failed_note": "\n<i>Failed: {sources}</i>",
        "generated": "🕒 {time} {tz}",
        "alert_banner": "🚨 <b>ALERT</b>",
        "alert_none": "✅ Normal conditions, no special alerts.",
        "alert_heat": "🌡️ Extreme heat {temp}",
        "alert_heat_detail": "Drink water, avoid strenuous activity 10am–4pm.",
        "alert_cold": "🥶 Very cold {temp}",
        "alert_cold_detail": "Wear layers and keep warm.",
        "alert_uv": "☀️ Very high UV ({uv})",
        "alert_uv_detail": "Use SPF 30+ sunscreen, hat, and sunglasses.",
        "alert_wind": "🍃 Strong wind {speed}",
        "alert_wind_detail": "Watch for falling trees and billboards; avoid open areas.",
        "alert_gust": "💨 Extreme gusts {gust}",
        "alert_rain": "🌧️ Very heavy rain {mm}",
        "alert_rain_detail": "Local flooding risk; avoid low-lying roads.",
        "alert_thunder": "⛈️ Thunderstorm",
        "alert_thunder_detail": "Avoid open areas; shelter in a sturdy building.",
        "alert_aqi": "🌫️ Unhealthy air (AQI {aqi})",
        "alert_fog": "🌫️ Low visibility ({vis})",
        "alert_fog_detail": "Drive slowly and use fog lights.",
        "alert_quake": "🌍 M{mag} quake within {dist}",
        "alert_quake_detail": "{region} · depth {depth}",
        "alert_quake_tsunami": "🌊 Tsunami potential — follow BMKG guidance!",
        "alert_flood": "🌊 River discharge up {pct}%",
        "alert_flood_detail": "Monitor local water levels; prepare to evacuate.",
        "alert_marine": "🌊 High waves {wave}",
        "alert_marine_detail": "Small boats and fishers should stay ashore.",
        "alert_nowcast": "⏱️ Rain starting {when}",
        "alert_nowcast_detail": "{prob}% chance — bring an umbrella/raincoat.",
        "forecast_title": "📅 <b>7-Day Forecast — {city}</b>",
        "forecast_day": "{icon} <b>{day}</b> {date}\n   {tmin} … {tmax} · 💧{prob}% · ☀️UV {uv}\n   {desc}",
        "forecast_rain": "🌧️ {mm} mm",
        "hourly_title": "⏱️ <b>Hourly — {city}</b>",
        "hourly_row": "{time} {icon} {temp} · {prob}% · {wind}",
        "nowcast_title": "⏱️ <b>Next 6 Hours — {city}</b>",
        "nowcast_row": "{time} {icon} {temp} · rain {prob}%",
        "compare_title": "🧪 <b>Model Comparison — {city}</b>",
        "compare_row": "{model}: {temp} · {desc} · rain {prob}%",
        "compare_summary": (
            "📊 <b>Summary</b>\n"
            "Temp: {tmin}–{tmax} (median {tmedian}, spread {spread})\n"
            "Model agreement: {agree}%\n"
            "Rain chance (ensemble): {rainprob}%"
        ),
        "compare_agree_high": "High — the forecast is very reliable.",
        "compare_agree_mid": "Medium — models differ, watch for updates.",
        "compare_agree_low": "Low — models disagree, forecast is uncertain.",
        "chart_temp_title": "Hourly Temperature & Rain Chance — {city}",
        "chart_temp_y": "Temperature ({unit})",
        "chart_rain_y": "Rain chance (%)",
        "chart_rain_label": "Rain chance",
        "chart_temp_label": "Temperature",
        "chart_range_7d": "7 days",
        "chart_daily_title": "7 Days — {city}",
        "chart_daily_range": "Temperature range",
        "chart_daily_max": "Max",
        "chart_daily_min": "Min",
        "chart_daily_rain_label": "Rain (mm)",
        "chart_daily_rain_y": "Rainfall (mm)",
        "chart_model_title": "Model Spread — {city}",
        "chart_model_x": "Hours ahead",
        "chart_no_data": "❌ No chart data for this city.",
        "chart_caption": "📊 {city} · {range} · generated {time}",
        "map_title": "🗺️ Rain radar — {city}",
        "map_caption": "🛰️ Radar {time} · {city}\nColors: green light → red heavy.",
        "map_failed": "❌ Failed to build radar map. Try again later.",
        "map_legend": "🟢 light 🟡 moderate 🟠 heavy 🔴 very heavy",
        "quake_title": "🌍 <b>Earthquake Info</b>",
        "quake_latest": (
            "<b>Latest</b>\n"
            "M{mag} · depth {depth}\n"
            "{region}\n"
            "🕒 {time}\n"
            "⚠️ {potential}"
        ),
        "quake_m5": "<b>Recent M5+ Quakes</b>",
        "quake_felt": "<b>Felt by Residents</b>",
        "quake_row": "• M{mag} — {region} ({time})",
        "quake_row_near": "• M{mag} — {region} · {dist} ({time})",
        "quake_none": "No significant earthquake data.",
        "quake_empty": "🌍 No significant quakes in this period.",
        "quake_filter_radius": "Within {km} km of location",
        "quake_filter_all": "All of Indonesia",
        "quake_usgs": "Extra source: USGS (M4.5+)",
        "quake_detail_btn": "🔗 BMKG detail",
        "quake_map_btn": "🗺️ Map",
        "quake_set_radius": "Choose quake monitoring radius:",
        "quake_set_mag": "Choose minimum magnitude:",
        "quake_radius_saved": "✅ Quake radius: {km} km",
        "quake_mag_saved": "✅ Quake threshold: M{mag}",
        "notif_title": "🔔 <b>Alerts</b>",
        "notif_desc": "Choose which alerts you want:",
        "notif_daily": "Daily Forecast",
        "notif_daily_desc": "Morning summary every day",
        "notif_quake": "Earthquake Alert",
        "notif_quake_desc": "Quakes within radius & magnitude",
        "notif_nowcast": "6-Hour Rain Alert",
        "notif_nowcast_desc": "Warning before rain arrives",
        "notif_extreme": "Extreme Weather Alert",
        "notif_extreme_desc": "Extreme heat, strong wind, storms",
        "notif_aqi": "Air Quality Alert",
        "notif_aqi_desc": "When AQI crosses a threshold",
        "notif_daily_on": "✅ Daily forecast on for <b>{city}</b> at <b>{hour:02d}:{minute:02d}</b> {tz}.",
        "notif_daily_off": "⭕ Daily forecast disabled.",
        "notif_quake_on": "✅ Quake alert on: M≥{mag} within {km} km.",
        "notif_quake_off": "⭕ Quake alert disabled.",
        "notif_nowcast_on": "✅ Rain alert on for <b>{city}</b> (threshold {pct}%).",
        "notif_nowcast_off": "⭕ Rain alert disabled.",
        "notif_extreme_on": "✅ Extreme weather alert on for <b>{city}</b>.",
        "notif_extreme_off": "⭕ Extreme weather alert disabled.",
        "notif_aqi_on": "✅ Air alert on for <b>{city}</b> (AQI ≥ {aqi}).",
        "notif_aqi_off": "⭕ Air alert disabled.",
        "notif_need_city": "⚠️ Check a city first so I know the location.",
        "notif_need_fav": "⚠️ No favorites yet. Add one from a weather card.",
        "notif_pick_city": "Pick a city for this alert:",
        "notif_pick_time": "Pick delivery hour ({tz}):",
        "notif_pick_type_city": "✍️ Type another city",
        "notif_daily_preview": "Preview: temp, rain, UV summary and alerts.",
        "notif_summary_title": "📋 <b>Your Alert Summary</b>",
        "notif_summary_row": "{icon} {name}: {status}",
        "notif_saved": "✅ Saved.",
        "push_daily_title": "☀️ <b>Today's Forecast — {city}</b>",
        "push_quake_title": "🚨 <b>NEW EARTHQUAKE</b>",
        "quake_potential_none": "No tsunami potential",
        "quake_potential_tsunami": "Tsunami potential",
        "push_nowcast_title": "🌧️ <b>Rain Incoming — {city}</b>",
        "push_extreme_title": "🚨 <b>EXTREME WEATHER — {city}</b>",
        "push_aqi_title": "🌫️ <b>AIR QUALITY — {city}</b>",
        "push_footer": "\n\n<i>Manage alerts: /notif</i>",
        "settings_title": "⚙️ <b>Settings</b>",
        "settings_lang": "🌐 Language: <b>{value}</b>",
        "settings_unit": "🌡️ Temperature unit: <b>{value}</b>",
        "settings_wind": "🍃 Wind unit: <b>{value}</b>",
        "settings_rain": "🌧️ Rain unit: <b>{value}</b>",
        "settings_timezone": "🕒 Timezone: <b>{value}</b>",
        "settings_compact": "📱 Compact mode: <b>{value}</b>",
        "settings_saved": "✅ {label} → <b>{value}</b>",
        "settings_reset": "♻️ Reset all settings",
        "settings_reset_confirm": "⚠️ Reset all settings to default? Favorites and alerts are also cleared.",
        "settings_reset_done": "✅ Settings reset.",
        "settings_lang_changed": "✅ Language set to <b>{value}</b>.",
        "settings_unit_changed": "✅ Temperature unit: <b>{value}</b>.",
        "settings_wind_changed": "✅ Wind unit: <b>{value}</b>.",
        "settings_rain_changed": "✅ Rain unit: <b>{value}</b>.",
        "settings_tz_changed": "✅ Timezone: <b>{value}</b>.",
        "settings_compact_changed": "✅ Compact mode: <b>{value}</b>.",
        "pick_lang": "Choose language:",
        "pick_unit": "Choose temperature unit:",
        "pick_wind": "Choose wind unit:",
        "pick_rain": "Choose rain unit:",
        "pick_timezone": "Choose timezone:",
        "fav_title": "⭐ <b>Favorite Cities</b>",
        "fav_empty": "⭐ No favorites yet.\nCheck the weather then press <b>Save</b>.",
        "fav_added": "✅ <b>{city}</b> saved to favorites.",
        "fav_removed": "🗑️ <b>{city}</b> removed from favorites.",
        "fav_exists": "ℹ️ <b>{city}</b> is already in favorites.",
        "fav_limit": "⚠️ Maximum 20 favorite cities.",
        "fav_tap": "Tap a city for a quick check:",
        "export_title": "📄 <b>Export Report</b>",
        "export_desc": "Choose format:",
        "export_txt": "📃 Text (.txt)",
        "export_json": "🧾 JSON (.json)",
        "export_csv": "📊 Hourly CSV (.csv)",
        "export_preparing": "📄 Preparing {fmt}...",
        "fmt_chart": "chart",
        "fmt_radar": "radar map",
        "export_ready": "📄 {city} report ({fmt})",
        "help_text": (
            "❓ <b>How to use WeatherBot</b>\n\n"
            "<b>Commands</b>\n"
            "/start — main menu\n"
            "/cuaca [city] — check weather\n"
            "/gempa — earthquake info\n"
            "/aqi [city] — air quality\n"
            "/prakiraan [city] — 7 days\n"
            "/banding [city] — compare models\n"
            "/radar [city] — radar map\n"
            "/favorit — favorites\n"
            "/notif — alerts\n"
            "/setelan — settings\n"
            "/bantuan — this help\n\n"
            "<b>Tips</b>\n"
            "• You can just type a city name without a command\n"
            "• Send 📍 location for exact-position weather\n"
            "• Inline: <code>@{bot_username} bandung</code> in any chat\n"
            "• Use the buttons on a weather card for charts, models, radar, export\n\n"
            "<b>Data sources</b>: Open-Meteo ({n_models} models), BMKG, MET Norway, "
            "USGS, OpenStreetMap, RainViewer. All free."
        ),
        "about_text": (
            "ℹ️ <b>About WeatherBot</b> v{version}\n\n"
            "<b>Why is it accurate?</b>\n"
            "• {n_models} forecast models cross-checked, not a single source\n"
            "• 51-member ensemble for rain probability\n"
            "• Official BMKG data per village (adm4) when available\n"
            "• Earthquake cross-check: BMKG + USGS\n"
            "• Smart cache + fallback when sources are down\n\n"
            "<b>Privacy</b>: location is used only for weather queries, never sold.\n"
            "User data is stored locally in your own JSON file."
        ),
        "stats_text": (
            "📈 <b>Statistics</b>\n"
            "Users: {users}\n"
            "Favorites stored: {favorites}\n"
            "Requests served: {requests}\n"
            "HTTP requests: {http}\n"
            "Cache: {cache_files} files ({cache_size})\n"
            "Cache hit: {hits} · stale: {stale} · miss: {misses}\n"
            "Uptime: {uptime}"
        ),
        "err_generic": "❌ Something went wrong. It's logged — please try again shortly.",
        "err_provider": "❌ Data source <b>{source}</b> is having issues. Try again later.",
        "err_all_providers": "❌ All data sources are unreachable. Check the server connection.",
        "err_timeout": "⏱️ Request took too long. Try again.",
        "err_rate_limit": "⏳ Too many requests. Wait a few seconds.",
        "err_bad_callback": "⚠️ This button expired. Send /start to begin again.",
        "err_unsupported": "❌ This feature is not available for that location.",
        "err_no_location": "❌ No location yet. Check a city first.",
        "err_admin_only": "🔒 Admin only.",
        "err_admin_not_configured": "🔒 Admin commands are not active yet. Set <code>ADMIN_IDS</code> in <code>config.py</code> first.",
        "err_export_failed": "❌ Failed to create export file.",
        "admin_title": "🛠️ <b>Admin Panel</b>",
        "admin_broadcast_prompt": "📢 Send the message to broadcast to all users:",
        "admin_broadcast_confirm": "📢 Broadcast to {n} users?",
        "admin_broadcast_started": "📢 Broadcast started to {n} users.",
        "admin_broadcast_done": "✅ Broadcast done: {ok} sent, {fail} failed.",
        "admin_cache_cleared": "🧹 Cache cleared: {n} files removed.",
        "admin_reload_done": "♻️ Configuration reloaded.",
        "admin_no_users": "No users.",
        "btn_admin_stats": "📈 Statistics",
        "btn_admin_cache": "🧹 Clear Cache",
        "btn_admin_broadcast": "📢 Broadcast",
        "btn_admin_reload": "♻️ Reload",
        "btn_admin_panel": "🛠️ Admin Panel",
        "btn_admin_send": "✅ Send Now",
        "btn_admin_cancel": "✖️ Cancel",
        "admin_panel_hint": (
            "Pick an action. Every button here only works for admins listed "
            "in <code>ADMIN_IDS</code>."
        ),
        "admin_broadcast_preview": (
            "📢 <b>Broadcast preview</b>\n"
            "Recipients: {n} users\n\n"
            "<blockquote>{text}</blockquote>\n"
            "Send now?"
        ),
        "admin_broadcast_empty": "⚠️ Empty message — broadcast cancelled.",
        "admin_broadcast_cancelled": "✖️ Broadcast cancelled.",
        "admin_broadcast_no_users": "⚠️ No users to send to yet.",
        "admin_broadcast_running": "📢 Sending to {n} users…",
        "admin_broadcast_result": "✅ Done: {ok} sent, {fail} failed.",
        "admin_reload_unsupported": "ℹ️ Nothing to reload while the bot is running.",
        # ------------------------------------------------ added in v2.0.1 --
        "quake_within": "🔴 <b>{n} quakes within radius</b>",
        "quake_none_within": "✅ No significant quakes within radius.",
        "quake_distance": "📍 {city}: {dist} km",
        "quake_felt_note": "🙋 {felt}",
        "aqi_title": "🌫️ <b>Air Quality — {city}</b>",
        "aqi_trend": "📈 <b>12-hour trend</b>",
        "aqi_eaqi": "{icon} EAQI {aqi} — {label}",
        "marine_title": "🌊 <b>Marine Conditions — {city}</b>",
        "marine_swell": "〰️ Swell {wave}",
        "marine_dir": "🧭 Wave direction {dir}",
        "marine_sst": "🌡️ Sea surface temperature {sst}",
        "marine_inland": (
            "ℹ️ This place is far from the sea — the numbers above are the "
            "nearest coastal estimate, not conditions in the city."
        ),
        "flood_title": "🌊 <b>River Discharge — {city}</b>",
        "flood_unit": "{date} {bar} {value} m³/s",
        "inline_hint_title": "🌦️ Type a city name",
        "inline_hint_desc": "Jakarta · Bandung · Denpasar · Tokyo",
        "inline_not_found": "❌ City not found",
        "chart_range_hours": "24 hours",
        "day_today": "Today",
        "nowcast_push_body": (
            "Starting around <b>{time}</b> with a <b>{prob}%</b> chance — bring an umbrella."
        ),
        "extreme_push_title": "🚨 <b>Extreme Weather — {city}</b>",
        "extreme_push_footer": "\n\n<i>Manage alerts: /notif</i>",
    },
}

SUPPORTED_LANGS = tuple(TEXTS.keys())


def t(lang: str, key: str, **kwargs: Any) -> str:
    """Ambil string; fallback ke ID, lalu ke key itu sendiri. Tidak pernah raise."""
    lang_dict = TEXTS.get(lang) or TEXTS["id"]
    template = lang_dict.get(key)
    if template is None:
        template = TEXTS["id"].get(key)
    if template is None:
        return key
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return template


def has_key(lang: str, key: str) -> bool:
    return key in (TEXTS.get(lang) or {})


def key_parity() -> dict[str, list[str]]:
    """Untuk test: key yang hanya ada di satu bahasa."""
    id_keys = set(TEXTS["id"])
    en_keys = set(TEXTS["en"])
    return {"id_only": sorted(id_keys - en_keys), "en_only": sorted(en_keys - id_keys)}
