# Changelog

## v2.0.1 — 2026-12-21

### Pengalaman pengguna: pencarian kota & anti-spam pesan
- **"Kok hasilnya sama terus?"** — Tombol **Cek Cuaca** (`m:wx`) dulu memakai
  kota terakhir dan menampilkan ulang kartunya. Sekarang tombol itu (dan
  `/cuaca` tanpa argumen) membuka **prompt pencarian kota baru** di pesan yang
  sama: kota terakhir jadi pintasan satu klik (`w:last`), plus favorit dan
  "Pakai Lokasi Saya" (`w:geo`). Tombol **🔍 Ganti Kota** juga ditambahkan di
  kartu cuaca.
- **Cache kartu divalidasi terhadap lokasi terakhir** — `get_report()`
  membandingkan laporan tersimpan dengan `last_city` + koordinat (±0.02°);
  kalau beda, cache dibuang dan laporan dibangun ulang. Dulu tombol
  "7 Hari"/"Grafik" bisa menampilkan kota sebelumnya.
- **Tidak lagi menyampah pesan** — semua tombol kini mengedit pesan yang sama:
  - jawaban error/fallback memakai `answer_or_edit` (dulu `cb_reply` mengirim
    pesan baru di tiap klik gagal);
  - grafik, radar, dan ekspor memakai `cb_edit_photo` / `cb_edit_document`:
    jika pesan sumber sudah foto/dokumen → `edit_media`; jika masih teks →
    pesan lama dihapus lalu media dikirim (chat tetap satu pesan);
  - animasi loading menghapus pesan media sebelum menggantinya;
  - pratinjau broadcast admin menggantikan pratinjau sebelumnya.
- **Perintah tidak lagi tertelan saat menunggu nama kota** — filter FSM
  `waiting_city`/`AdminStates` diberi `~F.text.startswith("/")`; dulu `/flood`,
  `/hujan`, `/laut`, `/forecast` tidak dijawab selama state aktif.

### Panel admin
- **`/admin`** (atau tombol **🛠️ Panel Admin** di menu utama yang hanya
  muncul untuk `ADMIN_IDS`) membuka panel inline: **📈 Statistik**,
  **🧹 Bersihkan Cache**, **📢 Broadcast**, **♻️ Muat Ulang**.
- Broadcast interaktif: ketik pesan → pratinjau jumlah penerima → **Kirim
  Sekarang** / **Batal**. `/broadcast` tanpa teks kini membuka mode ini.
  User yang memblokir bot ditandai `blocked` dan tidak dicoba lagi —
  **hanya** untuk kegagalan permanen (Forbidden / akun dihapus / chat tidak
  ditemukan). Rate limit 429 dihormati dengan menunggu `retry_after` lalu
  coba sekali lagi; timeout dan gangguan jaringan tidak pernah menandai user.
  (Dulu semua exception menandai `blocked`, jadi satu kali flood-wait bisa
  membuat broadcast berikutnya melewati hampir semua user.)
- Semua tombol admin digate dua kali (saat panel ditampilkan dan saat tombol
  diklik); non-admin mendapat alert, bukan data. `ADMIN_IDS` kosong → pesan
  `err_admin_not_configured`.
- Perintah `/stats`, `/clearstats`, `/broadcast` memakai helper yang sama
  dengan panel; hasil & pesan error identik.
- Statistik broadcast 20 pesan/detik dengan progres.

### Tes
- 34 tes regresi baru (`tests/test_ux_regressions.py`): tombol Cek Cuaca
  tidak menampilkan kota lama, pencarian kota baru menggantikan hasil lama,
  tombol kartu memakai kota terakhir, 12 tombol kartu tidak menambah
  `sendMessage`, grafik/dokumen mengganti pesan, tidak ada akumulasi pesan
  saat navigasi menu, dan seluruh jalur panel admin (gate non-admin, broadcast
  interaktif, batal, pratinjau tidak menumpuk).
- Fixture runtime dipindah ke `tests/conftest.py` agar bisa dipakai lintas
  modul tes.
- 12 tes unit broadcast (`tests/test_broadcast.py`): klasifikasi kegagalan
  permanen vs sementara, retry setelah flood-wait, user `blocked` dilewati.
- Total: **417 tes lulus**.

## v2.0.0 — 2026-12-20

Rombak total WeatherBot menjadi arsitektur modular (core / providers /
services / handlers) dengan multi-model consensus + sumber resmi BMKG.

### Akurasi & sumber data
- **Konsensus 10 model**: 9 model Open-Meteo (`ecmwf_ifs025`,
  `gfs_seamless`, `icon_seamless`, `jma_seamless`, `meteofrance_seamless`,
  `ukmo_seamless`, `gem_seamless`, `metno_seamless`, `knmi_seamless`) +
  **MET Norway** (`locationforecast/2.0/compact`).
- Ensemble 51 anggota ECMWF untuk probabilitas hujan (nilai upper-median
  pada jumlah model genap → cenderung waspada).
- `minutely_15` untuk nowcast 6 jam (kapan hujan mulai, intensitas, peluang).
- BMKG `prakiraan-cuaca` per desa (`adm4`), otomatis dicari lewat rantai
  `wilayah.id` + fallback reverse geocode (BigDataCloud → county/locality →
  Nominatim zoom 10).
- Gempa: BMKG `autogempa` / `gempaterkini` / `gempadirasakan` + USGS bbox
  Indonesia (M≥4.5, 7 hari), digabung dengan dedup dan jarak dari lokasi.
- Marine (gelombang, periode, swell, SST, dukungan SST-only) dan flood
  (debit sungai + tren %).
- Air quality lengkap (US AQI, EU AQI, polutan, UV, tren).

### Fitur & UI
- Animasi loading yang benar-benar mengedit pesan (spinner + progress bar
  + tahapan), aman dari callback (`edit_message=`).
- Kartu cuaca dengan tombol lengkap: segarkan, grafik, 7 hari, 6 jam,
  banding model, radar, peringatan, udara, laut, banjir, favorit.
- Grafik PNG dark-mode (per jam, harian, perbandingan model), peta radar
  RainViewer + basemap CartoDB.
- Ekspor TXT / JSON / CSV (BOM untuk Excel).
- Inline mode `@bot nama-kota` dengan 3 hasil teratas.
- Notifikasi: harian, gempa, nowcast, ekstrem, AQI — toggle + gear ⚙️,
  pilih kota dari favorit/ketik manual, validasi whitelist nilai.
- Dua bahasa penuh ID/EN dengan paritas key dites otomatis.
- Pengaturan: bahasa, °C/°F, km/h·m/s·knots, mm/inch, zona waktu, compact.

### Perbaikan bug runtime (dari log produksi)
- **Bot macet di "35%"** — `show_query` memanggil `await ctx.storage.update_user(...)`
  padahal `update_user()` sinkron → `TypeError: object dict can't be used in
  'await' expression`. Terjadi di `/cuaca <kota>`, nama kota yang sudah
  tersimpan, dan lokasi GPS. `await` dihapus (3 tempat di `handlers/weather.py`
  + 1 di `handlers/common.py`).
- **Error handler ikut meledak** — `on_error(event, ctx)` mewajibkan `ctx`,
  padahal aiogram memanggil error handler dari outer middleware tanpa `ctx`
  (ContextMiddleware terdaftar di `update.middleware` alias inner) →
  `TypeError: on_error() missing 1 required positional argument: 'ctx'`,
  sehingga pesan error asli tidak pernah sampai ke user. Perbaikan:
  `ContextMiddleware` dipindah ke `dp.update.outer_middleware`, `ctx` dibuat
  opsional, dan `on_error` tetap mengirim `err_generic` walau `ctx` tidak ada.
- **Tombol pada pesan yang sudah dihapus / callback inline** —
  `callback.message` bisa `None`; 37 akses `.message.chat.id` /
  `.message.answer` menimbulkan `AttributeError: 'NoneType' object has no
  attribute 'chat'`. Ditambah helper `cb_chat_id`, `cb_reply`,
  `cb_reply_photo`, `cb_reply_document` dan semua handler memakainya.
- **`clamp_text` memotong di tengah tag HTML** → Telegram menolak dengan
  "Can't parse entities". Sekarang sadar-HTML: tidak membelah tag, menutup
  tag yang masih terbuka, dan dijamin ≤ limit.
- **Storage crash saat load data berbentuk salah** (`"users": []`, user
  `null`, dll.) → bot gagal start. Validasi bentuk + fallback ke `.bak`;
  migrasi v1 kini mengisi SEMUA field `DEFAULT_USER` (dulu user lama tanpa
  `favorites` dsb. → `KeyError`), dan `.bak` yang berisi data kosong tidak
  lagi dianggap backup valid.
- **Notifikasi harian menandai tanggal yang salah** — `job_daily` memeriksa
  jadwal dengan `now_utc` (satu instan) tetapi menghitung `last_sent_date`
  lewat `now_in()` yang membaca jam lagi. Job yang mulai 23:59 dan selesai
  lewat tengah malam menandai tanggal berikutnya, sehingga notifikasi hari
  itu terlewat (atau terkirim dobel). Sekarang satu instan dipakai untuk
  cek jadwal sekaligus penanda tanggal.
- **`alerts.compute_alerts` dedup kabut membandingkan template mentah**
  (`"{vis}"`) → alert kabut bisa muncul dua kali. Diganti flag eksplisit.
- **`pending_choices` tak dibatasi** (kebocoran memori pelan di bot yang
  jalan lama) → LRU 500 entri.
- **Wiring dijadikan satu sumber**: `bot.build_dispatcher()` dipakai produksi
  dan tes; `build_router()` idempoten. Ditambah 65 tes runtime end-to-end
  (`tests/test_runtime_handlers.py`) memakai Bot API palsu: update Telegram
  asli → dispatcher produksi → router asli, termasuk sweep semua 89 tombol,
  38 perintah, scheduler, inline mode, startup `run()`, dan data rusak.

### Perbaikan bug (warisan v1 & temuan baru)
- **MET Norway selalu gagal**: `Hour(... pressure_hpa=...)` memicu
  `TypeError`; tekanan hanya ada di `Current`.
- **HTTP 403 dari MET Norway & Nominatim**: User-Agent memuat
  `admin@example.com`. Placeholder `example.com/.org/.net` kini diabaikan
  oleh `config._contact_email()`.
- **Salah resolve kota**: "Yogyakarta" memilih desa pop 0 di Lampung alih-
  alih kota Yogyakarta. Kandidat berpopulasi tidak bisa dikalahkan kandidat
  pop 0 dengan nama persis.
- **Labuan Bajo tanpa adm4**: fallback adm4 berlapis lewat reverse geocode.
- **Notifikasi harian melewatkan jadwal** (`==` → jendela ≥ jadwal,
  toleransi 3 jam + `last_sent_date`).
- **Pesan loading menggantung** saat aksi dari callback: `edit_message=`.
- **Skema callback notifikasi tidak konsisten** → seragam `n:*`, ≤64 byte.
- **`storage.get_user()` membocorkan referensi** untuk user baru (mutasi
  tanpa dirty flag) → selalu salinan.
- **Potensi tsunami BMKG bocor bahasa Indonesia di mode EN** → diterjemahkan
  via `quake_potential()`.
- **Alert petir/normalisasi**: thunder hanya 12 jam ke depan + hujan nyata,
  gempa tanpa jarak hanya M≥6, dedup judul.
- **Kebijakan admin konsisten** (`/stats`, `/clearstats`, `/broadcast`).
- Teks hardcoded yang tersisa (inline, "24 jam", "Hari ini") → `t()`.

### Teknis
- `core/http.py`: retry + backoff, token-bucket per host, DiskCache JSON
  atomic, stale fallback dengan snapshot `consume_stale_sources`.
- `core/storage.py`: dirty-flag + flusher debounce 1.5 dtk, index in-memory,
  migrasi skema, backup `.bak` saat file korup.
- `core/context.py` + middleware DI (`AppContext`, user, throttle).
- `core/safe.py`: `esc()` di semua input dinamis, `clamp_text()` ≤4096.
- 266 tes otomatis (tanpa jaringan; provider dites via `httpx.MockTransport`).
- README, CHANGELOG, LICENSE, `.gitignore`.
