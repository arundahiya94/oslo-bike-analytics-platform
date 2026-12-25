"""Norwegian public holidays."""

from __future__ import annotations

from datetime import date, timedelta


def easter_sunday(year: int) -> date:
    """Gregorian Easter (anonymous algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    j = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * j) // 451
    month, day = divmod(h + j - 7 * m + 114, 31)
    return date(year, month, day + 1)


def holidays(year: int) -> dict[date, str]:
    easter = easter_sunday(year)
    moving = {
        -3: "Maundy Thursday",
        -2: "Good Friday",
        0: "Easter Sunday",
        1: "Easter Monday",
        39: "Ascension Day",
        49: "Whit Sunday",
        50: "Whit Monday",
    }
    days = {easter + timedelta(days=offset): name for offset, name in moving.items()}
    fixed = {
        (1, 1): "New Year's Day",
        (5, 1): "Labour Day",
        (5, 17): "Constitution Day",
        (12, 25): "Christmas Day",
        (12, 26): "Boxing Day",
    }
    for (month, day), name in fixed.items():
        days[date(year, month, day)] = name
    return days
