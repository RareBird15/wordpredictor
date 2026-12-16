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

	ui = cast(Any, types.ModuleType("ui"))
	ui.message = lambda message: None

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
			"gui": gui,
			"gui.settingsDialogs": settings_dialogs,
			"scriptHandler": script_handler,
			"tones": tones,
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


if __name__ == "__main__":
	unittest.main()
