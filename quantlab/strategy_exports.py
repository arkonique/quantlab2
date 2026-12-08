"""Export declarative lagged SMA rules as Pine or read-only broker scripts."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import math
from pathlib import Path
import re

from . import native
from .store import canonical, digest


RULE_SCHEMA="quantlab2.sma.v1"
EXPORT_SCHEMA="quantlab2.strategy-export.v1"
TARGETS=("tradingview","ibkr","questrade")
DEFAULTS={"fast":5,"slow":20,"commission_bps":1.,"slippage_bps":1.,
          "initial_cash":100000.,"periods_per_year":252.,"confidence":.95}
_SYMBOL=re.compile(r"[A-Z0-9][A-Z0-9_.-]{0,19}(?::[A-Z0-9][A-Z0-9_.-]{0,19})?\Z")
_HEX=re.compile(r"[0-9a-f]{64}\Z")
_GENERATOR_HASH=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
UNSUPPORTED="Only the implemented single-series long/cash lagged SMA backtest or a quantlab2.sma.v1 rule can be exported; hypothesis notes, pricing/calibration, walk-forward, multi-asset and other methods require an explicit supported translator."
CANADA="Interactive Brokers Canada states that clients cannot use their own applications to electronically submit orders for equities traded on a Canadian exchange or marketplace. This export reads data and produces signals only."
DOCS={
    "pine":{"title":"TradingView Pine Script v6 strategies","url":"https://www.tradingview.com/pine-script-docs/concepts/strategies/"},
    "ibkr":{"title":"IBKR historical OHLC API","url":"https://www.interactivebrokers.com/docs/web-api/api-reference/trading/trading-market-data/get-md-history"},
    "ibkr_canada":{"title":"IBKR API in Canada","url":"https://www.interactivebrokers.com/support/faq/content/use-api-canada-73525898"},
    "questrade":{"title":"Questrade API access and retail restrictions","url":"https://www.questrade.com/api"},
    "questrade_candles":{"title":"Questrade historical candles","url":"https://www.questrade.com/api/documentation/rest-operations/market-calls/markets-candles-id"},
    "questrade_auth":{"title":"Questrade API authorization","url":"https://www.questrade.com/api/documentation/authorization"},
}


def capabilities():
    return {"schema":EXPORT_SCHEMA,"rule_schema":RULE_SCHEMA,"supported_methods":["backtest"],
        "targets":[{"id":"tradingview","name":"TradingView","language":"Pine Script v6","mode":"simulated_strategy_and_alerts"},
                   {"id":"ibkr","name":"IBKR","language":"Python standard library","mode":"read_only_signals_and_historical_data"},
                   {"id":"questrade","name":"Questrade","language":"Python standard library","mode":"read_only_signals_and_historical_data"}],
        "unsupported_reason":UNSUPPORTED,"live_orders":False,"credentials_embedded":False,
        "rule":{"signal":"fast SMA > slow SMA; equality means cash","warmup":"slow completed closes",
                "execution":"close-t signal executes at close t+1, then earns subsequent returns",
                "position_units":"dimensionless target weight, 0 cash or 1 long",
                "costs":"(commission_bps + slippage_bps)/10000 times pre-transition equity times absolute weight change"},
        "asset_scope":"Single positive price series, long/cash research. No derivative contract, margin, leverage, FX or broker lot model is inferred.",
        "official_sources":deepcopy(list(DOCS.values())),"documentation_checked_on":"2026-12-07"}


def _finite(value,label,*,lower=0,upper=1e15,strict_lower=False):
    if type(value) not in (int,float) or value>upper or (value<=lower if strict_lower else value<lower) or not math.isfinite(value):
        raise ValueError("Invalid strategy export "+label)
    return value


def _spec(values):
    if not isinstance(values,dict) or set(values)-({"schema","symbol"}|set(DEFAULTS)) or values.get("schema")!=RULE_SCHEMA:
        raise ValueError("Strategy specification must use the strict quantlab2.sma.v1 schema")
    spec={"schema":RULE_SCHEMA,**DEFAULTS,**values}
    for key,minimum in (("fast",1),("slow",2)):
        if type(spec[key]) is not int or not minimum<=spec[key]<=100000:
            raise ValueError("Strategy SMA windows must be bounded integers")
    if spec["fast"]>=spec["slow"]:raise ValueError("Strategy needs fast < slow")
    for key in ("commission_bps","slippage_bps"):_finite(spec[key],key,upper=9999.999999)
    if spec["commission_bps"]+spec["slippage_bps"]>=10000:raise ValueError("Strategy costs must total less than 10000 bps")
    _finite(spec["initial_cash"],"initial_cash",strict_lower=True)
    _finite(spec["periods_per_year"],"periods_per_year",upper=1000000,strict_lower=True)
    _finite(spec["confidence"],"confidence",upper=1,strict_lower=True)
    if spec["confidence"]>=1:raise ValueError("Strategy confidence must be strictly between zero and one")
    if "symbol" in spec and (not isinstance(spec["symbol"],str) or not _SYMBOL.fullmatch(spec["symbol"])):
        raise ValueError("Strategy symbol must be an explicit bounded uppercase instrument label")
    return spec


def _origin(store,body):
    if ("receipt_id" in body)==("spec" in body):raise ValueError("Choose exactly one backtest receipt_id or declarative spec")
    if "spec" in body:
        spec=_spec(body["spec"])
        return spec,{"kind":"declarative_rule","rule_sha256":digest(spec),"native_receipt_verified":False}
    identifier=body["receipt_id"]
    if not isinstance(identifier,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",identifier):raise ValueError("Invalid strategy receipt ID")
    if store is None:raise ValueError("A retained backtest receipt is required")
    receipt=store.experiment(identifier)
    if receipt.get("method")!="backtest":raise ValueError(UNSUPPORTED)
    params=receipt.get("params")
    if not isinstance(params,dict) or set(params)-({"prices"}|set(DEFAULTS)):raise ValueError("Backtest receipt uses an unsupported strategy parameter")
    spec=_spec({"schema":RULE_SCHEMA,**{key:value for key,value in params.items() if key!="prices"}})
    prices=params.get("prices")
    if not isinstance(prices,list) or not spec["slow"]<len(prices)<=1000000:raise ValueError("Export needs more closes than slow and at most 1000000 closes")
    for price in prices:_finite(price,"close price",strict_lower=True)
    if receipt.get("input_hash")!=digest({"method":"backtest","params":params}):raise RuntimeError("Strategy receipt input identity changed")
    contract=receipt.get("model_contract")
    if not isinstance(contract,dict) or contract.get("id")!="backtest" or digest(contract)!=receipt.get("model_contract_hash"):
        raise RuntimeError("Strategy receipt method contract changed")
    engine_hash=receipt.get("engine",{}).get("sha256")
    if not isinstance(engine_hash,str) or not _HEX.fullmatch(engine_hash):raise RuntimeError("Strategy receipt numerical engine identity changed")
    archived=store.archived_engine(engine_hash)
    if archived is None:raise RuntimeError("Strategy export requires the receipt's retained native engine")
    replay=native.run("backtest",params,engine_path=archived,contract=contract)
    if digest(replay)!=digest(receipt.get("result")):raise RuntimeError("Strategy receipt did not reproduce with its retained native engine")
    source={"kind":"retained_native_backtest","receipt_id":identifier,"receipt_hash":receipt["receipt_hash"],
            "input_hash":receipt["input_hash"],"engine_sha256":engine_hash,"native_receipt_verified":True,
            "prices_sha256":digest(prices),"close_count":len(prices),"data_binding_sha256":digest(receipt.get("data_binding")),
            "hypothesis_sha256":digest(receipt.get("hypothesis",""))}
    if receipt.get("dataset_id"):
        snapshot=store.dataset(receipt["dataset_id"]);metadata=snapshot["dataset"]
        if metadata["records_hash"]!=receipt.get("dataset_hash"):raise RuntimeError("Strategy source snapshot identity changed")
        source["dataset_id"]=metadata["id"];source["dataset_records_sha256"]=metadata["records_hash"]
        provider=metadata.get("source_id","")
        if isinstance(provider,str) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}",provider):source["source_id"]=provider
    return spec,source


# This literal is shared by both standalone targets. No user code is evaluated.
_PYTHON_CORE=r'''import argparse
import csv
from datetime import datetime, timezone
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import ssl
import sys
from urllib.parse import urlencode, urlsplit

MAX_BYTES = 8 * 1024 * 1024

def evaluate(prices):
    """Exact native baseline accounting on identical finite close observations."""
    if not isinstance(prices, list) or not SPEC['slow'] < len(prices) <= 1000000:
        raise ValueError('Need more completed closes than slow, at most 1000000')
    if any(type(p) not in (int, float) or p <= 0 or p > 1e15 or not math.isfinite(p) for p in prices):
        raise ValueError('Closes must be finite strictly positive prices')
    fast, slow = SPEC['fast'], SPEC['slow']
    equity = float(SPEC['initial_cash'])
    held = pending = fastsum = slowsum = total_cost = 0.0
    cost_rate = (SPEC['commission_bps'] + SPEC['slippage_bps']) / 10000.0
    positions, curve, signals, trades, returns = [0.0], [equity], [], [], []
    for i, close in enumerate(prices):
        fastsum += close
        slowsum += close
        if i >= fast: fastsum -= prices[i-fast]
        if i >= slow: slowsum -= prices[i-slow]
        if i:
            before = equity
            equity *= 1.0 + held * (close / prices[i-1] - 1.0)
            turnover = abs(pending - held)
            if turnover:
                cost = equity * cost_rate * turnover
                equity -= cost
                total_cost += cost
                trades.append({'index': i, 'signal_index': i-1, 'price': close,
                               'from_weight': held, 'to_weight': pending, 'cost': cost})
            held = pending
            if not math.isfinite(equity) or equity <= 0:
                raise ValueError('Equity exceeded the supported floating-point range')
            returns.append(equity / before - 1.0)
            positions.append(held)
            curve.append(equity)
        pending = 1.0 if i+1 >= slow and fastsum / fast > slowsum / slow else 0.0
        signals.append(pending)
    return {'positions': positions, 'equity_curve': curve, 'returns': returns, 'signals': signals,
            'trades': trades, 'total_cost': total_cost, 'final_equity': equity,
            'next_close_target_weight': pending, 'live_orders': False}

def instant(value):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError('Require a timezone-aware ISO timestamp')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None: raise ValueError('Timestamp requires timezone')
    return parsed.astimezone(timezone.utc)

def read_csv(path):
    path = Path(path)
    if path.stat().st_size > MAX_BYTES: raise ValueError('CSV exceeds 8 MiB')
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ['event_time', 'close']:
            raise ValueError('CSV header must be event_time,close; times denote completed closes')
        rows = []
        for row in reader:
            if len(rows) >= 1000000 or None in row: raise ValueError('CSV rows exceed supported shape or count')
            rows.append({'event_time': row['event_time'], 'close': float(row['close'])})
    return rows

def closed_prices(rows, completed_through=None):
    if not isinstance(rows, list) or len(rows) > 1000000: raise ValueError('Unsupported bar response')
    cutoff = instant(completed_through) if completed_through else None
    previous = None
    prices = []
    for row in rows:
        stamp = instant(row['event_time'])
        if previous is not None and stamp <= previous:
            raise ValueError('Bars must have unique ascending event_time; no sorting or deduplication is inferred')
        previous = stamp
        if stamp > datetime.now(timezone.utc): raise ValueError('Future bars are refused')
        if cutoff is None or stamp <= cutoff: prices.append(row['close'])
    return prices

def response_json(response):
    if response.status != 200: raise ValueError('Read-only broker data request failed; check local session, token, permissions and pacing')
    raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES: raise ValueError('Broker response exceeds 8 MiB')
    value = json.loads(raw)
    if not isinstance(value, dict) or value.get('error') or value.get('errorCode'):
        raise ValueError('Broker returned an invalid data response')
    return value

def self_test():
    prices = [100.0 + i % 7 for i in range(SPEC['slow']+8)]
    result = evaluate(prices)
    assert len(result['positions']) == len(prices)
    assert result['positions'][:SPEC['slow']] == [0.0] * SPEC['slow']
    assert all(weight in (0.0, 1.0) for weight in result['positions'])
    assert math.isclose(result['total_cost'], sum(row['cost'] for row in result['trades']), rel_tol=1e-12, abs_tol=1e-12)
    changed = evaluate(prices[:-1] + [prices[-1] * 4.0])
    assert result['equity_curve'][:-1] == changed['equity_curve'][:-1]
    return {'self_test': True, 'network_requests': 0, 'live_orders': False,
            'rule_sha256': MANIFEST['rule_sha256']}
'''

_IBKR_ADAPTER=r'''
# IBKR Canada restricts client-built API order submission for Canadian equities.
# Official details: https://www.interactivebrokers.com/support/faq/content/use-api-canada-73525898
# This adapter permits one GET to historical data only. Log in manually first.
def broker_rows(args):
    import hmac
    import socket
    pin = os.environ.get('IBKR_TLS_SHA256', '')
    if not re.fullmatch(r'[0-9a-fA-F]{64}', pin):
        raise ValueError('Set IBKR_TLS_SHA256 after independently verifying the local gateway certificate')
    if not 1 <= args.port <= 65535 or args.conid is None or not 0 < args.conid <= 2**63-1:
        raise ValueError('Require valid local port and explicit IBKR contract ID')
    if not re.fullmatch(r'[1-9][0-9]{0,2}(min|h|d|w|m|y)', args.period):
        raise ValueError('Invalid historical period')
    if not args.completed_through: raise ValueError('Declare the start timestamp of the last independently confirmed completed bar with --completed-through')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    class Pinned(http.client.HTTPSConnection):
        def connect(self):
            plain = socket.create_connection(('127.0.0.1', args.port), timeout=15)
            try:
                self.sock = context.wrap_socket(plain, server_hostname='localhost')
                observed = hashlib.sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
                if not hmac.compare_digest(observed, pin.lower()):
                    self.sock.close()
                    raise ValueError('Gateway certificate pin changed; no HTTP request sent')
            except Exception:
                plain.close()
                raise
    connection = Pinned('localhost', port=args.port, timeout=15, context=context)
    try:
        connection.connect()
        query = urlencode({'conid': args.conid, 'period': args.period, 'bar': args.bar,
                           'outsideRth': 'false', 'source': 'Last'})
        connection.request('GET', '/v1/api/iserver/marketdata/history?' + query,
                           headers={'Accept': 'application/json', 'User-Agent': 'QuantLab2-SMA-read-only'})
        payload = response_json(connection.getresponse())
    finally:
        connection.close()
    data = payload.get('data')
    if not isinstance(data, list) or len(data) > 10000: raise ValueError('Invalid IBKR historical bar response')
    rows = []
    for bar in data:
        if type(bar.get('t')) not in (int, float) or not math.isfinite(bar['t']): raise ValueError('Invalid IBKR bar timestamp')
        rows.append({'event_time': datetime.fromtimestamp(bar['t']/1000, timezone.utc).isoformat(), 'close': bar.get('c')})
    return rows

def add_broker_arguments(parser, inputs):
    inputs.add_argument('--ibkr', action='store_true', help='One read-only historical GET through your manually authenticated local gateway')
    parser.add_argument('--port', type=int, default=5000)
    parser.add_argument('--conid', type=int)
    parser.add_argument('--period', default='1m')
    parser.add_argument('--bar', choices=('1min','5min','15min','30min','1h','1d','1w','1m'), default='1d')
'''

_QUESTRADE_ADAPTER=r'''
# Questrade retail customers can read market/account data; API order execution
# is available to approved partners only. No order or refresh endpoint exists here.
# Obtain a short-lived token manually; never put it in the script or command line.
def broker_rows(args):
    token = os.environ.get('QUESTRADE_ACCESS_TOKEN', '')
    server = urlsplit(os.environ.get('QUESTRADE_API_SERVER', ''))
    if (server.scheme != 'https' or not server.hostname or not re.fullmatch(r'api[0-9]{1,3}\.iq\.questrade\.com', server.hostname)
            or server.port not in (None,443) or server.username or server.password or server.query or server.fragment or server.path not in ('','/')):
        raise ValueError('Set QUESTRADE_API_SERVER to your authorized HTTPS apiNN.iq.questrade.com origin')
    if not token or len(token) > 4096 or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise ValueError('Set a valid short-lived QUESTRADE_ACCESS_TOKEN in the environment')
    if args.symbol_id is None or not 0 < args.symbol_id <= 2**63-1: raise ValueError('Require explicit Questrade symbol ID')
    if not args.start or not args.end or not args.completed_through: raise ValueError('Require --start, --end and --completed-through timezone-aware timestamps')
    start, end = instant(args.start), instant(args.end)
    if start >= end: raise ValueError('Historical start must precede end')
    cutoff = instant(args.completed_through)
    connection = http.client.HTTPSConnection(server.hostname, timeout=15, context=ssl.create_default_context())
    try:
        query = urlencode({'startTime': start.isoformat(), 'endTime': end.isoformat(), 'interval': args.interval})
        connection.request('GET', '/v1/markets/candles/' + str(args.symbol_id) + '?' + query,
                           headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'})
        payload = response_json(connection.getresponse())
    finally:
        connection.close()
    data = payload.get('candles')
    if not isinstance(data, list) or len(data) > 2000: raise ValueError('Invalid Questrade candles; narrow the range below the 2000-candle limit')
    rows = []
    for bar in data:
        stamp = instant(bar['end'])
        if stamp <= cutoff and stamp <= datetime.now(timezone.utc):
            rows.append({'event_time': stamp.isoformat(), 'close': bar.get('close')})
    return rows

def add_broker_arguments(parser, inputs):
    inputs.add_argument('--questrade', action='store_true', help='One read-only candles GET with a manually obtained short-lived token')
    parser.add_argument('--symbol-id', type=int)
    parser.add_argument('--start')
    parser.add_argument('--end')
    parser.add_argument('--interval', choices=('OneMinute','FiveMinutes','FifteenMinutes','HalfHour','OneHour','OneDay','OneWeek','OneMonth'), default='OneDay')
'''

_PYTHON_MAIN=r'''
def main(argv=None):
    class SafeParser(argparse.ArgumentParser):
        def error(self, message):
            self.exit(2, 'Signal assessment: invalid or missing arguments; use --help\n')
    parser = SafeParser(description='QuantLab2 lagged SMA signal assessment. Target weights, not broker orders; no credentials are stored.')
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--csv', help='Confirmed completed-close CSV with event_time,close header')
    inputs.add_argument('--self-test', action='store_true', help='Offline deterministic checks; no broker or network calls')
    parser.add_argument('--completed-through', help='Inclusive UTC/offset timestamp cutoff; for IBKR this is your last confirmed completed bar start')
    add_broker_arguments(parser, inputs)
    args = parser.parse_args(argv)
    try:
        if args.self_test:
            result = self_test()
        else:
            rows = read_csv(args.csv) if args.csv else broker_rows(args)
            result = evaluate(closed_prices(rows, args.completed_through))
            result['rule_sha256'] = MANIFEST['rule_sha256']
            result['data_origin'] = 'explicit_completed_close_csv' if args.csv else MANIFEST['target'] + '_read_only_history'
            result['timing'] = 'current close signal targets the next completed close; existing weight earns the intervening return'
        print(json.dumps(result, allow_nan=False))
        return 0
    except (ValueError, TypeError, KeyError, OverflowError, OSError, http.client.HTTPException, RecursionError):
        # Provider bodies, tokens, URLs, file contents and raw exceptions are not echoed.
        print(json.dumps({'error': 'Signal assessment failed; check completed bars, source settings, local session and data permissions', 'live_orders': False}))
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
'''


def _python(spec,manifest,target):
    header='#!/usr/bin/env python3\n"""QuantLab2 standalone SMA assessment; standard library only; no order submission."""\n'
    constants=f"\nSPEC = json.loads({canonical(spec).decode()!r})\nMANIFEST = json.loads({canonical(manifest).decode()!r})\n"
    return header+_PYTHON_CORE+constants+(_IBKR_ADAPTER if target=="ibkr" else _QUESTRADE_ADAPTER)+_PYTHON_MAIN


def _pine(spec,manifest):
    return f'''//@version=6
// QuantLab2 rule SHA256: {manifest['rule_sha256']}
// Origin SHA256: {digest(manifest['origin'])}
// Prior-close signal executes at the next close. Long/cash target weights only.
// Reference equity implements native bps turnover costs. The Strategy Tester
// report is approximate: bps slippage becomes an equivalent percent fee, not
// tick/price slippage. Lot rounding, margins, chart data and fills can differ.
// Match chart instrument, adjustment, timeframe, starting bar and full warmup.
// Risk statistics/confidence are not translated. No external runtime was tested.
strategy("QuantLab2 lagged SMA", overlay=false, initial_capital={repr(spec['initial_cash'])}, pyramiding=0, commission_type=strategy.commission.percent, commission_value={repr((spec['commission_bps']+spec['slippage_bps'])/100)}, slippage=0, process_orders_on_close=true, calc_on_every_tick=false, calc_on_order_fills=false, margin_long=100, margin_short=100)
const int QL_FAST = {spec['fast']}
const int QL_SLOW = {spec['slow']}
const float QL_COST = {repr((spec['commission_bps']+spec['slippage_bps'])/10000)}
int startAt = input.time(0, "First eligible bar start (0 = first loaded bar)")
var array<float> window = array.new_float(QL_SLOW, 0.0)
var float fastSum = 0.0
var float slowSum = 0.0
var float referenceEquity = {repr(spec['initial_cash'])}
var float heldWeight = 0.0
var float pendingWeight = 0.0
var int count = 0
if barstate.isconfirmed and time >= startAt
    if na(close) or close <= 0
        runtime.error("QuantLab2 SMA requires finite positive standard-chart closes")
    fastSum += close
    slowSum += close
    if count >= QL_FAST
        fastSum -= array.get(window, (count - QL_FAST) % QL_SLOW)
    if count >= QL_SLOW
        slowSum -= array.get(window, count % QL_SLOW)
    array.set(window, count % QL_SLOW, close)
    if count > 0
        referenceEquity *= 1.0 + heldWeight * (close / close[1] - 1.0)
        float turnover = math.abs(pendingWeight - heldWeight)
        referenceEquity -= referenceEquity * QL_COST * turnover
        if pendingWeight > heldWeight
            strategy.entry("Long", strategy.long, qty=referenceEquity / close)
        if pendingWeight < heldWeight
            strategy.close("Long")
        heldWeight := pendingWeight
    pendingWeight := count + 1 >= QL_SLOW and fastSum / QL_FAST > slowSum / QL_SLOW ? 1.0 : 0.0
    count += 1
    alert("QuantLab2 next-close target weight=" + str.tostring(pendingWeight), alert.freq_once_per_bar_close)
plot(referenceEquity, "Native-rule reference equity", color=color.orange)
plot(heldWeight, "Executed target weight", display=display.data_window)
plot(pendingWeight, "Next-close signal weight", display=display.data_window)
'''


def export_strategy(store,body):
    if not isinstance(body,dict) or set(body)-{"target","receipt_id","spec"}:raise ValueError("Strategy export accepts target and exactly one receipt_id or spec")
    target=body.get("target")
    if not isinstance(target,str) or target not in TARGETS:raise ValueError("Choose tradingview, ibkr or questrade export target")
    spec,origin=_origin(store,body)
    manifest={"schema":EXPORT_SCHEMA,"target":target,"rule_schema":RULE_SCHEMA,"rule_sha256":digest(spec),
        "rule":spec,"origin":origin,"generator_sha256":_GENERATOR_HASH,
        "live_orders":False,"credentials_embedded":False,"documentation_checked_on":"2026-12-07"}
    content=_pine(spec,manifest) if target=="tradingview" else _python(spec,manifest,target)
    manifest["content_sha256"]=hashlib.sha256(content.encode()).hexdigest()
    manifest["manifest_sha256"]=digest(manifest)
    limits=["Only the declared single-series long/cash SMA rule is translated; free-form hypothesis notes are excluded.",
        "Price history must be finite, positive, consistently adjusted and in correct chronological order; market-data coverage and publication availability are not inferred.",
        "Weights are dimensionless 0/1 exposure, not share counts or derivative contract quantities; no margin, leverage, FX, financing, tax or corporate-action engine is exported.",
        "periods_per_year and confidence are retained as source metadata; full QuantLab2 risk statistics are not translated."]
    if target=="tradingview":
        limits.extend(["Pine v6 source has not been compiled or executed in TradingView; verify it in Pine Editor on the matching standard chart.",
            "The reference equity formula preserves native timing and bps turnover drag on identical closes. TradingView's broker-emulator strategy report is approximate: bps slippage is merged into percent fees; lot sizing, margin, fill rules and historical range differ."])
        validation="Deterministic Pine v6 source generation reviewed against current primary documentation; no TradingView runtime validation."
        sources=[DOCS["pine"]]
    else:
        limits.extend(["Standalone Python arithmetic is verified against the native baseline on synthetic fixtures; exported broker data adapters have no live runtime validation.",
            "One explicit GET reads historical bars; authenticate manually first. No account access, order submission, token refresh, retries or automatic scheduling.",
            "CSV event_time is your assertion of a completed close; the IBKR completed-through bar start is also a manual completion assertion, not a publication-time certificate."])
        validation="Local Python syntax/self-test and SMA positions, equity, trades and costs compared with native synthetic fixtures; no live broker execution."
        sources=[DOCS[target]]
        if target=="ibkr":limits.append(CANADA);sources.append(DOCS["ibkr_canada"])
        else:
            limits.append("Questrade retail API access cannot execute trades; trading API access is available only to approved partners. This script is read-only for every user.")
            sources.extend([DOCS["questrade_candles"],DOCS["questrade_auth"]])
    return {"target":target,"filename":"quantlab2-sma-"+target+(".pine" if target=="tradingview" else ".py"),"content":content,
        "manifest":manifest,"manifest_json":canonical(manifest).decode("utf-8"),
        "metadata":{"supported":True,"method":"backtest","rule_schema":RULE_SCHEMA,
            "mode":"simulated_strategy_and_alerts" if target=="tradingview" else "read_only_signals_and_historical_data",
            "live_orders":False,"credentials_embedded":False,"limitations":limits,"validation_scope":validation,
            "position_units":"dimensionless target weight; cash=0,long=1","execution":"close-t signal executes at close t+1",
            "source":deepcopy(origin),"official_sources":deepcopy(sources)}}
