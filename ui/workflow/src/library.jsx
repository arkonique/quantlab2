import React,{useEffect,useMemo,useRef,useState} from 'react';
import {GROUPS,LISTENER_GROUPS,filterLibrary,libraryTree} from './library.js';

function Star({filled}){return <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false" fill={filled?'currentColor':'none'} stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round"><path d="m12 3 2.8 5.7 6.3.9-4.5 4.4 1 6.2-5.6-3-5.6 3 1-6.2L3 9.6l6.2-.9Z"/></svg>;}

export function NodeLibrary({items,query,setQuery,category,setCategory,includePaid,setIncludePaid,favorites,onFavorite,onAdd,onCustomNodes,quick=false,searchRef,mode='research'}){
 const [favoriteOnly,setFavoriteOnly]=useState(false),[expanded,setExpanded]=useState(()=>new Set()),list=useRef(null);
 const activeGroups=mode==='listener'?LISTENER_GROUPS:GROUPS;
 const results=useMemo(()=>filterLibrary(items,{query,category,favorites:favoriteOnly?favorites:null}),[items,query,category,favoriteOnly,favorites]);
 const tree=useMemo(()=>libraryTree(results,mode),[results,mode]),selected=new Set(favorites),scope=quick?'quick':'main';
 const searching=!!query.trim(),flat=searching||favoriteOnly;
 function toggle(event,id){const open=event.currentTarget.open;setExpanded(current=>{if(current.has(id)===open)return current;const next=new Set(current);if(open)next.add(id);else next.delete(id);return next;});}
 function focusFirst(){list.current?.querySelector('[data-node-add],summary')?.focus();}
 function row(item){const favorite=selected.has(item.id);return <div key={item.id} className="wf-library-item" role="listitem">
  <button type="button" className="wf-palette-item" data-node-add={item.id} aria-label={item.name} draggable={!quick}
   onDragStart={event=>{event.dataTransfer.setData('application/quantlab-node',item.id);event.dataTransfer.effectAllowed='copy';}}
   onClick={()=>onAdd(item)} title={item.path.join(' › ')}>
   {flat&&<span className="wf-library-path">{item.path.join(' › ')}</span>}<strong>{item.name}</strong>
   {item.connectionPorts&&<small className="wf-library-connection">{item.connectionPorts.length===1?(item.connectionDirection==='input'?'→ ':'')+item.connectionPorts[0].label+(item.connectionDirection==='output'?' →':''):item.connectionPorts.length+' compatible '+item.connectionDirection+'s'}</small>}
   {item.source?.free_tier===false&&<small className="wf-paid">Paid / BYO</small>}
   {item.source?.free_tier===null&&<small className="wf-paid">BYO · access varies</small>}
  </button>
  <button type="button" className="wf-library-favorite" aria-label={(favorite?'Unfavorite ':'Favorite ')+item.name} aria-pressed={favorite}
   onClick={()=>onFavorite(item.id)} title={favorite?'Remove from favorites':'Add to favorites'}><Star filled={favorite}/></button>
 </div>;}
 return <>
  <header className="wf-library-header">
   <div className="wf-library-heading">{!quick&&<h2>Node library</h2>}<span className="wf-library-count" role="status">{results.length} {results.length===1?'node':'nodes'}{searching?' found':''}{favoriteOnly?' · favorites':''}</span>{!quick&&onCustomNodes&&<button type="button" className="wf-custom-open" aria-label="Import custom node" title="Custom nodes · import or rescan" onClick={onCustomNodes}><svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true" focusable="false"><path d="m8 6-5 6 5 6m8-12 5 6-5 6M12 8v8m-4-4h8"/></svg></button>}</div>
   <input ref={searchRef} aria-label={quick?'Search nodes to add':'Find sources, methods and tools'} type="search" value={query}
    onChange={event=>setQuery(event.target.value)} placeholder="Search nodes or categories" aria-controls={'wf-library-results-'+scope}
    onKeyDown={event=>{if(event.key==='ArrowDown'){event.preventDefault();focusFirst();}else if(event.key==='Enter'&&searching&&results.length){event.preventDefault();onAdd(results[0]);}}}/>
   <div className="wf-library-controls"><div className="wf-library-tabs" role="group" aria-label={quick?'Quick-add library view':'Node library view'}>
     <button type="button" aria-pressed={!favoriteOnly} onClick={()=>setFavoriteOnly(false)}>All</button>
     <button type="button" aria-pressed={favoriteOnly} onClick={()=>setFavoriteOnly(true)}>Favorites</button>
    </div><details className="wf-library-filters"><summary>Filters{category!=='all'||includePaid?' · active':''}</summary><div className="wf-library-filter-options">
     <label><span>Node type</span><select aria-label={quick?'Quick-add node category':'Node category'} value={category} onChange={event=>setCategory(event.target.value)}>
      <option value="all">All types</option>{activeGroups.map(([value,label])=><option key={value} value={value}>{label}</option>)}
     </select></label>
     <label className="wf-check wf-paid-toggle"><input type="checkbox" aria-label={quick?'Include paid / BYO in quick search':'Include paid / BYO'} checked={includePaid} onChange={event=>setIncludePaid(event.target.checked)}/><span>Include paid / BYO</span></label>
    </div></details></div>
  </header>
  <div ref={list} className="wf-palette-list wf-library-tree" id={'wf-library-results-'+scope} aria-label={quick?'Quick-add results':'Node library results'}
   onKeyDown={event=>{if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key)||!event.target.matches('[data-node-add]'))return;
    const buttons=[...list.current.querySelectorAll('[data-node-add]')].filter(button=>button.getClientRects().length),index=buttons.indexOf(event.target);
    const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:Math.max(0,Math.min(buttons.length-1,index+(event.key==='ArrowDown'?1:-1)));
    if(buttons[next]){event.preventDefault();buttons[next].focus();}}}>
   {!results.length?<p className="wf-empty">{favoriteOnly?'No matching favorites. Use the stars beside nodes to keep them here.':'No matching nodes. Try another name or category.'}</p>:
    flat?<div className="wf-library-items" role="list">{results.map(row)}</div>:
    tree.map(group=><details key={group.id} className="wf-library-group" data-tone={group.tone} open={expanded.has(group.id)} onToggle={event=>toggle(event,group.id)}>
     <summary><span>{group.label}</span><small>{group.count}</small></summary>
     {group.children.map(topic=><details key={topic.id} className="wf-library-group wf-library-subgroup" data-tone={group.tone} open={expanded.has(topic.id)} onToggle={event=>toggle(event,topic.id)}>
      <summary><span>{topic.label}</span><small>{topic.count}</small></summary><div className="wf-library-items" role="list">{topic.items.map(row)}</div>
     </details>)}
    </details>)}
  </div>
 </>;
}

export function QuickAdd({items,includePaid,setIncludePaid,favorites,onFavorite,onAdd,onClose,connectionLabel,error}){
 const dialog=useRef(null),search=useRef(null),portList=useRef(null),[query,setQuery]=useState(''),[category,setCategory]=useState('all'),[choice,setChoice]=useState(null);
 useEffect(()=>{const element=dialog.current,previous=document.activeElement;element.showModal();search.current?.focus();return()=>{if(element.open)element.close();if(previous?.isConnected)previous.focus({preventScroll:true});};},[]);
 useEffect(()=>{if(choice)portList.current?.querySelector('[data-connection-port]')?.focus();},[choice]);
 function choose(item){if(item.connectionPorts?.length>1)setChoice(item);else onAdd(item,item.connectionPorts?.[0]?.port);}
 return <dialog ref={dialog} className="wf-quick-add" aria-labelledby="wf-quick-add-title" onCancel={event=>{event.preventDefault();onClose();}}
  onClick={event=>{if(event.target===event.currentTarget)onClose();}}>
  <div className="wf-quick-add-header"><h2 id="wf-quick-add-title">{connectionLabel?'Add & connect':'Add a node'}</h2><button type="button" onClick={onClose} aria-label="Close node search">×</button></div>
  {connectionLabel&&<p className="wf-connect-context">{connectionLabel}</p>}{error&&<p className="wf-error" role="alert">{error}</p>}
  <div className="wf-quick-add-body">{choice?<section className="wf-connection-ports" ref={portList}><button type="button" onClick={()=>{setChoice(null);requestAnimationFrame(()=>search.current?.focus());}}>← Back to nodes</button><h3>{choice.name}</h3><p>Choose the {choice.connectionDirection} to connect.</p>{choice.connectionPorts.map(port=><button type="button" className="wf-connection-port" data-connection-port={port.port} key={port.port} onClick={()=>onAdd(choice,port.port)}><strong>{port.label}</strong><span>{port.port} · {port.type}</span></button>)}</section>:<NodeLibrary items={items} query={query} setQuery={setQuery} category={category} setCategory={setCategory}
   includePaid={includePaid} setIncludePaid={setIncludePaid} favorites={favorites} onFavorite={onFavorite} onAdd={choose} quick searchRef={search}/>}</div>
  <p className="wf-quick-add-help">Enter adds the first search result. Arrow keys browse results. Esc closes.</p>
 </dialog>;
}
