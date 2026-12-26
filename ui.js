'use strict'
const $=id=>document.getElementById(id)
$('app-root').append($('app-template').content.cloneNode(true))
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const labels={product:'商品属性',promo:'优惠',delivery:'物流',refund:'售后',other:'其他'}
const guide={product:'询问尺码、颜色、材质和规格。若已经提出退换，优先判断售后。',promo:'关注领券、折扣或活动资格。区分优惠条件与实际配送进度。',delivery:'关注发货、到货、查件或运费。用户要求退款时按售后判断。',refund:'要求退款、退货或换货，包含查询退款进度。排除被用户否认的请求。',other:'明确的非购物诉求，例如直播卡顿。含义不清楚时请升级争议。'}
const reasons={mismatch:'标签冲突',conflict:'同文异标',ambiguous:'多意图',negation:'否定表达',unknown:'无命中',audit:'一致抽检',pass:'自动通过'}
const langs={zh:'中文',en:'英语',es:'西语'}
let offline=true
const seed=()=>JSON.parse($('seed').textContent)
const storage={read(k){try{return localStorage.getItem('ll2-'+k)}catch{return null}},write(k,v){try{localStorage.setItem('ll2-'+k,v);return true}catch{return false}}}
let state,tab='pending',page=0,selected,planned=null,pick='',busy=false,timer,view='work'
let user=storage.read('reviewer')||'本地复核员'
const take=6
const drafts=new Map()
const draftKey=r=>JSON.stringify([state.batch,r.id,r.revision])
const isPending=r=>!r.final&&!r.escalated
const human=r=>!!r.final&&!!r.reviewed_at
const changed=r=>human(r)&&r.label!==r.final
const pct=(v,n)=>n?(100*v/n).toFixed(1)+'%':'—'
const tag=(str,cls='')=>'<span class="tag '+cls+'">'+esc(str)+'</span>'
const options=obj=>Object.entries(obj).map(([v,t])=>'<option value="'+esc(v)+'">'+esc(t)+'</option>').join('')
const pill=r=>r.escalated?tag('争议','violet'):r.reopened?tag('重新核查','hot'):state.conflicts.includes(r.id)?tag('终标冲突','hot'):human(r)?tag(changed(r)?'人工改标':'人工确认'):tag(reasons[r.reason],r.final?'':r.reason==='audit'?'grey':'hot')
function toast(text,fail=false){
 clearTimeout(timer);$('toast').textContent=text;$('toast').className=fail?'fail':'';$('toast').hidden=false
 timer=setTimeout(()=>$('toast').hidden=true,fail?6500:2600)
}
function modal(title,content){
 $('title').textContent=title;$('body').innerHTML=content;$('error').textContent=''
 if(!$('modal').open)$('modal').showModal()
}
function error(e){
 if($('modal').open)$('error').textContent=e.message
 else toast(e.message,true)
}
async function request(path,payload={}){
 if(offline)return window.portableStore.request(path,payload,state)
 let res
 try{res=await timedFetch('/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)},path==='suggest'?70000:25000)}
 catch{throw Error('未收到服务响应。请确认 start.cmd 窗口仍在运行，刷新核对进度后再提交。')}
 if(path==='export'&&res.ok)return res.blob()
 const data=await res.json()
 if(!res.ok)throw Error(data.error||'请求失败，请重新加载工作台')
 return data
}
async function timedFetch(url,options,ms){
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),ms)
 try{return await fetch(url,{...options,signal:controller.signal,cache:'no-store',redirect:'error'})}
 finally{clearTimeout(timeout)}
}
function download(blob,name){
 const a=document.createElement('a')
 a.href=URL.createObjectURL(blob);a.download=name;document.body.append(a);a.click();a.remove()
 setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
function setPage(key){
 view=key
 document.querySelectorAll('.view').forEach(v=>v.hidden=v.id!==key)
 document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('current',b.dataset.page===key))
 if(key==='insight')insights()
}
function clear(t='pending'){
 tab=t;page=0;selected=null;planned=null
 $('search').value=$('lang').value=$('reason').value=''
}
function scoped(t){
 if(t==='inconsistent'){
  const ids=new Set(state.conflicts)
  return state.rows.filter(r=>ids.has(r.id))
 }
 const match= {pending:isPending,escalated:r=>r.escalated,done:r=>r.final,all:()=>true}
 return state.rows.filter(match[t])
}
function queue(){
 const q=$('search').value.trim().toLowerCase(),l=$('lang').value,f=$('reason').value
 return scoped(tab).filter(r=>(!planned||planned.has(r.id))&&(!f||f===r.reason)&&(!l||r.lang===l)&&(!q||(r.id+' '+r.text).toLowerCase().includes(q)))
}
function goTo(id){
 clear('all');selected=id;page=Math.max(0,Math.floor(state.rows.findIndex(r=>r.id===id)/take))
 setPage('work');draw()
 $('detail').scrollIntoView({block:'nearest'})
}
function openQueue(key){
 clear(key)
 setPage('work');draw()
 $('work').scrollIntoView({block:'start'})
}
function blockers(){
 const p=scoped('pending').length,e=scoped('escalated').length,c=state.conflicts.length
 const controls=[
  p?'<button data-queue="pending">去复核 '+p+' 条 ↗</button>':'',
  e?'<button data-queue="escalated">处理争议 '+e+' 条 ↗</button>':'',
  c?'<button data-queue="inconsistent">核对终标冲突 '+c+' 条 ↗</button>':''
 ].join('')
 return controls?'<div class="holdActions flex">'+controls+'</div>':''
}
function metrics(){
 const n=state.rows.length,done=scoped('done').length,h=state.rows.filter(human).length,auto=done-h
 const m=[['批次总量',n,new Set(state.rows.map(r=>r.lang)).size+' 种语言'],['待复核',scoped('pending').length,'争议 '+scoped('escalated').length+' 条'],['人工已审',h,'已改标 '+state.rows.filter(changed).length+' 条'],['完成进度',pct(done,n),'自动通过 '+auto+' 条']]
 $('metrics').innerHTML=m.map(([k,x,t],i)=>'<div class="metric"><p>'+k+'</p><div class="flex"><strong>'+x+'</strong><small>'+t+'</small></div>'+(i===3?bar(done,n):'')+'</div>').join('')
}
function bar(v,n){return '<span class="bar"><span style="width:'+(n?v*100/n:0)+'%"></span></span>'}
function paint(){
 $('identity').textContent=user
 $('status').textContent=offline?'● 独立版':'● 本机服务'
 $('batches').replaceChildren(...state.batches.map(b=>new Option((b.name||'旧版批次')+(b.id===state.demo?'':' · '+b.id.slice(0,6)),b.id,false,state.batch===b.id)))
 const meta=state.batches.find(b=>b.id===state.batch)
 $('meta').textContent=(state.batch===state.demo?'合成数据  ·  ':'')+state.rows[0].version+'  ·  一致样本抽检 '+(meta.sample??10)+'%'
 metrics();draw()
 if(view==='insight')insights()
}
function draw(){
 const rows=queue(),pages=Math.max(1,Math.ceil(rows.length/take))
 page=Math.max(0,Math.min(page,pages-1))
 const section=rows.slice(page*take,page*take+take)
 const row=section.find(x=>x.id===selected)||section[0];selected=row?.id
 $('count').textContent='· '+rows.length+' 条'
 const tabs={pending:'待复核',escalated:'争议',done:'已完成',all:'全部'}
 if(state.conflicts.length||tab==='inconsistent')tabs.inconsistent='终标冲突'
 $('tabs').innerHTML=Object.entries(tabs).map(([k,t])=>'<button data-tab="'+k+'" class="'+(tab===k?'current':'')+'">'+t+' '+scoped(k).length+'</button>').join('')
 $('chosen').hidden=!planned
 if(planned)$('chosen').innerHTML='优先队列 · 剩余 '+rows.length+' 条 <button id="clearPlan">退出排程</button>'
 $('list').replaceChildren()
 for(const x of section){
  const b=document.createElement('button')
  b.className='task'+(x===row?' selected':'')
  b.innerHTML='<span class="flex"><small class="sp">'+esc(x.id)+'　'+langs[x.lang]+'　/　'+labels[x.label]+'</small>'+pill(x)+'</span><span class="line">'+esc(x.text)+'</span>'
  b.onclick=()=>{selected=x.id;$('list').querySelectorAll('button').forEach(el=>el.classList.toggle('selected',el===b));detail(x);if(innerWidth<=840)$('detail').scrollIntoView({block:'start'})}
  $('list').append(b)
 }
 $('pages').textContent='第 '+(page+1)+' / '+pages+' 页'
 $('prev').disabled=page===0;$('next').disabled=page>=pages-1
 if(!row){
  const filtered=!!(planned||$('lang').value||$('reason').value||$('search').value.trim())
  const holds=blockers()
  const title=filtered?'当前筛选下没有样本':holds?'当前队列已处理完':'该批次已满足交付条件'
  $('list').innerHTML='<div class="empty">当前条件下没有样本</div>'
  $('detail').innerHTML='<div class="empty"><h2>'+title+'</h2><p>'+(holds?'本批仍有以下事项需要处理。':'全批均已完成，可核对交付文件。')+'</p>'+holds+
   '<button id="showAll">查看全部</button> <button data-page="insight">质量分析</button> '+(holds?'':'<button id="finish" class="primary">导出与交接</button>')+'</div>'
  if($('finish'))$('finish').onclick=exportsPanel
  $('showAll').onclick=()=>{clear('all');draw()};return
 }
 detail(row)
}
function quote(r){
 const words=[r.negation,...Object.values(r.evidence)].filter(Boolean)
 const ranges=words.map(w=>[r.text.indexOf(w),w]).filter(([pos])=>pos>=0).sort((a,b)=>a[0]-b[0])
 let i=0,out=''
 for(const [p,w] of ranges){if(p<i)continue;out+=esc(r.text.slice(i,p))+'<mark>'+esc(w)+'</mark>';i=p+w.length}
 return out+esc(r.text.slice(i))
}
function history(r){
 const entries=r.history.concat(r.action?[r]:[])
 return !entries.length?'':'<details '+(r.escalated||r.final?'open':'')+'><summary>处理记录 · '+entries.length+' 次</summary>'+entries.slice().reverse().map(h=>'<div class="info"><strong>'+esc(labels[h.final||h.label]&&h.action==='review'?labels[h.final||h.label]:h.action==='escalate'?'争议升级':'重新核查')+'</strong>　'+esc(h.category)+' · '+esc(h.reviewer)+'<p>'+esc(h.note)+'</p><small>'+esc(h.stamp||h.reviewed_at)+' UTC</small></div>').join('')+'</details>'
}
function detail(r){
 const d=$('detail'),auto=r.final&&!human(r)
 const peers=(r.related_ids||[]).map(id=>state.rows.find(x=>x.id===id)).filter(Boolean)
 const linked=peers.map((x,i)=>'<button data-peer="'+i+'">'+esc(x.id)+' · '+labels[x.final||x.label]+(x.final?'（终标）':'（原标）')+'</button>').join('')
 const reason=r.reopened?'已重新进入复核，核对历史记录后提交。':r.escalated?'争议待裁决，请在补齐依据后决定。':r.explanation||'核对原始评论与标签含义。'
 d.innerHTML='<div class="flex"><h2 class="sp">复核详情　<small>'+esc(r.id)+' · '+langs[r.lang]+'</small></h2>'+pill(r)+'<button class="plain" data-page="sop">标签指南 ↗</button></div>'+
 '<blockquote>'+quote(r)+'</blockquote><div class="evidence"><span>原标签<b>'+labels[r.label]+'</b></span><span>规则建议<b>'+(labels[r.suggestion]||'人工判断')+'</b></span>'+(r.final?'<span>当前终标<b>'+labels[r.final]+'</b></span>':'')+'</div>'+
 '<div class="info">'+esc(reason)+(linked?'<div>关联评论 '+linked+'</div>':'')+'</div>'+
 (state.conflicts.includes(r.id)?'<p class="notice">同文终标不一致，需重新核查后交付。</p>':'')+
 history(r)+
 (!auto?'<h3>'+(r.final?'更正终标':r.escalated?'争议裁决':'确认最终标签')+'</h3><div class="labels">'+Object.entries(labels).map(([v,t])=>'<button data-label="'+v+'" aria-pressed="false">'+t+'</button>').join('')+'</div><p id="help" class="hint">按用户当前的主要请求判断。证据不足时保留争议。</p>':'')+
 '<div class="flex actions">'+(!auto?'<label for="category">归因</label><select id="category"><option value="">选择原因</option>'+['确认原标','标签误选','语义歧义','规则缺口','上下文不足','其他'].map(x=>'<option>'+x+'</option>').join('')+'</select>':'')+'<span class="sp"></span>'+(state.model&&!r.final?'<button class="accent" id="ask">本地模型第二意见</button>':'')+'</div><div id="answer"></div>'+
 '<textarea maxlength="300" rows="2" id="note" aria-label="判断依据" placeholder="'+(auto?'重开原因，例如：抽查发现原文中有否定语义':'填写依据或争议点，引用评论里的具体诉求')+'"></textarea>'+
 '<div role="alert" id="formError" hidden></div>'+
 '<div class="flex"><small class="sp">复核人 · '+esc(user)+'</small>'+(r.final?'<button id="reopen">重开复核</button>':!r.escalated?'<button id="escalate">升级争议</button>':'')+(!auto?'<button class="primary" id="save">'+(r.final?'保存更正':r.escalated?'提交裁决':'提交并继续 →')+'</button>':'')+'</div>'
 d.querySelectorAll('[data-peer]').forEach(b=>b.onclick=()=>goTo(peers[b.dataset.peer].id))
 pick=''
 const key=draftKey(r)
 function remember(){
  $('formError').hidden=true
  drafts.set(key,{note:$('note').value,pick,category:$('category')?.value})
 }
 $('note').oninput=remember
 $('note').onkeydown=e=>{
  if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing&&$('save')){
   e.preventDefault();$('save').click()
  }
 }
 if($('category'))$('category').onchange=remember
 d.querySelectorAll('[data-label]').forEach(b=>b.onclick=()=>{
  pick=b.dataset.label
  d.querySelectorAll('[data-label]').forEach(el=>{el.classList.toggle('selected',b===el);el.setAttribute('aria-pressed',String(b===el))})
  $('help').textContent=guide[pick]
  if(pick===r.label)$('category').value='确认原标'
  else if(['','确认原标'].includes($('category').value))$('category').value='标签误选'
  remember()
 })
 const previous=drafts.get(key)
 if(previous){
  $('note').value=previous.note
  if(previous.pick)d.querySelector('[data-label="'+previous.pick+'"]')?.click()
  if($('category'))$('category').value=previous.category||''
  drafts.set(key,previous)
 }
 for(const [id,action] of Object.entries({save:'review',reopen:'reopen',escalate:'escalate'})){
  if($(id))$(id).onclick=()=>commit(r,action)
 }
 if($('ask'))$('ask').onclick=async()=>{
  const a=$('answer');a.textContent='正在查询本地模型…';$('ask').disabled=true
  try{
   const v=await request('suggest',{batch:state.batch,id:r.id})
   a.textContent=v.model+' · '+(labels[v.label]||'无法判断')+' · 引文「'+v.evidence+'」 · 指南调用 '+v.trace.length+' 次。仅供参考。'
  }catch(e){a.textContent=e.message}finally{if(a.isConnected)$('ask').disabled=false}
 }
}
function offlineUpdate(r,p){
 window.portableUpdate(r,{...p,reviewer:user})
}
function invalidReview(text,target){
 $('formError').hidden=false;$('formError').textContent=text
 target?.focus()
}
async function commit(row,action){
 if(busy)return
 const note=$('note').value.trim(),category=$('category')?.value
 if(action==='review'&&!pick)return invalidReview('请先选择最终标签。',document.querySelector('[data-label]'))
 if(action==='review'&&!category)return invalidReview('请选择归因。',$('category'))
 if(action==='review'&&category==='确认原标'&&pick!==row.label)return invalidReview('改标时请选择与变更相符的原因。',$('category'))
 if(!note)return invalidReview('请填写处理依据或争议点。',$('note'))
 const p={batch:state.batch,id:row.id,revision:row.revision,reviewer:user,label:pick,category,note,action}
 const key=draftKey(row)
 busy=true
 try{
  if(offline){offlineUpdate(row,p);syncLocal()}
  else state=await request('review',p)
  drafts.delete(key)
  planned?.delete(row.id)
  paint()
  $('list').querySelector('.selected')?.scrollIntoView({block:'nearest'})
  toast(({review:'决定已记录',escalate:'已登记，前往争议队列裁决',reopen:'已移回待复核队列'})[action])
 }catch(e){error(e)}finally{busy=false}
}
function insights(){
 const rows=state.rows,n=rows.length,h=rows.filter(human),changes=rows.filter(changed)
 const pairs=new Map()
 for(const x of changes){
  const key=labels[x.label]+' → '+labels[x.final]+' · '+(x.category||'旧版')
  pairs.set(key,(pairs.get(key)||0)+1)
 }
 const breakdown=Object.entries(reasons).map(([k,t])=>[k,t,rows.filter(x=>x.reason===k).length]).filter(x=>x[2]).sort((a,b)=>b[2]-a[2])
 const ready=n===scoped('done').length&&!state.conflicts.length
 $('insight').innerHTML='<article class="panel"><div class="flex"><h2 class="sp">'+(ready?'已满足终版导出条件':'交付检查')+'</h2><button data-page="work">回到队列</button></div><p>待复核 '+scoped('pending').length+' 条　·　争议 '+scoped('escalated').length+' 条　·　同文终标冲突 '+state.conflicts.length+' 条</p><div id="conflicts"></div></article>'+
 '<div class="two"><article class="panel"><h2>规则分流</h2><p>点击原因查看对应样本，包含已完成项。</p>'+breakdown.map(([k,t,c])=>'<div class="statline"><button data-filter="'+k+'">'+t+' ↗</button>'+bar(c,n)+'<b>'+c+' 条</b></div>').join('')+'</article>'+
 '<article class="panel"><h2>人工纠错分析</h2><p>人工改标率 '+pct(changes.length,h.length)+' · 已人工复核 '+h.length+' 条</p>'+
 ([...pairs].sort((a,b)=>b[1]-a[1]).map(([k,c])=>'<div class="info flex"><span class="sp">'+esc(k)+'</span><b>'+c+' 条</b></div>').join('')||'<div class="info">暂无人工改标。完成复核后，这里会显示原标到终标的变化及常见原因。</div>')+
 '<p>仅反映人工队列，不能据此推断全量准确率。</p></article></div>'+
 '<article class="panel"><h2>语言切片</h2><div class="scroll"><table><thead><tr><th>语言</th><th>总量</th><th>待复核</th><th>争议</th><th>自动通过</th><th>人工复核</th><th>改标率</th></tr></thead><tbody>'+
 Object.entries(langs).map(([k,t])=>{
  const s=rows.filter(x=>x.lang===k),reviewed=s.filter(human).length
  return '<tr>'+[t,s.length,s.filter(isPending).length,s.filter(x=>x.escalated).length,s.filter(x=>x.final&&!human(x)).length,reviewed,pct(s.filter(changed).length,reviewed)].map(y=>'<td>'+y+'</td>').join('')+'</tr>'
 }).join('')+'</tbody></table></div></article>'
 $('insight').insertAdjacentHTML('beforeend','<article class="panel audit"><h2>一致抽检与扩检</h2><p>只统计最初规则与原标一致、被抽中且已人工裁决的记录。发现错标时，可按语言扩大复核。样本量小或尚未审完时，请勿外推。</p><div id="auditGroups"></div></article>')
 $('conflicts').insertAdjacentHTML('beforebegin',blockers())
 if(state.conflicts.length>20)$('conflicts').textContent='以下列出前 20 条冲突，点击上方“核对终标冲突”查看全部。'
 for(const [k,t] of Object.entries(langs)){
  const slice=rows.filter(x=>x.lang===k)
  if(!slice.length)continue
  const audit=slice.filter(x=>x.reason==='audit')
  const checked=audit.filter(human),errors=checked.filter(changed).length
  const eligible=slice.filter(x=>x.reason==='pass'&&x.final&&!x.revision)
  const line=document.createElement('div')
  line.className='info flex'
  line.innerHTML='<div class="sp"><b>'+t+'</b>　抽检已审 '+checked.length+' / '+audit.length+'　'+
   (checked.length?tag('改标 '+errors+' 条',errors?'hot':'grey'):tag('暂无结论','grey'))+
   '<p>可扩检 '+eligible.length+' 条自动通过记录</p></div>'
  const b=document.createElement('button')
  b.textContent='扩大复核';b.disabled=!eligible.length
  b.onclick=()=>expand(k,eligible)
  line.append(b);$('auditGroups').append(line)
 }
 for(const id of state.conflicts.slice(0,20)){
  const b=document.createElement('button');b.textContent=id+' ↗';b.onclick=()=>goTo(id);$('conflicts').append(b)
 }
 $('insight').querySelectorAll('[data-filter]').forEach(b=>b.onclick=()=>{clear('all');$('reason').value=b.dataset.filter;setPage('work');draw()})
}
function expand(lang,rows){
 const batch=state.batch
 modal('确认扩大复核','<div class="notice">本批 '+rows.length+' 条'+langs[lang]+'自动通过记录将全部回到待复核队列。每条都需重新裁决才能交付。已人工复核的记录不受影响。</div><label>扩检依据<textarea id="basis" rows="3" maxlength="300" placeholder="说明触发本次扩检的异常或风险"></textarea></label><button class="primary" id="recall">确认退回 '+rows.length+' 条</button>')
 $('recall').onclick=async e=>{
  const note=$('basis').value.trim()
  if(!note)return error(Error('请填写扩检依据'))
  e.target.disabled=true
  try{
   if(offline){
    for(const r of rows)offlineUpdate(r,{action:'reopen',note,category:'扩大复核'})
    syncLocal()
   }else state=await request('expand',{batch,lang,ids:rows.map(x=>x.id),reviewer:user,note})
   $('modal').close();clear();$('lang').value=lang;$('reason').value='pass';setPage('work');paint()
   toast('已退回 '+rows.length+' 条。当前显示该语言的重开记录。')
  }catch(err){error(err)}finally{e.target.disabled=false}
 }
}
function localPlan(minutes){
 const weights={mismatch:9,conflict:8,negation:7,ambiguous:6,unknown:3,audit:1}
 const jobs=scoped('pending').map(r=>({id:r.id,score:r.reopened?10:weights[r.reason],minutes:['ambiguous','unknown'].includes(r.reason)?2:1}))
 const dp=Array.from({length:minutes+1},()=>({score:0,minutes:0,ids:[]}))
 const fifo={score:0,minutes:0,count:0};let stop=false
 for(const j of jobs){
  if(fifo.minutes+j.minutes>minutes)stop=true
  if(!stop){fifo.minutes+=j.minutes;fifo.score+=j.score;fifo.count++}
  for(let i=minutes;i>=j.minutes;i--){
   const prev=dp[i-j.minutes]
   if(prev.score+j.score>dp[i].score)dp[i]={score:prev.score+j.score,minutes:prev.minutes+j.minutes,ids:prev.ids.concat(j.id)}
  }
 }
 const best=dp[minutes]
 return {optimized:best.ids,stats:{optimized:{...best,count:best.ids.length},fifo}}
}
function planner(){
 modal('按工时排程','<p>从当前批次的普通待办中选择优先复核组合。争议需单独裁决。风险权重与工时均为假设值，详见 SOP。</p><label>可用时间（0–120 分钟）<input type="number" min="0" max="120" value="10" id="minutes"></label><button id="compute">比较策略</button><div id="comparison"></div>')
 $('minutes').oninput=()=>{$('comparison').textContent=''}
 $('compute').onclick=async()=>{
  const m=$('minutes').valueAsNumber
  $('error').textContent=''
  if(!Number.isInteger(m)||m<0||m>120)return error(Error('请填写 0–120 之间的整数'))
  const target=$('comparison')
  try{
   const q=offline?localPlan(m):(await request('plan',{batch:state.batch,minutes:m})).queue
   if(!target.isConnected||$('minutes').valueAsNumber!==m)return
   target.innerHTML='<table><thead><tr><th>策略</th><th>条数</th><th>分钟</th><th>风险分之和</th></tr></thead><tbody>'+['fifo','optimized'].map(key=>{
    const v=q.stats[key]
    return '<tr><td>'+(key==='fifo'?'顺序复核':'风险加权')+'</td><td>'+v.count+'</td><td>'+v.minutes+'</td><td>'+v.score+'</td></tr>'
   }).join('')+'</tbody></table><p>加权方案优先覆盖高风险项。风险分不是实际错标数。</p>'+(q.optimized.length?'<button id="apply" class="primary">进入优先队列 · '+q.optimized.length+' 条</button>':'请检查预算或待办数量。')
   if($('apply'))$('apply').onclick=()=>{clear();planned=new Set(q.optimized);$('modal').close();setPage('work');draw()}
  }catch(e){error(e)}
 }
 $('compute').click()
}
function imports(){
 modal('导入已标注的评论','<p>选择 UTF-8 CSV，或从表格复制四列（含表头）粘贴。每批最多 2,000 行、1.5 MB。仅处理脱敏数据。</p><div class="info">表头　编号、语言、评论、标签<br>英文　id / lang / text / label<br>语言　中文 / 英语 / 西语 · zh / en / es<br>标签　商品属性 / 优惠 / 物流 / 售后 / 其他<br>代码　product / promo / delivery / refund / other</div><label>批次名称<input id="name" maxlength="64" value="评论质检"></label><label>一致样本抽检比例（%）<input id="sample" type="number" min="0" max="100" value="10"></label><input id="file" type="file" accept=".csv,text/csv" aria-label="CSV 文件"><textarea rows="3" id="raw" aria-label="粘贴数据" placeholder="也可以直接粘贴含表头的表格数据"></textarea><button id="check">检查字段并预览</button><div id="preview"></div>')
 let format='csv',run=0
 $('body').oninput=()=>{if($('preview')){$('preview').textContent='';$('error').textContent='';run++}}
 $('file').onchange=async e=>{
  const f=e.target.files[0],raw=$('raw');if(!f)return
  raw.value=''
  if(f.size>1500000)return error(Error('文件过大，请分批导入'))
  try{
   const text=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer())
   if(!raw.isConnected)return
   raw.value=text;format='csv';$('name').value=f.name.replace(/\.csv$/i,'').slice(0,64)
  }catch{error(Error('请另存为 UTF-8 编码再导入'))}
 }
 $('raw').oninput=()=>{$('file').value='';format=$('raw').value.split('\n')[0].includes('\t')?'tsv':'csv'}
 $('check').onclick=async()=>{
  const p={name:$('name').value.trim(),sample:$('sample').valueAsNumber,raw:$('raw').value,format}
  if(!p.name||!p.raw)return error(Error('请填写批次名称并提供数据'))
  if(!Number.isInteger(p.sample)||p.sample<0||p.sample>100)return error(Error('抽检比例需为 0–100 的整数'))
  const attempt=++run
  try{
   $('error').textContent=''
   const v=await request('preview',p)
   if(attempt!==run||!$('preview'))return
   $('preview').innerHTML='<div class="info">共 '+v.count+' 条 · 待复核 '+v.pending+' 条 · 自动通过 '+(v.count-v.pending)+' 条'+v.first.map(r=>'<p>'+esc(r.id)+' · '+labels[r.label]+' · '+esc(r.text.slice(0,55))+'</p>').join('')+'</div><p>同一版本、同一抽检率和相同内容将恢复原批次。</p><button class="primary" id="confirmImport">确认导入</button>'
   $('confirmImport').onclick=async e=>{
    e.target.disabled=true
    try{const data=await request('import',p);$('modal').close();activate(data);toast('批次已载入')}
    catch(err){error(err)}finally{e.target.disabled=false}
   }
   $('confirmImport').scrollIntoView({block:'nearest'})
  }catch(e){error(e)}
 }
}
function exportsPanel(){
 const block=state.rows.length-scoped('done').length,ready=!block&&!state.conflicts.length
 modal('导出与交接','<p>范围为整个当前批次，不受筛选影响。</p><div class="info">可交付 '+(scoped('done').length-state.conflicts.length)+' 条　·　待处理 '+block+' 条　·　终标冲突 '+state.conflicts.length+' 条</div>'+
 blockers()+'<p>交接包包含待办、已通过记录、审计明细和报告。终版要求全部完成且同文终标一致。文件含明文评论和人员别名，请妥善保管。</p>'+
 '<div class="flex"><button data-mode="progress">下载交接包</button><button class="primary" data-mode="final" '+(ready?'':'disabled')+'>下载终版包</button></div>'+
 '<p><button id="json">导出审计 JSON</button></p>'+
 (offline&&state.batch!==state.demo?'<div class="info">下次继续处理本批，请保存进度文件。在独立版点“恢复进度”即可继续。仅包含已提交决定。<br><button id="checkpoint">保存当前批次进度</button></div>':''))
 if($('checkpoint'))$('checkpoint').onclick=saveBackup
 $('json').onclick=()=>download(new Blob([JSON.stringify(state.rows,null,2)],{type:'application/json'}),'LabelLens-'+state.batch+'.json')
 $('body').querySelectorAll('[data-mode]').forEach(b=>b.onclick=async()=>{
  b.disabled=true
  try{
   const blob=await request('export',{batch:state.batch,mode:b.dataset.mode})
   download(blob,'LabelLens-'+state.batch+'-'+b.dataset.mode+'.zip')
   $('modal').close()
  }catch(e){error(e)}finally{b.disabled=false}
 })
}
function activate(data){
 state=data
 if(offline)syncLocal()
 else storage.write('batch',data.batch)
 clear(scoped('pending').length?'pending':scoped('escalated').length?'escalated':'done')
 setPage('work');paint()
}
function saveBackup(){
 try{download(window.portableBackup(state),'LabelLens-'+state.batch+'.llprogress.json')}
 catch(e){error(e)}
}
function restoreBackup(){
 modal('恢复独立版进度','<p>选择本工具生成的 .llprogress.json 文件。系统会重新校验原始评论和每次复核。请只使用自己保存的文件。</p><input id="progressFile" type="file" accept=".json" aria-label="选择进度文件"><div id="restorePreview"></div>')
 let seq=0
 $('progressFile').onchange=async e=>{
  const file=e.target.files[0],out=$('restorePreview'),attempt=++seq
  out.textContent='';$('error').textContent=''
  if(!file)return
  try{
   if(file.size>16000000)throw Error('进度文件过大。请使用独立版导出的单批次进度文件。')
   const data=await window.portableRestore(await file.text())
   if(seq!==attempt||!out.isConnected)return
   if(window.portableStore.has(data.batch))throw Error('当前标签页已有这一批。为防止覆盖，请在新标签页单独打开网页，再恢复进度。')
   const done=data.rows.filter(x=>x.final).length
   out.innerHTML='<div class="info">'+esc(data.name)+' · '+data.rows.length+' 条，已完成 '+done+' 条</div><button class="primary" id="resume">确认恢复</button>'
   $('resume').onclick=()=>{
    activate(window.portableStore.insert(data));$('modal').close();toast('已恢复已提交的决定和处理记录')
   }
  }catch(err){if(seq===attempt&&out.isConnected)error(err)}
 }
}
let cached=true
function syncLocal(){
 state=window.portableStore.snapshot(state.batch)
 cached=window.portableStore.save(state.batch)
 const warning=$('warning')
 warning.hidden=false
 warning.className=cached?'cached':''
 warning.innerHTML=(cached?(state.batch===state.demo?'当前为合成练习批次，可直接操作。导入自己的批次后可保存进度。':'进度暂存在当前标签页。关闭前请保存进度或导出。'):'浏览器存储不可用或已满。刷新或关闭会丢失更改，请先导出。')+
  (state.batch!==state.demo?'<button id="backup">保存进度</button>':'')+
  '<button id="restore">恢复进度</button><button id="how">保存说明</button>'
 if($('backup'))$('backup').onclick=saveBackup
 $('restore').onclick=restoreBackup
 $('how').onclick=()=>modal('选择保存方式','<h3>独立版</h3><p>导入自己的批次后，可下载进度文件，之后在独立版恢复。合成练习批次仅供演练。未提交的草稿仅在本页保留。清除浏览数据或关掉标签页可能清空进度。</p><h3>本机服务</h3><p>长期工作请在导入前双击 start.cmd，已提交的决定会写入本机 reviews.sqlite。两种模式的数据分开保存，互不自动同步。</p>')
}
async function isLocalService(){
 if(location.protocol!=='http:'||location.hostname!=='127.0.0.1')return false
 try{
  const r=await timedFetch('/health',{method:'GET'},1800)
  if(!r.ok||!r.headers.get('content-type')?.includes('application/json'))return false
  const info=await r.json()
  const supported='api' in info?info.api==='review/v1':/^2\.[01]$/.test(info.version)
  return info.service==='LabelLens'&&supported&&!!info.workspace
 }catch{return false}
}
async function boot(){
 if(!getComputedStyle(document.documentElement).getPropertyValue('--ink').trim())throw Error('样式被当前预览拦截。请用 Edge 或 Chrome 直接打开完整网页。')
 if(typeof $('modal').showModal!=='function')throw Error('此浏览器不支持工作台弹窗。请使用新版 Edge 或 Chrome。')
 offline=!(await isLocalService())
 if(offline){
  for(const fn of ['portableImport','portableExport','portableUpdate','portableRestore','portableBackup']){
   if(typeof window[fn]!=='function')throw Error('页面资源不完整。请重新打开完整的独立版网页。')
  }
  activate(window.portableStore.init(seed()))
 }else{
  const last=storage.read('batch')
  let data=await request('state')
  if(last&&last!==data.batch&&data.batches.some(b=>b.id===last))data=await request('state',{batch:last})
  activate(data)
 }
 $('boot-help').hidden=true
 $('app-root').hidden=false
}
function bootFailure(err){
 $('boot-title').textContent='工作台未能启动'
 $('boot-message').textContent=err.message
 const retry=document.createElement('button')
 retry.className='primary';retry.textContent='重新加载';retry.onclick=()=>location.reload()
 $('boot-help').append(retry)
}
$('guideLabels').innerHTML=Object.entries(labels).map(([k,t])=>'<div><b>'+t+' · '+k+'</b>'+guide[k]+'</div>').join('')
$('reason').insertAdjacentHTML('beforeend',options(reasons))
$('close').onclick=()=>$('modal').close()
$('modal').onclose=()=>{$('body').oninput=null}
$('reload').onclick=async()=>{
 try{
  const data=await request('state',{batch:state.batch})
  state=data;paint();toast('已刷新当前批次')
 }catch(e){error(e)}
}
$('identity').onclick=()=>{
 modal('复核人别名','<p>别名用于审计记录，无法验证真实身份。请勿填写手机号等个人信息。</p><input maxlength="40" id="alias" aria-label="复核人别名"><button class="primary" id="applyUser">使用该别名</button>')
 $('alias').value=user
 $('applyUser').onclick=()=>{
  if(!$('alias').value.trim())return error(Error('请填写复核人别名'))
  user=$('alias').value.trim();storage.write('reviewer',user);$('identity').textContent=user;$('modal').close()
  if($('detail').querySelector('small.sp'))$('detail').querySelector('small.sp').textContent='复核人 · '+user
 }
}
$('importBtn').onclick=imports
$('exportBtn').onclick=exportsPanel
$('stepImport').onclick=imports
$('stepExport').onclick=exportsPanel
$('stepReview').onclick=()=>openQueue(scoped('pending').length?'pending':scoped('escalated').length?'escalated':'done')
$('planBtn').onclick=planner
$('batches').onchange=async e=>{
 try{activate(await request('state',{batch:e.target.value}))}
 catch(err){e.target.value=state.batch;error(err)}
}
document.addEventListener('click',e=>{
 const btn=e.target.closest('button');if(!btn)return
 if(btn.dataset.queue){
  if($('modal').open)$('modal').close()
  openQueue(btn.dataset.queue)
  return
 }
 if(btn.dataset.page){setPage(btn.dataset.page);$(view).scrollIntoView({block:'start'})}
 if(btn.dataset.tab||btn.id==='clearPlan'){clear(btn.dataset.tab);draw();$('list').scrollTop=0}
})
$('search').oninput=$('lang').onchange=$('reason').onchange=()=>{page=0;selected=null;draw();$('list').scrollTop=0}
$('next').onclick=()=>{page++;draw();$('list').scrollTop=0}
$('prev').onclick=()=>{page--;draw();$('list').scrollTop=0}
window.addEventListener('beforeunload',e=>{
 if(offline&&!cached&&state?.batches.length>1){
  e.preventDefault();e.returnValue=''
 }
})
boot().catch(bootFailure)
