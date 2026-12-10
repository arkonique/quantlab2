import React,{useMemo,useState} from 'react';

const fmtNum=v=>{
 if(v==null||v==='')return '—';
 if(typeof v==='number'){
  if(!Number.isFinite(v))return String(v);
  return Math.abs(v)>=10000||(Math.abs(v)>0&&Math.abs(v)<0.001)?v.toExponential(3):Number(v.toPrecision(6)).toString();
 }
 if(typeof v==='boolean')return v?'true':'false';
 if(typeof v==='object')return JSON.stringify(v);
 return String(v);
};

const toNum=v=>{
 if(typeof v==='number'&&Number.isFinite(v))return v;
 if(typeof v==='string'&&v.trim()!==''){const n=Number(v);if(Number.isFinite(n))return n;}
 return null;
};

function computeOLS(points){
 const n=points.length;
 if(n<2)return null;
 let sx=0,sy=0,sxx=0,sxy=0,syy=0;
 for(const p of points){sx+=p.ix;sy+=p.y;sxx+=p.ix*p.ix;sxy+=p.ix*p.y;syy+=p.y*p.y;}
 const den=n*sxx-sx*sx;
 if(Math.abs(den)<1e-12)return null;
 const slope=(n*sxy-sx*sy)/den;
 const intercept=(sy-slope*sx)/n;
 const meanY=sy/n;
 let ssTot=0,ssRes=0;
 for(const p of points){
  const pred=slope*p.ix+intercept;
  ssTot+=(p.y-meanY)**2;
  ssRes+=(p.y-pred)**2;
 }
 const r2=ssTot>1e-12?Math.max(0,1-ssRes/ssTot):0;
 return {slope,intercept,r2};
}

function computeMA(points,window){
 const w=Math.max(2,Math.min(100,Math.round(window||10)));
 const out=[];
 let sum=0;
 for(let i=0;i<points.length;i++){
  sum+=points[i].y;
  if(i>=w)sum-=points[i-w].y;
  if(i>=w-1)out.push({ix:points[i].ix,y:sum/w});
 }
 return out;
}

function InteractiveTable({rows,columns,compact=true}){
 const [search,setSearch]=useState('');
 const [sortCol,setSortCol]=useState('');
 const [sortDir,setSortDir]=useState('none');
 const [filterCol,setFilterCol]=useState('');
 const [filterOp,setFilterOp]=useState('contains');
 const [filterVal,setFilterVal]=useState('');
 const [page,setPage]=useState(0);
 const pageSize=compact?12:40;

 const filtered=useMemo(()=>{
  const q=search.trim().toLowerCase();
  const fv=filterVal.trim();
  const fn=toNum(fv);
  let out=rows;
  if(q){
   out=out.filter(row=>columns.some(c=>String(row?.[c]??'').toLowerCase().includes(q)));
  }
  if(filterCol&&fv!==''){
   out=out.filter(row=>{
    const raw=row?.[filterCol];
    const rn=toNum(raw);
    if(filterOp==='contains')return String(raw??'').toLowerCase().includes(fv.toLowerCase());
    if(filterOp==='eq')return fn!==null&&rn!==null?rn===fn:String(raw??'').toLowerCase()===fv.toLowerCase();
    if(filterOp==='neq')return fn!==null&&rn!==null?rn!==fn:String(raw??'').toLowerCase()!==fv.toLowerCase();
    if(rn===null||fn===null)return false;
    if(filterOp==='gt')return rn>fn;
    if(filterOp==='gte')return rn>=fn;
    if(filterOp==='lt')return rn<fn;
    if(filterOp==='lte')return rn<=fn;
    return true;
   });
  }
  if(sortCol&&sortDir!=='none'){
   const mul=sortDir==='asc'?1:-1;
   out=[...out].sort((a,b)=>{
    const av=a?.[sortCol],bv=b?.[sortCol];
    const an=toNum(av),bn=toNum(bv);
    if(an!==null&&bn!==null)return (an-bn)*mul;
    return String(av??'').localeCompare(String(bv??''))*mul;
   });
  }
  return out;
 },[rows,columns,search,filterCol,filterOp,filterVal,sortCol,sortDir]);

 const pages=Math.max(1,Math.ceil(filtered.length/pageSize));
 const safePage=Math.min(page,pages-1);
 const slice=filtered.slice(safePage*pageSize,(safePage+1)*pageSize);

 function toggleSort(col){
  setPage(0);
  if(sortCol!==col){setSortCol(col);setSortDir('asc');}
  else if(sortDir==='asc')setSortDir('desc');
  else {setSortCol('');setSortDir('none');}
 }

 function copyCsv(){
  const esc=v=>{const s=String(v??'');return /[,"\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;};
  const lines=[columns.map(esc).join(','),...filtered.slice(0,2000).map(r=>columns.map(c=>esc(r?.[c])).join(','))];
  navigator.clipboard?.writeText(lines.join('\n')).catch(()=>{});
 }

 return <div className="wf-disp-table-wrap">
  <div className="wf-disp-controls">
   <input className="wf-disp-search" placeholder="Search all columns…" value={search} onChange={e=>{setSearch(e.target.value);setPage(0);}}/>
   <select aria-label="Filter column" value={filterCol} onChange={e=>{setFilterCol(e.target.value);setPage(0);}}>
    <option value="">Filter col…</option>
    {columns.map(c=><option key={c} value={c}>{c}</option>)}
   </select>
   {filterCol&&<>
    <select aria-label="Filter operator" value={filterOp} onChange={e=>setFilterOp(e.target.value)}>
     <option value="contains">contains</option>
     <option value="eq">=</option>
     <option value="neq">≠</option>
     <option value="gt">&gt;</option>
     <option value="gte">≥</option>
     <option value="lt">&lt;</option>
     <option value="lte">≤</option>
    </select>
    <input className="wf-disp-fval" placeholder="Value…" value={filterVal} onChange={e=>{setFilterVal(e.target.value);setPage(0);}}/>
   </>}
   <button type="button" className="wf-disp-mini-btn" onClick={copyCsv} title="Copy filtered table as CSV">CSV</button>
  </div>
  <div className="wf-disp-scroll">
   <table className="wf-disp-table">
    <thead>
     <tr>{columns.slice(0,12).map(col=><th key={col} onClick={()=>toggleSort(col)} title="Click to sort">
      <span>{col}</span>
      <i className="wf-sort-ind">{sortCol===col?(sortDir==='asc'?'▲':'▼'):'⇅'}</i>
     </th>)}</tr>
    </thead>
    <tbody>
     {slice.length?slice.map((row,i)=><tr key={i}>{columns.slice(0,12).map(col=><td key={col} title={fmtNum(row?.[col])}>{fmtNum(row?.[col]).slice(0,60)}</td>)}</tr>):
      <tr><td colSpan={Math.max(1,columns.slice(0,12).length)} className="wf-disp-empty-cell">No matching rows</td></tr>}
    </tbody>
   </table>
  </div>
  <div className="wf-disp-pager">
   <span>{filtered.length} / {rows.length} rows</span>
   <div className="wf-disp-page-btns">
    <button type="button" disabled={safePage<=0} onClick={()=>setPage(p=>Math.max(0,p-1))}>‹</button>
    <span>{safePage+1}/{pages}</span>
    <button type="button" disabled={safePage>=pages-1} onClick={()=>setPage(p=>Math.min(pages-1,p+1))}>›</button>
   </div>
  </div>
 </div>;
}

function InteractiveChart({rows,columns,numericColumns,mappings,chartType,options,onOptionChange,compact=true}){
 const defaultX=mappings?.x?.[0]||columns[0]||'x';
 const defaultY=mappings?.y?.[0]||numericColumns.find(c=>c!==defaultX)||numericColumns[0]||columns[1]||columns[0]||'value';
 const [xCol,setXCol]=useState(defaultX);
 const [yCol,setYCol]=useState(defaultY);
 const [hoverIdx,setHoverIdx]=useState(null);

 const activeX=columns.includes(xCol)?xCol:defaultX;
 const activeY=columns.includes(yCol)?yCol:defaultY;
 const showTrend=Boolean(options?.show_trendline);
 const showMA=Boolean(options?.show_ma);
 const maWin=Math.max(2,Math.min(80,Number(options?.ma_window)||10));
 const showBands=Boolean(options?.show_bands);
 const showPoints=Boolean(options?.show_points);
 const showGrid=options?.show_grid!==false;
 const logY=Boolean(options?.log_y);

 const points=useMemo(()=>{
  const out=[];
  for(let i=0;i<rows.length;i++){
   const row=rows[i];
   const yRaw=toNum(row?.[activeY]);
   if(yRaw===null)continue;
   if(logY&&yRaw<=0)continue;
   const xRaw=row?.[activeX];
   const xNum=toNum(xRaw);
   out.push({
    idx:i,
    ix:chartType==='scatter'&&xNum!==null?xNum:out.length,
    xLabel:xRaw!=null?String(xRaw):String(i),
    y:yRaw,
    yPlot:logY?Math.log10(yRaw):yRaw,
    open:toNum(row?.open),
    high:toNum(row?.high),
    low:toNum(row?.low),
    close:toNum(row?.close),
    volume:toNum(row?.volume)
   });
  }
  return out;
 },[rows,activeX,activeY,chartType,logY]);

 const stats=useMemo(()=>{
  if(!points.length)return null;
  let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity,sumY=0;
  for(const p of points){
   if(p.ix<minX)minX=p.ix;if(p.ix>maxX)maxX=p.ix;
   const market=chartType==='candlestick'||chartType==='ohlc';
   const lo=market&&p.low!==null?(logY&&p.low>0?Math.log10(p.low):p.low):p.yPlot;
   const hi=market&&p.high!==null?(logY&&p.high>0?Math.log10(p.high):p.high):p.yPlot;
   if(lo<minY)minY=lo;if(hi>maxY)maxY=hi;
   sumY+=p.yPlot;
  }
  const mean=sumY/points.length;
  const variance=points.reduce((a,p)=>a+(p.yPlot-mean)**2,0)/Math.max(1,points.length);
  const std=Math.sqrt(variance);
  if(showBands){minY=Math.min(minY,mean-std);maxY=Math.max(maxY,mean+std);}
  if(maxX===minX){minX-=1;maxX+=1;}
  if(maxY===minY){minY-=1;maxY+=1;}
  const pad=(maxY-minY)*0.08;
  return {minX,maxX,minY:minY-pad,maxY:maxY+pad,mean,std,ols:showTrend?computeOLS(points.map(p=>({ix:p.ix,y:p.yPlot}))):null,ma:showMA?computeMA(points.map(p=>({ix:p.ix,y:p.yPlot})),maWin):[]};
 },[points,chartType,logY,showBands,showTrend,showMA,maWin]);

 const marketChart=chartType==='candlestick'||chartType==='ohlc';
 const volumeValues=chartType==='candlestick'?points.map(p=>p.volume).filter(v=>v!==null&&Number.isFinite(v)&&v>=0):[];
 const showVolume=volumeValues.length>0;
 const maxVol=showVolume?Math.max(...volumeValues):1;
 const W=compact?430:680;
 const H=marketChart?(showVolume?(compact?340:480):(compact?280:420)):(compact?220:320);
 const padL=48,padR=14,padT=14,padB=28;
 const plotW=W-padL-padR,plotH=H-padT-padB;
 const volH=showVolume?Math.round(plotH*0.22):0;
 const volGap=showVolume?10:0;
 const priceH=plotH-volH-volGap;
 const priceBottom=padT+priceH;

 if(!points.length||!stats){
  return <div className="wf-disp-empty-cell">No numeric values available for chart ({activeY}). Switch to Table or pick another Y column.</div>;
 }

 const sx=x=>padL+((x-stats.minX)/(stats.maxX-stats.minX))*plotW;
 const sy=y=>padT+priceH-((y-stats.minY)/(stats.maxY-stats.minY))*priceH;
 const yTicks=[0,0.25,0.5,0.75,1].map(t=>{
  const v=stats.minY+t*(stats.maxY-stats.minY);
  return {y:sy(v),label:fmtNum(logY?10**v:v)};
 });
 const xTicks=[0,0.5,1].map(t=>{
  const i=Math.min(points.length-1,Math.max(0,Math.round(t*(points.length-1))));
  return {x:sx(points[i].ix),label:points[i].xLabel.slice(0,12)};
 });

 const hovered=hoverIdx!=null&&points[hoverIdx]?points[hoverIdx]:null;
 const barW=Math.max(2,Math.min(18,plotW/Math.max(points.length,1)*0.72));

 function handleMove(e){
  const rect=e.currentTarget.getBoundingClientRect();
  const relX=((e.clientX-rect.left)/rect.width)*W;
  let best=0,bestDist=Infinity;
  for(let i=0;i<points.length;i++){
   const d=Math.abs(sx(points[i].ix)-relX);
   if(d<bestDist){bestDist=d;best=i;}
  }
  setHoverIdx(best);
 }

 const linePath=points.map((p,i)=>`${i===0?'M':'L'}${sx(p.ix).toFixed(1)},${sy(p.yPlot).toFixed(1)}`).join(' ');
 const areaPath=`${linePath} L${sx(points[points.length-1].ix).toFixed(1)},${(padT+plotH).toFixed(1)} L${sx(points[0].ix).toFixed(1)},${(padT+plotH).toFixed(1)} Z`;
 const maPath=stats.ma.length>1?stats.ma.map((p,i)=>`${i===0?'M':'L'}${sx(p.ix).toFixed(1)},${sy(p.y).toFixed(1)}`).join(' '):'';

 return <div className="wf-disp-chart-wrap">
  <div className="wf-disp-controls">
   {columns.length>1&&<>
    <label className="wf-disp-inline-lbl">X<select value={activeX} onChange={e=>setXCol(e.target.value)}>{columns.map(c=><option key={c} value={c}>{c}</option>)}</select></label>
    <label className="wf-disp-inline-lbl">Y<select value={activeY} onChange={e=>setYCol(e.target.value)}>{(numericColumns.length?numericColumns:columns).map(c=><option key={c} value={c}>{c}</option>)}</select></label>
   </>}
   <label className="wf-disp-pill"><input type="checkbox" checked={showTrend} onChange={e=>onOptionChange('show_trendline',e.target.checked)}/>Trendline</label>
   <label className="wf-disp-pill"><input type="checkbox" checked={showMA} onChange={e=>onOptionChange('show_ma',e.target.checked)}/>MA</label>
   {showMA&&<label className="wf-disp-pill wf-disp-slider-pill"><span>W:{maWin}</span><input type="range" min={2} max={60} step={1} value={maWin} onChange={e=>onOptionChange('ma_window',Number(e.target.value))}/></label>}
   <label className="wf-disp-pill"><input type="checkbox" checked={showBands} onChange={e=>onOptionChange('show_bands',e.target.checked)}/>±1σ</label>
   <label className="wf-disp-pill"><input type="checkbox" checked={showPoints} onChange={e=>onOptionChange('show_points',e.target.checked)}/>Pts</label>
   <label className="wf-disp-pill"><input type="checkbox" checked={showGrid} onChange={e=>onOptionChange('show_grid',e.target.checked)}/>Grid</label>
   <label className="wf-disp-pill"><input type="checkbox" checked={logY} onChange={e=>onOptionChange('log_y',e.target.checked)}/>Log</label>
  </div>

  <div className="wf-disp-svg-host" onMouseMove={handleMove} onMouseLeave={()=>setHoverIdx(null)}>
   <svg viewBox={`0 0 ${W} ${H}`} className="wf-disp-svg" preserveAspectRatio="xMidYMid meet">
    {showGrid&&yTicks.map((t,i)=><line key={'gy'+i} x1={padL} y1={t.y} x2={W-padR} y2={t.y} stroke="rgba(148,163,184,0.16)" strokeWidth="1"/>)}
    <line x1={padL} y1={padT} x2={padL} y2={priceBottom} stroke="rgba(148,163,184,0.35)" strokeWidth="1"/>
    <line x1={padL} y1={priceBottom} x2={W-padR} y2={priceBottom} stroke="rgba(148,163,184,0.35)" strokeWidth="1"/>
    {yTicks.map((t,i)=><text key={'yt'+i} x={padL-5} y={t.y+3} textAnchor="end" fontSize="9.5" fill="var(--muted)">{t.label}</text>)}
    {xTicks.map((t,i)=><text key={'xt'+i} x={t.x} y={H-8} textAnchor={i===0?'start':i===xTicks.length-1?'end':'middle'} fontSize="9.5" fill="var(--muted)">{t.label}</text>)}

    {showBands&&<>
     <rect x={padL} y={sy(stats.mean+stats.std)} width={plotW} height={Math.max(1,sy(stats.mean-stats.std)-sy(stats.mean+stats.std))} fill="rgba(56,189,248,0.10)"/>
     <line x1={padL} y1={sy(stats.mean)} x2={W-padR} y2={sy(stats.mean)} stroke="#38BDF8" strokeDasharray="4,3" strokeWidth="1.2" opacity="0.8"/>
    </>}

    {chartType==='bar'||chartType==='histogram'?
     points.map((p,i)=><rect key={i} x={sx(p.ix)-barW/2} y={Math.min(sy(p.yPlot),sy(Math.max(stats.minY,0)))} width={barW} height={Math.max(1.5,Math.abs(sy(p.yPlot)-sy(Math.max(stats.minY,0))))} fill={hoverIdx===i?'#38BDF8':'#3B82F6'} opacity="0.85" rx="1.5"/>):
     chartType==='ohlc'?
     points.map((p,i)=>{
      const o=p.open??p.y,c=p.close??p.y,h=p.high??Math.max(o,c),l=p.low??Math.min(o,c);
      const col=c>=o?'#10B981':'#F43F5E';
      const x=sx(p.ix),tick=Math.max(3,barW*0.62);
      const yo=sy(logY&&o>0?Math.log10(o):o),yc=sy(logY&&c>0?Math.log10(c):c),yh=sy(logY&&h>0?Math.log10(h):h),yl=sy(logY&&l>0?Math.log10(l):l);
      return <g key={i}><line x1={x} y1={yh} x2={x} y2={yl} stroke={col} strokeWidth="1.25"/><line x1={x-tick} y1={yo} x2={x} y2={yo} stroke={col} strokeWidth="1.25"/><line x1={x} y1={yc} x2={x+tick} y2={yc} stroke={col} strokeWidth="1.25"/></g>;
     }):
     chartType==='candlestick'?
     points.map((p,i)=>{
      const o=p.open??p.y,c=p.close??p.y,h=p.high??Math.max(o,c),l=p.low??Math.min(o,c);
      const up=c>=o,col=up?'#10B981':'#F43F5E';
      const x=sx(p.ix),yo=sy(logY&&o>0?Math.log10(o):o),yc=sy(logY&&c>0?Math.log10(c):c),yh=sy(logY&&h>0?Math.log10(h):h),yl=sy(logY&&l>0?Math.log10(l):l);
      return <g key={i}><line x1={x} y1={yh} x2={x} y2={yl} stroke={col} strokeWidth="1.2"/><rect x={x-barW/2} y={Math.min(yo,yc)} width={barW} height={Math.max(1.5,Math.abs(yc-yo))} fill={col}/></g>;
     }):
     chartType==='scatter'?
     points.map((p,i)=><circle key={i} cx={sx(p.ix)} cy={sy(p.yPlot)} r={hoverIdx===i?4.5:2.8} fill={hoverIdx===i?'#F59E0B':'#38BDF8'} opacity="0.85"/>):
     <>
      {chartType==='area'&&<path d={areaPath} fill="rgba(56,189,248,0.18)"/>}
      <path d={linePath} fill="none" stroke="#38BDF8" strokeWidth="2" strokeLinejoin="round"/>
      {showPoints&&points.length<=250&&points.map((p,i)=><circle key={i} cx={sx(p.ix)} cy={sy(p.yPlot)} r={hoverIdx===i?4.2:2.2} fill="#38BDF8"/>)}
     </>
    }

    {showVolume&&points.map((p,i)=>{
      if(!(p.volume>=0))return null;
      const h=Math.max(1,(p.volume/maxVol)*volH);
      const up=(p.close??p.y)>=(p.open??p.y);
      return <rect key={'vol'+i} x={sx(p.ix)-barW/2} y={padT+plotH-h} width={barW} height={h} fill={up?'rgba(16,185,129,0.55)':'rgba(244,63,94,0.55)'}/>;
    })}

    {showMA&&maPath&&<path d={maPath} fill="none" stroke="#A855F7" strokeWidth="1.6" strokeDasharray="3,2"/>}
    {showTrend&&stats.ols&&<line x1={sx(stats.minX)} y1={sy(stats.ols.slope*stats.minX+stats.ols.intercept)} x2={sx(stats.maxX)} y2={sy(stats.ols.slope*stats.maxX+stats.ols.intercept)} stroke="#F59E0B" strokeWidth="1.8" strokeDasharray="5,3"/>}

    {hovered&&<>
     <line x1={sx(hovered.ix)} y1={padT} x2={sx(hovered.ix)} y2={padT+plotH} stroke="rgba(248,250,252,0.45)" strokeWidth="1" strokeDasharray="2,2"/>
     <circle cx={sx(hovered.ix)} cy={sy(hovered.yPlot)} r="4.5" fill="#F43F5E" stroke="#fff" strokeWidth="1.5"/>
    </>}
   </svg>
   {hovered&&<div className="wf-disp-tooltip" style={{left:sx(hovered.ix)>W*0.62?'10px':'auto',right:sx(hovered.ix)>W*0.62?'auto':'10px'}}>
    <div><strong>{activeX}:</strong> {hovered.xLabel}</div>
    <div><strong>{activeY}:</strong> {fmtNum(hovered.y)}</div>
    {(chartType==='candlestick'||chartType==='ohlc')&&hovered.open!=null&&<div>O:{fmtNum(hovered.open)} H:{fmtNum(hovered.high)} L:{fmtNum(hovered.low)} C:{fmtNum(hovered.close)}{hovered.volume!=null?` V:${fmtNum(hovered.volume)}`:''}</div>}
    {showTrend&&stats.ols&&<div><strong>Trend:</strong> {fmtNum(logY?10**(stats.ols.slope*hovered.ix+stats.ols.intercept):stats.ols.slope*hovered.ix+stats.ols.intercept)}</div>}
   </div>}
  </div>

  <div className="wf-disp-stats-bar">
   <span>n={points.length}</span>
   <span>μ={fmtNum(logY?10**stats.mean:stats.mean)}</span>
   {showTrend&&stats.ols&&<span className="wf-disp-trend-badge">OLS slope={fmtNum(stats.ols.slope)} · R²={(stats.ols.r2*100).toFixed(1)}%</span>}
  </div>
 </div>;
}

export function InteractiveDisplay({payload,request,onUpdateRequest,compact=true}){
 const [viewOverride,setViewOverride]=useState(null);
 const [jsonSearch,setJsonSearch]=useState('');

 const mode=viewOverride||payload?.mode||(request?.view_mode&&request.view_mode!=='auto'?request.view_mode:'table');
 const chartModes=['line','bar','scatter','area','candlestick','ohlc'];
 const chartType=(viewOverride&&chartModes.includes(viewOverride))?viewOverride:(payload?.chart_type&&payload.chart_type!=='table'?payload.chart_type:'line');
 const options={...(payload?.options||{}),...(request?.options||{})};

 const handleOpt=(key,val)=>{
  onUpdateRequest?.(['options',key],val);
 };

 if(!payload){
  return <div className="wf-display-box nodrag nowheel">
   <div className="wf-disp-empty">
    <strong>Interactive Display</strong>
    <span>Connect any Plot, Table, Series, Dataset, Image, or Model output and run the graph to view it live here.</span>
   </div>
  </div>;
 }

 const hasRows=Array.isArray(payload.rows)&&payload.rows.length>0;
 const isChartMode=['chart','line','bar','scatter','area','candlestick','ohlc'].includes(mode);

 return <div className="wf-display-box nodrag nowheel" onMouseDown={e=>e.stopPropagation()}>
  <div className="wf-disp-topbar">
   <span className="wf-disp-title" title={payload.title}>{payload.title||'Display'}</span>
   <div className="wf-disp-modes">
    {hasRows&&<>
     <button type="button" className={mode==='table'?'active':''} onClick={()=>setViewOverride('table')}>Table</button>
     <button type="button" className={isChartMode&&chartType==='line'?'active':''} onClick={()=>setViewOverride('line')}>Line</button>
     <button type="button" className={isChartMode&&chartType==='bar'?'active':''} onClick={()=>setViewOverride('bar')}>Bar</button>
     <button type="button" className={isChartMode&&chartType==='scatter'?'active':''} onClick={()=>setViewOverride('scatter')}>Scatter</button>
     <button type="button" className={isChartMode&&chartType==='candlestick'?'active':''} onClick={()=>setViewOverride('candlestick')}>Candles</button>
     <button type="button" className={isChartMode&&chartType==='ohlc'?'active':''} onClick={()=>setViewOverride('ohlc')}>OHLC</button>
    </>}
    {payload.image_uri&&<button type="button" className={mode==='image'?'active':''} onClick={()=>setViewOverride('image')}>Image</button>}
    <button type="button" className={mode==='json'?'active':''} onClick={()=>setViewOverride('json')}>JSON</button>
   </div>
  </div>

  {mode==='image'&&payload.image_uri?(
   <div className="wf-disp-img-wrap">
    <img src={payload.image_uri} alt={payload.title||'Display image'}/>
    {payload.detections?.length>0&&<div className="wf-disp-stats-bar"><span>{payload.detections.length} detections</span></div>}
   </div>
  ):mode==='table'&&hasRows?(
   <InteractiveTable rows={payload.rows} columns={payload.columns?.length?payload.columns:Object.keys(payload.rows[0]||{})} compact={compact}/>
  ):isChartMode&&hasRows?(
   <InteractiveChart rows={payload.rows} columns={payload.columns||[]} numericColumns={payload.numeric_columns||[]} mappings={payload.mappings||{}} chartType={chartType} options={options} onOptionChange={handleOpt} compact={compact}/>
  ):(
   <div className="wf-disp-json-wrap">
    <input className="wf-disp-search" placeholder="Filter JSON text…" value={jsonSearch} onChange={e=>setJsonSearch(e.target.value)}/>
    <pre className="wf-disp-pre">{JSON.stringify(payload.raw_preview??payload.summary_metrics??payload,null,2).split('\n').filter(l=>!jsonSearch||l.toLowerCase().includes(jsonSearch.toLowerCase())).slice(0,120).join('\n')}</pre>
   </div>
  )}

  {payload.exported_files?.length>0&&<div className="wf-disp-saved">Saved {payload.exported_files.length} files → <code>{payload.export_dir}</code></div>}
 </div>;
}
