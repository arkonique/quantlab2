"""Archive bounded official event evidence for historical identity regressions.

These three documents establish specific facts, not market-wide coverage.
Fetching is explicit; subsequent runs validate immutable saved copies offline.
"""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from quantlab.connectors import _request
from quantlab.store import Store,digest,utcnow

DOCUMENTS={
    "nasdaq-meta-change-2022":{
        "authority_id":"nasdaq","url":"https://m.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125",
        "checks":[r"Current Symbol:\s*FB\b",r"New Symbol:\s*META\b",r"June 9, 2022",r"30303M102"]},
    "sec-meta-history-2023":{
        "authority_id":"sec","url":"https://www.sec.gov/Archives/edgar/data/1326801/000132680124000038/meta-12312023x10karsfinal.htm",
        "checks":[r"replaced the ticker symbol.{0,10}FB",r"which had been used since.{0,80}initial public offering in 2012",r"META"]},
    "sec-twitter-removal-2022":{
        "authority_id":"sec","url":"https://www.sec.gov/Archives/edgar/data/876661/000087666122000890/ruleprovisionnotice.htm",
        "checks":[r"November 08, 2022",r"October 27, 2022",r"USD 54\.20",r"suspended from trading before market open on October 28, 2022"]},
}

class Text(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in {"script","style"}:self.skip+=1
    def handle_endtag(self,tag):
        if tag in {"script","style"}:self.skip=max(0,self.skip-1)
    def handle_data(self,value):
        if not self.skip:self.parts.append(value)

def check(raw,spec):
    if not isinstance(raw,str):raise ValueError("Official document must be archived HTML text")
    parser=Text();parser.feed(raw)
    text=" ".join(" ".join(parser.parts).split())
    failed=[pattern for pattern in spec["checks"] if re.search(pattern,text,re.I) is None]
    if failed:raise ValueError("Official source no longer establishes the required case facts: "+str(failed))
    return text

def collect(store,fetch=False,retry_rejected=False):
    if retry_rejected and not fetch:raise ValueError("Retrying rejected documents requires explicit fetching")
    saved=store.setting("official_history_documents",{})
    results={}
    for identifier,spec in DOCUMENTS.items():
        previous=saved.get(identifier)
        reusable=previous and previous.get("source_url")==spec["url"]
        if reusable:
            raw=store.read_blob(previous["raw_hash"]);document=dict(previous)
            try:check(raw,spec)
            except ValueError:
                if not (fetch and retry_rejected):raise ValueError("Saved official source failed validation; use --fetch --retry-rejected for an explicit retry") from None
                reusable=False
        if not reusable:
            if not fetch:raise ValueError("No archived source for "+identifier+"; use --fetch explicitly")
            headers={"Accept":"text/html"}
            if spec["authority_id"]=="sec":
                connection=next((c for c in store.connections() if c["source_id"]=="sec_edgar"),{})
                if not all(connection.get("entitlement",{}).get(key) for key in ("personal_use","storage","display")):
                    raise ValueError("Configure SEC research/storage/display permissions first")
                contact=store.credentials("sec_edgar").get("user_agent")
                if not contact:raise ValueError("Configure the SEC application/contact User-Agent first")
                headers["User-Agent"]=contact
            raw=_request(spec["url"],headers=headers,text=True,retry_429=False)
            document={"document_id":identifier,"authority_id":spec["authority_id"],"source_url":spec["url"],
                      "raw_hash":store.blob(raw),"first_observed_at":utcnow()}
            # Preserve a received failure as evidence as well as successful HTML.
            saved[identifier]=document;store.set_setting("official_history_documents",saved)
        try:text=check(raw,spec)
        except ValueError as exc:
            rejection={**document,"error":str(exc)}
            store.set_setting("official_history_rejections",(store.setting("official_history_rejections",[])+[rejection])[-50:])
            store.audit("official_history.rejected",rejection)
            raise
        document.update(validation="case_facts_validated",text_hash=digest(text),
                        facts_basis="bounded source-specific phrase checks; reviewed structured assertions remain separate",
                        redistribution_permitted=False)
        saved[identifier]=document;store.set_setting("official_history_documents",saved)
        results[identifier]=document
        print(json.dumps({"document_id":identifier,"validation":document["validation"],"raw_hash":document["raw_hash"]}),flush=True)
    report={"kind":"official-security-event-evidence","created_at":utcnow(),"documents":results,
            "global_coverage_complete":False,"original_vintage_complete":False}
    report["receipt_hash"]=digest(report)
    folder=store.home/"evidence"/("official-history-"+digest(report)[:16]);folder.mkdir(parents=True,exist_ok=True)
    (folder/"official-history.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    return report

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--fetch",action="store_true");parser.add_argument("--home");parser.add_argument("--retry-rejected",action="store_true")
    args=parser.parse_args()
    if args.retry_rejected and not args.fetch:parser.error("--retry-rejected requires --fetch")
    collect(Store(args.home),args.fetch,args.retry_rejected)

if __name__=="__main__":main()
