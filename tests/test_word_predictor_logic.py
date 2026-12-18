import enum
import importlib.util
import sys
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
	script_handler.script = lambda **kwargs: (lambda func: func)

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
	keyboard_handler.KeyboardInputGesture = object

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


class PartialPredictionTests(unittest.TestCase):
	def test_global_scan_does_not_stop_at_first_dictionary_hits(self):
		bigrams = {}
		# Ten weak matches appear before the strong match in dictionary order.
		for index in range(10):
			bigrams[f"context{index}"] = {f"tha{index}": 1}
		for index in range(20):
			bigrams[f"strong{index}"] = {"thanks": 5}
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


if __name__ == "__main__":
	unittest.main()
