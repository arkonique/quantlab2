"""Official filing/issuer documents and bounded built-in text extraction."""
import base64
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import threading
import time
from urllib import error, parse, request

from .connectors import ConnectorError, _NoRedirect, _PublicHTTPSHandler, _request, _safe_public_url
from .free_market_data import _sec_headers
from .store import canonical, digest, utcnow

SCHEMA = "quantlab2.document.v1"
EXTRACTION = "quantlab2.document-extraction.v1"
MAX_DOCUMENT = 16 * 1024 * 1024
MAX_TEXT = 8 * 1024 * 1024
MAX_PAGES = 100
SOURCE_IDS = frozenset({"sec_archive", "issuer_ir"})
_sec_lock = threading.Lock()
_sec_last = 0.


def _keys(value, allowed):
    if not isinstance(value, dict) or set(value) - allowed:
        raise ConnectorError("Unsupported document request fields")


def _integer(value, label, lower=1, upper=100):
    if type(value) is not int or not lower <= value <= upper:
        raise ConnectorError(label + " must be an integer from " + str(lower) + " to " + str(upper))
    return value


def _instant(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp.astimezone(timezone.utc).isoformat() if stamp.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def _pace_sec():
    global _sec_last
    with _sec_lock:
        wait = .12 - (time.monotonic() - _sec_last)
        if wait > 0:
            time.sleep(wait)
        _sec_last = time.monotonic()


def _sec_json(url, headers):
    _pace_sec()
    return _request(url, headers=headers, retry_429=False)


def _download(url, headers=None, *, sec=False):
    if sec:
        _pace_sec()
    else:
        _safe_public_url(url)
    opener = request.build_opener(request.ProxyHandler({}), _PublicHTTPSHandler(), _NoRedirect())
    values = {"User-Agent":"QuantLab2 document-research", "Accept":"text/html,text/plain,application/pdf", "Accept-Encoding":"identity", **(headers or {})}
    try:
        with opener.open(request.Request(url, headers=values), timeout=30) as response:
            size = response.headers.get("Content-Length")
            if size is not None and (not size.isascii() or not size.isdecimal() or int(size) > MAX_DOCUMENT):
                raise ConnectorError("Document exceeds 16 MiB or has an invalid byte length")
            data = response.read(MAX_DOCUMENT + 1)
            content_type = response.headers.get("Content-Type", "application/octet-stream")
        if not data or len(data) > MAX_DOCUMENT:
            raise ConnectorError("Document must contain 1 byte to 16 MiB")
        return data, content_type
    except error.HTTPError as exc:
        code = exc.code; exc.close()
        raise ConnectorError("Document provider returned HTTP " + str(code) + "; no redirect or access bypass was attempted") from None
    except (error.URLError, OSError, TimeoutError):
        raise ConnectorError("Document provider could not be reached") from None


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.stack = [], []
        self.nodes = 0

    def handle_starttag(self, tag, attrs):
        self.nodes += 1
        if self.nodes > 200000 or len(self.stack) >= 256:
            raise ConnectorError("HTML exceeds its element/depth extraction bound")
        attrs = dict(attrs)
        hidden = bool(self.stack and self.stack[-1][1]) or tag in {"script","style","head","noscript","svg","ix:hidden"} or "hidden" in attrs or attrs.get("aria-hidden", "").lower() == "true" or bool(re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", attrs.get("style", ""), re.I))
        if not hidden:
            if tag in {"p","div","li","tr","h1","h2","h3","h4","h5","h6","br","table"}: self.parts.append("\n")
            elif tag in {"td","th"}: self.parts.append("\t")
        if tag not in {"br","hr","img","meta","link","input","source","area","base","wbr","embed","param","col"}:
            self.stack.append((tag, hidden))

    def handle_endtag(self, tag):
        self.nodes += 1
        if self.nodes > 200000:
            raise ConnectorError("HTML exceeds its element extraction bound")
        hidden = bool(self.stack and self.stack[-1][1])
        for index in range(len(self.stack)-1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break
        if not hidden and tag in {"p","div","li","tr","h1","h2","h3","h4","h5","h6","table"}: self.parts.append("\n")

    def handle_data(self, data):
        if not self.stack or not self.stack[-1][1]: self.parts.append(data)


def _decode(data, content_type):
    match = re.search(r"charset\s*=\s*[\"']?([A-Za-z0-9_-]+)", content_type, re.I)
    encoding = match.group(1).lower() if match else "utf-8-sig"
    if encoding not in {"utf-8","utf8","utf-8-sig","windows-1252","cp1252","iso-8859-1","latin1","us-ascii","ascii"}:
        raise ConnectorError("Document declares an unsupported text encoding")
    try: return data.decode(encoding), encoding
    except UnicodeError: raise ConnectorError("Document does not match its declared text encoding") from None


def _text(data, media):
    content, encoding = _decode(data, media)
    if "\x00" in content:
        raise ConnectorError("Text documents must not contain NUL bytes")
    if "html" in media or re.search(r"<\s*(?:html|body|!doctype\s+html|sec-document)\b", content[:2000], re.I):
        parser = _HTMLText(); parser.feed(content); parser.close()
        content = "".join(parser.parts)
    content = "\n".join(re.sub(r"[ \r\f\v]+", " ", line).strip() for line in content.splitlines())
    content = re.sub(r"\n{3,}", "\n\n", content).strip()
    if len(content.encode("utf-8")) > MAX_TEXT:
        raise ConnectorError("Extracted document text exceeds 8 MiB")
    return content, encoding


def _chunks(text, context):
    rows = []
    for start in range(0, len(text), 32000):
        value = text[start:start+32000]
        rows.append({**context, "record_type":"document_text", "section_index":len(rows)+1, "page":None,
                     "text":value, "text_sha256":hashlib.sha256(value.encode()).hexdigest(), "char_start":start, "char_end":start+len(value),
                     "spans":[{"start":0,"end":len(value),"kind":"text_chunk"}], "offset_scope":"Unicode offsets into extracted text, not source bytes/layout"})
    return rows


def _asset_receipt(source, url, data, media, context, raw_metadata, params):
    stamp = utcnow()
    checksum = hashlib.sha256(data).hexdigest()
    kind = "pdf" if data.startswith(b"%PDF-") else "html" if "html" in media.lower() or parse.urlsplit(url).path.lower().endswith((".htm",".html")) else "text"
    actual_media = "application/pdf" if kind == "pdf" else "text/html" if kind == "html" else "text/plain"
    if kind != "pdf" and media.split(";",1)[0].lower() not in {"text/html","text/plain","application/xhtml+xml","application/octet-stream"}:
        raise ConnectorError("Document must be PDF, HTML or plain text; active/unknown formats are not accepted")
    context = {**context, "url":url, "document_sha256":checksum, "available_at":stamp, "retrieved_at":stamp, "known_from":stamp,
               "availability_basis":"observed_document_at_retrieval", "source_id":source}
    if "document_id" not in context: context["document_id"] = "document:" + checksum
    if kind == "pdf":
        records = [{**context,"record_type":"document_asset","text":None,"extraction_status":"PDF text extraction requires the explicit built-in extraction operation"}]
        encoding = None
    else:
        text, encoding = _text(data, media)
        records = _chunks(text, context) or [{**context,"record_type":"document_text","text":"","text_sha256":hashlib.sha256(b"").hexdigest(),"extraction_status":"no_visible_text"}]
    filename = "document." + {"pdf":"pdf","html":"html","text":"txt"}[kind]
    raw = {"schema":SCHEMA,"asset_base64":base64.b64encode(data).decode("ascii"),"asset_sha256":checksum,"bytes":len(data),
           "media_type":actual_media,"filename":filename,"document":context,"source_metadata":raw_metadata}
    return {"source_id":source,"fetched_at":stamp,"records":records,"raw":raw,"request":{"url":url,"params":params,"method":"GET"},
        "warnings":["Current document bytes are retained exactly. Filed/report-period dates and SEC acceptance are distinct from observed text availability at retrieval.",
                    "HTML extraction preserves visible text and table separators, not a fully typed financial-statement model. Use sec_companyfacts for accession/unit/fiscal fact records.",
                    "Digital PDF text requires built-in extraction in the isolated runtime; scanned-only pages need separate OCR and remain explicitly empty."],
        "provenance":{"schema_validated":True,"provider_origin_verified":True,"document_sha256":checksum,"text_encoding":encoding,
                      "source_identity_scope":"SEC accession/CIK verified" if source=="sec_archive" else "User-selected public issuer URL; issuer ownership is not inferred",
                      "historical_text_version_clock":"unknown; accepted/filed clocks retained separately",
                      "module_hashes":{"document_data.py":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}


def _sec(params, credentials):
    _keys(params,{"mode","cik","accession","forms","filename","submissions_file","limit"})
    _keys(credentials,{"user_agent"})
    headers = _sec_headers(credentials)
    mode = params.get("mode")
    if mode not in {"filings","filing_text","document"}: raise ConnectorError("Select filings, filing_text or document")
    cik = str(params.get("cik", ""))
    if not re.fullmatch(r"[0-9]{1,10}", cik): raise ConnectorError("Select the issuer CIK")
    cik = cik.zfill(10)
    accession = params.get("accession")
    if accession is not None and (not isinstance(accession,str) or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}",accession)):
        raise ConnectorError("accession must use the SEC 10-2-6 hyphenated format")
    forms = params.get("forms")
    if forms is not None and (not isinstance(forms,list) or not 1<=len(forms)<=20 or any(not isinstance(form,str) or not re.fullmatch(r"[A-Z0-9 -]{1,25}(?:/A)?",form) for form in forms)):
        raise ConnectorError("forms must select literal SEC filing form names")
    limit = _integer(params.get("limit",20),"limit")
    source_url = "https://data.sec.gov/submissions/CIK"+cik+".json"
    current = _sec_json(source_url,headers)
    if not isinstance(current,dict) or str(current.get("cik","")).zfill(10)!=cik or not isinstance(current.get("filings"),dict):
        raise ConnectorError("SEC submissions issuer/schema mismatch")
    filings = current["filings"].get("recent")
    histories = current["filings"].get("files",[])
    if not isinstance(histories,list): raise ConnectorError("SEC historical submissions references are invalid")
    shard = None
    if "submissions_file" in params:
        shard = params["submissions_file"]
        if not isinstance(shard,str) or not re.fullmatch(r"CIK[0-9]{10}-submissions-[0-9]{3}\.json",shard) or shard not in {row.get("name") for row in histories if isinstance(row,dict)}:
            raise ConnectorError("Select an exact historical submissions filename listed by this issuer")
        filings = _sec_json("https://data.sec.gov/submissions/"+shard,headers)
    required = {"accessionNumber","filingDate","form","primaryDocument"}
    if not isinstance(filings,dict) or not required<=set(filings) or not all(isinstance(filings[name],list) for name in required):
        raise ConnectorError("SEC filing arrays are invalid")
    size = len(filings["accessionNumber"])
    if size>5000 or any(not isinstance(value,list) or len(value)!=size for value in filings.values()):
        raise ConnectorError("SEC filing arrays must align and contain at most 5,000 entries")
    rows = []
    for index in range(size):
        values = {key:value[index] for key,value in filings.items()}
        if accession is not None and values["accessionNumber"]!=accession or forms is not None and values["form"] not in forms: continue
        row = {"cik":cik,"accession":values["accessionNumber"],"form":values["form"],"filed_date":values["filingDate"],
               "accepted_at":_instant(values.get("acceptanceDateTime")),"acceptance_reported":values.get("acceptanceDateTime"),
               "report_period":values.get("reportDate"),"primary_document":values["primaryDocument"],"title":values.get("primaryDocDescription") or values["primaryDocument"],
               "is_amendment":str(values["form"]).endswith("/A"),"is_xbrl":values.get("isXBRL"),"is_inline_xbrl":values.get("isInlineXBRL"),
               "items":values.get("items"),"current_issuer_name":current.get("name"),"issuer_name_basis":"current submissions metadata, not historical security aliases",
               "event_time":_instant(values.get("acceptanceDateTime")),"financial_unit":None,"fiscal_period":None,"related_facts_source_id":"sec_companyfacts"}
        rows.append(row)
    if mode=="filings":
        stamp = utcnow()
        records=[{**row,"record_type":"filing_reference","available_at":stamp,"known_from":stamp,"retrieved_at":stamp,"source_id":"sec_archive"} for row in rows[:limit]]
        return {"source_id":"sec_archive","fetched_at":stamp,"records":records,"raw":{"submissions":current,"selected_history":filings if shard else None},
                "request":{"url":source_url,"params":params,"method":"GET"},"warnings":["Filing metadata is not full document text. Explicit historical shards are available only by their issuer-listed name; no unbounded history sweep.","Acceptance, filed date and report period stay separate. Current issuer names do not establish historical ownership/security mappings."],
                "provenance":{"schema_validated":True,"validated_empty_response":not records,"historical_files":histories,"matching_filings":len(rows),"output_truncated":len(rows)>limit,"module_hashes":{"document_data.py":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}}
    if not rows: raise ConnectorError("No selected filing is present; choose an exact accession or listed historical submissions file")
    selected=rows[0]
    acc=selected["accession"]
    if not isinstance(acc,str) or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}",acc): raise ConnectorError("SEC returned an invalid accession")
    folder="https://www.sec.gov/Archives/edgar/data/"+str(int(cik))+"/"+acc.replace("-","")+"/"
    index=_sec_json(folder+"index.json",headers)
    items=index.get("directory",{}).get("item") if isinstance(index,dict) else None
    if not isinstance(items,list) or len(items)>10000: raise ConnectorError("SEC accession directory is invalid")
    filename=params.get("filename",selected["primary_document"])
    if not isinstance(filename,str) or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,199}\.(?:htm|html|txt|pdf)",filename,re.I) or filename not in {item.get("name") for item in items if isinstance(item,dict)}:
        raise ConnectorError("Select an HTML/text/PDF filename in this exact SEC accession directory")
    data,media=_download(folder+filename,headers,sec=True)
    if re.search(r"<title[^>]*>\s*sec\.gov\s*\|\s*(?:your request originates|request rate threshold exceeded|page not found)",data[:20000].decode("ascii","ignore"),re.I):
        raise ConnectorError("SEC returned an access/error page rather than the selected filing document")
    context={**selected,"document_id":"sec:"+cik+":"+acc+":"+filename,"filename_reported":filename}
    return _asset_receipt("sec_archive",folder+filename,data,media,context,{"filing":selected,"submissions_file":shard,"directory":index},params)


def fetch(source_id, params=None, credentials=None):
    params={} if params is None else params
    credentials={} if credentials is None else credentials
    if source_id=="sec_archive": return _sec(params,credentials)
    if source_id!="issuer_ir": raise ConnectorError("Choose an implemented document source")
    _keys(params,{"mode","url","title"});_keys(credentials,set())
    if params.get("mode")!="document": raise ConnectorError("Issuer document mode must be document")
    url=params.get("url")
    if not isinstance(url,str): raise ConnectorError("Choose a permitted public HTTPS document URL")
    parsed=parse.urlsplit(url)
    if parsed.query or parsed.fragment: raise ConnectorError("Document URLs must not contain query tokens or fragments")
    _safe_public_url(url)
    title=params.get("title","Issuer document")
    if not isinstance(title,str) or not 1<=len(title)<=300: raise ConnectorError("Document title must contain 1–300 characters")
    data,media=_download(url)
    return _asset_receipt(source_id,url,data,media,{"title":title,"event_time":None,"accepted_at":None,"filed_date":None,"report_period":None,"cik":None,"accession":None},None,params)


def asset(store, identifier):
    if not isinstance(identifier,str) or not re.fullmatch(r"[0-9a-f]{32}",identifier): raise ValueError("Select an exact saved document dataset ID")
    snapshot=store.dataset_raw(identifier);metadata,raw=snapshot["dataset"],snapshot["raw"]
    if metadata["source_id"] in {"research_file","public_file"}:
        from .research_files import get
        info,data=get(store,identifier)
        if info["format"] not in {"pdf","text"}: raise ValueError("Select a PDF, UTF-8 text or HTML file/document")
        return {**info,"document_id":"file:"+identifier,"title":info["filename"]},data
    if metadata["source_id"] not in SOURCE_IDS or not isinstance(raw,dict) or raw.get("schema")!=SCHEMA:
        raise ValueError("Select a retained SEC/issuer document or imported PDF/text file")
    try:
        if not isinstance(raw["asset_base64"],str) or len(raw["asset_base64"])>(MAX_DOCUMENT+2)//3*4: raise ValueError()
        data=base64.b64decode(raw["asset_base64"],validate=True)
        if not 1<=len(data)<=MAX_DOCUMENT or len(data)!=raw["bytes"] or hashlib.sha256(data).hexdigest()!=raw["asset_sha256"] or metadata.get("provenance",{}).get("document_sha256")!=raw["asset_sha256"] or raw["document"].get("document_sha256")!=raw["asset_sha256"]:
            raise ValueError()
    except (ValueError,KeyError,TypeError): raise RuntimeError("Retained document asset integrity failure") from None
    return {**raw["document"],"filename":raw["filename"],"media_type":raw["media_type"],"bytes":len(data),"sha256":raw["asset_sha256"]},data


PDF_SCRIPT = r'''import hashlib,json,re
from pathlib import Path
import pypdf
params=json.loads(Path('/data/input.json').read_text())
manifest=json.loads(Path('/data/manifest.json').read_text())
assert len(manifest['assets'])==1,'Select exactly one retained PDF'
data=Path(manifest['assets'][0]['path']).read_bytes()
assert hashlib.sha256(data).hexdigest()==params['document_sha256'],'PDF byte identity mismatch'
reader=pypdf.PdfReader(manifest['assets'][0]['path'],strict=True)
assert not reader.is_encrypted,'Encrypted PDFs are not accepted by built-in extraction'
count=len(reader.pages)
assert 1<=count<=2000,'PDF page count must be 1 to 2000'
start=params['start_page'];maximum=params['max_pages']
assert 1<=start<=count,'Start page is outside the document'
rows=[];total=0
for index in range(start-1,min(count,start-1+maximum)):
    page=reader.pages[index]
    content=page.get_contents()
    assert content is None or len(content.get_data())<=16777216,'PDF page content stream exceeds 16 MiB'
    text=page.extract_text() or ''
    encoded=text.encode('utf-8');total+=len(encoded)
    assert len(encoded)<=524288 and total<=8388608,'PDF extracted text exceeds its page/total bound'
    spans=[];seen=0
    for match in re.finditer(r'[^\n]+',text):
        seen+=1
        if len(spans)<2000:
            spans.append({'start':match.start(),'end':match.end(),'kind':'extracted_line'})
    row={**params['context'],'record_type':'document_text','source_id':'document_text',
         'document_id':params['context']['document_id']+':page:'+str(index+1),
         'original_document_id':params['context']['document_id'],'page':index+1,'total_pages':count,
         'text':text,'text_sha256':hashlib.sha256(encoded).hexdigest(),'char_start':0,'char_end':len(text),
         'spans':spans,'spans_truncated':seen>len(spans),'extraction_status':'text_extracted' if text.strip() else 'no_embedded_text',
         'offset_scope':'Unicode offsets into extracted page text; not PDF byte offsets or guaranteed physical layout'}
    rows.append(row)
output={'schema':'quantlab2.document-extraction.v1','parser':'pypdf','parser_version':pypdf.__version__,
        'document_sha256':params['document_sha256'],'start_page':start,'max_pages':maximum,'total_pages':count,
        'selected_pages':len(rows),'output_truncated':start-1+len(rows)<count,'records':rows}
Path('/outputs/document-text.json').write_text(json.dumps(output,ensure_ascii=False,sort_keys=True,separators=(',',':')),encoding='utf-8')
print(json.dumps({'pages_extracted':len(rows),'text_bytes':total,'parser_version':pypdf.__version__},sort_keys=True))
'''

CONTEXT_FIELDS = ("document_id","title","url","document_sha256","cik","accession","form","is_amendment","accepted_at","acceptance_reported",
                  "filed_date","report_period","financial_unit","fiscal_period","related_facts_source_id","filename_reported",
                  "event_time","event_time_precision","event_time_label","available_at","known_from","retrieved_at","availability_basis")


def _context(info, parent_records):
    row = parent_records[0] if parent_records else {}
    context = {key: info.get(key, row.get(key)) for key in CONTEXT_FIELDS if key in info or key in row}
    context["document_id"] = info["document_id"]
    context["document_sha256"] = info["sha256"]
    for field in ("available_at","known_from","retrieved_at","accepted_at"):
        value = context.get(field)
        if value is not None and _instant(value) is None:
            raise RuntimeError("Parent document has an invalid qualified source clock")
    context.setdefault("available_at",None)
    context.setdefault("event_time",None)
    return context


def _validate_output(output, context, checksum):
    if not isinstance(output,dict) or output.get("schema")!=EXTRACTION or output.get("document_sha256")!=checksum or not isinstance(output.get("records"),list) or not 1<=len(output["records"])<=2000:
        raise RuntimeError("Document extraction output schema/identity failure")
    if any(not isinstance(row,dict) for row in output["records"]):
        raise RuntimeError("Document extraction records must be objects")
    total = 0
    pdf = output.get("parser") == "pypdf"
    if pdf:
        if (type(output.get("total_pages")) is not int or not 1<=output["total_pages"]<=2000
                or type(output.get("start_page")) is not int or type(output.get("max_pages")) is not int
                or not 1<=output["start_page"]<=output["total_pages"] or not 1<=output["max_pages"]<=MAX_PAGES):
            raise RuntimeError("PDF extraction page controls are invalid")
        pages=list(range(output["start_page"],min(output["total_pages"]+1,output["start_page"]+output["max_pages"])))
        if [row.get("page") for row in output["records"]]!=pages or output.get("selected_pages")!=len(pages) or output.get("output_truncated")!=(pages[-1]<output["total_pages"]):
            raise RuntimeError("PDF extraction page identities are inconsistent")
    for row in output["records"]:
        if not isinstance(row,dict) or not isinstance(row.get("text"),str) or len(row["text"].encode())>524288 or row.get("text_sha256")!=hashlib.sha256(row["text"].encode()).hexdigest():
            raise RuntimeError("Document extracted text integrity failure")
        total += len(row["text"].encode())
        if total>MAX_TEXT or row.get("document_sha256")!=checksum or row.get("source_id")!="document_text":
            raise RuntimeError("Document extracted text bounds/source failure")
        for key,value in context.items():
            if key!="document_id" and row.get(key)!=value:
                raise RuntimeError("Document extraction changed inherited source metadata or clocks")
        expected_id=context["document_id"]+":page:"+str(row["page"]) if pdf else context["document_id"]
        if row.get("document_id")!=expected_id or pdf and row.get("original_document_id")!=context["document_id"]:
            raise RuntimeError("Document extracted page identity is invalid")
        if row.get("char_start") is None or type(row["char_start"]) is not int or type(row.get("char_end")) is not int or row["char_end"]-row["char_start"]!=len(row["text"]):
            raise RuntimeError("Document text offsets are invalid")
        spans=row.get("spans")
        if not isinstance(spans,list) or len(spans)>2000:
            raise RuntimeError("Document text spans exceed their bound")
        for span in spans:
            if not isinstance(span,dict) or type(span.get("start")) is not int or type(span.get("end")) is not int or not 0<=span["start"]<=span["end"]<=len(row["text"]):
                raise RuntimeError("Document text span is outside the extracted text")


def extract(store, body):
    if not isinstance(body,dict) or set(body)-{"dataset_id","start_page","max_pages"} or "dataset_id" not in body:
        raise ValueError("Extract a saved document using dataset_id and optional start_page/max_pages")
    start=_integer(body.get("start_page",1),"start_page",upper=2000)
    maximum=_integer(body.get("max_pages",100),"max_pages",upper=MAX_PAGES)
    info,data=asset(store,body["dataset_id"])
    snapshot=store.dataset(body["dataset_id"]);parent=snapshot["dataset"]
    identity={key:parent[key] for key in ("id","source_id","raw_hash","records_hash")}
    identity["metadata_hash"]=digest(parent)
    context=_context(info,snapshot["records"])
    script=None;produced=None
    if info["media_type"]=="application/pdf":
        from . import research_scripts
        script=research_scripts.run(store,{"name":"Built-in digital PDF text extraction","language":"python","code":PDF_SCRIPT,
            "inputs":{"document_sha256":info["sha256"],"context":context,"start_page":start,"max_pages":maximum},
            "dataset_ids":[parent["id"]],"asset_selections":[{"dataset_id":parent["id"],"name":"document.pdf"}],"timeout_seconds":120})
        if script["status"]!="succeeded":
            raise RuntimeError("PDF extraction failed; inspect retained research run "+script["id"]+". No host fallback or OCR was attempted.")
        produced=next((item for item in script["artifacts"] if item["name"]=="document-text.json"),None)
        if produced is None: raise RuntimeError("PDF extraction did not retain its expected text output")
        item,payload=research_scripts.artifact(store,script["id"],produced["id"])
        if len(payload)>16*1024*1024: raise RuntimeError("PDF text output exceeds 16 MiB")
        output=json.loads(payload)
    else:
        if start!=1: raise ValueError("HTML/plain text extraction uses start_page=1; it has no inferred physical pages")
        text,encoding=_text(data,info["media_type"])
        rows=_chunks(text,{**context,"source_id":"document_text"}) or [{**context,"source_id":"document_text","record_type":"document_text","page":None,"text":"","text_sha256":hashlib.sha256(b"").hexdigest(),"char_start":0,"char_end":0,"spans":[],"extraction_status":"no_visible_text"}]
        output={"schema":EXTRACTION,"parser":"stdlib_html_or_text","parser_version":"1","document_sha256":info["sha256"],
                "text_encoding":encoding,"start_page":1,"max_pages":maximum,"total_pages":None,"selected_pages":None,"output_truncated":False,"records":rows}
    _validate_output(output,context,info["sha256"])
    details={"schema":EXTRACTION,"parent":identity,"controls":{"start_page":start,"max_pages":maximum},"document_sha256":info["sha256"],
             "records_hash":digest(output["records"]),"output_hash":digest(output),"parser":output["parser"],"parser_version":output["parser_version"],
             "total_pages":output["total_pages"],"selected_pages":output["selected_pages"],"output_truncated":output["output_truncated"],
             "code_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"context":context,"script_id":script["id"] if script else None}
    provenance={"document_extraction":details}
    if script:
        provenance.update(producer_script_id=script["id"],producer_receipt_hash=script["receipt_hash"],producer_artifact_id=produced["id"],producer_artifact_sha256=produced["sha256"])
        details.update(script_receipt_hash=script["receipt_hash"],artifact_id=produced["id"],artifact_sha256=produced["sha256"])
    details["receipt_hash"]=digest(details)
    raw={"schema":EXTRACTION,"extraction":details,"output":output,"extractor_source":Path(__file__).read_bytes().decode("utf-8")}
    metadata=store.save_dataset({"source_id":"document_text","raw":raw,"records":output["records"],"simulated":parent.get("simulated",False),
        "provenance":provenance,"warnings":["Built-in text extraction, not audited financial statement interpretation. Page/text offsets refer to extracted Unicode text.",
            "Inherited source clocks are retained. No source publication time is inferred from extraction time.","PDF pages without embedded text remain empty; OCR is not included."]},name=info.get("title",info["filename"])+" · text")
    return {"dataset":metadata,"records":output["records"],"script_id":details["script_id"],"extraction":details}


def get_extraction(store, identifier):
    snapshot=store.dataset_raw(identifier);metadata,raw=snapshot["dataset"],snapshot["raw"]
    if metadata["source_id"]!="document_text" or not isinstance(raw,dict) or raw.get("schema")!=EXTRACTION:
        raise ValueError("Select a built-in extracted document dataset")
    details=raw.get("extraction")
    if not isinstance(details,dict) or digest({key:value for key,value in details.items() if key!="receipt_hash"})!=details.get("receipt_hash") or metadata.get("provenance",{}).get("document_extraction")!=details:
        raise RuntimeError("Document extraction receipt integrity failure")
    if not isinstance(raw.get("extractor_source"),str) or hashlib.sha256(raw["extractor_source"].encode()).hexdigest()!=details["code_sha256"]:
        raise RuntimeError("Document extraction implementation evidence integrity failure")
    parent=store.dataset(details["parent"]["id"])["dataset"]
    for key in ("id","source_id","raw_hash","records_hash"):
        if parent[key]!=details["parent"][key]: raise RuntimeError("Document extraction parent identity changed")
    if digest(parent)!=details["parent"]["metadata_hash"]: raise RuntimeError("Document extraction parent metadata changed")
    info,data=asset(store,parent["id"])
    if info["sha256"]!=details["document_sha256"]: raise RuntimeError("Document extraction original bytes changed")
    if details["context"]!=_context(info,store.dataset(parent["id"])["records"]):
        raise RuntimeError("Document extraction source clocks/context changed")
    output=raw["output"]
    _validate_output(output,details["context"],details["document_sha256"])
    records=store.dataset(identifier)["records"]
    if digest(output)!=details["output_hash"] or digest(records)!=details["records_hash"] or records!=output["records"]:
        raise RuntimeError("Document extraction output records changed")
    if details.get("script_id"):
        from .research_scripts import load_receipt, artifact
        script=load_receipt(store,details["script_id"])
        item,payload=artifact(store,script["id"],details["artifact_id"])
        if script["receipt_hash"]!=details["script_receipt_hash"] or item["sha256"]!=details["artifact_sha256"] or json.loads(payload)!=output:
            raise RuntimeError("Document extraction producer evidence changed")
        expected={"producer_script_id":script["id"],"producer_receipt_hash":script["receipt_hash"],"producer_artifact_id":item["id"],"producer_artifact_sha256":item["sha256"]}
        if any(metadata["provenance"].get(key)!=value for key,value in expected.items()):
            raise RuntimeError("Document extraction producer references changed")
    return {"dataset":metadata,"records":records,"extraction":details}


def reproduce(store, identifier):
    original=get_extraction(store,identifier)
    details=original["extraction"]
    evidence={"original_dataset_id":identifier,"original_extraction_receipt_hash":details["receipt_hash"],
              "parent":details["parent"],"document_sha256":details["document_sha256"],"provider_requests":0}
    if details.get("script_id"):
        from . import research_scripts
        replay=research_scripts.reproduce(store,details["script_id"])
        script=replay["receipt"]
        produced=[item for item in script.get("artifacts",[]) if item["name"]=="document-text.json"]
        output_match=records_match=False
        if script.get("status")=="succeeded" and len(produced)==1:
            item,payload=research_scripts.artifact(store,script["id"],produced[0]["id"])
            output=json.loads(payload)
            _validate_output(output,details["context"],details["document_sha256"])
            output_match=digest(output)==details["output_hash"] and item["sha256"]==details["artifact_sha256"]
            records_match=digest(output["records"])==details["records_hash"]
        evidence.update(rerun_script_id=script["id"],runtime_sha256=script.get("runtime_sha256"),
                        image_id=script.get("image_id"),recipe=script.get("recipe"),script_replay_matches=replay["matches"])
        matches=replay["matches"] and output_match and records_match
    else:
        if hashlib.sha256(Path(__file__).read_bytes()).hexdigest()!=details["code_sha256"]:
            raise RuntimeError("Document extraction implementation changed; restore the original application to reproduce HTML/plain text")
        rerun=extract(store,{"dataset_id":details["parent"]["id"],**details["controls"]})
        output_match=rerun["extraction"]["output_hash"]==details["output_hash"]
        records_match=rerun["extraction"]["records_hash"]==details["records_hash"]
        evidence.update(rerun_dataset_id=rerun["dataset"]["id"],rerun_extraction_receipt_hash=rerun["extraction"]["receipt_hash"],
                        code_sha256=details["code_sha256"])
        matches=output_match and records_match
    return {"id":identifier,"matches":matches,"outputs_match":output_match,"records_match":records_match,
            "provider_requests":0,"evidence":evidence}
