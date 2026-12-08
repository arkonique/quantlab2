#!/usr/bin/env python3
"""QuantLab2 standalone SMA assessment; standard library only; no order submission."""
import argparse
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

SPEC = json.loads('{"commission_bps":20,"confidence":0.95,"fast":1,"initial_cash":100,"periods_per_year":252,"schema":"quantlab2.sma.v1","slippage_bps":10,"slow":2,"symbol":"SYNTH"}')
MANIFEST = json.loads('{"credentials_embedded":false,"documentation_checked_on":"2026-12-07","generator_sha256":"da6ad2bb473fa5954ed3eedbb67b2fc135bd610a88fdef87f7b686036d0e91e1","live_orders":false,"origin":{"kind":"declarative_rule","native_receipt_verified":false,"rule_sha256":"24dbf4dc8c1a9dc2ba5780aa6c563c669c241a724bf9be2b8b31318b3d27ea0b"},"rule":{"commission_bps":20,"confidence":0.95,"fast":1,"initial_cash":100,"periods_per_year":252,"schema":"quantlab2.sma.v1","slippage_bps":10,"slow":2,"symbol":"SYNTH"},"rule_schema":"quantlab2.sma.v1","rule_sha256":"24dbf4dc8c1a9dc2ba5780aa6c563c669c241a724bf9be2b8b31318b3d27ea0b","schema":"quantlab2.strategy-export.v1","target":"ibkr"}')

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
