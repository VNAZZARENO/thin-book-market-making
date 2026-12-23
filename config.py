"""Study parameters, fixed in initial_plan.md before any order-book download."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW, BOOK, DB, OUT, VIZ = (ROOT / p for p in ("data/raw", "data/book", "db", "output", "visualization"))
BASE = "https://datasets.tardis.dev/v1/kraken"
META = "https://api.tardis.dev/v1/exchanges/kraken"

SELECTION_DAYS = ["2024-10-01", "2024-11-01", "2024-12-01"]
TRAIN_DAYS = [f"2025-{m:02d}-01" for m in range(1, 13)]
TEST_DAYS = [f"2026-{m:02d}-01" for m in range(1, 13)]
ALL_DAYS = SELECTION_DAYS + TRAIN_DAYS + TEST_DAYS

# universe rule
ORDERS_MIN, ORDERS_MAX, ORDERS_TARGET = 150, 800, 300
SPREAD_MIN_TICKS, SPREAD_MIN_BP, N_PAIRS = 3, 5.0, 5
WITNESS = "ETH-EUR"
EXCLUDED_BASES = {
    "BTC", "XBT", "ETH",
    "USDT", "USDC", "DAI", "PYUSD", "USDS", "USDE", "TUSD", "USDD", "USDP", "RLUSD", "EURT", "EURC", "EURQ", "EURR",
    "USDQ", "USDR", "USDG", "UST", "FDUSD", "AEUR", "EUROP", "USD1", "PAX",
    "EUR", "USD", "GBP", "AUD", "CAD", "CHF", "JPY", "PAXG", "XAUT",
}

# replay
LATENCY_US = 200_000
THROTTLE_US = 1_000_000
HALF_LIFE_S = 600.0
REQUOTE_FRACTION = 0.25
MAX_LOTS = 10
START_S, STOP_S = 300, 86_400 - 300
GAP_S = 60
MARKOUTS_S = (1, 10, 60, 300)
MAKER_FEE_BP, TAKER_FEE_BP = 40.0, 80.0     # Kraken Pro level 1, read on 22/12/2026
QUEUE = {"pessimistic": 0, "base": 1, "optimistic": 2}

# strategy grid: 24 linear + 8 wide (added 22/12, see CHANGELOG) + 3 GLFT = 35 variants
M_GRID = (0.75, 1.0, 1.5)
M_WIDE = (2.0, 3.0)
K_GRID = (0.0, 0.5, 1.0, 2.0)
FAIR = ("mid", "micro")
C_GRID = (0.05, 0.2, 1.0)

# kill criteria
K1_STD_CUT, K1_COST_CAP = 0.25, 0.10
N_BOOT = 10_000
