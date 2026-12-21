"""Regression checks using synthetic events and audio. No live mic or clipboard."""
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from unittest.mock import Mock, call, patch

from cleaner import PROMPT, clean
from settings import DEFAULT_CONFIG, load_settings
from transcriber import model_path


def setUpModule():
    # Exercise the published defaults without touching personal settings.
    defaults = patch("settings.CONFIG", DEFAULT_CONFIG)
    defaults.start()
    unittest.addModuleCleanup(defaults.stop)


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()

    def test_personal_config_created_once(self):
        with TemporaryDirectory() as folder:
            config = Path(folder) / "app" / "config.json"
            with patch("settings.CONFIG", config):
                self.assertEqual(load_settings().hotkey, "right_option")
                data = json.loads(config.read_text())
                config.write_text(json.dumps(dict(data, hotkey="left_control")))
                self.assertEqual(load_settings().hotkey, "left_control")

    def test_incomplete_model(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(RuntimeError):
                model_path(folder)

    @patch("cleaner.http.client.HTTPConnection")
    def test_local_only(self, connection):
        for url in ("http://example.com/api/generate", "http://localhost@remote/api/generate",
                    "https://localhost/api/generate", "http://127.0.0.1:99999/api/generate"):
            self.assertEqual(clean("original", replace(self.settings, ollama_url=url))[0], "original")
        connection.assert_not_called()

    @patch("cleaner.http.client.HTTPConnection")
    def test_cleanup(self, connection):
        client = connection.return_value
        response = client.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"response":"Hello."}'
        self.assertEqual(clean("um hello", self.settings), ("Hello.", None))
        connection.assert_called_once_with("127.0.0.1", 11434, timeout=5)
        body = json.loads(client.request.call_args.args[2])
        self.assertEqual(body["system"], PROMPT)
        self.assertFalse(body["stream"])
        for response.status, response.read.return_value in (
            (302, b"redirect"), (500, b"error"), (200, b"invalid"), (200, b'{"response":" "}'),
        ):
            self.assertEqual(clean("raw", self.settings)[0], "raw")
        client.request.side_effect = ConnectionRefusedError
        self.assertEqual(clean("raw", self.settings)[0], "raw")

    @patch("cleaner.TIMEOUT", 0.01)
    @patch("cleaner.http.client.HTTPConnection")
    def test_deadline(self, connection):
        connection.return_value.request.side_effect = lambda *args: sleep(0.1)
        self.assertEqual(clean("raw", self.settings), ("raw", "Ollama timed out"))


class MacTests(unittest.TestCase):
    @patch("audio.sd.query_devices", return_value={"index": 0, "default_samplerate": 16000})
    def test_recorder(self, devices):
        import audio
        import numpy as np

        recorder = audio.Recorder()
        with patch.object(audio.sd, "InputStream") as stream:
            recorder.start()
            params = stream.call_args.kwargs
            self.assertEqual((params["channels"], params["samplerate"], params["dtype"]),
                             (1, 16000, "float32"))
            block = np.ones((32, 1), dtype=np.float32)
            params["callback"](block, 32, None, None)
            block.fill(0)
            params["callback"](block, 32, None, None)
            result = recorder.stop()
            self.assertEqual(result.shape, (64,))
            self.assertEqual(result.sum(), 32)
            self.assertEqual(recorder.stop().size, 0)

    def test_native_rate_and_device_recovery(self):
        import audio
        import numpy as np

        recorder = audio.Recorder()
        with (patch.object(audio.sd, "query_devices") as devices,
              patch.object(audio.sd, "InputStream") as stream,
              patch.object(audio.sd, "_terminate") as terminate,
              patch.object(audio.sd, "_initialize") as initialize):
            devices.side_effect = [{"index": i, "default_samplerate": 48000} for i in (2, 3)]
            stream.side_effect = [audio.sd.PortAudioError("invalid device"), Mock()]
            recorder.start()
            terminate.assert_called_once()
            initialize.assert_called_once()
            params = stream.call_args.kwargs
            self.assertEqual((params["device"], params["samplerate"]), (3, 48000))
            params["callback"](np.ones((48000, 1), dtype=np.float32), 48000, None, None)
            samples = recorder.stop()
            self.assertEqual(samples.shape, (16000,))
            self.assertEqual(samples.dtype, np.float32)
            self.assertAlmostEqual(float(samples.mean()), 1, places=3)

    @patch("hotkey_paste.Q")
    def test_permission_requests(self, q):
        import hotkey_paste as hp

        q.CGPreflightListenEventAccess.return_value = False
        q.CGRequestListenEventAccess.return_value = False
        with self.assertRaisesRegex(PermissionError, "Input Monitoring"):
            hp.request_permissions()
        q.CGRequestListenEventAccess.assert_called_once()
        q.CGRequestPostEventAccess.assert_not_called()

        q.CGPreflightListenEventAccess.return_value = True
        q.CGPreflightPostEventAccess.return_value = False
        q.CGRequestPostEventAccess.return_value = False
        self.assertFalse(hp.request_permissions())
        q.CGPreflightPostEventAccess.return_value = True
        hp.request_permissions()
        q.CGRequestPostEventAccess.assert_called_once()
        q.CGRequestListenEventAccess.assert_called_once()

    def test_hotkey(self):
        import hotkey_paste as hp

        change = Mock()
        listener = hp.Hotkey("right_option", change)
        with patch.object(hp, "Q") as q:
            q.kCGEventFlagsChanged = 12
            for code, flags in [(58, 32), (61, 64), (61, 64), (61, 32), (61, 0)]:
                q.CGEventGetIntegerValueField.return_value = code
                q.CGEventGetFlags.return_value = flags
                listener._event(None, 12, object(), None)
        self.assertEqual(change.call_args_list, [call(True), call(False)])

    def test_app_specific_insert(self):
        import hotkey_paste as hp

        with (patch.object(hp, "NSWorkspace") as workspace, patch.object(hp, "AX") as ax,
              patch.object(hp.Q, "CGPreflightPostEventAccess", return_value=False),
              patch.object(hp, "copy_text") as copy):
            target = workspace.sharedWorkspace.return_value.frontmostApplication.return_value
            target.processIdentifier.return_value = 42
            target.bundleIdentifier.return_value = "com.apple.TextEdit"
            field = object()
            ax.AXUIElementCopyAttributeValue.return_value = (0, field)
            ax.AXUIElementSetAttributeValue.return_value = 0
            hp.paste("hello")
            ax.AXUIElementCreateApplication.assert_called_once_with(42)
            ax.AXUIElementSetAttributeValue.assert_called_once_with(
                field, ax.kAXSelectedTextAttribute, "hello")
            ax.AXUIElementCopyAttributeValue.return_value = (-25211, None)
            with self.assertRaisesRegex(PermissionError, "-25211"):
                hp.paste("blocked")
            ax.AXUIElementSetAttributeValue.assert_called_once()
            copy.assert_not_called()

    def test_safari_address_bar(self):
        import hotkey_paste as hp

        with (patch.object(hp, "NSWorkspace") as workspace,
              patch.object(hp.Q, "CGPreflightPostEventAccess", return_value=False),
              patch.object(hp.AX, "AXUIElementCreateApplication", return_value="app"),
              patch.object(hp.AX, "AXUIElementCopyAttributeValue") as get,
              patch.object(hp.AX, "AXUIElementSetAttributeValue", return_value=0) as write,
              patch.object(hp, "_with_clipboard") as clipboard):
            target = workspace.sharedWorkspace.return_value.frontmostApplication.return_value
            target.bundleIdentifier.return_value = "com.apple.Safari"
            tree = {("app", "AXFocusedUIElement"): "field",
                    ("field", "AXRole"): "AXTextField", ("field", "AXSubrole"): "AXSearchField",
                    ("field", "AXParent"): "parent", ("parent", "AXRole"): "AXToolbar"}
            get.side_effect = lambda obj, attr, out: (0, tree[obj, attr])
            self.assertEqual(hp.paste("test"), "Direct insertion")
            write.assert_called_once_with("field", "AXSelectedText", "test")
            write.return_value = -25204
            with self.assertRaisesRegex(PermissionError, "-25204"):
                hp.paste("timeout")
            clipboard.assert_not_called()
            write.return_value = -25205
            hp.paste("unsupported")
            clipboard.assert_called_once()
            clipboard.reset_mock()
            tree["parent", "AXRole"] = "AXWebArea"
            write.return_value = 0
            self.assertEqual(hp.paste("manual", direct=True), "Direct insertion")
            tree["field", "AXSubrole"] = "AXSecureTextField"
            with self.assertRaisesRegex(PermissionError, "Secure field"):
                hp.paste("protected")
            clipboard.assert_not_called()

    def test_web_editor_paste(self):
        import hotkey_paste as hp

        with (patch.object(hp, "NSWorkspace") as workspace,
              patch.object(hp.Q, "CGPreflightPostEventAccess", return_value=False),
              patch.object(hp.AX, "AXUIElementCreateApplication", return_value="app"),
              patch.object(hp.AX, "AXUIElementCopyAttributeValue") as get,
              patch.object(hp.AX, "AXUIElementPerformAction", return_value=0) as press,
              patch.object(hp.AX, "AXUIElementSetAttributeValue") as write,
              patch.object(hp, "NSPasteboard") as pb, patch.object(hp, "copy_text"),
              patch.object(hp, "_snapshot", return_value=["old"]), patch.object(hp.time, "sleep")):
            target = workspace.sharedWorkspace.return_value.frontmostApplication.return_value
            target.processIdentifier.return_value = 42
            tree = {("app", "AXFocusedUIElement"): "search", ("search", "AXRole"): "AXTextField",
                    ("search", "AXParent"): "content", ("content", "AXRole"): "AXWebArea",
                    ("search", "AXSubrole"): "AXSearchField",
                    ("app", "AXMenuBar"): "bar", ("bar", "AXChildren"): ["edit"],
                    ("edit", "AXTitle"): "Edit", ("edit", "AXChildren"): ["menu"],
                    ("menu", "AXChildren"): ["special", "paste"],
                    ("special", "AXTitle"): "Paste and Match Style", ("paste", "AXTitle"): "Paste"}
            get.side_effect = lambda obj, attr, out: (0, tree[obj, attr])
            board = pb.generalPasteboard.return_value
            board.stringForType_.return_value = "hello"
            for bundle in ("com.apple.Safari", "com.openai.chat", "com.openai.codex"):
                target.bundleIdentifier.return_value = bundle
                hp.paste("hello")
                press.assert_called_with("paste", "AXPress")
            self.assertEqual(press.call_count, 3)
            write.assert_not_called()
            press.return_value = -25204
            with self.assertRaises(PermissionError):
                hp.paste("hello")
            self.assertEqual(board.writeObjects_.call_count, 4)
            self.assertEqual(press.call_count, 4)

    def test_paste(self):
        import hotkey_paste as hp

        with (patch.object(hp, "NSPasteboard") as pb, patch.object(hp, "Q") as q,
              patch.object(hp, "_snapshot", return_value=["saved"]),
              patch.object(hp, "copy_text"), patch.object(hp.time, "sleep")):
            board = pb.generalPasteboard.return_value
            board.stringForType_.return_value = "new"
            board.changeCount.side_effect = [1, 1, 2, 2, 3, 3, 4, 5]
            hp.paste("new")
            hp.paste("new")
            board.writeObjects_.assert_called_once_with(["saved"])
            self.assertEqual(q.CGEventPost.call_count, 4)

    def test_controller(self):
        import app
        import numpy as np

        with patch.object(app.rumps.rumps, "application_support", return_value="/tmp"):
            ui = app.DictationApp(load_settings(), "unused")
        ui.worker = Mock()
        ui.show("Idle")
        ui.key_changed(True)
        ui.key_changed(True)
        ui.key_changed(False)
        ui.key_changed(True)
        self.assertEqual(ui.worker.submit.call_count, 2)
        ui.recorder = Mock()
        ui.recorder.stop.return_value = np.zeros(16000, dtype=np.float32)
        with (patch.object(app, "callAfter", side_effect=lambda f, *a: f(*a)),
              patch.object(app, "transcribe", return_value="hello") as stt,
              patch.object(app, "paste") as paste):
            ui.finish(0.1, False)
            stt.assert_not_called()
            ui.finish(1.0, False)
            paste.assert_called_once_with("hello", direct=False, selection=None)
            paste.side_effect = PermissionError()
            stt.return_value = "manual"
            ui.finish(1.0, False)
            self.assertEqual(ui.history[0], "manual")
            self.assertEqual(ui.title, "Idle")
        for i in range(12):
            ui.remember(str(i))
        self.assertEqual(len(ui.slots), 10)
        self.assertEqual(list(ui.history), [str(i) for i in range(11, 1, -1)])
        ui.recopy(ui.slots[0])
        ui.worker.submit.assert_called_with(ui.copy_entry, "11")


if __name__ == "__main__":
    unittest.main()
