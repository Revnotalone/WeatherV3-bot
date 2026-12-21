# 🌦️ WeatherBot v2 — Cuaca, Udara, Gempa, Laut & Banjir (Indonesia)

Bot Telegram **full-fiturnya** untuk cuaca Indonesia dengan **10 model prakiraan
dibandingkan silang** (9 model Open-Meteo + MET Norway), **data resmi BMKG per
desa**, kualitas udara, gempa (BMKG + USGS), gelombang laut, debit sungai,
radar hujan, grafik, ekspor, inline mode, dan notifikasi push otomatis.

Tanpa database server (cukup file JSON), **tanpa API key**, **tanpa `.env`** —
semua konfigurasi ada di `config.py`.

---

## ✨ Fitur

### Cuaca
- 🌤️ Cek cuaca kota mana pun: ketik nama kota langsung, `/cuaca Bandung`,
  atau kirim 📍 lokasi (GPS).
- 🧪 **Konsensus 10 model** (ECMWF IFS, NOAA GFS, DWD ICON, JMA GSM,
  Météo-France ARPEGE, UK Met Office, Env. Canada GEM, MET Norway ×2,
  KNMI Harmonie): median suhu, spread antar-model, % model sepakat,
  peluang hujan, rincian per model.
- 🇮🇩 **Prakiraan resmi BMKG** per desa (`adm4`), otomatis dicari lewat
  rantai `wilayah.id` + fallback reverse-geocode. Bila koordinat tidak
  ada adm4, kode desa dicari dari nama + provinsi.
- ⚡ **Nowcast 15-menit** (Open-Meteo `minutely_15`) untuk 6 jam ke depan:
  kapan hujan mulai, intensitas, probabilitas.
- 🌧️ **Probabilitas hujan ensemble** 51 anggota ECMWF, bukan tebakan.
- 📅 Ramalan per jam (48 jam) + harian (7 hari): suhu, kelembapan, angin,
  hembusan, UV, tutupan awan, jarak pandang, titik embun, sunrise/sunset,
  lama siang, fase bulan.
- 📊 Grafik PNG dark-mode: suhu & hujan per jam, harian, perbandingan model.
- 🗺️ Peta radar hujan (RainViewer + basemap CartoDB) dengan legenda.
- 📄 Ekspor laporan: TXT, JSON, CSV (BOM Excel).

### Udara, gempa, laut, banjir
- 🌫️ **Kualitas udara** lengkap: US AQI, European AQI, PM2.5, PM10, CO, NO₂,
  SO₂, O₃, UV, + saran kesehatan sesuai kategori + tren.
- 🌍 **Gempa**: terbaru BMKG (`autogempa`), M5+ terkini, dirasakan warga,
  cross-check USGS global dengan bbox Indonesia, jarak dari lokasi user,
  potensi tsunami.
- 🌊 **Laut**: tinggi gelombang, periode, arah, swell, suhu permukaan laut
  (SST). Lokasi daratan yang hanya punya SST tetap ditampilkan.
- 🌊 **Banjir**: debit sungai (Glofas) + tren %, peringatan kenaikan.

### Notifikasi (scheduler)
- ☀️ **Ramalan harian** terjadwal (jam pilihan user, zona waktu user) —
  toleransi jendela 3 jam, dedup per tanggal, dikelompokkan per lokasi
  supaya satu lokasi cukup sekali fetch.
- 🌍 **Alert gempa**: ambang magnitudo, radius, dedup per gempa, cooldown,
  baseline saat boot (gempa lama tidak dikirim).
- 🌧️ **Nowcast hujan**: peluang ≥ 40/60/80% di 6 jam ke depan.
- 🚨 **Alert cuaca ekstrem**: suhu ekstrem, UV tinggi, angin/hembusan kencang,
  hujan sangat lebat, badai petir, gelombang tinggi, debit sungai naik,
  AQI tinggi, gempa dalam radius.
- 🌫️ **Alert AQI**: ambang 100/150/200 + cooldown.
- Semua diatur lewat tombol (toggle + gear ⚙️), kota pilih dari favorit
  atau ketik nama.

### UI & interaksi
- 🎬 Animasi loading yang benar-benar mengedit pesan (spinner + progress
  bar + tahapan "geocoding → prakiraan → …").
- 🎛️ Inline keyboard lengkap di kartu cuaca: segarkan, grafik, 7 hari,
  6 jam, banding model, radar, peringatan, udara, laut, banjir, favorit.
- 🌐 Dua bahasa (ID/EN) lewat `texts.py` — paritas key dites otomatis.
- ⚙️ Pengaturan: bahasa, satuan suhu °C/°F, kecepatan angin km/h·m/s·knots,
  satuan hujan mm/inch, zona waktu, mode ringkas.
- ⭐ Favorit: simpan, hapus, pindah urutan, buka cepat.
- 🔍 Inline mode: `@namabot bandung` di chat mana pun.
- 🛡️ Throttle middleware, rate limit per host, cache disk dengan stale
  fallback, retry backoff, escape HTML di semua input dinamis.

---

## 🗂️ Struktur project

```
weatherbot/
├── bot.py                  # entry point — jalankan ini
├── config.py                # SEMUA konfigurasi (token, TTL, ambang, model, admin)
├── states.py                # FSM states
├── texts.py                 # semua string ID/EN (paritas dites)
├── keyboards.py             # semua inline keyboard
├── requirements.txt
├── pytest.ini
├── core/
│   ├── cache.py             # DiskCache JSON atomic, stale-aware
│   ├── http.py              # HttpClient: retry, backoff, token-bucket, stale fallback
│   ├── geo.py, units.py, wmo.py, safe.py, timefmt.py
│   ├── models.py            # dataclass murni (Location, Hour, WeatherReport, …)
│   ├── storage.py           # JSONStorage: dirty-flag + flusher, index, migrasi
│   ├── context.py           # AppContext (DI ke handler)
│   ├── middleware.py        # inject ctx/user + throttle
│   └── location_utils.py    # serialisasi lokasi user/favorit
├── providers/
│   ├── openmeteo.py         # forecast, konsensus multi-model, ensemble, nowcast,
│   │                        #   air, marine, flood, climate
│   ├── bmkg.py              # prakiraan adm4 + gempa (3 endpoint)
│   ├── metno.py             # MET Norway (model independen ke-10)
│   ├── usgs.py              # gempa global bbox Indonesia
│   ├── radar.py             # komposit radar RainViewer + basemap
│   └── geocoding.py         # resolve kota/koordinat → adm4
├── services/
│   ├── weather.py           # orkestrasi paralel + merge + override BMKG + alert
│   ├── alerts.py            # alert engine murni
│   ├── render.py            # semua renderer HTML
│   ├── charts.py            # grafik matplotlib
│   ├── animations.py        # LoadingAnimator (edit pesan!)
│   ├── exporter.py          # TXT/JSON/CSV
│   └── scheduler.py         # 5 job notifikasi push
├── handlers/                # start, weather, favorites, notifications,
│                            #   settings, quakes, aqi, inline, errors, common
├── tests/                   # 266 tes (unit murni, provider MockTransport,
│                            #   storage/cache, render/alerts, scheduler,
│                            #   teks, keyboard/callback, grafik)
├── data/                    # users.json + cache/ ( dibuat otomatis )
└── logs/                    # bot.log rotasi (5 MB × 5)
```

---

## 🚀 Cara menjalankan

```bash
# 1. Dependensi (Python 3.10+)
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 2. Isi konfigurasi di config.py (BUKAN .env):
#    - BOT_TOKEN → token dari @BotFather
#    - ADMIN_IDS → opsional, mis. {123456789}
#    - CONTACT_EMAIL → opsional tapi DISARANKAN email asli
#      (lihat "Catatan User-Agent" di bawah)

# 3. Jalankan
python3 bot.py
```

Tidak ada environment variable yang dibaca. Jika token belum diisi, bot
berhenti dengan pesan yang jelas.

### Catatan User-Agent (penting)
Nominatim (OpenStreetMap) dan MET Norway **memblokir HTTP 403** bila
User-Agent memuat email placeholder seperti `admin@example.com`. Karena itu:
- Biarkan `CONTACT_EMAIL = ""` (UA dikirim tanpa email — sudah sopan dan
  jalan), **atau** isi email aslimu. Placeholder `example.com` otomatis
  diabaikan oleh `config._contact_email()`.
- Token bot tidak pernah dipakai di URL/UA selain ke Telegram.

---

## ⚙️ Konfigurasi utama (`config.py`)

| Bagian | Isi |
|---|---|
| `BOT_TOKEN` | token dari @BotFather (placeholder `PASTE_TOKEN_DISINI`) |
| `CONTACT_EMAIL`, `BOT_NAME`, `APP_VERSION` | identitas + UA |
| `ADMIN_IDS` | set ID admin: membuka `/admin` (panel inline), `/stats`, `/clearstats`, `/broadcast` |
| `DEFAULT_LANG`, `DEFAULT_UNIT`, `DEFAULT_TIMEZONE` | default user baru |
| `HTTP_*`, `RATE_LIMITS` | timeout, retry, backoff, token bucket per host |
| `TTL_*`, `MAX_STALE_AGE` | umur cache per sumber + batas stale fallback |
| `CONSENSUS_MODELS`, `MODEL_LABELS` | 9 model Open-Meteo + label |
| `ENSEMBLE_MODEL`, `ENSEMBLE_MEMBERS` | ensemble 51 anggota |
| `*_JOB_INTERVAL`, `ALERT_COOLDOWN_*` | jadwal scheduler & cooldown |
| `DEFAULT_*` ambang | gempa, radius, AQI, suhu panas, UV, angin, hujan |

---

## 📡 Sumber data

| Sumber | Dipakai untuk | Catatan |
|---|---|---|
| Open-Meteo Forecast / Best Match | prakiraan utama, 48 jam + 7 hari | `timezone=auto` |
| Open-Meteo Multi-Model | 9 model konsensus | field ber-prefix model |
| Open-Meteo Ensemble | probabilitas hujan 51 anggota | `ecmwf_ifs025` |
| Open-Meteo `minutely_15` | nowcast 15-menitan | 6 jam |
| Open-Meteo Air Quality | AQI, polutan | |
| Open-Meteo Marine | gelombang, SST | daratan bisa SST-only |
| Open-Meteo Flood | debit sungai | |
| BMKG `publik/prakiraan-cuaca` | prakiraan resmi per desa | butuh `adm4` |
| BMKG `autogempa` / `gempaterkini` / `gempadirasakan` | gempa Indonesia | dict atau list |
| USGS `fdsnws` | gempa global (bbox ID) | M≥4.5, 7 hari |
| MET Norway `locationforecast/2.0/compact` | model independen ke-10 | UA wajib sopan |
| RainViewer + CartoDB | peta radar hujan | |
| Open-Meteo Geocoding + `wilayah.id` | nama kota → koordinat → `adm4` | cache 30 hari |

Semua sumber gratis tanpa API key. Kegagalan satu sumber tidak
menggagalkan laporan: dicatat di `sources_failed`, dan bila ada cache
sebelumnya laporan memakai data **stale** sambil memberi tanda
`stale_note` ke user.

---

## 🧪 Testing

```bash
python -m pytest -q            # 266 tes, ~11 detik
python -m pyflakes .           # bersih
python -m compileall -q .
```

Cakupan:
- **`test_core_units.py`** — geo, WMO, unit konversi, safe/esc, timefmt.
- **`test_providers.py`** — parsing semua provider via `httpx.MockTransport`
  (tanpa jaringan): BMKG adm4 & gempa, USGS, MET Norway, Open-Meteo
  (termasuk konsensus, marine, air), HttpCache/retry/stale, kebijakan UA,
  skoring geocoding.
- **`test_storage_cache.py`** — durability, reload, korup→backup, favorit,
  index notifikasi, reset, meta, cache atomic + stale.
- **`test_render_alerts.py`** — semua renderer ID/EN, escape HTML, batas
  4096, potensi gempa diterjemahkan, alert engine (petir jendela 12 jam +
  syarat hujan, gempa tanpa jarak hanya M≥6), ekspor TXT/JSON/CSV.
- **`test_scheduler.py`** — job harian (toleransi 3 jam, dedup tanggal,
  grouping fetch, blocked marking), gempa (baseline, dedup, cooldown,
  radius, magnitudo, gempa lama), nowcast, ekstrem, AQI, klasifikasi
  alert berat.
- **`test_texts.py`** — paritas key ID/EN, placeholder, tag HTML seimbang.
- **`test_charts_keyboards.py`** — grafik PNG, callback ≤64 byte, prefix
  dikenal, **setiap callback keyboard benar-benar cocok dengan filter
  handler yang terdaftar di router**.
- **`test_charts_keyboards.py::TestCallbackHandlers`** — skema `n:*`
  toggle/menu/picker nyambung ke handler.

---

## 🔧 Riwayat perbaikan penting (v1 → v2)

- **MET Norway dulu selalu gagal** karena `Hour(... pressure_hpa=...)` →
  `TypeError`; tekanan kini hanya di `Current`, dan UA tidak lagi memuat
  `example.com` (penyebab 403 dari MET Norway & Nominatim).
- **"Yogyakarta" dulu salah jadi desa di Lampung** (populasi 0): kandidat
  berpopulasi kini tidak bisa dikalahkan kandidat pop 0 yang namanya persis.
- **Labuan Bajo dulu tidak dapat adm4** BMKG (nama geocoder "Labuanbajo"):
  fallback berlapis — reverse BigDataCloud → county/locality → kabupaten →
  Nominatim zoom 10.
- `LoadingAnimator` kini benar-benar mengedit pesan; dari callback wajib
  `edit_message=` supaya tidak ada pesan loading menggantung.
- Skema callback notifikasi lama tidak konsisten → diseragamkan:
  `n:d|q|nc|ex|aq` (toggle), `n:<kode>:menu`, `n:d:h:<jam>`,
  `n:q:mag:<m>`, `n:q:rad:<km>`, `n:nc:pct:<p>`, `n:aq:thr:<a>`,
  `n:city:<kode>:<idx|man>`; semua nilai divalidasi whitelist.
- Notifikasi harian memakai jendela toleransi 3 jam + `last_sent_date`
  (bukan perbandingan `==` yang melewatkan tick).
- `storage.get_user()` selalu mengembalikan salinan — dulu user baru
  mengembalikan referensi langsung ke dict internal (mutasi tanpa dirty).
- `render_flood`/`render_marine`/`render_aqi`/`render_quakes` sepenuhnya
  lewat `t()`; potensi tsunami BMKG diterjemahkan di mode EN.
- `/stats`, `/clearstats`, `/broadcast`, `/admin` memakai kebijakan admin
  yang sama: `ADMIN_IDS` kosong → nonaktif dengan pesan jelas; terisi → hanya
  ID itu. Panel `/admin` menyediakan tombol Statistik / Bersihkan Cache /
  Broadcast / Muat Ulang, dan tombol 🛠️ Panel Admin hanya muncul di menu
  utama milik admin.
- **Anti-spam pesan**: klik tombol mengedit pesan yang sama (`answer_or_edit`,
  `cb_edit_photo`, `cb_edit_document`), bukan mengirim pesan baru. Grafik,
  radar, dan ekspor mengganti pesan sumber — termasuk saat sumbernya foto
  atau dokumen (pakai `edit_media`).
- **Pencarian kota**: tombol Cek Cuaca / `/cuaca` tanpa argumen membuka
  pencarian kota baru; kota terakhir jadi pintasan (`w:last`), bukan hasil
  otomatis. Cache laporan divalidasi terhadap lokasi terakhir user, jadi
  tombol kartu tidak pernah menampilkan kota lama.
- TEKS hardcoded di inline mode, pondok "24 jam", "Hari ini" dipindah ke `t()`.

---

## 📝 Lisensi

MIT — lihat `LICENSE`.
