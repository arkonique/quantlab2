import {BUILTINS,clone,defaultsForMethod,defaultsForSource,eligibleSources} from './model.js';
import {customLibraryNodes} from './custom-nodes.js';

export const RESEARCH_GROUPS=[
 ['Variables','Data & Variables'],
 ['Sources','Data Sources'],
 ['DataOps','Data Engineering'],
 ['Logic','Logic & Control Flow'],
 ['Technical','Technical Analysis'],
 ['Stats','Statistics & Econometrics'],
 ['ML','Machine Learning & AI'],
 ['Vision','Computer Vision & Imagery'],
 ['NLP','Natural Language & Text'],
 ['Finance','Quantitative Finance'],
 ['Visualize','Visualizations'],
 ['Code','Code & Custom']
];

export const LISTENER_GROUPS=[
 ['ListenerActions','Triggers & Outputs'],
 ...RESEARCH_GROUPS.filter(([id])=>id!=='Visualize')
];

export const GROUPS=RESEARCH_GROUPS;

const sources={
 'Economics & demographics':['fred','alfred','world_bank','bls','bea','census','statcan'],
 'Shipping & trade':['marine_cadastre','imf_portwatch','global_fishing_watch','barentswatch_ais','un_comtrade'],
 'News & intelligence':['finnhub','gdelt','news_rss','guardian','issuer_rss','bluesky','world_monitor','osiris_ai','crucix_live','reliefweb'],
 'Company filings & fundamentals':['sec_edgar','sec_archive','sec_companyfacts','sedar_plus','issuer_ir','earnings_calendar'],
 'Energy & agriculture':['eia','usda_nass','usda_fas'],
 'Aviation':['opensky','adsb_lol','faa_nas_status','aviation_weather'],
 'Satellite imagery & geospatial':['copernicus','landsat','nasa_earthdata','planetary_computer','nasa_cmr','celestrak','openstreetmap','municipal_open_data','public_arcgis'],
 'Environment & disasters':['openaq','safecast','gdacs','usgs_earthquakes','usgs_water','nasa_eonet','nasa_firms','noaa_space_weather'],
 'Technology & digital activity':['github','npm','cisa_kev','google_trends'],
 'Custom feeds & files':['custom_rest','public_file'],
 'Consumer & employment activity':['indeed_hiring_lab','product_reviews']
};
const sourceTopics=new Map(Object.entries(sources).flatMap(([topic,ids])=>ids.map(id=>[id,topic])));

export function sourceTopic(source){
 if(sourceTopics.has(source.id))return sourceTopics.get(source.id);
 const category=String(source.category||'').trim(),value=(source.id+' '+category).toLowerCase();
 if(/crypto|defi/.test(value))return 'Crypto & DeFi';
 if(/shipping|vessel|trade/.test(value))return 'Shipping & trade';
 if(/air transport|aviation/.test(value))return 'Aviation';
 if(/weather|climate/.test(value))return 'Weather & climate';
 if(/satellite|geospatial|municipal|location/.test(value))return 'Satellite imagery & geospatial';
 if(/mobility|transport|traffic|511|wzdx/.test(value))return 'Road traffic & mobility';
 if(/news|social/.test(value))return 'News & intelligence';
 if(/filings|fundamental|issuer|earnings/.test(value))return 'Company filings & fundamentals';
 if(/rates|fixing|curve|currency|\bfx\b|corra|sofr|saron/.test(value))return 'Rates & currencies';
 if(/macro|demograph|labor|national accounts/.test(value))return 'Economics & demographics';
 if(/energy|commodit|agricultur/.test(value))return 'Energy & agriculture';
 if(/health|biotech|recall|clinical/.test(value))return 'Healthcare & life sciences';
 if(/regulation|procurement|patent|public records/.test(value))return 'Government & public records';
 if(/instrument|reference|identity|corporate action/.test(value))return 'Instrument reference & actions';
 if(/market|price|options|positioning|credit|factor|broker/.test(value))return 'Market prices & trading';
 if(/environment|disaster/.test(value))return 'Environment & disasters';
 if(/software|technology|web \/ app/.test(value))return 'Technology & digital activity';
 return category||'Other data sources';
}

export const PLOT_PRESETS=[
 ['table','Data table','Tables'],
 ['table_sorted','Sorted data table','Tables',{type:'table',options:{sort_x:true}}],
 ['table_summary','Summary aggregated table','Tables',{type:'table',options:{aggregation:'mean'}}],
 ['line','Line & Indicator Overlay','2D plots'],
 ['area','Area chart','2D plots'],['bar','Bar chart','2D plots'],
 ['scatter','Scatter plot','2D plots'],['bubble','Bubble plot','2D plots'],
 ['histogram','Histogram','2D plots'],['histogram2d','2D histogram','2D plots'],
 ['box','Box plot','2D plots'],['violin','Violin plot','2D plots'],
 ['heatmap','Heatmap','2D plots'],['correlation','Correlation matrix','2D plots'],
 ['contour','Contour plot','2D plots'],['pie','Pie chart','2D plots'],['donut','Donut chart','2D plots'],
 ['waterfall','Waterfall chart','2D plots'],['polar','Polar plot','2D plots'],['ternary','Ternary plot','2D plots'],
 ['candlestick','Candlestick + volume','Market charts'],['ohlc','OHLC chart','Market charts'],
 ['scatter3d','3D scatter plot','3D plots'],['mesh3d','3D triangulated mesh','3D plots'],['surface','3D surface','3D plots'],
 ['map','2D map','Maps & globes'],['globe','3D globe','Maps & globes'],
 ['tracks','Geographic tracks','Maps & globes'],['choropleth','Country choropleth','Maps & globes'],
 ['treemap','Treemap','Hierarchy & flows'],['sunburst','Sunburst','Hierarchy & flows'],['sankey','Sankey flow','Hierarchy & flows'],
 ['image','Image asset','Images & rasters'],['raster','GeoTIFF raster','Images & rasters']
];

const FALLBACK_INDICATORS=[
 {id:'sma',name:'SMA',subcategory:'Moving averages',input_type:'series',defaults:{period:20}},
 {id:'ema',name:'EMA',subcategory:'Moving averages',input_type:'series',defaults:{period:20}},
 {id:'wma',name:'WMA',subcategory:'Moving averages',input_type:'series',defaults:{period:20}},
 {id:'hma',name:'Hull MA',subcategory:'Moving averages',input_type:'series',defaults:{period:16}},
 {id:'bollinger_bands',name:'Bollinger Bands',subcategory:'Channels & stops',input_type:'series',defaults:{period:20,std_mult:2.0}},
 {id:'supertrend',name:'Supertrend',subcategory:'Channels & stops',input_type:'ohlcv',defaults:{period:10,mult:3.0}},
 {id:'rsi',name:'RSI',subcategory:'Momentum',input_type:'series',defaults:{period:14}},
 {id:'macd',name:'MACD',subcategory:'Momentum',input_type:'series',defaults:{fast:12,slow:26,signal:9}},
 {id:'atr',name:'ATR',subcategory:'Volatility',input_type:'ohlcv',defaults:{period:14}},
 {id:'obv',name:'On-Balance Volume',subcategory:'Volume & flow',input_type:'ohlcv',defaults:{}}
];

const methodAliases=category=>{
 const value=category.toLowerCase();
 return [value.includes('derivative')?'options futures pricing volatility':'',value.includes('rate')?'bonds fixed income yield discount swaps OIS':'',
  value.includes('currency')?'fx forex CAD USD currencies':'',value.includes('portfolio')?'stocks ETFs allocation weights rebalance':'',
  value.includes('statistic')?'statistics econometrics regression factors':'',value.includes('execution')?'trades slippage liquidity costs':'',
  value.includes('risk')?'VaR stress volatility':''].join(' ');
};

export function buildLibrary(catalog,methods,includePaid=false,customNodes=[],indicators=null,mode='research'){
 const activeGroups=mode==='listener'?LISTENER_GROUPS:RESEARCH_GROUPS;
 const labels=Object.fromEntries(activeGroups);
 const allowedGroupIds=new Set(activeGroups.map(([id])=>id));

 const data=eligibleSources(catalog,includePaid).map(source=>({
  id:'source:'+source.id,name:source.name,group:'Sources',
  path:[labels.Sources,sourceTopic(source)],operation:'fetch',request:defaultsForSource(source),source,
  aliases:[source.category,source.coverage,...(Array.isArray(source.tags)?source.tags:[])].filter(Boolean).join(' ')
 }));

 const tools=BUILTINS.filter(item=>item.id!=='plot'&&allowedGroupIds.has(item.group)).map(item=>({
  ...clone(item),
  path:[labels[item.group]||item.group,item.topic||item.group],
  aliases:[item.group,item.topic,item.operation,item.request?.op,item.request?.params?.algorithm].filter(Boolean).join(' ')
 }));

 const indList=(Array.isArray(indicators)&&indicators.length)?indicators:FALLBACK_INDICATORS;
 const indNodes=indList.map(ind=>({
  id:'indicator:'+ind.id,name:ind.name,group:'Technical',
  path:[labels.Technical,ind.subcategory||'Indicators'],
  operation:'indicator',
  request:{indicator:ind.id,params:clone(ind.defaults||{})},
  aliases:'technical indicator ta-lib '+ind.id+' '+ind.subcategory+' '+ind.input_type
 }));

 const plot=BUILTINS.find(item=>item.id==='plot');
 const plots=allowedGroupIds.has('Visualize')?PLOT_PRESETS.map(([presetId,name,topic,extra])=>{
  const specType=extra?.type||presetId;
  const request=clone(plot.request);request.name=name;request.spec.type=specType;
  if(specType==='globe')request.spec.options.projection='globe';
  if(extra?.options)Object.assign(request.spec.options,extra.options);
  return {id:'plot:'+presetId,name,group:'Visualize',path:[labels.Visualize,topic],operation:'plot',request,aliases:'chart visualization plot table '+presetId+' '+specType};
 }):[];

 const finance=methods.map(method=>({
  id:'method:'+method.id,name:method.name,group:'Finance',
  path:[labels.Finance,method.category||'Quantitative Models'],operation:'model',request:defaultsForMethod(method),method,
  aliases:'finance quant '+methodAliases(method.category||'')+' '+(method.description||'')
 }));

 const custom=customLibraryNodes(customNodes).map(item=>({
  ...item,group:'Code',path:[labels.Code,'Custom Nodes']
 }));

 return [...tools,...indNodes,...data,...plots,...finance,...custom];
}

const normalized=value=>String(value??'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[_/\-]+/g,' ');
export function filterLibrary(items,{query='',category='all',favorites=null}={}){
 const words=normalized(query).trim().split(/\s+/).filter(Boolean),chosen=favorites===null?null:new Set(favorites);
 const filtered=items.filter(item=>(category==='all'||item.group===category)&&(!chosen||chosen.has(item.id))&&
  words.every(word=>normalized([item.name,item.id,...item.path,item.aliases].join(' ')).includes(word)));
 const score=item=>{const name=normalized(item.name),needle=normalized(query).trim();return name===needle?0:name.startsWith(needle)?1:words.every(word=>name.includes(word))?2:3;};
 return filtered.sort((a,b)=>words.length&&score(a)-score(b)||a.name.localeCompare(b.name));
}

export function libraryTree(items,mode='research'){
 const activeGroups=mode==='listener'?LISTENER_GROUPS:RESEARCH_GROUPS;
 const roots=[];
 for(const [group,label]of activeGroups){
  const selected=items.filter(item=>item.group===group);if(!selected.length)continue;
  const topics=new Map();
  for(const item of selected){const topic=item.path[1]||'General';if(!topics.has(topic))topics.set(topic,[]);topics.get(topic).push(item);}
  roots.push({id:group,label,count:selected.length,tone:group.toLowerCase(),children:[...topics].sort(([a],[b])=>a.localeCompare(b)).map(([label,items])=>({id:group+'/'+label,label,count:items.length,items}))});
 }
 return roots;
}

export function validFavoriteIds(value,items){
 if(!Array.isArray(value))return [];
 const known=new Set(items.map(item=>item.id));
 return [...new Set(value.filter(id=>typeof id==='string'&&id.length<=160&&known.has(id)))].slice(0,400);
}

export function visibleNodeViewport(viewport,canvas,node,margin=24){
 const numbers=[viewport.x,viewport.y,viewport.zoom,canvas.left,canvas.top,canvas.width,canvas.height,node.left,node.top,node.width,node.height,margin];
 if(numbers.some(value=>!Number.isFinite(value))||viewport.zoom<=0||margin<0)throw Error('Invalid viewport bounds.');
 if(canvas.width<=0||canvas.height<=0||node.width<=0||node.height<=0)return {...viewport};
 function pan(start,size,origin,space){
  const inset=size<=space?Math.min(margin,(space-size)/2):Math.min(margin,space/10);
  if(size>space)return origin+inset-start;
  if(start<origin+inset)return origin+inset-start;
  if(start+size>origin+space-inset)return origin+space-inset-start-size;
  return 0;
 }
 return {x:viewport.x+pan(node.left,node.width,canvas.left,canvas.width),
  y:viewport.y+pan(node.top,node.height,canvas.top,canvas.height),zoom:viewport.zoom};
}
