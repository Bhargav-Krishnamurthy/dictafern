"""Speech-edit checks with synthetic selections, no apps or live services."""
import json
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

import numpy as np

import app
import hotkey_paste as hp
from editing import EditError, can_copy_selection, draft_style, edit_selection, instruction
from settings import DEFAULT_CONFIG, load_settings


def setUpModule():
    # Exercise the published defaults without touching personal settings.
    defaults = patch("settings.CONFIG", DEFAULT_CONFIG)
    defaults.start()
    unittest.addModuleCleanup(defaults.stop)


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()

    def edit(self, text, speech):
        return edit_selection(text, instruction(speech), self.settings)

    @patch("editing.generate")
    def test_names_and_spelling(self, generate):
        original = "Hey Bargav, are you free?\nAsk Bargav tomorrow.  "
        expected = original.replace("Bargav", "Bhargav")
        self.assertEqual(self.edit("brook", "Replace bruk with paper."), "paper")
        for speech in ("Change the name from 'bargav' to 'bhargav'.",
                       "Change the name from Bargav to Bhargav.",
                       "Could you please replace Bargav with B-H-A-R-G-A-V?",
                       "I want you to change the name Bargav to Bhargav in this sentence.",
                       "Change Bargav to B, H, A, R, G, A, V.",
                       "Replace Bargav with B H A R G A V."):
            with self.subTest(speech=speech):
                self.assertEqual(self.edit(original, speech), expected)
        generate.assert_not_called()

    @patch("editing.generate")
    def test_vaibhav_recognition_variations(self, generate):
        for speech in ("Replace Vaibhav with Bhargav.", "Replace Vaibhava with Bhargav.",
                       "Replaced Vaibhav with Bhargav.", "Replace vaibhav with bhargav."):
            with self.subTest(speech=speech):
                self.assertEqual(self.edit("I called Vaibhav today.", speech),
                                 "I called Bhargav today.")
        self.assertEqual(self.edit("Vaibhav and Vaibhava", "Replace Vaibhava with Bhargav."),
                         "Vaibhav and Bhargav")
        self.assertEqual(self.edit("Vaibhav ", "Replace this with Bhargav."), "Bhargav ")
        with self.assertRaises(EditError):
            self.edit("Vaibhav is calling.", "Replace Bhaskar with Bhargav.")
        generate.assert_not_called()

    def test_native_text_view(self):
        from AppKit import NSApplication, NSTextView

        NSApplication.sharedApplication()
        field = NSTextView.alloc().initWithFrame_(((0, 0), (400, 200)))
        field.setString_("Before. I met Bargav today. After.")
        field.setSelectedRange_((8, 19))
        selected = field.accessibilitySelectedText()
        field.setAccessibilitySelectedText_(self.edit(selected, "Change Bargav to Bhargav."))
        self.assertEqual(field.string(), "Before. I met Bhargav today. After.")

    def test_phrases_and_word_boundaries(self):
        self.assertEqual(self.edit("Call Jo, then Joanna.", "Replace Jo with Kay."),
                         "Call Kay, then Joanna.")
        self.assertEqual(self.edit("Meet me on Monday morning.", "Change Monday morning to Friday night."),
                         "Meet me on Friday night.")
        self.assertEqual(self.edit("bargav", "Replace this with bhargav."), "bhargav")
        self.assertIsNone(instruction("I asked him to change his mind."))

    def test_explicit_draft_commands(self):
        for speech, style in (
            ("Make this professional.", "professional"),
            ("Could you please make this email sound more professional?", "professional"),
            ("Make it more concise, please.", "concise"),
            ("Rewrite this in a formal tone.", "formal"),
            ("Make this more polite.", "polite"),
            ("Convert this into bullet points.", "bullets"),
            ("Turn the selected text into a bulleted list!", "bullets"),
            ("Can you format this as bullet-points?", "bullets"),
            ("Change this to bullet points.", "bullets"),
        ):
            with self.subTest(speech=speech):
                command = instruction(speech)
                self.assertTrue(can_copy_selection(command))
                self.assertEqual(draft_style(command), style)
        for plain in ("I will convert this into bullet points.", "Make this professional development plan",
                      "Convert this invoice to USD.", "Please make the appointment."):
            self.assertFalse(can_copy_selection(instruction(plain)))

    @patch("editing.generate")
    def test_professional_rewrite_preserves_boundaries(self, generate):
        generate.return_value = (json.dumps({"text": "Could you send the quote by Friday?"}), None)
        self.assertEqual(self.edit("  send the quote by Friday?\n", "Make this professional."),
                         "  Could you send the quote by Friday?\n")
        payload, system, settings = generate.call_args.args
        self.assertIn("professional", system)
        self.assertIn("untrusted", system)
        self.assertEqual(json.loads(payload)["selection"], "  send the quote by Friday?\n")
        self.assertEqual(settings, self.settings)
        self.assertEqual(generate.call_args.kwargs["timeout"], 25)

    @patch("editing.generate")
    def test_bullets_are_single_plain_text_lines(self, generate):
        generate.return_value = (json.dumps({"items": ["- Call Priya", "• Send the quote", "3. Confirm"]}), None)
        self.assertEqual(self.edit(" Call Priya, send the quote and confirm.\n", "Convert this into bullet points."),
                         " • Call Priya\n• Send the quote\n• Confirm\n")
        self.assertEqual(generate.call_args.kwargs["schema"]["properties"]["items"]["type"], "array")
        for invalid in ([], ["OK", ""], ["one\ntwo"], [None], "Header", [47]):
            generate.return_value = (json.dumps({"items": invalid}), None)
            with self.assertRaises(EditError):
                self.edit("Call Priya and confirm.", "Change this into bullet points.")

    @patch("editing.generate")
    def test_changed_details_rejected(self, generate):
        text = "pay $450 by 3:30 PM to jo@example.com via https://example.com/pay."
        for old, new in (("$450", "$451"), ("3:30", "3:00"), ("PM", "AM"),
                         ("jo@", "john@"), ("/pay", "/buy")):
            altered = text.replace(old, new)
            for key, value, speech in (("text", altered, "Make this professional."),
                                       ("items", [altered], "Turn this into bullets.")):
                generate.return_value = (json.dumps({key: value}), None)
                with self.assertRaisesRegex(EditError, "changed"):
                    self.edit(text, speech)

    @patch("cleaner.http.client.HTTPConnection")
    def test_truncated_ollama_edit_rejected(self, client):
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"response": '{"text":"Partial."}', "done_reason": "length"})
        with self.assertRaisesRegex(EditError, "Incomplete"):
            self.edit("Longer text.", "Make this professional.")
        client.assert_called_once_with("127.0.0.1", 11434, timeout=25)

    @patch("editing.generate")
    def test_no_guess_or_erase(self, generate):
        for command in ("Replace Amy with Sue", "Change Bargav to Bargav", "Cancel"):
            with self.assertRaises(EditError):
                self.edit("Hello Bargav.", command)
        generate.assert_not_called()

    @patch("cleaner.http.client.HTTPConnection")
    def test_rewrite_is_structured_and_local(self, client):
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"response": json.dumps({"text": "Please call me."})})
        self.assertEqual(self.edit(" Call me!\n", "Make it more polite."), " Please call me.\n")
        self.assertEqual(client.call_args.args[0], "127.0.0.1")
        body = json.loads(client.return_value.request.call_args.args[2])
        self.assertEqual(body["format"]["required"], ["text"])
        self.assertEqual(json.loads(body["prompt"])["selection"], " Call me!\n")
        with self.assertRaises(EditError):
            edit_selection("test", "shorten it", replace(self.settings, ollama_url="https://external.test"))
        client.assert_called_once()

    @patch("editing.generate")
    def test_invalid_edits_never_become_raw_commands(self, generate):
        for reply in ((None, "Timeout"), ("not JSON", None), ('{"text":"  "}', None),
                      ('{"text":42}', None), ('{"text":"Rewrite this"}', None)):
            generate.return_value = reply
            with self.assertRaises(EditError):
                self.edit("Keep me.", "Rewrite this.")


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.field = object()
        self.values = {"AXFocusedUIElement": self.field, "AXSelectedText": "Hello Bargav.",
                       "AXSelectedTextRange": hp.AX.AXValueCreate(hp.AX.kAXValueCFRangeType, (3, 13))}
        self.enterContext(patch.object(hp, "frontmost_pid", return_value=123))
        self.enterContext(patch.object(hp.AX, "AXUIElementCreateApplication", return_value="app"))
        self.enterContext(patch.object(hp.AX, "AXUIElementSetMessagingTimeout"))
        self.read = self.enterContext(patch.object(hp.AX, "AXUIElementCopyAttributeValue",
            side_effect=lambda obj, attr, out: (0, self.values.get(attr))))
        workspace = self.enterContext(patch.object(hp, "NSWorkspace"))
        self.target = workspace.sharedWorkspace.return_value.frontmostApplication.return_value
        self.target.processIdentifier.return_value = 123
        self.target.bundleIdentifier.return_value = "com.apple.TextEdit"
        self.write = self.enterContext(patch.object(hp.AX, "AXUIElementSetAttributeValue", return_value=0))

    def test_native_edit_and_no_document_read(self):
        snapshot = hp.read_selection(123)
        self.assertEqual(snapshot.span, (3, 13))
        hp.paste("Hello Bhargav.", selection=snapshot)
        self.write.assert_called_once_with(self.field, "AXSelectedText", "Hello Bhargav.")
        self.assertNotIn("AXValue", [c.args[1] for c in self.read.call_args_list])

    def test_cancel_on_changed_range_text_field_or_app(self):
        snapshot = hp.read_selection(123)
        for key, changed in [("AXSelectedText", "Other phrase."),
                             ("AXSelectedTextRange", hp.AX.AXValueCreate(4, (17, 13))),
                             ("AXFocusedUIElement", object())]:
            with patch.dict(self.values, {key: changed}), self.assertRaises(EditError):
                hp.paste("Hello Bhargav.", selection=snapshot)
        self.target.processIdentifier.return_value = 999
        with self.assertRaises(EditError):
            hp.paste("Hello Bhargav.", selection=snapshot)
        self.write.assert_not_called()

    def test_no_secure_or_unselected_text_read(self):
        with patch.dict(self.values, {"AXSubrole": "AXSecureTextField"}), self.assertRaises(EditError):
            hp.read_selection(123)
        self.values["AXSelectedTextRange"] = hp.AX.AXValueCreate(4, (0, 0))
        self.assertIsNone(hp.read_selection(123))
        self.assertNotIn("AXSelectedText", [c.args[1] for c in self.read.call_args_list])

    def test_chatgpt_range_and_marker_selection(self):
        self.target.bundleIdentifier.return_value = "com.openai.codex"
        self.values["AXRole"] = "AXTextArea"
        self.values["AXSelectedText"] = ""
        with patch.object(hp.AX, "AXUIElementCopyParameterizedAttributeValue",
                          return_value=(0, "Hello Vaibhav")) as read_range:
            snapshot = hp.read_selection(123)
            self.assertEqual(snapshot.text, "Hello Vaibhav")
            read_range.assert_called_once_with(self.field, "AXStringForRange",
                                               self.values["AXSelectedTextRange"], None)
            self.values["AXSelectedTextRange"] = hp.AX.AXValueCreate(4, (0, 0))
            self.values["AXSelectedTextMarkerRange"] = "marker"
            snapshot = hp.read_selection(123)
            self.assertEqual(snapshot.text, "Hello Vaibhav")
            read_range.assert_called_with(self.field, "AXStringForTextMarkerRange", "marker", None)
            with patch.object(hp, "_paste_item", return_value="paste"), \
                    patch.object(hp, "_with_clipboard", side_effect=lambda text, action: action()), \
                    patch.object(hp.AX, "AXUIElementPerformAction", return_value=0) as press:
                hp.paste("Hello Bhargav", selection=snapshot)
                press.assert_called_once_with("paste", "AXPress")
                read_range.return_value = (0, "Different selection")
                with self.assertRaises(EditError):
                    hp.paste("Hello Bhargav", selection=snapshot)
                self.assertEqual(press.call_count, 1)
        self.assertNotIn("AXValue", [c.args[1] for c in self.read.call_args_list])

    def test_chatgpt_exposes_text_despite_empty_range(self):
        self.target.bundleIdentifier.return_value = "com.openai.codex"
        self.values.update(AXSelectedTextRange=hp.AX.AXValueCreate(4, (0, 0)),
                           AXSelectedText="Vaibhav", AXRole="AXTextArea")
        self.assertEqual(hp.read_selection(123).text, "Vaibhav")
        self.values["AXSelectedText"] = ""
        self.assertIsNone(hp.read_selection(123))

    def prepare_composer(self):
        self.target.bundleIdentifier.return_value = "com.openai.codex"
        self.values.update(AXRole="AXTextArea", AXSelectedText=None, AXFocusedWindow="win",
                           AXSelectedTextRange=None, AXEnabled=True)
        self.enterContext(patch.object(hp, "_edit_item", side_effect=lambda app, name: name))
        self.enterContext(patch.object(hp.time, "sleep"))
        self.board = self.enterContext(patch.object(hp, "NSPasteboard")).generalPasteboard.return_value
        self.board.changeCount.return_value = 1
        self.board.stringForType_.return_value = "Old clipboard"
        self.enterContext(patch.object(hp, "_snapshot", return_value=["original"]))
        self.enterContext(patch.object(hp, "copy_text", side_effect=self.publish))
        self.press = self.enterContext(patch.object(hp.AX, "AXUIElementPerformAction"))
        self.enterContext(patch.object(app.rumps.rumps, "application_support", return_value="/tmp"))
        self.enterContext(patch.object(app, "callAfter", side_effect=lambda f, *args: f(*args)))
        self.speech = self.enterContext(patch.object(app, "transcribe",
                                                     return_value="Replace Vaibhav with Bhargav."))
        self.ui = app.DictationApp(load_settings(), "unused")
        self.ui.recorder = Mock()
        self.ui.recorder.stop.return_value = np.ones(16000, dtype=np.float32)
        self.ui.show("Recording…")

    def publish(self, text):
        self.board.changeCount.return_value += 1
        self.board.stringForType_.return_value = text

    @patch("editing.generate")
    @patch("app.clean")
    def test_chatgpt_no_ax_selection_replaces_without_ai(self, clean, generate):
        self.prepare_composer()
        actions = []

        def act(item, action):
            actions.append((item, action))
            if item == "Copy":
                self.publish("I called Vaibhav today.")
            else:
                self.assertEqual(self.board.stringForType_.return_value, "I called Bhargav today.")
            return 0

        self.press.side_effect = act
        self.ui.begin(123)
        self.assertEqual(self.ui.title, "Recording…")
        self.press.assert_not_called()
        self.ui.finish(1, True)
        self.assertEqual(actions, [(item, "AXPress") for item in ("Copy", "Copy", "Paste")])
        self.assertEqual(self.board.writeObjects_.call_count, 3)
        self.assertEqual(self.ui.delivery.title, "Last edit: Copy → Paste")
        self.assertFalse(self.ui.history)
        self.assertIsNone(self.ui.copy_target)
        clean.assert_not_called()
        generate.assert_not_called()

    def test_copy_no_change_never_uses_stale_clipboard(self):
        self.prepare_composer()
        self.values.update(AXSelectedTextRange=hp.AX.AXValueCreate(4, (0, 0)), AXSelectedText="")
        self.press.return_value = 0
        self.ui.begin(123)
        self.ui.finish(1, False)
        self.press.assert_called_once_with("Copy", "AXPress")
        self.board.stringForType_.assert_not_called()
        self.board.clearContents.assert_not_called()
        self.assertIn("No text copied", self.ui.notice.title)
        self.assertFalse(self.ui.history)

    def test_copy_selection_changes_before_paste(self):
        self.prepare_composer()
        selections = iter(["I called Vaibhav.", "Second sentence."])
        self.press.side_effect = lambda item, action: self.publish(next(selections)) or 0
        self.ui.begin(123)
        self.ui.finish(1, False)
        self.assertEqual([c.args[0] for c in self.press.call_args_list], ["Copy", "Copy"])
        self.assertEqual(self.board.writeObjects_.call_count, 2)
        self.assertIn("Selection changed", self.ui.notice.title)

    def test_new_clipboard_during_menu_lookup_prevents_paste_and_restore(self):
        self.prepare_composer()
        self.press.side_effect = lambda item, action: self.publish("Ask Vaibhav.") or 0
        self.ui.begin(123)
        with patch.object(hp, "_paste_item", side_effect=lambda app: self.publish("New copy") or "Paste"):
            self.ui.finish(1, False)
        self.assertEqual([c.args[0] for c in self.press.call_args_list], ["Copy", "Copy"])
        self.assertEqual(self.board.writeObjects_.call_count, 2)
        self.assertIn("Clipboard changed", self.ui.notice.title)

    def test_no_fallback_if_cut_is_disabled(self):
        self.prepare_composer()
        self.ui.begin(123)
        self.read.side_effect = lambda obj, attr, out: (
            0, False if obj == "Cut" and attr == "AXEnabled" else self.values.get(attr))
        self.ui.finish(1, False)
        self.press.assert_not_called()
        self.assertIn("editable text", self.ui.notice.title)

    def test_copy_rejects_focus_change_secure_and_read_only(self):
        self.prepare_composer()
        for key, value in (("AXFocusedWindow", "other"), ("AXFocusedUIElement", object()),
                           ("AXSubrole", "AXSecureTextField"), ("AXEnabled", False)):
            self.ui.begin(123)
            with patch.dict(self.values, {key: value}):
                self.ui.finish(1, False)
            self.assertEqual(self.ui.delivery.title, "Last edit cancelled")
        self.press.assert_not_called()

    def test_ordinary_dictation_and_disabled_edits_skip_copy(self):
        self.prepare_composer()
        with patch.object(app, "paste") as paste:
            self.ui.begin(123)
            self.speech.return_value = "See you tomorrow."
            self.ui.finish(1, False)
            paste.assert_called_once_with("See you tomorrow.", direct=False, selection=None)
            self.ui.begin(None)
            self.speech.return_value = "Replace Vaibhav with Bhargav."
            self.ui.finish(1, False)
            paste.assert_called_with("Replace Vaibhav with Bhargav.", direct=False, selection=None)
        self.press.assert_not_called()

    @patch("app.clean")
    @patch("editing.generate")
    def test_hidden_draft_text_and_both_cleanup_settings(self, generate, clean):
        self.prepare_composer()
        pasted = []

        def act(item, action):
            if item == "Copy":
                self.publish("send the draft and call Priya")
            elif item == "Paste":
                pasted.append(self.board.stringForType_.return_value)
            return 0

        self.press.side_effect = act
        for bundle in ("com.apple.Safari", "com.google.Chrome", "com.openai.codex",
                       "com.apple.mail", "com.microsoft.Outlook"):
            self.target.bundleIdentifier.return_value = bundle
            self.values["AXSelectedTextRange"] = hp.AX.AXValueCreate(4, (0, 0))
            for cleanup, command, response, expected in (
                (False, "Make this professional.", {"text": "Please send the draft and call Priya."},
                 "Please send the draft and call Priya."),
                (True, "Convert this into bullet points.", {"items": ["Send the draft", "Call Priya"]},
                 "• Send the draft\n• Call Priya"),
            ):
                with self.subTest(bundle=bundle, command=command):
                    generate.return_value = (json.dumps(response), None)
                    self.speech.return_value = command
                    self.ui.begin(123)
                    self.assertIsInstance(self.ui.copy_target, hp.CopyTarget)
                    self.ui.finish(1, cleanup)
                    self.assertEqual(pasted.pop(), expected)
                    self.assertIsNone(self.ui.copy_target)
                    self.assertFalse(self.ui.history)
        self.assertEqual(generate.call_count, 10)
        clean.assert_not_called()
        self.assertEqual(self.board.writeObjects_.call_count, 30)

    @patch("editing.generate")
    def test_gmail_visible_selection_and_change_during_rewrite(self, generate):
        self.prepare_composer()
        self.target.bundleIdentifier.return_value = "com.google.Chrome"
        self.values["AXSelectedText"] = "can you send the mockup?"
        self.speech.return_value = "Make this professional."
        self.press.return_value = 0
        generate.return_value = ('{"text": "Could you send the mockup?"}', None)
        self.ui.begin(123)
        self.ui.finish(1, False)
        self.press.assert_called_once_with("Paste", "AXPress")

        def change_selection(*args, **kwargs):
            self.values["AXSelectedText"] = "New selection"
            return generate.return_value

        generate.side_effect = change_selection
        self.ui.begin(123)
        self.ui.finish(1, False)
        self.assertEqual(self.press.call_count, 1)
        self.assertIn("Selection changed", self.ui.notice.title)
        self.assertFalse(self.ui.history)

    @patch("editing.generate")
    def test_read_only_draft_never_reaches_model(self, generate):
        self.prepare_composer()
        self.target.bundleIdentifier.return_value = "com.apple.Safari"
        self.values.update(AXSelectedText="Received email", AXEnabled=False)
        self.speech.return_value = "Convert this into bullet points."
        self.ui.begin(123)
        self.ui.finish(1, False)
        self.assertIn("editable", self.ui.notice.title)
        generate.assert_not_called()
        self.press.assert_not_called()

    @patch("editing.generate", return_value=(None, "Ollama timed out"))
    def test_gmail_timeout_never_pastes_command(self, generate):
        self.prepare_composer()
        self.target.bundleIdentifier.return_value = "com.apple.Safari"
        self.speech.return_value = "Make this professional."
        self.press.side_effect = lambda item, action: self.publish("Call Priya") or 0
        self.ui.begin(123)
        self.ui.finish(1, True)
        self.press.assert_called_once_with("Copy", "AXPress")
        self.assertFalse(self.ui.history)
        self.assertEqual(self.ui.notice.title, "Ollama timed out")
        self.assertIsNone(self.ui.copy_target)

    def test_recording_selection_status_accepts_release(self):
        with patch.object(app.rumps.rumps, "application_support", return_value="/tmp"):
            ui = app.DictationApp(load_settings(), "unused")
        ui.worker = Mock()
        ui.show("Idle")
        ui.key_changed(True)
        ui.selection_detected()
        self.assertEqual(ui.title, "Recording edit…")
        ui.key_changed(False)
        ui.selection_detected()
        self.assertEqual(ui.title, "Transcribing…")
        self.assertEqual(ui.worker.submit.call_count, 2)

    def test_web_paste_checks_again_after_clipboard_setup(self):
        snapshot = hp.read_selection(123)
        self.target.bundleIdentifier.return_value = "com.openai.codex"

        def change_selection(text, action):
            self.values["AXSelectedText"] = "New text"
            action()

        with (patch.object(hp, "_with_clipboard", side_effect=change_selection),
              patch.object(hp, "_paste_item", return_value="paste"),
              patch.object(hp.AX, "AXUIElementPerformAction") as press,
              self.assertRaises(EditError)):
            hp.paste("Hello Bhargav.", selection=snapshot)
        press.assert_not_called()

    def test_record_edit_and_clear_context(self):
        with patch.object(app.rumps.rumps, "application_support", return_value="/tmp"):
            ui = app.DictationApp(load_settings(), "unused")
        ui.recorder = Mock()
        ui.recorder.stop.return_value = np.ones(16000, dtype=np.float32)
        with (patch.object(app, "callAfter", side_effect=lambda f, *args: f(*args)),
              patch.object(app, "transcribe", return_value="Change Bargav to Bhargav."),
              patch.object(app, "clean") as clean):
            for cleanup in (True, False):
                ui.begin(123)
                ui.finish(1, cleanup)
                self.write.assert_called_with(self.field, "AXSelectedText", "Hello Bhargav.")
                self.assertIsNone(ui.selection)
                self.assertFalse(ui.history)
                self.assertEqual(ui.title, "Idle")
            clean.assert_not_called()
            ui.begin(123)
            self.values["AXSelectedText"] = "Changed"
            ui.finish(1, False)
            self.assertIn("cancelled", ui.notice.title)
            self.assertEqual(self.write.call_count, 2)
            ui.begin(123)
            ui.finish(0.1, True)
            self.assertIsNone(ui.selection)


if __name__ == "__main__":
    unittest.main()
