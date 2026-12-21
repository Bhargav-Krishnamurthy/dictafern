# DictaFern

Offline push-to-talk dictation and voice editing for Apple Silicon Macs.

Hold **Right Option** to dictate into a Mac app. Release to insert the text at
your cursor. Highlight a sentence first and say “Replace Monday with Tuesday”
to edit just that sentence.

Speech recognition runs on Apple Silicon with MLX Whisper. Optional local
Ollama cleanup removes filler words and fixes punctuation. Ollama also powers
longer edits such as “Make this professional” and “Turn this into bullet
points.” [See voice editing examples and limitations](VOICE_EDITING.md).

This is a **source release** for macOS. Download the ZIP from GitHub’s **Code**
menu and extract it, or clone the repository. Setup downloads dependencies
and models separately. Once provisioned, you can dictate offline.

## Try it from Terminal

Use an Apple Silicon Mac, an arm64 shell and Python 3.11 or 3.12. Python 3.12
is recommended. In Terminal, change to the extracted project folder and run
the following commands.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -c 'from huggingface_hub import snapshot_download; snapshot_download("mlx-community/whisper-large-v3-turbo")'
python test_pipeline.py --raw
```

Allow microphone access when prompted. Press Return and speak for five
seconds. The smoke test prints the transcript in Terminal. It leaves your
clipboard alone. For the menu bar app, run `python app.py` in the same
environment. Quit with the menu’s **Quit** command.

1. In **System Settings → Privacy & Security**, allow **Microphone** for
   audio and **Input Monitoring** for the global hotkey. When running from
   source, macOS may identify Terminal or your launcher as the requester.
2. Automatic insertion may need **Accessibility** or **System & App Protection
   Override**. If offered **Choose Apps**, grant access only to the editors
   you use. For permissions tied to the app itself, [build it locally](#build-a-local-app).
3. Click **Retry Permissions** or quit and reopen the app. Wait for **Idle**.
   Click into a blank TextEdit document, hold **Right Option**, speak and
   release. Keep the field focused until the app returns to **Idle**.

Taps under 0.3 seconds are ignored. The first transcription can take longer
while Whisper loads. If insertion fails, open **Recent Dictations** and click
an entry to copy it manually. For microphone errors, check **System Settings
→ Sound → Input** and try the built-in microphone.

## Optional cleanup and rewrites

Install [Ollama for macOS](https://ollama.com/download/mac). With any other
Ollama instance closed, start a local server in a separate terminal.

```sh
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
```

Keep the server running. In your project terminal, download the model once,
then test both stages.

```sh
ollama pull qwen2.5:7b
python test_pipeline.py
```

**AI Cleanup (Ollama)** controls ordinary dictation. If Ollama is unavailable
or takes over five seconds, the app inserts the raw transcript. Turn cleanup
off for the fastest results. **Edit Selected Text by Voice** works independently.
Simple replacements run locally without Ollama. Rewrites need Ollama and
cancel on failure or after 25 seconds. Review changes before sending a draft.

## Settings

The first run copies [config.example.json](config.example.json) to a personal
`config.json` next to the source, or to
`~/Library/Application Support/DictaFern/config.json` for the
standalone app. Use **Open Config** and restart to apply changes. Menu
toggles last for the current session.

| Setting | What to choose |
| --- | --- |
| `hotkey` | Default `right_option`. Combine `left_` or `right_` with `option`, `control`, `shift` or `command`. |
| `whisper_model` | A cached model ID or an MLX model directory with config and weights. Relative paths start beside your config. |
| `ollama_model` | A locally installed tag. The default is `qwen2.5:7b`. |
| `ollama_url` | HTTP on `localhost` or `127.0.0.1` at `/api/generate`. The default port is 11434. |
| `cleanup_enabled` | Set to `false` to start with raw dictation. |
| `min_duration` | Minimum recording length in seconds. |

## Privacy

- The hotkey listener receives modifier changes and checks only the configured
  key. It does not log typing. Using that modifier in another shortcut can also
  start recording.
- Audio stays in memory. The menu keeps up to ten recent dictations until
  quit. The app writes no transcript files. The terminal smoke test prints
  text, so avoid sensitive examples.
- Whisper uses local files. The Ollama client connects only to IPv4 loopback
  with no proxy or redirects. Use a trusted local server and local models.
  Voice rewrites can send selected text and instructions to that server even
  when ordinary cleanup is off. Turn off both features to skip Ollama.
- Automatic paste and some [selection checks](VOICE_EDITING.md) briefly use
  the system clipboard. The app tries to restore the prior contents unless
  you copied something new. Clipboard managers, Universal Clipboard and
  synced editors may retain or transmit text independently. For sensitive
  work, use a local editor and disable clipboard sharing and history.

## Build a local app

To run without a Terminal window, use Xcode Command Line Tools and a fresh
virtual environment based on a shared-library CPython build with a
`libpython*.dylib`. The builder copies packages from that environment. Move
any previous build aside before rebuilding.

```sh
python packaging/build.py
dist/DictaFern.app/Contents/MacOS/DictaFern --self-test
```

The self-test uses silence, the cached default Whisper model and a temporary
text view. Quit any source copy, move `dist/DictaFern.app` to
`~/Applications` or `/Applications`, and open it. Approve the installed app
when prompted. Local ad-hoc signatures can require new permissions after a
rebuild. Ollama is a separate service.

For optional startup at login, run `./setup_autostart.sh` as your regular user.
It loads a per-user LaunchAgent in `~/Library/LaunchAgents`. Use
`./setup_autostart.sh --status` to inspect it or
`./setup_autostart.sh --uninstall` to remove it. Quitting the app keeps it
closed until you reopen it or log in again.

## Tests and contributions

Run `python -m unittest -v test_offline test_editing` for synthetic tests.
Please use invented examples in bug reports and remove personal paths,
transcripts and clipboard content. Only contribute code or assets you have
the right to share under this project's license. Identify any third-party
material and its license in your pull request.

## License

The project's own code and documentation use the [MIT License](LICENSE).
Dependencies and models have [separate terms](THIRD_PARTY_NOTICES.md).
The local build is for your Mac. Review bundled software and notices before
sharing a compiled app.
