import unittest

from utils.order_logic import (
    append_history,
    archive_value,
    cleared_stage_statuses,
    drive_folder_url,
    history_entry,
    is_other_location,
    order_folder_name,
    date_bucket,
    is_done_value,
    parse_date_value,
    parse_id_list,
    status_row_color,
    status_sort_key,
    stuck_days,
    valid_folder_id,
)


class TestOrderLogic(unittest.TestCase):
    def test_archive_explicit(self):
        self.assertEqual(archive_value(True), "Так")
        self.assertEqual(archive_value(False), "Ні")

    def test_cleared_statuses_only_inactive_stages(self):
        cleared = cleared_stage_statuses(["Виготовлення"])
        self.assertNotIn("Виробництво статус", cleared)
        self.assertNotIn("Доставка статус", cleared)
        self.assertEqual(cleared["Заміри статус"], "")
        self.assertEqual(cleared["Монтаж статус"], "")

    def test_shared_delivery_stage_stays(self):
        cleared = cleared_stage_statuses(["Монтаж"])
        self.assertNotIn("Доставка статус", cleared)
        self.assertNotIn("Монтаж статус", cleared)

    def test_folder_id_only_no_links(self):
        self.assertEqual(valid_folder_id("abc123_-"), "abc123_-")
        self.assertEqual(valid_folder_id("https://drive.google.com/drive/folders/abc"), "")
        self.assertEqual(drive_folder_url("abc"), "https://drive.google.com/drive/folders/abc")
        self.assertEqual(drive_folder_url("https://example.com/x"), "")

    def test_folder_name_has_order_id(self):
        self.assertEqual(order_folder_name("ORD-2026-001", "Кухня"), "ORD-2026-001 — Кухня")

    def test_parse_ids(self):
        self.assertEqual(parse_id_list("CONT-001, CONT-002"), ["CONT-001", "CONT-002"])
        self.assertEqual(parse_id_list(""), [])

    def test_other_location(self):
        self.assertTrue(is_other_location("Німеччина", "Інше", "Об'єкт"))
        self.assertFalse(is_other_location("Німеччина", "Берлін", "Об'єкт"))

    def test_history_entry_diff(self):
        entry = history_entry(
            {"Назва замовлення": "Кухня", "Архів": "Ні", "Поточний статус": "x"},
            {"Назва замовлення": "Кухня 2", "Архів": "Ні", "Поточний статус": "y"},
            "Alex <a@example.com>",
            "2026-12-13 18:00:00",
        )
        self.assertIn("Alex", entry)
        self.assertIn("Кухня", entry)
        self.assertNotIn("Поточний статус", entry)

    def test_history_no_changes(self):
        self.assertEqual(history_entry({"Архів": "Ні"}, {"Архів": "Ні"}, "Alex", "t"), "")
        self.assertEqual(append_history("old", ""), "old")
        self.assertEqual(append_history("old", "new"), "old\nnew")


    def test_status_progressive_sort(self):
        statuses = [
            "Архівне замовлення",
            "Монтаж — в роботі",
            "Нове замовлення",
            "Заміри — готово",
            "КП / специфікація — виставлено, Доставка — не розпочато",
            "Заміри — не розпочато",
        ]
        self.assertEqual(
            sorted(statuses, key=status_sort_key),
            [
                "Нове замовлення",
                "Заміри — не розпочато",
                "Заміри — готово",
                "КП / специфікація — виставлено, Доставка — не розпочато",
                "Монтаж — в роботі",
                "Архівне замовлення",
            ],
        )

    def test_status_row_color(self):
        self.assertNotEqual(status_row_color("Нове замовлення"), "#FFFFFF")
        self.assertEqual(
            status_row_color("Дизайн — в роботі, КП / специфікація — не розпочато"),
            status_row_color("Дизайн — готово"),
        )
        self.assertEqual(status_row_color("щось невідоме"), "#FFFFFF")
        self.assertEqual(status_sort_key("Архів"), status_sort_key("Архівне замовлення"))
        self.assertNotEqual(status_row_color("Архів"), "#FFFFFF")


    def test_dates_buckets(self):
        from datetime import date
        today = date(2026, 12, 14)
        self.assertEqual(date_bucket("2026-12-13", today=today), "overdue")
        self.assertEqual(date_bucket("2026-12-14 10:00", today=today), "today")
        self.assertEqual(date_bucket("2026-12-20", today=today), "next7")
        self.assertEqual(date_bucket("2027-01-20", today=today), "later")
        self.assertEqual(date_bucket("2026-12-01", done=True, today=today), "done")
        self.assertEqual(date_bucket("", today=today), "unknown")
        self.assertTrue(is_done_value("Так"))
        self.assertFalse(is_done_value("Ні"))
        self.assertIsNotNone(parse_date_value("14.12.2026"))
        self.assertEqual(stuck_days("2026-11-14 10:00:00", today=today), 30)


if __name__ == "__main__":
    unittest.main()
