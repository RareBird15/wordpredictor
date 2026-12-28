"""ONNX Runtime LSTM predictor for the WordPredictor NVDA add-on.

The bundled-DLL path uses only ctypes and the standard library. The
optional Python onnxruntime path may use NumPy because that package
depends on it. Any neural failure returns no predictions so the
n-gram model can continue.
"""

import ctypes
import json
import logging
import math
import os
import threading
from ctypes import (
	POINTER,
	Structure,
	byref,
	c_char_p,
	c_float,
	c_int,
	c_longlong,
	c_size_t,
	c_uint32,
	c_void_p,
	c_wchar_p,
)
from typing import Optional

log = logging.getLogger(__name__)

ORT_API_VERSION = 20
ORT_LOGGING_LEVEL_WARNING = 2
# ONNX TensorProto / OrtApi element types: FLOAT=1, INT64=7, STRING=8.
# Test8 used 8 for the int64 input, so ONNX Runtime expected six
# 32-byte string slots (192 bytes) instead of six int64 values (48 bytes).
ONNX_TENSOR_ELEMENT_DATA_TYPE_INT64 = 7
MODEL_INPUT_NAME = "input_ids"
MODEL_OUTPUT_NAME = "logits"
MODEL_INPUT_SEQUENCE_LENGTH = 6
MODEL_OUTPUT_VOCAB_SIZE = 20000
OrtMemTypeDefault = 0
OrtDeviceAllocator = 0
ORT_DISABLE_ALL = 0


class OrtApiBase(Structure):
	_fields_ = [("GetApi", c_void_p), ("GetVersionString", c_void_p)]


_OrtGetApiFunc = ctypes.CFUNCTYPE(c_void_p, c_uint32)
_OrtCreateEnvFunc = ctypes.CFUNCTYPE(c_void_p, c_int, c_char_p, POINTER(c_void_p))
_OrtCreateSessionFunc = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_void_p, c_void_p, POINTER(c_void_p))
_OrtCreateSessionOptionsFunc = ctypes.CFUNCTYPE(c_void_p, POINTER(c_void_p))
_OrtSetSessionGraphOptimizationLevelFunc = ctypes.CFUNCTYPE(c_void_p, c_void_p, c_int)
_OrtCreateRunOptionsFunc = ctypes.CFUNCTYPE(c_void_p, POINTER(c_void_p))
_OrtCreateTensorWithDataAsOrtValueFunc = ctypes.CFUNCTYPE(
	c_void_p,
	c_void_p,
	c_void_p,
	c_size_t,
	POINTER(c_longlong),
	c_size_t,
	c_int,
	POINTER(c_void_p),
)
_OrtGetTensorMutableDataFunc = ctypes.CFUNCTYPE(c_void_p, c_void_p, POINTER(c_void_p))
_OrtRunFunc = ctypes.CFUNCTYPE(
	c_void_p,
	c_void_p,
	c_void_p,
	POINTER(c_char_p),
	POINTER(c_void_p),
	c_size_t,
	POINTER(c_char_p),
	c_size_t,
	POINTER(c_void_p),
)
_OrtReleaseFunc = ctypes.CFUNCTYPE(None, c_void_p)
_OrtGetErrorMessageFunc = ctypes.CFUNCTYPE(c_char_p, c_void_p)
_OrtCreateCpuMemoryInfoFunc = ctypes.CFUNCTYPE(c_void_p, c_int, c_int, POINTER(c_void_p))

# OrtApi is a struct of function pointers. These positions were checked
# against Microsoft's official onnxruntime_c_api.h at tag v1.20.1, the
# version in the bundled DLL metadata. ORT_API_VERSION is 20 for that
# release. Do not renumber from memory; a wrong index calls the wrong
# native function. Test7 used indices one too low from
# CreateTensorWithDataAsOrtValue onward, so its ReleaseSessionOptions
# call actually invoked ReleaseTensorTypeAndShapeInfo.
_IDX_GetErrorMessage = 2
_IDX_CreateEnv = 3
_IDX_CreateSession = 7
_IDX_Run = 9
_IDX_CreateSessionOptions = 10
_IDX_SetSessionGraphOptimizationLevel = 23
_IDX_CreateRunOptions = 39
_IDX_CreateTensorWithDataAsOrtValue = 49
_IDX_GetTensorMutableData = 51
_IDX_CreateCpuMemoryInfo = 69
_IDX_ReleaseEnv = 92
_IDX_ReleaseStatus = 93
_IDX_ReleaseMemoryInfo = 94
_IDX_ReleaseSession = 95
_IDX_ReleaseValue = 96
_IDX_ReleaseRunOptions = 97
_IDX_ReleaseSessionOptions = 100


ORT_API_INDICES = {
	"GetErrorMessage": _IDX_GetErrorMessage,
	"CreateEnv": _IDX_CreateEnv,
	"CreateSession": _IDX_CreateSession,
	"Run": _IDX_Run,
	"CreateSessionOptions": _IDX_CreateSessionOptions,
	"SetSessionGraphOptimizationLevel": _IDX_SetSessionGraphOptimizationLevel,
	"CreateRunOptions": _IDX_CreateRunOptions,
	"CreateTensorWithDataAsOrtValue": _IDX_CreateTensorWithDataAsOrtValue,
	"GetTensorMutableData": _IDX_GetTensorMutableData,
	"CreateCpuMemoryInfo": _IDX_CreateCpuMemoryInfo,
	"ReleaseEnv": _IDX_ReleaseEnv,
	"ReleaseStatus": _IDX_ReleaseStatus,
	"ReleaseMemoryInfo": _IDX_ReleaseMemoryInfo,
	"ReleaseSession": _IDX_ReleaseSession,
	"ReleaseValue": _IDX_ReleaseValue,
	"ReleaseRunOptions": _IDX_ReleaseRunOptions,
	"ReleaseSessionOptions": _IDX_ReleaseSessionOptions,
}


def _get_func(api_ptr, index, func_type):
	"""Get a function pointer from the OrtApi struct by index."""
	table = ctypes.cast(api_ptr, POINTER(c_void_p))
	func_ptr = table[index]
	if not func_ptr:
		raise RuntimeError(f"OrtApi function {index} is null")
	return func_type(func_ptr)


def _softmax_top_k(logits, idx2word, top_k):
	if not logits:
		return []
	max_logit = max(logits)
	exponents = [math.exp(value - max_logit) for value in logits]
	total = sum(exponents)
	if not total:
		return []
	ranked = sorted(range(len(logits)), key=lambda index: exponents[index], reverse=True)
	results = []
	for index in ranked:
		word = idx2word.get(index, "<unk>")
		if word in ("<pad>", "<unk>"):
			continue
		results.append((word, exponents[index] / total))
		if len(results) >= top_k:
			break
	return results


def _prepare_input_ids(context_words, word2idx, context_len=MODEL_INPUT_SEQUENCE_LENGTH):
	"""Return exactly context_len IDs, truncating left and padding left with 0."""
	if context_len != MODEL_INPUT_SEQUENCE_LENGTH:
		raise ValueError(
			f"Model input_ids requires sequence length {MODEL_INPUT_SEQUENCE_LENGTH}, "
			f"not {context_len}",
		)
	words = list(context_words)[-context_len:]
	input_ids = [word2idx.get(word, 1) for word in words]
	return [0] * (context_len - len(input_ids)) + input_ids


def _input_tensor_spec(input_ids):
	"""Return (shape, ONNX element type, buffer byte length) for input_ids."""
	if len(input_ids) != MODEL_INPUT_SEQUENCE_LENGTH:
		raise ValueError(
			f"Model input_ids requires {MODEL_INPUT_SEQUENCE_LENGTH} IDs, "
			f"got {len(input_ids)}",
		)
	shape = (1, MODEL_INPUT_SEQUENCE_LENGTH)
	return shape, ONNX_TENSOR_ELEMENT_DATA_TYPE_INT64, shape[0] * shape[1] * ctypes.sizeof(c_longlong)


def _load_ort_dlls(dll_dir):
	"""Load bundled ONNX Runtime DLLs and return (dll, OrtApi pointer)."""
	dll_directory_handle = None
	if hasattr(os, "add_dll_directory") and os.path.isdir(dll_dir):
		dll_directory_handle = os.add_dll_directory(dll_dir)
	providers_path = os.path.join(dll_dir, "onnxruntime_providers_shared.dll")
	if os.path.exists(providers_path):
		ctypes.cdll.LoadLibrary(providers_path)
	ort_dll = ctypes.cdll.LoadLibrary(os.path.join(dll_dir, "onnxruntime.dll"))
	# Keep the directory registration alive with the loaded DLL object.
	ort_dll._wordpredictor_dll_directory = dll_directory_handle
	ort_dll.OrtGetApiBase.argtypes = []
	ort_dll.OrtGetApiBase.restype = c_void_p
	api_base_ptr = ort_dll.OrtGetApiBase()
	if not api_base_ptr:
		raise RuntimeError("OrtGetApiBase returned NULL")
	api_base = ctypes.cast(api_base_ptr, POINTER(OrtApiBase)).contents
	if not api_base.GetApi:
		raise RuntimeError("OrtApiBase.GetApi is null")
	api_ptr = _OrtGetApiFunc(api_base.GetApi)(ORT_API_VERSION)
	if not api_ptr:
		raise RuntimeError(f"OrtApiBase.GetApi({ORT_API_VERSION}) returned NULL")
	return ort_dll, api_ptr


class OnnxLstmPredictor:
	"""Load an ONNX LSTM model and run next-word prediction."""

	def __init__(
		self,
		model_path: str,
		vocab_path: str,
		dll_dir: Optional[str] = None,
		allow_native: bool = False,
	):
		self._model_path = model_path
		self._vocab_path = vocab_path
		self._session = None
		self._available = False
		self._use_ctypes = False
		self._ort_dll = None
		self._api_ptr = None
		self._ort_env = None
		self._ort_session = None
		self._ort_memory_info = None
		self.word2idx = {}
		self.idx2word = {}
		self.context_len = 4
		self.vocab_size = 0
		self._native_lock = threading.Lock()

		if dll_dir is None:
			# Installed layout: onnx_predictor.py and lib/ are both in
			# the add-on root.
			dll_dir = os.path.join(os.path.dirname(__file__), "lib")

		try:
			with open(vocab_path, encoding="utf-8") as f:
				vocab_data = json.load(f)
			self.word2idx = vocab_data["word2idx"]
			self.idx2word = {
				int(index): word for index, word in vocab_data.get("idx2word", {}).items()
			}
			if not self.idx2word:
				self.idx2word = {index: word for word, index in self.word2idx.items()}
			self.context_len = int(vocab_data.get("context_len", 4))
			self.vocab_size = len(self.word2idx)
		except Exception:
			log.exception("WordPredictor neural vocabulary failed to load")
			return

		if not allow_native:
			# Native code is opt-in only. A ctypes access violation can
			# corrupt or terminate NVDA even when Python catches it, so
			# constructing this object must be safe by default.
			log.info("WordPredictor neural model retained but native loading is gated off")
			return

		try:
			import onnxruntime as ort

			self._session = ort.InferenceSession(
				model_path,
				providers=["CPUExecutionProvider"],
			)
			self._available = True
			return
		except Exception:
			pass

		try:
			self._ort_dll, self._api_ptr = _load_ort_dlls(dll_dir)
			self._init_ctypes_session(model_path)
			self._available = True
			self._use_ctypes = True
		except Exception:
			log.exception("WordPredictor bundled neural predictor failed to load")
			self._available = False
			self._release_ctypes()

	def _init_ctypes_session(self, model_path):
		env_ptr = c_void_p()
		create_env = _get_func(self._api_ptr, _IDX_CreateEnv, _OrtCreateEnvFunc)
		self._check_status(
			create_env(ORT_LOGGING_LEVEL_WARNING, b"WordPredictor", byref(env_ptr)),
		)
		if not env_ptr.value:
			raise RuntimeError("ONNX Runtime CreateEnv returned a null environment")
		self._ort_env = env_ptr

		opts_ptr = c_void_p()
		try:
			create_opts = _get_func(
				self._api_ptr,
				_IDX_CreateSessionOptions,
				_OrtCreateSessionOptionsFunc,
			)
			self._check_status(create_opts(byref(opts_ptr)))
			if not opts_ptr.value:
				raise RuntimeError("ONNX Runtime CreateSessionOptions returned null")
			set_opt = _get_func(
				self._api_ptr,
				_IDX_SetSessionGraphOptimizationLevel,
				_OrtSetSessionGraphOptimizationLevelFunc,
			)
			self._check_status(set_opt(opts_ptr, ORT_DISABLE_ALL))

			session_ptr = c_void_p()
			create_session = _get_func(
				self._api_ptr,
				_IDX_CreateSession,
				_OrtCreateSessionFunc,
			)
			if os.name == "nt":
				# ORTCHAR_T is wchar_t on Windows.
				path_value = c_wchar_p(model_path)
				path_pointer = ctypes.cast(path_value, c_void_p)
			else:
				path_value = c_char_p(os.fsencode(model_path))
				path_pointer = ctypes.cast(path_value, c_void_p)
			self._check_status(
				create_session(env_ptr, path_pointer, opts_ptr, byref(session_ptr)),
			)
			if not session_ptr.value:
				raise RuntimeError("ONNX Runtime CreateSession returned a null session")
			self._ort_session = session_ptr
		finally:
			if opts_ptr:
				release_opts = _get_func(
					self._api_ptr,
					_IDX_ReleaseSessionOptions,
					_OrtReleaseFunc,
				)
				release_opts(opts_ptr)

		mem_ptr = c_void_p()
		create_mem = _get_func(
			self._api_ptr,
			_IDX_CreateCpuMemoryInfo,
			_OrtCreateCpuMemoryInfoFunc,
		)
		self._check_status(
			create_mem(OrtDeviceAllocator, OrtMemTypeDefault, byref(mem_ptr)),
		)
		if not mem_ptr.value:
			raise RuntimeError("ONNX Runtime CreateCpuMemoryInfo returned null")
		self._ort_memory_info = mem_ptr

	def _check_status(self, status_ptr):
		if not status_ptr:
			return
		message = None
		try:
			get_message = _get_func(
				self._api_ptr,
				_IDX_GetErrorMessage,
				_OrtGetErrorMessageFunc,
			)
			message = get_message(status_ptr)
		finally:
			release_status = _get_func(
				self._api_ptr,
				_IDX_ReleaseStatus,
				_OrtReleaseFunc,
			)
			release_status(status_ptr)
		text = message.decode("utf-8", "replace") if message else "Unknown ONNX Runtime error"
		raise RuntimeError(text)

	@property
	def available(self) -> bool:
		return self._available

	def predict(self, context_words, top_k=5):
		if not self._available:
			return []
		try:
			input_ids = _prepare_input_ids(context_words, self.word2idx, self.context_len)
		except Exception:
			log.exception("WordPredictor neural input preparation failed; using n-grams")
			self._available = False
			return []
		try:
			with self._native_lock:
				if not self._available:
					return []
				if self._use_ctypes:
					return self._predict_ctypes(input_ids, top_k)
				return self._predict_python(input_ids, top_k)
		except Exception:
			log.exception("WordPredictor neural prediction failed; using n-grams")
			self._available = False
			return []

	def _predict_python(self, input_ids, top_k):
		import numpy as np

		input_array = np.array([input_ids], dtype=np.int64)
		outputs = self._session.run(None, {MODEL_INPUT_NAME: input_array})
		return _softmax_top_k([float(value) for value in outputs[0][0]], self.idx2word, top_k)

	def _predict_ctypes(self, input_ids, top_k):
		if self.vocab_size != MODEL_OUTPUT_VOCAB_SIZE:
			raise RuntimeError(
				f"Model logits require vocab size {MODEL_OUTPUT_VOCAB_SIZE}, "
				f"got {self.vocab_size}",
			)
		shape, element_type, byte_length = _input_tensor_spec(input_ids)
		input_array = (c_longlong * len(input_ids))(*input_ids)
		if ctypes.sizeof(input_array) != byte_length:
			raise RuntimeError("Neural input buffer byte length does not match tensor shape")
		input_shape = (c_longlong * 2)(*shape)
		input_tensor = c_void_p()
		output_tensor = c_void_p()
		run_opts = c_void_p()
		release_value = _get_func(self._api_ptr, _IDX_ReleaseValue, _OrtReleaseFunc)
		release_run_opts = _get_func(
			self._api_ptr,
			_IDX_ReleaseRunOptions,
			_OrtReleaseFunc,
		)
		try:
			create_tensor = _get_func(
				self._api_ptr,
				_IDX_CreateTensorWithDataAsOrtValue,
				_OrtCreateTensorWithDataAsOrtValueFunc,
			)
			self._check_status(
				create_tensor(
					self._ort_memory_info,
					ctypes.cast(input_array, c_void_p),
					byte_length,
					input_shape,
					2,
					element_type,
					byref(input_tensor),
				),
			)
			if not input_tensor.value:
				raise RuntimeError("ONNX Runtime tensor creation returned null")
			create_run_opts = _get_func(
				self._api_ptr,
				_IDX_CreateRunOptions,
				_OrtCreateRunOptionsFunc,
			)
			self._check_status(create_run_opts(byref(run_opts)))

			if not run_opts.value:
				raise RuntimeError("ONNX Runtime CreateRunOptions returned null")
			input_names = (c_char_p * 1)(MODEL_INPUT_NAME.encode())
			output_names = (c_char_p * 1)(MODEL_OUTPUT_NAME.encode())
			input_values = (c_void_p * 1)(input_tensor.value)
			output_values = (c_void_p * 1)()
			run_func = _get_func(self._api_ptr, _IDX_Run, _OrtRunFunc)
			self._check_status(
				run_func(
					self._ort_session,
					run_opts,
					input_names,
					input_values,
					1,
					output_names,
					1,
					output_values,
				),
			)
			output_tensor.value = output_values[0]
			if not output_tensor.value:
				raise RuntimeError("ONNX Runtime returned no output tensor")

			get_data = _get_func(
				self._api_ptr,
				_IDX_GetTensorMutableData,
				_OrtGetTensorMutableDataFunc,
			)
			data_ptr = c_void_p()
			self._check_status(get_data(output_tensor, byref(data_ptr)))
			if not data_ptr.value:
				raise RuntimeError("ONNX Runtime returned a null logits pointer")
			float_array = (c_float * self.vocab_size).from_address(data_ptr.value)
			return _softmax_top_k(list(float_array), self.idx2word, top_k)
		finally:
			if input_tensor:
				release_value(input_tensor)
			if output_tensor:
				release_value(output_tensor)
			if run_opts:
				release_run_opts(run_opts)

	def predict_single(self, context_words):
		predictions = self.predict(context_words, top_k=1)
		return predictions[0][0] if predictions else None

	def _release_ctypes(self):
		if not getattr(self, "_api_ptr", None):
			return
		lock = getattr(self, "_native_lock", None)
		if lock is not None and not lock.acquire(blocking=False):
			# Never release native handles while Run may be using them.
			# Leaking them until process exit is safer than a use-after-free.
			return
		try:
			if getattr(self, "_ort_memory_info", None):
				_get_func(self._api_ptr, _IDX_ReleaseMemoryInfo, _OrtReleaseFunc)(
					self._ort_memory_info,
				)
				self._ort_memory_info = None
			if getattr(self, "_ort_session", None):
				_get_func(self._api_ptr, _IDX_ReleaseSession, _OrtReleaseFunc)(
					self._ort_session,
				)
				self._ort_session = None
			if getattr(self, "_ort_env", None):
				_get_func(self._api_ptr, _IDX_ReleaseEnv, _OrtReleaseFunc)(self._ort_env)
				self._ort_env = None
		except Exception:
			pass
		finally:
			if lock is not None:
				lock.release()

	def __del__(self):
		self._release_ctypes()
