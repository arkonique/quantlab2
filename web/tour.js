'use strict';
(() => {
  const $ = (selector, root=document) => root.querySelector(selector);
  const state = {manifest:null,steps:[],progress:{status:'new',step_id:null,visited_step_ids:[]},visited:new Set(),loading:null,index:0,open:false,opening:false,pausing:false,completing:false,offered:false,chain:Promise.resolve(),failed:new Map(),saveError:'',highlight:null,navigation:0,offerTimer:null,manualRequest:0,manualId:null,manualDocument:null,returnFocus:null,pdfRequest:0,pdfDoc:null,pdfPage:1,pdfPages:0,pdfTitle:''};
  const routes = new Set(['overview','research','explorer','models','surface','rates','catalog','pricing','risk','backtest','paper','planning','fx','monitoring','experiments','settings','operations','security']);
  async function request(path, body) {
    const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-QuantLab-Client':'dashboard'},...(body===undefined?{}:{body:JSON.stringify(body)})});
    const value=await response.json();if(!response.ok)throw Error(value.error||`Request failed (${response.status})`);return value;
  }
  function element(tag,text,className) { const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(className)node.className=className;return node; }
  function button(text,action,className='ghost') { const node=element('button',text,'button '+className);node.type='button';node.addEventListener('click',action);return node; }
  function applyProgress(value,reset=false) {
    const progress=value?.progress||value;if(!progress||typeof progress.status!=='string')return;
    state.progress=progress;if(reset)state.visited.clear();for(const id of progress.visited_step_ids||[])state.visited.add(id);renderProgress();
  }
  async function load() {
    if(state.manifest)return state.manifest;if(state.loading)return state.loading;
    state.loading=request('/api/learning').then(manifest=>{
      if(!Array.isArray(manifest.chapters)||!manifest.chapters.length)throw Error('The guided tour is unavailable.');
      state.manifest=manifest;state.steps=[];
      manifest.chapters.forEach((chapter,chapterIndex)=>(chapter.steps||[]).forEach(step=>{if(typeof step.id==='string')state.steps.push({...step,chapterIndex});}));
      if(!state.steps.length)throw Error('The guided tour has no steps.');applyProgress(manifest.progress||{status:'new',visited_step_ids:[]});return manifest;
    }).catch(error=>{state.manifest=null;throw error;}).finally(()=>state.loading=null);return state.loading;
  }
  function progressKey(body){return body.action+':'+(body.step_id||'');}
  function saveProgress(action,stepId) {
    const body={action,...(stepId?{step_id:stepId}:{})};
    // Serialize visits so older responses cannot replace the resume position.
    const operation=state.chain.then(async()=>{
      try {
        const progress=await request('/api/learning/progress',body);state.failed.delete(progressKey(body));
        if(action!=='visit')for(const [key,value] of state.failed)if(value.action!=='visit')state.failed.delete(key);
        if(action==='reset')state.failed.clear();state.saveError=state.failed.size?'Some tour progress has not been saved.':'';applyProgress(progress,action==='reset');return progress;
      } catch(error) {if(action==='visit')state.failed.set(progressKey(body),body);state.saveError='Tour progress was not saved. '+error.message;renderProgress();throw error;}
    });state.chain=operation.catch(()=>{});return operation;
  }
  async function retryProgress() {await state.chain;for(const body of [...state.failed.values()])await saveProgress(body.action,body.step_id);}
  function estimate() {
    const value=state.manifest?.estimated_minutes,min=typeof value==='number'?value:value?.min,max=typeof value==='number'?value:value?.max;
    return Number.isFinite(min)?`${min}${Number.isFinite(max)&&max!==min?'–'+max:''} minutes`:'a full session';
  }
  function coverage() {
    const methods=new Set(state.steps.map(step=>step.method_id).filter(Boolean)),sources=new Set(state.steps.map(step=>step.source_id).filter(Boolean));
    return `${state.manifest.chapters.length} topics${methods.size?' · '+methods.size+' implemented methods':''}${sources.size?' · '+sources.size+' data sources':''} · ${state.steps.length} steps`;
  }
  function closeModal(id) { const dialog=$(id);if(dialog?.open)dialog.close(); }
  function makeDialog(id,title) {
    const dialog=element('dialog');dialog.id=id;dialog.setAttribute('aria-labelledby',id+'-title');
    const heading=element('div',undefined,'dialog-heading'),name=element('h2',title);name.id=id+'-title';heading.append(name,button('×',()=>dialog.close(),'tour-close icon-button'));heading.lastChild.setAttribute('aria-label','Close '+title.toLowerCase());dialog.append(heading);document.body.append(dialog);return dialog;
  }
  function ensureOffer() {
    if($('#tour-offer'))return;const dialog=makeDialog('tour-offer','Guided tour');$('.tour-close',dialog).remove();
    dialog.append(element('p',undefined,'tour-estimate'),element('p',undefined,'tour-coverage'),element('p',undefined,'tour-estimate-note small-text muted'),element('p','Walk through each feature at your own pace. You can pause and resume. Models, feeds and portfolio actions run only when you choose their controls.','small-text'));
    const error=element('div',undefined,'tour-error');error.id='tour-offer-error';error.setAttribute('role','alert');dialog.append(error);
    const actions=element('div',undefined,'dialog-actions');actions.append(button("Don't show again",()=>offerChoice('decline')),button('Not now',()=>offerChoice('later')),button('Start tour',()=>offerChoice('accept'),'primary'));dialog.append(actions);
    dialog.addEventListener('cancel',event=>{event.preventDefault();offerChoice('later');});
  }
  async function offerChoice(action) {
    const dialog=$('#tour-offer');if(dialog.dataset.busy==='true')return;dialog.dataset.busy='true';for(const node of dialog.querySelectorAll('button'))node.disabled=true;$('#tour-offer-error').textContent='';
    try{await saveProgress(action);state.offered=true;dialog.close();if(action==='accept')await open();}
    catch(error){$('#tour-offer-error').textContent=error.message;}
    finally{dialog.dataset.busy='false';for(const node of dialog.querySelectorAll('button'))node.disabled=false;}
  }
  function offerWhenReady() {
    clearTimeout(state.offerTimer);state.offerTimer=setTimeout(async()=>{
      if(state.offered||state.open||!window.QuantLabApp?.isTourReady?.())return;
      try {
        await load();if(state.offered||state.open||!window.QuantLabApp?.isTourReady?.()||['declined','complete'].includes(state.progress.status))return;
        ensureOffer();const dialog=$('#tour-offer'),resume=state.visited.size>0;
        $('#tour-offer-title').textContent=resume?'Resume guided tour':'Explore QuantLab2';$('.tour-estimate',dialog).textContent=`Allow ${estimate()} for the complete tour.`;$('.tour-coverage',dialog).textContent=coverage();$('.tour-estimate-note',dialog).textContent=state.manifest.estimate_note||'';$('.primary',dialog).textContent=resume?'Resume tour':'Start tour';state.offered=true;dialog.showModal();
      } catch { /* Help remains available if first-launch loading is interrupted. */ }
    },180);
  }
  function ensurePanel() {
    if($('#quantlab-tour'))return;
    const panel=element('aside');panel.id='quantlab-tour';panel.hidden=true;panel.setAttribute('role','dialog');panel.setAttribute('aria-modal','false');panel.setAttribute('aria-labelledby','tour-step-title');
    const heading=element('div',undefined,'tour-panel-heading'),label=element('span','Guided tour','tour-eyebrow');
    heading.append(label,button('Minimize',()=>{panel.classList.toggle('tour-collapsed');$('#tour-minimize').textContent=panel.classList.contains('tour-collapsed')?'Expand':'Minimize';},'ghost small'),button('Pause',pause,'ghost small'));heading.children[1].id='tour-minimize';heading.children[2].id='tour-pause';panel.append(heading);
    const content=element('div',undefined,'tour-panel-content'),selectors=element('div',undefined,'tour-index');
    const chapterLabel=element('label','Topic'),chapter=element('select');chapter.id='tour-chapter';chapter.setAttribute('aria-label','Tour topic');chapterLabel.append(chapter);
    const stepLabel=element('label','Step'),stepSelect=element('select');stepSelect.id='tour-step';stepSelect.setAttribute('aria-label','Tour step');stepLabel.append(stepSelect);selectors.append(chapterLabel,stepLabel);content.append(selectors);
    chapter.addEventListener('change',()=>{const index=state.steps.findIndex(step=>step.chapterIndex===Number(chapter.value));showStep(index);});stepSelect.addEventListener('change',()=>showStep(Number(stepSelect.value)));
    const title=element('h2');title.id='tour-step-title';title.tabIndex=-1;const body=element('div',undefined,'tour-body');body.id='tour-step-body';
    const target=element('p',undefined,'tour-target-status small-text muted');target.id='tour-target-status';target.setAttribute('role','status');
    const artifacts=element('div',undefined,'form-actions');artifacts.id='tour-step-actions';content.append(title,body,target,artifacts);panel.append(content);
    const footer=element('div',undefined,'tour-panel-footer'),progress=element('progress');progress.id='tour-progress';progress.setAttribute('aria-label','Visited tour steps');
    const count=element('span',undefined,'small-text muted');count.id='tour-progress-count';const actions=element('div',undefined,'form-actions');
    const back=button('Back',()=>showStep(state.index-1),'ghost small');back.id='tour-back';const next=button('Next',nextStep,'primary small');next.id='tour-next';actions.append(back,count,next);footer.append(progress,actions);
    const error=element('div',undefined,'tour-error');error.id='tour-progress-error';error.setAttribute('role','alert');footer.append(error);panel.append(footer);document.body.append(panel);
    panel.addEventListener('keydown',event=>{if(event.key==='Escape'){event.preventDefault();pause();}else if(event.altKey&&event.key==='ArrowRight'){event.preventDefault();nextStep();}else if(event.altKey&&event.key==='ArrowLeft'){event.preventDefault();showStep(state.index-1);}});
  }
  function renderProgress() {
    if(!$('#quantlab-tour')||!state.steps.length)return;const known=new Set(state.steps.map(step=>step.id)),count=[...state.visited].filter(id=>known.has(id)).length;
    $('#tour-progress').max=state.steps.length;$('#tour-progress').value=count;$('#tour-progress-count').textContent=`${count} / ${state.steps.length} visited`;
    const openingOrCompleting=state.opening||state.completing;$('#tour-back').disabled=openingOrCompleting||state.index===0;$('#tour-next').disabled=openingOrCompleting;$('#tour-chapter').disabled=openingOrCompleting;$('#tour-step').disabled=openingOrCompleting;$('#tour-pause').disabled=openingOrCompleting||state.pausing;$('#tour-next').textContent=state.index===state.steps.length-1?(count===state.steps.length?'Finish tour':'Review remaining'):'Next';
    const error=$('#tour-progress-error');error.replaceChildren();if(state.saveError){error.append(element('span',state.saveError));if(state.failed.size)error.append(button('Retry saving',()=>retryProgress().catch(()=>{}),'ghost small'));}
  }
  function clearHighlight() {if(state.highlight){state.highlight.classList.remove('quantlab-tour-target');state.highlight=null;}}
  function targetFor(step) {try{const target=step.target?document.querySelector(step.target):null,rect=target?.getBoundingClientRect();return target&&rect.width>0&&rect.height>0&&getComputedStyle(target).visibility!=='hidden'?target:null;}catch{return null;}}
  function highlight(version,attempt=0) {
    if(!state.open||version!==state.navigation)return;const step=state.steps[state.index],target=targetFor(step);clearHighlight();
    if(target){state.highlight=target;target.classList.add('quantlab-tour-target');$('#tour-target-status').textContent='';target.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});}
    else if(step.target&&attempt<20)setTimeout(()=>highlight(version,attempt+1),150);
    else $('#tour-target-status').textContent=step.target?'Control not visible in this view.':'';
  }
  async function showStep(index,{navigate=true,initial=false}={}) {
    if(!state.open||state.completing||(state.opening&&!initial)||index<0||index>=state.steps.length)return;state.index=index;const step=state.steps[index],version=++state.navigation;clearHighlight();
    const chapter=$('#tour-chapter'),stepSelect=$('#tour-step');chapter.replaceChildren();state.manifest.chapters.forEach((item,i)=>{const option=element('option',item.title);option.value=String(i);chapter.append(option);});chapter.value=String(step.chapterIndex);
    stepSelect.replaceChildren();state.steps.forEach((item,i)=>{if(item.chapterIndex===step.chapterIndex){const option=element('option',item.title);option.value=String(i);stepSelect.append(option);}});stepSelect.value=String(index);
    $('#tour-step-title').textContent=step.title;$('#tour-step-body').replaceChildren(...String(step.body||'').split(/\n\s*\n/).map(text=>element('p',text)));$('#tour-target-status').textContent='';
    const artifacts=$('#tour-step-actions');artifacts.replaceChildren();for(const action of step.actions||[]){if(['demo','artifact'].includes(action.kind)&&typeof action.artifact_id==='string'&&typeof window.QuantLabApp?.openArtifact==='function')artifacts.append(button(action.label||'Open demo',()=>window.QuantLabApp.openArtifact(action.artifact_id),'ghost small'));}
    state.visited.add(step.id);renderProgress();saveProgress('visit',step.id).catch(()=>{});$('#tour-step-title').focus({preventScroll:true});
    if(navigate){try{if(step.method_id&&window.QuantLabApp?.openModel)await window.QuantLabApp.openModel(step.method_id);else if(step.source_id&&window.QuantLabApp?.openSource)await window.QuantLabApp.openSource(step.source_id);else{const route=String(step.route||'').replace(/^#/,'');if(routes.has(route))await window.QuantLabApp?.navigate?.(route);}}catch{if(version===state.navigation)$('#tour-target-status').textContent='Open this feature from the workspace navigation.';}}
    if(version===state.navigation)requestAnimationFrame(()=>highlight(version));
  }
  async function open() {
    if(state.opening)return;state.opening=true;
    try {
      await load();closeModal('#tour-help');closeModal('#tour-offer');closeModal('#tour-manuals');ensurePanel();state.offered=true;
      if(state.open){$('#tour-step-title').focus();return;}
      if(!['accepted','complete'].includes(state.progress.status))await saveProgress('accept');
      state.returnFocus=document.activeElement;state.open=true;$('#quantlab-tour').hidden=false;
      const resume=state.steps.findIndex(step=>step.id===state.progress.step_id);await showStep(resume>=0?resume:0,{initial:true});
    }catch(error){showHelp(error.message);}finally{state.opening=false;renderProgress();}
  }
  function hidePanel(){
    state.open=false;
    state.navigation++;
    clearHighlight();
    $('#quantlab-tour').hidden=true;
  }
  async function pause() {
    if(!state.open||state.opening||state.completing||state.pausing)return;state.pausing=true;$('#tour-pause').disabled=true;
    try {await saveProgress('later',state.steps[state.index]?.id);hidePanel();state.returnFocus?.isConnected&&state.returnFocus.focus();}
    catch { /* Keep the visible retry control available. */ }
    finally{state.pausing=false;renderProgress();}
  }
  async function nextStep() {
    if(!state.open||state.opening||state.completing)return;if(state.index<state.steps.length-1){showStep(state.index+1);return;}
    const missing=state.steps.findIndex(step=>!state.visited.has(step.id));if(missing>=0){showStep(missing);return;}
    const next=$('#tour-next');if(next.disabled)return;state.completing=true;renderProgress();
    try{await retryProgress();await saveProgress('complete',state.steps[state.index].id);hidePanel();showHelp('Tour complete. You can revisit any topic or open the manuals.');}
    catch { /* Finish remains available after an explicit save failure. */ }finally{state.completing=false;renderProgress();}
  }
  async function restart() {try{await saveProgress('reset');state.index=0;closeModal('#tour-help');if(state.open){await saveProgress('accept');showStep(0);}else await open();}catch(error){showHelp(error.message);}}
  async function showHelp(message='') {
    let dialog=$('#tour-help');if(!dialog){dialog=makeDialog('tour-help','Help');const body=element('div');body.id='tour-help-content';dialog.append(body);}
    const content=$('#tour-help-content');content.replaceChildren(element('p','Loading…','small-text muted'));if(!dialog.open)dialog.showModal();
    try {await load();content.replaceChildren();if(message)content.append(element('p',message,'small-text'));content.append(element('p',`Complete tour: ${estimate()}.`,'tour-estimate'),element('p',coverage(),'small-text muted'));
      const actions=element('div',undefined,'tour-help-actions');actions.append(button(state.visited.size?'Resume / revisit tour':'Start guided tour',open,'primary'),button('Manuals',()=>showManuals(),'ghost'));if(state.visited.size)actions.append(button('Restart tour',restart,'ghost'));content.append(actions);
    }catch(error){content.replaceChildren(element('p',error.message,'tour-error'),button('Retry',()=>showHelp(),'ghost'));}
  }
  const GREEK={alpha:'α',beta:'β',gamma:'γ',delta:'δ',epsilon:'ε',varepsilon:'ε',theta:'θ',lambda:'λ',mu:'μ',nu:'ν',pi:'π',rho:'ρ',sigma:'σ',tau:'τ',phi:'φ',chi:'χ',psi:'ψ',omega:'ω',Delta:'Δ',Sigma:'Σ',Omega:'Ω',infty:'∞',times:'×',cdot:'·',pm:'±',mp:'∓',le:'≤',ge:'≥',ne:'≠',neq:'≠',to:'→',rightarrow:'→',leftarrow:'←',ln:'ln',log:'log',exp:'exp',sum:'∑',prod:'∏'};
  function appendMath(parent, source){
    const span=document.createElement('span');span.className='tour-math';
    const s=String(source);let i=0;
    const readGroup=()=>{if(s[i]!=='{')return '';i++;let depth=1,out='';while(i<s.length&&depth){const ch=s[i++];if(ch==='{'){depth++;out+='{';}else if(ch==='}'){depth--;if(depth)out+='}';}else out+=ch;}return out;};
    while(i<s.length){
      const ch=s[i];
      if(ch==='\\'){
        i++;let cmd='';while(i<s.length&&/[A-Za-z]/.test(s[i]))cmd+=s[i++];
        if(cmd==='text'||cmd==='mathrm'||cmd==='operatorname'||cmd==='textbf')appendMath(span,readGroup());
        else if(cmd==='frac'){const top=document.createElement('span');appendMath(top,readGroup());const bottom=document.createElement('span');appendMath(bottom,readGroup());span.append(top,document.createTextNode('/'),bottom);}
        else if(cmd==='hat'||cmd==='tilde'||cmd==='bar')appendMath(span,readGroup()||(s[i]||''));
        else span.append(document.createTextNode(Object.prototype.hasOwnProperty.call(GREEK,cmd)?GREEK[cmd]:cmd));
        continue;
      }
      if(ch==='_'||ch==='^'){
        i++;const tag=document.createElement(ch==='^'?'sup':'sub');
        if(s[i]==='{')appendMath(tag,readGroup());
        else if(s[i]==='\\'){i++;let cmd='';while(i<s.length&&/[A-Za-z]/.test(s[i]))cmd+=s[i++];tag.textContent=Object.prototype.hasOwnProperty.call(GREEK,cmd)?GREEK[cmd]:cmd;}
        else if(s[i])tag.textContent=s[i++];
        span.append(tag);continue;
      }
      if(ch!=='{'&&ch!=='}')span.append(document.createTextNode(ch));
      i++;
    }
    parent.append(span);
  }
  function appendLink(parent, label, href){
    if(/^(https?:\/\/|mailto:)/i.test(href)&&!/[\s<>"']/.test(href)){
      const link=document.createElement('a');link.href=href;link.target='_blank';link.rel='noreferrer noopener';appendInline(link,label);parent.append(link);return;
    }
    parent.append(document.createTextNode(label));
  }
  function appendInline(parent, source){
    const input=String(source);
    const pattern=/(\*\*([^*]+)\*\*|`([^`]+)`|(?<!\*)\*([^*\n]+)\*(?!\*)|\[([^\]]+)\]\(([^)\s]+)\)|\$([^$\n]+)\$)/g;
    let last=0,match;
    while((match=pattern.exec(input))){
      if(match.index>last)parent.append(document.createTextNode(input.slice(last,match.index)));
      if(match[2]!==undefined){const strong=document.createElement('strong');strong.textContent=match[2];parent.append(strong);}
      else if(match[3]!==undefined){const code=document.createElement('code');code.textContent=match[3];parent.append(code);}
      else if(match[4]!==undefined){const em=document.createElement('em');em.textContent=match[4];parent.append(em);}
      else if(match[5]!==undefined)appendLink(parent,match[5],match[6]);
      else if(match[7]!==undefined)appendMath(parent,match[7]);
      last=match.index+match[0].length;
    }
    if(last<input.length)parent.append(document.createTextNode(input.slice(last)));
  }
  function rich(tag, source, className){
    const node=document.createElement(tag);if(className)node.className=className;appendInline(node,source);return node;
  }
  function manualImage(alt, target){
    const figure=document.createElement('figure');figure.className='tour-manual-figure';
    const name=/^images\/([A-Za-z0-9][A-Za-z0-9_.-]{0,127})$/.exec(String(target).trim());
    if(!name){figure.append(element('p','Bundled image path is not available.','small-text muted'));return figure;}
    const img=document.createElement('img');img.alt=alt||name[1];img.src='/api/manual-images/'+encodeURIComponent(name[1]);figure.append(img);
    if(alt)figure.append(element('figcaption',alt));return figure;
  }
  function markdownTable(rows){
    const parsed=rows.map(line=>line.trim().replace(/^\|/,'').replace(/\|$/,'').split('|').map(cell=>cell.trim()));
    const bodyRows=parsed.filter(cells=>!cells.every(cell=>/^:?-{3,}:?$/.test(cell.replace(/\s/g,''))));
    const table=document.createElement('table');table.className='tour-manual-table';
    if(!bodyRows.length)return table;
    const head=document.createElement('thead'),body=document.createElement('tbody');
    bodyRows.forEach((cells,index)=>{
      const tr=document.createElement('tr');
      cells.forEach(cell=>{const td=document.createElement(index===0?'th':'td');appendInline(td,cell);tr.append(td);});
      (index===0?head:body).append(tr);
    });
    table.append(head,body);return table;
  }
  function markdown(documentText) {
    const fragment=document.createDocumentFragment(),lines=String(documentText).split(/\r?\n/);let paragraph=[],code=null,list=null,table=[];
    const flush=()=>{if(paragraph.length){fragment.append(rich('p',paragraph.join(' ')));paragraph=[];}list=null;};
    const flushTable=()=>{if(table.length){fragment.append(markdownTable(table));table=[];}};
    for(const line of lines){
      if(/^\s*```/.test(line)){flush();flushTable();if(code){fragment.append(element('pre',code.join('\n'),'tour-manual-code'));code=null;}else code=[];continue;}
      if(code){code.push(line);continue;}
      if(/^\s*\|.*\|\s*$/.test(line)){flush();table.push(line);continue;}flushTable();
      const image=/^\s*!\[([^\]]*)\]\(([^)]+)\)\s*$/.exec(line);
      const heading=/^(#{1,6})\s+(.+)$/.exec(line),bullet=/^\s*(?:[-*+]\s+|\d+[.)]\s+)(.+)$/.exec(line);
      if(image){flush();fragment.append(manualImage(image[1],image[2]));}
      else if(/^---+\s*$/.test(line)||/^\*\*\*+\s*$/.test(line)){flush();fragment.append(document.createElement('hr'));}
      else if(heading){flush();fragment.append(rich('h'+Math.min(heading[1].length+1,6),heading[2]));}
      else if(bullet){if(paragraph.length){fragment.append(rich('p',paragraph.join(' ')));paragraph=[];}if(!list){list=element(/^\s*\d/.test(line)?'ol':'ul');fragment.append(list);}list.append(rich('li',bullet[1]));}
      else if(!line.trim()){flush();}
      else if(/^>\s?/.test(line)){flush();fragment.append(rich('blockquote',line.replace(/^>\s?/,'')));}
      else{list=null;paragraph.push(line);}
    }
    flush();flushTable();if(code)fragment.append(element('pre',code.join('\n'),'tour-manual-code'));return fragment;
  }
  function downloadManual() {
    if(!state.manualDocument)return;const blob=new Blob([state.manualDocument.markdown],{type:'text/markdown;charset=utf-8'}),url=URL.createObjectURL(blob),link=element('a');link.href=url;link.download=/^[a-z0-9_-]+\.md$/i.test(state.manualDocument.filename||'')?state.manualDocument.filename:(state.manualId||'manual').replace(/[^a-z0-9_-]/gi,'-')+'.md';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  async function readManual(id) {
    const version=++state.manualRequest;state.manualId=id;state.manualDocument=null;$('#tour-manual-download').disabled=true;const content=$('#tour-manual-content');content.replaceChildren(element('p','Loading manual…','small-text muted'));
    for(const node of $('#tour-manual-index').querySelectorAll('button'))node.setAttribute('aria-current',String(node.dataset.manualId===id));
    try{const value=await request('/api/manuals/'+encodeURIComponent(id));if(version!==state.manualRequest||state.manualId!==id)return;state.manualDocument=value;content.replaceChildren(element('h2',value.title),markdown(value.markdown));$('#tour-manual-download').disabled=false;content.scrollTop=0;content.focus({preventScroll:true});}
    catch(error){if(version===state.manualRequest)content.replaceChildren(element('p',error.message,'tour-error'),button('Retry',()=>readManual(id),'ghost'));}
  }
  let pdfjsLoading=null;
  function ensurePdfJs(){
    if(window.pdfjsLib)return Promise.resolve(window.pdfjsLib);
    if(pdfjsLoading)return pdfjsLoading;
    pdfjsLoading=new Promise((resolve,reject)=>{
      const script=document.createElement('script');script.src='/vendor/pdfjs/3.11.174/pdf.min.js';
      script.onload=()=>{if(!window.pdfjsLib){reject(Error('The PDF renderer did not load.'));return;}window.pdfjsLib.GlobalWorkerOptions.workerSrc='/vendor/pdfjs/3.11.174/pdf.worker.min.js';resolve(window.pdfjsLib);};
      script.onerror=()=>reject(Error('The PDF renderer did not load.'));
      document.head.append(script);
    }).catch(error=>{pdfjsLoading=null;throw error;});
    return pdfjsLoading;
  }
  function pdfStatus(text){const node=$('#tour-pdf-status');if(node)node.textContent=text;const prev=$('#tour-pdf-prev'),next=$('#tour-pdf-next');if(prev)prev.disabled=state.pdfPage<=1;if(next)next.disabled=!state.pdfPages||state.pdfPage>=state.pdfPages;}
  async function renderPdfPage(){
    const version=state.pdfRequest,doc=state.pdfDoc,canvas=$('#tour-pdf-canvas');if(!doc||!canvas)return;
    pdfStatus(state.pdfTitle+' · page '+state.pdfPage+' of '+state.pdfPages);
    try{
      const page=await doc.getPage(state.pdfPage);if(version!==state.pdfRequest)return;
      const base=page.getViewport({scale:1}),width=Math.max(280,Math.floor(($('#tour-pdf-view')?.clientWidth||base.width)-2));
      const viewport=page.getViewport({scale:width/base.width}),ratio=window.devicePixelRatio||1;
      canvas.width=Math.floor(viewport.width*ratio);canvas.height=Math.floor(viewport.height*ratio);canvas.style.width=Math.floor(viewport.width)+'px';canvas.style.height=Math.floor(viewport.height)+'px';
      const context=canvas.getContext('2d');context.setTransform(1,0,0,1,0,0);context.clearRect(0,0,canvas.width,canvas.height);
      await page.render({canvasContext:context,viewport,transform:ratio===1?null:[ratio,0,0,ratio,0,0]}).promise;
      if(version===state.pdfRequest)pdfStatus(state.pdfTitle+' · page '+state.pdfPage+' of '+state.pdfPages);
    }catch(error){if(version===state.pdfRequest)pdfStatus(error.message||'This page could not be drawn.');}
  }
  function stepPdf(delta){if(!state.pdfDoc)return;const page=Math.min(state.pdfPages,Math.max(1,state.pdfPage+delta));if(page===state.pdfPage)return;state.pdfPage=page;renderPdfPage();}
  async function openPdfManual(entry){
    const version=++state.pdfRequest;state.pdfTitle=entry.title||entry.filename||'PDF manual';state.pdfPage=1;state.pdfPages=0;pdfStatus('Opening '+state.pdfTitle+'…');
    for(const node of $('#tour-pdf-list').querySelectorAll('button'))node.setAttribute('aria-current',String(node.dataset.pdfId===entry.id));
    try{
      const response=await fetch(entry.url,{credentials:'same-origin'});if(!response.ok)throw Error('PDF is unavailable; repair the application installation.');
      const data=await response.arrayBuffer();if(version!==state.pdfRequest)return;
      const lib=await ensurePdfJs();if(version!==state.pdfRequest)return;
      const options={data,standardFontDataUrl:'/vendor/pdfjs/3.11.174/standard_fonts/',disableRange:true,disableStream:true};
      let doc;try{doc=await lib.getDocument(options).promise;}catch{doc=await lib.getDocument({...options,disableWorker:true}).promise;}
      if(version!==state.pdfRequest){doc.destroy?.();return;}
      state.pdfDoc?.destroy?.();state.pdfDoc=doc;state.pdfPages=doc.numPages;state.pdfPage=1;await renderPdfPage();
    }catch(error){if(version===state.pdfRequest)pdfStatus(error.message||'The PDF could not be opened.');}
  }
  async function showPDFManuals(){
    closeModal('#tour-manuals');let dialog=$('#tour-pdfs');
    if(!dialog){
      dialog=makeDialog('tour-pdfs','Illustrated PDF manuals');dialog.classList.add('tour-pdf-dialog');
      dialog.append(element('p','Read a PDF manual here. The page stays inside QuantLab2.','small-text muted'));
      const layout=element('div',undefined,'tour-pdf-layout'),list=element('div',undefined,'tour-manual-index');list.id='tour-pdf-list';
      const view=element('div',undefined,'tour-pdf-view');view.id='tour-pdf-view';const canvas=document.createElement('canvas');canvas.id='tour-pdf-canvas';
      const nav=element('div',undefined,'tour-pdf-nav'),prev=button('Previous page',()=>stepPdf(-1),'ghost'),next=button('Next page',()=>stepPdf(1),'ghost'),status=element('p','Choose a manual.','small-text muted');
      prev.id='tour-pdf-prev';next.id='tour-pdf-next';status.id='tour-pdf-status';prev.disabled=true;next.disabled=true;nav.append(prev,status,next);view.append(canvas,nav);layout.append(list,view);
      dialog.append(layout,button('Close',()=>dialog.close(),'primary'));
      dialog.addEventListener('close',()=>{state.pdfRequest++;state.pdfDoc?.destroy?.();state.pdfDoc=null;state.pdfPages=0;});
    }
    if(!dialog.open)dialog.showModal();const list=$('#tour-pdf-list');list.replaceChildren(element('p','Loading PDFs…'));
    try{const entries=await request('/api/manual-pdfs');list.replaceChildren();for(const entry of entries){const control=button(entry.title,()=>openPdfManual(entry),'ghost');control.dataset.pdfId=entry.id;control.disabled=!entry.available;if(!entry.available)control.textContent+=' · unavailable';list.append(control);}}
    catch(error){list.replaceChildren(element('p',error.message,'tour-error'));}
  }
  async function showManuals(id) {
    closeModal('#tour-help');let dialog=$('#tour-manuals');if(!dialog){dialog=makeDialog('tour-manuals','Manuals');const layout=element('div',undefined,'tour-manual-layout'),index=element('nav');index.id='tour-manual-index';index.setAttribute('aria-label','Manuals');const content=element('article');content.id='tour-manual-content';content.tabIndex=-1;layout.append(index,content);const actions=element('div',undefined,'dialog-actions'),download=button('Download Markdown',downloadManual,'ghost');download.id='tour-manual-download';download.disabled=true;actions.append(download,button('PDF manuals',showPDFManuals,'ghost'),button('Close',()=>dialog.close(),'primary'));dialog.append(layout,actions);dialog.addEventListener('close',()=>{state.manualRequest++;});}
    if(!dialog.open)dialog.showModal();$('#tour-manual-content').replaceChildren(element('p','Loading manuals…','small-text muted'));
    try{await load();if(!dialog.open)return;const index=$('#tour-manual-index');index.replaceChildren();const manuals=state.manifest.manuals||[];for(const manual of manuals){const entry=button(manual.title,()=>readManual(manual.id),'ghost');entry.dataset.manualId=manual.id;index.append(entry);}const selected=manuals.find(item=>item.id===id)||manuals.find(item=>item.id===state.manualId)||manuals[0];if(selected)await readManual(selected.id);else $('#tour-manual-content').replaceChildren(element('p','No manuals are available.'));}
    catch(error){$('#tour-manual-content').replaceChildren(element('p',error.message,'tour-error'),button('Retry',()=>showManuals(id),'ghost'));}
  }
  function onNavigation() {if(state.open){const version=++state.navigation;clearHighlight();requestAnimationFrame(()=>highlight(version));}}
  window.QuantLabTour={offerWhenReady,open,showManuals,onNavigation};
  $('#help-tour')?.addEventListener('click',()=>showHelp());$('#manuals-open')?.addEventListener('click',event=>{event.preventDefault();showManuals();});
  document.addEventListener('close',offerWhenReady,true);
})();
