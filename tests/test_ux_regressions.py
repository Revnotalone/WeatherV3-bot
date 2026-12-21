# -*- coding: utf-8 -*-
"""Tes regresi keluhan pengguna & panel admin.

Tiga keluhan nyata yang dijaga di sini:
  1. "Hasil cuaca lama muncul lagi saat cari kota baru" → tombol "Cek Cuaca"
     dan `/cuaca` tanpa argumen harus membuka pencarian, bukan mengulang kota
     terakhir; tombol kartu harus memakai kota TERAKHIR, bukan cache lama.
  2. "Botnya jangan nyampah pesan" → klik tombol mengedit pesan yang sama,
     jumlah `sendMessage` tidak bertambah (termasuk dari pesan foto/dokumen).
  3. "Menu admin harus jelas" → panel inline berfungsi, non-admin ditolak.
"""
from __future__ import annotations

import pytest

import config
import keyboards as kb
from tests.test_runtime_handlers import (
    CHAT_ID,
    USER_ID,
    callback_update,
    feed,
    sent_texts,
    text_update,
)


def count_new_messages(session) -> int:
    return len(session.methods("sendMessage"))


# ------------------------------------------------------------------ helpers --
async def check_city(dp, bot, city: str, update_id: int = 1) -> None:
    await feed(dp, bot, text_update(f"/cuaca {city}", update_id=update_id))


@pytest.fixture
def two_cities(ctx):
    """Service yang mengembalikan kota berbeda sesuai query."""
    from core.models import Location

    async def resolve(query: str, lang: str = "id"):
        if query.lower().startswith("jakarta"):
            loc = Location(query=query, name="Jakarta", lat=-6.2088, lon=106.8456,
                           timezone="Asia/Jakarta", adm4="31.71.01.1001")
        else:
            loc = Location(query=query, name="Bandung", lat=-6.9175, lon=107.6191,
                           timezone="Asia/Jakarta", adm4="32.04.05.2001")
        return loc, []

    ctx.service.resolve = resolve
    return ctx


# ------------------------------------------------------- 1. pencarian kota --
class TestSearchFlowShowsNoStaleCity:
    """Keluhan #1: jangan tampilkan kota lama saat user mau cari kota baru."""

    async def test_weather_button_opens_search_not_old_city(self, dp, bot, two_cities, session):
        ctx = two_cities
        await check_city(dp, bot, "Bandung")
        assert ctx.storage.get_user(USER_ID)["last_city"] == "Bandung"

        session.calls.clear()
        await feed(dp, bot, callback_update("m:wx", update_id=20))

        texts = sent_texts(session)
        from texts import t

        assert any(t("id", "search_prompt") in x for x in texts), (
            "tombol Cek Cuaca harus menampilkan prompt pencarian baru"
        )
        # Kartu cuaca lama (yang berisi data Bandung) tidak boleh muncul lagi.
        assert not any("Bandung" in x and "%" not in x and "🌡" in x for x in texts), texts

        # Keyboard hasil harus punya pintasan pencarian, bukan tombol kartu.
        markup = session.methods("editMessageText") or session.methods("sendMessage")
        data = str(markup[-1].get("reply_markup") or "")
        assert "w:last" in data or "w:geo" in data, data

    async def test_weather_command_without_args_opens_search(self, dp, bot, two_cities, session):
        await check_city(dp, bot, "Bandung")
        session.calls.clear()
        await feed(dp, bot, text_update("/cuaca", update_id=21))

        from texts import t

        texts = sent_texts(session)
        assert any(t("id", "search_prompt") in x for x in texts), texts

    async def test_new_city_search_replaces_old_result(self, dp, bot, two_cities, session):
        await check_city(dp, bot, "Bandung", update_id=30)
        session.calls.clear()
        await check_city(dp, bot, "Jakarta", update_id=31)

        texts = sent_texts(session)
        assert any("Jakarta" in x for x in texts), texts
        assert not any("Bandung" in x for x in texts), (
            "hasil kota lama masih tampil setelah mencari kota baru"
        )

    async def test_card_buttons_use_last_city_not_stale_cache(self, dp, bot, two_cities, session):
        """Cache kota lama tidak boleh dipakai tombol kartu kota baru."""
        await check_city(dp, bot, "Bandung", update_id=40)
        await check_city(dp, bot, "Jakarta", update_id=41)

        session.calls.clear()
        await feed(dp, bot, callback_update("w:fc", update_id=42))
        texts = " ".join(sent_texts(session))
        assert "Jakarta" in texts, f"tombol 7 Hari masih memakai kota lama: {texts[:200]}"
        assert "Bandung" not in texts, texts[:300]

    async def test_last_city_shortcut_still_works(self, dp, bot, two_cities, session):
        """Pintasan kota terakhir tetap tersedia (satu klik, bukan ketik ulang)."""
        await check_city(dp, bot, "Bandung", update_id=50)
        session.calls.clear()
        await feed(dp, bot, callback_update("w:last", update_id=51))
        texts = sent_texts(session)
        assert any("Bandung" in x for x in texts), texts


# ----------------------------------------------------- 2. anti-spam pesan --
class TestNoMessageSpam:
    """Keluhan #2: klik tombol mengedit pesan, bukan menumpuk pesan baru."""

    @pytest.mark.parametrize("data", [
        "w:refresh", "w:fc", "w:cmp", "w:now", "w:aqi", "w:marine", "w:flood",
        "w:alert", "m:home", "m:help", "m:about", "m:wx",
    ])
    async def test_card_button_edits_instead_of_sending(self, dp, bot, ctx, session, data):
        await check_city(dp, bot, "Bandung")
        session.calls.clear()
        await feed(dp, bot, callback_update(data, update_id=60))

        assert count_new_messages(session) == 0, (
            f"{data}: mengirim pesan baru ({count_new_messages(session)}), "
            "seharusnya mengedit pesan yang sama"
        )
        assert session.methods("editMessageText"), f"{data}: tidak mengedit pesan"

    async def test_chart_replaces_text_message_without_new_message(self, dp, bot, ctx, session):
        """Grafik mengirim foto: pesan teks lama dihapus, bukan dibiarkan."""
        await check_city(dp, bot, "Bandung")
        session.calls.clear()
        await feed(dp, bot, callback_update("w:chart", update_id=70))

        assert session.methods("deleteMessage"), "pesan teks lama tidak dihapus"
        photos = session.methods("sendPhoto")
        assert photos, "grafik tidak terkirim"
        assert count_new_messages(session) == 0, "grafik memakai pesan baru"

    async def test_second_chart_edits_existing_photo(self, dp, bot, ctx, session):
        """Klik grafik pada pesan foto: media di-edit, bukan kirim foto baru."""
        from datetime import datetime, timezone

        from aiogram.types import (
            CallbackQuery, Chat, Message, PhotoSize, Update, User,
        )

        await check_city(dp, bot, "Bandung")
        photo_msg = Message(
            message_id=999, date=datetime.now(timezone.utc),
            chat=Chat(id=CHAT_ID, type="private"),
            from_user=User(id=USER_ID, is_bot=False, first_name="Tester"),
            photo=[PhotoSize(file_id="f1", file_unique_id="u1", width=800, height=600)],
            caption="grafik",
        )
        update = Update(
            update_id=81,
            callback_query=CallbackQuery(
                id="cb81", from_user=User(id=USER_ID, is_bot=False, first_name="Tester"),
                chat_instance="ci", data="w:chart", message=photo_msg,
            ),
        )
        session.calls.clear()
        await feed(dp, bot, update)

        assert session.methods("editMessageMedia"), (
            "klik grafik pada pesan foto harus mengedit media yang sudah ada"
        )
        assert not session.methods("sendPhoto"), "foto baru dikirim lagi"

    async def test_export_document_replaces_message(self, dp, bot, ctx, session):
        await check_city(dp, bot, "Bandung")
        session.calls.clear()
        await feed(dp, bot, callback_update("ex:txt", update_id=90))

        assert session.methods("sendDocument"), "dokumen tidak terkirim"
        assert session.methods("deleteMessage"), "pesan lama tidak dihapus"
        assert count_new_messages(session) == 0

    async def test_menu_navigation_never_accumulates(self, dp, bot, ctx, session):
        """Jelajah menu bolak-balik: tidak ada sendMessage sama sekali."""
        await feed(dp, bot, text_update("/start", update_id=95))
        session.calls.clear()
        for i, data in enumerate(("m:help", "m:about", "m:home", "m:set", "m:home")):
            await feed(dp, bot, callback_update(data, update_id=100 + i))
        assert count_new_messages(session) == 0, sent_texts(session)


# --------------------------------------------------------- 3. panel admin --
class TestAdminPanel:
    """Keluhan #3: menu admin harus ada dan jelas."""

    @pytest.fixture
    def admin_id(self, monkeypatch):
        monkeypatch.setattr(config, "ADMIN_IDS", {USER_ID})
        return USER_ID

    async def test_admin_command_shows_panel(self, dp, bot, ctx, session, admin_id):
        from texts import t

        await feed(dp, bot, text_update("/admin", update_id=200))
        texts = sent_texts(session)
        assert any(t("id", "admin_title") in x for x in texts), texts

        markup = str((session.methods("sendMessage") or [{}])[-1].get("reply_markup"))
        for data in ("a:stats", "a:cache", "a:bc", "a:reload"):
            assert data in markup, f"tombol {data} tidak ada di panel admin"

    async def test_admin_button_in_main_menu(self, dp, bot, ctx, session, admin_id):
        await feed(dp, bot, text_update("/start", update_id=201))
        markup = str((session.methods("sendMessage") or [{}])[-1].get("reply_markup"))
        assert "m:admin" in markup, "tombol panel admin tidak muncul untuk admin"

    async def test_admin_button_hidden_for_regular_user(self, dp, bot, ctx, session,
                                                       monkeypatch):
        monkeypatch.setattr(config, "ADMIN_IDS", {999999})
        await feed(dp, bot, text_update("/start", update_id=202))
        markup = str((session.methods("sendMessage") or [{}])[-1].get("reply_markup"))
        assert "m:admin" not in markup, "tombol admin bocor ke user biasa"

    async def test_panel_stats_and_cache(self, dp, bot, ctx, session, admin_id):
        await feed(dp, bot, text_update("/admin", update_id=210))
        session.calls.clear()
        await feed(dp, bot, callback_update("a:stats", update_id=211))
        assert session.methods("editMessageText"), "statistik tidak ditampilkan"

        session.calls.clear()
        await feed(dp, bot, callback_update("a:cache", update_id=212))
        assert session.methods("editMessageText"), "hasil bersih cache tidak ditampilkan"
        assert count_new_messages(session) == 0, "panel admin memakai pesan baru"

    async def test_broadcast_flow_interactive(self, dp, bot, ctx, session, admin_id):
        """Panel → Broadcast → ketik pesan → pratinjau → kirim."""
        from texts import t

        # Daftarkan dua user supaya ada penerima.
        ctx.storage.update_user(111, lang="id")
        ctx.storage.update_user(222, lang="id")

        await feed(dp, bot, text_update("/admin", update_id=220))
        await feed(dp, bot, callback_update("a:bc", update_id=221))

        session.calls.clear()
        await feed(dp, bot, text_update("Halo semua", update_id=222))
        texts = sent_texts(session)
        assert any("Halo semua" in x for x in texts), texts
        assert any(t("id", "admin_broadcast_preview").split("{")[0][:10] in x
                   for x in texts), texts

        session.calls.clear()
        await feed(dp, bot, callback_update("a:bc:yes", update_id=223))
        broadcast_payloads = session.methods("sendMessage")
        sent_to = {p.get("chat_id") for p in broadcast_payloads
                   if "Halo semua" in str(p.get("text"))}
        assert {111, 222} <= sent_to, sent_to
        done = t("id", "admin_broadcast_done").split("{")[0][:8]
        assert not any(done in str(p.get("text")) for p in broadcast_payloads), (
            "status akhir broadcast harus mengedit pesan panel, bukan kirim pesan baru"
        )
        assert any(done in x for x in sent_texts(session))

    async def test_broadcast_preview_replaced_not_stacked(self, dp, bot, ctx, session,
                                                          admin_id):
        """Admin mengirim dua teks → pratinjau pertama dihapus, bukan menumpuk."""
        ctx.storage.update_user(111, lang="id")
        await feed(dp, bot, text_update("/admin", update_id=234))
        await feed(dp, bot, callback_update("a:bc", update_id=235))

        session.calls.clear()
        await feed(dp, bot, text_update("versi pertama", update_id=236))
        first = session.methods("sendMessage")
        assert first and "versi pertama" in str(first[-1].get("text"))

        session.calls.clear()
        await feed(dp, bot, text_update("versi kedua", update_id=237))
        deleted = [p.get("message_id") for p in session.methods("deleteMessage")]
        assert deleted, "pratinjau lama tidak dihapus saat pratinjau baru dibuat"
        sent = session.methods("sendMessage")
        assert sent and "versi kedua" in str(sent[-1].get("text"))

    async def test_broadcast_cancel_sends_nothing(self, dp, bot, ctx, session, admin_id):
        ctx.storage.update_user(111, lang="id")
        await feed(dp, bot, text_update("/admin", update_id=230))
        await feed(dp, bot, callback_update("a:bc", update_id=231))
        await feed(dp, bot, text_update("jangan dikirim", update_id=232))

        session.calls.clear()
        await feed(dp, bot, callback_update("a:bc:cancel", update_id=233))
        assert not session.methods("sendMessage") or all(
            p.get("chat_id") == CHAT_ID for p in session.methods("sendMessage")
        ), "batal broadcast masih mengirim ke user"

    async def test_non_admin_cannot_open_panel_or_press_buttons(self, dp, bot, ctx,
                                                               session, monkeypatch):
        """ADMIN_IDS berisi orang lain → user biasa ditolak di semua jalur."""
        from texts import t

        monkeypatch.setattr(config, "ADMIN_IDS", {999999})

        session.calls.clear()
        await feed(dp, bot, text_update("/admin", update_id=240))
        assert any(t("id", "err_admin_only") in x for x in sent_texts(session))

        for i, data in enumerate(("m:admin", "a:stats", "a:cache", "a:bc",
                                  "a:bc:yes", "a:reload")):
            session.calls.clear()
            await feed(dp, bot, callback_update(data, update_id=241 + i))
            answers = session.methods("answerCallbackQuery")
            assert answers, f"{data}: non-admin tidak ditolak"
            assert any("admin" in str(a.get("text", "")).lower()
                       for a in answers), answers
            assert not session.methods("editMessageText"), (
                f"{data}: non-admin berhasil membuka panel"
            )

    async def test_admin_panel_denied_when_admin_ids_empty(self, dp, bot, ctx,
                                                           session, monkeypatch):
        from texts import t

        monkeypatch.setattr(config, "ADMIN_IDS", set())
        session.calls.clear()
        await feed(dp, bot, text_update("/admin", update_id=250))
        assert any(t("id", "err_admin_not_configured") in x
                   for x in sent_texts(session)), sent_texts(session)

    async def test_broadcast_command_without_args_enters_state(self, dp, bot, ctx,
                                                               session, admin_id):
        """/broadcast tanpa teks = mode interaktif, bukan pesan bantuan mati."""
        from texts import t

        await feed(dp, bot, text_update("/broadcast", update_id=260))
        assert any(t("id", "admin_broadcast_prompt") in x
                   for x in sent_texts(session))

        ctx.storage.update_user(111, lang="id")
        session.calls.clear()
        await feed(dp, bot, text_update("pesan dari perintah", update_id=261))
        assert any(t("id", "admin_broadcast_preview").split("{")[0][:10] in x
                   for x in sent_texts(session)), sent_texts(session)


# ------------------------------------------------------------ 4. keyboard --
class TestKeyboardContract:
    def test_search_menu_has_no_card_buttons(self):
        markup = kb.search_menu("id", [{"name": "Bandung"}], "Jakarta")
        data = [b.callback_data for row in markup.inline_keyboard for b in row]
        assert "w:last" in data
        assert "w:geo" in data
        assert "w:chart" not in data, "menu pencarian tidak boleh punya tombol kartu"

    def test_admin_menu_callback_length(self):
        markup = kb.admin_menu("id")
        for row in markup.inline_keyboard:
            for btn in row:
                assert len(btn.callback_data.encode()) <= 64, btn.callback_data

    def test_main_menu_admin_flag(self):
        data = lambda m: {b.callback_data for row in m.inline_keyboard for b in row}
        assert "m:admin" not in data(kb.main_menu("id"))
        assert "m:admin" in data(kb.main_menu("id", is_admin=True))
