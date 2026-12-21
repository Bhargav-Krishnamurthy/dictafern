"""Interactive smoke test. Does not install a hotkey or touch the clipboard."""
import argparse
import sys
import time

from audio import DEVICE_HELP, RATE, Recorder, check_microphone
from cleaner import clean
from settings import load_settings
from transcriber import model_path, transcribe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=5, help="Recording length (default 5)")
    parser.add_argument("--raw", action="store_true", help="Skip Ollama")
    args = parser.parse_args()
    settings = load_settings()
    if not 0 < args.seconds <= 600 or args.seconds < settings.min_duration:
        parser.error("Choose a positive duration at least min_duration and at most 600 seconds.")
    path = model_path(settings.whisper_model)
    check_microphone()
    recorder = Recorder()
    input("Press Return to start recording… ")
    try:
        recorder.start()
    except Exception as error:
        sys.exit(f"Microphone failed: {error}. {DEVICE_HELP}")
    try:
        print(f"Speak now for {args.seconds:g} seconds.", flush=True)
        time.sleep(args.seconds)
    finally:
        samples = recorder.stop()
    if not samples.size or samples.size / RATE < settings.min_duration:
        sys.exit("Too little audio captured. Check your input device.")
    print(f"Captured {samples.size / RATE:.2f}s. Transcribing locally…")
    raw = transcribe(samples, path)
    if not raw:
        sys.exit("No speech detected. Try again.")
    print("Raw:", raw)
    if settings.cleanup_enabled and not args.raw:
        output, warning = clean(raw, settings)
        print(f"{warning}. Raw fallback:" if warning else "Cleaned:", output)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Cancelled.")
    except Exception as error:
        sys.exit(f"Smoke test failed: {error}")
