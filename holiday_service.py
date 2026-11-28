import logging
import requests

from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

from database import get_connection

logger = logging.getLogger(__name__)

HOLIDAY_API_URL = "https://date.nager.at/api/v3/PublicHolidays"
COUNTRY_CODE = "PH"
REQUEST_TIMEOUT = 10

FIXED_PH_HOLIDAYS = (
    (1, 1, "New Year's Day"),
    (2, 25, "EDSA People Power Revolution Anniversary"),
    (4, 9, "Araw ng Kagitingan"),
    (5, 1, "Labor Day"),
    (6, 12, "Independence Day"),
    (8, 21, "Ninoy Aquino Day"),
    (11, 1, "All Saints' Day"),
    (11, 2, "All Souls' Day"),
    (11, 30, "Bonifacio Day"),
    (12, 8, "Feast of the Immaculate Conception"),
    (12, 25, "Christmas Day"),
    (12, 30, "Rizal Day"),
    (12, 31, "Last Day of the Year"),
)


def _statutory_ph_holidays(year: int) -> dict[date, str]:
    holidays = {date(year, m, d): name for m, d, name in FIXED_PH_HOLIDAYS}
    aug_31 = date(year, 8, 31)
    holidays[aug_31 - timedelta(days=aug_31.weekday())] = "National Heroes Day"
    return holidays


def _read_db_cached_holidays(year: int) -> set[date] | None:
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS holiday_cache (
                        year INTEGER NOT NULL,
                        holiday_date TEXT NOT NULL,
                        name TEXT NOT NULL,
                        source TEXT NOT NULL,
                        fetched_at TEXT NOT NULL,
                        PRIMARY KEY (year, holiday_date)
                    )
                    """
                )
                cur.execute(
                    "SELECT holiday_date FROM holiday_cache WHERE year = ? AND source = 'UPSTREAM_API'",
                    (year,),
                )
                rows = cur.fetchall()
                if rows:
                    return {date.fromisoformat(r[0]) for r in rows}
    except Exception:
        logger.debug("Unable to read SQLite holiday_cache for year=%s", year, exc_info=True)
    return None


def _write_db_cached_holidays(year: int, holidays: dict[date, str], source: str) -> None:
    try:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS holiday_cache (
                        year INTEGER NOT NULL,
                        holiday_date TEXT NOT NULL,
                        name TEXT NOT NULL,
                        source TEXT NOT NULL,
                        fetched_at TEXT NOT NULL,
                        PRIMARY KEY (year, holiday_date)
                    )
                    """
                )
                for h_date, h_name in holidays.items():
                    cur.execute(
                        """
                        INSERT OR REPLACE INTO holiday_cache (year, holiday_date, name, source, fetched_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (year, h_date.isoformat(), h_name, source, now_iso),
                    )
            conn.commit()
    except Exception:
        logger.debug("Unable to persist SQLite holiday_cache for year=%s", year, exc_info=True)


@lru_cache(maxsize=16)
def get_public_holidays(year):
    """
    Retrieve Philippine public holidays for a specific year.
    Persists upstream API results in SQLite holiday_cache and falls back to cached/statutory PH holidays if unreachable.
    """
    url = f"{HOLIDAY_API_URL}/{year}/{COUNTRY_CODE}"

    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        holidays = response.json()

        if not isinstance(holidays, list):
            raise ValueError("Invalid holiday API response.")

        holiday_map: dict[date, str] = {}
        for holiday in holidays:
            if not isinstance(holiday, dict):
                continue
            holiday_date = holiday.get("date")
            if holiday_date:
                parsed_date = date.fromisoformat(holiday_date)
                holiday_map[parsed_date] = holiday.get("localName") or holiday.get("name") or "PH Holiday"

        if holiday_map:
            _write_db_cached_holidays(year, holiday_map, "UPSTREAM_API")
            return set(holiday_map.keys())

    except (requests.RequestException, ValueError, TypeError) as error:
        logger.warning(
            "Philippine holiday service degraded for year=%s; using cached/statutory fallback: %s",
            year,
            error,
        )
        cached = _read_db_cached_holidays(year)
        if cached:
            return cached

    return set(_statutory_ph_holidays(year).keys())


def is_working_day(check_date):
    if check_date.weekday() >= 5:
        return False
    holidays = get_public_holidays(check_date.year)
    if check_date in holidays:
        return False
    return True


def calculate_deadline(start_date, working_days):
    if not isinstance(start_date, date):
        raise TypeError("start_date must be a date object.")
    if not isinstance(working_days, int) or isinstance(working_days, bool):
        raise TypeError("working_days must be an integer.")
    if working_days < 0:
        raise ValueError("working_days cannot be negative.")

    current_date = start_date
    days_counted = 0
    while days_counted < working_days:
        current_date += timedelta(days=1)
        if is_working_day(current_date):
            days_counted += 1
    return current_date


def count_working_days(start_date, end_date):
    if end_date < start_date:
        raise ValueError("End date cannot be before start date.")
    current_date = start_date
    total_working_days = 0
    while current_date < end_date:
        current_date += timedelta(days=1)
        if is_working_day(current_date):
            total_working_days += 1
    return total_working_days
