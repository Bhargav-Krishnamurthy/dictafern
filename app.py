"""DictaFern menu bar controller. UI and hotkey state belong to the main thread."""
import subprocess
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import objc
import rumps
from PyObjCTools.AppHelper import callAfter

from audio import DEVICE_HELP, MIC_HELP, RATE, Recorder, check_microphone
from cleaner import clean
from editing import EditError, can_copy_selection, draft_style, edit_selection, instruction
from hotkey_paste import (CopyTarget, Hotkey, Selection, copy_text, frontmost_pid,
                          paste, read_selection, request_permissions)
from settings import CONFIG, load_settings
from transcriber import model_path, transcribe


class DictationApp(rumps.App):
    def __init__(self, settings, path):
        super().__init__("DictaFern", title="Starting…", quit_button=None)
        self.settings = settings
        self.path = path
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.closing = Event()
        self.recorder = Recorder()
        self.hotkey = Hotkey(settings.hotkey, self.key_changed)
        self.history = deque(maxlen=10)
        self.status = rumps.MenuItem("Starting…")
        self.cleanup = rumps.MenuItem("AI Cleanup (Ollama)", callback=self.toggle)
        self.cleanup.state = settings.cleanup_enabled
        self.voice_edits = rumps.MenuItem("Edit Selected Text by Voice", callback=self.toggle)
        self.voice_edits.state = True
        self.selection = None
        self.copy_target = None
        self.selection_error = None
        self.direct = rumps.MenuItem("Force Direct Insertion", callback=self.toggle)
        self.delivery = rumps.MenuItem("No dictations yet")
        self.recent = rumps.MenuItem("Recent Dictations")
        self.slots = [rumps.MenuItem("No dictations yet")]
        self.recent.add(self.slots[0])
        self.retry = rumps.MenuItem("Retry Permissions", callback=self.connect)
        self.permissions = rumps.MenuItem("Open Hotkey Settings", callback=self.open_permissions)
        self.pane = "ListenEvent"
        self.notice = rumps.MenuItem("Hold " + settings.hotkey.replace("_", " ").title() + " to dictate")
        self.menu = [self.status, self.notice, self.delivery, self.retry, self.permissions,
                     None, self.cleanup, self.voice_edits, self.direct, self.recent,
                     rumps.MenuItem("Open Config (config.json)", callback=self.open_config),
                     None, rumps.MenuItem("Quit", callback=self.quit)]

    def show(self, state):
        if not self.closing.is_set():
            self.title = self.status.title = state

    def open_permissions(self, sender):
        subprocess.Popen(["/usr/bin/open",
                          f"x-apple.systempreferences:com.apple.preference.security?Privacy_{self.pane}"])

    def connect(self, sender=None):
        if self.closing.is_set() or self.title not in ("Starting…", "Allow Hotkey", "Idle", "Check Microphone"):
            return
        if self.title == "Check Microphone":
            self.show("Starting…")
            self.worker.submit(self.prepare)
            return
        try:
            allowed = request_permissions() if self.hotkey.tap else self.hotkey.start()
        except PermissionError as error:
            self.show("Allow Hotkey")
            self.notice.title = "If already enabled, remove and re-add DictaFern"
            self.pane = "ListenEvent"
            self.permissions.title = "Open Input Monitoring"
            print(f"{error} Then choose Retry Permissions.", file=sys.stderr)
            return
        self.pane = "Accessibility"
        self.notice.title = "Hold " + self.settings.hotkey.replace("_", " ").title() + " to dictate"
        self.permissions.title = "Open Paste Settings"
        if allowed:
            self.retry.title = "Hotkey and paste allowed"
            self.retry.set_callback(None)
        else:
            self.retry.title = "Check Paste Permission"
            print("Using app-specific text insertion. Keep the destination field focused.", file=sys.stderr)
        if self.title != "Idle":
            self.show("Starting…")
            self.worker.submit(self.prepare)

    def prepare(self):
        with objc.autorelease_pool():
            try:
                check_microphone()
            except Exception as error:
                print(f"{error} {MIC_HELP}", file=sys.stderr)
                callAfter(self.mic_blocked)
            else:
                callAfter(self.mic_ready)

    def mic_blocked(self):
        self.show("Check Microphone")
        self.notice.title = "Enable microphone access, then retry"
        self.pane = "Microphone"
        self.permissions.title = "Open Microphone Settings"
        self.retry.title = "Retry Permissions"
        self.retry.set_callback(self.connect)

    def mic_ready(self):
        self.show("Idle")
        if self.pane == "Microphone":
            self.connect()

    def key_changed(self, down):
        if self.closing.is_set():
            return
        if down and self.title == "Idle":
            self.notice.title = "Hold " + self.settings.hotkey.replace("_", " ").title() + " to dictate"
            self.started = time.monotonic()
            self.show("Recording…")
            pid = frontmost_pid() if self.voice_edits.state else None
            self.worker.submit(self.begin, pid)
        elif not down and self.title in ("Recording…", "Recording edit…"):
            duration = time.monotonic() - self.started
            self.show("Transcribing…")
            self.worker.submit(self.finish, duration, bool(self.cleanup.state), bool(self.direct.state))

    def begin(self, pid):
        self.selection = self.copy_target = self.selection_error = None
        try:
            self.recorder.start()
        except Exception as error:
            print(f"Microphone failed: {error}. {DEVICE_HELP}", file=sys.stderr)
            callAfter(self.start_failed)
            return
        if pid:
            # Start audio first. Accessibility calls must stay off the event tap.
            with objc.autorelease_pool():
                try:
                    selected = read_selection(pid, allow_copy=True)
                    if isinstance(selected, CopyTarget):
                        self.copy_target = selected
                    elif selected:
                        self.selection = selected
                        callAfter(self.selection_detected)
                except EditError as error:
                    self.selection_error = str(error)
                except Exception:
                    self.selection_error = "Could not inspect this selection"

    def selection_detected(self):
        if self.title == "Recording…":
            self.show("Recording edit…")
            self.notice.title = "Selection detected — say an edit"

    def apply_edit(self, command, direct):
        if self.selection_error:
            raise EditError(self.selection_error)
        style = draft_style(command)
        callAfter(self.show, "Making bullets…" if style == "bullets" else "Editing…")
        if self.copy_target:
            if direct:
                raise EditError("Turn off Force Direct Insertion for this editor")
            target = self.copy_target
            selection = Selection(target.pid, target.field, target.span,
                                  target.selected_text(), target)
        else:
            selection = self.selection
            selection.verify()
            if style:
                selection.check_draft()
        replacement = edit_selection(selection.text, command, self.settings)
        if self.closing.is_set():
            return
        method = paste(replacement, direct=direct, selection=selection)
        callAfter(setattr, self.delivery, "title", f"Last edit: {method}")
        message = "Review the revised draft before sending" if style else "Edit sent to the selected field"
        callAfter(setattr, self.notice, "title", message)

    def start_failed(self):
        # If release already queued finish(), it owns the transition to Idle.
        self.notice.title = "Check Sound → Input and try again"
        if self.title == "Recording…":
            self.show("Idle")

    def finish(self, duration, cleanup, direct=False):
        with objc.autorelease_pool():
            try:
                samples = self.recorder.stop()
                if (self.closing.is_set() or not samples.size or
                        min(duration, samples.size / RATE) < self.settings.min_duration):
                    return
                text = transcribe(samples, self.path)
                if not text:
                    callAfter(setattr, self.notice, "title", "No speech detected")
                    return
                if self.closing.is_set():
                    return
                command = instruction(text)
                if command and (self.selection or self.selection_error or
                                (self.copy_target and can_copy_selection(command))):
                    try:
                        self.apply_edit(command, direct)
                    except (EditError, PermissionError) as error:
                        callAfter(setattr, self.notice, "title", str(error))
                        callAfter(setattr, self.delivery, "title", "Last edit cancelled")
                    except Exception:
                        callAfter(setattr, self.notice, "title", "Edit failed — check the selected field")
                    return
                if cleanup:
                    callAfter(self.show, "Cleaning…")
                    text, warning = clean(text, self.settings)
                    if warning:
                        print(f"{warning}. Using raw text.", file=sys.stderr)
                        callAfter(setattr, self.notice, "title", "Ollama unavailable — using raw text")
                if not self.closing.is_set():
                    callAfter(self.remember, text)
                    callAfter(self.show, "Pasting…")
                    try:
                        method = paste(text, direct=direct, selection=self.selection)
                        callAfter(setattr, self.delivery, "title", f"Last method: {method}")
                    except (PermissionError, EditError) as error:
                        callAfter(self.paste_blocked, str(error))
                    except Exception:
                        callAfter(self.paste_blocked, "Clipboard unavailable")
            except Exception as error:
                print(f"Dictation failed: {error}", file=sys.stderr)
                callAfter(setattr, self.notice, "title", "Dictation failed — check input and model")
            finally:
                self.selection = self.copy_target = self.selection_error = None
                callAfter(self.show, "Idle")

    def paste_blocked(self, reason):
        self.delivery.title = reason or "Paste unavailable"
        self.retry.title = "Check Paste Permission"
        self.retry.set_callback(self.connect)
        self.notice.title = "Paste blocked — copy from Recent Dictations"

    def remember(self, text):
        self.history.appendleft(text)
        # rumps retains registered callbacks. Reuse at most ten menu items.
        if len(self.history) > len(self.slots):
            item = rumps.MenuItem(str(len(self.history)))
            self.slots.append(item)
            self.recent.add(item)
        for index, entry in enumerate(self.history, 1):
            label = " ".join(entry.split())
            if len(label) > 64:
                label = label[:63] + "…"
            item = self.slots[index - 1]
            item.title = f"{index}. {label}"
            item.set_callback(self.recopy)

    def recopy(self, sender):
        text = self.history[self.slots.index(sender)]
        self.worker.submit(self.copy_entry, text)

    @staticmethod
    def copy_entry(text):
        try:
            copy_text(text)
        except Exception as error:
            print(f"Copy failed: {error}", file=sys.stderr)

    def toggle(self, sender):
        sender.state = not sender.state

    def open_config(self, sender):
        subprocess.Popen(["/usr/bin/open", "-t", str(CONFIG)])

    def quit(self, sender):
        self.closing.set()
        self.hotkey.stop()
        self.title = "Quitting…"
        self.worker.submit(self.shutdown)

    def shutdown(self):
        try:
            self.recorder.stop()
        finally:
            callAfter(rumps.quit_application)


def main():
    try:
        settings = load_settings()
        app = DictationApp(settings, model_path(settings.whisper_model))
        callAfter(app.connect)
        app.run()
    except (OSError, ValueError, TypeError, RuntimeError) as error:
        if getattr(sys, "dictation_bundle", False):
            raise
        sys.exit(f"DictaFern: {error}")


if __name__ == "__main__":
    main()
