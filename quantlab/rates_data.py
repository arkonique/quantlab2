"""Official fixing receipts and Eris SOFR curve/cashflow bundles.

Publication dates never substitute for observed availability. Eris curve quotes,
model cashflows and discount factors remain distinct record types. Eris supports
long-term authenticated MarketView SFTP (SSH public-key auth with pinned host
keys), manual secured-browser CSV bundle import, and the legacy public HTTPS
directory prior to its January 1, 2027 retirement.
"""
from __future__ import annotations

import base64
import csv
from decimal import Decimal, InvalidOperation
from datetime import date, datetime, timedelta
import hashlib
from html.parser import HTMLParser
import io
import ipaddress
import json
import math
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
from urllib.parse import urljoin

from .connectors import ConnectorError, _request
from .store import utcnow

_SOURCE_BYTES=Path(__file__).read_bytes()
_SOURCE_HASH=hashlib.sha256(_SOURCE_BYTES).hexdigest()
ERIS_BASE="https://files.erisfutures.com/ftp/"
ERIS_MARKETVIEW_URL="https://www.erisfutures.com/erismarketview"
NYFED_BASE="https://markets.newyorkfed.org/api/rates/secured/"
ERIS_KINDS=("ParCouponCurve_SOFR","CurveSwapLegAnalysis_SOFR","DiscountFactors_SOFR","Holidays")
ERIS_SFTP_FIELDS=frozenset({"sftp_host","sftp_username","sftp_private_key_path","sftp_host_key","sftp_port","sftp_remote_dir"})
ERIS_SFTP_REQUIRED=("sftp_host","sftp_username","sftp_private_key_path","sftp_host_key")
_SSH_HOST_KEY_TYPES=frozenset({
    "ssh-ed25519","ssh-rsa","ecdsa-sha2-nistp256","ecdsa-sha2-nistp384","ecdsa-sha2-nistp521",
    "sk-ssh-ed25519@openssh.com","sk-ecdsa-sha2-nistp256@openssh.com",
})
_MAX_CSV_BYTES=8*1024*1024


def _day(value, label="date"):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ValueError(label+" must be YYYY-MM-DD")
    return date.fromisoformat(value)


def _us_day(value):
    try:return datetime.strptime(value,"%m/%d/%Y").date().isoformat()
    except (TypeError,ValueError):raise ValueError("Invalid provider date") from None


def _number(value,label):
    if isinstance(value,bool):raise ValueError(label+" must be finite numeric data")
    try:value=float(value)
    except (ValueError,TypeError,OverflowError):raise ValueError(label+" must be finite numeric data") from None
    if not math.isfinite(value):raise ValueError(label+" must be finite numeric data")
    return value


def _half_quantum(text):
    try:value=Decimal(str(text))
    except InvalidOperation:raise ValueError("Invalid provider precision") from None
    if not value.is_finite():raise ValueError("Invalid provider precision")
    return float(Decimal(10)**value.as_tuple().exponent)/2


def _close_reported(actual,reported,tolerance,label):
    if abs(actual-reported)>tolerance+2e-13*max(1,abs(actual),abs(reported)):
        raise ValueError("Inconsistent provider "+label)


def _vendor_modified_following(day,holidays):
    original=_day(day);adjusted=original
    business=lambda value:value.weekday()<5 and value.isoformat() not in holidays
    for _ in range(370):
        if business(adjusted):break
        adjusted+=timedelta(days=1)
    else:raise ValueError("Vendor calendar cannot adjust an accrual date")
    if adjusted.month!=original.month:
        adjusted=original
        for _ in range(370):
            if business(adjusted):break
            adjusted-=timedelta(days=1)
        else:raise ValueError("Vendor calendar cannot adjust an accrual date")
    return adjusted.isoformat()


def _rows(raw,required):
    if not isinstance(raw,str) or len(raw.encode("utf-8"))>8*1024*1024:
        raise ValueError("Provider CSV exceeds the bounded input limit")
    reader=csv.DictReader(io.StringIO(raw.lstrip("\ufeff")))
    if not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)) or not set(required)<=set(reader.fieldnames):
        raise ValueError("Unexpected provider CSV schema")
    rows=list(reader)
    if not rows or len(rows)>100000 or any(None in row or None in row.values() for row in rows):
        raise ValueError("Empty, malformed or excessive provider CSV rows")
    return rows


class _Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            self.links.extend(value for key,value in attrs if key=="href" and isinstance(value,str))


def normalize_eris(raw_files,evaluation_date,*,fetched_at,requests=None):
    evaluation_date=_day(evaluation_date).isoformat()
    if not isinstance(raw_files,dict) or set(raw_files)!=set(ERIS_KINDS):
        raise ValueError("Eris curve bundle requires all four documented CSV files")
    holidays=_rows(raw_files["Holidays"],{"Calendar","Date"})
    eris_holidays={_us_day(row["Date"]) for row in holidays if row["Calendar"]=="ERIS"}
    if not eris_holidays:raise ValueError("Eris bundle lacks its declared coupon calendar")
    base={"source_id":"eris_sofr","event_time":evaluation_date,"available_at":fetched_at,
          "available_at_basis":"snapshot_first_observed","retrieved_at":fetched_at,"currency":"USD"}
    records=[]
    quotes=_rows(raw_files["ParCouponCurve_SOFR"],{"Symbol","EvaluationDate","EffectiveDate","CashFlowAlignmentDate","MaturityDate","FairCoupon (%)","Coupon (%)","Nominal","Index"})
    symbols=set();contracts={}
    for row in quotes:
        symbol=row["Symbol"]
        if not re.fullmatch(r"SOFR\d+[DWMY]",symbol) or symbol in symbols or _us_day(row["EvaluationDate"])!=evaluation_date:
            raise ValueError("Eris par quotes have invalid identities or conflicting evaluation dates")
        symbols.add(symbol)
        rate=_number(row["FairCoupon (%)"],"par rate")/100
        if _number(row["Coupon (%)"],"fixed contract coupon")!=_number(row["FairCoupon (%)"],"fair coupon"):
            raise ValueError("Expected zero-NPV par coupon contracts, not off-market fixed coupons")
        nominal=_number(row["Nominal"],"nominal")
        start,alignment,payment=(_us_day(row[key]) for key in ("EffectiveDate","CashFlowAlignmentDate","MaturityDate"))
        end=_vendor_modified_following(alignment,eris_holidays)
        if not evaluation_date<=start<end<=payment or abs(rate)>10 or nominal<=0 or row["Index"]!="SOFRON Actual/360":
            raise ValueError("Unsupported Eris SOFR quote dates, index or numeric bounds")
        records.append({**base,"record_type":"par_quote","symbol":symbol,"start_date":start,"accrual_end_date":end,
                        "payment_date":payment,"par_rate":rate,"nominal":nominal,"index":"USD-SOFR",
                        "source_unadjusted_alignment_date":alignment,"accrual_end_adjustment":"modified_following_vendor_ERIS_calendar",
                        "source_index":row["Index"],"source_file_kind":"ParCouponCurve_SOFR"})
        contracts[symbol]={"nominal":nominal,"rate":rate,"rate_quantum":_half_quantum(row["FairCoupon (%)"])/100,
                           "start":start,"end":end,"payment":payment}
    cashflows=_rows(raw_files["CurveSwapLegAnalysis_SOFR"],{"Symbol","Fixed/Floating/Overnight","PaymentDate","Amount","Nominal","AccrualStartDate","AccrualEndDate","DayCounter","AccrualPeriod (Years)","Coupon (Decimal)","DiscountFactor","PVCF","Index","FixingDays","Spread (Bps)"})
    seen=set();legs={symbol:set() for symbol in symbols};periods={};flow_links=[]
    for row in cashflows:
        symbol,kind=row["Symbol"],row["Fixed/Floating/Overnight"]
        start,end,payment=(_us_day(row[key]) for key in ("AccrualStartDate","AccrualEndDate","PaymentDate"))
        key=(symbol,kind,start,end,payment)
        if symbol not in symbols or kind not in {"FIXED","OVERNIGHT"} or key in seen or not start<end<=payment or row["DayCounter"]!="Actual/360":
            raise ValueError("Unsupported or conflicting Eris cashflow identity/conventions")
        seen.add(key);legs[symbol].add(kind)
        df=_number(row["DiscountFactor"],"cashflow discount")
        nominal=_number(row["Nominal"],"cashflow nominal")
        if not 0<df<1e100 or nominal<=0:raise ValueError("Invalid Eris cashflow discount/nominal")
        contract=contracts[symbol]
        if nominal!=contract["nominal"]:raise ValueError("Cashflow nominal differs from its par-quote contract")
        if kind=="OVERNIGHT" and (row["Index"]!="SOFRON Actual/360" or _number(row["FixingDays"],"fixing days")!=0 or _number(row["Spread (Bps)"],"spread")!=0):
            raise ValueError("Unsupported overnight index, fixing offset or spread in the Eris bundle")
        accrual=(date.fromisoformat(end)-date.fromisoformat(start)).days/360
        rate=_number(row["Coupon (Decimal)"],"model coupon");amount=_number(row["Amount"],"model amount");pv=_number(row["PVCF"],"model present value")
        _close_reported(accrual,_number(row["AccrualPeriod (Years)"],"accrual"),_half_quantum(row["AccrualPeriod (Years)"]),"accrual fraction")
        if kind=="FIXED":
            _close_reported(rate,contract["rate"],_half_quantum(row["Coupon (Decimal)"])+contract["rate_quantum"],"fixed coupon rate")
            _close_reported(amount,nominal*contract["rate"]*accrual,_half_quantum(row["Amount"])+nominal*accrual*contract["rate_quantum"],"fixed coupon amount")
        else:
            _close_reported(amount,nominal*rate*accrual,_half_quantum(row["Amount"])+nominal*accrual*_half_quantum(row["Coupon (Decimal)"]),"overnight rate/amount")
        _close_reported(pv,(1 if kind=="FIXED" else -1)*amount*df,
                        _half_quantum(row["PVCF"])+abs(df)*_half_quantum(row["Amount"])+abs(amount)*_half_quantum(row["DiscountFactor"]),"signed cashflow PV")
        periods.setdefault((symbol,kind),[]).append((start,end,payment))
        flow_links.append((payment,df,_half_quantum(row["DiscountFactor"])))
        records.append({**base,"record_type":"cashflow","symbol":symbol,"leg_kind":kind.lower(),"start_date":start,
            "end_date":end,"payment_date":payment,"nominal":nominal,"reported_accrual":_number(row["AccrualPeriod (Years)"],"accrual"),
            "accrual":(date.fromisoformat(end)-date.fromisoformat(start)).days/360,"day_count":"ACT/360",
            "model_amount":_number(row["Amount"],"model amount"),"model_coupon_rate":_number(row["Coupon (Decimal)"],"model coupon"),
            "discount_factor":df,"model_present_value":_number(row["PVCF"],"model present value"),
            "source_index":row["Index"],"fixing_days":_number(row["FixingDays"],"fixing days") if row["FixingDays"] else None,
            "spread_bps":_number(row["Spread (Bps)"],"spread") if row["Spread (Bps)"] else None,
            "source_file_kind":"CurveSwapLegAnalysis_SOFR"})
    if any(value!={"FIXED","OVERNIGHT"} for value in legs.values()):raise ValueError("Eris quotes lack a complete pair of cashflow legs")
    for (symbol,kind),rows in periods.items():
        rows.sort();contract=contracts[symbol]
        if rows[0][0]!=contract["start"] or rows[-1][1]!=contract["end"] or rows[-1][2]!=contract["payment"] or any(a[1]!=b[0] or a[2]>=b[2] for a,b in zip(rows,rows[1:])):
            raise ValueError("Cashflow coverage/payment dates do not match the par-quote contract")
    discounts=_rows(raw_files["DiscountFactors_SOFR"],{"Date","DiscountFactor"})
    dates=set();discount_values={}
    for row in discounts:
        day=_us_day(row["Date"]);df=_number(row["DiscountFactor"],"discount factor")
        if day in dates or day<evaluation_date or not 0<df<1e100:raise ValueError("Invalid or repeated Eris daily discount factor")
        dates.add(day)
        discount_values[day]=(df,_half_quantum(row["DiscountFactor"]))
        records.append({**base,"record_type":"discount_factor","date":day,"discount_factor":df,"source_file_kind":"DiscountFactors_SOFR"})
    if not any(row["record_type"]=="discount_factor" and row["date"]==evaluation_date and row["discount_factor"]==1 for row in records):
        raise ValueError("Eris discount curve lacks its exact unit evaluation-date anchor")
    for payment,df,quantum in flow_links:
        if payment not in discount_values:raise ValueError("No daily discount factor for a provider cashflow payment")
        expected,precision=discount_values[payment]
        _close_reported(df,expected,precision+quantum,"cashflow/daily discount factor")
    known_calendars={"ERIS","FED","JOINT_FED_UK","SIFMA","UK"};holiday_keys=set()
    for row in holidays:
        day=_us_day(row["Date"]);key=(row["Calendar"],day)
        if row["Calendar"] not in known_calendars or key in holiday_keys:raise ValueError("Invalid or repeated Eris holiday")
        holiday_keys.add(key)
        records.append({**base,"record_type":"holiday","calendar_id":row["Calendar"],"date":day,"source_file_kind":"Holidays"})
    return {"source_id":"eris_sofr","records":records,"raw":raw_files,"fetched_at":fetched_at,"request":requests or {},
        "warnings":["Eris par quotes, forecast cashflows and model discount factors are vendor-derived, not executable quotes or independent observations of every daily forward.",
                    "Receipt time is availability; filename/evaluation date is not an original-publication or revision-vintage guarantee.",
                    "Vendor future holidays are projected contractual inputs, not independently confirmed future market closures."],
        "provenance":{"provider":"Eris public SOFR end-of-day files","evaluation_date":evaluation_date,"currency":"USD",
            "quote_unit":"decimal annualized par coupon","coupon_day_count":"ACT/360","floating_index":"USD-SOFR",
            "quote_count":len(quotes),"cashflow_count":len(cashflows),"discount_count":len(discounts),"holiday_count":len(holidays),
            "file_sha256":{key:hashlib.sha256(value.encode("utf-8")).hexdigest() for key,value in raw_files.items()},
            "adapter_sha256":_SOURCE_HASH,"historical_original_vintage":False}}


def _sftp_binary():
    binary=shutil.which("sftp")
    if binary:return binary
    fallback=Path(r"C:\Windows\System32\OpenSSH\sftp.exe")
    if fallback.is_file():return str(fallback)
    raise ConnectorError("OpenSSH sftp client was not found; install Windows OpenSSH Client to use authenticated Eris SFTP")


def _validate_sftp_credentials(credentials):
    if credentials is None:credentials={}
    if not isinstance(credentials,dict) or set(credentials)-ERIS_SFTP_FIELDS:
        raise ConnectorError("Eris credentials accept sftp_host, sftp_username, sftp_private_key_path, sftp_host_key, optional sftp_port and sftp_remote_dir")
    cleaned={key:value.strip() for key,value in credentials.items() if isinstance(value,str) and value.strip()}
    if not cleaned:return None
    missing=[field for field in ERIS_SFTP_REQUIRED if field not in cleaned]
    if missing:
        raise ConnectorError("Incomplete Eris SFTP configuration; configure " + ", ".join(missing) + " (registered via " + ERIS_MARKETVIEW_URL + ")")
    host=cleaned["sftp_host"].lower()
    if len(host)>253 or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+",host):
        raise ConnectorError("Eris sftp_host must be a public domain hostname")
    username=cleaned["sftp_username"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._@-]{0,127}",username):
        raise ConnectorError("Eris sftp_username contains unsupported characters")
    port_text=cleaned.get("sftp_port","22")
    if not re.fullmatch(r"\d{1,5}",port_text) or not 1<=int(port_text)<=65535:
        raise ConnectorError("Eris sftp_port must be an integer between 1 and 65535")
    port=int(port_text)
    remote_dir=cleaned.get("sftp_remote_dir",".")
    segments=remote_dir.split("/")
    if (len(remote_dir)>256 or not re.fullmatch(r"[A-Za-z0-9_./-]+",remote_dir) or ".." in segments
            or any(part.startswith("-") for part in segments)):
        raise ConnectorError("Eris sftp_remote_dir must be a safe remote path without parent traversal")
    raw_key_path=cleaned["sftp_private_key_path"]
    if raw_key_path.startswith("-") or len(raw_key_path)>1024 or any(ord(c)<32 for c in raw_key_path):
        raise ConnectorError("Eris sftp_private_key_path must be a valid local file path")
    key_path=Path(raw_key_path).expanduser()
    if key_path.is_symlink() or not key_path.is_file():
        raise ConnectorError("Eris sftp_private_key_path must point to an existing local OpenSSH private key file")
    host_key_line=_normalize_known_hosts_line(cleaned["sftp_host_key"],host,port)
    return {"host":host,"username":username,"port":port,"remote_dir":remote_dir,
            "key_path":str(key_path.resolve()),"known_hosts_line":host_key_line}


def _normalize_known_hosts_line(raw_line,host,port):
    if not isinstance(raw_line,str) or len(raw_line)>4096 or any(c in raw_line for c in ("\r","\n","\x00")):
        raise ConnectorError("Eris sftp_host_key must be a single pinned OpenSSH host public key line")
    parts=raw_line.strip().split()
    if len(parts)<2:
        raise ConnectorError("Eris sftp_host_key must include key type and base64 public key (e.g. 'ssh-ed25519 AAAA...')")
    if parts[0].startswith("@") or "*" in parts[0] or "?" in parts[0]:
        raise ConnectorError("Eris sftp_host_key cannot use wildcards or certificate directives")
    if parts[0] in _SSH_HOST_KEY_TYPES:
        key_type,key_blob=parts[0],parts[1]
    elif len(parts)>=3 and parts[1] in _SSH_HOST_KEY_TYPES:
        declared_host=parts[0].lower()
        expected_bracketed=f"[{host}]:{port}"
        if declared_host not in {host,expected_bracketed}:
            raise ConnectorError("Eris sftp_host_key hostname must match sftp_host")
        key_type,key_blob=parts[1],parts[2]
    else:
        raise ConnectorError("Unsupported Eris sftp_host_key format or SSH key type")
    try:
        decoded=base64.b64decode(key_blob.encode("ascii"),validate=True)
    except (ValueError,UnicodeEncodeError):
        raise ConnectorError("Eris sftp_host_key public key must be valid base64") from None
    if len(decoded)<16:
        raise ConnectorError("Eris sftp_host_key public key is unexpectedly short")
    host_token=host if port==22 else f"[{host}]:{port}"
    return f"{host_token} {key_type} {key_blob}\n"


def _verify_public_sftp_host(host,port):
    try:
        addresses=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    except OSError:
        raise ConnectorError("Eris SFTP host could not be resolved; check sftp_host and network access") from None
    if not addresses or any(not ipaddress.ip_address(entry[4][0]).is_global for entry in addresses):
        raise ConnectorError("Private, loopback and reserved network destinations are prohibited for Eris SFTP")


def _openssh_file_option(name, path):
    text=str(path)
    if any(c in text for c in ('"', "\r", "\n")):
        raise ConnectorError("Eris SFTP could not use a local path containing quotes or line breaks")
    # Quote only when needed. OpenSSH strips quotes inside one -o value; Windows
    # CreateProcess does not strip quotes around an argv element that has no spaces.
    if any(c.isspace() for c in text):
        text='"'+text+'"'
    return name+"="+text


def _run_sftp_batch(config,commands,*,cwd):
    sftp_bin=_sftp_binary()
    known_hosts=Path(cwd)/"known_hosts"
    batch_file=Path(cwd)/"batch.sftp"
    known_hosts.write_text(config["known_hosts_line"],encoding="ascii")
    lines=[]
    if config["remote_dir"] not in {".","/"}:
        lines.append("cd " + config["remote_dir"])
    lines.extend(commands)
    batch_file.write_text("\n".join(lines) + "\n",encoding="utf-8")
    argv=[
        sftp_bin,
        "-b",str(batch_file),
        "-i",config["key_path"],
        "-P",str(config["port"]),
        "-o","BatchMode=yes",
        "-o","StrictHostKeyChecking=yes",
        "-o","GlobalKnownHostsFile=none",
        "-o",_openssh_file_option("UserKnownHostsFile", known_hosts),
        "-o","IdentitiesOnly=yes",
        "-o","ForwardAgent=no",
        "-o","ForwardX11=no",
        "-o","ClearAllForwardings=yes",
        "-o","NumberOfPasswordPrompts=0",
        "-o","ConnectTimeout=20",
        f"{config['username']}@{config['host']}",
    ]
    try:
        completed=subprocess.run(argv,cwd=str(cwd),capture_output=True,text=True,timeout=30,shell=False)
    except subprocess.TimeoutExpired:
        raise ConnectorError("Eris SFTP request timed out; check network access and SFTP onboarding") from None
    except OSError:
        raise ConnectorError("Unable to start the local OpenSSH sftp client") from None
    if completed.returncode!=0:
        stderr=(completed.stderr or "").lower()
        if "host key verification failed" in stderr:
            raise ConnectorError("Eris SFTP host key verification failed; verify sftp_host_key matches the server")
        if "permission denied" in stderr or "authentication" in stderr:
            raise ConnectorError("Eris SFTP authentication failed; verify your registered MarketView username and SSH key")
        raise ConnectorError("Eris SFTP transfer failed; verify sftp_host, remote directory, requested date and key permissions")
    return completed.stdout or ""


def _fetch_eris_sftp(requested,config):
    _verify_public_sftp_host(config["host"],config["port"])
    started=utcnow()
    with tempfile.TemporaryDirectory(prefix="quantlab-eris-sftp-") as tempdir:
        tmp=Path(tempdir)
        if requested is None:
            listing=_run_sftp_batch(config,["ls -1"],cwd=tmp)
            dates=sorted({match.group(1) for line in listing.splitlines()
                          if (match:=re.search(r"(?:^|[\s/])Eris_(\d{8})_EOD_ParCouponCurve_SOFR\.csv(?:\s|$)",line))})
            if not dates:
                raise ConnectorError("No Eris SOFR daily bundles found in the configured SFTP directory")
            stamp=dates[-1];day=datetime.strptime(stamp,"%Y%m%d").date().isoformat()
        else:
            day=_day(requested).isoformat();stamp=day.replace("-","")
        commands=[];requests=[]
        for kind in ERIS_KINDS:
            remote_name=f"Eris_{stamp}_EOD_{kind}.csv"
            local_name=f"{kind}.csv"
            commands.append(f"get {remote_name} {local_name}")
            requests.append({"protocol":"sftp","host":config["host"],"port":config["port"],
                             "remote_dir":config["remote_dir"],"file":remote_name,"method":"SFTP_GET"})
        _run_sftp_batch(config,commands,cwd=tmp)
        raw={}
        for kind in ERIS_KINDS:
            path=tmp/f"{kind}.csv"
            if not path.is_file() or path.stat().st_size>_MAX_CSV_BYTES:
                raise ConnectorError(f"Eris SFTP file {kind} is missing or exceeds the 8 MiB bound")
            try:
                raw[kind]=path.read_text(encoding="utf-8")
            except UnicodeError:
                raise ConnectorError(f"Eris SFTP file {kind} is not valid UTF-8") from None
    result=normalize_eris(raw,day,fetched_at=utcnow(),requests={"transport":"sftp","files":requests})
    result["provenance"].update(
        provider="Eris registered SFTP SOFR end-of-day files",
        transport="sftp",
        sftp_host=config["host"],
        sftp_port=config["port"],
        sftp_remote_dir=config["remote_dir"],
        host_key_pinned=True,
        provider_download_verified=True,
        request_started_at=started,
    )
    return result


def _import_eris_bundle(params):
    requested=params.get("date")
    if requested is None:
        raise ValueError("Eris manual bundle import requires an explicit evaluation date (YYYY-MM-DD)")
    day=_day(requested).isoformat()
    files=params.get("files")
    if not isinstance(files,dict) or set(files)!=set(ERIS_KINDS):
        raise ValueError("Eris import requires files with exact keys: " + ", ".join(ERIS_KINDS))
    for kind,content in files.items():
        if not isinstance(content,str) or not content or len(content.encode("utf-8"))>_MAX_CSV_BYTES:
            raise ValueError(f"Eris imported file {kind} must be non-empty UTF-8 CSV text within 8 MiB")
    result=normalize_eris(files,day,fetched_at=utcnow(),requests={"transport":"import","method":"IMPORT","files":list(ERIS_KINDS)})
    result["provenance"].update(
        provider="Eris SOFR bundle (user-imported official CSV files)",
        transport="import",
        provider_download_verified=False,
    )
    return result


def fetch_eris(params,credentials=None):
    if not isinstance(params,dict) or set(params)-{"date","transport","mode","files"}:
        raise ValueError("Eris parameters: optional date, transport (auto|sftp|public_https), or mode=import with files")
    mode=params.get("mode","fetch")
    if mode not in {"fetch","import"}:
        raise ValueError("Eris mode must be fetch or import")
    if mode=="import":
        if "transport" in params:
            raise ValueError("Eris import does not accept transport")
        return _import_eris_bundle(params)
    if "files" in params:
        raise ValueError("files is only accepted when mode=import")
    transport=params.get("transport","auto")
    if transport not in {"auto","sftp","public_https"}:
        raise ValueError("Eris transport must be auto, sftp or public_https")
    requested=params.get("date")
    sftp_config=_validate_sftp_credentials(credentials)
    if transport=="sftp":
        if sftp_config is None:
            raise ConnectorError("Configure Eris MarketView SFTP credentials (sftp_host, sftp_username, sftp_private_key_path, sftp_host_key) in Setup before using transport=sftp")
        return _fetch_eris_sftp(requested,sftp_config)
    if transport=="auto" and sftp_config is not None:
        return _fetch_eris_sftp(requested,sftp_config)
    started=utcnow()
    try:
        if requested is None:
            page=_request(ERIS_BASE,text=True);links=_Links();links.feed(page)
            dates=sorted({match.group(1) for link in links.links if (match:=re.search(r"(?:^|/)Eris_(\d{8})_EOD_ParCouponCurve_SOFR\.csv$",link))})
            if not dates:raise ConnectorError("No Eris SOFR daily bundles found in the public directory")
            stamp=dates[-1];day=datetime.strptime(stamp,"%Y%m%d").date().isoformat()
        else:
            day=_day(requested).isoformat();stamp=day.replace("-","")
        raw={};requests=[]
        for kind in ERIS_KINDS:
            url=urljoin(ERIS_BASE,f"Eris_{stamp}_EOD_{kind}.csv")
            raw[kind]=_request(url,text=True);requests.append({"url":url,"method":"GET"})
    except ConnectorError as exc:
        message=str(exc)
        if any(code in message for code in ("HTTP 401","HTTP 403","HTTP 404","HTTP 410")):
            raise ConnectorError(
                f"{message}. Note: Eris retires anonymous public FTP/HTTPS access on 2027-01-01; configure free registered Eris MarketView SFTP credentials ({ERIS_MARKETVIEW_URL}), import the four CSVs with mode='import', or use keyless eurex_curves (currency='USD')."
            ) from None
        raise
    result=normalize_eris(raw,day,fetched_at=utcnow(),requests={"files":requests})
    result["provenance"]["transport"]="public_https"
    result["provenance"]["request_started_at"]=started
    return result


def normalize_nyfed(raw,source_id,*,fetched_at,request):
    if source_id not in {"nyfed_sofr_fixings","nyfed_sofr_index"}:raise ValueError("Unknown official SOFR source")
    body=json.loads(raw)
    if not isinstance(body,dict) or not isinstance(body.get("refRates"),list):
        raise ValueError("Unexpected official SOFR response schema")
    if not body["refRates"]:
        raise ConnectorError("NY Fed returned no official SOFR observations for the requested date range (weekends and market holidays have no fixing)")
    if len(body["refRates"])>5000:
        raise ValueError("Unexpected official SOFR response schema")
    rows=[];dates=set();is_fixing=source_id=="nyfed_sofr_fixings"
    for item in body["refRates"]:
        day=_day(item.get("effectiveDate")).isoformat()
        if day in dates or item.get("type")!=("SOFR" if is_fixing else "SOFRAI"):raise ValueError("Repeated or unsupported official SOFR observations")
        dates.add(day)
        row={"source_id":source_id,"record_type":"fixing" if is_fixing else "sofr_index","fixing_date":day,
             "event_time":day,"available_at":fetched_at,"available_at_basis":"conservative_snapshot_receipt",
             "retrieved_at":fetched_at,"source_reference":request["url"],"source_verified":True,
             "verification_basis":"official HTTPS response schema and receipt; original publication vintage not established",
             "revision_indicator":item.get("revisionIndicator"),"provider_fields":item}
        if is_fixing:
            value=_number(item.get("percentRate"),"SOFR rate")/100
            if abs(value)>10:raise ValueError("SOFR rate outside supported range")
            row.update(index="USD-SOFR",tenor="ON",value=value,unit="decimal annualized ACT/360 overnight rate")
        else:
            value=_number(item.get("index"),"SOFR index")
            if value<=0:raise ValueError("SOFR index must be positive")
            row.update(index="USD-SOFR-INDEX",value=value,unit="cumulative compounded index")
            for field in ("average30day","average90day","average180day"):
                row[field]=_number(item.get(field),field)/100
        rows.append(row)
    return {"source_id":source_id,"records":rows,"raw":raw,"fetched_at":fetched_at,"request":request,
        "warnings":["Current historical API responses can include revisions. Effective dates and scheduled 08:00 ET publication are not evidence of actual original availability.",
                    "Only this observed receipt is asserted available. Earlier historical as-of valuation requires a retained contemporaneous vintage.",
                    "Realized SOFR fixings/indices are not OIS term quotes or a projection curve."],
        "provenance":{"provider":"Federal Reserve Bank of New York","adapter_sha256":_SOURCE_HASH,"original_vintage":False,
                      "availability_basis":"first observed snapshot receipt","rate_conversion":"percent/100" if is_fixing else "index unscaled; average percentages/100"}}


def fetch_nyfed(source_id,params):
    if source_id not in {"nyfed_sofr_fixings","nyfed_sofr_index"}:raise ValueError("Unknown official SOFR source")
    if not isinstance(params,dict) or set(params)-{"start_date","end_date"}:raise ValueError("SOFR parameters: start_date and end_date")
    end=_day(params.get("end_date",date.today().isoformat()),"end_date")
    start=_day(params.get("start_date",(end-timedelta(days=365)).isoformat()),"start_date")
    if start<date(2018,4,2) or end<start or (end-start).days>3660:raise ValueError("Choose an increasing SOFR range from 2018-04-02, at most ten years")
    kind="sofr" if source_id=="nyfed_sofr_fixings" else "sofrai"
    url=NYFED_BASE+kind+"/search.json";query={"startDate":start.isoformat(),"endDate":end.isoformat()}
    raw=_request(url,query,text=True)
    result=normalize_nyfed(raw,source_id,fetched_at=utcnow(),request={"url":url,"params":query,"method":"GET"})
    if any(not start.isoformat()<=row["fixing_date"]<=end.isoformat() for row in result["records"]):
        raise ValueError("Official SOFR response returned observations outside the requested range")
    return result


def fetch(source_id,params=None,credentials=None):
    if source_id=="eris_sofr":return fetch_eris(params or {},credentials)
    if source_id in {"nyfed_sofr_fixings","nyfed_sofr_index"}:return fetch_nyfed(source_id,params or {})
    raise ValueError("Unknown rates provider")
