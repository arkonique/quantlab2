"""Versioned currency profiles and bounded business-date rule projections.

These are explicit single-currency research templates, not legal confirmations.
The stdlib implementation retains administrator sources and known exceptions;
QuantLib is used only by independent validation and is not a runtime dependency.
NZD is bounded at the end of the published Matariki holiday table (2052).
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
import hashlib
from pathlib import Path
import re

from . import instruments as dates

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
VERSION="major-currency-rates-2026-12-06-v1"
SUPPORTED_CURRENCIES=("USD","EUR","GBP","JPY","CHF","CAD","AUD","NZD")
_BENCHMARK_CURRENCY={"SOFR":"USD","ESTR":"EUR","EUROSTR":"EUR","SONIA":"GBP",
    "TONA":"JPY","TONAR":"JPY","SARON":"CHF","CORRA":"CAD","AONIA":"AUD","NZIONA":"NZD"}

_PROFILE_INPUTS={
    "USD":("USD-SOFR","ACT/360","US_GOVT_SECURITIES","US_SOFR",2,"America/New_York",
        "https://www.newyorkfed.org/markets/reference-rates/additional-information-about-reference-rates"),
    "EUR":("EUR-ESTR","ACT/360","EUR_TARGET","EUR_TARGET",2,"Europe/Brussels",
        "https://www.ecb.europa.eu/stats/financial_markets_and_interest_rates/euro_short-term_rate/html/index.en.html"),
    "GBP":("GBP-SONIA","ACT/365F","GBP_LONDON","GBP_LONDON",0,"Europe/London",
        "https://www.bankofengland.co.uk/markets/sonia-benchmark/sonia-key-features-and-policies"),
    "JPY":("JPY-TONA","ACT/365F","JPY_TOKYO","JPY_TOKYO",2,"Asia/Tokyo",
        "https://www.tfx.co.jp/en/rules/pdf/w-06.pdf"),
    "CHF":("CHF-SARON","ACT/360","CHF_ZURICH","CHF_ZURICH",2,"Europe/Zurich",
        "https://www.six-group.com/en/market-data/indices/switzerland/saron.html"),
    "CAD":("CAD-CORRA","ACT/365F","CAD_TORONTO","CAD_TORONTO",2,"America/Toronto",
        "https://www.bankofcanada.ca/rates/interest-rates/corra/methodology-calculating-corra/"),
    "AUD":("AUD-AONIA","ACT/365F","AUD_SYDNEY","AUD_SYDNEY",1,"Australia/Sydney",
        "https://www.rba.gov.au/mkt-operations/resources/cash-rate-methodology/"),
    "NZD":("NZD-NZIONA","ACT/365F","NZD_NZFMA","NZD_NZFMA",0,"Pacific/Auckland",
        "https://www.nzfbf.co.nz/files/benchmark-documents/NZFBF---OCR-Compound-Index-and-Realised-NZONIA-Operating-Principals-and-Methodology-January-2026.pdf"),
}

_CALENDARS={
    "EUR_TARGET":("EUR","https://www.ecb.europa.eu/paym/target/consolidation/profuse/shared/pdf/R2024.NOV_p1_fundamentals.en.pdf",
        "TARGET euro settlement business dates; not every national bank or the 24/7 TIPS service",2100),
    "GBP_LONDON":("GBP","https://www.gov.uk/bank-holidays",
        "London/England and Wales banking dates; not Scotland or Northern Ireland",2100),
    "JPY_TOKYO":("JPY","https://www.boj.or.jp/en/about/outline/holi.htm",
        "Japan bank business dates; projected equinox dates outside published snapshots",2099),
    "CHF_ZURICH":("CHF","https://www.six-group.com/dam/download/market-data/news/environment-calendar/docs/market-data-service-availability.pdf",
        "CHF currency holiday calendar for Zurich; not a universal Swiss cantonal calendar",2100),
    "CAD_TORONTO":("CAD","https://www.bankofcanada.ca/press/upcoming-events/bank-of-canada-holiday-schedule/",
        "Toronto Schedule I banking dates for CORRA; not the TSX trading calendar or all provinces",2100),
    "AUD_SYDNEY":("AUD","https://www.rba.gov.au/schedules-events/bank-holidays-2026.html",
        "Sydney banking business dates, including the NSW August bank holiday; not every Australian state",2100),
    "NZD_NZFMA":("NZD","https://www.nzfma.org/download/169338/NZBD%20FAQs%20-%20updated%2014.11.2025%20compare%2001.09.2025.pdf",
        "NZFMA New Zealand business dates: both Auckland/Wellington anniversaries before 2026; neither from 2026",2052),
    "NZD_WELLINGTON":("NZD","https://www.govt.nz/browse/work-and-tax/public-holidays-and-work/dates-for-public-holidays-and-anniversary-days/",
        "Wellington regional banking dates; an explicit legacy/regional choice, not the current NZBD template",2052),
}

# Matariki is legislated as an explicit date table, not a fixed annual rule.
# https://www.legislation.govt.nz/act/public/2022/0014/latest/LMS557893.html
_MATARIKI={2022:"06-24",2023:"07-14",2024:"06-28",2025:"06-20",2026:"07-10",
    2027:"06-25",2028:"07-14",2029:"07-06",2030:"06-21",2031:"07-11",2032:"07-02",
    2033:"06-24",2034:"07-07",2035:"06-29",2036:"07-18",2037:"07-10",2038:"06-25",
    2039:"07-15",2040:"07-06",2041:"07-19",2042:"07-11",2043:"07-03",2044:"06-24",
    2045:"07-07",2046:"06-29",2047:"07-19",2048:"07-03",2049:"06-25",2050:"07-15",
    2051:"06-30",2052:"06-21"}


def rate_profile(currency="USD"):
    if not isinstance(currency,str) or currency not in _PROFILE_INPUTS:
        raise ValueError("currency must be one of "+", ".join(SUPPORTED_CURRENCIES))
    index,day_count,calendar,observation,payment_lag,timezone,reference=_PROFILE_INPUTS[currency]
    return {"currency":currency,"index":index,"day_count":day_count,"overnight_day_count":day_count,
        "rate_day_count":day_count,"calendar":calendar,"observation_calendar":observation,
        "payment_calendar":calendar,"frequency_months":12,"fixed_frequency_months":12,
        "term_frequency_months":3,"payment_lag":payment_lag,"fixing_lag":2,
        "business_day":"modified_following","timezone":timezone,"market_timezone":timezone,
        "maximum_utc_offset_hours":{"USD":-4,"EUR":2,"GBP":1,"JPY":9,"CHF":2,"CAD":-4,"AUD":11,"NZD":13}[currency],"version":VERSION,
        "source_references":[reference],"reference":reference,"source_code_sha256":_SOURCE_HASH,
        "index_basis":"RBNZ official cash rate input to NZIONA; distinct from an overnight interbank transaction average or the OCR Compound Index" if currency=="NZD" else "Overnight reference-rate input; distinct from a policy target, term rate or compounded-index level",
        "template_basis":"Explicit research-template schedule defaults; not a legal confirmation or an assertion that every product uses these payment/fixing lags.",
        "limitations":["Single-currency cashflows only; no implicit FX conversion, cross-currency basis or collateral currency substitution.",
            "Future calendars are bounded labelled projections and require overrides for newly declared closures.",
            "A fixing index, policy target, term benchmark and compounded index are distinct inputs; no substitution is inferred."]}


def profiles():
    return [rate_profile(currency) for currency in SUPPORTED_CURRENCIES]


def index_currency(index):
    if not isinstance(index,str) or not index:
        raise ValueError("An explicit projection/fixing index is required")
    tokens=set(re.split("[-_]",index))
    currencies=tokens&set(SUPPORTED_CURRENCIES)
    currencies.update(_BENCHMARK_CURRENCY[token] for token in tokens if token in _BENCHMARK_CURRENCY)
    if len(currencies)>1:raise ValueError("A single-currency index cannot declare multiple currency identities")
    return next(iter(currencies)) if currencies else None


def reference_day_count(index):
    """Known reference definitions retain their own basis; custom names declare it."""
    currency=index_currency(index)
    if set(re.split("[-_]",index))&set(_BENCHMARK_CURRENCY):
        return _PROFILE_INPUTS[currency][1]
    return None


def check_index_currency(index,currency):
    inferred=index_currency(index)
    if inferred is not None and inferred!=currency:
        raise ValueError("Index currency "+inferred+" differs from declared leg currency "+currency)
    # Unqualified custom index names remain caller assertions. Metadata keeps
    # the explicit currency; no currency is guessed from a vendor mnemonic.
    return index


def _easter(year):
    a=year%19;b=year//100;c=year%100;d=b//4;e=b%4;f=(b+8)//25;g=(b-f+1)//3
    h=(19*a+b-d-g+15)%30;i=c//4;k=c%4;l=(32+2*e+2*i-h-k)%7;m=(a+11*h+22*l)//451
    return date(year,(h+l-7*m+114)//31,(h+l-7*m+114)%31+1)


def _monday_observed(day):
    return day+timedelta(days=(7-day.weekday())%7) if day.weekday()>=5 else day


def _paired_holidays(year,month,first):
    # Distinct consecutive public holidays retain distinct substitute weekdays.
    days={date(year,month,first),date(year,month,first+1)}
    for original in sorted(days):
        if original.weekday()<5:continue
        observed=original
        while observed.weekday()>=5 or observed in days:observed+=timedelta(days=1)
        days.add(observed)
    return days


def _japan(year):
    # Japan's published equinox dates take precedence. The conventional
    # astronomical approximation is labelled a rule projection elsewhere.
    leap=(year-2000)//4-(year-2000)//100+(year-2000)//400
    vernal=int(20.69115+(year-2000)*.242194-leap)
    autumn=int(23.09+(year-2000)*.242194-leap)
    holidays={date(year,1,1),dates._nth_weekday(year,1,0,2),date(year,2,11),
        date(year,3,vernal),date(year,4,29),date(year,5,3),date(year,5,4),date(year,5,5),
        dates._nth_weekday(year,9,0,3),date(year,9,autumn),date(year,11,3),date(year,11,23)}
    if year>=2020:holidays.add(date(year,2,23))
    if year==2018:holidays.add(date(year,12,23))
    if year in {2020,2021}:
        holidays.update({date(year,7,23 if year==2020 else 22),date(year,7,24 if year==2020 else 23),date(year,8,10 if year==2020 else 8)})
    else:holidays.update({dates._nth_weekday(year,7,0,3),date(year,8,11),dates._nth_weekday(year,10,0,2)})
    if year==2019:holidays.update({date(2019,4,30),date(2019,5,1),date(2019,5,2),date(2019,10,22)})
    # A weekday between two national holidays becomes a citizen's holiday.
    for day in tuple(holidays):
        middle=day+timedelta(days=1)
        if middle.weekday()<5 and middle+timedelta(days=1) in holidays:holidays.add(middle)
    # Sunday national holidays move to the next non-national weekday. The
    # Jan2/Jan3/Dec31 bank closures are not themselves national substitute days.
    national=set(holidays)
    for day in sorted(national):
        if day.weekday()!=6:continue
        observed=day+timedelta(days=1)
        while observed in national:observed+=timedelta(days=1)
        holidays.add(observed)
    holidays.update({date(year,1,2),date(year,1,3),date(year,12,31)})
    if year==2026:
        holidays.update({date(2026,3,20),date(2026,9,22),date(2026,9,23)})
    return holidays


@lru_cache(maxsize=16)
def _holiday_projection(name):
    _,_,_,last_year=_CALENDARS[name]
    holidays=set()
    for year in range(2018,last_year+1):
        easter=_easter(year)
        if name=="EUR_TARGET":
            holidays.update({date(year,1,1),easter-timedelta(days=2),easter+timedelta(days=1),date(year,5,1),date(year,12,25),date(year,12,26)})
        elif name=="GBP_LONDON":
            holidays.update({_monday_observed(date(year,1,1)),easter-timedelta(days=2),easter+timedelta(days=1),
                date(2020,5,8) if year==2020 else dates._nth_weekday(year,5,0,1),dates._last_weekday(year,8,0)})
            holidays.update(_paired_holidays(year,12,25))
            if year==2022:holidays.update({date(2022,6,2),date(2022,6,3),date(2022,9,19)})
            else:holidays.add(dates._last_weekday(year,5,0))
            if year==2023:holidays.add(date(2023,5,8))
        elif name=="JPY_TOKYO":holidays.update(_japan(year))
        elif name=="CHF_ZURICH":
            holidays.update({date(year,1,1),date(year,1,2),easter-timedelta(days=2),easter+timedelta(days=1),
                date(year,5,1),easter+timedelta(days=39),easter+timedelta(days=50),date(year,8,1),date(year,12,25),date(year,12,26)})
        elif name=="CAD_TORONTO":
            victoria=date(year,5,24);victoria-=timedelta(days=victoria.weekday())
            holidays.update({_monday_observed(date(year,1,1)),dates._nth_weekday(year,2,0,3),easter-timedelta(days=2),
                victoria,_monday_observed(date(year,7,1)),dates._nth_weekday(year,8,0,1),dates._nth_weekday(year,9,0,1),
                dates._nth_weekday(year,10,0,2),_monday_observed(date(year,11,11))})
            holidays.update(_paired_holidays(year,12,25))
            if year>=2021:holidays.add(_monday_observed(date(year,9,30)))
        elif name=="AUD_SYDNEY":
            holidays.update({_monday_observed(date(year,1,1)),_monday_observed(date(year,1,26)),
                easter-timedelta(days=2),easter+timedelta(days=1),date(year,4,25),dates._nth_weekday(year,6,0,2),
                dates._nth_weekday(year,8,0,1),dates._nth_weekday(year,10,0,1)})
            holidays.update(_paired_holidays(year,12,25))
            if year==2022:holidays.add(date(2022,9,22))
            if year==2026:holidays.add(date(2026,4,27))
            if year==2027:holidays.add(date(2027,4,26))
        else:
            holidays.update(_paired_holidays(year,1,1));holidays.update(_paired_holidays(year,12,25))
            holidays.update({_monday_observed(date(year,2,6)),easter-timedelta(days=2),easter+timedelta(days=1),
                _monday_observed(date(year,4,25)),dates._nth_weekday(year,6,0,1),dates._nth_weekday(year,10,0,4)})
            if year>=2022:holidays.add(date.fromisoformat(str(year)+"-"+_MATARIKI[year]))
            if name=="NZD_WELLINGTON" or year<2026:holidays.add(dates._nth_weekday(year,1,0,3)+timedelta(days=7) if dates._nth_weekday(year,1,0,3).day<19 else dates._nth_weekday(year,1,0,3))
            if name=="NZD_NZFMA" and year<2026:
                anchor=date(year,1,29);holidays.add(anchor+timedelta(days=((0-anchor.weekday()+3)%7)-3))
            if year==2022:holidays.add(date(2022,9,26))
    return frozenset(d for d in holidays if 2018<=d.year<=last_year)


def calendar_info(name,*,start="2018-01-01",end=None,overrides=None):
    if name not in _CALENDARS:raise ValueError("Unknown currency rate calendar: "+str(name))
    currency,source,scope,last_year=_CALENDARS[name]
    lower=dates._date(start);upper=dates._date(end or f"{last_year}-12-31")
    if lower>upper or lower<date(2018,1,1) or upper>date(last_year,12,31):
        raise ValueError(f"{name} coverage is 2018-01-01 through {last_year}-12-31")
    holidays={day for day in _holiday_projection(name) if lower<=day<=upper}
    adjustments={"add_holidays":[],"remove_holidays":[]}
    if overrides is not None:
        if not isinstance(overrides,dict) or set(overrides)-{"add_holidays","remove_holidays","source"} or not isinstance(overrides.get("source"),str) or not overrides["source"]:
            raise ValueError("Calendar overrides need bounded holiday lists and an explicit source")
        for field in adjustments:
            values=overrides.get(field,[])
            if not isinstance(values,list) or len(values)>1000:raise ValueError("Calendar overrides must be bounded date lists")
            parsed={dates._date(value) for value in values}
            if any(not lower<=day<=upper for day in parsed):raise ValueError("Calendar override outside coverage")
            adjustments[field]=sorted(day.isoformat() for day in parsed)
            holidays=holidays|parsed if field=="add_holidays" else holidays-parsed
    references=[source]
    if currency=="NZD":references.extend([
        "https://www.legislation.govt.nz/act/public/2022/0014/latest/LMS557893.html",
        "https://www.asxonline.com/content/asxonline/public/notices/2026/march/0317.26.03.html"])
    if currency=="AUD":references.append("https://www.nsw.gov.au/about-nsw/public-holidays")
    return {"name":name,"currency":currency,"start":lower.isoformat(),"end":upper.isoformat(),
        "holidays":sorted(day.isoformat() for day in holidays),"source":source,"source_references":references,
        "as_of":"2026-12-06","version":VERSION,"scope":scope,
        "verified_years":[],"reference_checked_years":[2026],
        "basis":"Versioned bounded holiday-rule projection with administrator exception dates; outside independently checked years this is not an officially verified future calendar.",
        "overrides":adjustments,"override_source":overrides.get("source") if overrides else None,
        "source_code_sha256":_SOURCE_HASH,
        "limitations":["Research business-date template, not a universal legal/settlement-system certification.",
            "Future legislative, emergency and administrator changes require a new version or explicit sourced override."]+
            (["NZD coverage ends in 2052; no Matariki date beyond the published statutory table is invented."] if currency=="NZD" else [])+
            (["JPY coverage ends in 2099; the equinox-rule century extension is outside this validated projection."] if currency=="JPY" else [])}


def calendar_names():
    return tuple(_CALENDARS)
