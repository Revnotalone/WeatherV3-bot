# -*- coding: utf-8 -*-
"""Tes lapisan teks: paritas ID/EN, placeholder, dan keamanan format."""
from __future__ import annotations

import re

import pytest

from texts import TEXTS, has_key, key_parity, t

PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)[^}]*\}")


def _fields(template: str) -> set[str]:
    return set(PLACEHOLDER_RE.findall(template))


class TestParity:
    def test_key_parity_clean(self):
        parity = key_parity()
        assert parity == {"id_only": [], "en_only": []}

    def test_all_values_are_strings(self):
        for lang, table in TEXTS.items():
            for key, value in table.items():
                assert isinstance(value, str), f"{lang}.{key} bukan string"

    def test_no_empty_values(self):
        for lang, table in TEXTS.items():
            for key, value in table.items():
                assert value.strip(), f"{lang}.{key} kosong"

    def test_placeholder_parity(self):
        """Placeholder di ID dan EN untuk key yang sama harus identik."""
        for key in TEXTS["id"]:
            id_fields = _fields(TEXTS["id"][key])
            en_fields = _fields(TEXTS["en"][key])
            assert id_fields == en_fields, (
                f"{key}: placeholder beda → id={id_fields} en={en_fields}"
            )

    def test_formatter_never_raises_on_extra_args(self):
        for lang, table in TEXTS.items():
            for key, value in table.items():
                fields = _fields(value)
                kwargs = {name: "X" for name in fields}
                # argumen ekstra tidak boleh error
                out = t(lang, key, **kwargs, __unused__="y")
                assert isinstance(out, str)


class TestTFunction:
    def test_unknown_key_returns_key(self):
        assert t("id", "does_not_exist_at_all") == "does_not_exist_at_all"

    def test_unknown_lang_falls_back_to_id(self):
        assert t("xx", "btn_home") == TEXTS["id"]["btn_home"]

    def test_missing_kwargs_returns_template(self):
        out = t("id", "welcome", name="A")
        # tidak raise; template dikembalikan apa adanya kalau format gagal
        assert "{" in out or "A" in out

    def test_has_key(self):
        assert has_key("id", "btn_home")
        assert has_key("en", "btn_home")
        assert not has_key("id", "nope_nope")


class TestFormatSafety:
    def test_no_broken_braces(self):
        """Kurung kurawal tunggal akan membuat .format() melempar error."""
        for lang, table in TEXTS.items():
            for key, value in table.items():
                # semua '{' harus jadi bagian dari placeholder bernama
                stripped = PLACEHOLDER_RE.sub("", value)
                assert "{" not in stripped, f"{lang}.{key}: kurung buka tak berpasangan"
                assert "}" not in stripped, f"{lang}.{key}: kurung tutup tak berpasangan"

    def test_known_html_tags_balanced(self):
        """Tag <b>/<i>/<code> seimbang di setiap string (HTML Telegram)."""
        for lang, table in TEXTS.items():
            for key, value in table.items():
                for tag in ("b", "i", "code", "pre"):
                    opens = len(re.findall(rf"<{tag}>", value))
                    closes = len(re.findall(rf"</{tag}>", value))
                    assert opens == closes, (
                        f"{lang}.{key}: <{tag}> {opens} buka vs {closes} tutup"
                    )

    def test_no_stray_percent_formatting(self):
        """Jangan campur %-format dengan str.format (sumber bug v1)."""
        for lang, table in TEXTS.items():
            for key, value in table.items():
                assert "%s" not in value, f"{lang}.{key} pakai %s"
                assert "%d" not in value, f"{lang}.{key} pakai %d"


class TestImportantStrings:
    @pytest.mark.parametrize("lang", ["id", "en"])
    def test_button_labels_short(self, lang):
        """Label tombol inline sebaiknya pendek supaya tidak terpotong."""
        for key, value in TEXTS[lang].items():
            if not key.startswith("btn_"):
                continue
            plain = re.sub(r"<[^>]+>", "", value)
            assert len(plain) <= 40, f"{lang}.{key} terlalu panjang: {plain!r}"

    def test_language_picker_has_both_options(self):
        import keyboards as kb
        for lang in ("id", "en"):
            markup = kb.pick_lang(lang)
            labels = [btn.text for row in markup.inline_keyboard for btn in row]
            joined = " ".join(labels)
            assert "Bahasa Indonesia" in joined
            assert "English" in joined
            callbacks = [btn.callback_data for row in markup.inline_keyboard for btn in row]
            assert "s:l:id" in callbacks and "s:l:en" in callbacks
