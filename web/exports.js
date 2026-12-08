'use strict';
(() => {
  const $=(selector,root=document)=>root.querySelector(selector);
  let dialog,artifact=null,busy=false,loadVersion=0;
  const ruleFields = [
    ['fast','Fast SMA window',5,1,100000,1],
    ['slow','Slow SMA window',20,2,100000,1],
    ['commission_bps','Commission (bps)',1,0,1000,'any'],
    ['slippage_bps','Slippage (bps)',1,0,1000,'any'],
    ['initial_cash','Initial capital',100000,.01,1e12,'any'],
    ['periods_per_year','Periods per year',252,1,100000,'any'],
    ['confidence','Confidence',.95,.5,.999999,'any']
  ];
  const element=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
  const button=(text,action,cls='ghost')=>{const node=element('button',text,'button '+cls);node.type='button';node.addEventListener('click',action);return node;};
  async function api(path,body){const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-QuantLab-Client':'dashboard'},...(body===undefined?{}:{body:JSON.stringify(body)})});const value=await response.json();if(!response.ok)throw Error(value.error||'Export request failed');return value;}
  function field(id,label,type='text',value='') {const wrap=element('div',undefined,'field'),name=element('label',label),input=element('input');name.htmlFor=id;input.id=id;input.type=type;input.value=value;wrap.append(name,input);return wrap;}
  function choice(id,label,values){const wrap=element('div',undefined,'field'),name=element('label',label),select=element('select');name.htmlFor=id;select.id=id;for(const [value,text] of values){const option=element('option',text);option.value=value;select.append(option);}wrap.append(name,select);return wrap;}
  function download(content,filename,type='text/plain'){const url=URL.createObjectURL(new Blob([content],{type:type+';charset=utf-8'})),link=element('a');link.href=url;link.download=filename;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  function equivalent(left,right){
    if(left===right)return true;
    if(!left||!right||typeof left!=='object'||typeof right!=='object'||Array.isArray(left)!==Array.isArray(right))return false;
    const a=Object.keys(left).sort(),b=Object.keys(right).sort();
    return a.length===b.length&&a.every((key,index)=>key===b[index]&&equivalent(left[key],right[key]));
  }
  function syncFormControls(){
    const saved=$('#export-source').value==='receipt';
    $('#export-generate').disabled=busy;
    for(const input of $('#strategy-export-form').querySelectorAll('input,select'))input.disabled=busy;
    $('#export-receipt-fields').hidden=!saved;
    $('#export-rule-fields').hidden=saved;
    // Inactive inputs must not participate in browser form validation.
    for(const input of $('#export-receipt-fields').querySelectorAll('input'))input.disabled=!saved||busy;
    for(const input of $('#export-rule-fields').querySelectorAll('input'))input.disabled=saved||busy;
  }
  function sourceChanged(){syncFormControls();clearArtifact();}
  function clearArtifact(){artifact=null;$('#export-result').hidden=true;$('#export-error').textContent='';}
  function create(){
    if(dialog)return;
    dialog=element('dialog');dialog.id='strategy-export-dialog';dialog.setAttribute('aria-labelledby','strategy-export-title');
    const heading=element('div',undefined,'dialog-heading'),title=element('h2','Export hypothesis');title.id='strategy-export-title';heading.append(title,button('×',()=>{if(!busy)dialog.close();},'icon-button'));heading.lastChild.setAttribute('aria-label','Close export');
    const form=element('form');form.id='strategy-export-form';form.append(element('p','Supported rule: single-series, long/cash SMA. Broker scripts retrieve data and generate signals.','small-text'));
    const grid=element('div',undefined,'form-grid');grid.append(choice('export-source','Rule source',[['receipt','Verified saved backtest'],['spec','Explicit SMA rule']]),choice('export-target','Target',[['tradingview','TradingView · Pine v6'],['ibkr','IBKR · Python signals'],['questrade','Questrade · Python signals']]));form.append(grid);
    const receipts=element('div');receipts.id='export-receipt-fields';const receiptField=field('export-receipt','Backtest receipt ID');$('input',receiptField).setAttribute('list','export-receipt-list');const datalist=element('datalist');datalist.id='export-receipt-list';receiptField.append(datalist);receipts.append(receiptField,element('p','Enter any retained backtest ID. Suggestions show recent runs. Free-form notes and other models require a supported translator.','small-text muted'));form.append(receipts);
    const rules=element('div',undefined,'form-grid');rules.id='export-rule-fields';
    for(const [id,label,value,min,max,step] of ruleFields){const entry=field('export-'+id,label,'number',String(value)),input=$('input',entry);input.min=min;input.max=max;input.step=step;rules.append(entry);}
    rules.append(field('export-symbol','Symbol label · optional'));form.append(rules);
    const actions=element('div',undefined,'form-actions'),generate=element('button','Generate script','button primary');generate.id='export-generate';generate.type='submit';actions.append(generate,button('Cancel',()=>dialog.close()));form.append(actions);
    const error=element('p',undefined,'export-error');error.id='export-error';error.setAttribute('role','alert');form.append(error);
    const result=element('section');result.id='export-result';result.hidden=true;
    const scope=element('p',undefined,'small-text');scope.id='export-validation';result.append(scope);
    const limits=element('details'),summary=element('summary','Scope and differences'),list=element('ul');list.id='export-limitations';limits.append(summary,list);result.append(limits);
    const code=element('textarea');code.id='export-code';code.readOnly=true;code.spellcheck=false;code.rows=18;code.setAttribute('aria-label','Generated script source');result.append(code);
    // Preserve canonical bytes: reserializing JSON changes values such as 1.0.
    const downloads=element('div',undefined,'form-actions');downloads.append(button('Download script',()=>artifact&&download(artifact.content,artifact.filename),'primary'),button('Download manifest',()=>artifact&&download(artifact.manifest_json,artifact.filename+'.manifest.json','application/json')));result.append(downloads);
    dialog.append(heading,form,result);document.body.append(dialog);
    dialog.addEventListener('cancel',event=>{if(busy)event.preventDefault();});form.addEventListener('submit',generateScript);
    $('#export-source').addEventListener('change',sourceChanged);for(const input of form.querySelectorAll('input,select'))input.addEventListener('input',clearArtifact);
  }
  async function generateScript(event){
    event.preventDefault();
    if(busy)return;
    busy=true;clearArtifact();syncFormControls();
    const version=loadVersion;
    try{
      const body={target:$('#export-target').value};
      if($('#export-source').value==='receipt'){
        const id=$('#export-receipt').value.trim();
        if(!id)throw Error('Enter a saved backtest receipt ID.');
        body.receipt_id=id;
      }else{
        body.spec={schema:'quantlab2.sma.v1'};
        for(const [name] of ruleFields)body.spec[name]=Number($('#export-'+name).value);
        const symbol=$('#export-symbol').value.trim();
        if(symbol)body.spec.symbol=symbol;
      }
      const result=await api('/api/strategy-exports',body);
      if(version!==loadVersion||!dialog.open)return;
      if(result.target!==body.target||typeof result.content!=='string'||typeof result.filename!=='string'||typeof result.manifest_json!=='string'||typeof result.metadata?.validation_scope!=='string'||!Array.isArray(result.metadata.limitations))throw Error('The exporter returned an invalid artifact.');
      let savedManifest;
      try{savedManifest=JSON.parse(result.manifest_json);}catch{throw Error('The exporter returned an invalid manifest.');}
      if(!equivalent(savedManifest,result.manifest))throw Error('The exporter returned inconsistent manifest data.');
      artifact=result;
      $('#export-code').value=result.content;
      $('#export-validation').textContent=result.metadata.validation_scope;
      const list=$('#export-limitations');list.replaceChildren();
      for(const text of result.metadata.limitations||[])list.append(element('li',text));
      $('#export-result').hidden=false;
    }catch(error){
      if(version===loadVersion)$('#export-error').textContent=error.message;
    }finally{
      busy=false;syncFormControls();
    }
  }
  async function open(receiptId){
    create();if(busy)return;const version=++loadVersion;$('#export-source').value=receiptId?'receipt':'spec';$('#export-receipt').value=receiptId||'';sourceChanged();if(!dialog.open)dialog.showModal();
    try{const runs=await api('/api/experiments');if(version!==loadVersion)return;const list=$('#export-receipt-list');list.replaceChildren();for(const run of Array.isArray(runs)?runs:[]){if(run.method!=='backtest')continue;const item=element('option',run.hypothesis||run.created_at||'Saved backtest');item.value=run.id;list.append(item);}}
    catch(error){if(version===loadVersion&&dialog.open&&$('#export-source').value==='receipt'&&!busy&&!artifact&&!$('#export-error').textContent)$('#export-error').textContent='Recent run suggestions could not load. You can enter a retained backtest ID directly.';}
  }
  function attach(experiment,container){if(!experiment?.id||!container)return;const trigger=button('Export hypothesis',()=>open(experiment.id),'ghost small');trigger.dataset.exportReceipt=experiment.id;const actions=container.querySelector('.form-actions')||container;actions.append(trigger);}
  window.QuantLabExports={open,attach};
  const toolbar=document.querySelector('.topbar-actions')||$('#refresh')?.parentElement;if(toolbar){const trigger=button('Export',()=>open(),'ghost small');trigger.id='strategy-export-open';trigger.setAttribute('aria-label','Export a hypothesis rule');toolbar.insertBefore(trigger,$('#refresh'));}
})();
