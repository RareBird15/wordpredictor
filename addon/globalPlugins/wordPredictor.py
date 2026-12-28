# WordPredictor - NVDA add-on for proactive word prediction
# Author: Lanie Carmelo-Molinar
# License: GPL v2
#
# A global plugin that watches what you type, predicts the next word
# using n-gram analysis, and announces predictions through NVDA's
# speech engine. Designed for screen reader users, by a screen reader user.
#
# v0.2.0: Adds persistent learning, partial-word prediction, and
# on-demand prediction key.
# v0.3.0: Adds settings panel, configurable predictions count,
# learning toggle, and partial-word prediction interval.
# v0.4.0: Fixes modifier key conflict. Prediction selection keys
# changed from bare number keys to NVDA+control+number (1 through 0)
# to avoid breaking heading navigation in browse mode and number
# typing. Typing is now deferred 100ms so modifier keys (NVDA, Ctrl)
# are physically released before the predicted word is sent,
# preventing Ctrl+letter shortcuts from firing.
# v1.6.0: Adds optional LSTM neural network predictor trained on
# 116 Project Gutenberg books. The LSTM model provides context-aware
# predictions that complement the n-gram model. Toggle in Settings.
# v1.7.0: Retrained LSTM on 20M tokens of modern dialogue (OpenSubtitles),
# extended context window to 6 words, blends LSTM with n-gram instead of
# replacing it, and fixed a padding bug.

import json
import logging
import math
import os
import re
import threading
import time
from collections import deque
from typing import ClassVar

import api
import config
import globalPluginHandler
import globalVars
import gui
import keyboardHandler
import gui.settingsDialogs
import scriptHandler
import speech
import tones
from speech.commands import PitchCommand
import ui
import wx

log = logging.getLogger(__name__)

# Try to import the ONNX LSTM predictor
try:
	import os
	import sys

	_addon_root = os.path.dirname(os.path.dirname(__file__))
	if _addon_root not in sys.path:
		sys.path.insert(0, _addon_root)
	import onnx_predictor

	OnnxLstmPredictor = onnx_predictor.OnnxLstmPredictor
	_ONNX_AVAILABLE = True
except Exception:
	_ONNX_AVAILABLE = False


# ---------------------------------------------------------------------------
# KneserNeyModel: N-gram language model with Kneser-Ney smoothing
# ---------------------------------------------------------------------------
# Inlined directly in this file because NVDA's plugin loader scans every .py
# file in globalPlugins/ and tries to import it as a GlobalPlugin subclass.
# A separate helper module would cause "module has no attribute 'GlobalPlugin'"
# errors. Keeping everything in one file is the standard NVDA add-on pattern.
#
# When smoothing is enabled, predictions are ranked by interpolated KN
# probability instead of raw frequency. When disabled, falls back to the
# original behavior. Data format is backward compatible:
# {"bigrams": {...}, "trigrams": {...}}
# All derived statistics are computed at load time from the raw counts.


# Words longer than this are almost certainly several words learned as one
# because space characters never reached the add-on (seen in QuickMail HTML
# compose, Dec 2026). Refuse to learn or predict them. Test-build hypothesis:
# unconfirmed until the reporter checks plain-text compose and Notepad.
MAX_LEARNED_WORD_LENGTH = 25

# A personal word must be finished this many times before it can surface
# as a suggestion or receive a personal boost. One-off typos (Tristen's
# "markeddown", "tyiyping", Dec 2026) were learned once and then
# outranked correct dictionary words, and accepting them learned them
# again. Real vocabulary repeats; typos usually do not.
MIN_PERSONAL_COUNT = 3


_LEARNABLE_WORD_RE = re.compile(r"^[^\W\d_]+(?:['’][^\W\d_]+)*$", re.UNICODE)


def _is_learnable_word(word):
	"""True for a plain word, allowing internal apostrophes only.

	Digits, underscores, and token punctuation make a token such as
	``win11``, an email address, or a URL fragment rather than vocabulary.
	"""
	return (
		isinstance(word, str)
		and 0 < len(word) <= MAX_LEARNED_WORD_LENGTH
		and bool(_LEARNABLE_WORD_RE.match(word))
	)


class KneserNeyModel:
	"""N-gram language model with optional Kneser-Ney smoothing.

	Stores bigram and trigram counts and computes derived statistics
	for Kneser-Ney interpolation. When smoothing is enabled, predictions
	are ranked by interpolated KN probability instead of raw frequency.
	When disabled, falls back to the original frequency-based ranking.

	Data format is backward compatible: {bigrams: {...}, trigrams: {...}}
	All derived statistics are computed at load time.
	"""

	# Discount constant for absolute discounting (standard value).
	# Values between 0.1 and 0.9 work; 0.75 is the most commonly used.
	D = 0.75

	def __init__(self, use_smoothing=True):
		self._bigrams = {}
		self._trigrams = {}
		self._use_smoothing = use_smoothing
		# Derived statistics (computed from raw counts)
		self._bigram_context_counts = {}  # {prev: total_count}
		self._bigram_context_types = {}  # {prev: num_distinct_next}
		self._trigram_context_counts = {}  # {key: total_count}
		self._trigram_context_types = {}  # {key: num_distinct_next}
		self._continuation_counts = {}  # {word: num_distinct_prev}
		self._total_bigram_types = 0
		self._unigram_candidates = []  # sorted [(word, count)]
		self._unigram_dirty = False
		self._personal_counts = {}
		self._personal_forms = {}
		self._delta_bigrams = {}
		self._delta_trigrams = {}
		self._removed_words = set()
		self._reset_learning = False

	def set_smoothing(self, enabled):
		"""Toggle Kneser-Ney smoothing on or off."""
		self._use_smoothing = enabled

	def load(self, bigrams, trigrams, personal_words=None):
		"""Load raw n-gram counts and compute derived statistics.

		Overlong entries are dropped: they are contaminated data from
		phrases learned as one mashed word, and must stop being predicted.
		"""
		self._bigrams = {
			prev: {word: count for word, count in nexts.items() if _is_learnable_word(word)}
			for prev, nexts in (bigrams or {}).items()
			if _is_learnable_word(prev) and isinstance(nexts, dict)
		}
		self._bigrams = {prev: nexts for prev, nexts in self._bigrams.items() if nexts}
		self._trigrams = {
			key: {word: count for word, count in nexts.items() if _is_learnable_word(word)}
			for key, nexts in (trigrams or {}).items()
			if isinstance(key, str)
			and all(_is_learnable_word(part) for part in key.split(" "))
			and isinstance(nexts, dict)
		}
		self._trigrams = {key: nexts for key, nexts in self._trigrams.items() if nexts}
		self._personal_counts = {}
		self._personal_forms = {}
		self._delta_bigrams = {}
		self._delta_trigrams = {}
		self._removed_words = set()
		self._reset_learning = False
		if isinstance(personal_words, dict):
			for word, data in personal_words.items():
				if not _is_learnable_word(word) or not isinstance(data, dict):
					continue
				try:
					count = int(data.get("count", 0))
				except (TypeError, ValueError):
					count = 0
				if count > 0:
					self._personal_counts[word.lower()] = count
				forms = data.get("forms", {})
				if isinstance(forms, dict):
					self._personal_forms[word.lower()] = {
						str(form): int(form_count)
						for form, form_count in forms.items()
						if _is_learnable_word(form) and isinstance(form_count, int) and form_count > 0
					}
		self._compute_statistics()

	def _compute_statistics(self):
		"""Compute all derived statistics from raw n-gram counts.

		Called once at load time. After this, incremental updates
		happen in learn() to keep statistics consistent.
		"""
		self._bigram_context_counts = {}
		self._bigram_context_types = {}
		self._trigram_context_counts = {}
		self._trigram_context_types = {}
		self._continuation_counts = {}

		# Bigram context counts, types, and continuation counts
		for prev, nexts in self._bigrams.items():
			self._bigram_context_counts[prev] = sum(nexts.values())
			self._bigram_context_types[prev] = len(nexts)
			for word in nexts:
				self._continuation_counts[word] = self._continuation_counts.get(word, 0) + 1

		# Trigram context counts and types
		for key, nexts in self._trigrams.items():
			self._trigram_context_counts[key] = sum(nexts.values())
			self._trigram_context_types[key] = len(nexts)

		# Total distinct bigram types (N_{1+}(., .))
		self._total_bigram_types = sum(len(nexts) for nexts in self._bigrams.values())

		# Pre-sort unigram candidates by continuation count
		self._unigram_candidates = sorted(
			self._continuation_counts.items(),
			key=lambda x: x[1],
			reverse=True,
		)
		self._unigram_dirty = False

	def learn(self, word, word_buffer, form=None, count_personal=True):
		"""Update n-gram and personal-vocabulary counts with a new word."""
		if not _is_learnable_word(word):
			return
		word = word.lower()
		self._removed_words.discard(word)
		if count_personal:
			self._personal_counts[word] = self._personal_counts.get(word, 0) + 1
		if form and count_personal:
			forms = self._personal_forms.setdefault(word, {})
			forms[form] = forms.get(form, 0) + 1

		# Update bigram: prev -> word
		if word_buffer:
			prev = word_buffer[-1]
			if prev not in self._bigrams:
				self._bigrams[prev] = {}
			is_new_pair = word not in self._bigrams[prev]
			if is_new_pair:
				self._bigrams[prev][word] = 0
				# New distinct bigram pair: update continuation count
				self._continuation_counts[word] = self._continuation_counts.get(word, 0) + 1
				# New distinct next word for this context
				self._bigram_context_types[prev] = self._bigram_context_types.get(prev, 0) + 1
				self._total_bigram_types += 1
				self._unigram_dirty = True
			self._bigrams[prev][word] += 1
			self._bigram_context_counts[prev] = self._bigram_context_counts.get(prev, 0) + 1
			delta_nexts = self._delta_bigrams.setdefault(prev, {})
			delta_nexts[word] = delta_nexts.get(word, 0) + 1

		# Update trigram: (word_buffer[-2], word_buffer[-1]) -> word
		if len(word_buffer) >= 2:
			key = f"{word_buffer[-2]} {word_buffer[-1]}"
			if key not in self._trigrams:
				self._trigrams[key] = {}
			is_new_triple = word not in self._trigrams[key]
			if is_new_triple:
				self._trigrams[key][word] = 0
				self._trigram_context_types[key] = self._trigram_context_types.get(key, 0) + 1
			self._trigrams[key][word] += 1
			self._trigram_context_counts[key] = self._trigram_context_counts.get(key, 0) + 1
			delta_nexts = self._delta_trigrams.setdefault(key, {})
			delta_nexts[word] = delta_nexts.get(word, 0) + 1

	def _display_form(self, word):
		forms = self._personal_forms.get(word.lower(), {})
		if not forms:
			return word
		return max(forms.items(), key=lambda item: item[1])[0]

	def _personal_boost(self, word, scale):
		count = self._personal_counts.get(word.lower(), 0)
		if count < MIN_PERSONAL_COUNT:
			return 0.0
		return scale * math.log1p(count)

	def _is_unproven_personal(self, word):
		"""True for words typed 1-2 times: not yet trusted as vocabulary.

		Such words are withheld from suggestions even if learned n-gram
		data contains them, because that data may itself be the typo.
		Words never typed (count 0, pure dictionary) are unaffected.
		"""
		count = self._personal_counts.get(word.lower(), 0)
		return 0 < count < MIN_PERSONAL_COUNT

	def personal_word_summary(self):
		top = sorted(self._personal_counts.items(), key=lambda item: item[1], reverse=True)[:5]
		return len(self._personal_counts), [(self._display_form(word), count) for word, count in top]

	def clear_personal(self):
		"""Forget all personal vocabulary. Returns how many words cleared.

		Built-in dictionary and n-gram context stay; only words learned
		from this user's typing are removed. For cleaning up after a
		bug polluted learning (e.g. mashed words, learned typos).
		"""
		cleared = len(self._personal_counts)
		self._personal_counts = {}
		self._personal_forms = {}
		return cleared

	def forget_word(self, word):
		"""Forget one word from personal and learned n-gram data.

		A tombstone is kept in the delta file so occurrences in an older
		full learned file stay removed after restart. Typing the word
		again removes the tombstone and starts learning it afresh.
		Returns True if anything was present.
		"""
		if not _is_learnable_word(word):
			return False
		word = word.lower()
		existed = word in self._personal_counts or word in self._personal_forms
		self._personal_counts.pop(word, None)
		self._personal_forms.pop(word, None)
		for mapping in (self._bigrams, self._delta_bigrams):
			if mapping.pop(word, None) is not None:
				existed = True
			for prev in list(mapping):
				if mapping[prev].pop(word, None) is not None:
					existed = True
				if not mapping[prev]:
					del mapping[prev]
		for mapping in (self._trigrams, self._delta_trigrams):
			for key in list(mapping):
				if word in key.split(" "):
					del mapping[key]
					existed = True
					continue
				if mapping[key].pop(word, None) is not None:
					existed = True
				if not mapping[key]:
					del mapping[key]
		self._removed_words.add(word)
		self._compute_statistics()
		return existed

	def mark_learning_reset(self):
		"""Mark learned n-grams reset; plugin reloads bundled data."""
		self._delta_bigrams = {}
		self._delta_trigrams = {}
		self._removed_words = set()
		self._reset_learning = True

	def apply_learning_delta(self, data):
		"""Apply a saved delta overlay to the loaded base model."""
		if not isinstance(data, dict):
			return
		self._reset_learning = bool(data.get("resetLearning", False))
		removed = data.get("removedWords", [])
		if isinstance(removed, list):
			for word in removed:
				if _is_learnable_word(word):
					self.forget_word(word)
		for source, target, delta in (
			(data.get("bigrams", {}), self._bigrams, self._delta_bigrams),
			(data.get("trigrams", {}), self._trigrams, self._delta_trigrams),
		):
			if not isinstance(source, dict):
				continue
			for context, nexts in source.items():
				if not isinstance(context, str) or not isinstance(nexts, dict):
					continue
				if not all(_is_learnable_word(part) for part in context.split(" ")):
					continue
				for word, count in nexts.items():
					if not _is_learnable_word(word) or word.lower() in self._removed_words:
						continue
					try:
						count = int(count)
					except (TypeError, ValueError):
						continue
					if count <= 0:
						continue
					word = word.lower()
					target_nexts = target.setdefault(context.lower(), {})
					target_nexts[word] = target_nexts.get(word, 0) + count
					delta_nexts = delta.setdefault(context.lower(), {})
					delta_nexts[word] = delta_nexts.get(word, 0) + count
		self._compute_statistics()

	def learning_delta_dict(self):
		"""Small overlay containing only learning since the base file."""
		return {
			"format": "wordPredictorLearningDelta",
			"version": 1,
			"resetLearning": self._reset_learning,
			"bigrams": {prev: dict(nexts) for prev, nexts in self._delta_bigrams.items()},
			"trigrams": {key: dict(nexts) for key, nexts in self._delta_trigrams.items()},
			"removedWords": sorted(self._removed_words),
		}

	def predict(self, word_buffer, max_predictions=5):
		"""Get next-word predictions.

		Args:
			word_buffer: List of last 2+ completed words.
			max_predictions: Maximum number of predictions to return.

		Returns:
			List of predicted words, best first.
		"""
		if not self._bigrams:
			return []
		if self._use_smoothing:
			return self._predict_kn(word_buffer, max_predictions)
		return self._predict_frequency(word_buffer, max_predictions)

	def _predict_frequency(self, word_buffer, max_predictions=5):
		"""Original frequency-based prediction (backward compatible)."""
		predictions = []

		# Try trigram first (more context = better prediction)
		if len(word_buffer) >= 2:
			key = f"{word_buffer[-2]} {word_buffer[-1]}"
			if key in self._trigrams:
				sorted_preds = sorted(
					self._trigrams[key].items(),
					key=lambda x: x[1],
					reverse=True,
				)
				predictions = [p[0] for p in sorted_preds if not self._is_unproven_personal(p[0])][
					:max_predictions
				]

		# Fall back to bigram if trigram didn't find enough
		if len(predictions) < max_predictions and word_buffer:
			last_word = word_buffer[-1]
			if last_word in self._bigrams:
				sorted_preds = sorted(
					self._bigrams[last_word].items(),
					key=lambda x: x[1],
					reverse=True,
				)
				bigram_preds = [p[0] for p in sorted_preds if not self._is_unproven_personal(p[0])][
					:max_predictions
				]
				for p in bigram_preds:
					if p not in predictions:
						predictions.append(p)
						if len(predictions) >= max_predictions:
							break

		predictions = [w for w in predictions if not self._is_unproven_personal(w)]
		return [self._display_form(word) for word in predictions[:max_predictions]]

	def _predict_kn(self, word_buffer, max_predictions=5):
		"""Kneser-Ney smoothed prediction.

		Gathers candidates from all three levels (trigram, bigram,
		unigram), scores each by interpolated KN probability, and
		returns the top N.
		"""
		# Refresh unigram candidates if dirty (new words learned)
		if self._unigram_dirty:
			self._unigram_candidates = sorted(
				self._continuation_counts.items(),
				key=lambda x: x[1],
				reverse=True,
			)
			self._unigram_dirty = False

		# Gather candidates from all levels
		candidates = set()

		# Trigram candidates: words that follow the 2-word context
		if len(word_buffer) >= 2:
			key = f"{word_buffer[-2]} {word_buffer[-1]}"
			if key in self._trigrams:
				candidates.update(self._trigrams[key].keys())

		# Bigram candidates: words that follow the last word
		if word_buffer:
			prev = word_buffer[-1]
			if prev in self._bigrams:
				candidates.update(self._bigrams[prev].keys())

		# Unigram candidates: top words by continuation probability
		# These provide backoff for words not seen in the current context
		for word, _ in self._unigram_candidates[: max_predictions * 3]:
			candidates.add(word)
		for word, pcount in sorted(self._personal_counts.items(), key=lambda item: item[1], reverse=True)[
			: max_predictions * 3
		]:
			if pcount >= MIN_PERSONAL_COUNT:
				candidates.add(word)

		if not candidates:
			return []

		# Score each candidate by interpolated KN probability
		scored = [
			(
				word,
				self._kn_probability(word, word_buffer) + self._personal_boost(word, 0.01),
			)
			for word in candidates
		]
		scored.sort(key=lambda x: x[1], reverse=True)

		scored = [(w, sc) for w, sc in scored if not self._is_unproven_personal(w)]
		return [self._display_form(word) for word, _ in scored[:max_predictions]]

	def _kn_probability(self, word, word_buffer):
		"""Compute interpolated Kneser-Ney probability for a word.

		P(w | context) = max(count - D, 0) / context_count
		               + lambda * P_lower(w | shorter_context)

		The interpolation cascades: trigram -> bigram -> unigram.
		At each level, the discounted high-order probability is
		blended with the lower-order probability via lambda.
		"""
		# Trigram level
		if len(word_buffer) >= 2:
			key = f"{word_buffer[-2]} {word_buffer[-1]}"
			trigram_count = self._trigrams.get(key, {}).get(word, 0)
			context_count = self._trigram_context_counts.get(key, 0)
			context_types = self._trigram_context_types.get(key, 0)

			if context_count > 0:
				# Discounted trigram probability
				first_term = max(trigram_count - self.D, 0) / context_count
				# Interpolation weight: how much probability mass to
				# give to the lower-order (bigram) model
				lambda_val = (self.D / context_count) * context_types
				return first_term + lambda_val * self._bigram_kn(word, word_buffer[-1])

		# No trigram context: fall back to bigram level
		if word_buffer:
			return self._bigram_kn(word, word_buffer[-1])

		# No context at all: unigram only
		return self._unigram_kn(word)

	def _bigram_kn(self, word, prev_word):
		"""KN probability at the bigram level.

		P(w | prev) = max(count(prev, w) - D, 0) / count(prev)
		           + lambda(prev) * P_unigram(w)
		"""
		bigram_count = self._bigrams.get(prev_word, {}).get(word, 0)
		context_count = self._bigram_context_counts.get(prev_word, 0)
		context_types = self._bigram_context_types.get(prev_word, 0)

		if context_count > 0:
			first_term = max(bigram_count - self.D, 0) / context_count
			lambda_val = (self.D / context_count) * context_types
			return first_term + lambda_val * self._unigram_kn(word)

		# No bigram context: unigram only
		return self._unigram_kn(word)

	def _unigram_kn(self, word):
		"""KN continuation probability at the unigram level.

		Instead of raw word frequency, uses continuation probability:
		how many distinct contexts does this word appear in?

		P(w) = |{prev : (prev, w) seen at least once}| / total_bigram_types

		This rewards words that appear in many different contexts
		(like "the", "is", "and") over words that appear frequently
		but only in specific phrases (like "York" after "New").
		"""
		if self._total_bigram_types == 0:
			return 0.0
		return self._continuation_counts.get(word, 0) / self._total_bigram_types

	def predict_partial(self, partial, word_buffer, max_predictions=5):
		"""Get partial-word predictions.

		Args:
			partial: The partially typed word (at least 2 characters).
			word_buffer: List of last 2+ completed words.
			max_predictions: Maximum number of predictions to return.

		Returns:
			List of predicted completions, best first.
		"""
		if not partial or len(partial) < 2 or not self._bigrams:
			return []
		if self._use_smoothing:
			return self._predict_partial_kn(partial, word_buffer, max_predictions)
		return self._predict_partial_frequency(partial, word_buffer, max_predictions)

	def _predict_partial_frequency(self, partial, word_buffer, max_predictions=5):
		"""Original frequency-based partial prediction (backward compatible)."""
		partial_lower = partial.lower()
		matching = []

		# Gather from trigrams first
		if len(word_buffer) >= 2:
			key = f"{word_buffer[-2]} {word_buffer[-1]}"
			if key in self._trigrams:
				for word, count in self._trigrams[key].items():
					if word.startswith(partial_lower) and word not in matching:
						matching.append((word, count))

		# Then from bigrams
		if word_buffer:
			last_word = word_buffer[-1]
			if last_word in self._bigrams:
				for word, count in self._bigrams[last_word].items():
					if word.startswith(partial_lower):
						already = any(w == word for w, _ in matching)
						if not already:
							matching.append((word, count))

		# Global vocabulary scan as fallback. Scan the whole vocabulary
		# rather than stopping after the first few dictionary-order hits,
		# which could miss the best completions entirely.
		if len(matching) < max_predictions:
			known = {word for word, _ in matching}
			for word, count in self._continuation_counts.items():
				if word.startswith(partial_lower) and word not in known:
					matching.append((word, count))

		known = {word for word, _ in matching}
		for word, pcount in self._personal_counts.items():
			if pcount >= MIN_PERSONAL_COUNT and word.startswith(partial_lower) and word not in known:
				matching.append((word, 0))
		matching = [
			(
				word,
				count
				+ (
					self._personal_counts.get(word, 0) * 1000
					if self._personal_counts.get(word, 0) >= MIN_PERSONAL_COUNT
					else 0
				),
			)
			for word, count in matching
		]
		matching.sort(key=lambda x: x[1], reverse=True)
		matching = [(w, c) for w, c in matching if not self._is_unproven_personal(w)]
		return [self._display_form(w) for w, _ in matching[:max_predictions]]

	def _predict_partial_kn(self, partial, word_buffer, max_predictions=5):
		"""KN-smoothed partial-word prediction.

		Same candidate gathering as frequency mode, but ranks by
		KN probability instead of raw count. This means a word that
		starts with the partial AND fits the context well will rank
		higher than a more frequent word that doesn't fit the context.
		"""
		partial_lower = partial.lower()
		candidates = set()

		# Gather candidates that start with the partial
		if len(word_buffer) >= 2:
			key = f"{word_buffer[-2]} {word_buffer[-1]}"
			if key in self._trigrams:
				for word in self._trigrams[key]:
					if word.startswith(partial_lower):
						candidates.add(word)

		if word_buffer:
			prev = word_buffer[-1]
			if prev in self._bigrams:
				for word in self._bigrams[prev]:
					if word.startswith(partial_lower):
						candidates.add(word)

		# Global vocabulary scan as fallback. Do not stop after the
		# first few dictionary-order matches; the best completion may
		# appear much later in the vocabulary.
		if len(candidates) < max_predictions:
			for word in self._continuation_counts:
				if word.startswith(partial_lower):
					candidates.add(word)

		for word, pcount in self._personal_counts.items():
			if pcount >= MIN_PERSONAL_COUNT and word.startswith(partial_lower):
				candidates.add(word)
		if not candidates:
			return []

		# Score by KN probability plus a personal-vocabulary boost.
		# Partial completion is where personal words should surface
		# fastest, so the boost is stronger here than next-word.
		scored = [
			(
				word,
				self._kn_probability(word, word_buffer) + self._personal_boost(word, 0.2),
			)
			for word in candidates
		]
		scored.sort(key=lambda x: x[1], reverse=True)

		scored = [(w, sc) for w, sc in scored if not self._is_unproven_personal(w)]
		return [self._display_form(word) for word, _ in scored[:max_predictions]]

	def personal_dict(self):
		return {
			word: {"count": count, "forms": self._personal_forms.get(word, {})}
			for word, count in self._personal_counts.items()
		}

	def load_personal(self, personal_words):
		if not isinstance(personal_words, dict):
			return
		for word, data in personal_words.items():
			if not _is_learnable_word(word) or not isinstance(data, dict):
				continue
			try:
				count = int(data.get("count", 0))
			except (TypeError, ValueError):
				count = 0
			if count > 0:
				self._personal_counts[word.lower()] = max(self._personal_counts.get(word.lower(), 0), count)
			forms = data.get("forms", {})
			if isinstance(forms, dict):
				existing = self._personal_forms.setdefault(word.lower(), {})
				for form, form_count in forms.items():
					if (
						_is_learnable_word(form)
						and form.lower() == word.lower()
						and isinstance(form_count, int)
						and form_count > 0
					):
						existing[form] = max(existing.get(form, 0), form_count)

	def to_dict(self):
		"""Serialize raw counts for persistence.

		Format is identical to the original: {"bigrams": {...}, "trigrams": {...}}
		Derived statistics are NOT saved; they are recomputed at load time.
		"""
		return {
			"bigrams": self._bigrams,
			"trigrams": self._trigrams,
			"personalWords": {
				word: {
					"count": count,
					"forms": self._personal_forms.get(word, {}),
				}
				for word, count in self._personal_counts.items()
			},
		}

	@property
	def bigrams(self):
		"""Direct access to bigram data (for backward compatibility)."""
		return self._bigrams

	@property
	def trigrams(self):
		"""Direct access to trigram data (for backward compatibility)."""
		return self._trigrams

	@property
	def has_data(self):
		"""True if the model has any n-gram data loaded."""
		return bool(self._bigrams)


# ---------------------------------------------------------------------------
# End KneserNeyModel
# ---------------------------------------------------------------------------

# Configuration key for the add-on
CONFIG_KEY = "wordPredictor"
DEFAULT_CONFIG = {
	"enabled": True,
	"maxPredictions": 5,
	"beepBeforePredictions": True,
	"announceAutomaticPredictions": True,
	"announcePartialPredictions": False,
	"predictionPitchOffset": 0,
	"partialAnnouncementDelayMs": 150,
	"concisePartialAnnouncements": False,
	"tabAcceptsPartialPrediction": False,
	"numberKeysAcceptAnnouncedPredictions": False,
	"numberSelectionTimeoutSeconds": 4,
	"learningEnabled": True,
	"disableInTerminals": True,
	"appListMode": "allExceptExcluded",
	"allowedApps": "",
	"disabledApps": "",
	"useSmoothing": True,
	"useLstm": False,
	"useExperimentalBundledNeural": False,
	"spaceAfterPrediction": True,
	"capitalizeTypedI": True,
}

# Registering a config spec gives NVDA typed defaults and validation
# instead of leaving every value as an unvalidated string.
CONFIG_SPEC = {
	"enabled": "boolean(default=true)",
	"maxPredictions": "integer(default=5,min=1,max=10)",
	"beepBeforePredictions": "boolean(default=true)",
	"announceAutomaticPredictions": "boolean(default=true)",
	"announcePartialPredictions": "boolean(default=false)",
	"predictionPitchOffset": "integer(default=0,min=-50,max=100)",
	"partialAnnouncementDelayMs": "integer(default=150,min=0,max=1000)",
	"concisePartialAnnouncements": "boolean(default=false)",
	"tabAcceptsPartialPrediction": "boolean(default=false)",
	"numberKeysAcceptAnnouncedPredictions": "boolean(default=false)",
	"numberSelectionTimeoutSeconds": "integer(default=4,min=1,max=10)",
	"learningEnabled": "boolean(default=true)",
	"disableInTerminals": "boolean(default=true)",
	"appListMode": "string(default=allExceptExcluded)",
	"allowedApps": "string(default='')",
	"disabledApps": "string(default='')",
	"useSmoothing": "boolean(default=true)",
	"useLstm": "boolean(default=false)",
	"useExperimentalBundledNeural": "boolean(default=false)",
	"spaceAfterPrediction": "boolean(default=true)",
	"capitalizeTypedI": "boolean(default=true)",
}

APP_LIST_ALL_EXCEPT_EXCLUDED = "allExceptExcluded"
APP_LIST_ONLY_ALLOWED = "onlyAllowed"

# Script category for NVDA Input Gestures dialog
SCRIPT_CATEGORY = "Word Predictor"

# Delay (ms) before typing accepted prediction, to allow modifier
# keys to be released. Without this, characters sent while Ctrl is
# still held trigger application shortcuts (Ctrl+H, Ctrl+S, etc.).
TYPE_DELAY_MS = 100

# Punctuation that ends a sentence (capitalize next word + leading space)
SENTENCE_ENDING_PUNCT = frozenset(".!?")

# Punctuation that ends a clause (leading space only, no capitalization)
CLAUSE_ENDING_PUNCT = frozenset(",;:")

# Known terminal application names. When the focused app matches one
# of these, word prediction is automatically disabled to avoid
# interfering with command-line input. This list covers built-in
# Windows terminals, popular third-party terminal emulators, and WSL.
TERMINAL_APP_NAMES = frozenset(
	[
		# Built-in Windows terminals
		"windowsterminal",  # Windows Terminal
		"cmd",  # Command Prompt
		"powershell",  # Windows PowerShell
		"pwsh",  # PowerShell Core
		"conhost",  # Console Host
		# Third-party terminal emulators
		"cmder",
		"conemu",
		"conemu64",
		"mintty",  # Git Bash
		"putty",
		"kitty",
		"terminus",
		"hyper",
		"alacritty",
		"wezterm",
		"wezterm-gui",
		"tabby",
		"fluent",
		# WSL
		"wsl",
		"bash",
		# Modern terminals
		"ghostty",
		"rio",
		"waveterm",
		"contour",
		"cool-retro-term",
		# Remote/professional terminals
		"mobaxterm",
		"securecrt",
		"ttermpro",
		"mremoteng",
		"royalts",
	],
)


class SettingsPanel(gui.settingsDialogs.SettingsPanel):
	"""Settings panel for Word Predictor add-on."""

	# Required: title shown in NVDA Settings dialog
	title = "Word Predictor"

	# Class-level reference to the running plugin, set by GlobalPlugin
	_plugin = None

	@staticmethod
	def _to_bool(val, default=True):
		if isinstance(val, bool):
			return val
		if isinstance(val, str):
			return val.lower() in ("true", "1", "yes")
		return default

	@staticmethod
	def _to_int(val, default=5):
		try:
			return int(val)
		except (TypeError, ValueError):
			return default

	def makeSettings(self, sizer):
		"""Create the settings controls."""
		settings = config.conf[CONFIG_KEY]

		# Enable/disable checkbox
		self.enabledCheckbox = wx.CheckBox(self, label="Enable word prediction")
		self.enabledCheckbox.SetValue(self._to_bool(settings.get("enabled", True)))
		sizer.Add(self.enabledCheckbox, border=10, flag=wx.BOTTOM)

		# Number of predictions
		sizer.Add(
			wx.StaticText(self, label="Number of predictions (1-10):"),
			border=10,
			flag=wx.TOP | wx.BOTTOM,
		)
		self.predictionsSpinner = wx.SpinCtrl(
			self,
			min=1,
			max=10,
			value=str(self._to_int(settings.get("maxPredictions", 5))),
		)
		sizer.Add(self.predictionsSpinner, border=10, flag=wx.BOTTOM)

		# Beep before predictions
		self.beepCheckbox = wx.CheckBox(self, label="Play beep before announcing predictions")
		self.beepCheckbox.SetValue(self._to_bool(settings.get("beepBeforePredictions", True)))
		sizer.Add(self.beepCheckbox, border=10, flag=wx.BOTTOM)

		# Announce automatic predictions. This is speech only; the beep
		# is controlled separately above, so speech without a beep is
		# simply: this on, beep off.
		self.announceAutomaticCheckbox = wx.CheckBox(
			self,
			label="Automatically speak next-word predictions\nafter each word",
		)
		self.announceAutomaticCheckbox.SetValue(
			self._to_bool(settings.get("announceAutomaticPredictions", True)),
		)
		sizer.Add(self.announceAutomaticCheckbox, border=10, flag=wx.BOTTOM)

		# Speak partial-word suggestions as they refine while typing.
		self.announcePartialCheckbox = wx.CheckBox(
			self,
			label="Automatically speak partial-word suggestions\nas I type",
		)
		self.announcePartialCheckbox.SetValue(
			self._to_bool(settings.get("announcePartialPredictions", False), default=False),
		)
		sizer.Add(self.announcePartialCheckbox, border=10, flag=wx.BOTTOM)

		# Prediction pitch. Zero keeps the normal NVDA voice pitch;
		# positive values speak predictions higher, negative values lower.
		# Some synthesizers ignore pitch commands, so this is best-effort.
		sizer.Add(
			wx.StaticText(
				self,
				label="Prediction pitch change (-50 to 100,\n0 is normal pitch):",
			),
			border=10,
			flag=wx.TOP | wx.BOTTOM,
		)
		self.predictionPitchSpinner = wx.SpinCtrl(
			self,
			min=-50,
			max=100,
			value=str(self._to_int(settings.get("predictionPitchOffset", 0), default=0)),
		)
		sizer.Add(self.predictionPitchSpinner, border=10, flag=wx.BOTTOM)

		# Delay before spoken partial suggestions. Shorter feels faster;
		# longer waits for a typing pause and reduces chatter.
		sizer.Add(
			wx.StaticText(
				self,
				label="Partial suggestion announcement delay\nin milliseconds (0-1000):",
			),
			border=10,
			flag=wx.TOP | wx.BOTTOM,
		)
		self.partialDelaySpinner = wx.SpinCtrl(
			self,
			min=0,
			max=1000,
			value=str(
				self._to_int(settings.get("partialAnnouncementDelayMs", 150), default=150),
			),
		)
		sizer.Add(self.partialDelaySpinner, border=10, flag=wx.BOTTOM)

		# Concise automatic partial announcements omit the
		# "Suggestions:" prefix so the first useful word is spoken
		# before typing echo interrupts it. Labeled stays the default
		# because a bare word list can be unclear without a beep or
		# a different prediction pitch.
		self.concisePartialCheckbox = wx.CheckBox(
			self,
			label="Speak predictions without the words\nSuggestions or Predictions first",
		)
		self.concisePartialCheckbox.SetValue(
			self._to_bool(
				settings.get("concisePartialAnnouncements", False),
				default=False,
			),
		)
		sizer.Add(self.concisePartialCheckbox, border=10, flag=wx.BOTTOM)

		# Opt-in Lightkey-style Tab acceptance. Off by default because
		# Tab normally moves out of edit boxes. When on, Tab accepts
		# only an active partial-word prediction; Escape dismisses
		# predictions so the next Tab moves focus normally. Space is
		# never used for acceptance.
		self.tabAcceptCheckbox = wx.CheckBox(
			self,
			label="Tab accepts the first prediction, partial or whole word\n(Escape dismisses predictions)",
		)
		self.tabAcceptCheckbox.SetValue(
			self._to_bool(
				settings.get("tabAcceptsPartialPrediction", False),
				default=False,
			),
		)
		sizer.Add(self.tabAcceptCheckbox, border=10, flag=wx.BOTTOM)

		# Optional plain-number acceptance after an announcement.
		# This avoids NVDA+Control+number while typing, but can
		# capture a digit the user meant to type, so it is off by
		# default and only armed briefly after predictions speak.
		self.numberAcceptCheckbox = wx.CheckBox(
			self,
			label="Number keys accept predictions for a few seconds\nafter they are announced",
		)
		self.numberAcceptCheckbox.SetValue(
			self._to_bool(
				settings.get("numberKeysAcceptAnnouncedPredictions", False),
				default=False,
			),
		)
		sizer.Add(self.numberAcceptCheckbox, border=10, flag=wx.BOTTOM)
		sizer.Add(
			wx.StaticText(
				self,
				label="Number-key acceptance window in seconds (1-10):",
			),
			border=10,
			flag=wx.TOP | wx.BOTTOM,
		)
		self.numberTimeoutSpinner = wx.SpinCtrl(
			self,
			min=1,
			max=10,
			value=str(self._to_int(settings.get("numberSelectionTimeoutSeconds", 4), default=4)),
		)
		sizer.Add(self.numberTimeoutSpinner, border=10, flag=wx.BOTTOM)

		# Learning enabled
		self.learningCheckbox = wx.CheckBox(self, label="Learn from my writing")
		self.learningCheckbox.SetValue(self._to_bool(settings.get("learningEnabled", True)))
		sizer.Add(self.learningCheckbox, border=10, flag=wx.BOTTOM)

		self.forgetWordButton = wx.Button(self, label="Forget a learned word...")
		self.forgetWordButton.Bind(wx.EVT_BUTTON, lambda event: self._forget_word())
		sizer.Add(self.forgetWordButton, border=10, flag=wx.BOTTOM)
		self.clearLearningButton = wx.Button(
			self,
			label="Clear all learned data...",
		)
		self.clearLearningButton.Bind(wx.EVT_BUTTON, lambda event: self._clear_learning())
		sizer.Add(self.clearLearningButton, border=10, flag=wx.BOTTOM)

		# Kneser-Ney smoothing
		self.spaceAfterCheckbox = wx.CheckBox(
			self,
			label="Add a space after an accepted prediction",
		)
		self.spaceAfterCheckbox.SetValue(
			self._to_bool(settings.get("spaceAfterPrediction", True)),
		)
		sizer.Add(self.spaceAfterCheckbox, border=10, flag=wx.BOTTOM)

		self.capitalizeICheckbox = wx.CheckBox(
			self,
			label="Capitalize a typed standalone i to I",
		)
		self.capitalizeICheckbox.SetValue(
			self._to_bool(settings.get("capitalizeTypedI", True)),
		)
		sizer.Add(self.capitalizeICheckbox, border=10, flag=wx.BOTTOM)

		self.smoothingCheckbox = wx.CheckBox(
			self,
			label="Use Kneser-Ney smoothing (better predictions, same speed)",
		)
		self.smoothingCheckbox.SetValue(self._to_bool(settings.get("useSmoothing", True)))
		sizer.Add(self.smoothingCheckbox, border=10, flag=wx.BOTTOM)

		# LSTM neural network predictor
		if _ONNX_AVAILABLE:
			self.lstmCheckbox = wx.CheckBox(
				self,
				label="Use LSTM neural network predictor\n(also requires experimental bundled neural DLL below)",
			)
			self.lstmCheckbox.SetValue(self._to_bool(settings.get("useLstm", False)))
			sizer.Add(self.lstmCheckbox, border=10, flag=wx.BOTTOM)
			self.experimentalNeuralCheckbox = wx.CheckBox(
				self,
				label="Enable experimental bundled neural DLL\n(test only; can crash NVDA, leave off unless testing)",
			)
			self.experimentalNeuralCheckbox.SetValue(
				self._to_bool(settings.get("useExperimentalBundledNeural", False)),
			)
			sizer.Add(self.experimentalNeuralCheckbox, border=10, flag=wx.BOTTOM)

		# Disable in terminals
		self.terminalCheckbox = wx.CheckBox(self, label="Disable in terminal applications")
		self.terminalCheckbox.SetValue(self._to_bool(settings.get("disableInTerminals", True)))
		sizer.Add(self.terminalCheckbox, border=10, flag=wx.BOTTOM)

		# Application lists. The default keeps the old behavior: work
		# everywhere except excluded apps. The other mode is an allowlist
		# for people who only want prediction in chosen applications.
		sizer.Add(
			wx.StaticText(self, label="Applications where prediction works:"),
			border=10,
			flag=wx.TOP | wx.BOTTOM,
		)
		self.appListModeChoice = wx.Choice(
			self,
			choices=[
				"All applications except the excluded list",
				"Only applications in the allowed list",
			],
		)
		self.appListModeChoice.SetSelection(
			1 if settings.get("appListMode") == APP_LIST_ONLY_ALLOWED else 0,
		)
		sizer.Add(self.appListModeChoice, border=10, flag=wx.BOTTOM)
		sizer.Add(
			wx.StaticText(
				self,
				label="Enter app names separated by commas. winword,\nwinword.exe, and a full path all work. For a browser,\nthe browser name covers every site in that browser.",
			),
			border=5,
			flag=wx.BOTTOM,
		)
		sizer.Add(wx.StaticText(self, label="Allowed applications:"), border=5, flag=wx.BOTTOM)
		self.allowedAppsText = wx.TextCtrl(
			self,
			value=str(settings.get("allowedApps", "")),
			size=(400, -1),
		)
		sizer.Add(self.allowedAppsText, border=5, flag=wx.EXPAND | wx.BOTTOM)
		self.addLastAppToAllowedButton = wx.Button(
			self,
			label="Add last used application to allowed list",
		)
		self.addLastAppToAllowedButton.Bind(
			wx.EVT_BUTTON,
			lambda event: self._add_last_app(self.allowedAppsText),
		)
		sizer.Add(self.addLastAppToAllowedButton, border=10, flag=wx.BOTTOM)

		sizer.Add(wx.StaticText(self, label="Excluded applications:"), border=5, flag=wx.BOTTOM)
		self.disabledAppsText = wx.TextCtrl(
			self,
			value=str(settings.get("disabledApps", "")),
			size=(400, -1),
		)
		sizer.Add(self.disabledAppsText, border=5, flag=wx.EXPAND | wx.BOTTOM)
		self.addLastAppToExcludedButton = wx.Button(
			self,
			label="Add last used application to excluded list",
		)
		self.addLastAppToExcludedButton.Bind(
			wx.EVT_BUTTON,
			lambda event: self._add_last_app(self.disabledAppsText),
		)
		sizer.Add(self.addLastAppToExcludedButton, border=10, flag=wx.BOTTOM)

	def _forget_word(self):
		plugin = SettingsPanel._plugin
		if not plugin:
			ui.message("Word Predictor is not running")
			return
		dialog = wx.TextEntryDialog(
			self,
			"Type the learned word to forget:",
			"Forget a learned word",
		)
		try:
			if dialog.ShowModal() != wx.ID_OK:
				return
			word = dialog.GetValue().strip()
		finally:
			dialog.Destroy()
		if word:
			plugin._forget_learned_word(word)

	def _clear_learning(self):
		plugin = SettingsPanel._plugin
		if not plugin:
			ui.message("Word Predictor is not running")
			return
		dialog = wx.MessageDialog(
			self,
			"Clear all words and patterns Word Predictor learned from your typing? "
			"The built-in dictionary will stay.",
			"Clear all learned data",
			wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
		)
		try:
			confirmed = dialog.ShowModal() == wx.ID_YES
		finally:
			dialog.Destroy()
		if confirmed:
			plugin._clear_all_learning()

	def _add_last_app(self, text_ctrl):
		"""Append the last non-NVDA app the plugin saw to a list field."""
		plugin = SettingsPanel._plugin
		app_name = getattr(plugin, "_last_app_name", "") if plugin else ""
		if not app_name:
			ui.message("No application recorded yet. Use the application first, then reopen settings.")
			return
		existing = GlobalPlugin._parse_app_list(text_ctrl.GetValue())
		if app_name in existing:
			ui.message(f"{app_name} is already in this list")
			return
		current = text_ctrl.GetValue().strip()
		text_ctrl.SetValue(f"{current}, {app_name}" if current else app_name)
		ui.message(f"Added {app_name}")

	def onSave(self):
		"""Save settings when the user clicks OK or Apply."""
		settings = config.conf[CONFIG_KEY]
		settings["enabled"] = self.enabledCheckbox.IsChecked()
		settings["maxPredictions"] = int(self.predictionsSpinner.GetValue())
		settings["beepBeforePredictions"] = self.beepCheckbox.IsChecked()
		settings["announceAutomaticPredictions"] = self.announceAutomaticCheckbox.IsChecked()
		settings["announcePartialPredictions"] = self.announcePartialCheckbox.IsChecked()
		settings["predictionPitchOffset"] = int(self.predictionPitchSpinner.GetValue())
		settings["partialAnnouncementDelayMs"] = int(self.partialDelaySpinner.GetValue())
		settings["concisePartialAnnouncements"] = self.concisePartialCheckbox.IsChecked()
		settings["tabAcceptsPartialPrediction"] = self.tabAcceptCheckbox.IsChecked()
		settings["numberKeysAcceptAnnouncedPredictions"] = self.numberAcceptCheckbox.IsChecked()
		settings["numberSelectionTimeoutSeconds"] = int(self.numberTimeoutSpinner.GetValue())
		settings["learningEnabled"] = self.learningCheckbox.IsChecked()
		settings["spaceAfterPrediction"] = self.spaceAfterCheckbox.IsChecked()
		settings["capitalizeTypedI"] = self.capitalizeICheckbox.IsChecked()
		settings["useSmoothing"] = self.smoothingCheckbox.IsChecked()
		if _ONNX_AVAILABLE:
			settings["useLstm"] = self.lstmCheckbox.IsChecked()
			settings["useExperimentalBundledNeural"] = self.experimentalNeuralCheckbox.IsChecked()
		settings["disableInTerminals"] = self.terminalCheckbox.IsChecked()
		settings["appListMode"] = (
			APP_LIST_ONLY_ALLOWED
			if self.appListModeChoice.GetSelection() == 1
			else APP_LIST_ALL_EXCEPT_EXCLUDED
		)
		settings["allowedApps"] = self.allowedAppsText.GetValue()
		settings["disabledApps"] = self.disabledAppsText.GetValue()

		# Apply settings to the running plugin
		if SettingsPanel._plugin:
			SettingsPanel._plugin._refresh_settings()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	"""Global plugin that provides proactive word prediction for NVDA users."""

	# Bundled data file (read-only, ships with add-on)
	BUNDLED_DATA_FILE = os.path.join(os.path.dirname(__file__), "..", "data", "ngrams.json")

	# Learned data file (writable, in NVDA user config directory)
	@property
	def _learned_data_file(self):
		"""Path to the learned n-gram data in NVDA's user config."""
		return os.path.join(globalVars.appArgs.configPath, "wordPredictor_learned.json")

	@property
	def _personal_data_file(self):
		return os.path.join(globalVars.appArgs.configPath, "wordPredictor_personal.json")

	@property
	def _learning_delta_file(self):
		return os.path.join(globalVars.appArgs.configPath, "wordPredictor_learned_delta.json")

	# Minimum characters before partial-word prediction kicks in
	MIN_PARTIAL_LENGTH = 2

	# In editors that deliver both the Space key gesture and a typed
	# space character (Notepad), the typed character follows the key
	# almost immediately. Ignore a typed space this soon after the
	# Space key script handled the same press, so one press ends the
	# word exactly once. Editors that deliver no typed space at all
	# (QuickMail, all compose modes) rely on the key script alone.
	SPACE_KEY_DEDUPE_SECONDS = 0.3

	# Caret events also fire for ordinary typing and synthetic
	# insertion. Ignore caret events that closely follow typing,
	# and delay other resets briefly so a typed character that
	# arrives just after its caret event can cancel the reset.
	# External caret movement (arrows, Home/End, PageUp/PageDown,
	# mouse click) produces no typed character, so it still resets.
	CARET_TYPING_IGNORE_SECONDS = 0.35
	CARET_RESET_DELAY_MS = 75

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		# Set plugin reference for the settings panel
		SettingsPanel._plugin = self
		config.conf.spec[CONFIG_KEY] = CONFIG_SPEC

		self._word_buffer = []  # Last 8 completed words (supports LSTM context window)
		self._current_word = ""  # Word currently being typed
		self._predictions = []  # Current list of predictions
		self._partial_predictions = []  # Predictions for partial word
		self._terminal_cache = {}  # Cache for terminal detection
		self._model = KneserNeyModel()
		self._last_app_name = ""
		self._prediction_app_name = ""
		self._partial_announce_generation = 0
		self._last_announced_partials = []
		self._number_selection_until = 0.0
		self._number_selection_is_partial = False
		self._inserting_prediction = False
		self._synthetic_chars = deque()
		self._typing_generation = 0
		self._token_invalid = False
		self._pending_word = ""
		self._pending_ending_char = None
		self._cleanup_generation = 0
		self._prediction_space_pending = False
		self._last_space_key_handled_at = 0.0
		self._last_typing_activity_at = 0.0
		self._caret_reset_generation = 0
		self._space_key_bound = False
		self._lstm_predictor = None
		self._lstm_init_state = "not_started"
		self._lstm_init_generation = 0
		self._lstm_init_lock = threading.Lock()
		self._refresh_settings()
		# Never load the native neural DLL during global-plugin
		# initialization. Test7 did so and an OrtApi index error stopped
		# NVDA before speech. Even with the corrected table, native
		# loading is separately opt-in and deferred until after startup.
		if self._neural_native_allowed():
			wx.CallLater(5000, self._schedule_lstm_init)
		self._save_lock = threading.Lock()
		self._save_thread = None
		self._save_pending = False
		self._last_learning_save = time.monotonic()
		self._dirty = False  # True when n-grams have been modified
		self._last_ending_char = None  # Last punctuation that ended a word (for spacing/capitalization)
		# Register settings panel with NVDA
		gui.settingsDialogs.NVDASettingsDialog.categoryClasses.append(SettingsPanel)
		# Load n-grams
		self._load_ngrams()

	def _refresh_settings(self):
		"""Load typed settings from NVDA config into cached fields."""
		settings = config.conf[CONFIG_KEY]

		def to_bool(val, default=True):
			if isinstance(val, bool):
				return val
			if isinstance(val, str):
				return val.lower() in ("true", "1", "yes")
			return default

		try:
			max_predictions = int(settings.get("maxPredictions", 5))
		except (TypeError, ValueError):
			max_predictions = 5
		self._enabled = to_bool(settings.get("enabled", True))
		self._max_predictions = max(1, min(10, max_predictions))
		self._beep_enabled = to_bool(settings.get("beepBeforePredictions", True))
		self._announce_automatic = to_bool(settings.get("announceAutomaticPredictions", True))
		self._announce_partial = to_bool(
			settings.get("announcePartialPredictions", False),
			default=False,
		)
		try:
			pitch_offset = int(settings.get("predictionPitchOffset", 0))
		except (TypeError, ValueError):
			pitch_offset = 0
		self._prediction_pitch_offset = max(-50, min(100, pitch_offset))
		try:
			partial_delay = int(settings.get("partialAnnouncementDelayMs", 150))
		except (TypeError, ValueError):
			partial_delay = 150
		self._partial_announcement_delay_ms = max(0, min(1000, partial_delay))
		self._concise_partial_announcements = to_bool(
			settings.get("concisePartialAnnouncements", False),
			default=False,
		)
		self._tab_accepts_partial = to_bool(
			settings.get("tabAcceptsPartialPrediction", False),
			default=False,
		)
		self._number_keys_accept = to_bool(
			settings.get("numberKeysAcceptAnnouncedPredictions", False),
			default=False,
		)
		try:
			number_timeout = int(settings.get("numberSelectionTimeoutSeconds", 4))
		except (TypeError, ValueError):
			number_timeout = 4
		self._number_selection_timeout_seconds = max(1, min(10, number_timeout))
		self._learning_enabled = to_bool(settings.get("learningEnabled", True))
		self._disable_in_terminals = to_bool(settings.get("disableInTerminals", True))
		self._app_list_mode = (
			APP_LIST_ONLY_ALLOWED
			if settings.get("appListMode") == APP_LIST_ONLY_ALLOWED
			else APP_LIST_ALL_EXCEPT_EXCLUDED
		)
		self._allowed_app_names = self._parse_app_list(settings.get("allowedApps", ""))
		self._disabled_app_names = self._parse_app_list(settings.get("disabledApps", ""))
		self._model.set_smoothing(to_bool(settings.get("useSmoothing", True)))
		self._use_lstm = to_bool(settings.get("useLstm", False), default=False)
		self._use_experimental_bundled_neural = to_bool(
			settings.get("useExperimentalBundledNeural", False),
			default=False,
		)
		self._space_after_prediction = to_bool(settings.get("spaceAfterPrediction", True))
		self._capitalize_typed_i = to_bool(settings.get("capitalizeTypedI", True))
		self._clear_prediction_state()
		# Space is bound only while focus is in a predictable edit
		# field; a settings change (including disabling prediction)
		# must re-evaluate that immediately.
		self._update_space_key_binding()

	def _neural_native_allowed(self):
		"""True only for explicit experimental native-neural opt-in."""
		return bool(
			_ONNX_AVAILABLE
			and getattr(self, "_enabled", False)
			and getattr(self, "_use_lstm", False)
			and getattr(self, "_use_experimental_bundled_neural", False),
		)

	def _schedule_lstm_init(self):
		"""Start deferred neural loading off NVDA's main thread."""
		if not self._neural_native_allowed():
			return False
		with self._lstm_init_lock:
			if self._lstm_init_state in ("loading", "ready", "failed"):
				return False
			self._lstm_init_state = "loading"
			self._lstm_init_generation += 1
			generation = self._lstm_init_generation
		thread = threading.Thread(
			target=self._load_lstm_predictor,
			args=(generation,),
			name="WordPredictorNeuralInit",
			daemon=True,
		)
		thread.start()
		return True

	def _load_lstm_predictor(self, generation):
		"""Construct the neural predictor in a background thread."""
		predictor = None
		try:
			addon_dir = os.path.dirname(os.path.dirname(__file__))
			model_path = os.path.join(addon_dir, "data", "wordpredictor_slm_v2.onnx")
			vocab_path = os.path.join(
				addon_dir,
				"data",
				"wordpredictor_slm_v2_vocab.json",
			)
			dll_dir = os.path.join(addon_dir, "lib")
			if os.path.exists(model_path) and os.path.exists(vocab_path):
				predictor = OnnxLstmPredictor(
					model_path,
					vocab_path,
					dll_dir=dll_dir,
					allow_native=True,
				)
				if not predictor.available:
					predictor = None
		except Exception:
			log.exception("WordPredictor deferred neural initialization failed")
			predictor = None
		with self._lstm_init_lock:
			if generation != self._lstm_init_generation:
				return
			self._lstm_predictor = predictor
			self._lstm_init_state = "ready" if predictor else "failed"
		if predictor:
			log.info("WordPredictor experimental neural predictor loaded")
		else:
			log.warning("WordPredictor neural predictor unavailable; using n-grams")

	def _clear_prediction_state(self):
		"""Forget the current word and suggestions, e.g. after focus moves."""
		self._current_word = ""
		self._token_invalid = False
		self._pending_word = ""
		self._pending_ending_char = None
		self._cleanup_generation = getattr(self, "_cleanup_generation", 0) + 1
		self._predictions = []
		self._partial_predictions = []
		self._prediction_app_name = ""
		self._last_announced_partials = []
		self._number_selection_until = 0.0
		self._partial_announce_generation += 1

	def _reset_after_cursor_move(self):
		"""Forget word/context after arrows, Home/End, or similar."""
		self._typing_generation = getattr(self, "_typing_generation", 0) + 1
		self._word_buffer = []
		self._last_ending_char = None
		self._prediction_space_pending = False
		self._clear_prediction_state()
		self._disarm_number_selection()

	def _note_typing_activity(self, now=None):
		"""Mark typing/insertion and cancel any pending caret reset."""
		if now is None:
			now = time.monotonic()
		self._last_typing_activity_at = now
		self._caret_reset_generation = getattr(self, "_caret_reset_generation", 0) + 1

	def event_caret(self, obj, nextHandler):
		"""Reset context after external caret movement, without intercepting keys.

		WordPredictor must not bind arrows, Home/End, or
		PageUp/PageDown: a global-plugin script that calls
		gesture.send() bypasses NVDA EditableText scripts, so the
		caret moves but NVDA never speaks the character or line.
		Caret events are non-intercepting. Typing and synthetic
		insertion also move the caret, so resets are suppressed
		near typing activity and delayed briefly; a typed
		character arriving after its caret event cancels the
		pending reset. Arrow/Home/End/PageUp/PageDown and mouse
		clicks produce no typed character, so they still reset.
		"""
		nextHandler()
		try:
			if not self._can_predict_space_key(obj):
				return
			now = time.monotonic()
			last_typing = getattr(self, "_last_typing_activity_at", 0.0)
			if last_typing and now - last_typing <= self.CARET_TYPING_IGNORE_SECONDS:
				return
			# Cancel deferred acceptance promptly if this was an
			# arrow/click, while the full context reset waits to
			# see whether a typed character follows.
			self._typing_generation = getattr(self, "_typing_generation", 0) + 1
			self._caret_reset_generation = getattr(self, "_caret_reset_generation", 0) + 1
			generation = self._caret_reset_generation

			def reset_if_external():
				if generation == getattr(self, "_caret_reset_generation", 0):
					self._reset_after_cursor_move()

			wx.CallLater(self.CARET_RESET_DELAY_MS, reset_if_external)
		except Exception:
			pass

	@staticmethod
	def _normalize_app_name(raw):
		"""Normalize an app name from NVDA or from user-entered text.

		NVDA reports names such as ``winword``. Users reasonably enter
		``winword.exe`` or a full path, so accept all of those forms.
		"""
		if not isinstance(raw, str):
			return ""
		name = raw.strip().strip('"').strip("'").strip()
		name = name.replace("\\", "/").rstrip("/")
		name = name.rsplit("/", 1)[-1].strip().lower()
		if name.endswith(".exe"):
			name = name[:-4]
		return name

	@classmethod
	def _parse_app_list(cls, raw):
		"""Parse comma, semicolon, or newline separated app names."""
		if not raw or not isinstance(raw, str):
			return frozenset()
		names = set()
		for item in raw.replace("\n", ",").replace(";", ",").split(","):
			item = item.strip()
			if item and not item.startswith("#"):
				name = cls._normalize_app_name(item)
				if name:
					names.add(name)
		return frozenset(names)

	# Backward-compatible name used by older code paths/tests.
	_parse_disabled_apps = _parse_app_list

	def _current_app_name(self, obj=None):
		try:
			obj = obj or api.getFocusObject()
			if not obj or not obj.appModule:
				return ""
			return self._normalize_app_name(obj.appModule.appName)
		except Exception:
			return ""

	def _is_edit_field(self, obj=None, include_focus=True):
		"""Return True only for a genuinely editable, non-protected field.

		Windows 11 Notepad and some other UIA editors expose the editing
		area as a document without an editable state, even though NVDA
		classifies the object with its EditableText behavior. Check that
		behavior as well as role/state. Also check the focus object and
		nearby parents because typed-character events can arrive on a
		wrapper object. Never predict or learn in read-only or
		password/protected fields, and do not treat browse mode as typing.

		With include_focus=False only obj (and its parents) count. The
		Space-key binding uses that stricter check on gainFocus, where
		api.getFocusObject() may still be the previous field and must
		not keep Space bound after focus leaves an edit field.
		"""
		try:
			from controlTypes import Role, State
			from NVDAObjects.behaviors import EditableText

			candidates = []
			sources = (obj, api.getFocusObject()) if include_focus else (obj,)
			for candidate in sources:
				if candidate is not None and candidate not in candidates:
					candidates.append(candidate)
			expanded = []
			for candidate in candidates:
				current = candidate
				for _ in range(5):
					if current is None or current in expanded:
						break
					expanded.append(current)
					current = getattr(current, "parent", None)

			# Browse mode wins over every editable candidate. The edit
			# object itself may carry no treeInterceptor while a parent
			# document does, so scan all candidates before accepting
			# any of them as editable; otherwise the child would match
			# first and browse mode would never be seen.
			for candidate in expanded:
				tree_interceptor = getattr(candidate, "treeInterceptor", None)
				if tree_interceptor is not None and not getattr(
					tree_interceptor,
					"passThrough",
					True,
				):
					return False

			for candidate in expanded:
				states = getattr(candidate, "states", set()) or set()
				if State.READONLY in states or State.PROTECTED in states:
					continue
				if isinstance(candidate, EditableText):
					return True
				if getattr(candidate, "role", None) == Role.EDITABLETEXT:
					return True
				editable_roles = {
					getattr(Role, name)
					for name in ("DOCUMENT", "COMBOBOX", "TEXTFRAME")
					if hasattr(Role, name)
				}
				if candidate.role in editable_roles and State.EDITABLE in states:
					return True
				# Modern Notepad's RichEdit document can omit both the
				# editable-text role and editable state.
				if (
					self._current_app_name(candidate) == "notepad"
					and getattr(candidate, "windowClassName", "") in ("Edit", "RichEditD2DPT")
					and getattr(candidate, "role", None) == Role.DOCUMENT
				):
					return True
			return False
		except Exception:
			return False

	def _is_terminal(self, obj=None):
		"""Check if the focused application is a terminal."""
		if not self._disable_in_terminals:
			return False
		try:
			obj = obj or api.getFocusObject()
			if not obj:
				return False
			from NVDAObjects.behaviors import Terminal

			if isinstance(obj, Terminal):
				return True
			app_name = self._current_app_name(obj)
			if not app_name:
				return False
			cached = self._terminal_cache.get(app_name)
			if cached is not None:
				return cached
			result = app_name in TERMINAL_APP_NAMES
			self._terminal_cache[app_name] = result
			return result
		except Exception:
			return False

	def _should_disable(self, obj=None):
		"""Apply terminal, excluded-list, and allowed-list rules."""
		obj = obj or api.getFocusObject()
		if self._is_terminal(obj):
			return True
		app_name = self._current_app_name(obj)
		if app_name and app_name in self._disabled_app_names:
			return True
		if self._app_list_mode == APP_LIST_ONLY_ALLOWED:
			return app_name not in self._allowed_app_names
		return False

	def _can_predict(self, obj=None):
		"""One gate for typing, on-demand prediction, and acceptance."""
		return bool(self._enabled and not self._should_disable(obj) and self._is_edit_field(obj))

	def _can_predict_space_key(self, obj=None):
		"""Gate for Space-key binding and bookkeeping.

		Same rules as _can_predict, but judged on the given/focus
		object alone, never on a possibly stale previous focus.
		"""
		obj = obj or api.getFocusObject()
		return bool(
			obj
			and self._enabled
			and not self._should_disable(obj)
			and self._is_edit_field(obj, include_focus=False),
		)

	def event_gainFocus(self, obj, nextHandler):
		"""Track the last real app and drop stale suggestions on focus change."""
		try:
			app_name = self._current_app_name(obj)
			if app_name and app_name != "nvda":
				self._last_app_name = app_name
			focus_id = id(obj) if obj is not None else None
			if app_name != self._prediction_app_name or focus_id != getattr(self, "_focus_obj_id", None):
				self._typing_generation = getattr(self, "_typing_generation", 0) + 1
				self._prediction_space_pending = False
				self._word_buffer = []
				self._last_ending_char = None
				self._clear_prediction_state()
			self._focus_obj_id = focus_id
		except Exception:
			pass
		nextHandler()
		try:
			self._update_space_key_binding(obj)
		except Exception:
			pass

	def _load_ngrams(self):
		"""Load base n-grams, then apply the small learning delta.

		Older versions rewrote the whole learned model. That file is
		still honored as the base when present; new learning is saved
		only as a delta overlay, so periodic saves stay small.
		"""
		delta = {}
		try:
			if os.path.exists(self._learning_delta_file):
				with open(self._learning_delta_file, "r", encoding="utf-8") as f:
					delta = json.load(f)
		except Exception:
			delta = {}
		loaded = False
		if not delta.get("resetLearning"):
			try:
				learned_path = self._learned_data_file
				if os.path.exists(learned_path):
					with open(learned_path, "r", encoding="utf-8") as f:
						data = json.load(f)
					self._model.load(
						data.get("bigrams", {}),
						data.get("trigrams", {}),
						data.get("personalWords", {}),
					)
					loaded = True
			except Exception:
				loaded = False
		if not loaded:
			try:
				with open(self.BUNDLED_DATA_FILE, "r", encoding="utf-8") as f:
					data = json.load(f)
				self._model.load(data.get("bigrams", {}), data.get("trigrams", {}))
			except Exception:
				self._model.load({}, {})
		if delta:
			self._model.apply_learning_delta(delta)
		self._load_personal_learning()

	def _load_personal_learning(self):
		try:
			if os.path.exists(self._personal_data_file):
				with open(self._personal_data_file, "r", encoding="utf-8") as f:
					self._model.load_personal(json.load(f))
		except Exception:
			pass

	def _save_personal_learning(self):
		"""Save small personal file immediately and atomically."""
		try:
			path = self._personal_data_file
			temp_path = path + ".tmp"
			with open(temp_path, "w", encoding="utf-8") as f:
				json.dump(self._model.personal_dict(), f)
			os.replace(temp_path, path)
			self._personal_save_error = ""
			return True
		except Exception as exc:
			self._personal_save_error = f"{type(exc).__name__}: {exc}"
			return False

	def _write_learning_delta(self, data):
		path = self._learning_delta_file
		temp_path = path + ".tmp"
		with self._save_lock:
			with open(temp_path, "w", encoding="utf-8") as f:
				json.dump(data, f)
			os.replace(temp_path, path)

	def _save_ngrams(self, wait=False):
		"""Save only learned additions, atomically and off the typing path.

		The snapshot is copied on the calling thread (the delta is
		small), then JSON writing happens in a background thread.
		Manual save and terminate pass wait=True.
		"""
		if not getattr(self, "_dirty", False) and not wait:
			return True
		data = self._model.learning_delta_dict()
		self._dirty = False
		if wait:
			thread = getattr(self, "_save_thread", None)
			if thread is not None and thread.is_alive() and thread is not threading.current_thread():
				thread.join()
			try:
				self._write_learning_delta(data)
				return True
			except Exception:
				self._dirty = True
				return False
		if getattr(self, "_save_thread", None) is not None and self._save_thread.is_alive():
			self._save_pending = True
			self._dirty = True
			return True

		def worker():
			try:
				self._write_learning_delta(data)
			except Exception:
				self._dirty = True
			finally:
				self._save_thread = None
				if getattr(self, "_save_pending", False):
					self._save_pending = False
					self._save_ngrams()

		self._save_thread = threading.Thread(
			target=worker,
			name="WordPredictorLearningSave",
			daemon=True,
		)
		self._save_thread.start()
		return True

	def _maybe_save_learning(self):
		"""Save learning periodically, not only on clean NVDA exit."""
		now = time.monotonic()
		if now - getattr(self, "_last_learning_save", 0.0) >= 300:
			self._last_learning_save = now
			self._save_ngrams()

	def _forget_learned_word(self, word):
		word = (word or "").strip()
		if not _is_learnable_word(word):
			ui.message("That is not a single learned word")
			return False
		existed = self._model.forget_word(word)
		self._dirty = True
		self._save_personal_learning()
		self._save_ngrams()
		ui.message(f"Forgot learned word {word}" if existed else f"{word} was not in learned data")
		return existed

	def _clear_all_learning(self):
		"""Reset to bundled data and clear personal vocabulary."""
		self._model.clear_personal()
		try:
			with open(self.BUNDLED_DATA_FILE, "r", encoding="utf-8") as f:
				data = json.load(f)
			self._model.load(data.get("bigrams", {}), data.get("trigrams", {}))
		except Exception:
			self._model.load({}, {})
		self._model.mark_learning_reset()
		self._word_buffer = []
		self._clear_prediction_state()
		self._dirty = True
		self._save_personal_learning()
		self._save_ngrams(wait=True)
		ui.message("Cleared all Word Predictor learned data")

	def _get_predictions(self):
		"""Get word predictions based on the current word buffer.

		When the LSTM is enabled and available, blends LSTM predictions
		(context-aware, from the neural model) with n-gram predictions
		(personalized, learned from the user's writing). The LSTM
		provides the first predictions, then n-gram fills remaining
		slots with words the LSTM didn't already suggest.
		"""
		self._prediction_app_name = self._current_app_name()
		# Get n-gram predictions (always available)
		ngram_preds = self._model.predict(self._word_buffer, self._max_predictions)

		# If LSTM is not enabled/available, just return n-gram
		if not self._neural_native_allowed():
			return ngram_preds
		if not (self._lstm_predictor and self._lstm_predictor.available):
			# First need after startup/settings change: load in the
			# background and answer this prediction with n-grams.
			self._schedule_lstm_init()
			return ngram_preds

		# Get LSTM predictions with probabilities. Any neural failure
		# disables it for this session and falls back to n-grams.
		try:
			lstm_preds = self._lstm_predictor.predict(self._word_buffer, self._max_predictions)
		except Exception:
			log.exception("WordPredictor neural prediction failed; using n-grams")
			with self._lstm_init_lock:
				self._lstm_init_state = "failed"
			return ngram_preds

		if not lstm_preds:
			return ngram_preds

		# Blend: LSTM first, then n-gram fills gaps
		blended = []
		seen = set()
		for word, _ in lstm_preds:
			if word not in seen and not self._model._is_unproven_personal(word):
				blended.append(word)
				seen.add(word)
		for word in ngram_preds:
			if word not in seen and len(blended) < self._max_predictions:
				blended.append(word)
				seen.add(word)

		return blended[: self._max_predictions]

	def _get_partial_predictions(self, partial):
		"""Get predictions for a partially typed word.

		Delegates to the model, which uses KN-smoothed probability
		when smoothing is enabled, or frequency-based ranking otherwise.
		"""
		self._prediction_app_name = self._current_app_name()
		return self._model.predict_partial(
			partial,
			self._word_buffer,
			self._max_predictions,
		)

	def _beep(self):
		"""Play the prediction alert beep if enabled."""
		if self._beep_enabled:
			tones.beep(660, 50)

	def _speak_prediction_message(self, text):
		"""Speak a prediction message, optionally at a different pitch.

		PitchCommand changes pitch for this utterance only. Some
		synthesizers ignore it, so fall back to a normal message if
		the speech sequence cannot be spoken.
		"""
		offset = getattr(self, "_prediction_pitch_offset", 0)
		# NEXT priority jumps ahead of queued typing echo without
		# interrupting the character currently speaking. Normal
		# priority left predictions waiting behind echo on some
		# synthesizers, so they arrived after the user typed past them.
		try:
			priority = speech.priorities.Spri.NEXT
		except Exception:
			priority = None
		try:
			speak = getattr(getattr(speech, "speech", speech), "speak", speech.speak)
			sequence = [PitchCommand(offset=offset), text, PitchCommand()] if offset else [text]
			if priority is None:
				speak(sequence)
			else:
				speak(sequence, priority=priority)
		except Exception:
			ui.message(text)

	def _format_predictions(self, words, prefix):
		"""Format predictions; a single prediction needs no number."""
		if len(words) == 1:
			message = words[0] + "."
		else:
			message = ". ".join(f"{i + 1}. {w}" for i, w in enumerate(words)) + "."
		if not getattr(self, "_concise_partial_announcements", False):
			message = prefix + message
		return message

	_MAIN_GESTURES: ClassVar[dict] = {
		"kb:NVDA+alt+p": "togglePrediction",
		"kb:NVDA+alt+l": "saveLearning",
		"kb:NVDA+alt+o": "onDemandPrediction",
		**{f"kb:NVDA+control+{d}": f"acceptPrediction{d}" for d in "123456789"},
		"kb:NVDA+control+0": "acceptPrediction10",
		# Space is watched directly because some editors (QuickMail in
		# every compose mode) never deliver a typed space character, so
		# word boundaries would otherwise never be seen. It is NOT bound
		# statically: _main_gestures() only includes it while focus is
		# in a predictable edit field. A static global Space binding
		# would shadow browse-mode activation/scrolling, because
		# gesture.send() bypasses NVDA scripts; even the dynamic
		# binding can go stale when browse mode is toggled without a
		# focus change, so script_spaceKey hands a browse-mode press
		# back to the tree interceptor instead of sending it raw.
		"kb:space": "spaceKey",
	}
	_DYNAMIC_GESTURES: ClassVar[dict] = {
		"kb:space": "spaceKey",
	}
	_TRANSIENT_GESTURES: ClassVar[dict] = {
		"kb:tab": "tabAcceptPartialPrediction",
		"kb:escape": "escapeDismissPredictions",
		**{f"kb:{d}": f"numberKey{d}" for d in "1234567890"},
	}

	def _main_gestures(self):
		"""Main gestures to (re)bind, with Space only when it should be live."""
		gestures = dict(self._MAIN_GESTURES)
		if not getattr(self, "_space_key_bound", False):
			for gesture in self._DYNAMIC_GESTURES:
				gestures.pop(gesture, None)
		return gestures

	def _update_space_key_binding(self, obj=None):
		"""Bind Space only while focus is in a predictable edit field.

		Called on gainFocus, on settings refresh, and on toggle. When
		focus is anywhere else (buttons, dialogs, excluded apps,
		prediction off) Space is unbound. Toggling browse mode fires
		no gainFocus, so the binding can survive into browse mode;
		script_spaceKey detects that press, unbinds, and dispatches
		it to browse mode rather than typing it.
		"""
		should_bind = self._can_predict_space_key(obj)
		if should_bind and not getattr(self, "_space_key_bound", False):
			try:
				self.bindGestures(self._DYNAMIC_GESTURES)
			except Exception:
				return
			self._space_key_bound = True
		elif not should_bind:
			# Attempt removal even if the flag says unbound, so a failed
			# removal is retried on the next focus/settings change. The
			# script's own predictable check protects Space meanwhile.
			for gesture in self._DYNAMIC_GESTURES:
				try:
					self.removeGestureBinding(gesture)
				except Exception:
					pass
			self._space_key_bound = False

	def _bind_transient_gestures(self):
		"""Bind Tab/Escape/number keys only while predictions are active.

		Static bindings shadow NVDA browse-mode keys (1-6 heading
		navigation) because gesture.send() bypasses NVDA scripts.
		"""
		if getattr(self, "_transient_bound", False):
			return
		try:
			self.bindGestures(self._TRANSIENT_GESTURES)
			self._transient_bound = True
		except Exception:
			pass

	def _unbind_transient_gestures(self):
		if not getattr(self, "_transient_bound", False):
			return
		try:
			self.clearGestureBindings()
			self.bindGestures(self._main_gestures())
		except Exception:
			pass
		self._transient_bound = False

	def _arm_number_selection(self, is_partial):
		"""Briefly let plain number keys accept announced predictions."""
		if getattr(self, "_number_keys_accept", False):
			self._number_selection_is_partial = is_partial
			timeout = getattr(self, "_number_selection_timeout_seconds", 4)
			self._number_selection_until = time.monotonic() + timeout
			self._bind_transient_gestures()
			try:
				import wx

				wx.CallLater(int(timeout * 1000) + 50, self._expire_number_selection)
			except Exception:
				pass
		elif getattr(self, "_tab_accepts_partial", False):
			self._bind_transient_gestures()

	def _expire_number_selection(self):
		if time.monotonic() > getattr(self, "_number_selection_until", 0.0):
			self._unbind_transient_gestures()

	def _disarm_number_selection(self):
		self._number_selection_until = 0.0
		self._unbind_transient_gestures()

	def _number_selection_index(self, digit, now=None):
		"""Return prediction index for a digit, or None to type it."""
		if not getattr(self, "_number_keys_accept", False) or not self._enabled:
			return None
		if now is None:
			now = time.monotonic()
		if now > getattr(self, "_number_selection_until", 0.0):
			return None
		index = 9 if digit == "0" else int(digit) - 1
		predictions = (
			self._partial_predictions
			if getattr(self, "_number_selection_is_partial", False)
			else self._predictions
		)
		if index < 0 or index >= len(predictions):
			return None
		if not self._can_predict():
			return None
		return index

	def _announce_predictions(self):
		"""Announce the current predictions through NVDA speech."""
		if not self._enabled or not self._predictions:
			return

		self._speak_prediction_message(self._format_predictions(self._predictions, "Predictions: "))
		self._arm_number_selection(is_partial=False)

	def _announce_partial_predictions(self):
		"""Announce partial-word predictions through NVDA speech."""
		if not self._enabled or not self._partial_predictions:
			return

		self._speak_prediction_message(
			self._format_predictions(self._partial_predictions, "Suggestions: "),
		)
		self._arm_number_selection(is_partial=True)

	def _schedule_partial_announcement(self):
		"""Speak refined partial suggestions after a short typing pause."""
		if not self._announce_partial:
			return
		suggestions = self._partial_predictions[: self._max_predictions]
		if not suggestions or suggestions == self._last_announced_partials:
			return
		self._partial_announce_generation += 1
		generation = self._partial_announce_generation
		current_word = self._current_word

		def announce():
			if generation != self._partial_announce_generation:
				return
			if current_word != self._current_word or not self._can_predict():
				return
			current = self._partial_predictions[: self._max_predictions]
			if not current or current == self._last_announced_partials:
				return
			self._last_announced_partials = list(current)
			self._beep()
			message = self._format_predictions(current, "Suggestions: ")
			self._speak_prediction_message(message)
			self._arm_number_selection(is_partial=True)

		wx.CallLater(getattr(self, "_partial_announcement_delay_ms", 150), announce)

	def _schedule_personal_save(self):
		"""Write personal learning at most every few seconds.

		Saving on every completed word put disk writes inside the
		typed-character event, which stacked on top of heavy editors
		(HTML compose) and delayed announcements. Mark dirty and let
		a timer flush; terminate() still saves on exit.
		"""
		if getattr(self, "_personal_save_pending", False):
			return
		self._personal_save_pending = True

		def flush():
			self._personal_save_pending = False
			self._save_personal_learning()

		try:
			wx.CallLater(5000, flush)
		except Exception:
			self._personal_save_pending = False
			self._save_personal_learning()

	def _queue_synthetic_chars(self, chars, now=None):
		"""Remember exact characters we are about to inject.

		Typed-character events matching the head of this queue are our
		own insertion. Anything else is real typing and is tracked,
		even if it arrives immediately after acceptance.
		"""
		if now is None:
			now = time.monotonic()
		queue = getattr(self, "_synthetic_chars", None)
		if queue is None:
			queue = self._synthetic_chars = deque()
		self._note_typing_activity(now)
		for ch in chars:
			queue.append((ch, now + 0.25))
		self._inserting_prediction = bool(queue)

	def _consume_synthetic_char(self, ch, now=None):
		if now is None:
			now = time.monotonic()
		queue = getattr(self, "_synthetic_chars", None)
		if not queue:
			# Compatibility with older state/tests that set only the flag.
			return bool(getattr(self, "_inserting_prediction", False))
		while queue and queue[0][1] < now:
			queue.popleft()
		self._inserting_prediction = bool(queue)
		# Resync if an editor drops an early synthetic event (for
		# example a backspace) but delivers a later one.
		for index, (expected, _expires) in enumerate(list(queue)[:4]):
			if expected == ch:
				for _ in range(index + 1):
					queue.popleft()
				self._inserting_prediction = bool(queue)
				return True
		return False

	def _send_synthetic_keys(self, keys, typed_chars):
		self._queue_synthetic_chars(typed_chars)
		for key in keys:
			keyboardHandler.KeyboardInputGesture.fromName(key).send()

	def _learn_from_word(
		self,
		word,
		count_personal=True,
		append_context=True,
		context_buffer=None,
		train_model=True,
	):
		"""Record a completed word in context and, if enabled, learning.

		Context must update even when learning is off; otherwise every
		prediction keeps using stale context.
		"""
		if not _is_learnable_word(word):
			# Overlong: likely a phrase whose spaces never arrived.
			# Do not learn it and do not let it pollute the context.
			return
		form = word
		word = word.lower()
		if self._learning_enabled and train_model:
			self._model.learn(
				word,
				self._word_buffer if context_buffer is None else context_buffer,
				form=form,
				count_personal=count_personal,
			)
			self._dirty = True
			self._schedule_personal_save()
			self._maybe_save_learning()
		if append_context:
			self._word_buffer.append(word)
			if len(self._word_buffer) > 8:
				self._word_buffer.pop(0)

	def _accept_prediction(self, index, is_partial=False):
		"""Insert a predicted word into the current text field.

		For partial predictions, we need to type only the remaining
		characters (the part the user hasn't typed yet).

		The prediction gesture includes NVDA+Control, so the Control
		key is still physically held down when this script runs. We
		must explicitly release it before sending character keystrokes,
		otherwise the OS interprets the characters as Control+letter
		shortcuts (Ctrl+S = save, Ctrl+H = history, etc.).

		We also defer the typing slightly (TYPE_DELAY_MS) to give the
		NVDA modifier key time to release, since NVDA's own key handling
		may not have completed the key-up by the time our script runs.
		"""
		if not self._can_predict():
			return
		if self._prediction_app_name and self._prediction_app_name != self._current_app_name():
			self._clear_prediction_state()
			return
		predictions = self._partial_predictions if is_partial else self._predictions
		if index < 0 or index >= len(predictions):
			return

		word = predictions[index]
		if is_partial and not word.lower().startswith(self._current_word.lower()):
			# Never slice a stale suggestion by the current word length.
			self._partial_predictions = self._get_partial_predictions(self._current_word)
			ui.message("Suggestions changed. Please choose again.")
			return

		# Capitalize "I" if it's a standalone word
		if word == "i":
			word = "I"

		# Determine if we need a leading space and/or capitalization
		# based on what punctuation ended the previous word.
		need_leading_space = False
		capitalize = False

		if not is_partial and self._last_ending_char:
			if self._last_ending_char in SENTENCE_ENDING_PUNCT:
				# After . ! ? : add space + capitalize
				need_leading_space = True
				capitalize = True
			elif self._last_ending_char in CLAUSE_ENDING_PUNCT:
				# After , ; : : add space, no capitalization
				need_leading_space = True

		# Apply capitalization for sentence start
		if capitalize and word:
			word = word[0].upper() + word[1:]

		# All-caps typed prefix means an acronym: NV + nvda -> NVDA.
		if is_partial and len(self._current_word) >= 2 and self._current_word.isupper():
			word = word.upper()
		# For partial predictions, only type the remaining characters
		if is_partial and self._current_word:
			chars_to_type = word[len(self._current_word) :]
		else:
			chars_to_type = word

		# Build the full sequence to type (leading space + word chars)
		if need_leading_space and not is_partial:
			chars_to_type = " " + chars_to_type

		# Do not mutate learning/context yet. Insertion is deferred
		# while modifiers release; if real typing, focus, or cursor
		# movement happens in that window, inserting would scramble
		# text, so cancel instead and leave the user's typing alone.
		typing_generation = getattr(self, "_typing_generation", 0)
		accepted_app = self._current_app_name()
		accepted_current_word = self._current_word
		self._disarm_number_selection()

		def _do_type(retry_count=0):
			import winUser

			if (
				typing_generation != getattr(self, "_typing_generation", 0)
				or accepted_current_word != self._current_word
				or accepted_app != self._current_app_name()
				or not self._can_predict()
			):
				ui.message("Prediction not inserted because typing continued")
				return
			if winUser.getAsyncKeyState(winUser.VK_CONTROL) & 0x8000:
				if retry_count < 20:
					wx.CallLater(50, lambda: _do_type(retry_count + 1))
					return
				ui.message("Unable to insert prediction")
				return

			# Record the full accepted word explicitly. Synthetic suffix
			# characters must not be learned as if they were the whole
			# word, and accepted predictions do not count toward
			# personal vocabulary.
			self._commit_pending_word()
			self._learn_from_word(word, count_personal=False, train_model=False)
			self._last_ending_char = None
			self._clear_prediction_state()
			keys = []
			typed_chars = []
			for char in chars_to_type:
				typed_chars.append(char)
				if char == " ":
					keys.append("space")
				elif char.isupper():
					keys.append(f"shift+{char.lower()}")
				elif char == "'":
					keys.append("'")
				else:
					keys.append(char)
			if getattr(self, "_space_after_prediction", True):
				keys.append("space")
				typed_chars.append(" ")
				self._prediction_space_pending = True
			self._send_synthetic_keys(keys, typed_chars)
			ui.message(f"Inserted: {word}")

		wx.CallLater(TYPE_DELAY_MS, _do_type)

	def _commit_pending_word(self):
		"""Learn a punctuation-ended word once a boundary confirms it."""
		pending = getattr(self, "_pending_word", "")
		if not pending:
			return False
		self._pending_word = ""
		self._pending_ending_char = None
		context = (
			self._word_buffer[:-1]
			if self._word_buffer and self._word_buffer[-1] == pending.lower()
			else self._word_buffer
		)
		self._learn_from_word(pending, append_context=False, context_buffer=context)
		return True

	def _discard_pending_word(self):
		pending = getattr(self, "_pending_word", "")
		if pending and self._word_buffer and self._word_buffer[-1] == pending.lower():
			self._word_buffer.pop()
		self._pending_word = ""
		self._pending_ending_char = None

	def _schedule_synthetic_cleanup(self, keys, typed_chars):
		"""Delay backspace cleanup briefly; cancel if typing continues."""
		self._cleanup_generation = getattr(self, "_cleanup_generation", 0) + 1
		generation = self._cleanup_generation

		def cleanup():
			if generation != getattr(self, "_cleanup_generation", 0):
				return
			self._send_synthetic_keys(keys, typed_chars)

		try:
			wx.CallLater(50, cleanup)
		except Exception:
			cleanup()

	def _end_word_on_space(self):
		"""End the current word; the space is already in the text.

		Shared by the typed-space path and the Space-key script, so
		both behave identically: capitalize standalone "i", learn the
		word, clear partials, predict and announce the next word.
		Returns True if a word was ended.
		"""
		if getattr(self, "_pending_word", ""):
			self._commit_pending_word()
			self._current_word = ""
			self._token_invalid = False
			self._partial_predictions = []
			self._last_announced_partials = []
			self._last_ending_char = None
			self._predictions = self._get_predictions()
			if self._predictions and self._announce_automatic:
				self._beep()
				self._announce_predictions()
			return True
		if getattr(self, "_token_invalid", False):
			self._token_invalid = False
			self._current_word = ""
			self._partial_predictions = []
			self._predictions = []
			return True
		if not getattr(self, "_current_word", ""):
			self._last_ending_char = None
			return False
		if self._current_word == "i" and getattr(self, "_capitalize_typed_i", True):
			# Text is now "i ". Delay the backspace cleanup briefly
			# and cancel it if typing continues, so backspaces can
			# never delete newer characters.
			self._schedule_synthetic_cleanup(
				["backspace", "backspace", "shift+i", "space"],
				["\x08", "\x08", "I", " "],
			)
			self._current_word = "I"
		self._learn_from_word(self._current_word)
		self._current_word = ""
		self._partial_predictions = []
		self._last_announced_partials = []
		self._last_ending_char = None
		self._predictions = self._get_predictions()
		if self._predictions and self._announce_automatic:
			self._beep()
			self._announce_predictions()
		return True

	@scriptHandler.script(
		gesture="kb:NVDA+alt+p",
		description="Toggle word prediction on or off",
		category=SCRIPT_CATEGORY,
	)
	def script_togglePrediction(self, gesture):
		self._enabled = not self._enabled
		config.conf[CONFIG_KEY]["enabled"] = self._enabled
		if self._enabled:
			ui.message("Word prediction on")
		else:
			ui.message("Word prediction off")
			self._clear_prediction_state()
		self._update_space_key_binding()

	@scriptHandler.script(
		gesture="kb:NVDA+alt+l",
		description="Save learned word prediction data to disk",
		category=SCRIPT_CATEGORY,
	)
	def script_saveLearning(self, gesture):
		self._save_personal_learning()
		self._dirty = True
		self._save_ngrams(wait=True)
		ui.message("Word prediction learning saved")

	@scriptHandler.script(
		gesture="kb:NVDA+alt+c",
		description="Clear learned personal vocabulary (press twice to confirm)",
		category=SCRIPT_CATEGORY,
	)
	def script_clearPersonalLearning(self, gesture):
		"""Forget personal words learned from typing; dictionary stays.

		First press warns and arms confirmation for 10 seconds; second
		press within that window clears. For cleaning up learned typos
		or words learned while a bug broke word boundaries.
		"""
		import time

		now = time.monotonic()
		armed = getattr(self, "_clear_personal_armed_until", 0)
		if now > armed:
			self._clear_personal_armed_until = now + 10
			count, _top = self._model.personal_word_summary()
			ui.message(
				f"Press NVDA Alt C again within 10 seconds to clear "
				f"{count} learned personal words. Built-in dictionary stays.",
			)
			return
		self._clear_personal_armed_until = 0
		cleared = self._model.clear_personal()
		self._dirty = True
		self._save_personal_learning()
		ui.message(f"Cleared {cleared} learned personal words")

	@scriptHandler.script(
		description="Forget a learned word",
		category=SCRIPT_CATEGORY,
	)
	def script_forgetLearnedWord(self, gesture):
		dialog = wx.TextEntryDialog(
			gui.mainFrame,
			"Type the learned word to forget:",
			"Forget a learned word",
		)
		try:
			if dialog.ShowModal() != wx.ID_OK:
				return
			word = dialog.GetValue().strip()
		finally:
			dialog.Destroy()
		if word:
			self._forget_learned_word(word)

	@scriptHandler.script(
		description="Clear all learned data (press twice to confirm)",
		category=SCRIPT_CATEGORY,
	)
	def script_clearAllLearning(self, gesture):
		now = time.monotonic()
		armed = getattr(self, "_clear_all_armed_until", 0)
		if now > armed:
			self._clear_all_armed_until = now + 10
			ui.message(
				"Press the clear all learned data command again within "
				"10 seconds to confirm. Built-in dictionary stays.",
			)
			return
		self._clear_all_armed_until = 0
		self._clear_all_learning()

	@scriptHandler.script(
		gesture="kb:NVDA+alt+o",
		description="Request word predictions on demand",
		category=SCRIPT_CATEGORY,
	)
	def script_onDemandPrediction(self, gesture):
		"""Request predictions manually without waiting for space."""
		if not self._can_predict():
			return

		# If we're in the middle of typing a word, get partial predictions
		if self._current_word and len(self._current_word) >= self.MIN_PARTIAL_LENGTH:
			self._partial_predictions = self._get_partial_predictions(self._current_word)
			if self._partial_predictions:
				self._predictions = []  # Clear full predictions
				self._beep()
				self._announce_partial_predictions()
			else:
				# No partial matches, try full predictions for the context
				self._predictions = self._get_predictions()
				if self._predictions:
					self._partial_predictions = []
					self._beep()
					self._announce_predictions()
				else:
					ui.message("No predictions available")
		else:
			# No current word, get full next-word predictions
			self._predictions = self._get_predictions()
			if self._predictions:
				self._partial_predictions = []
				self._beep()
				self._announce_predictions()
			else:
				ui.message("No predictions available")

	@scriptHandler.script(
		description="Accept the first prediction",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptFirstPrediction(self, gesture):
		"""Accept the top suggestion through an assignable command.

		No default gesture is assigned. A user who needs one-handed
		acceptance can assign a key that is safe in their applications
		through NVDA Input Gestures, instead of the add-on silently
		stealing Tab navigation or Space typing.
		"""
		if self._partial_predictions:
			self._accept_prediction(0, is_partial=True)
		elif self._predictions:
			self._accept_prediction(0)

	def _tab_should_accept_partial(self):
		"""True only for opt-in Tab acceptance of an active partial."""
		return bool(
			getattr(self, "_tab_accepts_partial", False)
			and self._enabled
			and len(getattr(self, "_current_word", "")) >= self.MIN_PARTIAL_LENGTH
			and getattr(self, "_partial_predictions", [])
			and self._can_predict(),
		)

	def _dismiss_predictions(self):
		"""Dismiss current predictions without clearing the typed word."""
		had_predictions = bool(getattr(self, "_partial_predictions", []) or getattr(self, "_predictions", []))
		self._partial_predictions = []
		self._predictions = []
		self._last_announced_partials = []
		self._disarm_number_selection()
		self._partial_announce_generation += 1
		return had_predictions

	@scriptHandler.script(
		description="Accept the first partial-word prediction with Tab",
		category=SCRIPT_CATEGORY,
	)
	def script_tabAcceptPartialPrediction(self, gesture):
		if self._tab_should_accept_partial():
			self._accept_prediction(0, is_partial=True)
		elif (
			getattr(self, "_tab_accepts_partial", False)
			and self._enabled
			and getattr(self, "_predictions", [])
			and not getattr(self, "_current_word", "")
			and self._can_predict()
		):
			self._accept_prediction(0, is_partial=False)
		else:
			gesture.send()

	@scriptHandler.script(
		description="Dismiss predictions with Escape",
		category=SCRIPT_CATEGORY,
	)
	def script_escapeDismissPredictions(self, gesture):
		self._typing_generation = getattr(self, "_typing_generation", 0) + 1
		if (
			getattr(self, "_tab_accepts_partial", False) or getattr(self, "_number_keys_accept", False)
		) and self._dismiss_predictions():
			ui.message("Predictions dismissed")
		else:
			gesture.send()

	def _dispatch_space_to_browse_mode(self, obj, gesture):
		"""Hand Space to the browse-mode tree interceptor, if active.

		Global plugins are looked up before the tree interceptor, so
		while Space is bound here it shadows browse mode's own Space
		script (activatePosition). gesture.send() cannot substitute:
		it sends the raw key to the operating system, bypassing NVDA
		scripts, so in browse mode it types a space into the focused
		edit field instead of activating the browse-cursor object.
		Executing the interceptor's script for this gesture restores
		exactly what NVDA would have done without this add-on.
		Returns True if browse mode handled the press.
		"""
		try:
			tree_interceptor = getattr(obj, "treeInterceptor", None)
			if tree_interceptor is None or getattr(
				tree_interceptor,
				"passThrough",
				True,
			):
				return False
			script = None
			get_script = getattr(tree_interceptor, "getScript", None)
			if callable(get_script):
				script = get_script(gesture)
			if script is None:
				script = getattr(tree_interceptor, "script_activatePosition", None)
			if script is None:
				return False
			scriptHandler.executeScript(script, gesture)
			return True
		except Exception:
			return False

	@scriptHandler.script(
		description="Track Space as a word boundary for word prediction",
		category=SCRIPT_CATEGORY,
	)
	def script_spaceKey(self, gesture):
		"""Watch the Space key itself for editors with no typed space.

		QuickMail delivers typed letters but zero typed spaces in
		plain, Markdown, and HTML compose (diagnostic log, Dec 2026),
		so typed-character tracking alone never sees a word boundary
		there. This script is bound only while focus is in a
		predictable edit field (see _update_space_key_binding). In a
		predictable field it sends Space through to the application
		first, then does word-end bookkeeping; it never eats the key.

		The binding can outlive its welcome: toggling browse mode
		with NVDA+Space fires no gainFocus, so Space may still be
		bound when the user presses it in browse mode. That first
		press must activate the browse-cursor object, not type, so
		the non-predictable path dispatches to browse mode instead
		of sending the raw key (see _dispatch_space_to_browse_mode).

		No default gesture is declared here on purpose: a static
		kb:space binding would shadow browse-mode Space. Binding is
		dynamic, through _MAIN_GESTURES/_main_gestures().
		"""
		obj = api.getFocusObject()
		predictable = self._can_predict_space_key(obj)
		if not predictable:
			# Focus is not an edit field we predict in (browse mode,
			# button, dialog, excluded app, prediction off). Drop the
			# binding so later presses are untouched until focus
			# returns to an edit field, then give this press to
			# browse mode if it is active; only otherwise send the
			# raw key, which is what a button or excluded app needs.
			self._update_space_key_binding(obj)
			if not self._dispatch_space_to_browse_mode(obj, gesture):
				gesture.send()
			return
		gesture.send()
		# Synthetic insertion keys do not re-enter this script, so a
		# press here is the user's own Space even immediately after an
		# insertion. Track it; it also cancels deferred acceptance
		# and delayed backspace cleanup.
		self._typing_generation = getattr(self, "_typing_generation", 0) + 1
		self._cleanup_generation = getattr(self, "_cleanup_generation", 0) + 1
		# Record before bookkeeping so the typed space that follows in
		# editors like Notepad is recognized as the same press.
		self._last_space_key_handled_at = time.monotonic()
		self._note_typing_activity(self._last_space_key_handled_at)
		# The user typed this space themselves, so it is not the
		# removable space after an accepted prediction.
		self._prediction_space_pending = False
		self._disarm_number_selection()
		app_name = self._current_app_name(obj)
		if app_name and app_name != "nvda":
			self._last_app_name = app_name
		self._prediction_app_name = app_name
		self._end_word_on_space()

	def _handle_number_key(self, digit, gesture):
		index = self._number_selection_index(digit)
		if index is None:
			gesture.send()
			return
		is_partial = self._number_selection_is_partial
		self._disarm_number_selection()
		self._accept_prediction(index, is_partial=is_partial)

	@scriptHandler.script(
		description="Accept announced prediction 1",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey1(self, gesture):
		self._handle_number_key("1", gesture)

	@scriptHandler.script(
		description="Accept announced prediction 2",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey2(self, gesture):
		self._handle_number_key("2", gesture)

	@scriptHandler.script(
		description="Accept announced prediction 3",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey3(self, gesture):
		self._handle_number_key("3", gesture)

	@scriptHandler.script(
		description="Accept announced prediction 4",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey4(self, gesture):
		self._handle_number_key("4", gesture)

	@scriptHandler.script(
		description="Accept announced prediction 5",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey5(self, gesture):
		self._handle_number_key("5", gesture)

	@scriptHandler.script(
		description="Accept announced prediction 6",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey6(self, gesture):
		self._handle_number_key("6", gesture)

	@scriptHandler.script(
		description="Accept announced prediction 7",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey7(self, gesture):
		self._handle_number_key("7", gesture)

	@scriptHandler.script(
		description="Accept announced prediction 8",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey8(self, gesture):
		self._handle_number_key("8", gesture)

	@scriptHandler.script(
		description="Accept announced prediction 9",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey9(self, gesture):
		self._handle_number_key("9", gesture)

	@scriptHandler.script(
		description="Accept announced prediction 0",
		category=SCRIPT_CATEGORY,
	)
	def script_numberKey0(self, gesture):
		self._handle_number_key("0", gesture)

	@scriptHandler.script(
		description="Add the current application to Word Predictor allowed applications",
		category=SCRIPT_CATEGORY,
	)
	def script_addCurrentAppToAllowed(self, gesture):
		app_name = self._current_app_name()
		if not app_name or app_name == "nvda":
			ui.message("No application to add")
			return
		allowed = set(self._allowed_app_names)
		allowed.add(app_name)
		config.conf[CONFIG_KEY]["allowedApps"] = ", ".join(sorted(allowed))
		self._refresh_settings()
		ui.message(f"Added {app_name} to Word Predictor allowed applications")

	@scriptHandler.script(
		description="Add the current application to Word Predictor excluded applications",
		category=SCRIPT_CATEGORY,
	)
	def script_addCurrentAppToExcluded(self, gesture):
		app_name = self._current_app_name()
		if not app_name or app_name == "nvda":
			ui.message("No application to add")
			return
		excluded = set(self._disabled_app_names)
		excluded.add(app_name)
		config.conf[CONFIG_KEY]["disabledApps"] = ", ".join(sorted(excluded))
		self._refresh_settings()
		ui.message(f"Added {app_name} to Word Predictor excluded applications")

	@scriptHandler.script(
		description="Report Word Predictor focus information for troubleshooting",
		category=SCRIPT_CATEGORY,
	)
	def script_reportFocusInformation(self, gesture):
		obj = api.getFocusObject()
		if not obj:
			ui.message("Word Predictor: no focus object")
			return
		states = ", ".join(sorted(str(state).split(".")[-1].lower() for state in obj.states))
		ui.message(
			"Word Predictor focus: "
			f"app {self._current_app_name(obj) or 'unknown'}, "
			f"role {str(obj.role).split('.')[-1].lower()}, "
			f"window class {getattr(obj, 'windowClassName', '') or 'unknown'}, "
			f"states {states or 'none'}, "
			f"prediction {'allowed' if self._can_predict(obj) else 'not allowed'}",
		)

	@scriptHandler.script(
		description="Report Word Predictor personal learning summary",
		category=SCRIPT_CATEGORY,
	)
	def script_reportPersonalLearning(self, gesture):
		count, top = self._model.personal_word_summary()
		error = getattr(self, "_personal_save_error", "")
		suffix = f" Save error: {error}" if error else ""
		if not count:
			ui.message("Word Predictor personal learning: no personal words learned yet." + suffix)
			return
		top_text = ", ".join(f"{word} {word_count}" for word, word_count in top)
		ui.message(f"Word Predictor personal learning: {count} personal words. Top: {top_text}.{suffix}")

	@scriptHandler.script(
		gesture="kb:NVDA+control+1",
		description="Accept prediction 1",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction1(self, gesture):
		if self._enabled and (self._predictions or self._partial_predictions):
			if self._partial_predictions:
				self._accept_prediction(0, is_partial=True)
			else:
				self._accept_prediction(0)

	@scriptHandler.script(
		gesture="kb:NVDA+control+2",
		description="Accept prediction 2",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction2(self, gesture):
		if self._enabled and (len(self._predictions) > 1 or len(self._partial_predictions) > 1):
			if self._partial_predictions:
				self._accept_prediction(1, is_partial=True)
			else:
				self._accept_prediction(1)

	@scriptHandler.script(
		gesture="kb:NVDA+control+3",
		description="Accept prediction 3",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction3(self, gesture):
		if self._enabled and (len(self._predictions) > 2 or len(self._partial_predictions) > 2):
			if self._partial_predictions:
				self._accept_prediction(2, is_partial=True)
			else:
				self._accept_prediction(2)

	@scriptHandler.script(
		gesture="kb:NVDA+control+4",
		description="Accept prediction 4",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction4(self, gesture):
		if self._enabled and (len(self._predictions) > 3 or len(self._partial_predictions) > 3):
			if self._partial_predictions:
				self._accept_prediction(3, is_partial=True)
			else:
				self._accept_prediction(3)

	@scriptHandler.script(
		gesture="kb:NVDA+control+5",
		description="Accept prediction 5",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction5(self, gesture):
		if self._enabled and (len(self._predictions) > 4 or len(self._partial_predictions) > 4):
			if self._partial_predictions:
				self._accept_prediction(4, is_partial=True)
			else:
				self._accept_prediction(4)

	@scriptHandler.script(
		gesture="kb:NVDA+control+6",
		description="Accept prediction 6",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction6(self, gesture):
		if self._enabled and (len(self._predictions) > 5 or len(self._partial_predictions) > 5):
			if self._partial_predictions:
				self._accept_prediction(5, is_partial=True)
			else:
				self._accept_prediction(5)

	@scriptHandler.script(
		gesture="kb:NVDA+control+7",
		description="Accept prediction 7",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction7(self, gesture):
		if self._enabled and (len(self._predictions) > 6 or len(self._partial_predictions) > 6):
			if self._partial_predictions:
				self._accept_prediction(6, is_partial=True)
			else:
				self._accept_prediction(6)

	@scriptHandler.script(
		gesture="kb:NVDA+control+8",
		description="Accept prediction 8",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction8(self, gesture):
		if self._enabled and (len(self._predictions) > 7 or len(self._partial_predictions) > 7):
			if self._partial_predictions:
				self._accept_prediction(7, is_partial=True)
			else:
				self._accept_prediction(7)

	@scriptHandler.script(
		gesture="kb:NVDA+control+9",
		description="Accept prediction 9",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction9(self, gesture):
		if self._enabled and (len(self._predictions) > 8 or len(self._partial_predictions) > 8):
			if self._partial_predictions:
				self._accept_prediction(8, is_partial=True)
			else:
				self._accept_prediction(8)

	@scriptHandler.script(
		gesture="kb:NVDA+control+0",
		description="Accept prediction 10",
		category=SCRIPT_CATEGORY,
	)
	def script_acceptPrediction10(self, gesture):
		if self._enabled and (len(self._predictions) > 9 or len(self._partial_predictions) > 9):
			if self._partial_predictions:
				self._accept_prediction(9, is_partial=True)
			else:
				self._accept_prediction(9)

	@staticmethod
	def _punctuation_gesture_name(ch):
		return {
			"!": "shift+1",
			"%": "shift+5",
			")": "shift+0",
			":": "shift+;",
			"?": "shift+/",
			"}": "shift+]",
		}.get(ch, ch)

	def event_typedCharacter(self, obj, nextHandler, ch):
		"""Track typed characters to build words and trigger predictions."""
		nextHandler()
		self._note_typing_activity()
		if self._consume_synthetic_char(ch):
			return
		# Any non-matching character is real typing. It cancels a
		# deferred acceptance and any delayed backspace cleanup.
		self._typing_generation = getattr(self, "_typing_generation", 0) + 1
		self._cleanup_generation = getattr(self, "_cleanup_generation", 0) + 1
		if ch in (" ", "\u00a0"):
			last_space_key = getattr(self, "_last_space_key_handled_at", 0.0)
			if last_space_key and time.monotonic() - last_space_key <= self.SPACE_KEY_DEDUPE_SECONDS:
				self._last_space_key_handled_at = 0.0
				return
		if getattr(self, "_prediction_space_pending", False):
			self._prediction_space_pending = False
			if ch in {".", ",", "!", "?", ";", ":", "%", ")", "]", "}", '"', "”", "’"} and self._can_predict(
				obj,
			):
				# Text is word + space + punctuation. Delay cleanup;
				# another real character cancels it, leaving the
				# space rather than deleting newer text.
				self._schedule_synthetic_cleanup(
					["backspace", "backspace", self._punctuation_gesture_name(ch)],
					["\x08", "\x08", ch],
				)
		if not ch.isdigit():
			self._disarm_number_selection()
		app_name = self._current_app_name(obj)
		if app_name and app_name != "nvda":
			self._last_app_name = app_name
		if not self._can_predict(obj):
			self._clear_prediction_state()
			return
		self._prediction_app_name = app_name

		if ch == "\x08":
			if getattr(self, "_pending_word", ""):
				self._discard_pending_word()
			if self._current_word:
				self._current_word = self._current_word[:-1]
			if not self._current_word:
				self._token_invalid = False
			if len(self._current_word) >= self.MIN_PARTIAL_LENGTH and not self._token_invalid:
				self._partial_predictions = self._get_partial_predictions(self._current_word)
				self._schedule_partial_announcement()
			else:
				self._partial_predictions = []
				self._last_announced_partials = []
				self._partial_announce_generation += 1
			return

		pending = getattr(self, "_pending_word", "")
		if pending:
			if ch.isspace():
				self._end_word_on_space()
				return
			if ch.isalpha() or ch in "'’" or ch.isdigit() or ch in "@/_#=\\":
				# The punctuation was inside an email, URL, domain,
				# filename, decimal, or similar token. Do not learn
				# the fragment before it.
				self._discard_pending_word()
				self._token_invalid = True
				self._current_word = ""
				self._predictions = []
				self._partial_predictions = []
				return
			self._commit_pending_word()

		if ch.isalpha() or ch in "'’":
			self._last_space_key_handled_at = 0.0
			if getattr(self, "_token_invalid", False):
				return
			self._current_word += ch
			if len(self._current_word) == 1:
				self._predictions = []
			if len(self._current_word) >= self.MIN_PARTIAL_LENGTH:
				self._partial_predictions = self._get_partial_predictions(self._current_word)
				self._schedule_partial_announcement()
			else:
				self._partial_predictions = []
			return

		if ch.isspace():
			self._end_word_on_space()
			return

		# Digits and token-internal symbols invalidate the whole token.
		if ch.isdigit() or ch in "@/_#=\\":
			self._token_invalid = True
			self._current_word = ""
			self._predictions = []
			self._partial_predictions = []
			self._last_announced_partials = []
			return

		if getattr(self, "_token_invalid", False):
			# Still inside an email/URL-like token until whitespace.
			return

		if self._current_word:
			word = self._current_word
			self._current_word = ""
			self._partial_predictions = []
			self._last_announced_partials = []
			self._last_ending_char = ch
			if _is_learnable_word(word):
				# Provisional context for predictions; learning waits
				# until whitespace or another boundary proves this was
				# not part of a domain, filename, or decimal.
				self._pending_word = word
				self._pending_ending_char = ch
				self._word_buffer.append(word.lower())
				if len(self._word_buffer) > 8:
					self._word_buffer.pop(0)
			self._predictions = self._get_predictions()
			if self._predictions and self._announce_automatic:
				self._beep()
				self._announce_predictions()
		else:
			self._predictions = []
			self._partial_predictions = []
			if ch in SENTENCE_ENDING_PUNCT or ch in CLAUSE_ENDING_PUNCT:
				self._last_ending_char = ch

	def terminate(self):
		"""Save learning and unregister settings panel when NVDA exits."""
		with self._lstm_init_lock:
			self._lstm_init_generation += 1
			self._lstm_init_state = "failed"
		self._save_personal_learning()
		self._dirty = True
		self._save_ngrams(wait=True)
		gui.settingsDialogs.NVDASettingsDialog.categoryClasses.remove(SettingsPanel)
		super().terminate()
