# -*- coding: utf-8 -*-
"""Tes unit `services.broadcast`: penandaan blocked hanya untuk kegagalan permanen.

Bug yang dijaga: dulu SEMUA exception (termasuk rate limit 429 dan timeout)
menandai user `blocked=true`, sehingga satu kali kena flood-wait membuat
broadcast berikutnya melewati hampir semua user.
"""
from __future__ import annotations

from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.methods import SendMessage

from core.storage import JSONStorage
from services.broadcast import broadcast_text, _is_permanent


class FakeBot:
    """Bot palsu: per user, balas apa yang sudah diskenariokan."""

    def __init__(self, behaviour: dict[int, list[Exception | None]]):
        self._behaviour = {k: list(v) for k, v in behaviour.items()}
        self.sent: list[int] = []

    async def send_message(self, chat_id, text, **kwargs):
        queue = self._behaviour.get(chat_id, [None])
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if item is not None:
            raise item
        self.sent.append(chat_id)
        return None


def _storage(tmp_path, ids: list[int]) -> JSONStorage:
    st = JSONStorage(tmp_path / "users.json")
    for uid in ids:
        st.update_user(uid, lang="id")
    return st


class TestPermanentClassification:
    def test_forbidden_is_permanent(self):
        exc = TelegramForbiddenError(method=SendMessage(chat_id=1, text="x"),
                                     message="Forbidden: bot was blocked by the user")
        assert _is_permanent(exc) is True

    def test_retry_after_is_not_permanent(self):
        exc = TelegramRetryAfter(method=SendMessage(chat_id=1, text="x"),
                                 message="Too Many Requests", retry_after=3)
        assert _is_permanent(exc) is False

    def test_timeout_is_not_permanent(self):
        assert _is_permanent(TimeoutError("timeout")) is False

    def test_bad_request_user_deactivated_is_permanent(self):
        exc = TelegramBadRequest(method=SendMessage(chat_id=1, text="x"),
                                 message="Bad Request: user is deactivated")
        assert _is_permanent(exc) is True

    def test_bad_request_generic_is_not_permanent(self):
        exc = TelegramBadRequest(method=SendMessage(chat_id=1, text="x"),
                                 message="Bad Request: message is too long")
        assert _is_permanent(exc) is False


class TestBroadcastText:
    async def test_success_marks_nobody(self, tmp_path):
        st = _storage(tmp_path, [1, 2])
        bot = FakeBot({1: [None], 2: [None]})
        ok, fail = await broadcast_text(bot, st, "hi", delay=0)
        assert (ok, fail) == (2, 0)
        assert not st.get_user(1).get("blocked")
        assert not st.get_user(2).get("blocked")

    async def test_permanent_failure_marks_blocked(self, tmp_path):
        st = _storage(tmp_path, [1, 2])
        blocked = TelegramForbiddenError(
            method=SendMessage(chat_id=1, text="x"),
            message="Forbidden: bot was blocked by the user",
        )
        bot = FakeBot({1: [blocked], 2: [None]})
        ok, fail = await broadcast_text(bot, st, "hi", delay=0)
        assert (ok, fail) == (1, 1)
        assert st.get_user(1).get("blocked") is True
        assert not st.get_user(2).get("blocked")

    async def test_rate_limit_does_not_mark_blocked(self, tmp_path):
        """Rate limit sementara: jangan tandai blocked (dulu semua user kena)."""
        st = _storage(tmp_path, [1, 2])
        limited = TelegramRetryAfter(
            method=SendMessage(chat_id=1, text="x"),
            message="Too Many Requests", retry_after=0,
        )
        bot = FakeBot({1: [limited, limited], 2: [None]})
        ok, fail = await broadcast_text(bot, st, "hi", delay=0)
        assert st.get_user(1).get("blocked") is not True, (
            "rate limit tidak boleh menandai user blocked permanen"
        )
        assert not st.get_user(2).get("blocked")

    async def test_retry_after_then_success_delivers(self, tmp_path):
        """Kena flood-wait lalu berhasil: pesan tetap terkirim di percobaan ke-2."""
        st = _storage(tmp_path, [1])
        limited = TelegramRetryAfter(
            method=SendMessage(chat_id=1, text="x"),
            message="Too Many Requests", retry_after=0,
        )
        bot = FakeBot({1: [limited, None]})
        ok, fail = await broadcast_text(bot, st, "hi", delay=0)
        assert (ok, fail) == (1, 0)
        assert bot.sent == [1]

    async def test_network_error_does_not_mark_blocked(self, tmp_path):
        st = _storage(tmp_path, [1])
        bot = FakeBot({1: [TimeoutError("read timeout")]})
        ok, fail = await broadcast_text(bot, st, "hi", delay=0)
        assert (ok, fail) == (0, 1)
        assert not st.get_user(1).get("blocked")

    async def test_blocked_users_are_skipped(self, tmp_path):
        st = _storage(tmp_path, [1, 2])
        st.set_blocked(1, True)
        bot = FakeBot({2: [None]})
        ok, fail = await broadcast_text(bot, st, "hi", delay=0)
        assert (ok, fail) == (1, 0)
        assert bot.sent == [2]

    async def test_progress_called(self, tmp_path):
        st = _storage(tmp_path, [1, 2, 3])
        bot = FakeBot({1: [None], 2: [None], 3: [None]})
        seen: list[tuple[int, int]] = []

        async def progress(i, total):
            seen.append((i, total))

        ok, _ = await broadcast_text(bot, st, "hi", delay=0,
                                     progress=progress, progress_every=2)
        assert ok == 3
        assert seen == [(2, 3), (3, 3)]
