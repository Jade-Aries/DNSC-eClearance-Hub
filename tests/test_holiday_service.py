import unittest

from datetime import date
from unittest.mock import MagicMock, patch

from holiday_service import (
    calculate_deadline,
    count_working_days,
    get_public_holidays,
    is_working_day,
)


# ============================================================
# HOLIDAY SERVICE TESTS
# ============================================================

class TestHolidayService(unittest.TestCase):

    # Mock Philippine holidays for testing
    MOCK_HOLIDAYS = {
        date(2026, 4, 2),  # Maundy Thursday
        date(2026, 4, 3),  # Good Friday
        date(2026, 4, 9),  # Araw ng Kagitingan
    }

    @patch("holiday_service.requests.get")
    def test_public_holidays_request_uses_year_then_country_code(
        self,
        mock_get
    ):
        response = MagicMock()
        response.json.return_value = [{"date": "2099-01-01"}]
        mock_get.return_value = response

        holidays = get_public_holidays(2099)

        mock_get.assert_called_once_with(
            "https://date.nager.at/api/v3/PublicHolidays/2099/PH",
            timeout=10
        )
        self.assertEqual(holidays, {date(2099, 1, 1)})

    @patch(
        "holiday_service.get_public_holidays"
    )
    def test_weekday_is_working_day(
        self,
        mock_holidays
    ):

        mock_holidays.return_value = set()

        self.assertTrue(
            is_working_day(
                date(2026, 4, 6)
            )
        )

    @patch(
        "holiday_service.get_public_holidays"
    )
    def test_saturday_is_not_working_day(
        self,
        mock_holidays
    ):

        mock_holidays.return_value = set()

        self.assertFalse(
            is_working_day(
                date(2026, 4, 4)
            )
        )

    @patch(
        "holiday_service.get_public_holidays"
    )
    def test_sunday_is_not_working_day(
        self,
        mock_holidays
    ):

        mock_holidays.return_value = set()

        self.assertFalse(
            is_working_day(
                date(2026, 4, 5)
            )
        )

    @patch(
        "holiday_service.get_public_holidays"
    )
    def test_public_holiday_is_not_working_day(
        self,
        mock_holidays
    ):

        mock_holidays.return_value = (
            self.MOCK_HOLIDAYS
        )

        self.assertFalse(
            is_working_day(
                date(2026, 4, 2)
            )
        )

    @patch(
        "holiday_service.get_public_holidays"
    )
    def test_deadline_skips_weekends_and_holidays(
        self,
        mock_holidays
    ):

        mock_holidays.return_value = (
            self.MOCK_HOLIDAYS
        )

        deadline = calculate_deadline(
            date(2026, 4, 1),
            5
        )

        self.assertEqual(
            deadline,
            date(2026, 4, 13)
        )

    @patch(
        "holiday_service.get_public_holidays"
    )
    def test_working_day_count(
        self,
        mock_holidays
    ):

        mock_holidays.return_value = (
            self.MOCK_HOLIDAYS
        )

        total = count_working_days(
            date(2026, 4, 1),
            date(2026, 4, 13)
        )

        self.assertEqual(
            total,
            5
        )

    def test_negative_working_days_rejected(self):

        with self.assertRaises(ValueError):

            calculate_deadline(
                date(2026, 4, 1),
                -5
            )

    def test_invalid_working_days_type_rejected(self):

        with self.assertRaises(TypeError):

            calculate_deadline(
                date(2026, 4, 1),
                "five"
            )

    def test_end_date_before_start_date_rejected(self):

        with self.assertRaises(ValueError):

            count_working_days(
                date(2026, 4, 13),
                date(2026, 4, 1)
            )


# ============================================================
# TEST EXECUTION
# ============================================================

if __name__ == "__main__":

    unittest.main(verbosity=2)