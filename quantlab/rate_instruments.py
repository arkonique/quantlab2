"""Dated major-currency rate conventions feeding explicit native coupons.

Calendar projections are labelled as projections. Fixing availability is an
observed UTC timestamp, never a guessed 08:00 publication or an effective date.
Date-to-time conversion uses the declared curve valuation DATE; availability
uses the separately declared valuation INSTANT.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from calendar import monthrange
from functools import lru_cache
import hashlib
import math
from pathlib import Path

from . import instruments as dates
from . import rate_conventions as currency_conventions

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
YEAR_SECONDS=365*86400
CALENDAR_VERSION="usd-rates-2026-12-06-v1"
SIFMA_URL="https://www.sifma.org/resources/general/holiday-schedule"
NYFED_URL="https://www.newyorkfed.org/markets/reference-rates/additional-information-about-reference-rates"
GOOD_FRIDAY_NOTICE="https://www.newyorkfed.org/markets/opolicy/operating_policy_260312a"
QL_REFERENCE="https://github.com/lballabio/QuantLib/blob/master/ql/time/calendars/unitedstates.cpp"
ARRC_REFERENCE="https://www.newyorkfed.org/medialibrary/Microsites/arrc/files/2021/users-guide-to-sofr2021-update.pdf"
_VERIFIED_2026={"2026-01-01","2026-01-19","2026-02-16","2026-05-25","2026-06-19","2026-07-03","2026-09-07","2026-10-12","2026-11-11","2026-11-26","2026-12-25"}


def _number(value,label):
    if type(value) not in (float,int):raise ValueError(label+" must be a finite number")
    try:result=float(value)
    except (ValueError,OverflowError):raise ValueError(label+" must be a finite number") from None
    if not math.isfinite(result):raise ValueError(label+" must be a finite number")
    return result


def _utc(value,label="valuation_time"):
    if not isinstance(value,str):raise ValueError(label+" must be an ISO timestamp with timezone")
    try:result=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError:raise ValueError(label+" must be an ISO timestamp with timezone") from None
    if result.tzinfo is None:raise ValueError(label+" requires an explicit timezone")
    return result.astimezone(timezone.utc)


def _valuation(valuation_time,valuation_date=None):
    instant=_utc(valuation_time)
    day=dates._date(valuation_date) if valuation_date else instant.date()
    if abs((day-instant.date()).days)>1:raise ValueError("valuation_date must be within one day of the UTC valuation instant")
    return instant,day


def _easter(year):
    # Gregorian computus; this calculates a movable date, not a market closure.
    a=year%19;b=year//100;c=year%100;d=b//4;e=b%4;f=(b+8)//25;g=(b-f+1)//3
    h=(19*a+b-d-g+15)%30;i=c//4;k=c%4;l=(32+2*e+2*i-h-k)%7;m=(a+11*h+22*l)//451
    month=(h+l-7*m+114)//31;day=(h+l-7*m+114)%31+1
    return date(year,month,day)


@lru_cache(maxsize=2)
def _projected_holidays(name):
    holidays=set()
    for year in range(2018,2101):
        for month,day in ((1,1),(7,4),(12,25)):
            actual=date(year,month,day)
            # Government securities have no Friday New-Year observance when
            # Jan 1 is Saturday. Independence and Christmas do move to Friday.
            observed=actual+timedelta(days=1) if actual.weekday()==6 else actual-timedelta(days=1) if actual.weekday()==5 and month!=1 else actual
            holidays.add(observed)
        holidays.update({dates._nth_weekday(year,1,0,3),dates._nth_weekday(year,2,0,3),
                         dates._last_weekday(year,5,0),dates._nth_weekday(year,9,0,1),
                         dates._nth_weekday(year,10,0,2),dates._nth_weekday(year,11,3,4)})
        if year>=2022:holidays.add(dates._observed(date(year,6,19)))
        veteran=date(year,11,11)
        holidays.add(veteran+timedelta(days=1) if veteran.weekday()==6 else veteran)
        good_friday=_easter(year)-timedelta(days=2)
        # GovSec trading early-closes when Good Friday is the first Friday of
        # April (employment release). SOFR nevertheless has no fixing that day.
        if name=="US_SOFR" or good_friday.day>7:holidays.add(good_friday)
    holidays.add(date(2018,12,5))
    holidays={d for d in holidays if 2018<=d.year<=2100}
    # Pin the verified trading-year snapshot and the administrator's explicit
    # non-publication exception, rather than extrapolating through known facts.
    holidays={d for d in holidays if d.year!=2026}|{date.fromisoformat(d) for d in _VERIFIED_2026}
    if name=="US_SOFR":holidays.add(date(2026,4,3))
    return frozenset(holidays)


def rate_profile(currency="USD"):
    return currency_conventions.rate_profile(currency)


def rate_calendar(name="US_GOVT_SECURITIES", *, start="2018-01-01", end=None, overrides=None):
    """Versioned currency date calendar with explicit projected provenance.

    ``US_GOVT_SECURITIES`` is a trading/ISDA business-date calendar, not a
    universal FICC securities-settlement calendar. ``US_SOFR`` also excludes
    Good Friday for overnight value/observation intervals. Custom calendar
    objects are accepted with their own declared coverage and provenance.
    """
    if isinstance(name,dict):
        if overrides:raise ValueError("Apply custom calendar overrides in the custom object itself")
        info=dates.calendar_info(name)
        return {**info,"basis":"user-supplied declared calendar; not provider-verified by this adapter"}
    if name in currency_conventions.calendar_names():
        return currency_conventions.calendar_info(name,start=start,end=end,overrides=overrides)
    if name not in {"US_GOVT_SECURITIES","US_SOFR"}:raise ValueError("Use a supported currency rate calendar or an explicit custom calendar; NYSE/US_FEDERAL are not substitutions")
    end=end or "2100-12-31"
    lower,upper=dates._date(start),dates._date(end)
    if lower>upper or lower<date(2018,1,1) or upper>date(2100,12,31):raise ValueError("Rate calendar coverage is 2018-01-01 through 2100-12-31")
    holidays={d for d in _projected_holidays(name) if lower<=d<=upper}
    adjustments={"add_holidays":[],"remove_holidays":[]}
    if overrides is not None:
        if not isinstance(overrides,dict) or set(overrides)-{"add_holidays","remove_holidays","source"} or not overrides.get("source"):
            raise ValueError("Calendar overrides need add_holidays/remove_holidays and an explicit source")
        for field in adjustments:
            values=overrides.get(field,[])
            if not isinstance(values,list) or len(values)>1000:raise ValueError("Calendar overrides must be bounded date lists")
            parsed={dates._date(d) for d in values}
            if any(not lower<=d<=upper for d in parsed):raise ValueError("Calendar override outside coverage")
            adjustments[field]=sorted(d.isoformat() for d in parsed)
            holidays=holidays|parsed if field=="add_holidays" else holidays-parsed
    return {"name":name,"start":lower.isoformat(),"end":upper.isoformat(),"holidays":sorted(d.isoformat() for d in holidays),
            "source":SIFMA_URL,"as_of":"2026-12-06","version":CALENDAR_VERSION,
            "scope":"USD government-securities trading/ISDA dates" if name=="US_GOVT_SECURITIES" else "SOFR overnight value/observation dates; administrator non-publication exceptions distinct from trading dates",
            "verified_years":[2026],"basis":"Verified 2026 snapshot plus versioned rule projection outside 2026; future holidays and emergency closures are not officially guaranteed",
            "rule_reference":QL_REFERENCE,"administrator_reference":NYFED_URL,"good_friday_exception_reference":GOOD_FRIDAY_NOTICE,
            "overrides":adjustments,"override_source":overrides.get("source") if overrides else None,
            "limitations":["Not NYSE, a federal employee calendar, or a universal settlement system calendar.","Unscheduled future closures require a versioned explicit override; projected dates are labelled as such."]}


class _Calendar:
    def __init__(self,value):
        self.info=rate_calendar(value);self.lower=dates._date(self.info["start"]);self.upper=dates._date(self.info["end"])
        self.holidays={dates._date(d) for d in self.info["holidays"]}
    def business(self,day):
        if not self.lower<=day<=self.upper:raise ValueError("Date outside declared rate calendar coverage")
        return day.weekday()<5 and day not in self.holidays
    def advance(self,day,count):
        self.business(day);step=1 if count>=0 else -1
        while count:
            day+=timedelta(days=step)
            if self.business(day):count-=step
        return day
    def preceding(self,day):
        while not self.business(day):day-=timedelta(days=1)
        return day


def dated_schedule(start,end,frequency_months=None,*,valuation_time,valuation_date=None,currency="USD",
                   calendar=None,payment_calendar=None,business_day="modified_following",
                   end_of_month=False,stub="short_front",day_count=None,payment_lag=None,
                   payment_lag_anchor="adjusted_end",adjust_accrual_dates=True,include_paid=False):
    """Anchored short/long front/back stubs and distinct adjusted payment dates."""
    profile=rate_profile(currency)
    frequency_months=profile["frequency_months"] if frequency_months is None else frequency_months
    calendar=profile["calendar"] if calendar is None else calendar
    day_count=profile["day_count"] if day_count is None else day_count
    payment_lag=profile["payment_lag"] if payment_lag is None else payment_lag
    instant,anchor=_valuation(valuation_time,valuation_date)
    if stub not in {"short_front","long_front","short_back","long_back","none"}:raise ValueError("Unknown explicit stub convention")
    if type(adjust_accrual_dates) is not bool or type(include_paid) is not bool:raise ValueError("Schedule flags must be booleans")
    if payment_lag_anchor not in {"adjusted_end","unadjusted_end"}:raise ValueError("payment_lag_anchor must be adjusted_end or unadjusted_end")
    cal=_Calendar(calendar);paycal=_Calendar(payment_calendar if payment_calendar is not None else calendar)
    direction="forward" if stub.endswith("back") else "backward"
    generated=dates.schedule(start,end,frequency_months,calendar=cal.info,business_day=business_day,
                             end_of_month=end_of_month,day_count=day_count,direction=direction,payment_lag=0,settlement=anchor.isoformat())
    unadjusted=generated["unadjusted_dates"]
    intervals=len(unadjusted)-1
    expected=dates.add_months(end,-frequency_months*intervals,end_of_month) if direction=="backward" else dates.add_months(start,frequency_months*intervals,end_of_month)
    has_stub=expected!=(unadjusted[0] if direction=="backward" else unadjusted[-1])
    if stub=="none" and has_stub:raise ValueError("Schedule contains a stub but stub='none'")
    if has_stub and stub.startswith("long_"):
        if len(unadjusted)<3:raise ValueError("A long stub needs an adjacent regular period")
        unadjusted=unadjusted[:1]+unadjusted[2:] if direction=="backward" else unadjusted[:-2]+unadjusted[-1:]
    adjusted=[dates.adjust(d,business_day,cal.info) for d in unadjusted]
    if any(a>=b for a,b in zip(adjusted,adjusted[1:])):raise ValueError("Adjusted accrual boundaries collapse or reverse")
    actual=adjusted if adjust_accrual_dates else unadjusted
    periods=[];excluded=[]
    for i,(a,b) in enumerate(zip(actual,actual[1:])):
        payment_base=dates.adjust(b,business_day,paycal.info) if payment_lag_anchor=="adjusted_end" or not payment_lag else unadjusted[i+1]
        paid=paycal.advance(dates._date(payment_base),dates._integer(payment_lag,"payment_lag",0,100))
        period={"id":f"{a}/{b}","unadjusted_start":unadjusted[i],"unadjusted_end":unadjusted[i+1],
                "accrual_start":a,"accrual_end":b,"payment_date":paid.isoformat(),"accrual":dates.year_fraction(a,b,day_count),
                "start_time":dates.year_fraction(anchor,a,"ACT/365F"),"end_time":dates.year_fraction(anchor,b,"ACT/365F"),
                "payment_time":dates.year_fraction(anchor,paid,"ACT/365F"),
                "stub":has_stub and i==(0 if direction=="backward" else len(actual)-2)}
        (excluded if paid<anchor and not include_paid else periods).append(period)
    return {"periods":periods,"excluded_paid_periods":excluded,"unadjusted_dates":unadjusted,"adjusted_dates":adjusted,
            "valuation_time":instant.isoformat().replace("+00:00","Z"),"valuation_date":anchor.isoformat(),"time_day_count":"ACT/365F date anchor",
            "conventions":{"frequency_months":frequency_months,"day_count":day_count,"business_day":business_day,
                           "payment_lag":payment_lag,"payment_lag_anchor":payment_lag_anchor,"end_of_month":end_of_month,"stub":stub,"adjust_accrual_dates":adjust_accrual_dates,
                           "calendar":cal.info,"payment_calendar":paycal.info,"currency":currency,
                           "profile":profile},"source_code_sha256":_SOURCE_HASH}


def _fixing_index(records):
    if records is None:records=[]
    if not isinstance(records,list) or len(records)>100000:raise ValueError("fixings must be a bounded list of typed source observations")
    result={}
    for row in records:
        if not isinstance(row,dict):raise ValueError("A fixing observation must be an object")
        key=(row.get("index"),row.get("tenor"),row.get("fixing_date"))
        if any(not isinstance(v,str) or not v for v in key):raise ValueError("Fixings require explicit index, tenor and fixing_date")
        dates._date(key[2]);result.setdefault(key,[]).append(row)
    return result


def _fixing(lookup,index,tenor,day,instant,anchor,profile=None):
    key=(index,tenor,day.isoformat());eligible=[];reasons=[]
    for row in lookup.get(key,[]):
        try:
            if row.get("source_verified") is not True or not isinstance(row.get("source_id"),str) or not row.get("source_id") or not isinstance(row.get("source_reference"),str) or not row.get("source_reference"):
                raise ValueError("source identity is not verified")
            available=_utc(row.get("available_at"),"fixing available_at")
            # A Tokyo/Wellington local date can begin on the preceding UTC day.
            # This is a conservative impossibility guard, not an invented
            # publication time or a proof of original publication vintage.
            offset=max(0,profile["maximum_utc_offset_hours"]) if profile else 0
            earliest=datetime.combine(day,datetime.min.time(),timezone.utc)-timedelta(hours=offset)
            if available<earliest:raise ValueError("fixing availability precedes its fixing date's market-timezone boundary")
            rate=_number(row.get("value"),"fixing value")
            if available<=instant:eligible.append((available,rate,row))
            else:reasons.append("received after valuation")
        except ValueError as exc:reasons.append(str(exc))
    required=day<anchor
    if not eligible:
        if required:raise ValueError("Missing verified fixing available at valuation: "+"/".join(key)+(" ("+"; ".join(sorted(set(reasons)))+")" if reasons else ""))
        return {"fixing_required":False},{"index":index,"tenor":tenor,"fixing_date":day.isoformat(),"status":"projected","required":False}
    latest=max(item[0] for item in eligible);versions=[item for item in eligible if item[0]==latest]
    if len({item[1] for item in versions})!=1:raise ValueError("Ambiguous fixing revisions at the same available_at timestamp: "+"/".join(key))
    available,rate,row=sorted(versions,key=lambda item:(item[2]["source_id"],item[2]["source_reference"]))[0]
    native={"fixing_required":required,"fixing":rate,"fixing_available_time":(available-instant).total_seconds()/YEAR_SECONDS}
    manifest={"index":index,"tenor":tenor,"fixing_date":day.isoformat(),"status":"observed","required":required,
              "value":rate,"available_at":available.isoformat().replace("+00:00","Z"),"source_id":row["source_id"],"source_reference":row["source_reference"],"source_verified":True,
              "availability_date_guard":{"market_timezone":profile["market_timezone"] if profile else "UTC",
                  "utc_day_guard_offset_hours":max(0,profile["maximum_utc_offset_hours"]) if profile else 0,
                  "basis":"Conservative market-date UTC boundary; does not assert an intraday publication schedule or original vintage."}}
    return native,manifest


def _base_coupon(period):return {key:period[key] for key in ("start_time","end_time","payment_time","accrual")}


def overnight_leg(start,end,frequency_months=None,*,valuation_time,valuation_date=None,currency="USD",index=None,
                  direction="receive",spread=0,gearing=1,fixings=None,lookback_days=0,observation_shift=False,
                  observation_shift_weighting=None,lockout_days=0,observation_calendar=None,overnight_day_count=None,compress_future=True,**schedule_options):
    """Build native overnight coupons, plus dated convention/fixing evidence.

    Nonbusiness accrual boundaries are clipped inside full reference value intervals
    for unshifted weighting. Observation-shift coupons require business-date
    boundaries; ambiguous shifted partial intervals fail closed.
    """
    profile=rate_profile(currency)
    index=profile["index"] if index is None else index
    currency_conventions.check_index_currency(index,currency)
    observation_calendar=profile["observation_calendar"] if observation_calendar is None else observation_calendar
    overnight_day_count=profile["overnight_day_count"] if overnight_day_count is None else overnight_day_count
    if overnight_day_count not in {"ACT/360","ACT/365F"}:raise ValueError("overnight_day_count must be ACT/360 or ACT/365F")
    defined_basis=currency_conventions.reference_day_count(index)
    if defined_basis is not None and overnight_day_count!=defined_basis:
        raise ValueError("overnight_day_count conflicts with the recognized reference-index definition")
    instant,anchor=_valuation(valuation_time,valuation_date)
    for value,label in ((lookback_days,"lookback_days"),(lockout_days,"lockout_days")):dates._integer(value,label,0,30)
    if direction not in {"pay","receive"} or type(observation_shift) is not bool or type(compress_future) is not bool:raise ValueError("Invalid leg direction or boolean convention")
    if not isinstance(index,str) or not index:raise ValueError("An explicit projection/fixing index is required")
    if observation_shift_weighting is None:
        if observation_shift:raise ValueError("Observation shift requires explicit observation_shift_weighting: observation_period or interest_period")
        observation_shift_weighting="observation_period"
    if observation_shift_weighting not in {"observation_period","interest_period"}:raise ValueError("Unknown observation shift weighting variant")
    spread=_number(spread,"spread");gearing=_number(gearing,"gearing")
    schedule=dated_schedule(start,end,frequency_months,valuation_time=valuation_time,valuation_date=anchor.isoformat(),currency=currency,**schedule_options)
    observation=_Calendar(observation_calendar);lookup=_fixing_index(fixings);coupons=[];manifests={};dated_rows=[]
    for period in schedule["periods"]:
        a,b=dates._date(period["accrual_start"]),dates._date(period["accrual_end"])
        if observation_shift and (not observation.business(a) or not observation.business(b)):
            raise ValueError("Observation shift with a partial non-observation-business-day accrual boundary is unsupported; supply explicit contractual observations")
        coupon=_base_coupon(period);coupon["observation_shift_weighting"]=observation_shift_weighting
        if compress_future and a>anchor and not lookback_days and not observation_shift and not lockout_days and observation.business(a) and observation.business(b):
            coupon["forecast_mode"]="telescopic_future";coupons.append(coupon)
            dated_rows.append({"period_id":period["id"],"forecast_mode":"telescopic_future","proof":"Strictly future, plain full-business-boundary observation partition; each projected factor telescopes, no realized fixing or shifted/locked interval omitted."})
            continue
        rows=[];cursor=observation.preceding(a)
        while cursor<b:
            following=observation.advance(cursor,1);value_start=max(a,cursor);value_end=min(b,following)
            if value_start<value_end:
                obs_start=observation.advance(cursor,-lookback_days);obs_end=observation.advance(obs_start,1)
                weight=dates.year_fraction(obs_start,obs_end,overnight_day_count) if observation_shift else dates.year_fraction(value_start,value_end,overnight_day_count)
                rows.append({"value_start":value_start,"value_end":value_end,"observation_start":obs_start,"observation_end":obs_end,
                             "rate_accrual":dates.year_fraction(obs_start,obs_end,overnight_day_count),"applied_accrual":weight})
            cursor=following
        if lockout_days:
            if lockout_days>=len(rows):raise ValueError("Lockout must leave at least one preceding observation interval")
            frozen=rows[-lockout_days-1]
            for row in rows[-lockout_days:]:
                for key in ("observation_start","observation_end","rate_accrual"):row[key]=frozen[key]
        observations=[];evidence=[]
        for row in rows:
            known,manifest=_fixing(lookup,index,"ON",row["observation_start"],instant,anchor,profile)
            identifier=index+"/"+row["observation_start"].isoformat()+"/ON"
            native={"value_start_time":dates.year_fraction(anchor,row["value_start"],"ACT/365F"),"value_end_time":dates.year_fraction(anchor,row["value_end"],"ACT/365F"),
                    "observation_start_time":dates.year_fraction(anchor,row["observation_start"],"ACT/365F"),"observation_end_time":dates.year_fraction(anchor,row["observation_end"],"ACT/365F"),
                    "rate_accrual":row["rate_accrual"],"applied_accrual":row["applied_accrual"],"id":identifier,**known}
            observations.append(native);manifests[identifier]=manifest
            evidence.append({**{key:value.isoformat() if isinstance(value,date) else value for key,value in row.items()},"fixing_id":identifier,"fixing_status":manifest["status"]})
        coupon["observations"]=observations;coupons.append(coupon);dated_rows.append({"period_id":period["id"],"observations":evidence})
    return {"leg":{"kind":"overnight","direction":direction,"index":index,"spread":spread,"gearing":gearing,"coupons":coupons},
            "schedule":schedule,"dated_observations":dated_rows,"fixing_manifest":list(manifests.values()),
            "conventions":{"lookback_days":lookback_days,"observation_shift":observation_shift,"observation_shift_weighting":observation_shift_weighting,
                           "lockout_days":lockout_days,"observation_calendar":observation.info,"spread_treatment":"outside compound, using actual coupon accrual",
                           "currency":currency,"profile":profile,"overnight_day_count":overnight_day_count,"reference":profile["reference"]}}


def fixed_leg(start,end,frequency_months=None,*,valuation_time,valuation_date=None,currency="USD",rate,direction="pay",**schedule_options):
    if direction not in {"pay","receive"}:raise ValueError("Invalid fixed-leg direction")
    profile=rate_profile(currency)
    frequency_months=profile["fixed_frequency_months"] if frequency_months is None else frequency_months
    schedule=dated_schedule(start,end,frequency_months,valuation_time=valuation_time,valuation_date=valuation_date,currency=currency,**schedule_options)
    return {"leg":{"kind":"fixed","direction":direction,"rate":_number(rate,"fixed rate"),"coupons":[_base_coupon(p) for p in schedule["periods"]]},"schedule":schedule}


def term_leg(start,end,frequency_months=None,*,valuation_time,valuation_date=None,currency="USD",index,tenor_months,
             direction="receive",spread=0,gearing=1,fixings=None,fixing_lag=2,
             fixing_calendar=None,rate_day_count=None,tenor_business_day="modified_following",
             stub_rate_treatment="reject",**schedule_options):
    """Explicit-tenor term coupons; no LIBOR/Term-SOFR fixing substitution.

    A stub must be rejected or explicitly use the full published tenor. This
    module does not silently synthesize an interpolated historical stub fixing.
    """
    profile=rate_profile(currency)
    currency_conventions.check_index_currency(index,currency)
    frequency_months=profile["term_frequency_months"] if frequency_months is None else frequency_months
    fixing_calendar=profile["calendar"] if fixing_calendar is None else fixing_calendar
    rate_day_count=profile["rate_day_count"] if rate_day_count is None else rate_day_count
    if rate_day_count not in {"ACT/360","ACT/365F"}:raise ValueError("rate_day_count must be ACT/360 or ACT/365F")
    if not isinstance(index,str) or not index or direction not in {"pay","receive"}:raise ValueError("Term leg requires explicit index and direction")
    dates._integer(tenor_months,"tenor_months",1,120);dates._integer(fixing_lag,"fixing_lag",0,30)
    if stub_rate_treatment not in {"reject","full_tenor"}:raise ValueError("stub_rate_treatment must be reject or explicit full_tenor")
    instant,anchor=_valuation(valuation_time,valuation_date);calendar=_Calendar(fixing_calendar);lookup=_fixing_index(fixings)
    schedule=dated_schedule(start,end,frequency_months,valuation_time=valuation_time,valuation_date=anchor.isoformat(),currency=currency,**schedule_options)
    coupons=[];manifest=[];dated=[]
    for period in schedule["periods"]:
        if period["stub"] and stub_rate_treatment=="reject":raise ValueError("Term stub requires an explicit contractual full_tenor treatment or external stub-rate schedule")
        a=dates._date(period["accrual_start"])
        if not calendar.business(a):raise ValueError("Term rate start must be a business date in its explicit fixing calendar")
        use_eom=schedule["conventions"]["end_of_month"] and calendar.advance(a,1).month!=a.month
        # An adjusted Feb-27 can be the last BUSINESS day of February even
        # though Feb-28 is the calendar month end. Index EOM rolling must not
        # silently turn that full month into a Feb-27 -> Mar-27 rate period.
        rate_anchor=date(a.year,a.month,monthrange(a.year,a.month)[1]) if use_eom else a
        rate_end=dates.adjust(dates.add_months(rate_anchor,tenor_months,use_eom),tenor_business_day,calendar.info)
        fixing_day=calendar.advance(a,-fixing_lag);tenor=str(tenor_months)+"M"
        known,evidence=_fixing(lookup,index,tenor,fixing_day,instant,anchor,profile)
        coupon={**_base_coupon(period),"rate_start_time":dates.year_fraction(anchor,a,"ACT/365F"),"rate_end_time":dates.year_fraction(anchor,rate_end,"ACT/365F"),
                "rate_accrual":dates.year_fraction(a,rate_end,rate_day_count),"fixing_time":dates.year_fraction(anchor,fixing_day,"ACT/365F"),**known}
        coupons.append(coupon);manifest.append(evidence);dated.append({"period_id":period["id"],"rate_start":a.isoformat(),"rate_end":rate_end,"fixing_date":fixing_day.isoformat(),"tenor":tenor,"business_end_of_month_applied":use_eom})
    return {"leg":{"kind":"term","direction":direction,"index":index,"spread":_number(spread,"spread"),"gearing":_number(gearing,"gearing"),"coupons":coupons},
            "schedule":schedule,"dated_rate_periods":dated,"fixing_manifest":manifest,
            "conventions":{"index":index,"tenor_months":tenor_months,"fixing_lag":fixing_lag,"fixing_calendar":calendar.info,
                           "stub_rate_treatment":stub_rate_treatment,"rate_day_count":rate_day_count,"currency":currency,"profile":profile,
                           "projection":"explicit full index tenor, independent of payment lag"}}
