"""Settings. Every one has a working default; override them in a .env file (see .env.example)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

DB_PATH = Path(os.getenv("CAREER_CORTEX_DB") or ROOT / "data" / "career_cortex.db")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL") or "qwen3.5:4b-q4_K_M"
PORT = int(os.getenv("PORT") or 5000)
# Most jobs one search collects from each source.
JOBS_PER_SOURCE = int(os.getenv("JOBS_PER_SOURCE") or 60)
