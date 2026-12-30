"""Talking to Gemini, tried out on a small server on this PC. Nothing goes to Google."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time

import pytest

from src.intelligence import gemini_client
from src.intelligence.config_manager import ALLOWED_GEMINI_MODELS, DEFAULT_GEMINI_MODEL, LIGHT_GEMINI_MODEL
from src.intelligence.gemini_client import LONGEST_PAUSE_SEC, PAUSE_SEC, THINKING, TRIES, GeminiClient, read_json, refusal

KEY = "test-key-of-this-test"
DAILY = {"error": {"code": 429, "message": "Quota exceeded: requests per day", "details": [{"retryDelay": "67152s"}]}}
MINUTE = {"error": {"code": 429, "message": "Too many requests per minute", "details": [{"retryDelay": "0.02s"}]}}


def said(text, thought=None, tokens=7):
    parts = ([{"text": thought, "thought": True}] if thought else []) + [{"text": text}]
    return {"candidates": [{"content": {"parts": parts}}], "usageMetadata": {"totalTokenCount": tokens}}


class Silent(str):
    """An answer that stops in the middle and says nothing more for a second."""


class Google:
    """Answers with what `answers` holds for a model: a list to be used up (the last one stays), or one answer.
    An answer is a body, (status, body), or a function of the question. asked: (what, model, headers, question)."""

    def __init__(self):
        self.answers, self.asked = {}, []
        google = self

        class Handler(BaseHTTPRequestHandler):
            def _reply(self, question):
                model, _, what = self.path.rsplit("/", 1)[-1].partition(":")
                google.asked.append((what or "check", model, dict(self.headers), question))
                answer = google.answers.get(model, said('{"ok": 1}'))
                if isinstance(answer, list):
                    answer = answer.pop(0) if len(answer) > 1 else answer[0]
                if callable(answer):
                    answer = answer(question)
                status, body = answer if isinstance(answer, tuple) else (200, answer)
                raw = body.encode() if isinstance(body, str) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw) + isinstance(body, Silent)))
                self.end_headers()
                try:
                    self.wfile.write(raw)
                    if isinstance(body, Silent):
                        self.wfile.flush()
                        time.sleep(1.0)
                except ConnectionError:
                    pass  # nobody waited for it

            def do_GET(self):
                self._reply(None)

            def do_POST(self):
                self._reply(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    @property
    def models(self):
        return [model for what, model, *_ in self.asked if what != "check"]


@pytest.fixture
def google():
    google = Google()
    yield google
    google.server.shutdown()
    google.server.server_close()


@pytest.fixture
def client(google):
    return GeminiClient(KEY, base_url=f"http://127.0.0.1:{google.server.server_port}")


@pytest.fixture
def clock(monkeypatch):
    """Moves the time of the pauses without waiting for it."""
    ahead = [0.0]
    real = time.monotonic
    monkeypatch.setattr(gemini_client.time, "monotonic", lambda: real() + ahead[0])
    return ahead


def ask(client):
    return client.ask("system", "question", max_tokens=100)


# --- Questions and answers ---------------------------------------------------------------


def test_a_question_reaches_google_as_it_should(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = said('```json\n{"a": 1}\n```', thought='{"wrong": 1}')
    assert ask(client) == {"a": 1}
    what, model, headers, body = google.asked[0]
    assert (what, model) == ("generateContent", DEFAULT_GEMINI_MODEL)
    assert headers["x-goog-api-key"] == KEY and KEY not in json.dumps(body)
    assert body["systemInstruction"]["parts"][0]["text"] == "system" and body["contents"][0]["parts"][0]["text"] == "question"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert client.online and client.trouble == "" and (client.requests, client.failed, client.tokens) == (1, 0, 7)


@pytest.mark.parametrize("model", ALLOWED_GEMINI_MODELS)
def test_models_that_think_get_room_for_it(google, client, model):
    """Thoughts count as output. Without room of its own for them, a short answer would never come."""
    client.use(model=model)
    ask(client)
    config = google.asked[0][3]["generationConfig"]
    assert ("thinkingConfig" in config) is (model in THINKING)
    assert config["maxOutputTokens"] == (100 + gemini_client.THINKING_ROOM if model in THINKING else 100)


def test_a_long_text_is_heard_piece_by_piece(google, client):
    pieces = [said("Naïve 價格 "), said("thinking", thought="hidden"), said(" rose. " * 40, tokens=42)]
    google.answers[DEFAULT_GEMINI_MODEL] = "".join(f"data: {json.dumps(p, ensure_ascii=False)}\r\n\r\n" for p in pieces) + ": a comment\n\ndata: broken\n\n"
    heard = []
    text = client.write("system", "question", 100, 10.0, heard.append)
    assert heard == ["Naïve 價格 ", "Naïve 價格 thinking", text] and text == "Naïve 價格 thinking" + " rose. " * 40
    assert google.asked[0][0].startswith("streamGenerateContent") and "responseMimeType" not in google.asked[0][3]["generationConfig"]
    assert client.tokens == 42


def test_an_error_in_the_middle_of_a_text_is_an_error(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = f"data: {json.dumps(said('Half of'))}\n\ndata: {json.dumps(DAILY)}\n\n"
    google.answers[LIGHT_GEMINI_MODEL] = f"data: {json.dumps(said('All of it'))}\n\n"
    assert client.write("s", "q", 100, 10.0, lambda _: None) == "All of it"


@pytest.mark.parametrize("answer", ["not json at all", said("Sorry, I cannot do that."), said(""), {}, {"candidates": []}, said("[1, 2]"), said('{"half": ')])
def test_an_unusable_answer_is_none(google, client, answer):
    google.answers[DEFAULT_GEMINI_MODEL] = answer
    assert ask(client) is None and client.failed == 1 and google.models == [DEFAULT_GEMINI_MODEL]


@pytest.mark.parametrize("text, found", [
    ('{"a": {"b": 1}}', {"a": {"b": 1}}), ('Here you are: {"a": 1} Bye', {"a": 1}), ("```\n{}\n```", {}), ("[1]", None), ("}{", None), ("", None),
])
def test_json_is_found_between_other_words(text, found):
    assert read_json(text) == found


def test_no_key_no_question(google):
    client = GeminiClient("", base_url=f"http://127.0.0.1:{google.server.server_port}")
    assert ask(client) is None and not client.go_online() and client.write("s", "q", 10, 1.0, print) is None
    assert google.asked == [] and client.requests == 0


def test_the_real_address_is_never_used_offline():
    client = GeminiClient(KEY)
    assert ask(client) is None and client.trouble == "connection"
    assert client.check() == (False, "Google cannot be reached. Check your connection")


def test_a_redirect_is_not_followed_with_the_key(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = (302, "")
    assert ask(client) is None and len(google.models) == 1


def test_stopping_ends_the_waiting(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = (402, {})
    google.answers[LIGHT_GEMINI_MODEL] = (429, {"error": {"code": 429, "message": "slow down", "details": [{"retryDelay": "30s"}]}})
    done = threading.Thread(target=ask, args=(client,))
    done.start()
    time.sleep(0.2)
    client.stop()
    done.join(2.0)
    assert not done.is_alive() and ask(client) is None and len(google.models) == 2


# --- Refusals --------------------------------------------------------------------------------


@pytest.mark.parametrize("status, body, kind", [
    (401, None, "key"), (403, {}, "key"), (400, {"error": {"message": "API key not valid"}}, "key"), (404, {}, "model"), (400, {}, "model"),
    (429, DAILY, "quota"), (429, MINUTE, "busy"), (429, None, "busy"), (402, {}, "quota"), (503, {}, "busy"), (500, {}, "other"),
    (429, {"error": {"message": "credit balance too low"}}, "quota"), (429, ["odd"], "busy"), (429, {"error": "odd"}, "busy"),
])
def test_what_google_means(status, body, kind):
    assert refusal(status, body).kind == kind


def test_a_used_up_quota_is_not_asked_again(google, client, clock):
    """This once turned into 103,000 rejected requests in one night."""
    google.answers = {model: (429, DAILY) for model in ALLOWED_GEMINI_MODELS}
    for _ in range(20):
        assert ask(client) is None
    assert google.models == [DEFAULT_GEMINI_MODEL, LIGHT_GEMINI_MODEL]
    assert client.trouble == "quota" and client.wait_left() == pytest.approx(LONGEST_PAUSE_SEC, abs=5)
    assert client.check() == (False, "This key has no requests left right now. Try again later")


def test_the_light_model_answers_until_the_chosen_one_has_requests_again(google, client, clock):
    google.answers[DEFAULT_GEMINI_MODEL] = [(429, {"error": {"message": "daily limit"}}), said('{"from": "chosen"}')]
    google.answers[LIGHT_GEMINI_MODEL] = said('{"from": "light"}')
    assert ask(client) == ask(client) == {"from": "light"} and client.model_in_use == LIGHT_GEMINI_MODEL and client.wait_left() == 0.0
    assert client.trouble == "" and client.online
    clock[0] += PAUSE_SEC["quota"] + 1
    assert ask(client) == {"from": "chosen"} and client.model_in_use == DEFAULT_GEMINI_MODEL
    assert google.models == [DEFAULT_GEMINI_MODEL, LIGHT_GEMINI_MODEL, LIGHT_GEMINI_MODEL, DEFAULT_GEMINI_MODEL]


def test_a_pause_doubles_up_to_an_hour(google, client, clock):
    google.answers = {model: (402, {}) for model in ALLOWED_GEMINI_MODELS}
    waits = []
    for _ in range(6):
        ask(client)
        waits.append(round(client.wait_left() / 60))
        clock[0] += LONGEST_PAUSE_SEC + 1
    assert waits == [15, 30, 60, 60, 60, 60]


def test_only_one_question_finds_out_whether_a_pause_is_over(google, client, clock):
    client.use(model=LIGHT_GEMINI_MODEL)
    google.answers[LIGHT_GEMINI_MODEL] = (402, {})
    ask(client)
    clock[0] += LONGEST_PAUSE_SEC
    release = threading.Event()
    google.answers[LIGHT_GEMINI_MODEL] = lambda _: release.wait(5) and said('{"ok": 1}')
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(ask(client))) for _ in range(5)]
    for t in threads:
        t.start()
    time.sleep(0.3)
    release.set()
    for t in threads:
        t.join(5)
    assert len(google.models) == 2 and answers.count(None) == 4 and answers.count({"ok": 1}) == 1
    assert ask(client) == {"ok": 1}


def test_a_short_limit_is_waited_for(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = [(429, MINUTE), (503, {}), said('{"ok": 1}')]
    assert ask(client) == {"ok": 1} and client.wait_left() == 0.0 and client.failed == 0 and client.requests == 1


def test_a_limit_that_does_not_end_pauses_for_a_minute(google, client):
    google.answers = {model: (429, MINUTE) for model in ALLOWED_GEMINI_MODELS}
    assert ask(client) is None and len(google.models) == 2 * TRIES
    assert client.wait_left() == pytest.approx(PAUSE_SEC["busy"], abs=2) and client.trouble != "quota"


def test_nobody_waits_for_a_busy_model_while_the_other_one_is_free(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = (429, {"error": {"message": "Too many requests per minute", "details": [{"retryDelay": "37s"}]}})
    began = time.monotonic()
    assert ask(client) == {"ok": 1} and time.monotonic() - began < 2
    assert google.models == [DEFAULT_GEMINI_MODEL, LIGHT_GEMINI_MODEL] and client.model_in_use == LIGHT_GEMINI_MODEL and client.online
    client.use(model=LIGHT_GEMINI_MODEL)  # there is no other one now, but whoever reads does not wait for long either
    google.answers[LIGHT_GEMINI_MODEL] = google.answers[DEFAULT_GEMINI_MODEL]
    assert client.write("s", "q", 10, 60.0, print) is None and time.monotonic() - began < 4


@pytest.mark.parametrize("halfway", [False, True])
def test_a_silent_model_is_left_to_the_other_one(google, client, monkeypatch, halfway):
    """Google was reached and says nothing, before the answer or in the middle of it. The key works, so it is not a lost connection."""
    monkeypatch.setattr(gemini_client, "QUIET_SEC", 0.3)
    google.answers[LIGHT_GEMINI_MODEL] = f"data: {json.dumps(said('Written.'))}\n\n"
    google.answers[DEFAULT_GEMINI_MODEL] = Silent(f"data: {json.dumps(said('Half of'))}\n\n") if halfway else lambda _: time.sleep(1.0) or said("late")
    client.online = True
    assert client.write("s", "q", 10, 60.0, lambda _: None) == "Written." == client.write("s", "q", 10, 60.0, lambda _: None)
    assert google.models == [DEFAULT_GEMINI_MODEL, LIGHT_GEMINI_MODEL, LIGHT_GEMINI_MODEL] and client.online and client.trouble == ""


def test_a_model_this_key_may_not_use_is_replaced(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = (404, {"error": {"code": 404, "message": "model not found"}})
    assert client.check() == (True, "")  # the key itself is good
    assert ask(client) == {"ok": 1} and google.models == [LIGHT_GEMINI_MODEL]


def test_a_refused_key_is_not_tried_with_the_other_model(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = (403, {})
    assert ask(client) is None and google.models == [DEFAULT_GEMINI_MODEL] and client.trouble == "connection" and not client.online


def test_another_key_or_model_starts_afresh(google, client):
    google.answers = {model: (429, DAILY) for model in ALLOWED_GEMINI_MODELS}
    ask(client)
    google.answers = {}
    client.use(api_key=" 'another-key-of-this-test'\n")
    assert client.api_key == "another-key-of-this-test" and client.wait_left() == 0.0 and client.trouble == "" and ask(client) == {"ok": 1}
    client.use(api_key="")
    assert not client.online and ask(client) is None


# --- Checking a key -----------------------------------------------------------------------------


@pytest.mark.parametrize("answer, result", [
    ({}, (True, "")),
    ((403, {}), (False, "Google does not accept this key")),
    ((400, {"error": {"message": "API key not valid"}}), (False, "Google does not accept this key")),
    ((429, MINUTE), (False, "Google is busy right now. Try again in a minute")),
    ((500, {}), (False, "Google answered with an error (HTTP 500)")),
])
def test_checking_a_key_says_what_is_wrong(google, client, answer, result):
    google.answers[DEFAULT_GEMINI_MODEL] = answer
    assert client.check("other-key-of-this-test") == result
    assert google.asked[0][0] == "check" and google.asked[0][2]["x-goog-api-key"] == "other-key-of-this-test"
    assert client.api_key == KEY  # trying a key does not take it over


@pytest.mark.parametrize("key", ["", "short", "ключ-ключ-ключ", None])
def test_what_cannot_be_a_key_is_never_sent(google, key):
    client = GeminiClient("", base_url=f"http://127.0.0.1:{google.server.server_port}")
    assert client.check(key) == (False, "This does not look like a key from Google") and google.asked == []


def test_the_connection_comes_and_goes(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = [(500, {}), {}]
    assert not client.go_online() and client.trouble == "connection"
    assert client.go_online() and client.trouble == ""


def test_questions_from_several_threads_do_not_disturb_each_other(google, client):
    google.answers[DEFAULT_GEMINI_MODEL] = lambda q: said(json.dumps({"n": q["contents"][0]["parts"][0]["text"]}))
    answers = {}
    threads = [threading.Thread(target=lambda i=i: answers.update({i: client.ask("s", str(i), 50)})) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert answers == {i: {"n": str(i)} for i in range(12)}
