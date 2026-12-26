# -*- coding: utf-8 -*-
"""
Konfigurasi WeatherBot v2 — SEMUA di file ini, tanpa .env / environment
variable, sesuai permintaan.

Cara pakai:
  1. Isi BOT_TOKEN di bawah (dari @BotFather).
  2. Opsional: isi CONTACT_EMAIL (dipakai User-Agent ke Nominatim/MET Norway —
     kedua layanan itu MEMINTA kontak asli, kalau kosong pakai placeholder
     yang tetap sopan).
  3. Jalankan `python3 bot.py`.

Tidak ada nilai rahasia yang di-commit: token di sini placeholder.
"""
from __future__ import annotations

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# ============================================================
# WAJIB — token bot dari @BotFather
# ============================================================
BOT_TOKEN = "9287681185:AAHpUXG4vhi8vIBtZa6k50XoBBrZNr7wID8"

# ============================================================
# Identitas (dipakai di User-Agent; beberapa API meminta kontak asli)
# ============================================================
# PENTING: isi email ASLI di sini. Kalau dibiarkan kosong/placeholder,
# User-Agent tetap dibuat tanpa alamat email — karena Nominatim dan MET Norway
# MEMBLOKIR (HTTP 403) alamat contoh seperti "admin@example.com".
CONTACT_EMAIL = "rqrre320@gmail.com"           # contoh: "kamu@gmail.com"
BOT_NAME = "WeatherBot"
APP_VERSION = "2.0.1"

# ============================================================
# Admin
# ============================================================
ADMIN_IDS: set[int] = {6708512466}  # contoh: {123456789}

# ============================================================
# Default user
# ============================================================
DEFAULT_LANG = "id"          # "id" | "en"
DEFAULT_UNIT = "c"           # "c" | "f"
DEFAULT_TIMEZONE = "Asia/Jakarta"

# ============================================================
# Direktori
# ============================================================
DATA_DIR = BASE_DIR / "data"
LOG_DIR = BASE_DIR / "logs"
CACHE_DIR = DATA_DIR / "cache"
USERS_FILE = DATA_DIR / "users.json"

# ============================================================
# HTTP
# ============================================================
HTTP_TIMEOUT = 15.0
HTTP_CONNECT_TIMEOUT = 8.0
HTTP_MAX_RETRIES = 3
HTTP_BACKOFF_BASE = 0.5
HTTP_MAX_CONNECTIONS = 32
HTTP_MAX_KEEPALIVE = 16

PROJECT_URL = "https://github.com/Revnotalone/Weather-Bot"


def _contact_email() -> str:
    """Email kontak yang benar-benar bisa dipakai, atau string kosong.

    Domain "example.com/.org/.net" adalah placeholder standar dan DITOLAK oleh
    Nominatim & MET Norway (403), jadi diperlakukan sama seperti kosong.
    """
    email = (CONTACT_EMAIL or "").strip()
    if "@" not in email or " " in email:
        return ""
    domain = email.rsplit("@", 1)[-1].lower()
    if domain in {"example.com", "example.org", "example.net", "example.id",
                  "domain.com", "email.com"} or domain.endswith(".example"):
        return ""
    return email


_EMAIL = _contact_email()

USER_AGENT = f"{BOT_NAME}/{APP_VERSION} (+{PROJECT_URL})"
NOMINATIM_USER_AGENT = (
    f"{BOT_NAME}/{APP_VERSION} ({_EMAIL})" if _EMAIL
    else f"{BOT_NAME}/{APP_VERSION} (+{PROJECT_URL})"
)
METNO_USER_AGENT = (
    f"{BOT_NAME}/{APP_VERSION} {_EMAIL}" if _EMAIL
    else f"{BOT_NAME}/{APP_VERSION} (+{PROJECT_URL})"
)

# Rate limit per host (request/detik, burst)
RATE_LIMITS: dict[str, tuple[float, int]] = {
    "api.open-meteo.com": (8.0, 16),
    "ensemble-api.open-meteo.com": (4.0, 8),
    "air-quality-api.open-meteo.com": (4.0, 8),
    "flood-api.open-meteo.com": (3.0, 6),
    "marine-api.open-meteo.com": (3.0, 6),
    "archive-api.open-meteo.com": (2.0, 4),
    "geocoding-api.open-meteo.com": (4.0, 8),
    "api.bmkg.go.id": (3.0, 6),
    "data.bmkg.go.id": (2.0, 4),
    "earthquake.usgs.gov": (2.0, 4),
    "api.met.no": (2.0, 4),
    "nominatim.openstreetmap.org": (1.0, 1),
    "api.bigdatacloud.net": (2.0, 4),
    "wilayah.id": (8.0, 16),
    "api.rainviewer.com": (2.0, 4),
    "tilecache.rainviewer.com": (6.0, 12),
    "a.basemaps.cartocdn.com": (6.0, 12),
}

# ============================================================
# Cache TTL (detik). Stale fallback selalu diizinkan saat API down.
# ============================================================
TTL_FORECAST = 600          # 10 menit
TTL_NOWCAST = 180           # 3 menit (data 15-menitan)
TTL_ENSEMBLE = 1800         # 30 menit
TTL_AIR = 900               # 15 menit
TTL_FLOOD = 3600            # 1 jam
TTL_MARINE = 1800           # 30 menit
TTL_CLIMATE = 86400         # 1 hari
TTL_GEOCODE = 2592000       # 30 hari
TTL_ADM4 = 2592000          # 30 hari
TTL_QUAKE = 60              # 1 menit
TTL_RADAR_META = 120        # 2 menit
TTL_RADAR_GIF = 600         # 10 menit
TTL_TILES = 604800          # 7 hari (basemap tile statis)

# Batas maksimum umur cache basi yang masih boleh dipakai (detik)
MAX_STALE_AGE = 86400 * 3

# ============================================================
# Model konsensus (Open-Meteo multi-model)
# ============================================================
CONSENSUS_MODELS = [
    "ecmwf_ifs025",
    "gfs_seamless",
    "icon_seamless",
    "jma_seamless",
    "meteofrance_seamless",
    "ukmo_seamless",
    "gem_seamless",
    "metno_seamless",
    "knmi_seamless",
]

MODEL_LABELS = {
    "ecmwf_ifs025": "ECMWF IFS 0.25°",
    "gfs_seamless": "NOAA GFS",
    "icon_seamless": "DWD ICON",
    "jma_seamless": "JMA GSM",
    "meteofrance_seamless": "Météo-France ARPEGE",
    "ukmo_seamless": "UK Met Office",
    "gem_seamless": "Env. Canada GEM",
    "metno_seamless": "MET Norway",
    "knmi_seamless": "KNMI Harmonie",
    "bmkg": "BMKG (resmi Indonesia)",
    "metno": "MET Norway",
}

ENSEMBLE_MODEL = "ecmwf_ifs025"
ENSEMBLE_MEMBERS = 51

# Ambang probabilitas hujan yang dianggap "layak disebut"
RAIN_PROB_NOTABLE = 40      # %
RAIN_MM_THRESHOLD = 0.2     # mm/jam dianggap hujan terukur

# ============================================================
# Scheduler (detik)
# ============================================================
SCHEDULER_TICK = 60
DAILY_JOB_INTERVAL = 60
QUAKE_JOB_INTERVAL = 60
NOWCAST_JOB_INTERVAL = 600       # 10 menit
EXTREME_JOB_INTERVAL = 1800      # 30 menit
AQI_JOB_INTERVAL = 3600          # 1 jam

# Cooldown alert (detik)
ALERT_COOLDOWN_EXTREME = 3 * 3600
ALERT_COOLDOWN_AQI = 3 * 3600
ALERT_COOLDOWN_NOWCAST = 45 * 60

# ============================================================
# Ambang alert default
# ============================================================
DEFAULT_QUAKE_MIN_MAG = 4.5
DEFAULT_QUAKE_RADIUS_KM = 300
DEFAULT_AQI_ALERT = 150
DEFAULT_HEAT_C = 35.0
DEFAULT_UV_ALERT = 8.0
DEFAULT_WIND_KMH = 50.0
DEFAULT_RAIN_MM = 20.0

# ============================================================
# Validasi
# ============================================================
def validate() -> None:
    token = (BOT_TOKEN or "").strip()
    if (
        not token
        or token.startswith("PASTE")
        or ":" not in token
        or len(token) < 20
    ):
        raise RuntimeError(
            "BOT_TOKEN belum diisi dengan benar.\n"
            "Buka config.py, ganti BOT_TOKEN = \"PASTE_TOKEN_DISINI\" dengan token "
            "asli dari @BotFather (format: 123456789:AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx)."
        )
    if not DATA_DIR.exists():
        DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not CACHE_DIR.exists():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not LOG_DIR.exists():
        LOG_DIR.mkdir(parents=True, exist_ok=True)
