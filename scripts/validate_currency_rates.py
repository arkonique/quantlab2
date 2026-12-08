"""Independent major-currency calendar, coupon and multi-curve references.

No provider requests or credentials are used. All quotes, trades and fixing
receipts below are explicitly synthetic numerical fixtures. The date reference
uses QuantLib 1.44 and separately identified administrator calendar exceptions.
Projected-rule parity does not guarantee future holidays or legal conventions.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
from types import SimpleNamespace
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if (ROOT / ".validation-deps").is_dir():
    sys.path.insert(0, str(ROOT / ".validation-deps"))

from scripts.validate_convex_surfaces import Evidence
from scripts.validate_multicurve import evaluation_date, instrument_from_ql, year_time

REFERENCE_HELPER_HASHES = {
    name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
    for name in ("scripts/validate_multicurve.py", "scripts/validate_convex_surfaces.py")
}
REFERENCE_SCRIPT_HASH = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

EXPECTED = {
    "USD": ("USD-SOFR", "ACT/360", "US_SOFR"),
    "EUR": ("EUR-ESTR", "ACT/360", "EUR_TARGET"),
    "GBP": ("GBP-SONIA", "ACT/365F", "GBP_LONDON"),
    "JPY": ("JPY-TONA", "ACT/365F", "JPY_TOKYO"),
    "CHF": ("CHF-SARON", "ACT/360", "CHF_ZURICH"),
    "CAD": ("CAD-CORRA", "ACT/365F", "CAD_TORONTO"),
    "AUD": ("AUD-AONIA", "ACT/365F", "AUD_SYDNEY"),
    "NZD": ("NZD-NZIONA", "ACT/365F", "NZD_NZFMA"),
}
PRIMARY_SOURCES = [
    "https://www.bankofcanada.ca/rates/interest-rates/corra/methodology-calculating-corra/",
    "https://www.bankofcanada.ca/wp-content/uploads/2021/12/CORRA-in-arrears-methodology.pdf",
    "https://www.bankofengland.co.uk/markets/sonia-benchmark/sonia-key-features-and-policies",
    "https://www.tfx.co.jp/en/rules/pdf/w-06.pdf",
    "https://www.nsw.gov.au/about-nsw/public-holidays",
    "https://www.rba.gov.au/schedules-events/bank-holidays-2026.html",
    "https://www.asxonline.com/content/asxonline/public/notices/2026/march/0317.26.03.html",
    "https://www.newyorkfed.org/markets/opolicy/operating_policy_260312a",
]


def qdate(value):
    import QuantLib as ql
    if isinstance(value, str):
        value = date.fromisoformat(value)
    return ql.Date(value.day, value.month, value.year)


def reference_spec(currency):
    """Independent library conventions, without reading production profiles."""
    import QuantLib as ql
    constructors = {
        "USD": (ql.USDCurrency, ql.Sofr),
        "EUR": (ql.EURCurrency, ql.Estr),
        "GBP": (ql.GBPCurrency, ql.Sonia),
        "JPY": (ql.JPYCurrency, ql.Tonar),
        "CHF": (ql.CHFCurrency, ql.Saron),
        "CAD": (ql.CADCurrency, ql.Corra),
        "AUD": (ql.AUDCurrency, ql.Aonia),
    }
    index_name, day_count, calendar_name = EXPECTED[currency]
    counter = ql.Actual360() if day_count == "ACT/360" else ql.Actual365Fixed()
    overrides = []
    if currency == "NZD":
        # QuantLib 1.44 has regional calendars, but no NZFMA enum. NZBD in
        # 2026 removes BOTH regional anniversaries. Before 2026 the declared
        # legacy reference is the joint Auckland/Wellington holiday calendar.
        wellington = ql.NewZealand(ql.NewZealand.Wellington)
        auckland = ql.NewZealand(ql.NewZealand.Auckland)
        current = ql.JointCalendar(wellington, auckland, ql.JoinBusinessDays)
        legacy = ql.JointCalendar(wellington, auckland, ql.JoinHolidays)
        expected_business = lambda day: (current if day.year() >= 2026 else legacy).isBusinessDay(day)
        calendar = current
        qcurrency = ql.NZDCurrency()
        overrides.append("NZFMA: both regional anniversaries closed before 2026; neither from 2026")
        end = date(2052, 12, 31)
    else:
        currency_ctor, index_ctor = constructors[currency]
        qcurrency = currency_ctor()
        baseline = index_ctor().fixingCalendar()
        if currency == "AUD":
            exceptions = {qdate("2026-04-27").serialNumber(), qdate("2027-04-26").serialNumber()}
            expected_business = lambda day: day.serialNumber() not in exceptions and baseline.isBusinessDay(day)
            # Use a separate bespoke calendar so the official overlay cannot
            # mutate QuantLib's globally shared Australia settlement instance.
            calendar = ql.BespokeCalendar("QL Australia + official NSW 2026/2027 overlays")
            calendar.addWeekend(ql.Saturday)
            calendar.addWeekend(ql.Sunday)
            for serial in range(qdate("2018-01-01").serialNumber(), qdate("2100-12-31").serialNumber() + 1):
                day = ql.Date(serial)
                if day.weekday() not in (ql.Saturday, ql.Sunday) and not expected_business(day):
                    calendar.addHoliday(day)
            overrides.extend(["2026-04-27 NSW additional ANZAC holiday", "2027-04-26 NSW additional ANZAC holiday"])
        else:
            calendar = baseline
            expected_business = baseline.isBusinessDay
        end = date(2099, 12, 31) if currency == "JPY" else date(2100, 12, 31)
    payment_calendar = ql.UnitedStates(ql.UnitedStates.GovernmentBond) if currency == "USD" else calendar
    return SimpleNamespace(currency=currency, index=index_name, day_count=day_count, calendar_name=calendar_name,
                           qcurrency=qcurrency, counter=counter, calendar=calendar, payment_calendar=payment_calendar,
                           expected_business=expected_business, lower=date(2018, 1, 1), upper=end, overrides=overrides)


def calendar_checks(evidence, specs):
    from quantlab import rate_instruments as dated
    results = []
    for spec in specs:
        info = dated.rate_calendar(spec.calendar_name)
        evidence.check("calendar_coverage", spec.currency,
                       [date.fromisoformat(info["start"]).toordinal(), date.fromisoformat(info["end"]).toordinal()],
                       [spec.lower.toordinal(), spec.upper.toordinal()], 0, 0)
        calendar = dated._Calendar(spec.calendar_name)
        checked = 0
        cursor = spec.lower
        while cursor <= spec.upper:
            year, month = cursor.year, cursor.month
            days, actual, expected = [], [], []
            while cursor <= spec.upper and (cursor.year, cursor.month) == (year, month):
                days.append(cursor.isoformat())
                actual.append(calendar.business(cursor))
                expected.append(spec.expected_business(qdate(cursor)))
                cursor += timedelta(days=1)
            checked += len(days)
            evidence.check("calendar_all_dates_quantlib_and_official_overlays", f"{spec.currency}/{year}-{month:02d}", actual, expected, 0, 0)
        profile = dated.rate_profile(spec.currency)
        evidence.check("currency_profile_identity", spec.currency,
                       [profile.get("currency") == spec.currency, profile.get("index") == spec.index,
                        profile.get("day_count") == spec.day_count], [True, True, True], 0, 0)
        results.append({"currency": spec.currency, "calendar": spec.calendar_name,
                        "quantlib_calendar": spec.calendar.name(), "from": spec.lower.isoformat(), "through": spec.upper.isoformat(),
                        "individual_dates_compared": checked, "official_overlays": spec.overrides})
    cad = dated._Calendar("CAD_TORONTO")
    evidence.check("canadian_calendar_distinctions", "Toronto bank dates differ from TSX/federal employee holidays",
                   [cad.business(date(2026, 4, 6)), cad.business(date(2026, 9, 30)), cad.business(date(2026, 11, 11))],
                   [True, False, False], 0, 0)
    nzd = dated._Calendar("NZD_NZFMA")
    evidence.check("nzfma_2026_regime", "regional anniversaries become business dates",
                   [nzd.business(date(2026, 1, 19)), nzd.business(date(2026, 1, 26))], [True, True], 0, 0)
    return results


def schedule_checks(evidence, spec, binary):
    import QuantLib as ql
    from quantlab import native, rate_instruments as dated
    valuation = qdate("2026-01-20")
    start, end = qdate("2026-01-31"), qdate("2028-01-31")
    profile_args = {"currency": spec.currency, "valuation_time": "2026-01-20T17:00:00Z",
                    "payment_lag": 2, "end_of_month": True, "stub": "short_front"}
    actual = dated.fixed_leg(start.ISO(), end.ISO(), 6, rate=.034, **profile_args)
    qschedule = ql.Schedule(start, end, ql.Period(6, ql.Months), spec.payment_calendar,
                            ql.ModifiedFollowing, ql.ModifiedFollowing, ql.DateGeneration.Backward, True)
    periods = actual["schedule"]["periods"]
    evidence.check("dated_fixed_schedule", spec.currency,
                   [[date.fromisoformat(p[k]).toordinal() for k in ("accrual_start", "accrual_end", "payment_date")] for p in periods],
                   [[date.fromisoformat(a.ISO()).toordinal(), date.fromisoformat(b.ISO()).toordinal(),
                     date.fromisoformat(spec.payment_calendar.advance(b, 2, ql.Days).ISO()).toordinal()]
                    for a, b in zip(list(qschedule), list(qschedule)[1:])], 0, 0)
    evidence.check("currency_coupon_day_counts", spec.currency,
                   [p["accrual"] for p in periods],
                   [spec.counter.yearFraction(a, b) for a, b in zip(list(qschedule), list(qschedule)[1:])], 1e-13, 1e-13)

    # Explicit synthetic 3M tenor checks exercise the separate rate accrual.
    a, b = qdate("2026-01-30"), qdate("2026-07-30")
    term = dated.term_leg(a.ISO(), b.ISO(), 3, currency=spec.currency,
                          valuation_time="2026-01-20T17:00:00Z", index=spec.currency + "-TERM3M",
                          tenor_months=3, fixing_lag=2, payment_lag=2)
    fixed = dated.fixed_leg(a.ISO(), b.ISO(), 3, currency=spec.currency,
                            valuation_time="2026-01-20T17:00:00Z", rate=.031, payment_lag=2)
    curve = ql.FlatForward(valuation, .035, ql.Actual365Fixed())
    handle = ql.YieldTermStructureHandle(curve)
    index = ql.IborIndex("CURRENCYREF-TERM-" + uuid.uuid4().hex, ql.Period(3, ql.Months), 2,
                         spec.qcurrency, spec.payment_calendar, ql.ModifiedFollowing, False, spec.counter, handle)
    qschedule = ql.Schedule(a, b, ql.Period(3, ql.Months), spec.payment_calendar, ql.ModifiedFollowing,
                            ql.ModifiedFollowing, ql.DateGeneration.Backward, False)
    for p, qstart in zip(term["leg"]["coupons"], list(qschedule)[:-1]):
        qfix = index.fixingDate(qstart)
        qend = index.maturityDate(qstart)
        evidence.check("term_rate_period_day_count", f"{spec.currency}/{qstart.ISO()}",
                       [p["rate_accrual"], p["fixing_time"], p["rate_end_time"]],
                       [spec.counter.yearFraction(qstart, qend), year_time(valuation, qfix), year_time(valuation, qend)], 1e-13, 1e-13)
    # QL floating coupons with delayed payment are compared by independently
    # discounting their index forecasts at the adapter's explicitly checked date.
    expected = 0.
    for i, (qa, qb) in enumerate(zip(list(qschedule), list(qschedule)[1:])):
        payment = spec.payment_calendar.advance(qb, 2, ql.Days)
        alpha = spec.counter.yearFraction(qa, qb)
        rate = index.fixing(index.fixingDate(qa))
        expected += 1e6 * (rate - .031) * alpha * curve.discount(payment)
    native_curve = {"times": [1., 5.], "discount_factors": [math.exp(-.035), math.exp(-.175)]}
    result = native.run("multicurve_swap", {"notional": 1e6, "legs": [fixed["leg"], term["leg"]],
                         "discount_curve": native_curve, "projection_curves": {spec.currency + "-TERM3M": "discount"}}, engine_path=binary)
    evidence.check("currency_term_swap_pv", spec.currency, result["pv"], expected, 3e-7, 2e-10)


def overnight_case(evidence, spec, start, end, *, realized, negative, lookback, shift, lockout, binary):
    import QuantLib as ql
    from quantlab import native, rate_instruments as dated
    start, end = qdate(start), qdate(end)
    valuation = spec.calendar.advance(end, 1, ql.Days) if realized else qdate("2026-03-25")
    instant = valuation.ISO() + "T17:00:00Z"
    payment = spec.payment_calendar.advance(end, 2, ql.Days)
    rate = -.006 if negative else .035
    qcurve = ql.FlatForward(valuation, rate, ql.Actual365Fixed())
    index = ql.OvernightIndex("CURRENCYREF-ON-" + uuid.uuid4().hex, 0, spec.qcurrency,
                              spec.calendar, spec.counter, ql.YieldTermStructureHandle(qcurve))
    coupon = ql.OvernightIndexedCoupon(payment, 1e6, start, end, index, 1.1, .001, ql.Date(), ql.Date(),
                                      spec.counter, False, ql.RateAveraging.Compound, lookback, lockout, shift)
    fixings = []
    if realized:
        for fixing_day in dict.fromkeys(coupon.fixingDates()):
            value = rate + .00001 * (fixing_day.serialNumber() % 17)
            index.addFixing(fixing_day, value)
            fixings.append({"index": spec.index, "tenor": "ON", "fixing_date": fixing_day.ISO(), "value": value,
                            "currency": spec.currency, "available_at": instant, "source_id": "synthetic-currency-reference",
                            "source_reference": "https://example.org/synthetic-currency-reference", "source_verified": True})
    label = f"{spec.currency}/{start.ISO()}/{end.ISO()}/realized={realized}/negative={negative}/lookback={lookback}/shift={shift}/lockout={lockout}"
    with evaluation_date(valuation):
        kwargs = {"currency": spec.currency, "valuation_time": instant, "spread": .001, "gearing": 1.1,
                  "fixings": fixings, "lookback_days": lookback, "observation_shift": shift,
                  "observation_shift_weighting": "interest_period" if shift else "observation_period",
                  "lockout_days": lockout, "compress_future": False, "adjust_accrual_dates": False,
                  "payment_lag": 2, "payment_lag_anchor": "unadjusted_end"}
        actual = dated.overnight_leg(start.ISO(), end.ISO(), 12, **kwargs)
        cp = actual["leg"]["coupons"][0]
        params = {"coupon": cp, "notional": 1e6, "gearing": 1.1, "spread": .001}
        if not realized:
            params["projection_curve"] = {"times": [1., 5.], "discount_factors": [math.exp(-rate), math.exp(-5 * rate)]}
        result = native.run("overnight_coupon", params, engine_path=binary)
        ql_amount = coupon.amount()
        evidence.check("overnight_currency_quantlib_amount", label, result["amount"], ql_amount, 3e-7, 2e-10)
        factor = math.prod(1 + r * dt for r, dt in zip(coupon.indexFixings(), coupon.dt()))
        scaling = coupon.accrualPeriod() / sum(coupon.dt()) if shift else 1.
        expected = 1e6 * (1.1 * (factor - 1.) * scaling + .001 * coupon.accrualPeriod())
        evidence.check("overnight_currency_independent_product", label, result["amount"], expected, 3e-7, 2e-10)
        evidence.check("overnight_currency_accrual_weights", label,
                       [o["applied_accrual"] for o in cp["observations"]], list(coupon.dt()), 1e-13, 1e-13)
        evidence.check("overnight_currency_index_forwards", label,
                       [o["rate"] for o in result["observations"]], list(coupon.indexFixings()), 1e-11, 2e-10)
        evidence.check("overnight_currency_payment_dates", label, cp["payment_time"], year_time(valuation, payment), 1e-13, 1e-13)
        if realized and not (lookback or shift or lockout or negative):
            for name, altered in (("missing", fixings[1:]),
                                   ("late", [dict(fixings[0], available_at=(date.fromisoformat(valuation.ISO()) + timedelta(days=1)).isoformat() + "T17:00:00Z")] + fixings[1:]),
                                   ("wrong index", [dict(fixings[0], index="CAD-CORRA" if spec.currency != "CAD" else "USD-SOFR")] + fixings[1:])):
                try:
                    dated.overnight_leg(start.ISO(), end.ISO(), 12, **dict(kwargs, fixings=altered))
                    rejected = False
                except ValueError:
                    rejected = True
                evidence.check("currency_required_fixing_guards", label + "/" + name, rejected, True, 0, 0)
        if not realized and not (lookback or shift or lockout):
            compressed = dated.overnight_leg(start.ISO(), end.ISO(), 12, **dict(kwargs, compress_future=True))
            if compressed["leg"]["coupons"][0].get("forecast_mode") == "telescopic_future":
                fast = native.run("overnight_coupon", dict(params, coupon=compressed["leg"]["coupons"][0]), engine_path=binary)
                evidence.check("currency_future_telescopic_identity", label, fast["amount"], result["amount"], 3e-7, 2e-10)


def overnight_checks(evidence, spec, binary):
    # Business boundaries are found independently by QuantLib before applying
    # shifted conventions, which deliberately exclude partial holiday intervals.
    import QuantLib as ql
    cases = [("2026-03-30", "2026-04-10"), ("2026-12-21", "2027-01-11"), ("2026-04-24", "2026-05-08")]
    for a, b in cases:
        start = spec.calendar.adjust(qdate(a), ql.Following).ISO()
        end = spec.calendar.adjust(qdate(b), ql.Following).ISO()
        for realized in (False, True):
            for negative in (False, True):
                for lookback, shift, lockout in ((0, False, 0), (2, False, 0), (2, True, 0), (0, False, 2)):
                    overnight_case(evidence, spec, start, end, realized=realized, negative=negative,
                                    lookback=lookback, shift=shift, lockout=lockout, binary=binary)
    from quantlab import rate_instruments as dated
    try:
        dated.overnight_leg("2026-04-01", "2026-04-10", currency=spec.currency,
                            index="CAD-CORRA" if spec.currency != "CAD" else "USD-SOFR",
                            valuation_time="2026-03-25T17:00:00Z")
        rejected = False
    except ValueError:
        rejected = True
    evidence.check("currency_leg_identity_guards", spec.currency + "/mixed index", rejected, True, 0, 0)


def bootstrap_fixture(spec):
    """Independent QL OIS, external-discount 3M and 3M/6M basis helpers."""
    import QuantLib as ql
    valuation = qdate("2026-03-25")
    dc, ac, cal = ql.Actual365Fixed(), spec.counter, spec.calendar
    tenors = [ql.Period(6, ql.Months), ql.Period(1, ql.Years), ql.Period(2, ql.Years), ql.Period(3, ql.Years)]
    on = ql.OvernightIndex("CURRENCYREF-BOOT-ON-" + uuid.uuid4().hex, 0, spec.qcurrency, cal, ac)
    qois = [ql.SimpleQuote(v) for v in (.025, .028, .031, .033)]
    ois = [ql.OISRateHelper(0, t, ql.QuoteHandle(q), on, paymentCalendar=cal,
                             convention=ql.ModifiedFollowing, paymentLag=2, fixedDayCount=ac) for t, q in zip(tenors, qois)]
    discount = ql.PiecewiseLogLinearDiscount(valuation, ois, dc)
    dh = ql.YieldTermStructureHandle(discount)
    three = ql.IborIndex("CURRENCYREF-BOOT-3M-" + uuid.uuid4().hex, ql.Period(3, ql.Months), 0,
                         spec.qcurrency, cal, ql.ModifiedFollowing, False, ac)
    qthree = [ql.SimpleQuote(v) for v in (.034, .037, .04, .042)]
    helpers3 = [ql.SwapRateHelper(ql.QuoteHandle(q), t, cal, ql.Annual, ql.ModifiedFollowing, ac, three,
                                 ql.QuoteHandle(), ql.Period(0, ql.Days), dh, 0, ql.Pillar.LastRelevantDate,
                                 ql.Date(), False, True) for t, q in zip(tenors, qthree)]
    projection3 = ql.PiecewiseLogLinearDiscount(valuation, helpers3, dc)
    index3 = three.clone(ql.YieldTermStructureHandle(projection3))
    six = ql.IborIndex("CURRENCYREF-BOOT-6M-" + uuid.uuid4().hex, ql.Period(6, ql.Months), 0,
                       spec.qcurrency, cal, ql.ModifiedFollowing, False, ac)
    qbasis = [ql.SimpleQuote(v) for v in (.0008, .001, .0013, .0015)]
    helpers6 = [ql.IborIborBasisSwapRateHelper(ql.QuoteHandle(q), t, 0, cal, ql.ModifiedFollowing, False,
                                             index3, six, dh, False, True) for t, q in zip(tenors, qbasis)]
    projection6 = ql.PiecewiseLogLinearDiscount(valuation, helpers6, dc)
    for curve, helpers in ((discount, ois), (projection3, helpers3), (projection6, helpers6)):
        curve.discount(helpers[-1].pillarDate())
    indices = (spec.currency + "-TERM3M", spec.currency + "-TERM6M")
    discount_quotes, term_quotes, basis_quotes, handles = [], [], [], []
    for label, helpers, quotes, kinds, names, target in (
        ("OIS", ois, qois, ("fixed", "overnight"), (None, spec.index), discount_quotes),
        ("TERM3M", helpers3, qthree, ("fixed", "term"), (None, indices[0]), term_quotes),
        ("BASIS6M", helpers6, qbasis, ("term", "term"), indices, basis_quotes)):
        for i, (helper, quote) in enumerate(zip(helpers, quotes)):
            identifier = f"{spec.currency}/{label}/{i}"
            target.append({"kind": "swap", "id": identifier, "pillar_time": year_time(valuation, helper.pillarDate()),
                           "quote": quote.value(), "quote_leg": 0, "instrument": instrument_from_ql(helper.swap(), valuation, kinds, names),
                           "available_time": 0.})
            handles.append((identifier, quote))
    calibration = {"discount_quotes": discount_quotes, "discount_projection_indices": [spec.index],
                   "projection_groups": [{"index": indices[0], "quotes": term_quotes}, {"index": indices[1], "quotes": basis_quotes}],
                   "repricing_tolerance": 1e-9, "max_iterations": 200, "extrapolate": False}
    prototype = helpers3[-1].swap()
    term = ql.VanillaSwap(ql.VanillaSwap.Payer, 1e6, prototype.fixedSchedule(), .039, ac,
                          prototype.floatingSchedule(), index3, 0., ac, ql.ModifiedFollowing, True)
    term.setPricingEngine(ql.DiscountingSwapEngine(dh))
    term_native = instrument_from_ql(term, valuation, ("fixed", "term"), (None, indices[0]))
    basis = helpers6[-1].swap()
    basis_native = instrument_from_ql(basis, valuation, ("term", "term"), indices)
    basis_native["notional"] = 1e6
    basis_native["legs"][0]["spread"] = .0004
    curves = (discount, projection3, projection6)
    def refresh():
        for curve in curves:
            curve.discount(curve.maxDate())
    def term_value():
        refresh()
        term.recalculate()
        return term.NPV()
    def basis_value():
        refresh()
        basis.recalculate()
        scale = 1e6 / ql.as_coupon(basis.leg(0)[0]).nominal()
        annuity = math.fsum(ql.as_coupon(cf).accrualPeriod() * discount.discount(cf.date()) for cf in basis.leg(0))
        return basis.NPV() * scale - 1e6 * .0004 * annuity
    return {"valuation": valuation, "calibration": calibration, "curves": dict(zip(("discount",) + indices, curves)),
            "handles": handles, "instruments": (("term", term_native, term_value), ("basis", basis_native, basis_value))}


def bootstrap_checks(evidence, spec, binary):
    import QuantLib as ql
    from quantlab import native
    with evaluation_date(qdate("2026-03-25")):
        fixture = bootstrap_fixture(spec)
        calibration = fixture["calibration"]
        fitted = native.run("multicurve_bootstrap", calibration, engine_path=binary)
        evidence.check("currency_multicurve_bootstrap_acceptance", spec.currency,
                       [fitted["accepted"], fitted["converged"], fitted["max_quote_residual"] <= 1e-9], [True, True, True], 0, 0)
        for label, curve in fixture["curves"].items():
            actual = fitted["discount_curve"] if label == "discount" else fitted["projection_curves"][label]
            expected = [curve.discount(fixture["valuation"] + round(365 * t)) for t in actual["times"]]
            evidence.check("currency_quantlib_discount_and_projection_nodes", spec.currency + "/" + label,
                           actual["discount_factors"], expected, 2e-9, 2e-9)
        for kind, instrument, reference_value in fixture["instruments"]:
            params = dict(instrument, discount_curve=fitted["discount_curve"], projection_curves=fitted["projection_curves"])
            priced = native.run("multicurve_swap", params, engine_path=binary)
            evidence.check("currency_quantlib_term_basis_pv", spec.currency + "/" + kind,
                           priced["pv"], reference_value(), 7e-5, 2e-9)
            risk = native.run("multicurve_quote_risk", {"calibration": calibration, "instrument": instrument, "bump": 1e-4}, engine_path=binary)
            evidence.check("currency_full_quote_refit_acceptance", spec.currency + "/" + kind,
                           [risk["accepted"], risk["converged"], len(risk["buckets"]) == 12], [True, True, True], 0, 0)
            for row, (identifier, handle) in zip(risk["buckets"], fixture["handles"]):
                original = handle.value()
                try:
                    handle.setValue(original - 1e-4)
                    down = reference_value()
                    handle.setValue(original + 1e-4)
                    up = reference_value()
                finally:
                    handle.setValue(original)
                evidence.check("currency_quantlib_full_quote_refits", identifier + "/" + kind,
                               [row["down_pv"], row["up_pv"], row["pv01_central"]], [down, up, (down-up)/2], 1.2e-4, 2e-8)
                evidence.check("currency_quote_refit_residual_gates", identifier + "/" + kind,
                               [row["down_max_quote_residual"] <= 1e-9, row["up_max_quote_residual"] <= 1e-9], [True, True], 0, 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path)
    parser.add_argument("--currencies", nargs="+", choices=tuple(EXPECTED), default=list(EXPECTED))
    parser.add_argument("--calendars-only", action="store_true")
    parser.add_argument("--output", type=Path, help="New report path; existing files are never overwritten")
    args = parser.parse_args()
    import QuantLib as ql
    import numpy as np
    from quantlab import native, rate_instruments
    binary = (args.engine or native.executable()).resolve()
    engine_sha256 = hashlib.sha256(binary.read_bytes()).hexdigest()
    evidence = Evidence()
    specs = [reference_spec(currency) for currency in args.currencies]
    calendars = calendar_checks(evidence, specs)
    if not args.calendars_only:
        for spec in specs:
            with evaluation_date(qdate("2026-01-20")):
                schedule_checks(evidence, spec, binary)
            overnight_checks(evidence, spec, binary)
            bootstrap_checks(evidence, spec, binary)
    from quantlab import rate_conventions
    dependencies = dict(REFERENCE_HELPER_HASHES)
    for module in (rate_instruments, rate_conventions):
        name = "quantlab/" + Path(module.__file__).name
        current = hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
        if current != module._SOURCE_HASH:
            raise RuntimeError("Currency rate source changed during reference validation: " + name)
        dependencies[name] = current
    if any(hashlib.sha256((ROOT/name).read_bytes()).hexdigest() != value for name, value in REFERENCE_HELPER_HASHES.items()):
        raise RuntimeError("Reference helper changed during validation")
    if hashlib.sha256(binary.read_bytes()).hexdigest() != engine_sha256:
        raise RuntimeError("Native engine changed during reference validation")
    if hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != REFERENCE_SCRIPT_HASH:
        raise RuntimeError("Currency reference runner changed during validation")
    report = {"schema_version": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
              "status": "passed" if not evidence.failed else "failed", "checks": evidence.count, "failed": evidence.failed,
              "currencies": args.currencies, "calendar_comparisons": calendars, "calendars_only": args.calendars_only,
              "groups": evidence.groups, "versions": {"python": platform.python_version(), "quantlib": ql.__version__, "numpy": np.__version__},
              "engine_sha256": engine_sha256,
              "reference_script_sha256": REFERENCE_SCRIPT_HASH,
              "dependencies": dependencies,
              "primary_sources": PRIMARY_SOURCES,
              "limits": ["All quotes, rates, trades and availability receipts here are synthetic numerical fixtures; there is no live multi-currency market-fit claim.",
                         "Every declared calendar date is compared, grouped by month. QuantLib parity and identified official overrides are not official guarantees of future holidays.",
                         "NZD published Matariki dates bound the default calendar through 2052. NZFMA's 2026 anniversary-calendar regime is distinguished from legacy regional calendars. Japan ends in 2099 because the next-century equinox projection is not validated.",
                         "Supported single-currency valuations do not implement FX conversion, cross-currency swaps, FX basis, collateral-currency choices or legal convention certification."]}
    from quantlab.store import digest
    report["receipt_hash"] = digest(report)
    if args.output:
        path = args.output.resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        directory = ROOT/".quantlab"/"evidence"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-currency-rates-reference-" + uuid.uuid4().hex[:8])
        directory.mkdir(parents=True, exist_ok=False)
        path = directory/"currency-rates-reference.json"
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"status": report["status"], "checks": evidence.count, "failed": evidence.failed,
                      "calendar_dates_compared": sum(row["individual_dates_compared"] for row in calendars), "report": str(path)}))
    return 1 if evidence.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
