"""Refresh the offline complete model/source/terminal appendices."""
import json,re,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from quantlab.learning import REFERENCE_MARKER,REFERENCE_START,REFERENCE_END,reference_appendix
from quantlab.service import Service

def main():
    target=ROOT/'docs/manuals/REFERENCE_MANUAL.md'
    with tempfile.TemporaryDirectory(prefix='quantlab-public-reference-') as home:
        service=Service(home);manifest=service.learning();appendix=REFERENCE_START+'\n'+reference_appendix(service)+'\n'+REFERENCE_END
        text=target.read_text(encoding='utf-8')
        if REFERENCE_MARKER in text:text=text.replace(REFERENCE_MARKER,appendix)
        elif REFERENCE_START in text:text=re.sub(re.escape(REFERENCE_START)+r'.*?'+re.escape(REFERENCE_END),lambda _:appendix,text,flags=re.S)
        else:raise RuntimeError('Reference appendix marker is missing')
        target.write_text(text,encoding='utf-8',newline='\n')
        path=ROOT/'data/learning.json';content=json.loads(path.read_text());content['estimated_minutes']=manifest['estimated_minutes'];content['estimate_note']=manifest['estimate_note'];path.write_text(json.dumps(content,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({'reference':str(target),'characters':len(text),'coverage':manifest['coverage'],'estimated_minutes':manifest['estimated_minutes']}))

if __name__=='__main__':main()
