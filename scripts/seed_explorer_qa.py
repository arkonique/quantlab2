"""Create explicitly simulated explorer fixtures under build/, for browser QA."""
import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from quantlab.service import Service


def png():
    def chunk(kind, content):
        return struct.pack('>I', len(content)) + kind + content + struct.pack('>I', zlib.crc32(kind + content))
    pixels = b''.join(b'\0' + bytes(v for x in range(256) for v in (x, y, 255-x, 255)) for y in range(128))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 256, 128, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')


def tiff():
    width = height = 256
    tags = [(256, 3, 1, width), (257, 3, 1, height), (258, 3, 1, 16), (259, 3, 1, 1),
            (262, 3, 1, 1), (273, 4, 1, 0), (277, 3, 1, 1), (278, 4, 1, height),
            (279, 4, 1, width*height*2), (339, 3, 1, 1), (33550, 12, 3, 0),
            (33922, 12, 6, 0), (34735, 3, 16, 0), (42113, 2, 2, 48)]
    start = 8 + 2 + len(tags)*12 + 4
    scale, tie = struct.pack('<3d', 10, 10, 0), struct.pack('<6d', 1, 1, 0, 500000, 4900000, 0)
    keys = struct.pack('<16H', 1, 1, 0, 3, 1024, 0, 1, 1, 1025, 0, 1, 1, 3072, 0, 1, 32617)
    offsets = {33550:start, 33922:start+len(scale), 34735:start+len(scale)+len(tie), 273:start+len(scale)+len(tie)+len(keys)}
    body = b'II*\0' + struct.pack('<I', 8) + struct.pack('<H', len(tags))
    for tag, typ, count, value in tags:
        body += struct.pack('<HHII', tag, typ, count, offsets.get(tag, value))
    values = [0 if x<10 and y<10 else 100+x*12+y*4 for y in range(height) for x in range(width)]
    return body + struct.pack('<I', 0) + scale + tie + keys + struct.pack('<'+'H'*len(values), *values)


def seed(home):
    home = home.resolve()
    if not home.is_relative_to(ROOT / 'build'):
        raise ValueError('QA fixtures must stay under this project build directory')
    service, datasets = Service(home), {}
    stamp = '2026-01-01T00:00:00Z'
    def save(key, records, raw=None):
        datasets[key] = service.store.save_dataset({'source_id':'synthetic_explorer_qa', 'simulated':True,
            'records':records, 'raw':raw if raw is not None else {'fixture':True,'records':records},
            'fetched_at':stamp,'warnings':['SIMULATED QA fixture; no market or geographic inference.'],
            'provenance':{'synthetic':True}}, name='SIMULATED Explorer · '+key)
    series = []
    for i in range(32):
        close=100+i*.4+math.sin(i/3)*3
        series.append({'event_time':f'2026-01-{i%28+1:02d}T00:00:00Z','available_at':None,'x':i+1,
            'y':math.sin(i/4)*8+15,'z':i*.3+math.cos(i/5),'open':close-.3,'high':close+1,
            'low':close-1,'close':close,'volume':1000+i*25,'size':i+1,'a':i%4+1,'b':i%5+1,'c':i%3+1,
            'group':'A' if i%2==0 else 'B','symbol':'QA','unit':'synthetic units'})
    save('series',series)
    save('grid',[{'x':x,'y':y,'z':x*x+y*y+math.sin(x*y)} for y in range(1,6) for x in range(1,6)])
    save('composition',[{'label':label,'parent':parent,'target':target,'value':value,'x':label,'y':value} for label,parent,target,value in [('A','','B',8),('B','','C',5),('C','A','D',3),('D','A','E',2)]])
    points=[{'event_time':f'2026-01-01T{i:02d}:00:00Z','available_at':None,'lon':-81+i*.12,'lat':43+i*.06,'group':'A' if i%2==0 else 'B','label':f'Point {i}','value':i} for i in range(12)]
    save('geography',points,{'type':'FeatureCollection','features':[{'type':'Feature','properties':row,'geometry':{'type':'Point','coordinates':[row['lon'],row['lat']]}} for row in points]})
    save('countries',[{'location':code,'value':value} for code,value in [('CAN',8),('USA',4),('GBR',6),('NOR',7),('FRA',5)]])
    for key,content,media in [('png',png(),'image/png'),('tiff',tiff(),'image/tiff')]:
        record={'record_type':'retained_image','image_sha256':hashlib.sha256(content).hexdigest(),'media_type':media,'event_time':stamp,'available_at':None,'bytes':len(content)}
        save(key,[record],{'image_base64':base64.b64encode(content).decode(),'mime_type':media})
    templates={
        'table':('series',{}),'line':('series',{'x':'event_time','y':'close','group':'group'}),
        'area':('series',{'x':'x','y':'y','group':'group'}),'bar':('series',{'x':'x','y':'y','group':'group'}),
        'candlestick':('series',{'x':'x','open':'open','high':'high','low':'low','close':'close','volume':'volume'}),
        'ohlc':('series',{'x':'x','open':'open','high':'high','low':'low','close':'close'}),
        'scatter':('series',{'x':'x','y':'y','color':'z'}),'bubble':('series',{'x':'x','y':'y','size':'size'}),
        'scatter3d':('series',{'x':'x','y':'y','z':'z'}),'mesh3d':('grid',{'x':'x','y':'y','z':'z'}),
        'histogram':('series',{'y':'y','group':'group'}),'histogram2d':('series',{'x':'x','y':'y'}),
        'box':('series',{'y':'y','group':'group'}),'violin':('series',{'y':'y','group':'group'}),
        'heatmap':('grid',{'x':'x','y':'y','z':'z'}),'contour':('grid',{'x':'x','y':'y','z':'z'}),
        'surface':('grid',{'x':'x','y':'y','z':'z'}),'correlation':('series',{'x':'x','y':'y','z':'z','value':'close'}),
        'pie':('composition',{'label':'label','value':'value'}),'donut':('composition',{'label':'label','value':'value'}),
        'treemap':('composition',{'label':'label','parent':'parent','value':'value'}),'sunburst':('composition',{'label':'label','parent':'parent','value':'value'}),
        'waterfall':('composition',{'x':'x','y':'y'}),'sankey':('composition',{'label':'label','target':'target','value':'value'}),
        'polar':('series',{'x':'x','y':'y','group':'group'}),'ternary':('series',{'a':'a','b':'b','c':'c','group':'group'}),
        'map':('geography',{'lon':'lon','lat':'lat','label':'label','value':'value'}),
        'globe':('geography',{'lon':'lon','lat':'lat','label':'label','value':'value'}),
        'tracks':('geography',{'lon':'lon','lat':'lat','x':'event_time','group':'group'}),
        'choropleth':('countries',{'location':'location','value':'value'}),'image':('png',{}),'raster':('tiff',{})
    }
    manifest={'synthetic':True,'state_directory':str(home),'datasets':datasets,'plots':{}}
    for kind,(key,mappings) in templates.items():
        dataset=datasets[key]
        spec={'schema':'quantlab2.plot.v1','dataset_id':dataset['id'],'records_hash':dataset['records_hash'],
            'raw_hash':dataset['raw_hash'],'collection':'records','collection_path':[],'type':kind,
            'mappings':{k:[v] for k,v in mappings.items()},'options':{'title':'SIMULATED · '+kind,'limit':5000,'aggregation':'none','projection':'mercator'}}
        receipt=service.plots({'name':'QA · '+kind,'spec':spec})
        manifest['plots'][kind]={'id':receipt['id'],'dataset_id':dataset['id']}
    extra=service.plot(manifest['plots']['raster']['id'])['spec']
    extra['options'].update(title='SIMULATED · raster overlay',raster_map=True)
    receipt=service.plots({'name':'QA · raster overlay','spec':extra})
    manifest['plots']['raster-overlay']={'id':receipt['id'],'dataset_id':extra['dataset_id']}
    target=home/'explorer-qa.json'
    target.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'synthetic':True,'datasets':len(datasets),'plots':len(manifest['plots']),'manifest':str(target)}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home',type=Path,default=ROOT/'build/explorer-qa-state')
    seed(parser.parse_args().home)
