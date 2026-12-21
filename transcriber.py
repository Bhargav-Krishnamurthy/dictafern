"""Resolve a model on disk before handing it to MLX."""
import os
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"


def model_path(name):
    path = Path(name).expanduser()
    if not path.is_absolute():
        from settings import CONFIG
        path = CONFIG.parent / path
    if not path.is_dir():
        from huggingface_hub import snapshot_download
        try:
            path = Path(snapshot_download(repo_id=name, local_files_only=True))
        except (OSError, ValueError) as error:
            raise RuntimeError("Whisper model missing. Follow the offline setup in README.md.") from error
    if not (path / "config.json").is_file() or not any(
        (path / file).is_file() for file in ("weights.safetensors", "weights.npz")
    ):
        raise RuntimeError("Incomplete Whisper model. Check config.json and weights in the model folder.")
    return str(path.resolve())


def transcribe(samples, path):
    import mlx_whisper

    result = mlx_whisper.transcribe(samples, path_or_hf_repo=path, verbose=None)
    return result["text"].strip()
