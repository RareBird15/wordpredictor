# Changelog

## v1.9.1

- Fixed arrow, Home, End, PageUp, and PageDown keys in edit fields moving the caret without NVDA speaking the character or line. WordPredictor no longer binds or intercepts cursor keys, so NVDA EditableText scripts handle them normally. Prediction word/context reset after cursor movement or mouse-click caret movement now uses non-intercepting caret events, suppressed during typing and synthetic insertion so normal prediction is not interrupted.

## v1.9.0

- Safer acceptance: if you keep typing, move the cursor, or change focus after accepting a prediction, the deferred insertion is cancelled instead of scrambling your text or typing into the wrong field. Synthetic characters from an insertion are matched exactly, so fast real typing is no longer discarded from tracking or learned as fragments.
- Punctuation cleanup and standalone-"i" capitalization are delayed briefly and cancelled if typing continues, so they cannot backspace newer text. In the worst case during very fast typing, `word .` or a lowercase `i` is left as-is rather than deleting anything.
- Cursor movement keys and focus changes reset the current word and context, so predictions do not carry a partial word across documents or fields. Browse-mode Space, arrows, Home, and End still work.
- Cleaner learning: digit, email, URL, domain, and filename fragments are no longer learned, accepted predictions no longer train the model (so an accepted typo cannot reinforce itself), and normal words and apostrophes still learn.
- New "Forget a learned word" and "Clear all learning" options in Settings, with assignable Input Gestures commands. Clear-all asks for confirmation, and forgotten words stay forgotten after restart.
- Learning now saves as a small atomic delta file in the background instead of rewriting the full n-gram file on the typing path, so saving no longer stalls NVDA while you type. Older learned files still load.
- The bundled LSTM neural predictor now actually loads and predicts: installed model/DLL paths, the ONNX Runtime 1.20.1 function table, the logits pointer, and the int64 input element type were all corrected, and the DLL path no longer needs NumPy. For startup safety it is an experimental opt-in only: it requires both the LSTM setting and the separate "Enable experimental bundled neural DLL" setting, which defaults off, loads after NVDA startup on a background thread, and falls back to n-gram predictions on any failure. N-gram prediction remains the default.
- Wrapped long Settings labels so the Word Predictor settings panel fits NVDA's settings dialog.

## v1.8.3

- Concise announcements now cover whole-word predictions, dropping "Predictions" as well as "Suggestions".
- Tab can accept the first whole-word prediction, not only partial-word suggestions.
- Fixed all-caps acronyms: typing NV and accepting nvda gives NVDA, not NVda.
- A single prediction is spoken without a number in front of it.
- Predictions are spoken at next speech priority, jumping ahead of queued typing echo instead of waiting behind it.

## v1.8.2

- Fixed plain number-key, Tab, and Escape prediction acceptance breaking NVDA browse-mode navigation, including heading navigation by number. Those keys are now captured only while predictions are active and are released when the acceptance window ends.

## v1.8.1

- Typing punctuation immediately after accepting a prediction now removes the inserted trailing space, so the punctuation sits directly after the word.
- Fixed personal learning persistence: personal words now save immediately to a small separate file instead of only inside the large learned n-gram file at exit.
- Shortened Input Gestures names for prediction acceptance and dismissal.
- Automatic partial-word announcements now number each suggestion, matching next-word predictions.
- Pitch-shifted prediction speech now goes through NVDA speech.speech.speak so Speech History can record it.

## v1.8.0

- Personal learning now keeps separate personal-word counts with a ranking boost, preserves capitalization such as WordPredictor, saves periodically, and includes an assignable personal-learning summary command.
- Automatic partial-word announcements now use the configured number of predictions instead of always speaking three.
- Added optional plain number-key acceptance for a few seconds after predictions are announced, off by default, with a configurable 1-10 second window. Escape or typing letters cancels; NVDA+Control+number remains available.
- Added opt-in Tab acceptance for the first partial-word prediction, off by default, with Escape to dismiss predictions so the next Tab moves focus normally. Space is never used for acceptance.
- Added a prediction pitch setting (-50 to 100, 0 is normal pitch) so predictions can be spoken higher or lower than normal NVDA speech when the synthesizer supports pitch commands.
- Added an optional concise style for automatic partial suggestions that omits the “Suggestions:” prefix; labeled announcements remain the default and on-demand predictions stay labeled.
- Reduced the default spoken partial-suggestion delay from 300 milliseconds to 150 milliseconds and made it configurable from 0 to 1000 milliseconds.

## v1.7.2

- Fixed application exclusion so entries such as `winword.exe`, `outlook.exe`, and full executable paths match NVDA app names such as `winword` and `outlook`.
- Added an allowed-applications mode alongside the excluded-applications list, plus commands and settings buttons to add the current or last used application without guessing its internal name.
- Clarified that the beep and spoken predictions are separate settings, making speech without a beep obvious.
- Partial-word suggestions now refine on every character and after Backspace. An optional setting speaks the top suggestions after a short typing pause when they change.
- Added an unassigned “Accept the first word prediction” command for one-handed use. Assign a safe key in NVDA Input Gestures; WordPredictor does not take over Tab or Space.
- Broadened editable-field detection for document, combobox, text-frame, Electron, WebView, and contenteditable editors, including modern Notepad documents that omit the editable state, while excluding read-only fields, password fields, and browse mode. Added an assignable focus-information command for troubleshooting apps where prediction does not start.
- Fixed accepted partial words being learned as only their typed suffix, stale suggestions being accepted after more typing, and context not updating when learning was off.

## v1.7.1

- Added a setting to silence automatic predictions while keeping on-demand predictions (NVDA+Alt+O) and the numbered acceptance keys working. Useful for users who find constant beeping and speech distracting and only want predictions when they ask for them.

## v1.7.0

- Retrained the LSTM predictor on 20 million tokens of modern movie and TV dialogue (OpenSubtitles) instead of 19th-century literature. Predictions are now much more natural and conversational.
- Extended the LSTM context window from 4 to 6 words for better use of sentence context.
- The LSTM now blends with the n-gram model instead of replacing it. LSTM provides context-aware suggestions first, then n-gram fills remaining slots with words learned from the user's own writing.
- Fixed a padding bug where short contexts were padded with the wrong token, degrading prediction quality.
- Fixed a context-corruption bug where accepting a prediction added the word to the context buffer twice, causing the next prediction to ignore all preceding words and only use the single accepted word.

## v1.6.0

- Optional LSTM neural network predictor trained on 116 Project Gutenberg books (20,000-word vocabulary, 21MB ONNX model). The LSTM provides context-aware predictions that complement the n-gram model. Toggle in Settings > Word Predictor.
- Bundled onnxruntime DLLs (v1.20.1) in lib/ for ctypes fallback when the Python onnxruntime package is not installed.
- The n-gram model remains the default. The LSTM is opt-in.

## v1.5.0

- Adopted the NVDA add-on template for standardized builds and CI/CD.
- No functional changes to the add-on behavior.

## v1.4.0

- Bundled n-gram corpus expanded from 5,096 bigrams and 32,625 trigrams (1.6 MB) to 45,859 bigrams and 300,384 trigrams (25.4 MB), trained on 11 million tokens from 116 Project Gutenberg books. Predictions should be significantly more accurate with broader vocabulary coverage.

## v1.3.1

- Backspace no longer triggers a new prediction cycle. Previously, pressing backspace was treated as punctuation, which ended the current word and generated predictions. Now backspace removes the last character from the current word and does not trigger predictions.
- Disabled apps settings field now uses comma-separated input instead of one-per-line. NVDA's settings dialog framework captures the Enter key for the default OK button, making multi-line entry impossible. The parser now accepts both commas and newlines as separators.

## v1.3.0

- Predictions now only fire when focused on an editable text field. Uses NVDA's Role.EDITABLETEXT to detect edit fields, including browse mode documents (web pages, emails with text areas). Prevents false predictions when navigating Gmail, the file manager, or any non-edit context.
- Email address (lanie@lanie.work) added to manifest for easier contact by NV Access reviewers and users.
- URL in manifest updated from personal website (lanie.work) to GitHub repository.
- Fixed: bundled n-gram data (data/ngrams.json) was missing from the add-on package, causing predictions to only use words typed during the current session instead of the pre-built language model.

## v1.2.0

- Kneser-Ney smoothing engine for improved prediction ranking. Can be toggled in Settings.
- Settings panel with configurable predictions count, learning toggle, and partial-word prediction interval.
- Custom app exclusion list in Settings.
- Terminal auto-detection (disables predictions in terminals automatically).
- KneserNeyModel inlined into wordPredictor.py to avoid NVDA plugin loader misidentification.
- Modifier key conflict fixed: prediction selection keys changed from bare number keys to NVDA+Control+number.
- Typing deferred 100ms so modifier keys are physically released before predicted word is sent.

## v1.1.0

- Fixed: accepted words inserted with improper spacing or capitalization after punctuation. Added last_ending_char tracker to handle spacing and capitalization correctly.

## v1.0.0

- Application exclusion system with parse_disabled_apps, is_user_disabled_app, and should_disable methods.
- Published to NVDA Add-on Store.

## v0.3.0

- Settings panel with configurable predictions count, learning toggle, and partial-word prediction interval.
- Scripts correctly appear under "Word Predictor" category in NVDA's Input Gestures dialog.
- Fixed: contractions like "don't" now handled correctly.
- Fixed: capitalization for "I" corrected.
- Punctuation-triggered predictions enhanced.

## v0.2.0

- Persistent learning across sessions.
- Partial-word prediction.
- On-demand prediction key.

## v0.1.0

- Initial release. Proactive word prediction using n-gram analysis with NVDA speech announcements.
- Accept predictions with NVDA+Control+number keys (1 through 0).
- Learns from your writing over time.
