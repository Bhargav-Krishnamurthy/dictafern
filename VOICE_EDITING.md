# Edit highlighted text by voice

**Edit Selected Text by Voice** is on by default. Highlight a sentence in an
editable field, hold **Right Option**, speak the instruction, then release.
**Recording edit…** confirms that the app detected a selection immediately.
In Gmail and ChatGPT, the menu may still show **Recording…** when the editor
doesn't expose a highlight. Say your command anyway. Keep the same text
highlighted and the editor focused until you see **Idle**.

## Try it in Gmail

1. Open a draft in Safari or Chrome. Give the app access to that browser under
   **System & App Protection Override → DictaFern → Choose Apps**. Leave
   **Force Direct Insertion** off. Start Ollama with your local model available.
2. Highlight the part of the draft body you want to change. Leave signatures,
   quoted messages and inline images outside the selection.
3. Hold **Right Option**, say **“Make this professional”** or **“Convert this
   into bullet points”**, then release. The result replaces the selection.
   Bullets use a plain-text **•** on each line. Rich formatting may be lost.
4. Review the draft, especially names, dates and commitments. The app never
   sends email. Use **Command-Z** in the editor to undo a paste. If an edit
   stops, check the reason at the top of the app menu.

In ChatGPT, edit the text in the message composer or a message opened for
editing. Highlighting a sent message or an assistant response does not turn it
into an editable draft. If you only need to replace one name, highlight just
that name and say “Replace this with Bhargav.” This avoids recognizing the
original name by voice. Leave **Force Direct Insertion** off for ChatGPT.
Open the dictation menu after release to see the delivery method or the reason
an edit stopped.

| Say | Effect |
| --- | --- |
| “Change the name from Bargav to Bhargav” | Replace whole-word matches within the selection only |
| “Replace Bargav with B-H-A-R-G-A-V” | Spell the new name when the two names sound alike |
| “Replace Monday morning with Tuesday afternoon” | Replace a phrase without rewriting surrounding words |
| “Make this professional” or “Make this email sound more professional” | Polish wording and grammar in the selected passage |
| “Make this more polite”, “Make this formal” or “Make it concise” | Adjust the tone or length |
| “Convert this into bullet points” or “Turn this into a bulleted list” | Put each point on its own line |
| “Fix the grammar” | Free-form rewrite when **Recording edit…** confirms a selection |
| “Cancel” | Leave the highlighted text unchanged |

Simple substitutions bypass Ollama and work with AI Cleanup off. They match
without regard to case, preserve initial capitals for names, and can match
a single alternate oo/u spelling or an extra final a on a name ending in v
when there is no exact match. For example, if Whisper heard “Bhargava” but
only “Bhargav” is in the selection, the shorter spelling is used. For other
rewrites, the separate voice editing toggle permits the selected passage
and instruction to go to local Ollama even if ordinary cleanup is off.
Rewrites allow up to 25 seconds for a longer passage or cold model. A timeout
or invalid answer cancels the edit. For tone and bullet commands, the app also
rejects changes it detects to numbers, email addresses and HTTP(S) links.
These checks cannot verify the meaning of an AI rewrite. Disable **Edit
Selected Text by Voice** to skip selection checks and dictate instructions literally.

The app first requests the highlight through macOS Accessibility when recording
starts. When the highlight isn't exposed in supported browsers, ChatGPT,
Apple Mail or Outlook, the app waits for a specific substitution, tone or
bullet command after release before using **Edit → Copy**. These draft edits
require an English Edit menu and an editable selection. The app checks whether
Cut is enabled without invoking it. It checks that the copied text matches
again before pasting and checks focus immediately before Paste. If Copy
returns nothing, the command is cancelled. Turn off **Edit Selected Text
by Voice** to dictate a literal “replace X with Y” in ChatGPT.

The fallback briefly puts selected text on the system clipboard, which
clipboard managers and Universal Clipboard may observe. The app restores the
previous clipboard after each Copy and Paste unless it detects a newer copy.
It does not request the whole document. The original selection and edit
commands are excluded from Recent Dictations. The app checks the target,
selection text, and range (when available) again before insertion. Only
one contiguous selection of up to 16,000 characters is supported. Some
web editors do not expose a selection or may drop rich formatting when
inserting plain text. For those, try TextEdit and copy the result manually.
When using the web paste route, the result is briefly on the clipboard.
The menu shows the most recent edit status. If you dictate ordinary words
over a selection, they replace it as in regular dictation.

## Safari and web editors

With app-specific access, the app uses direct text insertion in Safari’s
address bar and **Edit → Paste** inside webpages and ChatGPT. The menu shows
the last method requested or a failure reason. macOS cannot confirm that an
editor displayed the text. Test in a new Safari tab with Command-L, then test
in a search box on a webpage. The **Force Direct Insertion** checkmark uses
the original direct method for all destinations until unchecked or restarted.
This skips the clipboard and can help when a native field is misidentified.
Use **Recent Dictations** to recover without recording again.

After a locally signed update, if **Allow Hotkey** persists even with Input
Monitoring enabled, remove the stale entry for DictaFern.
Add the installed copy from Applications, then quit and reopen the app.
Only approve the specific destination apps you need.
