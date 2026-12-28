# WordPredictor - NVDA Add-on for Proactive Word Prediction

An NVDA add-on that watches what you type and predicts the next word using n-gram analysis. Predictions are announced through NVDA's own speech engine and can be accepted with keyboard shortcuts.

## Why This Exists

Existing word prediction tools like Lightkey Pro AT have significant accessibility barriers when used with NVDA:

- Gestures conflict with NVDA commands
- System-wide prediction requires mouse clicking
- Words get mangled when pasting alongside NVDA

This add-on solves those problems by working inside NVDA itself. No external TTS, no clipboard pasting, no mouse required. Predictions are spoken through NVDA's speech engine and inserted directly through NVDA's keyboard input system.

## Features

- **Proactive prediction:** After you complete a word (press space or punctuation), NVDA announces up to 5 predicted next words.
- **Partial-word prediction:** Suggestions refine on every character as you type. Press NVDA+Alt+O to hear them on demand, or turn on automatic partial-word announcements in Settings. Automatic partial announcements use the same number-of-predictions setting as next-word and on-demand predictions.
- **Speech with or without a beep:** The beep and spoken predictions are separate settings, so predictions can be spoken without a beep.
- **Prediction pitch:** Predictions can be spoken at a higher or lower pitch than normal NVDA speech. Set the pitch change from -50 to 100 in Settings; 0 keeps normal pitch. Some synthesizers ignore pitch changes.
- **Concise partial announcements:** Automatic partial suggestions can omit the word “Suggestions” so the first useful word is spoken before typing echo interrupts it. Labeled announcements remain the default.
- **Optional Tab acceptance:** Tab can accept the first partial-word prediction, Lightkey-style, only if enabled in Settings. It is off by default because Tab normally moves out of edit boxes. Escape dismisses predictions so the next Tab moves focus normally. Space is never used for acceptance.
- **Partial announcement delay:** Spoken partial-word suggestions wait 150 milliseconds by default after typing. The delay can be set from 0 to 1000 milliseconds in Settings; shorter feels faster, longer reduces chatter.
- **Keyboard selection:** Press NVDA+Control+1 through NVDA+Control+0 to accept a prediction. The word is typed automatically, followed by a space. If you then type punctuation, that space is removed so the punctuation sits directly after the word.
- **Optional number-key selection:** After predictions are announced, plain number keys 1 through 0 can accept them for a few seconds. This is off by default because it can capture a digit you meant to type; Escape cancels, typing letters cancels, and numbers type normally after the window ends.
- **One-handed acceptance option:** “Accept the first prediction” has no default key. Assign a key that is safe in your applications through NVDA Input Gestures. WordPredictor does not take over Space, because Space must still type a space. Tab acceptance is available only as an opt-in setting for partial-word predictions; Escape dismisses predictions so the next Tab moves focus normally.
- **Learns from your writing:** The n-gram model updates in real time as you type, learning your vocabulary and word patterns. Personal words get a ranking boost, capitalization such as WordPredictor is preserved, and learning saves periodically as well as on exit.
- **Persistent learning:** Learned data saves to your NVDA user config and accumulates across restarts.
- **Pre-trained:** Ships with n-gram data trained on published writing and common English word pairs, including contractions.
- **Toggle on/off:** Press NVDA+Alt+P to toggle prediction on or off.
- **Settings panel:** Configure predictions count, beep, and learning from NVDA's Settings dialog.
- **Remappable keys:** All shortcuts appear under "Word Predictor" in NVDA's Input Gestures dialog.
- **Works in editable fields:** As a global plugin, prediction works in editable text fields, including some document, combobox, Electron, WebView, and contenteditable editors that expose an editable state. It does not predict in read-only or password fields.
- **Terminal-aware:** Automatically disables prediction in terminal applications (Windows Terminal, PowerShell, CMD, WSL, PuTTY, and 25+ others). Can be turned off in settings.
- **Application lists:** Work in all applications except an excluded list, or only in an allowed list. Enter names separated by commas; `winword`, `winword.exe`, and a full path all work. Settings buttons and unassigned Input Gestures commands can add the current or last used application without guessing its internal name. For a browser, allowing or excluding the browser covers every site in that browser.
- **Punctuation-aware insertion:** When you accept a prediction after a period, question mark, or exclamation point, it automatically inserts a leading space and capitalizes the first letter. After a comma, semicolon, or colon, it inserts a leading space without capitalization.

## Key Bindings

| Key | Action |
|-----|--------|
| NVDA+Control+1 through NVDA+Control+0 | Accept prediction 1-10 (only intercepts when predictions are active) |
| NVDA+Alt+P | Toggle word prediction on/off |
| NVDA+Alt+O | Request predictions on demand (partial or full) |
| NVDA+Alt+L | Save learning to disk manually |
| Unassigned | Accept the first prediction; assign a one-handed key in Input Gestures |
| Unassigned | Add the current application to the allowed or excluded list |
| Unassigned | Report Word Predictor focus information for troubleshooting |
| Unassigned | Report Word Predictor personal learning summary |

All key bindings can be remapped in NVDA's Input Gestures dialog under the "Word Predictor" category.

## Installation

1. Download the latest release `.nvda-addon` file from the [releases page](https://github.com/RareBird15/wordpredictor/releases).
2. Open the file from Windows File Explorer to install it through NVDA's add-on installer.
3. Restart NVDA.

## Usage

1. Start typing in any text field.
2. When you press space after a word, you will hear up to 5 predictions, with a beep first only if that setting is on.
3. Press NVDA+Control+1 to accept the first prediction, NVDA+Control+2 for the second, etc.
4. The predicted word is typed automatically with a trailing space.
5. For partial-word prediction, type part of a word and press NVDA+Alt+O, or enable automatic partial-word announcements so suggestions refine aloud as you type.
6. Press NVDA+Alt+P to toggle prediction on or off.
7. Configure settings in NVDA Menu > Settings > Word Predictor.

## How It Works

The add-on uses two prediction engines:

**N-gram model (default):** Uses bigram and trigram analysis with Kneser-Ney smoothing. Fast, lightweight, and learns from your writing in real time. No external dependencies required.

**LSTM neural network (optional):** A small language model trained on 20 million tokens of modern movie and TV dialogue (OpenSubtitles), with a 6-word context window. Provides context-aware predictions that understand natural conversational patterns. Toggle in Settings > Word Predictor. For startup safety, the bundled native neural DLL also requires the separate experimental bundled-neural-DLL setting, which defaults off; without it, predictions use the n-gram model. No separate install is needed for the experimental DLL.

Both engines work together — the LSTM provides context-aware suggestions first, then the n-gram model fills remaining slots with words learned from your own writing.

### N-gram Model Details

- **Bigrams:** Tracks which words commonly follow other words (e.g., "the" -> "system")
- **Trigrams:** Tracks which words commonly follow two-word combinations (e.g., "I am" -> "not")
- **Kneser-Ney smoothing:** Instead of ranking predictions by raw frequency, uses interpolated Kneser-Ney probability. This rewards words that appear in many different contexts (like "the", "is", "and") over words that appear frequently but only in specific phrases (like "York" after "New"). Handles unseen n-grams gracefully by backing off to lower-order n-grams with adjusted probabilities.
- **Three-level interpolation:** Trigram probability is blended with bigram probability, which is blended with unigram continuation probability. This means even words never seen in the exact context still get a probability based on how common they are as continuations.
- **Partial matching:** When you type part of a word, the add-on searches all n-grams for words that start with what you've typed and ranks them by KN probability
- **Real-time learning:** Every word you type updates the n-gram counts and derived statistics, so the model adapts to your writing style
- **Persistent storage:** New learning saves as a small delta in `wordPredictor_learned_delta.json` in your NVDA user config directory. Older full learned files still load.
- **Backward compatible:** Existing learned data from v1.1.0 loads without migration. Smoothing can be turned off in settings to restore the original frequency-based behavior.

The n-gram data is stored as a JSON file and loaded at startup. No external Python dependencies are required.

## Technical Details

- **NVDA version:** Requires NVDA 2026.1 or later (Python 3.13, 64-bit)
- **Architecture:** Global plugin using `event_typedCharacter` for input tracking
- **Prediction engine:** Custom n-gram implementation, no NLTK dependency at runtime
- **Data file:** About 25.4 MiB JSON file with bigram and trigram counts, plus about 20.1 MiB for the optional neural model
- **Config:** Settings stored in NVDA's config under the `wordPredictor` key

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for the full version history.

## License

GPL v2, same as NVDA.

## Author

Lanie Carmelo-Molinar - [lanie.work](https://lanie.work)

A blind NVDA user who built this because existing word prediction tools don't work with screen readers.
