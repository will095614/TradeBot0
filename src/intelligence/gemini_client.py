"""The way to Google Gemini: one question, one answer. Without a key nothing is ever sent.

Each model has its own free requests. While those of the chosen one are used up, the light one answers. Google
is not asked again for what it has just refused: without that memory, one used-up quota once turned into
103,000 rejected requests in four and a half hours. And nobody waits for a model that is busy or says nothing
while the other one could answer.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple
import json
import logging
import random
import re
import threading
import time

import requests

from src import paths
from src.intelligence.config_manager import DEFAULT_GEMINI_MODEL, LIGHT_GEMINI_MODEL, clean_key

logger = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
# These models think before they answer, by default for long, and thoughts count as output: a short answer
# would come late or not at all. So they think as little as they accept, with tokens of their own for it.
THINKING = {"gemini-4-hydrogen": "LOW", "gemini-helium": "LOW"}
THINKING_ROOM = 8192
TRIES = 5  # for one question, while Google is only busy
# How long a model is left alone after a refusal. It doubles with every further one.
PAUSE_SEC = {"quota": 900.0, "model": 900.0, "busy": 60.0, "slow": 60.0}
LONGEST_PAUSE_SEC = 3600.0
LONG_DELAY_SEC = 60.0  # when Google wants a longer wait than this, the question is given up
SHORT_DELAY_SEC = 2.5  # the same while somebody waits for an article, or another model is free
QUIET_SEC = 25.0  # an article for which nothing comes for so long is left to the other model

Progress = Callable[[str], None]


class Refused(Exception):
    """Google said no. kind: "key", "quota", "model", "busy" or "other". delay: how long it wants us to wait."""

    def __init__(self, kind: str, status: int, delay: float = 0.0) -> None:
        super().__init__(f"HTTP {status} ({kind})")
        self.kind, self.status, self.delay = kind, status, delay


@dataclass
class _Pause:
    """How long one model is left alone, how often in a row it refused, and whether somebody is trying it again."""
    until: float = 0.0
    streak: int = 0
    probing: bool = False


def _seconds(delay: Any) -> float:
    """'67152s' or '12.5' as seconds."""
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)s?\s*", str(delay or ""))
    return float(match[1]) if match else 0.0


def refusal(status: int, body: Any, retry_after: Any = None) -> Refused:
    """What an error of Google means."""
    text = json.dumps(body).lower() if body is not None else ""
    if status in (401, 403) or "api_key_invalid" in text or "api key not valid" in text:
        return Refused("key", status)
    if status == 429 or status == 402:
        error = body.get("error") if isinstance(body, dict) else None
        details = error.get("details") if isinstance(error, dict) else None
        delays = [_seconds(d.get("retryDelay")) for d in details or [] if isinstance(d, dict)] + [_seconds(retry_after)]
        for_long = status == 402 or max(delays) >= 3600.0 or re.search(r"per.?day|daily|credit|spending cap", text)
        return Refused("quota" if for_long else "busy", status, max(delays))
    if status in (502, 503):
        return Refused("busy", status, _seconds(retry_after))
    return Refused("model" if status in (400, 404) else "other", status)


def _says_nothing(error: requests.RequestException) -> bool:
    """Whether Google was reached and only kept quiet. In the middle of an answer that looks like a lost connection."""
    return isinstance(error, requests.Timeout) and not isinstance(error, requests.ConnectTimeout) or "Read timed out" in str(error)


def _text(answer: Any) -> str:
    """What the model wrote, without its thoughts. A part of a stream looks the same as a whole answer."""
    try:
        parts = answer["candidates"][0]["content"]["parts"]
        return "".join(p["text"] for p in parts if not p.get("thought") and isinstance(p.get("text"), str))
    except (KeyError, IndexError, TypeError):
        return ""


def read_json(text: str) -> Optional[Dict[str, Any]]:
    """The JSON object in an answer. The model may put words or a code fence around it."""
    start, end = text.find("{"), text.rfind("}")
    try:
        found = json.loads(text[start:end + 1]) if 0 <= start < end else None
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


class GeminiClient:
    """Safe to use from several threads."""

    def __init__(self, api_key: str = "", model: str = DEFAULT_GEMINI_MODEL, base_url: str = BASE_URL) -> None:
        self.api_key = clean_key(api_key)
        self.model = model
        self.base_url = base_url
        self.online = False  # the last request to Google went well
        self.trouble = ""  # "quota" or "connection": why the news are not read
        self.requests = self.failed = self.tokens = 0
        self._pauses: Dict[str, _Pause] = {}
        self._lock = threading.Lock()
        self._stopped = threading.Event()

    def stop(self) -> None:
        """Nothing new is asked any more, and nobody waits any longer."""
        self._stopped.set()
        self.online = False

    def use(self, api_key: Optional[str] = None, model: Optional[str] = None) -> None:
        """Goes on with another key or model. What the earlier one ran into is forgotten."""
        with self._lock:
            if api_key is not None:
                self.api_key = clean_key(api_key)
                self.online = self.online and bool(self.api_key)
            if model is not None:
                self.model = model
            self._pauses.clear()
            self.trouble = ""

    # --- Which model may be asked ---------------------------------------------------------

    def _models(self) -> List[str]:
        return list(dict.fromkeys((self.model, LIGHT_GEMINI_MODEL)))

    def _pause_left(self, model: str) -> float:
        with self._lock:
            pause = self._pauses.get(model)
            return max(0.0, pause.until - time.monotonic()) if pause else 0.0

    def wait_left(self) -> float:
        """Seconds until any model may be asked again; 0 means now."""
        return min(map(self._pause_left, self._models()))

    @property
    def model_in_use(self) -> str:
        """The model that answers now."""
        return next((m for m in self._models() if not self._pause_left(m)), self.model)

    def _admit(self, model: str, timeout: float) -> bool:
        """False while this model is left alone. After that, one question at a time finds out whether it answers again."""
        now = time.monotonic()
        with self._lock:
            pause = self._pauses.get(model)
            if pause and now < pause.until:
                return False
            if pause:
                pause.probing, pause.until = True, now + timeout
            return True

    def _leave_alone(self, model: str, kind: str, delay: float) -> None:
        now = time.monotonic()
        with self._lock:
            pause = self._pauses.setdefault(model, _Pause())
            if now < pause.until and not pause.probing:
                return  # a question that ran at the same time was faster
            wait = min(LONGEST_PAUSE_SEC, max(PAUSE_SEC[kind] * 2 ** min(pause.streak, 6), delay))
            pause.until, pause.streak, pause.probing = now + wait, pause.streak + 1, False
        logger.warning("%s (%s): not asked again for %.0f min", model, kind, max(1.0, wait / 60.0))

    # --- Talking to Google --------------------------------------------------------------------

    def _call(self, method: str, path: str, key: str, timeout: float, **more: Any) -> requests.Response:
        """timeout: how long Google may say nothing at all."""
        if paths.offline() and self.base_url == BASE_URL:
            raise requests.ConnectionError("offline")
        response = requests.request(
            method, f"{self.base_url}/models/{path}", headers={"x-goog-api-key": key}, timeout=(5.0, timeout), allow_redirects=False, **more
        )
        if response.status_code != 200:
            with response:
                try:
                    body = response.json()
                except ValueError:
                    body = None
                raise refusal(response.status_code, body, response.headers.get("Retry-After"))
        return response

    def check(self, api_key: Optional[str] = None) -> Tuple[bool, str]:
        """Asks Google whether a key works, which costs nothing. (True, "") or False and the reason for the user.
        It says nothing about how many requests are left."""
        key = self.api_key if api_key is None else clean_key(api_key)
        if len(key) < 8 or not key.isascii():
            return False, "This does not look like a key from Google"
        try:
            self._call("GET", self.model, key, 4.0).close()
        except Refused as no:
            if no.kind == "model":  # the key is good, only this model is not there: the light one will answer
                self._leave_alone(self.model, "model", 0.0)
                return True, ""
            return False, {
                "key": "Google does not accept this key",
                "quota": "This key has no requests left right now. Try again later",
                "busy": "Google is busy right now. Try again in a minute",
            }.get(no.kind, f"Google answered with an error (HTTP {no.status})")
        except requests.RequestException:
            return False, "Google cannot be reached. Check your connection"
        return True, ""

    def try_key(self) -> Tuple[bool, str]:
        """Finds out whether Gemini can be used now, and remembers it. (True, "") or False and the reason for the user."""
        if not self.api_key or self._stopped.is_set():
            self.online = False
            return False, "This does not look like a key from Google"
        self.online, reason = self.check()
        if not self.online:
            self.trouble = "connection"
            logger.info("Gemini is not available: %s", reason)
        elif self.trouble == "connection":
            self.trouble = ""
        return self.online, reason

    def go_online(self) -> bool:
        return self.try_key()[0]

    def ask(self, system: str, question: str, max_tokens: int, timeout: float = 60.0) -> Optional[Dict[str, Any]]:
        """Asks for a JSON object. None when there is no usable answer."""
        text = self._answer(system, question, max_tokens, timeout, None)
        answer = read_json(text) if text else None
        if text and answer is None:
            self.failed += 1
            logger.warning("Gemini did not answer with JSON: %.120s", text)
        return answer

    def write(self, system: str, question: str, max_tokens: int, timeout: float, on_progress: Progress) -> Optional[str]:
        """Asks for a text. on_progress hears what of it is there so far."""
        return self._answer(system, question, max_tokens, timeout, on_progress)

    def _answer(self, system: str, question: str, max_tokens: int, timeout: float, on_progress: Optional[Progress]) -> Optional[str]:
        for model in self._models():
            if self.api_key and self._admit(model, QUIET_SEC if on_progress else timeout):
                text = self._ask_model(model, system, question, max_tokens, timeout, on_progress)
                if text or not self._pause_left(model):
                    return text
        return None

    def _ask_model(
        self, model: str, system: str, question: str, max_tokens: int, timeout: float, on_progress: Optional[Progress]
    ) -> Optional[str]:
        config: Dict[str, Any] = {"temperature": 0.0, "maxOutputTokens": max_tokens}
        if model in THINKING:
            config.update(maxOutputTokens=max_tokens + THINKING_ROOM, thinkingConfig={"thinkingLevel": THINKING[model]})
        if on_progress is None:
            config["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": question}]}],
            "generationConfig": config,
        }
        self.requests += 1
        for attempt in range(TRIES):
            if self._stopped.is_set():
                return None
            try:
                text = self._stream(model, payload, timeout, on_progress) if on_progress else self._whole(model, payload, timeout)
            except Refused as no:
                logger.info("Gemini: %s", no)
                wait = no.delay or min(8.0, 0.5 * 2 ** attempt) * random.uniform(0.75, 1.25)
                another = any(other != model and not self._pause_left(other) for other in self._models())
                if no.kind == "busy" and wait <= (SHORT_DELAY_SEC if on_progress or another else LONG_DELAY_SEC) and attempt < TRIES - 1:
                    self._stopped.wait(wait)
                    continue
                self.failed += 1
                if no.kind in PAUSE_SEC and (no.kind != "model" or model != LIGHT_GEMINI_MODEL):
                    self._leave_alone(model, no.kind, no.delay)
                if no.kind == "key":
                    self.online, self.trouble = False, "connection"
                elif no.kind == "quota":
                    self.trouble = "quota"
                return None
            except requests.RequestException as e:
                self.failed += 1
                if _says_nothing(e):
                    self._leave_alone(model, "slow", 0.0)
                    return None
                self.online, self.trouble = False, "connection"
                logger.info("Gemini cannot be reached: %s", type(e).__name__)
                return None
            if not text:
                self.failed += 1
                logger.warning("Gemini gave an empty answer")
                return None
            with self._lock:
                self._pauses.pop(model, None)
                self.online, self.trouble = True, ""
            return text
        return None

    def _count(self, answer: Any) -> None:
        usage = answer.get("usageMetadata") if isinstance(answer, dict) else None
        if isinstance(usage, dict):
            self.tokens += int(usage.get("totalTokenCount") or 0)

    def _whole(self, model: str, payload: Dict[str, Any], timeout: float) -> str:
        with self._call("POST", f"{model}:generateContent", self.api_key, timeout, json=payload) as response:
            answer = response.json()
        self._count(answer)
        return _text(answer)

    def _stream(self, model: str, payload: Dict[str, Any], timeout: float, on_progress: Progress) -> str:
        """The answer piece by piece. Each line "data: {...}" holds the next one."""
        text, end, last = "", time.monotonic() + timeout, {}
        with self._call("POST", f"{model}:streamGenerateContent?alt=sse", self.api_key, min(QUIET_SEC, timeout), json=payload, stream=True) as response:
            response.encoding = "utf-8"
            for line in response.iter_lines(decode_unicode=True):
                if self._stopped.is_set() or time.monotonic() > end:
                    raise requests.Timeout("the answer took too long")
                if not line.startswith("data:"):
                    continue
                try:
                    last = json.loads(line[5:])
                except ValueError:
                    continue
                if "error" in last:
                    raise refusal(int(last["error"].get("code") or 500), last)
                text += _text(last)
                on_progress(text)
        self._count(last)
        return text
