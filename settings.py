import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).with_name("config.example.json").resolve()
CONFIG = DEFAULT_CONFIG.with_name("config.json")
if getattr(sys, "dictation_bundle", False):
    CONFIG = Path.home() / "Library/Application Support/DictaFern/config.json"


@dataclass(frozen=True)
class Settings:
    hotkey: str
    whisper_model: str
    ollama_model: str
    ollama_url: str
    cleanup_enabled: bool
    min_duration: float


def load_settings():
    if not CONFIG.exists():
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        with CONFIG.open("xb") as file:
            file.write(DEFAULT_CONFIG.read_bytes())
    settings = Settings(**json.loads(CONFIG.read_text(encoding="utf-8")))
    for value in (settings.hotkey, settings.whisper_model, settings.ollama_model,
                  settings.ollama_url):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Model names, URL and hotkey must be nonempty strings.")
    if type(settings.cleanup_enabled) is not bool:
        raise ValueError("cleanup_enabled must be true or false.")
    seconds = settings.min_duration
    if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0:
        raise ValueError("min_duration must be a nonnegative number of seconds.")
    return settings
