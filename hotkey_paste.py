"""Observe modifier transitions only and deliver text to the focused editor."""
from dataclasses import dataclass
import subprocess
import time

import ApplicationServices as AX
import Quartz as Q
from AppKit import NSWorkspace, NSPasteboard, NSPasteboardItem, NSPasteboardTypeString
from Foundation import NSData

from editing import EditError

_CHATGPT = ("com.openai.codex", "com.openai.chat")
_BROWSERS = ("com.apple.safari", "com.google.chrome", "org.mozilla.firefox",
             "com.microsoft.edgemac", "com.brave.browser", "company.thebrowser.browser")
_MAIL = ("com.apple.mail", "com.microsoft.outlook")

# macOS virtual key code and side-specific NX_DEVICE* flag.
MODIFIERS = {
    "right_option": (61, 0x40), "left_option": (58, 0x20),
    "right_control": (62, 0x2000), "left_control": (59, 0x01),
    "right_shift": (60, 0x04), "left_shift": (56, 0x02),
    "right_command": (54, 0x10), "left_command": (55, 0x08),
}
LISTEN_HELP = (
    "The hotkey needs permission. In System Settings → Privacy & Security "
    "→ Input Monitoring, enable DictaFern or the launcher running it."
)


def request_permissions():
    # Ask once per attempt, one dialog at a time. macOS can defer approval.
    if not Q.CGPreflightListenEventAccess() and not Q.CGRequestListenEventAccess():
        raise PermissionError(LISTEN_HELP)
    return bool(Q.CGPreflightPostEventAccess() or Q.CGRequestPostEventAccess())


class Hotkey:
    def __init__(self, name, on_change):
        if name not in MODIFIERS:
            raise ValueError(f"Choose a hotkey from {', '.join(MODIFIERS)}")
        self.code, self.flag = MODIFIERS[name]
        self.on_change = on_change
        self.held = False
        self.tap = None

    def start(self):
        paste_allowed = request_permissions()
        self.tap = Q.CGEventTapCreate(
            Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionListenOnly,
            1 << Q.kCGEventFlagsChanged, self._event, None,
        )
        if not self.tap:
            raise PermissionError(LISTEN_HELP)
        self.source = Q.CFMachPortCreateRunLoopSource(None, self.tap, 0)
        Q.CFRunLoopAddSource(Q.CFRunLoopGetMain(), self.source, Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(self.tap, True)
        return paste_allowed

    def stop(self):
        if self.tap:
            Q.CGEventTapEnable(self.tap, False)
            Q.CFRunLoopRemoveSource(Q.CFRunLoopGetMain(), self.source, Q.kCFRunLoopCommonModes)
            Q.CFMachPortInvalidate(self.tap)
            self.tap = None

    def _event(self, proxy, kind, event, context):
        if kind in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
            Q.CGEventTapEnable(self.tap, True)
            down = False
        elif (kind == Q.kCGEventFlagsChanged and
              Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode) == self.code):
            down = bool(Q.CGEventGetFlags(event) & self.flag)
        else:
            return event
        if down != self.held:
            self.held = down
            self.on_change(down)
        return event


def copy_text(text):
    subprocess.run(["/usr/bin/pbcopy"], input=text.encode("utf-8"), check=True,
                   env={"LANG": "en_US.UTF-8"}, timeout=3)


def _snapshot(board):
    items = []
    for original in board.pasteboardItems() or ():
        item = NSPasteboardItem.alloc().init()
        for kind in original.types():
            data = original.dataForType_(kind)
            if data is None or not item.setData_forType_(NSData.dataWithData_(data), kind):
                raise RuntimeError("Cannot preserve this clipboard. Use Recent Dictations.")
        items.append(item)
    return items


def _attribute(element, name):
    error, value = AX.AXUIElementCopyAttributeValue(element, name, None)
    return None if error else value


@dataclass(frozen=True, repr=False)
class CopyTarget:
    """A draft editor exposed a focus target but no usable selection via AX."""
    pid: int
    field: object
    window: object
    span: tuple | None

    def verify_focus(self):
        if frontmost_pid() != self.pid:
            raise EditError("Focus changed — edit cancelled")
        app = AX.AXUIElementCreateApplication(self.pid)
        AX.AXUIElementSetMessagingTimeout(app, 0.35)
        field = _attribute(app, AX.kAXFocusedUIElementAttribute)
        if (field != self.field or
                _attribute(app, AX.kAXFocusedWindowAttribute) != self.window):
            raise EditError("Draft field changed — edit cancelled")
        if field is not None:
            _check_field(field)
            if self.span and _range(field)[1] != self.span:
                raise EditError("Selection changed — edit cancelled")
        return app

    def selected_text(self):
        app = self.verify_focus()
        item = _edit_item(app, "Copy")
        if item is None or not _attribute(item, AX.kAXEnabledAttribute):
            raise EditError("Highlight text in the draft, then try again")
        _require_editable(app)
        board = NSPasteboard.generalPasteboard()
        before = board.changeCount()
        saved = _snapshot(board)
        self.verify_focus()
        if board.changeCount() != before:
            raise EditError("Clipboard changed — edit cancelled")
        if AX.AXUIElementPerformAction(item, AX.kAXPressAction):
            raise EditError("Could not copy the selection")
        # A web editor may return before the renderer writes the text.
        for _ in range(50):
            time.sleep(0.01)
            copied = board.changeCount()
            if copied != before:
                break
        else:
            raise EditError("No text copied — highlight text in the draft")
        try:
            text = board.stringForType_(NSPasteboardTypeString)
            if not text or not text.strip() or len(text) > 16000:
                raise EditError("Select a short passage of editable text")
            self.verify_focus()
            if board.changeCount() != copied:
                raise EditError("Clipboard changed — edit cancelled")
            return str(text)
        finally:
            _restore(board, saved, copied)


@dataclass(frozen=True, repr=False)
class Selection:
    pid: int
    field: object
    span: tuple | None
    text: str
    copy_target: CopyTarget | None = None

    def verify(self):
        if self.copy_target:
            if self.copy_target.selected_text() != self.text:
                raise EditError("Selection changed — edit cancelled")
            return
        if read_selection(self.pid) != self:
            raise EditError("Selection changed — edit cancelled")

    def check_draft(self):
        """Don't rewrite a highlighted message in the reader or a read-only webpage."""
        target = NSWorkspace.sharedWorkspace().frontmostApplication()
        if target is None or target.processIdentifier() != self.pid:
            raise EditError("Focus changed — edit cancelled")
        bundle = (target.bundleIdentifier() or "").lower()
        if bundle.startswith(_BROWSERS) or bundle in _MAIL + _CHATGPT:
            _require_editable(AX.AXUIElementCreateApplication(self.pid))


def frontmost_pid():
    target = NSWorkspace.sharedWorkspace().frontmostApplication()
    return target.processIdentifier() if target else None


def _selection_string(field, attribute, value):
    error, text = AX.AXUIElementCopyParameterizedAttributeValue(field, attribute, value, None)
    return text if not error and isinstance(text, str) else None


def _editor_field(app, chatgpt):
    field = _attribute(app, AX.kAXFocusedUIElementAttribute)
    if chatgpt and (field is None or _attribute(field, AX.kAXRoleAttribute)
                    in ("AXWindow", "AXGroup", "AXWebArea", "AXApplication")):
        # Electron can expose only the shell until accessibility is requested.
        if not _attribute(app, "AXManualAccessibility"):
            if AX.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True) == 0:
                time.sleep(0.05)
                field = _attribute(app, AX.kAXFocusedUIElementAttribute)
    return field


def _check_field(field):
    if _attribute(field, AX.kAXSubroleAttribute) == AX.kAXSecureTextFieldSubrole:
        raise EditError("Secure field — editing disabled")
    ranges = _attribute(field, AX.kAXSelectedTextRangesAttribute)
    if ranges is not None and len(ranges) > 1:
        raise EditError("Select a single passage")


def _range(field):
    value = _attribute(field, AX.kAXSelectedTextRangeAttribute)
    if value is None:
        return None, None
    try:
        valid, span = AX.AXValueGetValue(value, AX.kAXValueCFRangeType, None)
    except (TypeError, ValueError):
        return value, None
    if not valid or span[0] < 0 or span[1] < 0:
        return value, None
    return value, tuple(span)


def read_selection(pid, *, allow_copy=False):
    """Read only highlights. Defer Copy until an explicit edit command."""
    if not pid or frontmost_pid() != pid:
        raise EditError("Focus changed — edit cancelled")
    target = NSWorkspace.sharedWorkspace().frontmostApplication()
    bundle = (target.bundleIdentifier() or "").lower() if target else ""
    chatgpt = bundle in _CHATGPT
    web_editor = chatgpt or bundle.startswith(_BROWSERS) or bundle in _MAIL
    app = AX.AXUIElementCreateApplication(pid)
    AX.AXUIElementSetMessagingTimeout(app, 0.35)
    field = _editor_field(app, chatgpt)
    fallback = web_editor and allow_copy
    if field is None:
        if fallback:
            window = _attribute(app, AX.kAXFocusedWindowAttribute)
            if window is not None:
                return CopyTarget(pid, None, window, None)
        raise EditError("This app does not expose a focused field")
    AX.AXUIElementSetMessagingTimeout(field, 0.35)
    _check_field(field)
    value, span = _range(field)
    if value is not None and span is None and not web_editor:
        raise EditError("Cannot verify the selected range")
    if span:
        if span[1] == 0 and not web_editor:
            return None
        if span[1] > 16000:
            raise EditError("Select a shorter passage")
    text = _attribute(field, AX.kAXSelectedTextAttribute)
    # Some editors expose a range without AXSelectedText. Request only that range.
    if not text and span and span[1]:
        text = _selection_string(field, AX.kAXStringForRangeParameterizedAttribute, value)
    if not text and web_editor:
        # Web editors can report an empty character range for a DOM selection.
        marker = _attribute(field, "AXSelectedTextMarkerRange")
        if marker is not None:
            text = _selection_string(field, "AXStringForTextMarkerRange", marker)
    if not text and fallback:
        return CopyTarget(pid, field, _attribute(app, AX.kAXFocusedWindowAttribute), span)
    if not text and ((span and span[1] == 0) or (span is None and text == "")):
        return None
    if not isinstance(text, str) or not text or len(text) > 16000:
        raise EditError("Cannot read the selection in this field")
    return Selection(pid, field, span, str(text))


def _safari_native_field(field):
    """A web input and the Smart Search field can both be AXTextField."""
    if field is None:
        return False
    node = field
    field_role = _attribute(node, AX.kAXRoleAttribute)
    for _ in range(24):
        role = field_role if node is field else _attribute(node, AX.kAXRoleAttribute)
        if role in ("AXWebArea", "AXWebView"):
            return False
        if role == AX.kAXToolbarRole:
            return True
        if role in (AX.kAXWindowRole, AX.kAXApplicationRole):
            break
        node = _attribute(node, AX.kAXParentAttribute)
        if node is None:
            break
    # Some Safari versions omit the toolbar from the accessibility tree.
    return field_role in (AX.kAXTextFieldRole, AX.kAXComboBoxRole, "AXSearchField")


def _edit_item(app, title):
    bar = _attribute(app, AX.kAXMenuBarAttribute)
    if bar is None:
        return None
    for heading in _attribute(bar, AX.kAXChildrenAttribute) or ():
        if _attribute(heading, AX.kAXTitleAttribute) != "Edit":
            continue
        for menu in _attribute(heading, AX.kAXChildrenAttribute) or ():
            for item in _attribute(menu, AX.kAXChildrenAttribute) or ():
                if _attribute(item, AX.kAXTitleAttribute) == title:
                    return item
        break
    return None


def _paste_item(app):
    return _edit_item(app, "Paste")


def _require_editable(app):
    # Inspect Cut's enabled state only. Never perform a destructive action.
    cut = _edit_item(app, "Cut")
    if cut is None or not _attribute(cut, AX.kAXEnabledAttribute):
        raise EditError("Select editable text in the draft")


def _check_focus(workspace, pid):
    current = workspace.frontmostApplication()
    if current is None or current.processIdentifier() != pid:
        raise PermissionError("Focus changed during insertion.")


def insert_in_focused_app(text, *, direct=False, selection=None):
    """Use the foreground app's grant without reading the field's contents."""
    workspace = NSWorkspace.sharedWorkspace()
    target = workspace.frontmostApplication()
    if target is None:
        raise PermissionError("No active application")
    pid = target.processIdentifier()
    if selection and pid != selection.pid:
        raise EditError("Focus changed — edit cancelled")
    app = AX.AXUIElementCreateApplication(pid)
    bundle = (target.bundleIdentifier() or "").lower()
    error, field = AX.AXUIElementCopyAttributeValue(app, AX.kAXFocusedUIElementAttribute, None)
    if error == AX.kAXErrorAPIDisabled:
        raise PermissionError("Allow DictaFern to control the destination app")
    if field is not None and _attribute(field, AX.kAXSubroleAttribute) == AX.kAXSecureTextFieldSubrole:
        raise PermissionError("Secure field — insertion skipped")

    safari = bundle.startswith("com.apple.safari")
    use_menu = (bundle.startswith(_BROWSERS) or bundle.startswith("com.openai.") or
                (selection and bundle in _MAIL))
    copied_selection = selection and selection.copy_target
    if direct or not use_menu or (safari and not copied_selection and _safari_native_field(field)):
        if error or field is None:
            raise PermissionError(f"No focused field (AX {error})")
        _check_focus(workspace, pid)
        if selection:
            if selection.field != field:
                raise EditError("Field changed — edit cancelled")
            selection.verify()
        result = AX.AXUIElementSetAttributeValue(field, AX.kAXSelectedTextAttribute, text)
        if not result:
            return "Direct insertion"
        # Only retry a rejected operation. A timed-out write may have succeeded.
        if direct or not use_menu or result not in (AX.kAXErrorAttributeUnsupported,
                                                    AX.kAXErrorNotImplemented):
            raise PermissionError(f"Direct insertion failed (AX {result})")

    # A second Copy has to happen before the replacement owns the clipboard.
    if copied_selection:
        selection.verify()

    def press_paste():
        if copied_selection:
            board = NSPasteboard.generalPasteboard()
            ownership = board.changeCount()
        item = _paste_item(app)
        if item is None:
            raise PermissionError("Edit → Paste unavailable")
        _check_focus(workspace, pid)
        if copied_selection:
            copied_selection.verify_focus()
            if not _attribute(item, AX.kAXEnabledAttribute):
                raise EditError("Paste unavailable — select text in the draft")
            if (board.changeCount() != ownership or
                    board.stringForType_(NSPasteboardTypeString) != text):
                raise EditError("Clipboard changed — edit cancelled")
        elif selection:
            selection.verify()
        result = AX.AXUIElementPerformAction(item, AX.kAXPressAction)
        if result:
            raise PermissionError(f"Paste command failed (AX {result})")

    _check_focus(workspace, pid)
    _with_clipboard(text, press_paste)
    return "Copy → Paste" if copied_selection else "Edit → Paste"


def paste(text, *, direct=False, selection=None):
    # Always target the original app for edits, even with global post access.
    if selection or direct or not Q.CGPreflightPostEventAccess():
        return insert_in_focused_app(text, direct=direct, selection=selection)

    def command_v():
        for down in (True, False):
            event = Q.CGEventCreateKeyboardEvent(None, 9, down)
            Q.CGEventSetFlags(event, Q.kCGEventFlagMaskCommand)
            Q.CGEventPost(Q.kCGHIDEventTap, event)

    _with_clipboard(text, command_v)
    return "Command-V"


def _with_clipboard(text, action):
    board = NSPasteboard.generalPasteboard()
    before = board.changeCount()
    saved = _snapshot(board)
    if board.changeCount() != before:
        raise RuntimeError("Clipboard changed. Use Recent Dictations.")
    copy_text(text)
    ours = board.changeCount()
    if board.stringForType_(NSPasteboardTypeString) != text:
        raise RuntimeError("Clipboard changed. Use Recent Dictations.")
    try:
        action()
        time.sleep(0.25)
    finally:
        _restore(board, saved, ours)


def _restore(board, saved, ours):
    # Do not overwrite a new copy made during the paste delay.
    if board.changeCount() == ours:
        board.clearContents()
        if saved and not board.writeObjects_(saved):
            raise EditError("macOS could not restore the clipboard.")
