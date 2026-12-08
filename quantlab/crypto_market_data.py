"""Bounded public spot snapshots and single-entity DeFi observations."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import math
from pathlib import Path
import re

from .connectors import ConnectorError, _date, _request
from .store import canonical, digest

SOURCE_IDS=frozenset({'binance','kraken','coinbase','defillama'})
EXCHANGE_MODES=frozenset({'trades','quote','order_book'})
DEFI_MODES=frozenset({'stablecoins','fees','yield_history'})
MAX_POINTS=20000
MAX_ROWS=50000
PRICE_UNIT='quote asset per base asset, as defined by the venue pair'
QUANTITY_UNIT='provider-reported base-asset quantity; retain venue pair and any lot convention'


def _fields(params, allowed):
    if set(params)-allowed:
        raise ConnectorError('Unsupported parameters for this public crypto mode')


def _integer(value, name, low=1, high=1000):
    if type(value) is not int or not low<=value<=high:
        raise ConnectorError(f'{name} must be an integer from {low} to {high}')
    return value


def _number(value, name, *, nullable=False, nonnegative=False, positive=False):
    if value is None and nullable:
        return None
    if isinstance(value,bool) or not isinstance(value,(int,float,str)) or isinstance(value,str) and (len(value)>128 or not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',value)):
        raise ConnectorError('Invalid '+name)
    try:
        result=float(value)
    except (ValueError,OverflowError):
        raise ConnectorError('Invalid '+name) from None
    if not math.isfinite(result) or nonnegative and result<0 or positive and result<=0:
        raise ConnectorError('Invalid '+name)
    return result


def _identifier(value, name, pattern=r'[0-9]{1,30}'):
    if isinstance(value,bool) or not isinstance(value,(str,int)) or not re.fullmatch(pattern,str(value)):
        raise ConnectorError('Invalid '+name)
    return str(value)


def _symbol(params, source):
    defaults={'binance':'BTCUSDT','kraken':'XBTUSD','coinbase':'BTC-USD'}
    patterns={'binance':r'[A-Z0-9]{4,30}','kraken':r'[A-Z0-9]{2,20}(?:/[A-Z0-9]{2,20})?',
              'coinbase':r'[A-Z0-9]{1,15}-[A-Z0-9]{1,15}'}
    value=params.get('symbol',defaults[source])
    if not isinstance(value,str) or not re.fullmatch(patterns[source],value):
        raise ConnectorError('Choose one valid venue symbol; paths and symbol lists are not accepted')
    return value


def _epoch(value, name, *, milliseconds=False):
    number=_number(value,name,nonnegative=True)
    seconds=number/(1000 if milliseconds else 1)
    if seconds>4102444800:
        raise ConnectorError('Invalid '+name)
    return datetime.fromtimestamp(seconds,timezone.utc).isoformat()


def _instant(value, name):
    try:
        if not isinstance(value,str) or len(value)>80:
            raise ValueError()
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        if parsed.tzinfo is None or not 1970<=parsed.year<=2100:
            raise ValueError()
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError,OverflowError):
        raise ConnectorError('Invalid '+name) from None


def _trade(price, quantity, identity, event_time, **fields):
    return {'record_type':'crypto_trade','trade_id':identity,'price':_number(price,'trade price',positive=True),
            'quantity':_number(quantity,'trade quantity',nonnegative=True),'price_text':str(price),'quantity_text':str(quantity),
            'price_unit':PRICE_UNIT,'quantity_unit':QUANTITY_UNIT,'event_time':event_time,**fields}


def _levels(raw, depth, source, *, sequence=None, snapshot_time=None):
    if not isinstance(raw,dict) or not all(isinstance(raw.get(side),list) for side in ('bids','asks')):
        raise ConnectorError('Order book requires bid and ask arrays')
    rows=[]
    for side, label in [('bids','bid'),('asks','ask')]:
        levels=raw[side]
        if len(levels)>50000:
            raise ConnectorError('Order-book side exceeds the bounded snapshot budget')
        previous=None
        for index,level in enumerate(levels):
            size=3 if source in {'kraken','coinbase'} else 2
            if not isinstance(level,list) or len(level)!=size:
                raise ConnectorError('Invalid order-book level shape')
            price=_number(level[0],'level price',positive=True)
            quantity=_number(level[1],'level quantity',nonnegative=True)
            exact_price=Decimal(str(level[0]))
            if previous is not None and (exact_price>=previous if side=='bids' else exact_price<=previous):
                raise ConnectorError('Book prices must be distinct and ordered within each side')
            previous=exact_price
            provider_time=level[2] if source=='kraken' else raw.get('time') if source=='coinbase' else None
            event_time=_epoch(provider_time,'level timestamp') if source=='kraken' else snapshot_time
            orders=_integer(level[2],'number of orders',low=0,high=2147483647) if source=='coinbase' else None
            if index<depth:
                rows.append({'record_type':'crypto_order_book_level','side':label,'level':index+1,'price':price,'quantity':quantity,
                    'price_text':str(level[0]),'quantity_text':str(level[1]),'price_unit':PRICE_UNIT,'quantity_unit':QUANTITY_UNIT,
                    'number_of_orders':orders,'sequence':sequence,'event_time':event_time,'provider_time':provider_time,
                    'event_time_basis':'provider_level_timestamp' if source=='kraken' else 'provider_snapshot_timestamp' if snapshot_time else 'not_reported',
                    'snapshot_time':snapshot_time,'aggregated_price_level':True})
    return rows,{'provider_bid_levels':len(raw['bids']),'provider_ask_levels':len(raw['asks']),
                 'depth_per_side':depth,'truncated':len(raw['bids'])>depth or len(raw['asks'])>depth}


def _binance(mode, params):
    _fields(params,{'mode','symbol',*({'limit'} if mode=='trades' else {'depth'} if mode=='order_book' else set())})
    symbol=_symbol(params,'binance');query={'symbol':symbol}
    route={'trades':'trades','quote':'ticker/bookTicker','order_book':'depth'}[mode]
    if mode=='trades':query['limit']=_integer(params.get('limit',100),'limit')
    if mode=='order_book':
        depth=_integer(params.get('depth',20),'depth',high=100)
        query['limit']=next(size for size in (5,10,20,50,100) if size>=depth)
    url='https://api.binance.com/api/v3/'+route
    raw=_request(url,query,retry_429=False);meta={};rows=[]
    if mode=='trades':
        if not isinstance(raw,list) or len(raw)>query['limit']:raise ConnectorError('Invalid Binance recent-trades response')
        seen=set()
        for item in raw:
            if not isinstance(item,dict) or type(item.get('isBuyerMaker')) is not bool or type(item.get('isBestMatch')) is not bool:
                raise ConnectorError('Invalid Binance trade side/match flags')
            identity=_identifier(item.get('id'),'trade ID')
            if identity in seen:raise ConnectorError('Duplicate trade ID')
            seen.add(identity)
            rows.append(_trade(item.get('price'),item.get('qty'),identity,_epoch(item.get('time'),'trade milliseconds',milliseconds=True),
                provider_time=item['time'],maker_side='buy' if item['isBuyerMaker'] else 'sell',
                taker_side='sell' if item['isBuyerMaker'] else 'buy',is_buyer_maker=item['isBuyerMaker'],is_best_match=item['isBestMatch'],
                quote_quantity=_number(item.get('quoteQty'),'quote quantity',nonnegative=True),quote_quantity_text=str(item['quoteQty'])))
        meta={'page_scope':'recent trades; this mode does not request paid/keyed historical trades','limit':query['limit']}
    elif mode=='quote':
        if not isinstance(raw,dict) or raw.get('symbol')!=symbol:raise ConnectorError('Binance quote symbol mismatch')
        rows=[{'record_type':'crypto_quote','bid':_number(raw.get('bidPrice'),'bid',positive=True),
            'ask':_number(raw.get('askPrice'),'ask',positive=True),'bid_quantity':_number(raw.get('bidQty'),'bid quantity',nonnegative=True),
            'ask_quantity':_number(raw.get('askQty'),'ask quantity',nonnegative=True),'event_time':None,'event_time_basis':'not_reported',
            'price_unit':PRICE_UNIT,'quantity_unit':QUANTITY_UNIT}]
    else:
        if not isinstance(raw,dict):raise ConnectorError('Invalid Binance depth response')
        sequence=_identifier(raw.get('lastUpdateId'),'lastUpdateId')
        rows,meta=_levels(raw,depth,'binance',sequence=sequence)
    return url,query,raw,rows,{'symbol':symbol,**meta},[]


def _kraken(mode,params):
    _fields(params,{'mode','symbol',*({'limit','since'} if mode=='trades' else {'depth'} if mode=='order_book' else set())})
    symbol=_symbol(params,'kraken');query={'pair':symbol,'assetVersion':1}
    if mode=='trades':
        query['count']=_integer(params.get('limit',100),'limit')
        if 'since' in params:query['since']=_identifier(params['since'],'since cursor',r'[0-9]{1,24}')
    if mode=='order_book':query['count']=_integer(params.get('depth',20),'depth',high=100)
    url='https://api.kraken.com/0/public/'+{'trades':'Trades','quote':'Ticker','order_book':'Depth'}[mode]
    raw=_request(url,query,retry_429=False)
    if not isinstance(raw,dict) or raw.get('error')!=[] or not isinstance(raw.get('result'),dict):
        raise ConnectorError('Kraken returned an error or invalid market-data result')
    result=raw['result'];keys=[key for key in result if key!='last']
    if len(keys)!=1 or not re.fullmatch(r'[A-Z0-9]{1,20}(?:/[A-Z0-9]{1,20})?',keys[0]):
        raise ConnectorError('Kraken must return exactly one identified venue pair')
    pair=keys[0];data=result[pair];meta={'symbol':symbol,'provider_symbol':pair};rows=[]
    if mode=='trades':
        if not isinstance(data,list) or len(data)>query['count']:raise ConnectorError('Invalid Kraken trade page')
        seen=set()
        for item in data:
            if not isinstance(item,list) or len(item) not in {6,7} or item[3] not in {'b','s'} or item[4] not in {'m','l'} or not isinstance(item[5],str) or len(item[5])>100:
                raise ConnectorError('Invalid Kraken trade fields')
            identity=_identifier(item[6],'trade ID') if len(item)==7 else None
            if identity is not None and identity in seen:raise ConnectorError('Duplicate trade ID')
            seen.add(identity)
            rows.append(_trade(item[0],item[1],identity,_epoch(item[2],'trade timestamp'),provider_time=item[2],
                taker_side='buy' if item[3]=='b' else 'sell',provider_side=item[3],provider_side_basis='Kraken trade direction',
                provider_order_type=item[4],provider_misc=item[5]))
        meta['next_cursor']=_identifier(result.get('last'),'next trade cursor',r'[0-9]{1,24}')
    elif mode=='quote':
        if not isinstance(data,dict) or not all(isinstance(data.get(key),list) and len(data[key])>=length for key,length in [('a',3),('b',3),('c',2),('v',2)]):
            raise ConnectorError('Invalid Kraken ticker fields')
        rows=[{'record_type':'crypto_quote','ask':_number(data['a'][0],'ask',positive=True),'bid':_number(data['b'][0],'bid',positive=True),
            'ask_whole_lot_volume':_number(data['a'][1],'ask whole-lot volume',nonnegative=True),'bid_whole_lot_volume':_number(data['b'][1],'bid whole-lot volume',nonnegative=True),
            'ask_lot_volume':_number(data['a'][2],'ask lot volume',nonnegative=True),'bid_lot_volume':_number(data['b'][2],'bid lot volume',nonnegative=True),
            'last_trade_price':_number(data['c'][0],'last trade price',positive=True),'last_trade_quantity':_number(data['c'][1],'last trade quantity',nonnegative=True),
            'volume_today':_number(data['v'][0],'today volume',nonnegative=True),'volume_24h':_number(data['v'][1],'24-hour volume',nonnegative=True),
            'price_unit':PRICE_UNIT,'quantity_unit':QUANTITY_UNIT,'ticker_size_unit':'venue lot volume; whole-lot and lot fields retained separately',
            'event_time':None,'event_time_basis':'not_reported'}]
    else:
        rows,levels=_levels(data,query['count'],'kraken');meta.update(levels)
    for row in rows:row['provider_symbol']=pair
    return url,query,raw,rows,meta,[]


def _coinbase(mode,params):
    _fields(params,{'mode','symbol',*({'limit','before','after'} if mode=='trades' else {'depth','level'} if mode=='order_book' else set())})
    symbol=_symbol(params,'coinbase');query={};meta={'symbol':symbol};rows=[]
    if mode=='trades':
        if 'before' in params and 'after' in params:raise ConnectorError('Choose before or after, not both trade cursors')
        query['limit']=_integer(params.get('limit',100),'limit')
        for field in ('before','after'):
            if field in params:query[field]=_identifier(params[field],field+' trade cursor')
    if mode=='order_book':
        depth=_integer(params.get('depth',1),'depth',high=100)
        level=_integer(params.get('level',1 if depth==1 else 2),'level',high=2)
        if level==1 and depth!=1:raise ConnectorError('Coinbase level=1 supplies only one bid and ask; use level=2 for depth')
        query['level']=level
    url='https://api.exchange.coinbase.com/products/'+symbol+'/'+{'trades':'trades','quote':'ticker','order_book':'book'}[mode]
    raw=_request(url,query,retry_429=False)
    if mode=='trades':
        if not isinstance(raw,list) or len(raw)>query['limit']:raise ConnectorError('Invalid Coinbase trade page')
        seen=set()
        for item in raw:
            if not isinstance(item,dict) or item.get('side') not in {'buy','sell'}:raise ConnectorError('Invalid Coinbase maker side')
            identity=_identifier(item.get('trade_id'),'trade ID')
            if identity in seen:raise ConnectorError('Duplicate trade ID')
            seen.add(identity)
            rows.append(_trade(item.get('price'),item.get('size'),identity,_instant(item.get('time'),'trade time'),
                provider_time=item['time'],maker_side=item['side'],taker_side='sell' if item['side']=='buy' else 'buy',
                provider_side_basis='Coinbase maker order side'))
        meta['oldest_trade_id']=rows[-1]['trade_id'] if rows else None
        meta['pagination_note']='Explicit before/after trade IDs; no automatic archive sweep or completeness assertion'
    elif mode=='quote':
        if not isinstance(raw,dict):raise ConnectorError('Invalid Coinbase ticker')
        rows=[{'record_type':'crypto_quote','bid':_number(raw.get('bid'),'bid',positive=True),'ask':_number(raw.get('ask'),'ask',positive=True),
            'last_trade_price':_number(raw.get('price'),'last trade price',positive=True),'last_trade_quantity':_number(raw.get('size'),'last trade quantity',nonnegative=True),
            'last_trade_id':_identifier(raw.get('trade_id'),'last trade ID'),'last_trade_time':_instant(raw.get('time'),'last trade time'),
            'provider_last_trade_time':raw['time'],'volume_24h':_number(raw.get('volume'),'24-hour volume',nonnegative=True),
            'price_unit':PRICE_UNIT,'quantity_unit':QUANTITY_UNIT,'event_time':None,'event_time_basis':'quote timestamp not reported; ticker time is the last trade'}]
    else:
        if not isinstance(raw,dict) or 'auction_mode' in raw and type(raw['auction_mode']) is not bool:
            raise ConnectorError('Invalid Coinbase book/auction fields')
        sequence=_identifier(raw.get('sequence'),'book sequence')
        clock=_instant(raw['time'],'book snapshot time') if raw.get('time') is not None else None
        rows,levels=_levels(raw,depth,'coinbase',sequence=sequence,snapshot_time=clock)
        meta.update(levels,provider_book_level=query['level'],auction_mode=raw.get('auction_mode'))
        for row in rows:row['auction_mode']=raw.get('auction_mode')
    return url,query,raw,rows,meta,[]


def _range(params):
    end=_date(params.get('end',datetime.now(timezone.utc).date().isoformat()),'end')
    start=_date(params.get('start',(date.fromisoformat(end)-timedelta(days=30)).isoformat()),'start')
    if not 0<=(date.fromisoformat(end)-date.fromisoformat(start)).days<=366:
        raise ConnectorError('Choose an ordered date window of at most 366 days')
    return start,end,_integer(params.get('limit',1000),'limit'),_integer(params.get('offset',0),'offset',low=0,high=MAX_ROWS)


def _slug(value,name):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}',value):
        raise ConnectorError('Invalid '+name+'; choose one provider slug')
    return value


def _defi(mode,params):
    _fields(params,{'mode','start','end','limit','offset',*({'chain','stablecoin'} if mode=='stablecoins' else {'protocol','data_type'} if mode=='fees' else {'pool'})})
    start,end,limit,offset=_range(params);warnings=[]
    if mode=='stablecoins':
        chain=_slug(params.get('chain','all'),'chain');stablecoin=_integer(params.get('stablecoin',1),'stablecoin',high=1000000)
        url='https://stablecoins.llama.fi/stablecoincharts/'+chain;query={'stablecoin':stablecoin}
    elif mode=='fees':
        protocol=_slug(params.get('protocol','aave'),'protocol');kind=params.get('data_type','dailyFees')
        if not isinstance(kind,str) or kind not in {'dailyFees','dailyRevenue','dailyHoldersRevenue'}:raise ConnectorError('Choose a documented daily fee/revenue data_type')
        url='https://api.llama.fi/summary/fees/'+protocol;query={'dataType':kind}
    else:
        pool=params.get('pool')
        if not isinstance(pool,str) or not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',pool):
            raise ConnectorError('Choose one exact yield pool UUID')
        url='https://yields.llama.fi/chart/'+pool;query={}
        warnings.append('DefiLlama documents this free yield-history endpoint as deprecated and scheduled to close. It can stop working; paid API continuation is separate and is not enabled here.')
    raw=_request(url,query,retry_429=False)
    points=raw if mode=='stablecoins' else raw.get('totalDataChart') if mode=='fees' and isinstance(raw,dict) else raw.get('data') if isinstance(raw,dict) and raw.get('status')=='success' else None
    if not isinstance(points,list) or len(points)>MAX_POINTS:
        raise ConnectorError('Invalid or oversized single-entity DeFi series')
    rows=[];seen=set()
    for point in points:
        if mode=='fees':
            if not isinstance(point,list) or len(point)!=2:raise ConnectorError('Invalid fee chart observation')
            timestamp=point[0];value=_number(point[1],'fee/revenue value',nullable=True)
            clock=_epoch(timestamp,'fee period timestamp');identity=clock
            normalized=[{'record_type':'defi_fee_observation','protocol':protocol,'data_type':kind,'value':value,'unit':'USD',
                'event_time':clock,'provider_time':timestamp,'period':clock[:10],'event_time_basis':'provider daily period marker; not publication time'}]
        elif mode=='yield_history':
            if not isinstance(point,dict):raise ConnectorError('Invalid yield observation')
            timestamp=point.get('timestamp');clock=_instant(timestamp,'yield observation timestamp');identity=clock
            normalized=[{'record_type':'defi_yield_observation','pool_id':pool,'event_time':clock,'provider_time':timestamp,
                'tvl_usd':_number(point.get('tvlUsd'),'pool TVL USD',nullable=True,nonnegative=True),
                'apy_percent':_number(point.get('apy'),'APY',nullable=True),'apy_base_percent':_number(point.get('apyBase'),'base APY',nullable=True),
                'apy_reward_percent':_number(point.get('apyReward'),'reward APY',nullable=True),
                'il_7d_percent':_number(point.get('il7d'),'7-day impermanent loss',nullable=True),'apy_base_7d_percent':_number(point.get('apyBase7d'),'7-day base APY',nullable=True),
                'price_per_share':_number(point.get('pricePerShare'),'price per share',nullable=True),'apy_unit':'percent annualized, not a decimal fraction',
                'event_time_basis':'provider pool observation timestamp; not historical publication'}]
        else:
            if not isinstance(point,dict) or not isinstance(point.get('totalCirculating'),dict):raise ConnectorError('Invalid stablecoin circulation observation')
            timestamp=point.get('date');clock=_epoch(timestamp,'stablecoin period timestamp');identity=clock
            fields={'totalCirculating':'circulating_supply','totalCirculatingUSD':'market_cap_usd','totalUnreleased':'unreleased_supply',
                    'totalMintedUSD':'minted_usd','totalBridgedToUSD':'bridged_to_usd'}
            pegs=set()
            for name in fields:
                values=point.get(name)
                if values is not None:
                    if not isinstance(values,dict) or len(values)>20 or any(not re.fullmatch(r'pegged[A-Z0-9]{2,12}',key) for key in values):
                        raise ConnectorError('Invalid stablecoin peg/amount mapping')
                    pegs.update(values)
            normalized=[]
            for peg in sorted(pegs):
                row={'record_type':'stablecoin_observation','stablecoin_id':stablecoin,'chain':chain,'peg_type':peg,'event_time':clock,
                    'period':clock[:10],'provider_time':timestamp,'supply_unit':'provider-reported circulating units by peg type; not automatically USD',
                    'valuation_unit':'USD for fields explicitly suffixed _usd','event_time_basis':'provider daily period marker; not publication time'}
                for name,field in fields.items():row[field]=_number((point.get(name) or {}).get(peg),field,nullable=True,nonnegative=True)
                normalized.append(row)
        if identity in seen:raise ConnectorError('Duplicate DeFi observation timestamp')
        seen.add(identity)
        if start<=clock[:10]<=end:rows.extend(normalized)
        if len(rows)>MAX_ROWS:raise ConnectorError('Normalized DeFi observations exceed their bounded row budget')
    rows.sort(key=lambda row:(row['event_time'],row.get('peg_type','')))
    selected=rows[offset:offset+limit]
    return url,query,raw,selected,{'provider_points':len(points),'matched_rows':len(rows),'returned_rows':len(selected),
        'start':start,'end':end,'limit':limit,'offset':offset,'next_offset':offset+limit if offset+limit<len(rows) else None,
        'has_more':offset+limit<len(rows),'filter_scope':'local dates/paging on one bounded single-entity provider response',
        'deprecated_free_endpoint':mode=='yield_history'},warnings


def fetch(source_id,params=None,credentials=None):
    params={} if params is None else params;credentials={} if credentials is None else credentials
    if not isinstance(source_id,str) or source_id not in SOURCE_IDS or not isinstance(params,dict) or not isinstance(credentials,dict):
        raise ConnectorError('Choose a supported public crypto source with object parameters')
    if credentials:
        raise ConnectorError('These public crypto modes do not accept or forward API credentials')
    mode=params.get('mode')
    if not isinstance(mode,str) or mode not in (DEFI_MODES if source_id=='defillama' else EXCHANGE_MODES):
        raise ConnectorError('Choose one supported explicit public crypto mode; existing candle/TVL routes are separate')
    result=(_defi(mode,params) if source_id=='defillama' else _binance(mode,params) if source_id=='binance'
            else _kraken(mode,params) if source_id=='kraken' else _coinbase(mode,params))
    url,query,raw,rows,scope,warnings=result
    try:
        raw_size=len(canonical(raw))
    except (ValueError,TypeError,RecursionError,OverflowError):
        raise ConnectorError('Crypto response must contain bounded finite JSON') from None
    if raw_size>8*1024*1024:
        raise ConnectorError('Retained crypto response exceeds 8 MiB')
    stamp=datetime.now(timezone.utc).isoformat();snapshot=digest(raw)
    for row in rows:
        row.update(source_id=source_id,mode=mode,retrieved_at=stamp,known_from=stamp,available_at=stamp,
            availability_basis='observed_payload_at_retrieval',historical_publication_known=False,snapshot_hash=snapshot)
        if source_id!='defillama':row['symbol']=scope['symbol']
    return {'source_id':source_id,'fetched_at':stamp,'records':rows,'raw':raw,'request':{'url':url,'params':query,'method':'GET'},
        'warnings':['Current provider payload is first known locally at retrieval. Trade/period/level clocks do not establish an immutable historical publication archive.',
            *(['Venue-specific REST snapshot/page, not a consolidated feed, streaming book or complete historical order-book archive. Decimal source strings remain in raw data.',
               'Venue terms, geography and rate limits apply; unavailable access is reported without host/proxy substitution.'] if source_id!='defillama' else [
                'DeFi observations are revised provider estimates; missing amounts remain null. No historical release vintages or guaranteed future yield access are implied.']),*warnings],
        'provenance':{'mode':mode,'scope':scope,'schema_validated':True,'validated_empty_response':not rows,
            'historical_publication_clock':'unknown','availability_basis':'observed_payload_at_retrieval','provider_origin_verified':True,
            'complete_archive':False,'module_hashes':{'crypto_market_data.py':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
