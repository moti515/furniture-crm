"""Тести вирівнювання схеми: заголовки реальних таблиць проти коду.

Запуск: python3 -m unittest discover -s tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.schema import build_row, canonical_header, records_from_values, write_ranges


class CanonicalHeaderTest(unittest.TestCase):
    def test_master_config_aliases(self):
        self.assertEqual(canonical_header("Email"), "Email(и)")
        self.assertEqual(canonical_header("Email користувача"), "Email(и)")
        self.assertEqual(canonical_header("ID бази"), "ID бази даних")
        self.assertEqual(canonical_header("ID папки Drive"), "ID папки Google Drive")

    def test_slash_spacing(self):
        self.assertEqual(
            canonical_header("Замовник/Представник"), "Замовник / Представник"
        )
        self.assertEqual(canonical_header("Ім'я/Напрямок"), "Ім'я / Напрямок")
        self.assertEqual(canonical_header("Роль/Категорія"), "Роль / Категорія")

    def test_parenthesised_stage_suffix(self):
        self.assertEqual(canonical_header("Заміри (статус)"), "Заміри статус")
        self.assertEqual(canonical_header("Дизайн (коментар)"), "Дизайн коментар")

    def test_code_exceptions_kept(self):
        # Код пише ці назви саме так — нормалізація не має їх ламати.
        self.assertEqual(
            canonical_header("Суть/Зміст замовлення"), "Суть/Зміст замовлення"
        )
        self.assertEqual(canonical_header("Тип (Фіз./Юр.)"), "Тип (Фіз./Юр.)")

    def test_apostrophe_variants(self):
        self.assertEqual(canonical_header("Ім’я / Напрямок"), "Ім'я / Напрямок")
        self.assertEqual(canonical_header("Назва об’єкта"), "Назва об'єкта")


class RecordsFromValuesTest(unittest.TestCase):
    def test_real_sheet_headers_become_canonical_keys(self):
        values = [
            ["Email", "Роль", "Ім'я/Напрямок", "ID бази", "ID папки Drive"],
            ["admin@example.com", "admin", "Test", "sheet-1", "folder-1"],
        ]
        (record,) = records_from_values(values)
        self.assertEqual(record["Email(и)"], "admin@example.com")
        self.assertEqual(record["ID бази даних"], "sheet-1")
        self.assertEqual(record["ID папки Google Drive"], "folder-1")
        self.assertEqual(record["Ім'я / Напрямок"], "Test")

    def test_duplicate_header_does_not_break_sheet(self):
        # Саме дубль «Поточний статус» робив базу Rightwood недоступною.
        values = [
            ["ID Замовлення", "Поточний статус", "Поточний статус"],
            ["ORD-2026-001", "в роботі", ""],
        ]
        (record,) = records_from_values(values)
        self.assertEqual(record["Поточний статус"], "в роботі")

    def test_empty_rows_skipped_short_rows_padded(self):
        values = [["A", "B"], ["", ""], ["only-a"]]
        self.assertEqual(records_from_values(values), [{"A": "only-a", "B": ""}])


class BuildRowTest(unittest.TestCase):
    def test_payload_maps_back_to_actual_sheet_headers(self):
        headers = ["ID Замовлення", "Замовник/Представник", "Заміри (статус)"]
        row, dropped = build_row(
            headers,
            {
                "ID Замовлення": "ORD-2026-001",
                "Замовник / Представник": "Петро",
                "Заміри статус": "готово",
            },
        )
        self.assertEqual(row, ["ORD-2026-001", "Петро", "готово"])
        self.assertEqual(dropped, [])

    def test_unknown_columns_preserved_on_contact_edit(self):
        headers = ["ID Контакту", "ПІБ / Назва", "Теги", "Історія змін"]
        existing = ["CONT-001", "Старе ім'я", "vip", "2026-12-01 створено"]
        row, dropped = build_row(
            headers,
            {"ID Контакту": "CONT-001", "ПІБ / Назва": "Нове ім'я"},
            existing,
        )
        self.assertEqual(row, ["CONT-001", "Нове ім'я", "vip", "2026-12-01 створено"])
        self.assertEqual(dropped, [])

    def test_fields_without_column_are_reported_not_silently_lost(self):
        headers = ["ID Контакту", "ПІБ / Назва", "Теги", "Нотатки"]
        row, dropped = build_row(
            headers,
            {"ID Контакту": "CONT-001", "Нік Telegram": "@petro", "Коментар": "x"},
        )
        # «Коментар» тепер мапиться на стару колонку «Нотатки», губиться тільки Telegram.
        self.assertEqual(dropped, ["Нік Telegram"])
        self.assertEqual(row[0], "CONT-001")
        self.assertEqual(row[3], "x")


class FormulaColumnTest(unittest.TestCase):
    # «Поточний статус» (колонка M) обчислює формула з M1 — писати туди не можна.
    HEADERS = (
        ["ID Замовлення"] + [f"Колонка {i}" for i in range(1, 12)]
        + ["Поточний статус", "Тип замовлення", "Папка на Диску"]
    )

    def test_write_ranges_skip_formula_column_m(self):
        row = [str(i) for i in range(len(self.HEADERS))]
        ranges = write_ranges(self.HEADERS, row, 2)
        self.assertEqual([r for r, _ in ranges], ["A2:L2", "N2:O2"])
        written = [v for _, values in ranges for v in values[0]]
        self.assertNotIn("12", written)  # значення колонки M не пишеться

    def test_formula_column_in_payload_is_ignored_not_dropped(self):
        row, dropped = build_row(
            self.HEADERS,
            {"ID Замовлення": "ORD-2026-001", "Поточний статус": ""},
            [""] * len(self.HEADERS),
        )
        self.assertEqual(dropped, [])
        self.assertEqual(row[0], "ORD-2026-001")


class TestContactsHeaders(unittest.TestCase):
    def test_old_contacts_headers_map_to_canonical(self):
        # Старі таблиці Contacts до узгодження зі скриптом шаблона.
        self.assertEqual(canonical_header("Email"), "Email(и)")
        self.assertEqual(canonical_header("Email користувача"), "Email(и)")
        self.assertEqual(canonical_header("Місто/Країна"), "Адреса / Місто")
        self.assertEqual(canonical_header("Нотатки"), "Коментар")
        self.assertEqual(canonical_header("ПІБ/Назва"), "ПІБ / Назва")
        row, dropped = build_row(
            ["ID Контакту", "Email", "Місто/Країна", "Нотатки"],
            {"Email(и)": "a@b.c", "Адреса / Місто": "Берлін", "Коментар": "тест"},
        )
        self.assertEqual(dropped, [])
        self.assertEqual(row, ["", "a@b.c", "Берлін", "тест"])


if __name__ == "__main__":
    unittest.main()
