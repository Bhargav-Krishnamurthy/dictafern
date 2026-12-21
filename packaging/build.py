"""Build a relocatable local arm64 bundle from this project's virtual environment."""
import plistlib
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parent
bundle = root / "dist/DictaFern.app"
contents = bundle / "Contents"
resources = contents / "Resources"
frameworks = contents / "Frameworks"
executable = contents / "MacOS/DictaFern"
stdlib = Path(sysconfig.get_path("stdlib"))
packages = Path(sysconfig.get_path("purelib"))
lib = Path(sys.base_prefix) / "lib" / sysconfig.get_config_var("LDLIBRARY")
if sys.prefix == sys.base_prefix or not lib.is_file() or lib.suffix != ".dylib":
    sys.exit("Use a virtual environment based on a shared-library CPython build.")
if bundle.exists():
    sys.exit("Move the previous dist/DictaFern.app aside before rebuilding.")
for folder in (frameworks, resources / "app", executable.parent):
    folder.mkdir(parents=True, exist_ok=True)

shutil.copy2(lib, frameworks)
shutil.copytree(stdlib, resources / "stdlib", ignore=shutil.ignore_patterns(
    "site-packages", "__pycache__", "_tkinter*.so", "idlelib", "tkinter", "ensurepip"))
# MLX uses its own inference engine. PyTorch and build tools aren't used at runtime.
shutil.copytree(packages, resources / "packages", ignore=shutil.ignore_patterns(
    "__pycache__", "torch", "torch-*.dist-info", "torchgen", "functorch", "pip",
    "pip-*.dist-info", "*.pyc", "sympy", "networkx", "mpmath"))
for name in ("app.py", "audio.py", "cleaner.py", "editing.py", "settings.py", "transcriber.py",
             "hotkey_paste.py", "config.example.json"):
    shutil.copy2(root / name, resources / "app")
shutil.copy2(here / "launch.py", resources / "app")
for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
    shutil.copy2(root / name, resources)
from icon import make_icon
make_icon(resources / "DictaFern.icns")
info = dict(CFBundleIconFile="DictaFern.icns", CFBundleIdentifier="io.github.bhargav-krishnamurthy.dictafern", CFBundleName="DictaFern",
            CFBundleDisplayName="DictaFern", CFBundleExecutable="DictaFern",
            CFBundlePackageType="APPL", CFBundleVersion="1", CFBundleShortVersionString="1.0.0",
            LSUIElement=True, LSArchitecturePriority=["arm64"], NSHighResolutionCapable=True,
            NSMicrophoneUsageDescription="DictaFern records your voice while you hold the dictation key and transcribes it on this Mac.",
            NSAccessibilityUsageDescription="DictaFern inserts dictation and edits highlighted text in apps you choose when you hold the dictation key.")
(contents / "Info.plist").write_bytes(plistlib.dumps(info))
subprocess.run(["clang", "-arch", "arm64", "-fobjc-arc", "-framework", "Foundation",
                "-I", sysconfig.get_path("include"), str(here / "main.m"), str(frameworks / lib.name),
                "-Wl,-rpath,@executable_path/../Frameworks", "-o", str(executable)], check=True)
subprocess.run(["codesign", "--force", "--sign", "-", str(frameworks / lib.name)], check=True)
subprocess.run(["codesign", "--force", "--sign", "-", str(bundle)], check=True)
subprocess.run(["codesign", "--verify", "--deep", "--strict", str(bundle)], check=True)
print(bundle)
