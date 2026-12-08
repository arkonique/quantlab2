'use strict';
(() => {
  const $=(selector,root)=>root.querySelector(selector);
  const element=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
  let active=null,generation=0;
  const sourceId=source=>source.id||source.source_id;
  function link(url,label){try{const parsed=new URL(url);if(parsed.protocol!=='https:'||parsed.username||parsed.password)return null;const node=element('a',label);node.href=parsed.href;node.target='_blank';node.rel='noopener noreferrer';return node;}catch{return null;}}
  function button(label,action,cls='ghost'){const node=element('button',label,'button '+cls);node.type='button';node.addEventListener('click',action);return node;}
  function present(view){return active===view&&view.generation===generation&&view.host.isConnected;}
  async function api(path,body){
    const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-QuantLab-Client':'dashboard'},...(body===undefined?{}:{body:JSON.stringify(body)})});
    const result=await response.json();if(!response.ok)throw Error(result.error||'Traffic setup request failed.');return result;
  }
  function providers(catalog,metadata,inventory){
    const bySource=new Map((inventory.sources||[]).map(source=>[source.id,source]));
    return (metadata.providers||[]).map(provider=>{
      const source=catalog.find(row=>sourceId(row)===provider.source_id),saved=bySource.get(provider.source_id);
      if(!source||source.status!=='implemented'||!saved)return null;
      return {...source,...provider,id:provider.source_id,setup:saved,stateLabel:(provider.state_codes||[]).map(code=>{
        if(code==='ON')return 'Ontario';return metadata.coverage?.find(row=>row.state===code)?.state_name||code;
      }).join(' / ')||'National / selected regions'};
    }).filter(Boolean).sort((a,b)=>a.stateLabel.localeCompare(b.stateLabel)||a.name.localeCompare(b.name));
  }
  function savePayload(provider,values,permitted){
    const saved=provider.setup,fields=saved.credential_fields||[],credentials={};
    for(const field of fields){const value=values[field.name]||'';if(typeof value!=='string'||value.length>4096||/[\r\n]/.test(value))throw Error('Use issued credentials without line breaks.');if(value.trim())credentials[field.name]=value;}
    const retained=new Set(saved.credentials_unavailable?[]:saved.saved_fields||[]);
    const missing=fields.find(field=>field.required&&!credentials[field.name]&&!retained.has(field.name));
    if(missing)throw Error('Enter '+(missing.label||missing.name)+'.');
    if(!saved.configured&&!Object.keys(credentials).length)throw Error('Enter the issued credentials for this provider.');
    if(!permitted)throw Error('Confirm permitted personal research, local storage and display.');
    return {source_id:provider.id,credentials,preserve_credentials:!saved.credentials_unavailable,
      entitlement:{personal_use:true,storage:true,display:true,redistribution:false}};
  }
  function note(view,text,error=false){if(!present(view))return;view.status.textContent=text;view.status.className=error?'traffic-status error-box':'traffic-status small-text';}
  function clearInputs(view){for(const input of view.host.querySelectorAll('[data-traffic-credential]'))input.value='';}
  function values(view){return Object.fromEntries([...view.host.querySelectorAll('[data-traffic-credential]')].map(input=>[input.getAttribute('data-traffic-credential'),input.value]));}
  function edits(view){return Object.values(values(view)).some(value=>value.trim());}
  function setBusy(view,busy){view.busy=busy;for(const control of view.host.querySelectorAll('button,input'))control.disabled=busy;if(!busy&&view.testButton)view.testButton.disabled=!view.testReady;}
  function selectedProvider(view){return view.providers.find(provider=>provider.id===view.selected);}
  function chooseProvider(view,id){
    if(view.busy)return;
    if(view.selected===id){$('#traffic-provider-form',view.host)?.scrollIntoView({block:'nearest'});return;}
    if(view.selected!==id&&edits(view)){note(view,'Save or clear entered credentials before choosing another provider.',true);return;}
    view.selected=id;render(view);$('#traffic-provider-form',view.host)?.scrollIntoView({block:'nearest'});
  }
  async function reload(view){const inventory=await api('/api/setup-wizard');if(!present(view))return false;view.inventory=inventory;view.providers=providers(view.catalog,view.metadata,inventory);return true;}
  async function save(view,event){
    event.preventDefault();if(view.busy||!present(view))return;
    let payload;try{payload=savePayload(selectedProvider(view),values(view),$('#traffic-permitted',view.host).checked);}catch(error){note(view,error.message,true);return;}
    setBusy(view,true);let committed=false;
    try{
      await api('/api/connections',payload);committed=true;if(!present(view))return;clearInputs(view);
      if(!await reload(view))return;
      render(view);note(view,'Credentials saved. No provider request was made.');
      if(view.onSaved)await view.onSaved();
    }catch(error){note(view,committed?'Credentials were saved. Could not refresh the connection inventory; reopen Traffic feeds.':error.message,true);}
    finally{for(const key of Object.keys(payload.credentials))payload.credentials[key]='';if(present(view))setBusy(view,false);}
  }
  async function test(view){
    if(view.busy||!present(view)||!view.testReady)return;
    if(edits(view)){note(view,'Save or clear entered credentials before testing the saved connection.',true);return;}
    const id=view.selected;setBusy(view,true);note(view,'Testing the saved connection…');
    try{const report=await api('/api/validation',{sources:[id]});if(!present(view))return;const row=(report.sources||[]).find(item=>item.source_id===id);if(!row)throw Error('The test returned no result for this provider.');
      note(view,'Test: '+String(row.status).replaceAll('_',' ')+(Number.isInteger(row.count)?' · '+row.count+' records':'')+(row.reason?' · '+row.reason:''),!['passed','empty_response'].includes(row.status));
      if(view.onSaved)await view.onSaved();
    }catch(error){note(view,error.message,true);}finally{if(present(view))setBusy(view,false);}
  }
  function credentialForm(view,provider){
    const panel=element('section',undefined,'traffic-editor'),title=element('h3',provider.stateLabel+' · '+provider.name);panel.append(title);
    const links=element('div',undefined,'traffic-links');for(const [url,label] of [[provider.registration_url,'Registration / access request ↗'],[provider.docs_url,'API documentation ↗'],[provider.terms_url,'Terms ↗']]){const node=link(url,label);if(node)links.append(node);}panel.append(links);
    if(['penndot_traffic','minnesota_511'].includes(provider.id))panel.append(element('p','Use the username and password issued for this data feed. Website login credentials are not requested.','small-text'));
    if(provider.setup.credentials_unavailable)panel.append(element('p','Saved credentials cannot be read in this profile. Enter all required fields again.','error-box'));
    const form=element('form');form.id='traffic-provider-form';form.autocomplete='off';form.addEventListener('submit',event=>save(view,event));
    for(const field of provider.setup.credential_fields||[]){
      const saved=!provider.setup.credentials_unavailable&&(provider.setup.saved_fields||[]).includes(field.name),wrap=element('div',undefined,'field'),label=element('label',field.label||field.name),input=element('input');
      input.id='traffic-credential-'+field.name;label.htmlFor=input.id;input.type=field.secret===false?'text':'password';input.autocomplete='off';input.spellcheck=false;input.maxLength=4096;input.required=!!field.required&&!saved;
      input.setAttribute('data-traffic-credential',field.name);input.setAttribute('aria-label',field.label||field.name);if(saved)input.placeholder='Saved · leave blank to keep';
      wrap.append(label,input);if(saved)wrap.append(element('small','Saved in the local encrypted vault. Blank keeps the current value.'));form.append(wrap);
    }
    const rights=element('label',undefined,'check-label'),check=element('input');check.type='checkbox';check.id='traffic-permitted';check.required=true;check.checked=!!provider.setup.entitlement_sufficient;rights.append(check,element('span','I may use this feed for personal research, local storage and display.'));form.append(rights);
    const actions=element('div',undefined,'form-actions'),submit=element('button','Save credentials','button primary');submit.type='submit';submit.id='traffic-save';
    const clear=button('Clear entered values',()=>{if(view.busy)return;clearInputs(view);note(view,'Entered values cleared; saved credentials were retained.');});clear.id='traffic-clear';
    const testButton=button('Test saved connection',()=>test(view));testButton.id='traffic-test';view.testButton=testButton;view.testReady=!!provider.setup.configured&&!provider.setup.credentials_unavailable&&!provider.setup.missing_fields?.length&&!!provider.setup.entitlement_sufficient;testButton.disabled=!view.testReady;
    actions.append(submit,clear,testButton);form.append(actions,element('p','Saving stays local. Test makes a bounded provider request and retains validation evidence.','small-text muted'));
    const reference=element('details'),summary=element('summary','Coverage and limits');reference.append(summary,element('p',provider.coverage||provider.access),element('p',provider.limitations));if(provider.integration_notes)reference.append(element('p',provider.integration_notes));form.append(reference);panel.append(form);return panel;
  }
  function coverageTable(view){
    if(!view.metadata.coverage?.length)return null;
    const section=element('details',undefined,'traffic-coverage'),summary=element('summary','US coverage · '+(view.metadata.coverage.length===51?'50 states + DC':view.metadata.coverage.length+' jurisdictions'));section.append(summary,element('p','Selected agency feeds only. Work zones are not traffic volume; camera availability is separate.','small-text'));
    const wrap=element('div',undefined,'table-wrap'),table=element('table'),head=element('thead'),header=element('tr');for(const label of ['State','Work-zone feeds','Cameras','Other event feeds'])header.append(element('th',label));head.append(header);table.append(head);const body=element('tbody');
    const label=id=>view.catalog.find(source=>sourceId(source)===id)?.name||id;
    for(const row of view.metadata.coverage){const tr=element('tr'),feeds=(row.work_zone_feeds||[]).filter(feed=>feed.adapter_endpoint_approved),camera=row.camera_source_id;
      tr.append(element('th',row.state_name),element('td',feeds.length?feeds.map(feed=>feed.feed_id+(feed.requires_key?' · key required':' · keyless')).join(', '):'No approved feed in bundled registry'),
        element('td',camera?label(camera)+(row.camera_credentials_required?' · credentials required':' · keyless'):'No camera adapter'),
        element('td',[...(row.registered_state_event_source_ids||[]),...(row.additional_agency_event_source_ids||[]),...(row.regional_event_source_ids||[])].map(label).join('; ')||'None listed'));body.append(tr);
    }table.append(body);wrap.append(table);section.append(wrap);return section;
  }
  function render(view){
    if(!present(view))return;clearInputs(view);view.host.replaceChildren();view.testButton=null;
    const heading=element('div',undefined,'panel-heading');heading.append(element('h2','Traffic feeds'));const counts=element('span',view.providers.filter(p=>p.setup.credential_fields?.length).length+' credential providers','small-text muted');heading.append(counts);view.host.append(heading);
    const body=element('div',undefined,'panel-body');body.append(element('p','Add state or provincial credentials as you receive them. Unconfigured providers remain unused.','small-text'));
    view.status=element('div',undefined,'traffic-status small-text');view.status.id='traffic-status';view.status.setAttribute('role','status');view.status.setAttribute('aria-live','polite');body.append(view.status);
    const priorityIds=['caltrans','new_york_511','ontario_511'],priorityFeeds=priorityIds.map(id=>view.providers.find(provider=>provider.id===id)).filter(Boolean);
    if(priorityFeeds.length){const priorities=element('section',undefined,'traffic-priorities');priorities.setAttribute('aria-label','California, New York and Ontario');
      for(const provider of priorityFeeds){const card=element('section',undefined,'traffic-priority'),keyed=!!provider.setup.credential_fields?.length;card.setAttribute('data-traffic-priority',provider.id);
        card.append(element('h3',provider.stateLabel),element('strong',keyed?(provider.setup.configured&&!provider.setup.missing_fields?.length?'Credentials saved':'API key required'):'No API key'),element('p',provider.coverage||provider.name,'small-text'));
        const action=keyed?button('Edit credentials',()=>chooseProvider(view,provider.id)):button('Open source',()=>{if(view.busy)return;if(edits(view)){note(view,'Save or clear entered credentials before opening another source.',true);return;}window.QuantLabApp?.openSource(provider.id);});card.append(action);priorities.append(card);
      }body.append(priorities);
    }
    const keyed=view.providers.filter(provider=>provider.setup.credential_fields?.length),grid=element('div',undefined,'traffic-grid'),left=element('div',undefined,'traffic-list');
    const search=element('input');search.type='search';search.placeholder='Find state or province';search.setAttribute('aria-label','Find traffic provider');search.value=view.query;left.append(search);
    const rows=element('div',undefined,'traffic-provider-list');rows.setAttribute('aria-label','State and provincial credentials');left.append(rows);
    const drawRows=()=>{rows.replaceChildren();for(const provider of keyed.filter(p=>(p.stateLabel+' '+p.name).toLowerCase().includes(view.query.toLowerCase()))){
      const row=button('',()=>chooseProvider(view,provider.id));row.className='traffic-provider'+(view.selected===provider.id?' selected':'');row.setAttribute('data-traffic-provider',provider.id);row.setAttribute('aria-pressed',String(view.selected===provider.id));
      row.append(element('strong',provider.stateLabel),element('span',provider.name),element('small',provider.setup.credentials_unavailable?'Re-enter required fields':provider.setup.configured?(provider.setup.missing_fields?.length?'Incomplete setup':'Credentials saved'):'Not configured'));rows.append(row);
    }if(!rows.children.length)rows.append(element('p','No matching provider.','small-text'));};
    search.addEventListener('input',()=>{view.query=search.value;drawRows();});drawRows();grid.append(left);
    const selected=keyed.find(provider=>provider.id===view.selected);grid.append(selected?credentialForm(view,selected):element('div','Choose a state or province to enter its issued credentials.','traffic-empty'));body.append(grid);
    const publicFeeds=view.providers.filter(provider=>!provider.setup.credential_fields?.length&&!priorityIds.includes(provider.id)),keyless=element('details',undefined,'traffic-keyless');keyless.open=true;keyless.append(element('summary',(priorityFeeds.some(provider=>!provider.setup.credential_fields?.length)?'Other keyless coverage':'Keyless coverage')+' · '+publicFeeds.length+' adapters'));
    for(const provider of publicFeeds){const row=element('section',undefined,'traffic-keyless-row');row.append(element('strong',provider.stateLabel+' · '+provider.name),element('p',provider.coverage||provider.access,'small-text'));const docs=link(provider.docs_url,'Provider documentation ↗');if(docs)row.append(docs);keyless.append(row);}keyless.append(element('p','Use Sources or a Workflow source node to configure permitted use and fetch a chosen feed. No connections are added here automatically.','small-text muted'));body.append(keyless);
    const coverage=coverageTable(view);if(coverage)body.append(coverage);view.host.append(body);setBusy(view,view.busy);
  }
  async function mount(host,{catalog=[],onSaved}={}){
    dispose();const view={host,catalog,onSaved,generation,selected:null,query:'',busy:false,providers:[]};active=view;host.classList.add('panel','traffic-setup');host.replaceChildren(element('p','Loading traffic setup…','panel-body small-text'));
    try{const [metadata,inventory]=await Promise.all([api('/api/traffic/setup'),api('/api/setup-wizard')]);if(!present(view))return;view.metadata=metadata;view.inventory=inventory;view.providers=providers(catalog,metadata,inventory);render(view);}catch(error){if(!present(view))return;host.replaceChildren(element('h2','Traffic feeds'),element('p',error.message,'error-box'),button('Retry',()=>mount(host,{catalog,onSaved})));}
  }
  function dispose(){if(active){clearInputs(active);active.host.replaceChildren();}active=null;generation++;}
  window.QuantLabTrafficSetup={mount,dispose,testing:{providers,savePayload}};
})();
