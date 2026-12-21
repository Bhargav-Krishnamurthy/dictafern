"""Fixed app entry point. Never execute command-line Python or user site packages."""
import re
import sys

sys.dictation_bundle = True


def run():
    # multiprocessing reuses sys.executable. Dispatch only its fixed tracker
    # entry point, never arbitrary Python supplied to the signed executable.
    if "-c" in sys.argv:
        match = re.fullmatch(r"from multiprocessing.resource_tracker import main;main\(([0-9]+)\)", sys.argv[-1])
        if match:
            from multiprocessing.resource_tracker import main
            main(int(match[1]))
        return
    try:
        import app
        if sys.argv[1:] == ["--self-test"]:
            import numpy as np
            import sounddevice
            from scipy.signal import resample_poly
            from AVFoundation import AVCaptureDevice
            import settings as config
            # Test only the bundled defaults, leaving personal settings untouched.
            config.CONFIG = config.DEFAULT_CONFIG
            settings = app.load_settings()
            path = app.model_path(settings.whisper_model)
            samples = resample_poly(np.zeros(48000, dtype=np.float32), 1, 3)
            app.transcribe(samples, path)
            from AppKit import NSApplication, NSTextView
            NSApplication.sharedApplication()
            view = NSTextView.alloc().initWithFrame_(((0, 0), (400, 200)))
            view.setString_("Before. I met Bargav today. After.")
            view.setSelectedRange_((8, 19))
            spoken = app.instruction("Change the name from Bargav to Bhargav.")
            result = app.edit_selection(view.accessibilitySelectedText(), spoken, settings)
            view.setAccessibilitySelectedText_(result)
            assert view.string() == "Before. I met Bhargav today. After."
            view.setString_("Ask Vaibhav tomorrow.")
            view.setSelectedRange_((0, 21))
            spoken = app.instruction("Replace Vaibhava with Bhargav.")
            result = app.edit_selection(view.accessibilitySelectedText(), spoken, settings)
            view.setAccessibilitySelectedText_(result)
            assert view.string() == "Ask Bhargav tomorrow."
            print("Local Whisper and native text edit passed. PortAudio", sounddevice.get_portaudio_version())
            return
        app.main()
    except Exception as error:
        if "--self-test" in sys.argv:
            raise
        from AppKit import NSAlert
        alert = NSAlert.alloc().init()
        alert.setMessageText_("DictaFern could not start")
        alert.setInformativeText_(str(error))
        alert.runModal()
