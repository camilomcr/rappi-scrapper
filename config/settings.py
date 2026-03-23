"""
Configuracion central del proyecto.
Todos los parametros ajustables en un solo lugar.
"""

from pathlib import Path

# --- Paths ---
ROOT_DIR = Path(__file__).parent.parent
CONFIG_DIR = ROOT_DIR / "config"
DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
SCREENSHOTS_DIR = DATA_DIR / "screenshots"

# --- Browser ---
HEADLESS = True
BROWSER_TYPE = "chromium"  # chromium | firefox | webkit
VIEWPORT = {"width": 1366, "height": 768}
LOCALE = "es-MX"
TIMEZONE = "America/Mexico_City"
GEOLOCATION = {"latitude": 19.4326, "longitude": -99.1332}  # CDMX default

# --- Rate Limiting ---
MIN_DELAY = 2.0        # segundos minimo entre acciones
MAX_DELAY = 5.0        # segundos maximo entre acciones
PAGE_LOAD_TIMEOUT = 30  # segundos para esperar carga de pagina
ACTION_TIMEOUT = 15     # segundos para esperar un elemento/accion

# --- Retry ---
MAX_RETRIES = 3
RETRY_BACKOFF_BASE = 2.0  # segundos base para exponential backoff
RETRY_BACKOFF_MAX = 30.0  # segundos maximo de espera entre retries

# --- Anti-Detection ---
ROTATE_USER_AGENT = True
RANDOMIZE_VIEWPORT = True
VIEWPORT_VARIANCE = 50  # pixeles de variacion aleatoria en viewport

# --- Scraping ---
SCREENSHOT_ON_ERROR = True
SCREENSHOT_ON_SUCCESS = True
MAX_ADDRESSES_PER_RUN = 25
MAX_CONCURRENT_PAGES = 1  # secuencial para evitar deteccion

# --- Output ---
OUTPUT_FORMAT = "json"  # json | csv
TIMESTAMP_FORMAT = "%Y-%m-%d_%H-%M-%S"

# --- Platforms ---
PLATFORMS = {
    "rappi": {
        "name": "Rappi",
        "base_url": "https://www.rappi.com.mx",
        "enabled": True,
    },
    "uber_eats": {
        "name": "Uber Eats",
        "base_url": "https://www.ubereats.com/mx",
        "enabled": True,
    },
    "didi_food": {
        "name": "DiDi Food",
        "base_url": "https://www.didi-food.com/es-MX",
        "enabled": True,
    },
}

# --- Logging ---
LOG_LEVEL = "INFO"
LOG_TO_FILE = True
LOG_DIR = ROOT_DIR / "logs"
LOG_FILE = LOG_DIR / "scraper.log"
