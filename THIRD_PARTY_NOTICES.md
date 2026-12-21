# Third-party software and models

The [MIT license](LICENSE) covers this project's own source and documentation.
This repository distributes source and build instructions. It includes no
third-party packages, model weights, compiled app, fonts, or logo files.
The waveform icon is drawn by [packaging/icon.py](packaging/icon.py).
Product names identify software the app can work with. No endorsement is implied.

## Python dependencies

[requirements.txt](requirements.txt) lists the direct dependencies.
The license links below describe the projects. Consult the exact distributions
you install for bundled libraries, copyright notices and additional terms.

| Component | Purpose | Upstream license |
| --- | --- | --- |
| [rumps](https://pypi.org/project/rumps/) | Menu bar | BSD-3-Clause |
| [NumPy](https://numpy.org/doc/stable/license.html) | Audio buffers | BSD-3-Clause |
| [SciPy](https://github.com/scipy/scipy/blob/main/LICENSE.txt) | Resampling | BSD-3-Clause |
| [sounddevice](https://python-sounddevice.readthedocs.io/) | Microphone input | MIT, with [PortAudio](https://www.portaudio.com/license.html) under its own terms |
| [PyObjC](https://github.com/ronaldoussoren/pyobjc) | Cocoa, Quartz, AVFoundation, ApplicationServices and CoreText bridges | MIT |
| [mlx-whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) and [MLX](https://github.com/ml-explore/mlx) | Local inference | MIT |
| [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) | Model setup and local cache lookup | Apache-2.0 |

## Models and external tools

- The user obtains [Whisper large-v3-turbo for MLX](https://huggingface.co/mlx-community/whisper-large-v3-turbo)
  separately. [OpenAI Whisper](https://github.com/openai/whisper#license) publishes its
  upstream code and weights under MIT. Check the specific conversion's model card
  and upstream terms before redistributing any model files.
- [Ollama](https://github.com/ollama/ollama) runs separately. Its runtime and
  each model have separate terms. The suggested [Qwen2.5 7B](https://ollama.com/library/qwen2.5:7b)
  lists Apache-2.0. Other sizes can have different terms, including
  [Qwen2.5 3B Instruct](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct).
- The local build uses [CPython](https://docs.python.org/3/license.html) and
  Apple development tools. Apple frameworks are supplied by macOS.

## Before distributing a compiled app

The build script copies a Python runtime, packages from the active environment
and native libraries. Use a clean environment. Inventory the actual bundle,
including transitive dependencies and libraries inside wheels. Review each
license and supply the required notices, license texts and other materials.
This overview alone is insufficient for binary redistribution.
