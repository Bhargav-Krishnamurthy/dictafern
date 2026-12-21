"""Only contact a local Ollama server. Never use proxies or follow redirects."""
import http.client
import json
import re
from threading import Thread

PROMPT = (
    "Clean up this dictated speech transcript. Remove filler words (um, uh, like, "
    "you know), fix punctuation, capitalization, and obvious self-corrections, "
    "while preserving the exact meaning, technical terms, and tone. Do not add "
    "commentary or quotes. Output ONLY the cleaned text."
)
TIMEOUT = 5.0


def clean(text, settings):
    """Return (transcript, optional fallback reason), even on a stalled response."""
    output, warning = generate(text, PROMPT, settings)
    return output or text, warning


def generate(prompt, system, settings, *, schema=None, timeout=None):
    """One local request. Only ordinary cleanup may fall back to its input."""
    match = re.fullmatch(
        r"http://(?:localhost|127\.0\.0\.1)(?::([0-9]{1,5}))?/api/generate",
        settings.ollama_url,
    )
    if not match or not 1 <= int(match[1] or 80) <= 65535:
        return None, "Invalid local Ollama URL"
    model = settings.ollama_model
    if not re.fullmatch(r"[a-zA-Z0-9_.:/-]+", model) or "cloud" in model.lower():
        return None, "Use a local Ollama model"
    deadline = TIMEOUT if timeout is None else timeout
    connection = http.client.HTTPConnection("127.0.0.1", int(match[1] or 80), timeout=deadline)
    result = (None, "Ollama unavailable or returned no text")

    def request():
        nonlocal result
        try:
            payload = dict(model=model, system=system, prompt=prompt, stream=False)
            if schema is not None:
                payload.update(format=schema, options={"temperature": 0})
            body = json.dumps(payload)
            connection.request("POST", "/api/generate", body, {"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status == 200:
                data = json.loads(response.read(2_000_000))
                output = data.get("response") if isinstance(data, dict) else None
                if isinstance(data, dict) and (data.get("done") is False or
                                               data.get("done_reason") == "length"):
                    result = (None, "Incomplete Ollama reply — select a shorter passage")
                elif isinstance(output, str) and output.strip():
                    result = (output.strip(), None)
        except TimeoutError:
            result = (None, "Ollama timed out")
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            pass
        finally:
            connection.close()

    # A socket timeout alone resets on each read. Bound the entire wait as well.
    worker = Thread(target=request, daemon=True)
    worker.start()
    worker.join(deadline)
    if worker.is_alive():
        return None, "Ollama timed out"
    return result
