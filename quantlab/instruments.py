"""Explicit date conventions and bounded, source-attributed calendar snapshots.

These utilities prepare dated cashflow schedules. They do not infer a security's
legal terms, market identifier, exchange, coupon day count, or settlement rules.
"""
from __future__ import annotations

import calendar as _calendar
import hashlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()

NYSE_SOURCE = "https://www.nyse.com/trade/hours-calendars"
OPM_SOURCE = "https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/"
CALENDAR_AS_OF = "2026-12-05"

# Official regular-core full-day closure snapshot. No Arca/overnight sessions.
NYSE_HOLIDAYS = {
    2026: "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25".split(),
    2027: "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24".split(),
    2028: "01-17 02-21 04-14 05-29 06-19 07-04 09-04 11-23 12-25".split(),
}
NYSE_EARLY = {"2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24"}


def _date(value):
    if type(value) is date:
        return value
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("Dates must be YYYY-MM-DD without a time component")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid date: " + str(value)) from None


def _integer(value, label, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{label} must be an integer in [{minimum},{maximum}]")
    return value


def _nth_weekday(year, month, weekday, occurrence):
    first = date(year, month, 1)
    return first + timedelta(days=(weekday-first.weekday()) % 7 + 7*(occurrence-1))


def _last_weekday(year, month, weekday):
    last = date(year, month, _calendar.monthrange(year, month)[1])
    return last - timedelta(days=(last.weekday()-weekday) % 7)


def _observed(day):
    return day-timedelta(days=1) if day.weekday() == 5 else day+timedelta(days=1) if day.weekday() == 6 else day


def _federal_holidays(year):
    # Only exposed within the bounded official-snapshot coverage. New Year's
    # observed Friday can fall in the preceding calendar year.
    holidays = {_observed(date(y, month, day)) for y in (year, year+1)
                for month, day in ((1,1),(6,19),(7,4),(11,11),(12,25))}
    holidays.update({_nth_weekday(year,1,0,3), _nth_weekday(year,2,0,3),
                     _last_weekday(year,5,0), _nth_weekday(year,9,0,1),
                     _nth_weekday(year,10,0,2), _nth_weekday(year,11,3,4)})
    return {d for d in holidays if d.year == year}


def calendar_info(name="WEEKENDS"):
    if isinstance(name, dict):
        holidays = name.get("holidays", [])
        if not isinstance(holidays, list) or len(holidays) > 10000:
            raise ValueError("Custom holidays must be a list of at most 10,000 dates")
        lower, upper = _date(name.get("start", "1900-01-01")), _date(name.get("end", "2100-12-31"))
        if lower > upper:
            raise ValueError("Custom calendar coverage is reversed")
        parsed = {_date(d) for d in holidays}
        if any(d < lower or d > upper for d in parsed):
            raise ValueError("Custom holiday outside declared coverage")
        return {"name":str(name.get("name", "CUSTOM")), "start":lower.isoformat(), "end":upper.isoformat(),
                "holidays":sorted(d.isoformat() for d in parsed), "source":str(name.get("source", "user-supplied")),
                "scope":"User-supplied date calendar; no trading hours inferred", "as_of":name.get("as_of")}
    if name == "WEEKENDS":
        return {"name":name,"start":"1900-01-01","end":"2100-12-31","source":None,
                "scope":"Saturday/Sunday only; not a market calendar","as_of":None}
    if name not in {"NYSE", "US_FEDERAL"}:
        raise ValueError("Calendar must be WEEKENDS, NYSE, US_FEDERAL, or a custom calendar object")
    return {"name":name, "start":"2026-01-01","end":"2028-12-31", "as_of":CALENDAR_AS_OF,
            "source":NYSE_SOURCE if name == "NYSE" else OPM_SOURCE,
            "scope":"NYSE regular-core cash-equity sessions only; no Arca/overnight/options sessions" if name == "NYSE" else "US federal employee holiday calendar; NOT a Treasury/SIFMA/DTCC settlement calendar",
            "limitations":["Published calendar snapshot; emergency closures or later schedule changes require refresh.",
                            "No historical holiday extrapolation or automatic identification of a security's settlement market."]}


def is_business_day(day, calendar="WEEKENDS"):
    day = _date(day)
    info = calendar_info(calendar)
    if not _date(info["start"]) <= day <= _date(info["end"]):
        raise ValueError("Date lies outside declared calendar coverage")
    if day.weekday() >= 5:
        return False
    if isinstance(calendar, dict):
        return day.isoformat() not in info["holidays"]
    if calendar == "NYSE":
        return day.strftime("%m-%d") not in NYSE_HOLIDAYS[day.year]
    if calendar == "US_FEDERAL":
        return day not in _federal_holidays(day.year)
    return True


def adjust(day, convention="modified_following", calendar="WEEKENDS"):
    day = _date(day)
    if convention not in {"unadjusted","following","modified_following","preceding","modified_preceding"}:
        raise ValueError("Unknown business-day convention")
    # Even unadjusted dates retain a declared coverage boundary.
    is_business_day(day, calendar)
    if convention == "unadjusted" or is_business_day(day, calendar):
        return day.isoformat()
    step = -1 if convention in {"preceding","modified_preceding"} else 1
    candidate = day
    for _ in range(370):
        candidate += timedelta(days=step)
        if is_business_day(candidate, calendar):
            if convention.startswith("modified_") and candidate.month != day.month:
                return adjust(day, "following" if step == -1 else "preceding", calendar)
            return candidate.isoformat()
    raise ValueError("No business day found within bounded search")


def advance_business_days(day, days, calendar="WEEKENDS"):
    day = _date(day)
    days = _integer(days, "days", -10000, 10000)
    is_business_day(day, calendar)
    step = 1 if days >= 0 else -1
    remaining = abs(days)
    while remaining:
        day += timedelta(days=step)
        if is_business_day(day, calendar):
            remaining -= 1
    return day.isoformat()


def add_months(day, months, end_of_month=False):
    day = _date(day)
    months = _integer(months, "months", -2400, 2400)
    absolute = day.year*12 + day.month-1 + months
    year, month = divmod(absolute, 12)
    month += 1
    if not 1 <= year <= 9999:
        raise ValueError("Date arithmetic outside supported range")
    last = _calendar.monthrange(year,month)[1]
    was_end = day.day == _calendar.monthrange(day.year,day.month)[1]
    return date(year,month,last if end_of_month and was_end else min(day.day,last)).isoformat()


def year_fraction(start, end, convention="ACT/365F"):
    start, end = _date(start), _date(end)
    if end < start:
        return -year_fraction(end,start,convention)
    aliases = {"ACT/ACT":"ACT/ACT ISDA", "30/360":"30/360 US", "30E/360":"30E/360"}
    convention = aliases.get(convention, convention)
    if convention in {"ACT/360","ACT/365F"}:
        return (end-start).days / (360 if convention == "ACT/360" else 365)
    if convention == "ACT/ACT ISDA":
        total, cursor = 0., start
        while cursor < end:
            boundary = end if cursor.year == end.year else date(cursor.year+1,1,1)
            total += (boundary-cursor).days/(366 if _calendar.isleap(cursor.year) else 365)
            cursor = boundary
        return total
    d1, d2 = start.day, end.day
    if convention == "30E/360":
        d1, d2 = min(d1,30),min(d2,30)
    elif convention == "30/360 US":
        first_feb_end = start.month == 2 and d1 == _calendar.monthrange(start.year,2)[1]
        second_feb_end = end.month == 2 and d2 == _calendar.monthrange(end.year,2)[1]
        if first_feb_end and second_feb_end:
            d2 = 30
        if first_feb_end:
            d1 = 30
        if d2 == 31 and d1 >= 30:
            d2 = 30
        if d1 == 31:
            d1 = 30
    else:
        raise ValueError("Unknown day-count convention")
    return ((end.year-start.year)*360+(end.month-start.month)*30+d2-d1)/360


def schedule(start, end, frequency_months=6, *, calendar="WEEKENDS", business_day="modified_following",
             end_of_month=False, day_count="ACT/365F", direction="backward", payment_lag=0,
             settlement=None, time_day_count="ACT/365F"):
    """Generate anchored coupon dates; stubs are explicit periods, not regularized away."""
    start, end = _date(start), _date(end)
    frequency_months = _integer(frequency_months,"frequency_months",1,120)
    payment_lag = _integer(payment_lag,"payment_lag",0,100)
    if start >= end or (end-start).days > 365*100:
        raise ValueError("Schedule start/end must increase within a 100-year horizon")
    if direction not in {"forward","backward"} or type(end_of_month) is not bool:
        raise ValueError("Invalid generation direction or end_of_month flag")
    calendar_info(calendar)
    anchor = start if direction == "forward" else end
    generated = [anchor]
    for k in range(1,1201):
        candidate = _date(add_months(anchor,k*frequency_months*(1 if direction == "forward" else -1),end_of_month))
        if (candidate >= end if direction == "forward" else candidate <= start):
            break
        generated.append(candidate)
    dates = [start]+sorted(d for d in generated if start < d < end)+[end]
    valuation = _date(settlement) if settlement else start
    periods = []
    for a,b in zip(dates,dates[1:]):
        adjusted = adjust(b,business_day,calendar)
        paid = advance_business_days(adjusted,payment_lag,calendar)
        periods.append({"accrual_start":a.isoformat(),"accrual_end":b.isoformat(),"payment_date":paid,
                        "accrual_fraction":year_fraction(a,b,day_count),
                        "time_from_settlement":year_fraction(valuation,paid,time_day_count)})
    adjusted_dates = [adjust(d,business_day,calendar) for d in dates]
    if any(a >= b for a,b in zip(adjusted_dates,adjusted_dates[1:])):
        raise ValueError("Business-day adjustment collapses/reverses schedule dates")
    return {"unadjusted_dates":[d.isoformat() for d in dates], "adjusted_dates":adjusted_dates,
            "periods":periods,"payment_times":[p["time_from_settlement"] for p in periods],
            "accruals":[p["accrual_fraction"] for p in periods], "day_count":day_count,
            "time_day_count":time_day_count,"calendar":calendar_info(calendar),
            "generation_direction":direction,"end_of_month":end_of_month,
            "limitations":["Terms are explicit user inputs; no security-specific legal convention is inferred.",
                            "US_FEDERAL is not a bond/DTCC settlement calendar. Schedules do not infer ex-dividend or fixing lags."]}


def nyse_session(day):
    """NYSE regular-core session only, with the bounded official early-close snapshot."""
    day = _date(day)
    if not is_business_day(day,"NYSE"):
        return {"date":day.isoformat(),"open":False,"calendar":calendar_info("NYSE")}
    spring = _nth_weekday(day.year,3,6,2)
    autumn = _nth_weekday(day.year,11,6,1)
    offset = -4 if spring <= day < autumn else -5
    tz = timezone(timedelta(hours=offset))
    early = day.isoformat() in NYSE_EARLY
    opening = datetime(day.year,day.month,day.day,9,30,tzinfo=tz)
    closing = datetime(day.year,day.month,day.day,13 if early else 16,tzinfo=tz)
    return {"date":day.isoformat(),"open":True,"early_close":early,
            "open_utc":opening.astimezone(timezone.utc).isoformat(),"close_utc":closing.astimezone(timezone.utc).isoformat(),
            "calendar":calendar_info("NYSE")}
