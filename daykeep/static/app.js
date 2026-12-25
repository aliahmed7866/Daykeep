'use strict';
(() => {
const $ = (q, base=document) => base.querySelector(q);
const app = $('#app'), dialog = $('#dialog');
const nativeApp = () => !!window.DaykeepNative;
const localPlace = () => nativeApp() ? 'on this phone' : 'on your server';
const state = {session:null, data:{items:[],documents:[],watches:[],notifications:[],settings:{},capabilities:{}}, view:'today', filter:'documents', agendaDate:'', agendaLimit:8, moneyFilter:'active', watchFilter:'all', search:'', connected:true, loading:false};
const names = {document:'Document',bill:'Bill',subscription:'Subscription',return:'Return',warranty:'Warranty',task:'Reminder'};
const paths = {
 camera:'M3 7h4l2-3h6l2 3h4v13H3z M16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
 home:'M3 10 12 3l9 7M5 9v11h5v-6h4v6h5V9', inbox:'M4 4h16l2 12v5H2v-5L4 4Zm-2 12h6l2 3h4l2-3h6', money:'M3 6h18v14H3zM3 10h18M16 15h2M7 15h3M6 6V3h12v3', watch:'M3 12s3-7 9-7 9 7 9 7-3 7-9 7-9-7-9-7Zm9-3a3 3 0 1 0 0 6 3 3 0 0 0 0-6', settings:'m9 3-1 3-3 1-2 4 2 3 1 3 4 2 3-2 3-1 2-4-2-3-1-3-4-2-2 1Zm3 6a3 3 0 1 0 0 6 3 3 0 0 0 0-6', bell:'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4', plus:'M12 5v14M5 12h14', chevron:'m9 5 7 7-7 7', check:'m5 12 4 4L19 6', close:'m6 6 12 12M18 6 6 18', file:'M14 2H5v20h14V7l-5-5Zm0 0v6h5M8 12h8M8 16h6', upload:'M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5', download:'M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4', calendar:'M4 5h16v16H4zM8 3v4M16 3v4M4 10h16M8 14h2M14 14h2M8 17h2', shield:'m12 2 8 4v6c0 5-8 10-8 10S4 17 4 12V6l8-4Zm-4 10 3 3 5-6', return:'M9 4 4 9l5 5M4 9h10a6 6 0 0 1 0 12h-2', clock:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 4v6l4 2', search:'M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14Zm5 12 6 6', link:'m10 14 4-4M8 16l-2 2a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0M16 8l2-2a4 4 0 0 0-6-6L7 5', external:'M14 3h7v7M21 3l-11 11M10 3H3v18h18v-7', info:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 7v6M12 7h.01', refresh:'M20 7V3l-3 3a8 8 0 0 0-13 6M4 17v4l3-3a8 8 0 0 0 13-6M20 3h-4M4 21h4', mail:'M3 5h18v14H3zM3 5l9 8 9-8', logout:'M9 3H3v18h6M8 12h13m-5-5 5 5-5 5', trash:'M3 6h18M8 6V3h8v3M5 6l1 15h12l1-15M10 10v7M14 10v7', edit:'m15 4 5 5M3 21l5-1L21 7l-5-5L3 15v6Z', lock:'M5 10h14v11H5zM8 10V6a4 4 0 0 1 8 0v4M12 14v3', spark:'m12 3 2 6 7 3-7 3-2 6-2-6-7-3 7-3 2-6', pause:'M8 5v14M16 5v14', play:'m7 4 13 8-13 8V4Z', archive:'M3 3h18v5H3zM5 8v13h14V8M9 12h6', phone:'M7 2h10v20H7zM10 18h4', chart:'M4 20V4M4 20h17M8 15v-3M13 15V8M18 15V5', alert:'m12 3 10 18H2L12 3Zm0 6v5M12 17h.01', folder:'M3 6V3h6l3 3h9v15H3V6Z'};
function icon(name, cls=''){return `<svg class="svg-icon ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]||paths.file}"></path></svg>`;}
function esc(value){return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function attr(value){return esc(value);}
let todayKey, todayValue, calendarFormatter;
function today(){
  const zone=state.data.settings.timezone || 'Europe/London';
  const key=zone+'-'+Math.floor(Date.now()/1000);
  if(key!==todayKey){
    if(!calendarFormatter || calendarFormatter.zone!==zone){
      calendarFormatter={zone, format:new Intl.DateTimeFormat('en-GB',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'})};
    }
    const p=Object.fromEntries(calendarFormatter.format.formatToParts(new Date()).map(part=>[part.type,part.value]));
    todayValue=`${p.year}-${p.month}-${p.day}`; todayKey=key;
  }
  return todayValue;
}
function addDays(day,count){
  const d=new Date(day+'T12:00:00Z');
  d.setUTCDate(d.getUTCDate()+count);
  return d.toISOString().slice(0,10);
}
function dayDiff(value){return value?Math.round((Date.parse(value+'T12:00:00Z')-Date.parse(today()+'T12:00:00Z'))/86400000):null;}
function dateLabel(value,relative=true){if(!value)return 'No date set';const d=dayDiff(value);if(relative){if(d===0)return 'Today';if(d===1)return 'Tomorrow';if(d===-1)return 'Yesterday';}return new Date(value+'T12:00:00Z').toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',...(value.slice(0,4)!==today().slice(0,4)?{year:'numeric'}:{})});}
function timeLabel(value){if(!value)return 'Not yet';let dt=new Date(value);if(isNaN(dt))return 'Not yet';return dt.toLocaleString('en-GB',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZone:state.data.settings.timezone||'Europe/London'});}
function money(amount,currency='GBP'){if(amount===null||amount===undefined)return '';try{return new Intl.NumberFormat('en-GB',{style:'currency',currency,maximumFractionDigits:2}).format(amount/100);}catch{return `${(amount/100).toFixed(2)} ${currency}`;}}
function domain(url){try{return new URL(url).hostname.replace(/^www\./,'');}catch{return url;}}
function activeItems(){return state.data.items.filter(i=>i.status==='active');}
function dueItems(){return activeItems().filter(i=>i.due_date && i.confirmed!==false).sort((a,b)=>a.due_date.localeCompare(b.due_date)||a.title.localeCompare(b.title));}
function unread(){return state.data.notifications.filter(n=>!n.read);}
function itemSymbol(item){let n=item.kind==='return'?'return':item.kind==='warranty'?'shield':['bill','subscription'].includes(item.kind)?'money':item.kind==='task'?'calendar':'file';let cls=['bill','subscription'].includes(item.kind)?'money':item.kind;return `<span class="record-symbol ${attr(cls)}">${icon(n)}</span>`;}
function badgeFor(item){if(item.confirmed===false)return '<span class="badge amber">Needs review</span>';if(item.status!=='active')return `<span class="badge">${item.status==='cancelled'?'Cancelled':'Completed'}</span>`;const n=dayDiff(item.due_date);if(n!==null&&n<0)return '<span class="badge red">Overdue</span>';if(n!==null&&n<=3)return `<span class="badge amber">${n===0?'Due today':n===1?'Tomorrow':`In ${n} days`}</span>`;return `<span class="badge">${names[item.kind]||'Reminder'}</span>`;}
function toast(message,error=false,undo=null){
  const el=document.createElement('div');
  el.className='toast'+(error?' error':'');
  el.innerHTML=icon(error?'alert':'check')+`<span>${esc(message)}</span>`+
    (undo?`<button data-action="undo" data-id="${attr(undo.id)}" data-event="${attr(undo.last_completion_id)}">Undo</button>`:'');
  const region=dialog.open && dialog.querySelector('.dialog-feedback') || $('#toast-region');
  region.replaceChildren(el);
  setTimeout(()=>el.remove(),undo?11000:error?6500:3500);
}
function connection(ok){state.connected=ok;const banner=$('#connection-status');banner.hidden=ok;if(!ok)banner.innerHTML=`${nativeApp()?'Daykeep could not load your information. Close and reopen the app if retrying doesn’t help.':'Daykeep can’t reach your server. Keep Termux or your PC running.'} <button data-action="retry">Retry</button>`;}
async function api(path,method='GET',body){let headers={};if(body!==undefined)headers['Content-Type']='application/json';if(state.session?.csrf_token&&method!=='GET')headers['X-CSRF-Token']=state.session.csrf_token;let r;try{r=await fetch('/api'+path,{method,headers,credentials:'same-origin',cache:'no-store',...(body!==undefined?{body:JSON.stringify(body)}:{})});connection(true);}catch{connection(false);throw new Error(nativeApp()?'Daykeep could not finish that action. Close and reopen the app, then check whether the change was saved.':'Could not connect. Your changes have not been saved.');}let data;try{data=await r.json();}catch{data={};}if(!r.ok){if(r.status===401&&!['/login','/session'].includes(path)){state.session=null;dialog.close();await boot();}const detail=Array.isArray(data.detail)?data.detail.map(d=>d.msg).join('; '):data.detail;throw new Error(detail||`Something went wrong (${r.status}). Please try again.`);}return data;}
async function refresh(render=true){if(state.loading){await state.loading;return refresh(render);}state.loading=(async()=>{state.data=await api('/state');state.data.items ||= [];state.data.documents ||= [];state.data.watches ||= [];state.data.notifications ||= [];state.data.settings ||= {};state.data.capabilities ||= {};if(render)renderApp();})();try{await state.loading;}finally{state.loading=false;}}
async function boot(){try{state.session=await api('/session');if(state.session.authenticated){await refresh();await openPendingAlert();readyForEntry=true;while(waitingEntries.length)handleEntry(waitingEntries.shift());}else if(nativeApp())throw new Error('Could not open the app.');else renderAuth();}catch(e){if(!state.session||nativeApp())app.innerHTML=`<div class="boot-screen"><img src="/static/icon.svg" width="56" height="56" alt=""><h1>${nativeApp()?'Let’s try that again.':'Let’s reconnect'}</h1><p>${nativeApp()?'Close and reopen Daykeep if this keeps happening. Your saved information stays on this phone.':'Start your Daykeep server, then try again.'}</p><button class="btn primary" data-action="retry">${icon('refresh')}Retry connection</button></div>`;}}
function navLink(view,label,symbol,count=0){return `<button class="nav-link ${state.view===view?'active':''}" data-view="${view}" ${state.view===view?'aria-current="page"':''}>${icon(symbol)}<span>${label}</span>${count?`<span class="nav-count">${count}</span>`:''}</button>`;}
function renderApp(){const labels={today:'Today',inbox:'Inbox',money:'Money',watch:'Watchlist',settings:'Settings',notifications:'Notifications',search:'Search'};app.innerHTML=`<div class="app-layout"><aside class="sidebar"><a href="#today" class="brand" data-view="today"><img src="/static/icon.svg" alt="">Daykeep</a><p class="brand-tag">A little more organised.</p><nav class="nav-group" aria-label="Main navigation">${navLink('today','Today','home')}${navLink('inbox','Inbox','inbox',reviewQueue().documents.length+reviewQueue().items.length)}${navLink('money','Money','money')}${navLink('watch','Watchlist','watch')}</nav><p class="sidebar-label">Your space</p><nav class="nav-group" aria-label="Your space">${navLink('notifications','Notifications','bell',unread().length)}${navLink('settings','Settings','settings')}</nav><div class="sidebar-bottom"><div class="local-card">${icon('shield')}<strong>Your life. Your data.</strong><p>Stored on your own device.<br>No paid AI required.</p></div>${nativeApp()?'':`<button class="nav-link" data-action="logout">${icon('logout')}<span>Lock Daykeep</span></button>`}<p class="version">DAYKEEP · ${esc(state.data.capabilities.version||'')}</p></div></aside><header class="main-header"><div class="breadcrumb"><span>Your personal space</span>${icon('chevron')}<span>${labels[state.view]}</span></div><a href="#today" class="brand mobile-brand" data-view="today"><img src="/static/icon.svg" alt="">Daykeep</a><div class="header-tools"><button class="icon-btn global-find" data-action="open-search" aria-label="Search Daykeep">${icon('search')}</button><button class="icon-btn" data-view="notifications" aria-label="Notifications${unread().length?`, ${unread().length} unread`:''}">${icon('bell')}${unread().length?'<span class="unread-indicator"></span>':''}</button><button class="icon-btn" data-view="settings" aria-label="Settings">${icon('settings')}</button><div class="avatar" aria-hidden="true">YOU</div></div></header><main id="main" class="main-content" tabindex="-1">${workspaceStatus()}${({today:renderToday,inbox:renderInbox,money:renderMoney,watch:renderWatches,settings:renderSettings,notifications:renderNotifications,search:renderSearch}[state.view]||renderToday)()}</main><nav class="mobile-nav" aria-label="Main navigation">${navLink('today','Today','home')}${navLink('inbox','Inbox','inbox',reviewQueue().documents.length+reviewQueue().items.length)}${navLink('money','Money','money')}${navLink('watch','Watch','watch')}</nav></div>`;bindDynamic();}
function workspaceStatus(){const c=state.data.capabilities;if(c.demo)return `<div class="workspace-status">${icon('info')}<span><strong>Demo data · background checks paused</strong><br>This preview uses sample records. Your own installation starts empty.</span></div>`;if(c.background===false||c.worker_error)return `<div class="workspace-status warning">${icon('alert')}<span>${nativeApp()?'Background checks need attention. Open Android settings below to check notification and battery permissions.':c.worker_error?'Background checks need attention. Check the server logs.':'Background checks are paused. Scheduled reminders and watches need the Daykeep worker running.'}</span></div>`;return '';}
function heading(eyebrow,title,description,action='add',label='Add something'){return `<div class="page-heading"><div><div class="eyebrow">${esc(eyebrow)}</div><h1>${esc(title)}</h1><p>${esc(description)}</p></div>${action?`<div class="button-row"><button class="btn primary" data-action="${action}">${icon('plus')}<span>${esc(label)}</span></button></div>`:''}</div>`;}
function empty(symbol,title,description,action='',label='',compact=false){return `<div class="empty-state ${compact?'compact':''}"><div class="empty-symbol">${icon(symbol)}</div><h3>${esc(title)}</h3><p>${esc(description)}</p>${action?`<button class="btn ${compact?'ghost':'secondary'} small" data-action="${action}">${icon('plus')}${esc(label)}</button>`:''}</div>`;}
function stat(label,value,note,symbol,accent=false){return `<div class="stat-card ${accent?'accent':''}"><div class="stat-top"><span>${esc(label)}</span><span class="stat-icon">${icon(symbol)}</span></div><div class="stat-value">${value}</div><div class="stat-sub">${esc(note)}</div></div>`;}
function recordRow(item,showComplete=false,grouped=false){
  const paid=['bill','subscription'].includes(item.kind);
  const amount=money(item.amount_minor,item.currency);
  const d=dayDiff(item.due_date);
  const status=item.confirmed===false?'Needs review':item.status==='cancelled'?'Cancelled':item.status==='completed'?'Completed':'';
  const when=!grouped || d<0 || d>1 ? dateLabel(item.due_date,grouped?false:true) : '';
  const meta=[item.merchant || names[item.kind] || 'Reminder',item.recurrence!=='none'?item.recurrence:'',status,
    !grouped && !status && d<0?'Overdue':'',when].filter(Boolean);
  const snoozed=Date.parse(item.snoozed_until)>Date.now();
  return `<div class="record-row entry-row">
    <button class="record-title entry-main" data-action="summary-item" data-id="${attr(item.id)}" aria-label="${attr(item.title)}">
      ${itemSymbol(item)}<span class="entry-copy"><strong>${esc(item.title)}</strong>
      <span class="entry-meta ${!status && d<0?'is-late':''}">${esc(meta.join(' · '))} ${item.document_id?icon('file'):''}</span>
      ${snoozed?`<span class="entry-meta">Snoozed until ${esc(timeLabel(item.snoozed_until))}</span>`:''}</span>
      ${amount?`<strong class="entry-amount">${esc(amount)}</strong>`:''}
    </button>
    ${showComplete&&!status?`<button class="icon-btn finish" data-action="complete" data-id="${attr(item.id)}" aria-label="${paid?'Mark paid':'Mark complete'}: ${attr(item.title)}">${icon('check')}</button>`:''}
  </div>`;
}
function totals(items,normalise=false){let result={};items.forEach(i=>{if(i.amount_minor==null)return;const factor=normalise?({weekly:52/12,monthly:1,yearly:1/12}[i.recurrence]||0):1;result[i.currency||'GBP']=(result[i.currency||'GBP']||0)+i.amount_minor*factor;});return Object.entries(result).sort(([a],[b])=>a.localeCompare(b));}
function totalsHTML(entries,fallback='£0.00'){return entries.length?entries.map(([c,a])=>`<span class="currency-total">${esc(money(Math.round(a),c))}</span>`).join('<br>'):fallback;}
const repeatOptions=[['none','Does not repeat'],['weekly','Every week'],['monthly','Every month'],['yearly','Every year']];
function quickReminder(){
  const day = today(), selected=state.view==='today' && state.agendaDate || day;
  openDialog('Quick reminder','',`<form data-form="quick">
    <div class="form-error" role="alert" hidden></div>
    ${field('title','What do you need to do?','',{full:true,required:true,maxlength:200,placeholder:'e.g. Return the headphones'})}
    <fieldset class="quick-dates"><legend>When is it due?</legend><div class="date-options">
    ${[[0,'Today'],[1,'Tomorrow'],[7,'In a week']].map(([offset,label])=>{
      const date = new Date(day+'T12:00:00Z'); date.setUTCDate(date.getUTCDate()+offset);
      return `<button type="button" class="filter-tab" data-action="pick-date" data-date="${date.toISOString().slice(0,10)}" aria-pressed="${date.toISOString().slice(0,10)===selected}">${label}</button>`;
    }).join('')}</div>${field('due_date','Due date',selected,{type:'date',required:true})}</fieldset>
    ${field('recurrence','Repeat','none',{options:repeatOptions})}
    <div class="form-actions"><button class="btn secondary" type="button" data-action="expand-reminder">More details</button><button class="btn primary" type="submit">Save reminder</button></div></form>`);
  dialog.querySelector('input[name=title]')?.focus();
}
function selectQuickDate(form){
  const due = form.elements.due_date.value;
  form.querySelectorAll('[data-date]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.date===due)));
}
function plainSearch(value){
  return String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
}
let findText = '', findLimit = 30;
const searchIndex = new WeakMap();
function openSearch(){
  if(dialog.open)dialog.close();
  state.view='search';
  history.replaceState(null,'','#search');
  renderApp();
  window.scrollTo({top:0});
  $('#find-everything')?.focus();
}
function searchResults(){
  const terms=plainSearch(findText.trim()).split(/\s+/).filter(Boolean);
  if(!terms.length)return `<p class="search-tip">Try a shop, a payment amount or a word from a receipt.</p>`;
  const matches=[];
  function consider(record,kind,title,subtitle,body,action,symbol){
    let fields=searchIndex.get(record);
    if(!fields){fields=[plainSearch(title),plainSearch(kind+' '+subtitle),plainSearch(body)];searchIndex.set(record,fields);}
    const [name,extra,content]=fields;
    if(!terms.every(word=>name.includes(word)||extra.includes(word)||content.includes(word))) return;
    const score=terms.reduce((sum,word)=>sum+(name.startsWith(word)?5:name.includes(word)?3:extra.includes(word)?2:1),0);
    const pos=terms.map(word=>content.indexOf(word)).find(index=>index>=0);
    const start=Math.max(0,(pos??0)-28);
    const snippet=pos===undefined?'':(start?'…':'')+String(body).slice(start,start+140).replace(/\s+/g,' ').trim();
    matches.push({id:record.id,title,subtitle,snippet,action,symbol,kind,score});
  }
  for(const doc of state.data.documents) consider(doc,'Document',doc.filename,[doc.suggestions?.merchant,money(doc.suggestions?.amount_minor,doc.suggestions?.currency),doc.suggestions?.due_date].filter(Boolean).join(' · '),doc.text,'review-document','file');
  for(const item of state.data.items) consider(item,names[item.kind]||'Reminder',item.title,
    [item.merchant,money(item.amount_minor,item.currency),item.due_date,item.due_date?dateLabel(item.due_date,false):'',item.status!=='active'?item.status:''].filter(Boolean).join(' · '),item.notes,'summary-item','calendar');
  for(const watch of state.data.watches) consider(watch,'Watch',watch.title,watch.url,
    [watch.include_terms,watch.exclude_terms,watch.last_excerpt].filter(Boolean).join(' '),'search-watch','watch');
  matches.sort((a,b)=>b.score-a.score||a.title.localeCompare(b.title));
  const heading=matches.length?`${matches.length} ${matches.length===1?'result':'results'}`:'No matches';
  return `<p class="find-count" role="status">${heading}</p>${matches.length ? `<div class="find-list">${matches.slice(0,findLimit).map(result=>
    `<button class="find-row" data-action="${result.action}" data-id="${attr(result.id)}"><span class="find-symbol">${icon(result.symbol)}</span><span class="find-copy"><small>${esc(result.kind)}</small><strong>${esc(result.title)}</strong>${result.subtitle?`<span>${esc(result.subtitle)}</span>`:''}${result.snippet?`<span>${esc(result.snippet)}</span>`:''}</span>${icon('chevron')}</button>`).join('')}</div>
    ${matches.length>findLimit?'<button class="btn secondary small" data-action="more-results">Show more results</button>':''}`:'<p>Try a merchant, filename, listing or word from the document.</p>'}`;
}
function renderSearch(){
  return `<div class="page-heading"><h1>Search Daykeep</h1></div><div class="find-field">${icon('search')}
    <input id="find-everything" aria-label="Search all records" type="search" placeholder="Name, amount, date or receipt text" maxlength="240" autocomplete="off" value="${attr(findText)}"></div><div id="find-results">${searchResults()}</div>`;
}
function originalButton(id){
  return nativeApp()&&id?`<button type="button" class="btn secondary small" data-action="open-original" data-id="${attr(id)}">${icon('file')}Open original</button>`:'';
}
function itemSummary(id){
  const item=state.data.items.find(record=>record.id===id);
  if(!item)return;
  if(item.confirmed===false){itemDialog(item);return;}
  const doc=state.data.documents.find(record=>record.id===item.document_id);
  const payment=['bill','subscription'].includes(item.kind);
  const amount=money(item.amount_minor,item.currency);
  const canSnooze=item.status==='active' && item.confirmed && item.due_date;
  const snoozed=canSnooze && Date.parse(item.snoozed_until)>Date.now();
  openDialog(item.title,names[item.kind]||'Reminder',`
    <div class="summary-meta">${badgeFor(item)}<strong>${esc(dateLabel(item.due_date,false))}</strong>
    ${amount?`<span>${esc(amount)}</span>`:''}${item.recurrence&&item.recurrence!=='none'?`<span>Repeats ${esc(item.recurrence)}</span>`:''}</div>
    ${item.merchant?`<p>${esc(item.merchant)}</p>`:''}${item.notes?`<p class="summary-notes">${esc(item.notes)}</p>`:''}
    ${doc?`<div class="linked-source"><span>${esc(doc.filename)}</span>${originalButton(doc.id)}<button class="text-btn" data-action="review-document" data-id="${attr(doc.id)}">Receipt details</button></div>`:''}
    ${canSnooze?`<section class="followup"><strong>${snoozed?'Snoozed until '+esc(timeLabel(item.snoozed_until)):'Remind me later'}</strong>
      <div class="button-row"><button class="btn secondary small" data-action="snooze" data-preset="hour" data-id="${attr(id)}" data-due="${attr(item.due_date)}">In 1 hour</button>
      <button class="btn secondary small" data-action="snooze" data-preset="tomorrow" data-id="${attr(id)}" data-due="${attr(item.due_date)}">Tomorrow at 09:00</button></div></section>`:''}
    ${item.last_completion_id?`<button class="text-btn undo-previous" data-action="undo" data-id="${attr(item.id)}" data-event="${attr(item.last_completion_id)}">Undo last ${payment?'payment':'completion'}</button>`:''}
    <div class="form-actions"><button class="btn secondary" data-action="edit-item" data-id="${attr(id)}">Edit details</button>
    ${item.status==='active'&&item.confirmed!==false?`<button class="btn primary" data-action="complete" data-id="${attr(id)}">${payment?'Record payment':'Mark complete'}</button>`:''}</div>`);
}
let lastSharedText = '', readyForEntry=false;
const waitingEntries=[];
function handleEntry(detail){
  if(detail.type==='shortcut'){
    if(detail.action==='scan') nativeAction('scanReceipt');
    if(detail.action==='quick') quickReminder();
    if(detail.action==='search') openSearch();
  }else if(detail.type==='shared-link'){
    lastSharedText=detail.text||detail.url;
    watchDialog({title:detail.title,url:detail.url},true);
  }
}
function reviewQueue(){
  const linked = new Set(state.data.items.map(item => item.document_id).filter(Boolean));
  return {
    documents: state.data.documents.filter(doc => !doc.reviewed && !linked.has(doc.id)),
    items: activeItems().filter(item => item.confirmed === false)
  };
}
function projectedPayments(){
  const items = new Map(state.data.items.map(item => [item.id, item]));
  return (state.data.payment_schedule || []).flatMap(entry => {
    const item = items.get(entry.item_id);
    return item ? [{...item, due_date:entry.date}] : [];
  });
}
function notificationPrompt(){
  if (!nativeApp() || window.DaykeepGetNativeStatus?.().notifications_enabled !== false) return '';
  if (!dueItems().length && !state.data.watches.some(w=>w.enabled)) return '';
  return `<section class="notification-nudge">${icon('bell')}<div>Phone alerts are off</div><button class="text-btn" data-action="native-notifications">Enable alerts</button></section>`;
}
function weekStrip(due){
  const counts=new Map();
  for(const item of due)counts.set(item.due_date,1+(counts.get(item.due_date)||0));
  const start=today();
  const weekday=new Intl.DateTimeFormat('en-GB',{weekday:'short',timeZone:'UTC'});
  return `<div class="week-strip" role="group" aria-label="Filter agenda by day">${Array.from({length:7},(_,i)=>{
    const iso=addDays(start,i), date=new Date(iso+'T12:00:00Z'), count=counts.get(iso)||0;
    const label=`${weekday.format(date)} ${dateLabel(iso,false)}, ${count} due`;
    return `<button class="week-day ${i===0?'current-day':''}" data-action="day-filter" data-day="${iso}" aria-pressed="${state.agendaDate===iso}" aria-label="${attr(label)}"><span>${weekday.format(date)}</span><b>${date.getUTCDate()}</b><i aria-hidden="true">${'•'.repeat(Math.min(count,3))}</i></button>`;
  }).join('')}</div>`;
}
function renderToday(){
  const due=dueItems(), start=today(), afterWeek=addDays(start,7);
  if(state.agendaDate && (state.agendaDate<start || state.agendaDate>=afterWeek))state.agendaDate='';
  const overdue=due.filter(item=>item.due_date<start).length;
  const week=due.filter(item=>item.due_date>=start && item.due_date<afterWeek).length;
  const selected=state.agendaDate, agenda=selected?due.filter(i=>i.due_date===selected):due;
  const queue=reviewQueue(), pending=queue.documents.length+queue.items.length;
  const day=new Date(start+'T12:00:00Z').toLocaleDateString('en-GB',{weekday:'long',day:'numeric',month:'long',timeZone:'UTC'});
  const links=[['money','Add bill','add-bill'],['return','Track return','add-return'],['shield','Add warranty','add-warranty'],['watch','Watch a page','add-watch']];
  const forecast=projectedPayments(), unknown=forecast.filter(p=>p.amount_minor==null).length;
  const summary=[overdue?`${overdue} overdue`:'',week?`${week} due in the next 7 days`:overdue?'':'Next 7 days clear'].filter(Boolean).join(' · ');
  return `<section class="day-cover">
    <div class="day-intro"><p>${esc(day)}</p><h1>Today</h1><span>${esc(summary)}</span></div>
    <img class="day-scene" alt="" src="/static/hills.svg">
  </section>
  <div class="capture-tools">
    <button class="btn primary" data-action="add-item" aria-label="Add reminder">${icon('plus')}<span>Reminder</span></button>
    ${nativeApp()?`<button class="capture-button" data-action="scan-receipt" aria-label="Scan receipt">${icon('camera')}<span>Scan</span></button>`:''}
    <button class="capture-button" data-action="upload" aria-label="Choose files">${icon('folder')}<span>Files</span></button>
  </div>
  ${pending?`<button class="review-ribbon" data-action="review-queue">${icon('inbox')}<span>${pending} ${pending===1?'item needs':'items need'} review</span>${icon('chevron')}</button>`:''}
  <div class="dashboard-grid">
    <section class="panel agenda">
      <div class="panel-head"><h2 class="panel-title">Your agenda</h2>
        ${selected?`<button class="text-btn" data-action="day-filter" data-day="">Show all</button>`:`<a class="text-btn export-calendar" href="/api/calendar.ics" aria-label="Export calendar" download>${icon('download')} Calendar</a>`}
      </div>
      ${weekStrip(due)}
      <div class="panel-body">
        ${selected?`<div class="timeline-day">${esc(dateLabel(selected,false))}</div>`:''}
        ${agenda.length?(selected?agenda.slice(0,state.agendaLimit).map(item=>recordRow(item,true,true)).join(''):renderTimeline(agenda.slice(0,state.agendaLimit))):
          `<div class="clear-day">${icon('check')}<div><strong>${selected?'Nothing due on this day':'Your agenda is clear'}</strong><p>${selected?'Add a reminder for this date or choose another day.':'Add a reminder or scan a receipt to keep track of a deadline.'}</p></div></div>`}
        ${agenda.length>state.agendaLimit?`<button class="text-btn" data-action="more-agenda">Show more (${agenda.length-state.agendaLimit})</button>`:''}
      </div>
    </section>
    <div class="stack">
      ${forecast.length?`<button class="payment-summary" data-action="payment-schedule"><span><small>Payments in 30 days</small><strong>${totalsHTML(totals(forecast),'Amount unset')}</strong><small>${forecast.length} scheduled${unknown?' · '+unknown+' without an amount':''}</small></span>${icon('chevron')}</button>`:''}
      <section class="panel quick-actions"><div class="panel-head"><h2 class="panel-title">Quick add</h2></div>
        <div class="shortcut-grid">${links.map(([symbol,label,action])=>`<button data-action="${action}">${icon(symbol)}<span>${label}</span></button>`).join('')}</div>
      </section>
      ${notificationPrompt()}
      <button class="text-btn all-records" data-action="all-items">All reminders ${icon('chevron')}</button>
    </div>
  </div>`;
}
function paymentScheduleDialog(){
  const payments = projectedPayments();
  const unknown = payments.filter(item => item.amount_minor == null).length;
  let previous = '';
  const rows = payments.map(item => {
    const header = item.due_date === previous ? '' : `<h3 class="timeline-day">${esc(dateLabel(item.due_date,false))}</h3>`;
    previous = item.due_date;
    return header + `<div class="schedule-row"><button class="record-title" data-action="summary-item" data-id="${attr(item.id)}">${esc(item.title)}</button><span>${esc(money(item.amount_minor,item.currency) || 'Amount unset')}</span></div>`;
  }).join('');
  openDialog('30-day payment schedule', 'From today, including each repeat. Overdue instalments are listed in your agenda.', payments.length ?
    `<div class="forecast-total">${totalsHTML(totals(payments),'—')}</div><p class="field-hint">${payments.length} scheduled payments${unknown ? ` · ${unknown} without an amount` : ''}</p>${rows}` :
    empty('calendar','No scheduled payments','Add a confirmed bill or subscription with a due date.','add-bill','Add a bill'));
}
function reviewPanel(){
  const queue = reviewQueue();
  const query = plainSearch(state.search.trim());
  const docs = queue.documents.filter(doc => [doc.filename,doc.text].some(value => plainSearch(value).includes(query)));
  const items = queue.items.filter(item => [item.title,item.merchant,item.notes].some(value => plainSearch(value).includes(query)));
  if (!docs.length && !items.length) return `<section class="panel">${empty('check',query?'No matching reviews':'Review complete',query?'Try another filename, company or title.':'New documents and unconfirmed reminders will appear here.')}</section>`;
  return `<div class="stack">${items.length ? `<section class="panel"><div class="panel-head"><h2 class="panel-title">Confirm details</h2></div><div class="panel-body">${items.map(item => recordRow(item,false)).join('')}</div></section>` : ''}
    ${docs.length ? `<section><h2 class="section-label">Unfiled documents</h2><div class="document-grid">${docs.map(documentCard).join('')}</div></section>` : ''}</div>`;
}
function renderTimeline(items){let section='';return items.map(i=>{const diff=dayDiff(i.due_date),label=diff<0?'Overdue':diff===0?'Today':diff===1?'Tomorrow':diff<7?'Next 7 days':diff<30?'Next 30 days':'Further ahead';const head=label!==section?`<div class="timeline-day">${label}</div>`:'';section=label;return head+recordRow(i,true,true);}).join('');}
function renderInbox(){let query=plainSearch(state.search.trim());const docs=state.data.documents.filter(d=>plainSearch(d.filename+' '+(d.text||'')).includes(query));let items=state.data.items.filter(i=>(state.filter==='returns'?i.kind==='return':state.filter==='warranties'?i.kind==='warranty':true)&&plainSearch([i.title,i.merchant,i.notes,i.due_date,money(i.amount_minor,i.currency)].join(' ')).includes(query)).sort((a,b)=>(a.due_date||'9999').localeCompare(b.due_date||'9999'));return heading('Paperwork','Inbox','Receipts, documents and saved reminders.','upload',nativeApp()?'Add files':'Upload')+`<div class="toolbar"><div class="filter-tabs" aria-label="Inbox view">${[['documents','Documents'],['review','Needs review'],['returns','Returns'],['warranties','Warranties'],['records','All reminders']].map(([f,n])=>`<button class="filter-tab ${state.filter===f?'active':''}" data-filter="${f}" aria-pressed="${state.filter===f}">${n}</button>`).join('')}</div><div class="search-field">${icon('search')}<input type="search" id="search" placeholder="${state.filter==='review'?'Search reviews':state.filter==='documents'?'Search documents':'Search reminders'}" aria-label="Search inbox" value="${attr(state.search)}"></div></div><div id="inbox-results">${state.filter==='review'?reviewPanel():state.filter==='documents'?`${nativeApp()?`<button class="scan-line" data-action="scan-receipt">${icon('camera')}Scan receipt</button>`:`<div class="upload-panel" id="drop-zone"><div class="upload-copy">${icon('upload')}<div><h3>A home for the important stuff.</h3><p>Drop a PDF, photo, text file or saved email here.<br>Up to 12 MB per document. Details stay yours to confirm.</p></div></div><button class="btn secondary small" data-action="upload">Choose a file</button></div>`}${docs.length?`<p class="count-line">${docs.length} document${docs.length===1?'':'s'}</p><div class="document-grid">${docs.map(documentCard).join('')}</div>`:`<section class="panel">${empty('inbox',query?'Nothing matches that search.':'No documents yet',query?'Try a different name or a word from the document.':'Scan a receipt or add a PDF, photo, text file or saved email. You can check the details before setting a reminder.')}</section>`}`:`<div class="button-row mb-18"><button class="btn secondary small" data-action="${state.filter==='returns'?'add-return':state.filter==='warranties'?'add-warranty':'add-item'}">${icon('plus')}Add ${state.filter==='returns'?'a return':state.filter==='warranties'?'a warranty':'a reminder'}</button></div><section class="panel list-panel">${items.length?items.map(i=>recordRow(i,i.status==='active')).join(''):empty(state.filter==='returns'?'return':state.filter==='warranties'?'shield':'calendar','Nothing here just yet.',state.filter==='returns'?'Track a return deadline and link the receipt. No more searching through emails at the last minute.':state.filter==='warranties'?'Keep warranty expiry dates with their original documents.':'Add a reminder to keep the date and its documents together.')}</section>`}</div>`;}
function documentCard(d){const linked=state.data.items.filter(i=>i.document_id===d.id);return `<article class="document-card"><div class="document-top"><span class="record-symbol">${icon(d.mime?.startsWith('image/')?'file':d.mime==='message/rfc822'?'mail':'file')}</span><span class="badge ${linked.length||d.reviewed?'green':'amber'}">${linked.length||d.reviewed?'Filed':'Ready to review'}</span></div><h3><button class="record-title" data-action="review-document" data-id="${attr(d.id)}">${esc(d.filename)}</button></h3><p>${esc(timeLabel(d.created_at))}${linked.length?` · ${linked.length} linked item${linked.length===1?'':'s'}`:''}</p>${d.text?`<p class="doc-snippet">${esc(d.text.slice(0,200))}</p>`:''}<div class="button-row"><button class="btn secondary small" data-action="review-document" data-id="${attr(d.id)}">${icon(linked.length?'file':'edit')}${linked.length||d.reviewed?'View document':'Review details'}</button><a class="icon-btn" href="/api/documents/${encodeURIComponent(d.id)}/download" aria-label="Download ${attr(d.filename)}" download>${icon('download')}</a></div></article>`;}
function renderMoney(){const all=state.data.items.filter(i=>['bill','subscription'].includes(i.kind));const active=all.filter(i=>i.status==='active'&&i.confirmed!==false);const scheduled=projectedPayments();const regular=active.filter(i=>i.recurrence!=='none');const shown=all.filter(i=>state.moneyFilter==='active'?i.status==='active':i.status!=='active').sort((a,b)=>(a.due_date||'9999').localeCompare(b.due_date||'9999'));return heading('Money','Bills & subscriptions','See what’s due and record a payment.','add-bill','Add a bill')+`<div class="money-grid">${stat('Monthly commitments',totalsHTML(totals(regular,true)),'Weekly and yearly payments averaged per month','money',true)}${stat('Due in the next 30 days',totalsHTML(totals(scheduled),'—'),scheduled.length+' scheduled payments, including repeats','calendar')}${stat('Active subscriptions',String(active.filter(i=>i.kind==='subscription').length),'Keep track of what you’re paying for','refresh')}</div><div class="toolbar"><div class="filter-tabs">${[['active','Active payments'],['archived','Completed & cancelled']].map(([f,n])=>`<button class="filter-tab ${state.moneyFilter===f?'active':''}" data-money-filter="${f}" aria-pressed="${state.moneyFilter===f}">${n}</button>`).join('')}</div><button class="btn secondary small" data-action="payment-schedule">${icon('calendar')}30-day schedule</button><button class="btn secondary small" data-action="import-csv">${icon('upload')}Import bank CSV</button></div><section class="panel"><div class="panel-head"><div><h2 class="panel-title">${state.moneyFilter==='active'?'Your payments':'Payment archive'}</h2><div class="panel-sub">${state.moneyFilter==='active'?'Mark a payment paid to move its next due date forward.':'Completed one-off bills and cancelled subscriptions.'}</div></div><span class="quiet-tag">${shown.length} ${shown.length===1?'item':'items'}</span></div><div class="panel-body">${shown.length?shown.map(i=>recordRow(i,i.status==='active')).join(''):empty('money',state.moneyFilter==='active'?'Know what’s coming out.':'No archived payments.','Add a regular bill, or import transactions to find possible subscriptions. Nothing is added without your review.','add-bill','Add your first bill')}</div></section><div class="info-box mt-22">${icon('info')}<p>Amounts in different currencies stay separate. Monthly commitments are estimates, not a balance forecast. Bank CSV imports identify patterns from at least three matching payments.</p></div>`;}
function renderWatches(){const watches=state.data.watches.filter(w=>state.watchFilter==='all'||(state.watchFilter==='active'?w.enabled:!w.enabled));return heading('Page alerts','Watchlist','Get an alert when a public page matches your search.','add-watch','Add a watch')+`<div class="toolbar"><div class="filter-tabs">${[['all','All watches'],['active','Active'],['paused','Paused']].map(([f,n])=>`<button class="filter-tab ${state.watchFilter===f?'active':''}" data-watch-filter="${f}" aria-pressed="${state.watchFilter===f}">${n}</button>`).join('')}</div><span class="count-line">${state.data.watches.filter(w=>w.enabled).length} active · ${nativeApp()?'checks run on this phone':'checks run on your server'}</span></div>${watches.length?`<div class="watch-grid">${watches.map(watchCard).join('')}</div>`:`<section class="panel">${empty('watch','Spend less time refreshing.','Watch a job board, rental page, product or appointment listing. Choose the words that matter, then let Daykeep check for you.','add-watch','Create your first watch')}</section>`}<div class="info-box mt-23">${icon('info')}<p>Watches read public page text. Pages requiring sign-in, JavaScript or anti-bot checks may not work. Alerts highlight matches; they don’t make bookings or purchases.</p></div>`;}
function watchCard(w){return `<article class="watch-card ${!w.enabled?'paused':''}"><div class="watch-head"><span class="record-symbol watch">${icon('watch')}</span><span class="badge ${w.error?'red':w.enabled?'green':''}">${w.error?'Needs attention':w.enabled?'Watching':'Paused'}</span></div><h2 class="watch-title">${esc(w.title)}</h2><a class="watch-url" href="${attr(w.url)}" target="_blank" rel="noopener noreferrer">${esc(domain(w.url))} ${icon('external')}</a><div class="watch-conditions">${w.include_terms?`<span class="badge">Include: ${esc(w.include_terms)}</span>`:w.price_below==null?'<span class="badge">Page changes</span>':''}${w.exclude_terms?`<span class="badge">Exclude: ${esc(w.exclude_terms)}</span>`:''}${w.price_below!==null&&w.price_below!==undefined?`<span class="badge">At or below ${esc(money(w.price_below*100,w.currency))}</span>`:''}</div><div class="watch-status"><p>${esc(w.last_status||'Waiting for its first check')}</p><p>Last checked: ${esc(timeLabel(w.last_checked))}</p>${w.enabled&&w.next_check?`<p>Next check from ${esc(timeLabel(w.next_check))}</p>`: ''}${w.last_price!==null&&w.last_price!==undefined?`<p>Last detected price: ${esc(money(w.last_price*100,w.currency))}</p>`:''}${w.error?`<p class="error-text">${esc(w.error)}</p>`:''}${w.last_excerpt?`<div class="watch-excerpt">${esc(w.last_excerpt)}</div>`:''}</div><div class="button-row"><button class="btn secondary small" data-action="check-watch" data-id="${attr(w.id)}">${icon('refresh')}Check now</button><button class="icon-btn" data-action="toggle-watch" data-id="${attr(w.id)}" aria-label="${w.enabled?'Pause':'Resume'} ${attr(w.title)}">${icon(w.enabled?'pause':'play')}</button><button class="btn ghost small" data-action="edit-watch" data-id="${attr(w.id)}">Edit</button></div></article>`;}
let pendingAlert = null;
async function openPendingAlert(){
  if (!pendingAlert) return;
  const id = pendingAlert;
  pendingAlert = null;
  history.replaceState(null,'','#notifications');
  const note = state.data.notifications.find(n => n.id === id);
  if (!note) { toast('This alert is no longer available.'); return; }
  const item = state.data.items.find(i => i.id === note.item_id);
  const watch = state.data.watches.find(w => w.id === note.watch_id);
  const doc = state.data.documents.find(d => d.id === note.document_id);
  if (item) itemSummary(item.id);
  else if (watch) openDialog(watch.title, timeLabel(note.created_at),
    `<p>${esc(note.body)}</p><div class="form-actions"><button class="btn secondary" data-action="edit-watch" data-id="${attr(watch.id)}">Edit watch</button><a class="btn primary" href="${attr(watch.url)}" target="_blank" rel="noopener noreferrer">Open listing</a></div>`);
  else if (doc) reviewDocument(doc.id);
  else openDialog(note.title, timeLabel(note.created_at), `<p>${esc(note.body)}</p>`);
  if (!note.read) {
    try { await api('/notifications/'+encodeURIComponent(id)+'/read','POST',{}); note.read=true; renderApp(); }
    catch { toast('Alert opened. Its read status could not be saved.',true); }
  }
}
function renderNotifications(){let notifications=[...state.data.notifications].sort((a,b)=>b.created_at.localeCompare(a.created_at));return heading('Updates','Your notifications','Reminders and matches from your watchlist.','', '')+`<section class="panel"><div class="panel-head"><h2 class="panel-title">Recent activity</h2>${unread().length?'<button class="text-btn" data-action="read-all">Mark all as read</button>':'<span class="quiet-tag">All caught up</span>'}</div><div class="panel-body">${notifications.length?notifications.map(n=>`<article class="notification-row ${n.read?'is-read':''}"><span class="record-symbol ${n.watch_id?'watch':''}">${icon(n.watch_id?'watch':'bell')}</span><div class="record-main"><h3>${esc(n.title)}</h3><p>${esc(n.body)}</p><small>${esc(timeLabel(n.created_at))}${n.delivered||n.native_delivered?' · Phone alert sent':''}</small><div class="button-row">${n.item_id&&state.data.items.some(i=>i.id===n.item_id)?`<button class="text-btn" data-action="edit-item" data-id="${attr(n.item_id)}">View reminder</button>`:''}${n.watch_id&&state.data.watches.some(w=>w.id===n.watch_id)?`<button class="text-btn" data-action="edit-watch" data-id="${attr(n.watch_id)}">View watch</button>`:''}${n.document_id&&state.data.documents.some(d=>d.id===n.document_id)?`<button class="text-btn" data-action="review-document" data-id="${attr(n.document_id)}">View document</button>`:''}</div></div>${!n.read?`<button class="icon-btn" data-action="read-notification" data-id="${attr(n.id)}" aria-label="Mark notification read">${icon('check')}</button>`:''}</article>`).join(''):empty('bell','Nothing needs a nudge yet.','Once you have confirmed deadlines or watched pages, relevant reminders will appear here.')}</div></section>`;}
function field(name,label,value='',opts={}){const id='field-'+name;return `<div class="field ${opts.full?'full':''}"><label for="${id}">${label}${opts.required?' <span aria-hidden="true">*</span>':''}</label>${opts.options?`<select id="${id}" name="${name}" ${opts.required?'required':''}>${opts.options.map(([v,l])=>`<option value="${attr(v)}" ${String(value)===String(v)?'selected':''}>${esc(l)}</option>`).join('')}</select>`:opts.textarea?`<textarea id="${id}" name="${name}" ${opts.required?'required':''} ${opts.rows?`rows="${opts.rows}"`:''} placeholder="${attr(opts.placeholder||'')}">${esc(value)}</textarea>`:`<input id="${id}" name="${name}" type="${opts.type||'text'}" value="${attr(value)}" placeholder="${attr(opts.placeholder||'')}" ${opts.required?'required':''} ${opts.min!==undefined?`min="${opts.min}"`:''} ${opts.step?`step="${opts.step}"`:''} ${opts.maxlength?`maxlength="${opts.maxlength}"`:''} ${opts.autocomplete?`autocomplete="${opts.autocomplete}"`:''}>`}${opts.help?`<small>${opts.help}</small>`:''}</div>`;}
function renderSettings(){if(nativeApp())return renderNativeSettings();const s=state.data.settings;return heading('Settle in','Make Daykeep yours.','Choose how you’re reminded and keep your information portable.','')+`<div class="settings-grid"><section class="panel"><div class="panel-head"><div><h2 class="panel-title">Dates & reminders</h2><div class="panel-sub">A heads-up, with time to act.</div></div>${icon('calendar')}</div><div class="panel-body"><form data-form="settings-general"><div class="form-error" role="alert" hidden></div><div class="form-grid">${field('timezone','Time zone',s.timezone||'Europe/London',{full:true,placeholder:'Europe/London',help:'Use an IANA time zone such as Europe/London or Asia/Karachi.'})}${field('reminder_days','Days before a deadline',(s.reminder_days||[7,3,1,0]).join(', '),{full:true,placeholder:'7, 3, 1, 0',help:'Comma-separated days. 0 means on the deadline. Only confirmed items generate reminders.'})}</div><div class="form-actions"><button class="btn primary small" type="submit">Save preferences</button></div></form></div></section><section class="panel"><div class="panel-head"><div><h2 class="panel-title">Phone notifications</h2><div class="panel-sub">Optional alerts through ntfy.</div></div>${icon('phone')}</div><div class="panel-body"><form data-form="settings-ntfy"><div class="form-error" role="alert" hidden></div><div class="form-grid">${field('ntfy_url','Your ntfy topic URL',s.ntfy_url||'',{type:'url',full:true,placeholder:'https://ntfy.sh/your-private-topic',help:'Use a protected topic for private information. Your notification title and text are sent to this server.'})}${field('ntfy_token','Access token','',{type:'password',full:true,autocomplete:'new-password',help:s.ntfy_token_configured?'A token is saved. Leave blank to keep it.':'Only needed if your topic requires authentication.'})}</div><div class="form-actions"><button class="btn primary small" type="submit">Save notifications</button></div></form><div class="section-note">${icon('info')}<span>In-app reminders work without this. The ntfy app must subscribe to the same topic to receive phone alerts.</span></div></div></section><section class="panel settings-full"><div class="panel-head"><div><h2 class="panel-title">Email inbox</h2><div class="panel-sub">Bring in documents from a mailbox you control.</div></div>${icon('mail')}</div><div class="panel-body"><form data-form="settings-email"><div class="form-error" role="alert" hidden></div><div class="form-grid">${field('imap_host','IMAP server',s.imap_host||'',{placeholder:'imap.example.com'})}${field('imap_port','TLS port',s.imap_port||993,{type:'number',min:1})}${field('imap_user','Email / username',s.imap_user||'',{autocomplete:'username',placeholder:'you@example.com'})}${field('imap_password','App password','',{type:'password',autocomplete:'new-password',help:s.imap_password_configured?'A password is saved. Leave blank to keep it.':'Use a provider-specific app password where required.'})}${field('imap_folder','Folder to import',s.imap_folder||'INBOX',{placeholder:'Daykeep',help:'Create a dedicated folder or forwarding rule in your email provider first.'})}<div class="field"><label class="checkbox-label mt-28"><input type="checkbox" name="imap_enabled" ${s.imap_enabled?'checked':''}><span>Automatically import from this folder<br><small>Encrypted IMAP connection. Messages are never deleted or marked read.</small></span></label></div></div><div class="form-actions"><button class="btn secondary small" type="button" data-action="sync-email">${icon('refresh')}Import now</button><button class="btn primary small" type="submit">Save email connection</button></div></form></div></section><section class="panel"><div class="panel-head"><div><h2 class="panel-title">Your data, to keep</h2><div class="panel-sub">Take a copy whenever you like.</div></div>${icon('download')}</div><div class="panel-body"><div class="button-row"><a class="btn secondary small" href="/api/backup" download>${icon('download')}Full backup</a><a class="btn secondary small" href="/api/export" download>Export JSON</a><a class="btn secondary small" href="/api/calendar.ics" download>Calendar (.ics)</a></div><div class="section-note">${icon('lock')}<span>Backups include original documents and your records. Store them somewhere private. Passwords and connection secrets are excluded.</span></div></div></section><section class="panel"><div class="panel-head"><div><h2 class="panel-title">On this server</h2><div class="panel-sub">Daykeep ${esc(state.data.capabilities.version||'0.1.0')}</div></div>${icon('shield')}</div><div class="panel-body"><div class="document-detail-meta"><span class="badge ${state.data.capabilities.pdf?'green':'amber'}">PDF text ${state.data.capabilities.pdf?'available':'unavailable'}</span><span class="badge ${state.data.capabilities.ocr?'green':'amber'}">Photo OCR ${state.data.capabilities.ocr?'available':'not installed'}</span></div><p class="field-hint">${state.data.capabilities.ocr?'Scans are read locally. Always check dates and amounts before confirming them.':'Documents can still be saved and entered manually. Install Tesseract on your server to read text in photos.'}</p><button class="btn secondary small" data-action="logout">${icon('logout')}Lock Daykeep</button><div class="install-tip">${icon('phone')}<span>On Android, open your browser menu and choose “Add to Home screen” to keep Daykeep close.</span></div></div></section></div>`;}

let alertOfferShown = false;
function offerAlerts(){
  if (alertOfferShown || window.DaykeepGetNativeStatus?.().alert_offer_dismissed || !notificationPrompt()) return;
  alertOfferShown = true;
  openDialog('Get phone reminders?', 'Allow Daykeep to notify you when a deadline approaches or a watch matches.', '<div class="form-actions"><button class="btn secondary" data-action="dismiss-alert-offer">Later</button><button class="btn primary" data-action="enable-here">Enable alerts</button></div>');
}
function nativeAction(method){const bridge=window.DaykeepNative;if(!bridge||typeof bridge[method]!=='function'){toast('This option is not available in this app version.',true);return;}bridge[method]();}
function renderNativeSettings(){
  const s=state.data.settings,c=state.data.capabilities;
  const system=window.DaykeepGetNativeStatus?.()||{};
  const permission=system.notifications_enabled, battery=system.battery_optimization_ignored;
  const days=s.reminder_days||[7,3,1,0];
  const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
  const section=(iconName,title,body)=>`<section class="panel"><div class="panel-head"><h2 class="panel-title">${title}</h2>${icon(iconName)}</div><div class="panel-body">${body}</div></section>`;
  return heading('Daykeep','Settings','Manage alerts, backups and privacy.','')+`<div class="settings-grid">
    ${section('calendar','Dates & reminders',`<form data-form="settings-general">
      <div class="form-error" role="alert" hidden></div>
      <fieldset class="advance-options"><legend>Remind me</legend><div class="button-row">
        ${[[0,'On the day'],[1,'1 day before'],[3,'3 days'],[7,'1 week'],[14,'2 weeks']].map(([n,label])=>`<button class="filter-tab" type="button" data-action="toggle-day" data-offset="${n}" aria-pressed="${days.includes(n)}">${label}</button>`).join('')}
      </div></fieldset>
      <details class="extra-fields" ${days.some(n=>![0,1,3,7,14].includes(n))?'open':''}><summary>Custom days &amp; time zone</summary>
        ${field('reminder_days','Days before a deadline',days.join(', '),{help:'Use commas to separate up to 15 values. Enter 0 for the due date.'})}
        ${field('timezone','Time zone',s.timezone||'Europe/London',{placeholder:'Europe/London'})}
        ${zone?`<button type="button" class="text-btn" data-action="local-zone" data-zone="${attr(zone)}">Use phone time zone · ${esc(zone)}</button>`:''}
      </details>
      <div class="form-actions"><button class="btn primary" type="submit">Save preferences</button></div>
    </form>`)}
    ${section('bell','Android notifications',`<p class="setting-status"><span class="badge ${permission?'green':'amber'}">${permission?'Notifications are allowed':permission===false?'Notifications are off':'Check phone settings'}</span></p>
      <div class="button-row">${permission!==true?`<button class="btn primary" data-action="native-notifications">Enable notifications</button>`:''}<button class="btn secondary" data-action="native-notification-settings">Notification settings</button></div>
      <details><summary>Late reminders &amp; battery use</summary>
        <p class="field-hint">${battery?'Unrestricted battery use':'Battery use managed by Android'}. Battery saving can delay reminders and page checks. Open Daykeep to catch up. Android controls lock-screen previews.</p>
        <button class="btn secondary" data-action="native-battery">Battery settings</button></details>`)}
    ${section('download','Backups & exports',`<p class="field-hint">A full backup includes original documents. Save a private copy before changing phones or uninstalling.</p>
      <div class="button-row"><a class="btn primary" href="/api/backup" download>Save full backup</a>
      <button class="btn secondary" data-action="native-restore">Restore backup</button></div>
      <details><summary>Export calendar or data</summary>
        <div class="button-row"><a class="btn secondary" href="/api/calendar.ics" download>Export calendar</a><a class="btn secondary" href="/api/export" download>Export JSON</a></div>
      </details>`)}
    ${section('shield','Help & privacy',`<div class="button-row"><button class="btn secondary" data-action="native-help">Help &amp; getting started</button>
      <button class="btn secondary" data-action="native-privacy">Privacy policy</button></div>
      <p class="field-hint">Daykeep ${esc(c.version||system.version||'')} for Android · Your records stay on this phone. Use a screen lock to protect them.</p>
      <p class="field-hint">Photo text recognition runs on your phone. Google ML Kit may send performance metrics, but your images and recognised text stay on the device. <a href="https://developers.google.com/ml-kit/terms" target="_blank" rel="noopener noreferrer">Learn more</a></p>`)}
    ${c.email?`<details class="panel email-options settings-full"><summary>Optional email import${s.imap_enabled?' · On':''}</summary>${nativeEmailSettings(s)}</details>`:''}
  </div>`;
}
function syncDayButtons(form){
  const days=form.elements.reminder_days.value.split(',').map(s=>s.trim()).filter(Boolean).map(Number);
  form.querySelectorAll('[data-offset]').forEach(b=>b.setAttribute('aria-pressed',String(days.includes(Number(b.dataset.offset)))));
}
function nativeHelp(){openDialog('Help & getting started','Keep the useful details. Check them once.',`
<details open><summary>Save your first reminder</summary><p>On Today, tap a date to filter your agenda. Tap Reminder to use that date, choose a repeat if needed and save. Tap the date again to show everything. Use Undo after completing a reminder, or open it in Inbox → All reminders and undo the last completion before making other changes. Enable notifications when prompted if you want phone alerts.</p></details>
<details><summary>Scan, share or upload a receipt</summary><p>Tap Scan or Files on Today, choose a document, or share a PDF/photo/text to Daykeep from another app. Review the extracted date and amount against the original. Save a reminder or mark the document filed when no action is needed.</p></details>
<details><summary>Recurring bills</summary><p>Choose a repeat interval when saving a bill. Record payment moves it to the next due date. To correct a mistake, tap Undo or open the bill and choose Undo last payment before editing it. The 30-day schedule includes repeated payments and keeps currencies separate.</p></details>
<details><summary>Page watches</summary><p>Add a public page and the words you want to find. Open Daykeep to run checks; Android also schedules background checks. Private pages and pages requiring sign-in are unsupported. Results are leads for you to check, not bookings or purchases.</p></details>
<details><summary>Backups and a new phone</summary><p>Settings → Save full backup includes your records and original documents. Use Restore backup on the new phone. Restoring replaces current records, so back up those first. JSON and calendar exports do not replace a full backup. Mailbox passwords are excluded.</p></details>
<details><summary>Late reminders or missed updates</summary><p>Check notification permission, notification channels and background battery access in Settings. Force-stopping Daykeep pauses background work until you reopen it. Android can delay checks; they are not exact alarms.</p></details>
<p>Support: <strong>totastudiosupport@gmail.com</strong>. Include the app version, Android version and steps to reproduce. Do not email receipts, bank statements, passwords or other private records.</p>`);}
function nativePrivacy(){openDialog('Daykeep privacy policy','Effective 5 December 2026',`
<p>Daykeep is free, with no ads, in-app purchases or developer-operated account service. Support and privacy contact: <strong>totastudiosupport@gmail.com</strong>.</p>
<h3>Information on your phone</h3><p>Documents, extracted text, reminders, financial records, watches and preferences are kept in private app storage until you delete them, clear storage or uninstall. Your device screen lock protects access; Daykeep is not a separately encrypted vault. Android automatic backup is disabled.</p>
<h3>Optional connections</h3><p>Enabled page watches connect to websites you choose, which receive your IP address and page request. If you configure email import, the app connects to your mail provider using encrypted IMAP; the credentials stay on your device and are excluded from backups. These services have their own privacy policies.</p>
<h3>Reading photos</h3><p>Text recognition runs on your phone with Google ML Kit. Document images and recognised text are not sent for recognition. ML Kit may send device and application information, per-installation identifiers, and performance or error information to Google. See Google's ML Kit terms and data disclosure for details.</p>
<h3>Files and reminders</h3><p>Only files you choose or share are imported. Exported files and calendar events are saved to the destination you choose; a cloud provider may sync them. Notifications can show private reminder details on your lock screen. You control permissions and visibility in Android settings.</p>
<h3>Delete or move your data</h3><p>Delete individual records in the app. To erase everything, use Android Settings → Apps → Daykeep → Storage → Clear storage, or uninstall. Export a full backup first if needed. Delete exported copies separately. There is no account to delete.</p>
<h3>Contact and changes</h3><p>If you email support, your email provider and Gmail process that message. Please send only the information needed to resolve the issue. Request deletion of support correspondence at the address above. We keep correspondence only as long as needed for support and any applicable obligations. This policy will be updated when the app's data handling changes.</p>`);}

function nativeEmailSettings(s){return `<section class="panel settings-full"><div class="panel-head"><div><h2 class="panel-title">Email inbox</h2><div class="panel-sub">Import documents from a mailbox you control.</div></div>${icon('mail')}</div><div class="panel-body"><form data-form="settings-email"><div class="form-error" role="alert" hidden></div><div class="form-grid">${field('imap_host','IMAP server',s.imap_host||'',{placeholder:'imap.example.com'})}${field('imap_port','TLS port',s.imap_port||993,{type:'number',min:993})}${field('imap_user','Email / username',s.imap_user||'',{autocomplete:'username',placeholder:'you@example.com'})}${field('imap_password','App password','',{type:'password',autocomplete:'new-password',help:s.imap_password_configured?'A password is saved. Leave blank to keep it.':'Use your email provider’s app password where required.'})}${field('imap_folder','Folder to import',s.imap_folder||'INBOX',{placeholder:'Daykeep',help:'Create a dedicated folder or forwarding rule in your email provider first.'})}<div class="field"><label class="checkbox-label mt-28"><input type="checkbox" name="imap_enabled" ${s.imap_enabled?'checked':''}><span>Automatically import from this folder<br><small>Encrypted connection. Messages are never deleted or marked read.</small></span></label></div></div><div class="form-actions"><button class="btn secondary" type="button" data-action="sync-email">${icon('refresh')}Import now</button><button class="btn primary" type="submit">Save email connection</button></div></form></div></section>`;}

function renderAuth(){const setup=state.session?.setup_required;app.innerHTML=`<div class="auth-screen"><section class="auth-art"><div class="brand"><img src="/static/icon.svg" alt="">Daykeep</div><div class="auth-message"><div class="eyebrow">A LITTLE LESS TO REMEMBER</div><h1>Life has enough<br>tabs open.<br><em>Close a few.</em></h1><p>Your documents, deadlines, bills and opportunities. Together in one calm, private space.</p><div class="auth-feature">${icon('check')}Remember the dates that matter</div><div class="auth-feature">${icon('check')}See what’s coming out, and when</div><div class="auth-feature">${icon('check')}Let good opportunities find you</div></div><small>Built for your everyday. Stored on your device.</small></section><main class="auth-form-panel" id="main"><div class="auth-card"><div class="eyebrow">YOUR PERSONAL SPACE</div><h2>${setup?'A fresh start.':'Welcome back.'}</h2><p>${setup?'Create a password to protect your documents and personal information. You’re a moment away from a little more organised.':'Unlock your space and pick up where you left off.'}</p><form data-form="auth"><div class="form-error" role="alert" hidden></div><div class="field"><label for="password">${setup?'Create a password':'Your password'}</label><div class="password-wrap"><input type="password" id="password" name="password" autocomplete="${setup?'new-password':'current-password'}" minlength="10" required placeholder="${setup?'At least 10 characters':'Enter your password'}"><button type="button" class="password-toggle" data-action="toggle-password" aria-label="Show password">${icon('watch')}</button></div>${setup?'<small>Keep this safe. Your password stays on this server.</small>':''}</div>${setup?field('confirm_password','Confirm password','',{type:'password',required:true,autocomplete:'new-password'}):''}<button class="btn primary" type="submit">${setup?'Create my space':'Unlock Daykeep'}</button></form><div class="auth-footer">${icon('shield')}<span>No cloud account. No subscription.<br>Your information belongs with you.</span></div></div></main></div>`;if(!setup)setTimeout(()=>$('#password')?.focus(),100);}
let draftSnapshot=null;
function trackedForm(form){return form&&['quick','item','watch','csv'].includes(form.dataset.form);}
function formSnapshot(form){return JSON.stringify([...new FormData(form)].map(([k,v])=>[k,typeof v==='string'?v:v.name]));}
function requestClose(){
  const form=dialog.querySelector('form[data-form]');
  const guard=dialog.querySelector('.discard-prompt');
  if(guard){guard.remove();return;}
  if(form?.dataset.saving==='yes')return;
  if(trackedForm(form) && draftSnapshot!==null && draftSnapshot!==formSnapshot(form)){
    const box=document.createElement('div');
    box.className='discard-prompt';box.setAttribute('role','alert');
    box.innerHTML=`<strong>Discard your changes?</strong><div class="button-row"><button class="btn primary" data-action="keep-draft">Keep editing</button><button class="btn danger" data-action="discard-draft">Discard</button></div>`;
    dialog.querySelector('.dialog-body').prepend(box);
    dialog.scrollTop=0;box.querySelector('button').focus();return;
  }
  dialog.close();
}
window.DaykeepRequestClose=requestClose;
dialog.addEventListener('cancel',e=>{e.preventDefault();requestClose();});
function openDialog(title,subtitle,body){dialog.innerHTML=`<header class="dialog-header"><div><h2 id="dialog-title">${esc(title)}</h2>${subtitle?`<p>${esc(subtitle)}</p>`:''}</div><button class="icon-btn" data-action="close-dialog" aria-label="Close dialog">${icon('close')}</button></header><div class="dialog-body">${body}<div class="dialog-feedback" role="status" aria-live="polite"></div></div>`;if(!dialog.open)dialog.showModal();dialog.scrollTop=0;
  const form=dialog.querySelector('form[data-form]');
  draftSnapshot=trackedForm(form)?formSnapshot(form):null;
setTimeout(()=>{if(dialog.querySelector('form[data-form=quick]'))return;const title=dialog.querySelector('#dialog-title');if(title){title.tabIndex=-1;title.focus({preventScroll:true});}},80);}
function choice(symbol,title,desc,action){return `<button class="choice-button" data-action="${action}"><span class="step-icon">${icon(symbol)}</span><span><strong>${title}</strong><small>${desc}</small></span>${icon('chevron')}</button>`;}
function addMenu(){openDialog('What would you like to keep?','Start with the thing you don’t want to forget.',`<div class="dialog-choices">${choice('file','A document or receipt','Upload a bill, photo, letter or saved email.','upload')}${choice('money','A bill or subscription','Keep track of payments and renewals.','add-bill')}${choice('return','A return deadline','Remember the last day to return an item.','add-return')}${choice('shield','A warranty','Store the expiry date with its receipt.','add-warranty')}${choice('calendar','A reminder','An important date, with room for the details.','add-item')}${choice('watch','An opportunity','Watch a public page for something useful.','add-watch')}</div>`);}
function itemDialog(item={},doc=null,nextIds=''){
  const editing=!!item.id, currency=item.currency||'GBP';
  const seed={kind:'task',title:'',merchant:'',amount_minor:null,currency,due_date:'',recurrence:'none',status:'active',notes:'',confirmed:true,...item};
  const documentId=item.document_id||doc?.id||'';
  const source=doc||state.data.documents.find(d=>d.id===documentId);
  const currencies=['GBP','EUR','USD','PKR','AED','CAD','AUD'];
  if(!currencies.includes(currency))currencies.push(currency);
  const action=editing?'Edit '+(names[seed.kind]||'reminder').toLowerCase():doc?'Check the details':'Add a '+(names[seed.kind]||'reminder').toLowerCase();
  const label=seed.kind==='return'?'Return by':seed.kind==='warranty'?'Warranty ends':'Due date';
  openDialog(action,doc?'Check the date and amount against your original.':'',`<form data-form="item" data-id="${attr(item.id||'')}">
    <div class="form-error" role="alert" hidden></div>
    ${source?`<div class="source-line">${icon('file')}<span>${esc(source.filename)}</span>${nativeApp()?originalButton(source.id):`<a href="/api/documents/${encodeURIComponent(source.id)}/download" download>Save original</a>`}</div>`:''}
    <div class="form-grid">
      ${field('title','Title',seed.title,{full:true,required:true,maxlength:200,placeholder:seed.kind==='return'?'e.g. Return the headphones':'e.g. Broadband renewal'})}
      ${field('due_date',label,seed.due_date||'',{type:'date'})}
      ${field('kind','Type',seed.kind,{options:Object.entries(names)})}
      ${field('amount','Amount',seed.amount_minor==null?'':(seed.amount_minor/100).toFixed(2),{type:'number',step:'0.01',min:0,placeholder:'0.00'})}
      ${field('currency','Currency',currency,{options:currencies.map(code=>[code,code])})}
      ${field('recurrence','Repeat',seed.recurrence,{full:true,options:repeatOptions})}
    </div>
    <details class="extra-fields" ${(seed.notes||seed.merchant||seed.status!=='active')?'open':''}>
      <summary>Company, notes &amp; document${editing?' · Status':''}</summary>
      <div class="form-grid">
        ${field('merchant','Company or retailer',seed.merchant,{full:true,maxlength:200})}
        ${field('document_id','Linked document',documentId,{full:true,options:[['','No document'],...state.data.documents.map(d=>[d.id,d.filename])]})}
        ${field('notes','Notes',seed.notes,{full:true,textarea:true,rows:2,placeholder:'Reference number or details'})}
        ${editing?field('status','Status',seed.status,{full:true,options:[['active','Active'],['completed','Completed'],['cancelled','Cancelled']]}):'<input type="hidden" name="status" value="active">'}
      </div>
    </details>
    ${source?.text?`<details class="disclosure"><summary>Read extracted text</summary><div class="extraction-preview">${esc(source.text.slice(0,16000))}</div></details>`:''}
    <label class="checkbox-label confirmation"><input type="checkbox" name="confirmed" ${seed.confirmed!==false&&!doc?'checked':''}><span>Details checked<br><small>Leave unticked to save for review without alerts.</small></span></label>
    <div class="form-actions">${editing?`<button type="button" class="btn danger small delete-action" data-action="delete-item" data-id="${attr(item.id)}">${icon('trash')}Delete</button>`:''}
      <button type="button" class="btn secondary" data-action="close-dialog">Cancel</button>
      <button type="submit" class="btn primary">${editing?'Save changes':'Save reminder'}</button>
      ${doc&&nextIds?`<button type="submit" class="btn secondary" data-next-ids="${attr(nextIds)}">Save &amp; review next</button>`:''}
    </div></form>`);
}
function openNextDocument(orderedIds){
  const pending=new Set(reviewQueue().documents.map(doc=>doc.id));
  const ids=orderedIds.split(',').filter(id=>pending.has(id));
  if(ids.length)reviewDocument(ids[0],ids);
}
function batchSummary(files){
  const added=files.filter(file=>file.document_id&&!file.existing).length;
  const existing=files.filter(file=>file.document_id&&file.existing).length;
  const failed=files.filter(file=>file.error).length;
  const pending=new Set(reviewQueue().documents.map(doc=>doc.id));
  const ids=[...new Set(files.map(file=>file.document_id).filter(id=>pending.has(id)))];
  const counts=[added+' added',existing?existing+' already saved':'',failed?failed+' failed':''].filter(Boolean).join(' · ');
  const rows=files.map(file=>`<li><div><strong>${esc(file.filename)}</strong>
    <small>${esc(file.error||(file.existing?'Already saved':'Added'))}</small></div>
    ${file.document_id?`<button class="btn ghost small" data-action="review-document" data-id="${attr(file.document_id)}">Open</button>`:''}</li>`).join('');
  openDialog('Import results',counts,`<ul class="import-results">${rows}</ul><div class="form-actions">
    <button class="btn secondary" data-action="close-dialog">Done</button>
    ${ids.length?`<button class="btn primary" data-action="start-review" data-ids="${attr(ids.join(','))}">Review ${ids.length} document${ids.length===1?'':'s'}</button>`:''}</div>`);
}
function reviewDocument(id,selection=null){let d=state.data.documents.find(x=>x.id===id);if(!d)return;const linked=state.data.items.filter(i=>i.document_id===id);const remaining=reviewQueue().documents.map(doc=>doc.id);
const next=(selection||remaining).filter(other=>other!==id&&remaining.includes(other));
const fileNext=next.length&&!linked.length&&!d.reviewed?`<button class="btn primary small" data-action="file-next" data-ids="${attr(next.join(','))}" data-id="${attr(id)}">File &amp; review next</button>`:'';
const suggestion=d.suggestions||{};
const facts=[['Company',suggestion.merchant],['Amount',money(suggestion.amount_minor,suggestion.currency)],['Date',suggestion.due_date?dateLabel(suggestion.due_date,false):'']].filter(([,v])=>v);
openDialog(d.filename,'',`${facts.length?`<div class="receipt-facts"><strong>Suggested details</strong><dl>${facts.map(([key,value])=>`<div><dt>${key}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl><small>Check against the original before saving.</small></div>`:''}<div class="document-detail-meta"><span class="badge ${linked.length||d.reviewed?'green':'amber'}">${linked.length||d.reviewed?'Filed':'Needs review'}</span><span class="badge">${esc(d.extraction_status||'Saved')}</span></div><p class="field-hint">${esc(d.extraction_note||`The document is stored ${localPlace()}. Check the original before confirming any extracted dates.`)}</p><div class="button-row receipt-actions">${originalButton(id)}<a class="btn secondary small" href="/api/documents/${encodeURIComponent(id)}/download" download>${icon('download')}Save copy</a>${nativeApp()&&d.deferred_extraction?`<button class="btn secondary small" data-action="extract-document" data-id="${attr(id)}">${icon('file')}Extract text</button>`:''}<button class="btn primary small" data-action="create-from-document" data-next-ids="${attr(next.join(','))}" data-id="${attr(id)}">${icon('plus')}Create a reminder</button><button class="btn secondary small" data-action="create-from-document" data-next-ids="${attr(next.join(','))}" data-kind="return" data-id="${attr(id)}">Track return</button><button class="btn secondary small" data-action="create-from-document" data-next-ids="${attr(next.join(','))}" data-kind="warranty" data-id="${attr(id)}">Track warranty</button>${!linked.length?`<button class="btn ghost small" data-action="file-document" data-id="${attr(id)}">${d.reviewed?'Move back to review':'File without a reminder'}</button>`:''}${fileNext}</div>${linked.length?`<div class="section-label">LINKED REMINDERS</div>${linked.map(i=>`<div class="linked-record"><span>${esc(i.title)}<br><small class="field-hint">${esc(names[i.kind])} · ${esc(dateLabel(i.due_date))}</small></span><button class="btn ghost small" data-action="edit-item" data-id="${attr(i.id)}">Edit</button></div>`).join('')}`:''}<details class="disclosure" ${!linked.length&&!facts.length?'open':''}><summary>Extracted text</summary><div class="extraction-preview">${esc(d.text||'No text could be extracted. You can still create a reminder and enter the details yourself.')}</div></details><div class="form-actions">${!linked.length?`<button class="btn danger small delete-action" data-action="delete-document" data-id="${attr(id)}">${icon('trash')}Delete document</button>`:'<small class="field-hint">Unlink reminders before deleting this document.</small>'}<button class="btn secondary" data-action="close-dialog">Done</button></div>`);}
function watchDialog(w={},fromShare=false){openDialog(w.id?'Fine-tune your watch':'Watch for something good','Tell Daykeep what to look for on a public web page.',`<form data-form="watch" data-id="${attr(w.id||'')}"><div class="form-error" role="alert" hidden></div><div class="form-grid">${field('title','Give it a name',w.title||'',{full:true,required:true,maxlength:200,placeholder:'e.g. Remote design jobs'})}${field('url','Page to watch',w.url||'',{full:true,required:true,type:'url',placeholder:'https://example.com/jobs',help:'A public HTTP or HTTPS page, without a sign-in.'})}${field('include_terms','Must include',w.include_terms||'',{full:true,placeholder:'remote, designer',help:'Comma-separated words or phrases. All must appear. Leave empty to watch any text change.'})}${field('exclude_terms','Must not include',w.exclude_terms||'',{full:true,placeholder:'senior, unpaid',help:'Skip a match when any of these terms appears.'})}${field('price_below','Price below (optional)',w.price_below??'',{type:'number',min:0,step:'0.01',placeholder:'e.g. 150',help:'Only matches when the page has one unambiguous price.'})}${field('currency','Price currency',w.currency||'GBP',{options:[['GBP','GBP'],['EUR','EUR'],['USD','USD'],['PKR','PKR'],['AED','AED'],['CAD','CAD'],['AUD','AUD']]})}${field('interval_minutes','Check frequency',w.interval_minutes||360,{full:true,options:[[15,'Every 15 minutes'],[60,'Every hour'],[180,'Every 3 hours'],[360,'Every 6 hours'],[720,'Every 12 hours'],[1440,'Once a day'],...(![15,60,180,360,720,1440].includes(w.interval_minutes)&&w.interval_minutes?[[w.interval_minutes,`Every ${w.interval_minutes} minutes`]]:[])],help:nativeApp()?'Choose a gentle frequency. Android may delay background checks to save battery.':'Choose a gentle frequency. Your server needs to be running.'})}<div class="field full"><label class="checkbox-label"><input type="checkbox" name="enabled" ${w.enabled!==false?'checked':''}><span>Keep this watch active</span></label></div></div><div class="info-box mt-20">${icon('info')}<p>Page text only: sites that rely on JavaScript, sign-in or anti-bot checks may not be readable. Daykeep will show errors rather than pretend the check worked.</p></div><div class="form-actions">${fromShare?'<button type="button" class="text-btn" data-action="save-shared-note">Save as text instead</button>':''}${w.id?`<button type="button" class="btn danger small delete-action" data-action="delete-watch" data-id="${attr(w.id)}">${icon('trash')}Delete watch</button>`:''}<button type="button" class="btn secondary" data-action="close-dialog">Cancel</button><button class="btn primary" type="submit">${w.id?'Save watch':'Start watching'}</button></div></form>`);}
function uploadDialog(){openDialog('A place for your paperwork','Add a document. We’ll look for dates and useful details locally.',`<form data-form="upload"><div class="form-error" role="alert" hidden></div><div class="field"><label for="upload-file">Choose a document</label><input type="file" id="upload-file" name="file" accept=".pdf,.png,.jpg,.jpeg,.txt,.eml" required><small>PDF, PNG, JPG, TXT or EML. Maximum 12 MB.</small></div><div class="info-box mt-20">${icon('shield')}<p>Your original stays ${localPlace()}. Extracted dates and amounts must be reviewed before reminders are enabled.</p></div><div class="form-actions"><button type="button" class="btn secondary" data-action="close-dialog">Cancel</button><button class="btn primary" type="submit">${icon('upload')}Upload document</button></div></form>`);}
async function uploadFile(file){if(!file)throw new Error('Choose a document first.');if(file.size>12*1024*1024)throw new Error('This file is larger than 12 MB. Try a smaller scan or PDF.');if(!/\.(pdf|png|jpe?g|txt|eml)$/i.test(file.name))throw new Error('Please choose a PDF, PNG, JPG, TXT or EML file.');const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));return api('/documents','POST',{filename:file.name,content_base64:btoa(binary)});}
function csvDialog(){openDialog('Find your regular payments','Import a bank statement to spot possible subscriptions.',`<form data-form="csv"><div class="form-error" role="alert" hidden></div><div class="field"><label for="csv-file">CSV statement (optional)</label><input type="file" id="csv-file" name="csv_file" accept=".csv,text/csv"><small>Or paste the CSV below. Expenses must be negative amounts.</small></div><div class="csv-example">date,description,amount,currency<br>2026-09-05,Streaming service,-9.99,GBP<br>2026-10-05,Streaming service,-9.99,GBP<br>2026-11-05,Streaming service,-10.99,GBP</div>${field('csv_text','CSV contents','',{full:true,textarea:true,rows:7,placeholder:'date,description,amount,currency',help:'Use ISO dates (YYYY-MM-DD) or UK dates (DD/MM/YYYY). Currency defaults to GBP.'})}<div class="info-box mt-18">${icon('info')}<p>At least three payments are needed to suggest a recurring bill. You review and add each suggestion yourself. Re-imported rows are detected.</p></div><div class="form-actions"><button type="button" class="btn secondary" data-action="close-dialog">Cancel</button><button type="submit" class="btn primary">Find regular payments</button></div></form>`);}
let importSuggestions=[];
function csvResults(result){importSuggestions=result.suggestions||[];openDialog('Your statement is in',`${result.imported||0} transactions imported. ${result.duplicates||0} duplicates skipped.`,`${importSuggestions.length?`<div class="info-box">${icon('info')}<p>These look like recurring payments. Confirm their purpose, amount and next date before saving.</p></div><div class="split-heading"><h3>Possible regular payments</h3><span class="quiet-tag">${importSuggestions.length} found</span></div>${importSuggestions.map((s,i)=>`<div class="suggestion-row"><div class="record-main"><strong>${esc(s.merchant)}</strong><small>${esc(money(s.amount_minor,s.currency))} · ${esc(s.recurrence)} · ${s.evidence_count} observations${s.price_change_minor?`<br>Latest price change: ${s.price_change_minor>0?'+':''}${esc(money(s.price_change_minor,s.currency))}`:''}</small></div><button class="btn secondary small" data-action="add-suggestion" data-index="${i}">Review</button></div>`).join('')}`:empty('chart','No clear recurring pattern yet.','Try importing a longer statement with at least three payments to each merchant. You can also add a subscription manually.','add-bill','Add a payment')}<div class="form-actions"><button class="btn secondary" data-action="close-dialog">Done</button></div>`);}
function confirmDialog(title,message,action,id){openDialog(title,'',`<p class="confirm-copy">${esc(message)}</p><div class="form-actions"><button class="btn secondary" data-action="close-dialog">Keep it</button><button class="btn danger" data-action="${action}" data-id="${attr(id)}">Delete permanently</button></div>`);}
async function submitForm(form,submitter=null){if(form.dataset.saving==='yes')return;form.dataset.saving='yes';const type=form.dataset.form;const error=$('.form-error',form);if(error){error.hidden=true;error.textContent='';}const button=submitter||form.querySelector('button[type=submit]');const original=button?.innerHTML;if(button){button.disabled=true;button.innerHTML=icon('clock')+'Saving…';}try{const f=new FormData(form);if(type==='quick'){
  const title=f.get('title').trim(), due=f.get('due_date');
  if(!title||!due)throw new Error('Enter a reminder and choose a date.');
  await api('/items','POST',{kind:'task',title,due_date:due,recurrence:f.get('recurrence')||'none',confirmed:true});
  if(state.agendaDate && state.agendaDate!==due)state.agendaDate='';
  dialog.close();await refresh();toast('Reminder saved for '+dateLabel(due,false)+'.');offerAlerts();
}else if(type==='auth'){let password=f.get('password');if(state.session?.setup_required&&password!==f.get('confirm_password'))throw new Error('Those passwords don’t match. Please try again.');state.session=await api(state.session?.setup_required?'/setup':'/login','POST',{password});await refresh();toast('Your space is ready.');}
else if(type==='item'){let amount=f.get('amount').trim();let minor=amount===''?null:Math.round(Number(amount)*100);if(amount!==''&&(!Number.isFinite(minor)||minor<0))throw new Error('Enter a valid, non-negative amount.');const body={kind:f.get('kind'),title:f.get('title').trim(),merchant:f.get('merchant').trim(),amount_minor:minor,currency:f.get('currency'),due_date:f.get('due_date')||null,recurrence:f.get('recurrence'),status:f.get('status'),notes:f.get('notes').trim(),document_id:f.get('document_id')||null,confirmed:f.get('confirmed')==='on'};if(body.recurrence!=='none'&&!body.due_date)throw new Error('Choose the next due date for a repeating reminder.');await api('/items'+(form.dataset.id?'/'+encodeURIComponent(form.dataset.id):''),form.dataset.id?'PATCH':'POST',body);if(state.agendaDate && body.due_date!==state.agendaDate)state.agendaDate='';dialog.close();await refresh();toast(!body.confirmed?'Saved for review.':body.due_date?'Saved for '+dateLabel(body.due_date,false)+'.':'Record saved without a deadline.');if(button?.dataset.nextIds)openNextDocument(button.dataset.nextIds);else if(body.confirmed&&body.due_date&&body.status==='active')offerAlerts();}
else if(type==='watch'){const body={title:f.get('title').trim(),url:f.get('url').trim(),include_terms:f.get('include_terms').trim(),exclude_terms:f.get('exclude_terms').trim(),price_below:f.get('price_below')===''?null:Number(f.get('price_below')),currency:f.get('currency'),interval_minutes:Number(f.get('interval_minutes')),enabled:f.get('enabled')==='on'};if(!/^https?:\/\//i.test(body.url))throw new Error('Use a public URL starting with https:// or http://.');await api('/watches'+(form.dataset.id?'/'+encodeURIComponent(form.dataset.id):''),form.dataset.id?'PATCH':'POST',body);dialog.close();state.view='watch';history.replaceState(null,'','#watch');await refresh();toast(nativeApp()?'Watch saved. Android will schedule background checks.':'Watch saved. Your server will check it on schedule.');if(body.enabled)offerAlerts();}
else if(type==='upload'){if(button)button.innerHTML=icon('clock')+'Reading document…';const doc=await uploadFile($('#upload-file',form).files[0]);await refresh();reviewDocument(doc.id);toast('Document saved. Review the details when you’re ready.');}
else if(type==='csv'){if(button)button.innerHTML=icon('clock')+'Finding patterns…';const file=$('#csv-file',form).files[0];let csv=f.get('csv_text').trim();if(file){if(file.size>5*1024*1024)throw new Error('Choose a CSV smaller than 5 MB.');csv=await file.text();}if(!csv)throw new Error('Choose a CSV file or paste the statement contents.');let result=await api('/import/transactions','POST',{csv_text:csv});await refresh();csvResults(result);}
else if(type.startsWith('settings-')){let body={};if(type==='settings-general'){const vals=f.get('reminder_days').split(',').map(s=>s.trim()).filter(Boolean);if(!vals.length||vals.some(s=>!/^\d+$/.test(s)||Number(s)>365))throw new Error('Use whole reminder days from 0 to 365, separated by commas.');body={timezone:f.get('timezone').trim(),reminder_days:[...new Set(vals.map(Number))]};}else if(type==='settings-ntfy'){body={ntfy_url:f.get('ntfy_url').trim()};if(f.get('ntfy_token').trim())body.ntfy_token=f.get('ntfy_token').trim();}else{body={imap_host:f.get('imap_host').trim(),imap_port:Number(f.get('imap_port')),imap_user:f.get('imap_user').trim(),imap_folder:f.get('imap_folder').trim()||'INBOX',imap_enabled:f.get('imap_enabled')==='on'};if(f.get('imap_password'))body.imap_password=f.get('imap_password');}await api('/settings','PATCH',body);await refresh();toast('Settings saved.');}
}catch(e){if(error&&error.isConnected){error.textContent=e.message;error.hidden=false;error.scrollIntoView({block:'nearest',behavior:'smooth'});}else toast(e.message,true);}finally{delete form.dataset.saving;if(button?.isConnected){button.disabled=false;button.innerHTML=original;}}}
async function perform(action,el){const id=el.dataset.id;try{switch(action){case'retry':await boot();break;case'add':addMenu();break;case'close-dialog':requestClose();break;
case'keep-draft':dialog.querySelector('.discard-prompt')?.remove();break;
case'discard-draft':dialog.close();break;case'add-item':quickReminder();break;
case'expand-reminder':{const form=el.closest('form');itemDialog({kind:'task',title:form.elements.title.value,due_date:form.elements.due_date.value,recurrence:form.elements.recurrence.value});
  if(form.elements.title.value.trim())draftSnapshot='';break;}
case'pick-date':{const form=el.closest('form');form.elements.due_date.value=el.dataset.date;selectQuickDate(form);break;}
case'day-filter':
  state.agendaDate=state.agendaDate===el.dataset.day?'':el.dataset.day;
  state.agendaLimit=8;renderApp();break;
case'more-agenda':state.agendaLimit+=12;renderApp();break;
case'toggle-day':{
  const form=el.form, field=form.elements.reminder_days;
  const raw=field.value.split(',').map(s=>s.trim()).filter(Boolean);
  if(raw.some(s=>!/^\d+$/.test(s)||Number(s)>365)){
    field.closest('details').open=true;field.focus();toast('Use whole days between 0 and 365.',true);break;
  }
  const values=new Set(raw.map(Number)), n=Number(el.dataset.offset);
  if(values.has(n))values.delete(n);else values.add(n);
  if(!values.size){toast('Keep at least one reminder day.',true);break;}
  if(values.size>15){toast('Choose up to 15 reminder days.',true);break;}
  field.value=[...values].sort((a,b)=>b-a).join(', ');syncDayButtons(form);break;
}
case'local-zone':el.form.elements.timezone.value=el.dataset.zone;break;
case'open-search':openSearch();break;
case'more-results':findLimit+=30;$('#find-results').innerHTML=searchResults();break;
case'summary-item':itemSummary(id);break;
case'snooze':{
  el.disabled=true;
  const item=await api('/items/'+encodeURIComponent(id)+'/snooze','POST',{preset:el.dataset.preset,expected_due_date:el.dataset.due});
  await refresh();itemSummary(id);toast('Reminder snoozed until '+timeLabel(item.snoozed_until)+'.');break;
}
case'search-watch':{const watch=state.data.watches.find(w=>w.id===id);if(watch)watchDialog(watch);break;}
case'scan-receipt':nativeAction('scanReceipt');break;
case'open-original':if(nativeApp())window.DaykeepNative.viewOriginal(id);break;
case'save-shared-note':if(nativeApp()&&lastSharedText){window.DaykeepNative.saveSharedText(lastSharedText);lastSharedText='';dialog.close();}break;case'add-bill':itemDialog({kind:'bill',recurrence:'monthly',due_date:state.view==='today'?state.agendaDate:''});break;case'add-return':itemDialog({kind:'return',due_date:state.view==='today'?state.agendaDate:''});break;case'add-warranty':itemDialog({kind:'warranty',due_date:state.view==='today'?state.agendaDate:''});break;case'edit-item':{let i=state.data.items.find(x=>x.id===id);if(i)itemDialog(i);break;}case'create-from-document':{let d=state.data.documents.find(x=>x.id===id);if(d){const sug=d.suggestions||{};const kind=el.dataset.kind;itemDialog({kind:kind||(['bill','subscription','return','warranty','task'].includes(sug.kind)?sug.kind:'task'),title:sug.title||d.filename,merchant:sug.merchant||'',amount_minor:sug.amount_minor??null,currency:sug.currency||'GBP',due_date:kind&&kind!==sug.kind?null:sug.due_date||null,confirmed:false},d,el.dataset.nextIds);}break;}case'review-document':reviewDocument(id);break;case'extract-document':{if(!nativeApp())break;el.disabled=true;el.innerHTML=icon('clock')+'Reading document…';await api('/documents/'+encodeURIComponent(id)+'/extract','POST',{});await refresh();reviewDocument(id);toast('Text extraction finished. Review the details against the original.');break;}case'upload':if(nativeApp()&&typeof window.DaykeepNative.chooseDocument==='function')nativeAction('chooseDocument');else uploadDialog();break;case'import-csv':csvDialog();break;case'add-suggestion':{let s=importSuggestions[Number(el.dataset.index)];if(s)itemDialog({...s,title:s.merchant,kind:'subscription',confirmed:false,notes:`Suggested from ${s.evidence_count} imported transactions.${s.price_change_minor?` Latest change: ${money(s.price_change_minor,s.currency)}.`:''}`});break;}case'add-watch':watchDialog();break;case'edit-watch':{let w=state.data.watches.find(x=>x.id===id);if(w)watchDialog(w);break;}case'toggle-watch':{let w=state.data.watches.find(x=>x.id===id);if(w){await api('/watches/'+encodeURIComponent(id),'PATCH',{enabled:!w.enabled});await refresh();toast(w.enabled?'Watch paused.':'Watch resumed.');}break;}case'check-watch':{el.disabled=true;el.innerHTML=icon('clock')+'Checking…';const w=await api('/watches/'+encodeURIComponent(id)+'/check','POST',{});await refresh();toast(w.error?'The page could not be checked. See the watch for details.':'Check complete. '+(w.last_status||''),!!w.error);break;}case'complete':case'confirm-payment':{
  const item=state.data.items.find(value=>value.id===id);
  if(!item) break;
  const payment=['bill','subscription'].includes(item.kind);
  if(payment && action==='complete'){
    const amount=money(item.amount_minor,item.currency);
    openDialog('Record this payment?', item.title,
      `<p>${esc([amount, dateLabel(item.due_date,false)].filter(Boolean).join(' · '))}</p>
      <p>${item.recurrence==='none'?'This bill will move to completed payments.':'This records one instalment and advances the next due date.'}</p>
      <div class="form-actions"><button class="btn secondary" data-action="close-dialog">Cancel</button>
      <button class="btn primary" data-action="confirm-payment" data-id="${attr(id)}" data-due="${attr(item.due_date||'')}">Record payment</button></div>`);
    break;
  }
  el.disabled=true;
  const expected=action==='confirm-payment'?el.dataset.due:item.due_date;
  const updated=await api('/items/'+encodeURIComponent(id)+'/complete','POST',{expected_due_date:expected||null});
  if(dialog.open)dialog.close();
  await refresh();
  const message=payment?'Payment recorded.':'Marked complete.';
  toast(updated.status==='active'&&updated.due_date?message+' Next due '+dateLabel(updated.due_date,false)+'.':message,false,updated);
  break;
}case'undo':{
  el.disabled=true;
  const item=await api('/items/'+encodeURIComponent(id)+'/undo','POST',{completion_id:el.dataset.event});
  if(dialog.open)dialog.close();
  await refresh();
  toast(item.title+' restored'+(item.due_date?' for '+dateLabel(item.due_date,false):'')+'.');
  break;
}case'start-review':{
  const ids=el.dataset.ids.split(',');reviewDocument(ids[0],ids);break;
}case'file-next':case'file-document':{
  const doc = state.data.documents.find(d => d.id === id);
  if (!doc) break;
  el.disabled = true;
  await api('/documents/'+encodeURIComponent(id)+'/review','POST',{reviewed:!doc.reviewed});
  dialog.close(); await refresh();
  if(action==='file-next')openNextDocument(el.dataset.ids);
  toast(doc.reviewed?'Moved back to review.':'Document filed.'); break;
}
case'payment-schedule':paymentScheduleDialog();break;
case'review-queue':case'all-items':
  dialog.close(); state.view='inbox'; state.filter=action==='review-queue'?'review':'records';
  state.search=''; history.replaceState(null,'','#inbox'); renderApp(); window.scrollTo({top:0}); break;case'delete-item':confirmDialog('Delete this reminder?','This permanently removes the reminder. Any linked document will stay in your inbox.','confirm-delete-item',id);break;case'delete-watch':confirmDialog('Delete this watch?','This permanently removes the watch and stops future checks.','confirm-delete-watch',id);break;case'delete-document':confirmDialog('Delete this document?','This permanently removes the original file and its extracted text. Make a backup first if you might need it.','confirm-delete-document',id);break;case'confirm-delete-item':case'confirm-delete-watch':case'confirm-delete-document':{const collection=action.endsWith('item')?'items':action.endsWith('watch')?'watches':'documents';await api('/'+collection+'/'+encodeURIComponent(id),'DELETE');dialog.close();await refresh();toast('Deleted.');break;}case'read-notification':await api('/notifications/'+encodeURIComponent(id)+'/read','POST',{});await refresh();break;case'read-all':await api('/notifications/read-all','POST',{});await refresh();toast('You’re all caught up.');break;case'sync-email':{el.disabled=true;el.innerHTML=icon('clock')+'Importing…';const r=await api('/integrations/email/sync','POST',{});await refresh();let errors=Array.isArray(r.errors)?r.errors.length:r.errors||0;toast(`${r.imported||0} email documents imported, ${r.skipped||0} skipped.${errors?` ${errors} could not be imported.`:''}`,!!errors);break;}case'dismiss-alert-offer':dialog.close();window.DaykeepNative?.dismissAlertOffer?.();break;case'enable-here':dialog.close();nativeAction('requestNotifications');break;case'native-notifications':nativeAction('requestNotifications');break;case'native-notification-settings':nativeAction('openNotificationSettings');break;case'native-battery':nativeAction('openBatterySettings');break;case'native-help':nativeHelp();break;case'native-privacy':nativePrivacy();break;case'native-restore':nativeAction('restoreBackup');break;case'logout':if(nativeApp())break;await api('/logout','POST',{});state.data={items:[],documents:[],watches:[],notifications:[],settings:{},capabilities:{}};state.view='today';await boot();break;case'toggle-password':{let input=$('#password');if(input){input.type=input.type==='password'?'text':'password';el.setAttribute('aria-label',input.type==='password'?'Show password':'Hide password');}break;}}
}catch(e){toast(e.message,true);if(el?.isConnected&&el.disabled){el.disabled=false;if(action==='check-watch')el.innerHTML=icon('refresh')+'Check now';if(action==='sync-email')el.innerHTML=icon('refresh')+'Import now';if(action==='extract-document')el.innerHTML=icon('file')+'Extract text';}}}
function bindDynamic(){
  const find=$('#find-everything');
  if(find)find.addEventListener('input',()=>{findText=find.value;findLimit=30;$('#find-results').innerHTML=searchResults();});
  const search=$('#search');if(search)search.addEventListener('input',()=>{state.search=search.value;const current=$('#inbox-results');if(current){const temp=document.createElement('template');temp.innerHTML=renderInbox();const results=temp.content.querySelector('#inbox-results');current.replaceChildren(...results.childNodes);bindDropZone();}});bindDropZone();}
function bindDropZone(){const drop=$('#drop-zone');if(drop){['dragenter','dragover'].forEach(n=>drop.addEventListener(n,e=>{e.preventDefault();drop.classList.add('drop-active');}));['dragleave','drop'].forEach(n=>drop.addEventListener(n,e=>{e.preventDefault();drop.classList.remove('drop-active');}));drop.addEventListener('drop',async e=>{const file=e.dataTransfer.files[0];if(!file)return;openDialog('Reading your document','Keeping the original and looking for useful details.',`<div class="empty-state"><span class="spinner inline-spinner"></span><p>${esc(file.name)}</p></div>`);try{const doc=await uploadFile(file);await refresh();reviewDocument(doc.id);toast('Document saved.');}catch(err){dialog.close();toast(err.message,true);}});}}
document.addEventListener('input',e=>{if(e.target.name==='reminder_days'&&nativeApp())syncDayButtons(e.target.form);});
document.addEventListener('change',e=>{
  if(e.target.name==='due_date'&&e.target.form?.dataset.form==='quick')selectQuickDate(e.target.form);
  if(e.target.name==='kind'&&e.target.form?.dataset.form==='item'){
    const label=dialog.querySelector('label[for=field-due_date]');
    if(label)label.textContent=({return:'Return by',warranty:'Warranty ends'})[e.target.value]||'Due date';
  }
});
document.addEventListener('keydown',e=>{if((e.metaKey||e.ctrlKey)&&e.key?.toLowerCase()==='k'&&state.session?.authenticated&&!dialog.open){e.preventDefault();openSearch();}});
document.addEventListener('submit',e=>{const form=e.target.closest('form[data-form]');if(!form)return;e.preventDefault();submitForm(form,e.submitter);});
document.addEventListener('click',e=>{const el=e.target.closest('[data-action],[data-view],[data-filter],[data-money-filter],[data-watch-filter]');if(!el)return;if(el.dataset.view){e.preventDefault();if(el.dataset.view==='today'){state.agendaDate='';state.agendaLimit=8;}state.view=el.dataset.view;state.search='';renderApp();window.scrollTo({top:0,behavior:'instant'});history.replaceState(null,'','#'+state.view);return;}if(el.dataset.filter){state.filter=el.dataset.filter;state.search='';renderApp();return;}if(el.dataset.moneyFilter){state.moneyFilter=el.dataset.moneyFilter;renderApp();return;}if(el.dataset.watchFilter){state.watchFilter=el.dataset.watchFilter;renderApp();return;}if(el.dataset.action){e.preventDefault();perform(el.dataset.action,el);}});
dialog.addEventListener('click',e=>{if(e.target===dialog){let r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)requestClose();}});
window.addEventListener('online',()=>{if(state.session?.authenticated)refresh().catch(()=>{});else boot();});window.addEventListener('offline',()=>{if(!nativeApp())connection(false);});
const [initial,initialNote]=location.hash.slice(1).split('/');if(initial==='notifications' && /^[a-f0-9]{32}$/.test(initialNote||''))pendingAlert=initialNote;if(['today','inbox','money','watch','settings','notifications','search'].includes(initial))state.view=initial;
setInterval(()=>{if(state.session?.authenticated&&!dialog.open&&state.view!=='settings'&&!document.hidden&&!['search','find-everything'].includes(document.activeElement?.id))refresh().catch(()=>{});},60000);
if(!nativeApp()&&'serviceWorker'in navigator&&window.isSecureContext)navigator.serviceWorker.register('/sw.js').catch(()=>{});
window.addEventListener('daykeep-native',async event=>{const detail=event.detail||{};
const importing=$('#import-status');
if(detail.type==='import-started'){
  if(importing){importing.textContent=detail.total>1?`Reading file ${detail.index} of ${detail.total}…`:'Reading your document…';importing.hidden=false;}
  return;
}
if(importing&&['batch-imported','imported','error'].includes(detail.type))importing.hidden=true;
if(detail.type==='shared-link'||detail.type==='shortcut'){if(readyForEntry)handleEntry(detail);else waitingEntries.push(detail);return;}if(detail.type==='navigate'&&['today','inbox','money','watch','settings','notifications'].includes(detail.view)){pendingAlert=detail.notification_id||null;state.view=detail.view;history.replaceState(null,'','#'+state.view);if(state.session?.authenticated){dialog.close();try{await refresh();await openPendingAlert();}catch(error){toast(error.message,true);}}return;}if(detail.type==='error'){toast(detail.message||'That action could not be completed.',true);return;}try{if(detail.type==='batch-imported'){
  dialog.close();state.view='inbox';state.filter='documents';state.search='';history.replaceState(null,'','#inbox');await refresh();batchSummary(detail.files||[]);
}else if(detail.type==='imported'||detail.type==='restored'){dialog.close();state.view='inbox';state.filter='documents';state.search='';history.replaceState(null,'','#inbox');await refresh();if(detail.document_id)reviewDocument(detail.document_id);toast(detail.type==='restored'?'Backup restored.':detail.existing?'This document is already in your inbox.':'Document added to your inbox.');}else if(detail.type==='notification-settings-changed'||detail.type==='resumed'){if(!dialog.open && !document.activeElement?.closest?.('form'))await refresh();}}catch(error){toast(error.message,true);}});
boot();
})();
