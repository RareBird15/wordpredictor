import enum
import importlib.util
import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from typing import Any, cast


class Role(enum.Enum):
	EDITABLETEXT = 1
	DOCUMENT = 2
	COMBOBOX = 3
	TEXTFRAME = 4
	BUTTON = 5


class State(enum.Enum):
	EDITABLE = 1
	READONLY = 2
	PROTECTED = 3


def install_nvda_stubs():
	api = cast(Any, types.ModuleType("api"))
	api.getFocusObject = lambda: None

	config = cast(Any, types.ModuleType("config"))

	class FakeConfig(dict):
		spec: dict[str, Any]

	config.conf = FakeConfig(wordPredictor={})
	config.conf.spec = {}
	config.getUserConfigPath = lambda: "."

	global_plugin_handler = cast(Any, types.ModuleType("globalPluginHandler"))
	global_plugin_handler.GlobalPlugin = object

	gui = cast(Any, types.ModuleType("gui"))
	settings_dialogs = cast(Any, types.ModuleType("gui.settingsDialogs"))
	settings_dialogs.SettingsPanel = object
	settings_dialogs.NVDASettingsDialog = types.SimpleNamespace(categoryClasses=[])
	gui.settingsDialogs = settings_dialogs

	script_handler = cast(Any, types.ModuleType("scriptHandler"))
	script_handler.script = lambda **kwargs: lambda func: func
	script_handler.executed = []
	script_handler.executeScript = lambda script, gesture: script_handler.executed.append(
		(script, gesture),
	)

	tones = cast(Any, types.ModuleType("tones"))
	tones.beep = lambda *args: None

	speech = cast(Any, types.ModuleType("speech"))
	speech.spoken = []
	speech.speak = lambda sequence: speech.spoken.append(sequence)
	speech_commands = cast(Any, types.ModuleType("speech.commands"))

	class PitchCommand:
		def __init__(self, offset=0):
			self.offset = offset

	speech_commands.PitchCommand = PitchCommand
	speech.commands = speech_commands

	ui = cast(Any, types.ModuleType("ui"))
	ui.message = lambda message: None

	keyboard_handler = cast(Any, types.ModuleType("keyboardHandler"))

	class FakeKeyboardGesture:
		sent: list = []

		def __init__(self, name):
			self.name = name

		@classmethod
		def fromName(cls, name):
			return cls(name)

		def send(self):
			type(self).sent.append(self.name)

	keyboard_handler.KeyboardInputGesture = FakeKeyboardGesture

	global_vars = cast(Any, types.ModuleType("globalVars"))
	global_vars.appArgs = types.SimpleNamespace(configPath="/tmp")

	wx = cast(Any, types.ModuleType("wx"))
	wx.CallLater = lambda delay, func: func()

	control_types = cast(Any, types.ModuleType("controlTypes"))
	control_types.Role = Role
	control_types.State = State

	nvda_objects = cast(Any, types.ModuleType("NVDAObjects"))
	behaviors = cast(Any, types.ModuleType("NVDAObjects.behaviors"))
	behaviors.Terminal = type("Terminal", (), {})
	behaviors.EditableText = type("EditableText", (), {})
	nvda_objects.behaviors = behaviors

	sys.modules.update(
		{
			"api": api,
			"config": config,
			"globalPluginHandler": global_plugin_handler,
			"globalVars": global_vars,
			"keyboardHandler": keyboard_handler,
			"gui": gui,
			"gui.settingsDialogs": settings_dialogs,
			"scriptHandler": script_handler,
			"tones": tones,
			"speech": speech,
			"speech.commands": speech_commands,
			"ui": ui,
			"wx": wx,
			"controlTypes": control_types,
			"NVDAObjects": nvda_objects,
			"NVDAObjects.behaviors": behaviors,
		},
	)


install_nvda_stubs()
MODULE_PATH = Path(__file__).resolve().parents[1] / "addon" / "globalPlugins" / "wordPredictor.py"
spec = importlib.util.spec_from_file_location("word_predictor_under_test", MODULE_PATH)
assert spec is not None and spec.loader is not None
word_predictor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(word_predictor)


class FakeAppModule:
	def __init__(self, app_name):
		self.appName = app_name


class FakeObject:
	def __init__(
		self,
		app_name="notepad",
		role=Role.EDITABLETEXT,
		states=(),
		window_class="",
		parent=None,
	):
		self.appModule = FakeAppModule(app_name)
		self.role = role
		self.states = set(states)
		self.treeInterceptor: Any = None
		self.windowClassName = window_class
		self.parent = parent


def make_plugin():
	plugin = object.__new__(word_predictor.GlobalPlugin)
	plugin._enabled = True
	plugin._disable_in_terminals = True
	plugin._app_list_mode = word_predictor.APP_LIST_ALL_EXCEPT_EXCLUDED
	plugin._allowed_app_names = frozenset()
	plugin._disabled_app_names = frozenset()
	plugin._terminal_cache = {}
	plugin._space_key_bound = False
	plugin._last_space_key_handled_at = 0.0
	return plugin


class AppListTests(unittest.TestCase):
	def test_exe_and_path_entries_match_nvda_app_names(self):
		parsed = word_predictor.GlobalPlugin._parse_app_list(
			r"winword.exe, C:\Program Files\Microsoft Office\OUTLOOK.EXE; vipmud",
		)
		self.assertEqual(parsed, frozenset({"winword", "outlook", "vipmud"}))

	def test_excluded_word_is_disabled(self):
		plugin = make_plugin()
		plugin._disabled_app_names = plugin._parse_app_list("winword.exe, outlook.exe")
		self.assertTrue(plugin._should_disable(FakeObject("winword")))
		self.assertTrue(plugin._should_disable(FakeObject("outlook")))
		self.assertFalse(plugin._should_disable(FakeObject("notepad")))

	def test_only_allowed_mode(self):
		plugin = make_plugin()
		plugin._app_list_mode = word_predictor.APP_LIST_ONLY_ALLOWED
		plugin._allowed_app_names = plugin._parse_app_list("notepad.exe, chrome")
		self.assertFalse(plugin._should_disable(FakeObject("notepad")))
		self.assertTrue(plugin._should_disable(FakeObject("winword")))

	def test_exclusion_wins_over_allowlist(self):
		plugin = make_plugin()
		plugin._app_list_mode = word_predictor.APP_LIST_ONLY_ALLOWED
		plugin._allowed_app_names = frozenset({"winword"})
		plugin._disabled_app_names = frozenset({"winword"})
		self.assertTrue(plugin._should_disable(FakeObject("winword")))


class EditableFieldTests(unittest.TestCase):
	def test_document_with_editable_state_is_accepted(self):
		plugin = make_plugin()
		obj = FakeObject(role=Role.DOCUMENT, states={State.EDITABLE})
		self.assertTrue(plugin._is_edit_field(obj))

	def test_readonly_and_protected_fields_are_rejected(self):
		plugin = make_plugin()
		self.assertFalse(plugin._is_edit_field(FakeObject(states={State.READONLY})))
		self.assertFalse(plugin._is_edit_field(FakeObject(states={State.PROTECTED})))

	def test_modern_notepad_document_without_editable_state_is_accepted(self):
		plugin = make_plugin()
		obj = FakeObject(
			role=Role.DOCUMENT,
			window_class="RichEditD2DPT",
		)
		self.assertTrue(plugin._is_edit_field(obj))

	def test_browse_mode_is_rejected(self):
		plugin = make_plugin()
		obj = FakeObject()
		obj.treeInterceptor = types.SimpleNamespace(passThrough=False)
		self.assertFalse(plugin._is_edit_field(obj))

	def test_browse_mode_on_parent_document_is_rejected(self):
		# The edit object may carry no treeInterceptor while its
		# parent document does; browse mode must still win.
		plugin = make_plugin()
		parent = FakeObject(role=Role.DOCUMENT, states={State.EDITABLE})
		parent.treeInterceptor = types.SimpleNamespace(passThrough=False)
		obj = FakeObject(parent=parent)
		self.assertFalse(plugin._is_edit_field(obj, include_focus=False))


class PartialPredictionTests(unittest.TestCase):
	def test_global_scan_does_not_stop_at_first_dictionary_hits(self):
		bigrams = {}
		# Ten weak matches appear before the strong match in dictionary order.
		letters = "abcdefghij"
		for index, letter in enumerate(letters):
			bigrams[f"context{letter}"] = {f"tha{letter}": 1}
		for letter in "abcdefghijklmnopqrst":
			bigrams[f"strong{letter}"] = {"thanks": 5}
		model = word_predictor.KneserNeyModel(use_smoothing=False)
		model.load(bigrams, {})
		self.assertEqual(model.predict_partial("tha", [], 1), ["thanks"])


class PredictionSpeechTests(unittest.TestCase):
	def test_pitch_offset_wraps_prediction_message(self):
		plugin = make_plugin()
		plugin._prediction_pitch_offset = 40
		word_predictor.speech.spoken.clear()
		plugin._speak_prediction_message("Suggestions: thanks.")
		sequence = word_predictor.speech.spoken[-1]
		self.assertEqual(sequence[0].offset, 40)
		self.assertEqual(sequence[1], "Suggestions: thanks.")
		self.assertEqual(sequence[2].offset, 0)

	def test_partial_delay_default_is_faster_than_old_fixed_delay(self):
		self.assertEqual(word_predictor.DEFAULT_CONFIG["partialAnnouncementDelayMs"], 150)


class TabAcceptanceTests(unittest.TestCase):
	def test_tab_acceptance_is_opt_in_and_partial_only(self):
		plugin = make_plugin()
		plugin._current_word = "tha"
		plugin._partial_predictions = ["thanks"]
		plugin._predictions = ["for"]
		plugin._tab_accepts_partial = False
		plugin._can_predict = lambda obj=None: True
		self.assertFalse(plugin._tab_should_accept_partial())
		plugin._tab_accepts_partial = True
		self.assertTrue(plugin._tab_should_accept_partial())
		plugin._partial_predictions = []
		self.assertFalse(plugin._tab_should_accept_partial())

	def test_escape_dismissal_clears_predictions_but_keeps_typed_word(self):
		plugin = make_plugin()
		plugin._current_word = "tha"
		plugin._partial_predictions = ["thanks"]
		plugin._predictions = ["for"]
		plugin._last_announced_partials = ["thanks"]
		plugin._partial_announce_generation = 3
		self.assertTrue(plugin._dismiss_predictions())
		self.assertEqual(plugin._current_word, "tha")
		self.assertEqual(plugin._partial_predictions, [])
		self.assertEqual(plugin._predictions, [])
		self.assertEqual(plugin._partial_announce_generation, 4)


class SettingsSaveTests(unittest.TestCase):
	def test_every_config_key_is_saved_by_settings_panel(self):
		source = MODULE_PATH.read_text(encoding="utf-8")
		for key in word_predictor.DEFAULT_CONFIG:
			if key == "useLstm":
				continue  # Saved only when the optional LSTM control exists.
			self.assertIn(f'settings["{key}"]', source, key)


class NumberSelectionTests(unittest.TestCase):
	def test_number_keys_only_accept_while_armed(self):
		plugin = make_plugin()
		plugin._predictions = ["the", "a", "your"]
		plugin._partial_predictions = []
		plugin._number_keys_accept = True
		plugin._number_selection_timeout_seconds = 4
		plugin._can_predict = lambda obj=None: True
		plugin._arm_number_selection(is_partial=False)
		until = plugin._number_selection_until
		self.assertEqual(plugin._number_selection_index("2", now=until - 1), 1)
		self.assertIsNone(plugin._number_selection_index("9", now=until - 1))
		self.assertIsNone(plugin._number_selection_index("2", now=until + 1))
		plugin._number_keys_accept = False
		self.assertIsNone(plugin._number_selection_index("2", now=until - 1))


class PersonalLearningTests(unittest.TestCase):
	def test_personal_word_surfaces_with_capitalization(self):
		model = word_predictor.KneserNeyModel(use_smoothing=True)
		model.load(
			{"the": {"word": 1000, "words": 900, "world": 800, "work": 700}},
			{},
		)
		for context in (["i", "use"], ["about"], ["the"], ["my"], ["update"]):
			model.learn("wordpredictor", context, form="WordPredictor")
		self.assertEqual(model.predict_partial("wo", ["the"], 5)[0], "WordPredictor")
		data = model.to_dict()
		self.assertEqual(data["personalWords"]["wordpredictor"]["count"], 5)
		self.assertEqual(
			data["personalWords"]["wordpredictor"]["forms"]["WordPredictor"],
			5,
		)


class LearnedTypoGuardTests(unittest.TestCase):
	"""Tristen Dec 24: learned typos "markeddown"/"tyiyping" suggested."""

	def _model(self, smoothing):
		model = word_predictor.KneserNeyModel(use_smoothing=smoothing)
		model.load({"the": {"markdown": 500, "typing": 500, "marked": 400}}, {})
		return model

	def test_one_off_typo_does_not_surface(self):
		for smoothing in (True, False):
			model = self._model(smoothing)
			model.learn("markeddown", ["the"], form="Markeddown")
			model.learn("tyiyping", ["the"])
			self.assertNotIn("Markeddown", model.predict_partial("mark", ["the"], 5))
			self.assertNotIn("tyiyping", model.predict_partial("ty", ["the"], 5))

	def test_repeated_personal_word_surfaces(self):
		for smoothing in (True, False):
			model = self._model(smoothing)
			for _ in range(word_predictor.MIN_PERSONAL_COUNT):
				model.learn("markeddown", ["the"], form="Markeddown")
			self.assertIn("Markeddown", model.predict_partial("mark", ["the"], 5))

	def test_accepted_prediction_does_not_count_personal(self):
		model = self._model(True)
		model.learn("tyiyping", ["the"], count_personal=False)
		self.assertNotIn("tyiyping", model.personal_dict())

	def test_clear_personal_keeps_dictionary(self):
		model = self._model(True)
		for _ in range(5):
			model.learn("markeddown", ["the"], form="Markeddown")
		self.assertEqual(model.clear_personal(), 1)
		self.assertEqual(model.personal_dict(), {})
		self.assertIn("markdown", model.predict_partial("mark", ["the"], 5))


class MashedPhraseGuardTests(unittest.TestCase):
	"""Tristen's QuickMail bug: phrases learned as one mashed word."""

	MASHED = "ihavemostlylikedthewaylightkeyworks"

	def test_nonbreaking_space_ends_word(self):
		plugin = make_plugin()
		plugin._inserting_prediction = False
		plugin._prediction_space_pending = False
		plugin._current_word = "hello"
		plugin._word_buffer = []
		plugin._partial_predictions = ["help"]
		plugin._last_announced_partials = ["help"]
		plugin._learning_enabled = True
		plugin._model = word_predictor.KneserNeyModel(use_smoothing=False)
		plugin._model.load({}, {})
		plugin._dirty = False
		plugin._save_personal_learning = lambda: True
		plugin._maybe_save_learning = lambda: None
		plugin._announce_automatic = False
		plugin._max_predictions = 5
		plugin._use_lstm = False
		plugin._lstm_predictor = None
		plugin.event_typedCharacter(FakeObject(), lambda: None, "\u00a0")
		self.assertEqual(plugin._current_word, "")
		self.assertEqual(plugin._word_buffer, ["hello"])
		self.assertIn("hello", plugin._model.personal_dict())

	def test_overlong_word_is_not_learned(self):
		model = word_predictor.KneserNeyModel(use_smoothing=False)
		model.load({"i": {"have": 3}}, {})
		model.learn(self.MASHED, ["i"], form=self.MASHED)
		self.assertNotIn(self.MASHED, model.personal_dict())
		self.assertNotIn(self.MASHED, model.bigrams.get("i", {}))
		# Boundary: exactly 25 characters still learns.
		ok = "a" * word_predictor.MAX_LEARNED_WORD_LENGTH
		model.learn(ok, ["i"])
		self.assertIn(ok, model.personal_dict())

	def test_overlong_learned_data_filtered_on_load(self):
		model = word_predictor.KneserNeyModel(use_smoothing=False)
		model.load(
			{"i": {self.MASHED: 9, "have": 3}, self.MASHED: {"have": 9}},
			{"i have": {self.MASHED: 9, "mostly": 2}},
			{
				self.MASHED: {"count": 9, "forms": {self.MASHED: 9}},
				"hello": {"count": 2, "forms": {"Hello": 2}},
			},
		)
		self.assertNotIn(self.MASHED, model.personal_dict())
		self.assertIn("hello", model.personal_dict())
		self.assertEqual(model.bigrams, {"i": {"have": 3}})
		self.assertEqual(model.trigrams, {"i have": {"mostly": 2}})
		self.assertNotIn(self.MASHED, model.predict(["i"], 5))
		# Separate personal file path filters too.
		model.load_personal({self.MASHED: {"count": 9, "forms": {}}})
		self.assertNotIn(self.MASHED, model.personal_dict())


class FakeSpaceGesture:
	def __init__(self):
		self.sent = 0

	def send(self):
		self.sent += 1


def make_space_plugin(current_word="hello"):
	plugin = make_plugin()
	plugin._inserting_prediction = False
	plugin._prediction_space_pending = False
	plugin._current_word = current_word
	plugin._word_buffer = []
	plugin._predictions = []
	plugin._partial_predictions = ["help"]
	plugin._last_announced_partials = ["help"]
	plugin._learning_enabled = True
	plugin._model = word_predictor.KneserNeyModel(use_smoothing=False)
	plugin._model.load({"hello": {"world": 5}, "i": {"am": 5}}, {})
	plugin._dirty = False
	plugin._personal_save_pending = False
	plugin._save_personal_learning = lambda: True
	plugin._maybe_save_learning = lambda: None
	plugin._announce_automatic = False
	plugin._beep_enabled = False
	plugin._max_predictions = 5
	plugin._use_lstm = False
	plugin._lstm_predictor = None
	plugin._capitalize_typed_i = True
	plugin._number_keys_accept = False
	plugin._tab_accepts_partial = False
	plugin._prediction_app_name = ""
	plugin._last_app_name = ""
	plugin._last_ending_char = None
	word_predictor.keyboardHandler.KeyboardInputGesture.sent.clear()
	return plugin


class SpaceKeyTests(unittest.TestCase):
	"""QuickMail delivers no typed spaces; the Space key must end words."""

	def setUp(self):
		self._real_get_focus = word_predictor.api.getFocusObject

	def tearDown(self):
		word_predictor.api.getFocusObject = self._real_get_focus

	def set_focus(self, obj):
		word_predictor.api.getFocusObject = lambda: obj

	def test_space_key_ends_word_without_typed_space(self):
		plugin = make_space_plugin("hello")
		self.set_focus(FakeObject(app_name="quickmail"))
		gesture = FakeSpaceGesture()
		plugin.script_spaceKey(gesture)
		self.assertEqual(gesture.sent, 1)  # Always passed through first.
		self.assertEqual(plugin._current_word, "")
		self.assertEqual(plugin._word_buffer, ["hello"])
		self.assertEqual(plugin._partial_predictions, [])
		self.assertEqual(plugin._predictions, ["world"])
		self.assertGreater(plugin._last_space_key_handled_at, 0.0)

	def test_typed_space_after_space_key_is_deduped(self):
		plugin = make_space_plugin("hello")
		obj = FakeObject(app_name="notepad")
		self.set_focus(obj)
		plugin.script_spaceKey(FakeSpaceGesture())
		# Notepad also delivers the typed space for the same press.
		plugin.event_typedCharacter(obj, lambda: None, " ")
		self.assertEqual(plugin._word_buffer, ["hello"])  # Learned once.
		self.assertEqual(plugin._current_word, "")
		self.assertEqual(plugin._last_space_key_handled_at, 0.0)  # Consumed.

	def test_typed_space_after_dedupe_window_still_ends_word(self):
		plugin = make_space_plugin("hello")
		obj = FakeObject(app_name="notepad")
		self.set_focus(obj)
		plugin.script_spaceKey(FakeSpaceGesture())
		plugin._last_space_key_handled_at -= 10  # Simulate elapsed window.
		plugin._current_word = "again"
		plugin.event_typedCharacter(obj, lambda: None, " ")
		self.assertEqual(plugin._word_buffer, ["hello", "again"])

	def test_non_editable_focus_passes_through_without_bookkeeping(self):
		plugin = make_space_plugin("hello")
		self.set_focus(FakeObject(role=Role.BUTTON))
		gesture = FakeSpaceGesture()
		plugin.script_spaceKey(gesture)
		self.assertEqual(gesture.sent, 1)
		self.assertEqual(plugin._current_word, "hello")
		self.assertEqual(plugin._word_buffer, [])
		self.assertEqual(plugin._last_space_key_handled_at, 0.0)

	def test_browse_mode_space_activates_instead_of_typing(self):
		# Regression: Space bound in an edit field, then browse mode
		# toggled on with no focus change. The press must go to the
		# tree interceptor's activatePosition script, never raw-sent
		# to the app (which types a space into the focused edit).
		plugin = make_space_plugin("hello")
		plugin._space_key_bound = True
		removed = []
		plugin.removeGestureBinding = lambda gesture: removed.append(gesture)
		activated = []
		obj = FakeObject()
		obj.treeInterceptor = types.SimpleNamespace(
			passThrough=False,
			getScript=lambda gesture: lambda g: activated.append(g),
		)
		self.set_focus(obj)
		gesture = FakeSpaceGesture()
		word_predictor.scriptHandler.executed.clear()
		plugin.script_spaceKey(gesture)
		self.assertEqual(gesture.sent, 0)
		self.assertEqual(len(word_predictor.scriptHandler.executed), 1)
		script, executed_gesture = word_predictor.scriptHandler.executed[0]
		self.assertIs(executed_gesture, gesture)
		script(gesture)
		self.assertEqual(activated, [gesture])
		self.assertEqual(set(removed), set(plugin._DYNAMIC_GESTURES))
		self.assertFalse(plugin._space_key_bound)
		self.assertEqual(plugin._current_word, "hello")
		self.assertEqual(plugin._word_buffer, [])

	def test_real_space_after_insertion_does_bookkeeping(self):
		plugin = make_space_plugin("hello")
		plugin._queue_synthetic_chars("x ")
		plugin._prediction_space_pending = True
		self.set_focus(FakeObject(app_name="quickmail"))
		gesture = FakeSpaceGesture()
		plugin.script_spaceKey(gesture)
		self.assertEqual(gesture.sent, 1)
		self.assertEqual(plugin._current_word, "")
		self.assertEqual(plugin._word_buffer, ["hello"])
		self.assertFalse(plugin._prediction_space_pending)
		self.assertNotEqual(plugin._last_space_key_handled_at, 0.0)

	def test_space_key_capitalizes_standalone_i(self):
		plugin = make_space_plugin("i")
		self.set_focus(FakeObject(app_name="quickmail"))
		plugin.script_spaceKey(FakeSpaceGesture())
		self.assertEqual(
			word_predictor.keyboardHandler.KeyboardInputGesture.sent,
			["backspace", "backspace", "shift+i", "space"],
		)
		self.assertEqual(plugin._current_word, "")
		self.assertEqual(plugin._word_buffer, ["i"])
		self.assertEqual(
			plugin._model.personal_dict()["i"]["forms"],
			{"I": 1},
		)

	def test_space_binding_only_in_predictable_edit_field(self):
		plugin = make_space_plugin()
		bound = []
		removed = []
		plugin.bindGestures = lambda gestures: bound.append(dict(gestures))
		plugin.removeGestureBinding = lambda gesture: removed.append(gesture)
		self.assertNotIn("kb:space", plugin._main_gestures())
		plugin._update_space_key_binding(FakeObject(app_name="quickmail"))
		self.assertEqual(bound, [plugin._DYNAMIC_GESTURES])
		self.assertTrue(plugin._space_key_bound)
		self.assertEqual(plugin._main_gestures()["kb:space"], "spaceKey")
		plugin._update_space_key_binding(FakeObject(role=Role.BUTTON))
		self.assertEqual(set(removed), set(plugin._DYNAMIC_GESTURES))
		self.assertFalse(plugin._space_key_bound)
		self.assertNotIn("kb:space", plugin._main_gestures())


class FastTypingTests(unittest.TestCase):
	def make_typing_plugin(self):
		plugin = make_space_plugin("")
		plugin._typing_generation = 0
		plugin._cleanup_generation = 0
		plugin._token_invalid = False
		plugin._pending_word = ""
		plugin._pending_ending_char = None
		plugin._synthetic_chars = word_predictor.deque()
		plugin._partial_announce_generation = 0
		plugin._number_selection_until = 0.0
		plugin._transient_bound = False
		plugin._announce_partial = False
		return plugin

	def type_text(self, plugin, text):
		obj = FakeObject(app_name="notepad")
		for ch in text:
			plugin.event_typedCharacter(obj, lambda: None, ch)

	def test_synthetic_chars_match_exactly_and_real_typing_is_tracked(self):
		plugin = self.make_typing_plugin()
		plugin._queue_synthetic_chars("thanks ", now=100.0)
		self.assertTrue(plugin._consume_synthetic_char("t", now=100.01))
		self.assertFalse(plugin._consume_synthetic_char("x", now=100.01))
		self.assertTrue(plugin._consume_synthetic_char("h", now=100.02))
		self.assertFalse(plugin._consume_synthetic_char("t", now=101.0))

	def test_acceptance_cancelled_when_typing_continues(self):
		plugin = self.make_typing_plugin()
		plugin._predictions = ["thanks"]
		plugin._can_predict = lambda obj=None: True
		plugin._current_app_name = lambda obj=None: "notepad"
		callbacks = []
		real_call_later = word_predictor.wx.CallLater
		win_user = types.ModuleType("winUser")
		setattr(win_user, "VK_CONTROL", 17)
		setattr(win_user, "getAsyncKeyState", lambda key: 0)
		sys.modules["winUser"] = win_user
		word_predictor.wx.CallLater = lambda delay, func: callbacks.append(func)
		try:
			plugin._accept_prediction(0)
			plugin._typing_generation += 1
			callbacks[0]()
		finally:
			word_predictor.wx.CallLater = real_call_later
		self.assertEqual(word_predictor.keyboardHandler.KeyboardInputGesture.sent, [])
		self.assertEqual(plugin._word_buffer, [])

	def test_punctuation_cleanup_cancelled_by_more_typing(self):
		plugin = self.make_typing_plugin()
		plugin._prediction_space_pending = True
		callbacks = []
		real_call_later = word_predictor.wx.CallLater
		word_predictor.wx.CallLater = lambda delay, func: callbacks.append(func)
		try:
			self.type_text(plugin, ".x")
			for callback in callbacks:
				callback()
		finally:
			word_predictor.wx.CallLater = real_call_later
		self.assertEqual(word_predictor.keyboardHandler.KeyboardInputGesture.sent, [])

	def test_cursor_move_resets_word_and_context(self):
		plugin = self.make_typing_plugin()
		plugin._current_word = "hel"
		plugin._word_buffer = ["hello"]
		plugin._predictions = ["world"]
		plugin._reset_after_cursor_move()
		self.assertEqual(plugin._current_word, "")
		self.assertEqual(plugin._word_buffer, [])
		self.assertEqual(plugin._predictions, [])

	def test_cursor_keys_are_not_bound(self):
		cursor_keys = {
			"kb:leftArrow",
			"kb:rightArrow",
			"kb:upArrow",
			"kb:downArrow",
			"kb:home",
			"kb:end",
			"kb:pageUp",
			"kb:pageDown",
		}
		plugin_class = word_predictor.GlobalPlugin
		self.assertTrue(cursor_keys.isdisjoint(plugin_class._MAIN_GESTURES))
		self.assertTrue(cursor_keys.isdisjoint(plugin_class._DYNAMIC_GESTURES))
		self.assertNotIn("cursorMove", plugin_class._MAIN_GESTURES.values())
		self.assertNotIn("cursorMove", plugin_class._DYNAMIC_GESTURES.values())
		self.assertFalse(hasattr(plugin_class, "script_cursorMove"))

	def test_event_caret_calls_next_handler_and_resets_external_move(self):
		plugin = self.make_typing_plugin()
		plugin._current_word = "hel"
		plugin._word_buffer = ["hello"]
		plugin._predictions = ["world"]
		plugin._last_typing_activity_at = 0.0
		plugin._caret_reset_generation = 0
		plugin._can_predict_space_key = lambda obj=None: True
		calls = []
		callbacks = []
		real_call_later = word_predictor.wx.CallLater
		word_predictor.wx.CallLater = lambda delay, func: callbacks.append((delay, func))
		try:
			plugin.event_caret(FakeObject(), lambda: calls.append("next"))
		finally:
			word_predictor.wx.CallLater = real_call_later
		self.assertEqual(calls, ["next"])
		self.assertEqual(len(callbacks), 1)
		self.assertEqual(callbacks[0][0], plugin.CARET_RESET_DELAY_MS)
		callbacks[0][1]()
		self.assertEqual(plugin._current_word, "")
		self.assertEqual(plugin._word_buffer, [])
		self.assertEqual(plugin._predictions, [])

	def test_event_caret_does_not_reset_during_typing_window(self):
		plugin = self.make_typing_plugin()
		plugin._current_word = "hel"
		plugin._word_buffer = ["hello"]
		plugin._last_typing_activity_at = word_predictor.time.monotonic()
		plugin._caret_reset_generation = 0
		plugin._can_predict_space_key = lambda obj=None: True
		calls = []
		callbacks = []
		real_call_later = word_predictor.wx.CallLater
		word_predictor.wx.CallLater = lambda delay, func: callbacks.append(func)
		try:
			plugin.event_caret(FakeObject(), lambda: calls.append("next"))
		finally:
			word_predictor.wx.CallLater = real_call_later
		self.assertEqual(calls, ["next"])
		self.assertEqual(callbacks, [])
		self.assertEqual(plugin._current_word, "hel")
		self.assertEqual(plugin._word_buffer, ["hello"])

	def test_typed_character_cancels_pending_caret_reset(self):
		plugin = self.make_typing_plugin()
		plugin._current_word = "hel"
		plugin._word_buffer = ["hello"]
		plugin._last_typing_activity_at = 0.0
		plugin._caret_reset_generation = 0
		plugin._can_predict_space_key = lambda obj=None: True
		callbacks = []
		real_call_later = word_predictor.wx.CallLater
		word_predictor.wx.CallLater = lambda delay, func: callbacks.append(func)
		try:
			plugin.event_caret(FakeObject(), lambda: None)
			self.type_text(plugin, "l")
		finally:
			word_predictor.wx.CallLater = real_call_later
		self.assertEqual(len(callbacks), 1)
		callbacks[0]()
		self.assertEqual(plugin._current_word, "hell")
		self.assertEqual(plugin._word_buffer, ["hello"])


class LearningFilterTests(unittest.TestCase):
	def make_typing_plugin(self):
		return FastTypingTests().make_typing_plugin()

	def type_text(self, plugin, text):
		FastTypingTests().type_text(plugin, text)

	def test_digit_email_and_url_fragments_are_not_learned(self):
		for text in (
			"win11 ",
			"lanie@lanie.work ",
			"https://example.com/path ",
			"example.com ",
			"file.txt ",
		):
			plugin = self.make_typing_plugin()
			self.type_text(plugin, text)
			self.assertEqual(plugin._model.personal_dict(), {}, text)
			self.assertEqual(plugin._word_buffer, [], text)

	def test_normal_word_and_apostrophe_are_learned(self):
		plugin = self.make_typing_plugin()
		self.type_text(plugin, "don't stop. ")
		self.assertEqual(set(plugin._model.personal_dict()), {"don't", "stop"})
		self.assertEqual(plugin._word_buffer, ["don't", "stop"])


class ForgetClearAndDeltaTests(unittest.TestCase):
	def test_forget_word_removes_personal_and_ngrams(self):
		model = word_predictor.KneserNeyModel(use_smoothing=False)
		model.load({"hello": {"world": 5, "there": 2}, "world": {"again": 3}}, {})
		for _ in range(3):
			model.learn("world", ["hello"], form="World")
		self.assertTrue(model.forget_word("world"))
		self.assertNotIn("world", model.personal_dict())
		self.assertNotIn("world", model._bigrams.get("hello", {}))
		self.assertNotIn("world", model._bigrams)
		self.assertEqual(model.learning_delta_dict()["removedWords"], ["world"])

	def test_delta_round_trip_and_reset_marker(self):
		model = word_predictor.KneserNeyModel(use_smoothing=False)
		model.load({"hello": {"world": 5}}, {})
		model.learn("there", ["hello"])
		delta = model.learning_delta_dict()
		restored = word_predictor.KneserNeyModel(use_smoothing=False)
		restored.load({"hello": {"world": 5}}, {})
		restored.apply_learning_delta(delta)
		self.assertEqual(restored._bigrams["hello"]["there"], 1)
		restored.mark_learning_reset()
		self.assertTrue(restored.learning_delta_dict()["resetLearning"])
		self.assertEqual(restored.learning_delta_dict()["bigrams"], {})


class NeuralPathTests(unittest.TestCase):
	def _load_onnx_module(self):
		root = Path(__file__).resolve().parents[1]
		path = root / "addon" / "onnx_predictor.py"
		spec = importlib.util.spec_from_file_location("onnx_predictor_under_test", path)
		assert spec is not None and spec.loader is not None
		module = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(module)
		return module

	def test_installed_neural_paths_and_ortapi_indices(self):
		root = Path(__file__).resolve().parents[1]
		self.assertTrue((root / "addon" / "onnx_predictor.py").exists())
		self.assertTrue((root / "addon" / "data" / "wordpredictor_slm_v2.onnx").exists())
		self.assertTrue((root / "addon" / "lib" / "onnxruntime.dll").exists())
		source = (root / "addon" / "onnx_predictor.py").read_text(encoding="utf-8")
		self.assertIn('os.path.join(os.path.dirname(__file__), "lib")', source)
		self.assertIn("from_address(data_ptr.value)", source)
		self.assertNotIn("import numpy", source.split("def _predict_ctypes", 1)[1])
		module = self._load_onnx_module()
		# Official microsoft/onnxruntime onnxruntime_c_api.h, tag v1.20.1
		# (the bundled DLL version). Test7 was one low from tensor
		# creation onward; ReleaseSessionOptions is 100, not 99.
		self.assertEqual(module.ORT_API_VERSION, 20)
		self.assertEqual(
			module.ORT_API_INDICES,
			{
				"GetErrorMessage": 2,
				"CreateEnv": 3,
				"CreateSession": 7,
				"Run": 9,
				"CreateSessionOptions": 10,
				"SetSessionGraphOptimizationLevel": 23,
				"CreateRunOptions": 39,
				"CreateTensorWithDataAsOrtValue": 49,
				"GetTensorMutableData": 51,
				"CreateCpuMemoryInfo": 69,
				"ReleaseEnv": 92,
				"ReleaseStatus": 93,
				"ReleaseMemoryInfo": 94,
				"ReleaseSession": 95,
				"ReleaseValue": 96,
				"ReleaseRunOptions": 97,
				"ReleaseSessionOptions": 100,
			},
		)

	def test_neural_tensor_shape_dtype_and_buffer_length(self):
		module = self._load_onnx_module()
		# Parsed from wordpredictor_slm_v2.onnx graph ValueInfo:
		# input_ids elem_type=7 (int64), shape [batch_size, 6];
		# logits elem_type=1 (float), shape [batch_size, 20000].
		self.assertEqual(module.ONNX_TENSOR_ELEMENT_DATA_TYPE_INT64, 7)
		self.assertEqual(module.MODEL_INPUT_SEQUENCE_LENGTH, 6)
		self.assertEqual(module.MODEL_OUTPUT_VOCAB_SIZE, 20000)
		shape, element_type, byte_length = module._input_tensor_spec([0, 0, 2, 3, 4, 5])
		self.assertEqual(shape, (1, 6))
		self.assertEqual(element_type, 7)
		self.assertEqual(byte_length, 48)
		with self.assertRaises(ValueError):
			module._input_tensor_spec([1, 2, 3])

	def test_neural_input_padding_and_truncation(self):
		module = self._load_onnx_module()
		word2idx = {"<pad>": 0, "<unk>": 1, "one": 2, "two": 3, "three": 4}
		self.assertEqual(
			module._prepare_input_ids(["one", "missing"], word2idx),
			[0, 0, 0, 0, 2, 1],
		)
		self.assertEqual(
			module._prepare_input_ids(
				["old", "one", "two", "three", "one", "two", "three"],
				word2idx,
			),
			[2, 3, 4, 2, 3, 4],
		)
		with self.assertRaises(ValueError):
			module._prepare_input_ids(["one"], word2idx, context_len=4)

	def test_native_neural_loading_is_gated_off_by_default(self):
		module = self._load_onnx_module()
		with tempfile.TemporaryDirectory() as tmp:
			vocab = Path(tmp) / "vocab.json"
			vocab.write_text(
				json.dumps({"word2idx": {"hello": 2}, "context_len": 6}),
				encoding="utf-8",
			)
			predictor = module.OnnxLstmPredictor(
				str(Path(tmp) / "missing.onnx"),
				str(vocab),
				dll_dir=tmp,
			)
			self.assertFalse(predictor.available)
			self.assertIsNone(predictor._ort_dll)

	def test_existing_use_lstm_alone_cannot_load_native_dll(self):
		plugin = make_plugin()
		plugin._use_lstm = True
		plugin._use_experimental_bundled_neural = False
		plugin._lstm_predictor = None
		plugin._lstm_init_state = "not_started"
		plugin._lstm_init_generation = 0
		plugin._lstm_init_lock = threading.Lock()
		self.assertFalse(plugin._neural_native_allowed())
		self.assertFalse(plugin._schedule_lstm_init())
		self.assertEqual(plugin._lstm_init_state, "not_started")

	def test_experimental_neural_init_is_deferred_to_background(self):
		source = MODULE_PATH.read_text(encoding="utf-8")
		init_source = source.split("def __init__", 2)[2].split("def _refresh_settings", 1)[0]
		self.assertNotIn("OnnxLstmPredictor(", init_source)
		self.assertIn("wx.CallLater(5000, self._schedule_lstm_init)", init_source)
		self.assertIn("threading.Thread(", source)
		self.assertIn("allow_native=True", source)
		self.assertFalse(word_predictor.DEFAULT_CONFIG["useExperimentalBundledNeural"])


if __name__ == "__main__":
	unittest.main()
