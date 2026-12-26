// Portable progress is a validated replay log, not an identity or origin guarantee.
// Recompute all rule decisions from the original input. Never trust saved HTML,
// model text, auto-pass flags or user-supplied explanations.
;(() => {
  'use strict'
  const cfg = JSON.parse(document.getElementById('portable-rules').textContent)
  const schema = 'labellens-progress/1'
  const maxBytes = 16000000
  const categories = ['确认原标','标签误选','语义歧义','规则缺口','上下文不足','其他']
  const fields = ['id','lang','text','label','events','revision','final','reopened','escalated']
  const eventFields = ['label','action','note','category','reviewer','stamp']
  const now = () => new Date().toISOString().slice(0,19).replace('T',' ')
  const size = s => new TextEncoder().encode(s).byteLength
  function requireValue(ok,message) {
    if (!ok) throw Error(message)
  }
  function shape(obj, keys, title) {
    requireValue(obj && typeof obj === 'object' && !Array.isArray(obj)
      && Object.keys(obj).length===keys.length
      && keys.every(k=>Object.prototype.hasOwnProperty.call(obj,k)), title+'字段不完整或含未知字段。')
  }
  function field(value,limit,title,multiline=false) {
    requireValue(typeof value==='string' && value.length<=limit*2 &&
      Array.from(value).length<=limit && value.trim() && value===value.trim() &&
      !/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]/u.test(value) &&
      (multiline || !/[\r\n\t]/.test(value)), title+'需为 1–'+limit+' 个有效字符。')
  }
  function checkTime(stamp, previous) {
    requireValue(typeof stamp==='string' && /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(stamp),
      '记录时间应为 UTC 年月日和时分秒。')
    const iso=stamp.replace(' ','T')+'.000Z'
    const t=Date.parse(iso)
    requireValue(Number.isFinite(t) && new Date(t).toISOString()===iso &&
      t<=Date.now()+300000 && (!previous || stamp>=previous),'记录时间无效或先后顺序不一致。')
  }
  function current(row) {
    return {label:row.final,action:row.action,note:row.note,category:row.category,
      reviewer:row.reviewer,stamp:row.stamp}
  }

  // Only this routine may turn an event into a new task state.
  function apply(row,event) {
    shape(event,eventFields,'处理记录')
    const {label,action,note,category,reviewer,stamp}=event
    field(note,300,'处理依据',true)
    field(reviewer,40,'复核人')
    checkTime(stamp,row.stamp)
    if(action==='review'){
      requireValue(!(row.reason==='pass' && row.revision===0),'请先重开自动通过的记录。')
      requireValue(cfg.labels.includes(label),'最终标签无效。')
      requireValue(categories.includes(category) &&
        (category!=='确认原标'||label===row.label),'终标与复核归因不一致。')
    }else if(action==='reopen'){
      requireValue(row.final && label===null,'只能重开已完成的记录，重开时不保留终标。')
      requireValue(category==='重新核查' || (category==='扩大复核' &&
        row.reason==='pass' && row.revision===0),'重开原因或扩检范围无效。')
    }else if(action==='escalate'){
      requireValue(!row.final && !row.escalated && label===null && category==='争议升级',
        '只能将待复核记录升级为争议。')
    }else throw Error('处理操作无效。')
    if(row.action) row.history.push(current(row))
    Object.assign(row,{revision:row.revision+1,action,note,category,reviewer,stamp,final:label,
      reviewed_at:action==='review'?stamp:null,reopened:action==='reopen',escalated:action==='escalate'})
    return row
  }

  window.portableUpdate=(row,p)=>{
    if(p.revision!==undefined) requireValue(p.revision===row.revision,'记录已变更，请刷新后重试。')
    const {action,reviewer,note}=p
    const category=action==='review'?p.category:action==='escalate'?'争议升级':
      p.category==='扩大复核'?'扩大复核':'重新核查'
    return apply(row,{action,reviewer,note,category,label:action==='review'?p.label:null,stamp:now()})
  }

  function checkHeader(file) {
    shape(file,['schema','version','batch','name','sample','rows'],'进度文件')
    requireValue(file.schema===schema,'请选择由独立版下载的进度文件。')
    requireValue(file.version===cfg.version,'规则版本不一致，请使用保存进度时的版本恢复。')
    requireValue(typeof file.batch==='string' && /^[a-f0-9]{20}$/.test(file.batch),'批次编号无效。')
    field(file.name,64,'批次名称')
    requireValue(Number.isInteger(file.sample) && file.sample>=0 && file.sample<=100,'抽检比例无效。')
    requireValue(Array.isArray(file.rows) && file.rows.length>0 &&
      file.rows.length<=cfg.maxRows,'进度文件的记录数量无效。')
  }

  function replay(saved,row) {
    requireValue(saved.revision===saved.events.length,'记录版本和操作次数不一致。')
    for(const event of saved.events)apply(row,event)
    requireValue(saved.final===row.final && saved.reopened===row.reopened &&
      saved.escalated===row.escalated,'保存的状态与处理记录不一致。')
  }

  window.portableBackup=state=>{
    requireValue(state.batch!==state.demo,'演练批次不保存进度，请先导入自己的批次。')
    const meta=state.batches.find(x=>x.id===state.batch)
    requireValue(meta,'找不到要保存的批次。')
    const file={schema,version:cfg.version,batch:state.batch,name:meta.name,sample:meta.sample,
      rows:state.rows.map(r=>{
        requireValue(r.version===cfg.version,'批次中的规则版本不一致。')
        const {id,lang,text,label,revision,final,reopened,escalated}=r
        const events=r.action?r.history.concat(current(r)):r.history.slice()
        const saved={id,lang,text,label,events,revision,final,reopened,escalated}
        replay(saved,{reason:r.reason,label,revision:0,final:r.reason==='pass'?label:null,
          reopened:false,escalated:false,history:[]})
        return saved
      })}
    checkHeader(file)
    const blob=new Blob([JSON.stringify(file)],{type:'application/json;charset=utf-8'})
    requireValue(blob.size<=maxBytes,'当前记录超过 16 MB，请改用本机服务。')
    return blob
  }

  function serialize(rows,sep) {
    const cell=s=>s.includes(sep)||/[\r\n]/.test(s)||s.startsWith('"')
      ? '"'+s.replaceAll('"','""')+'"' : s
    // Use the shortest valid input label near the upload limit.
    const aliases=Object.entries(cfg.labelAliases)
    const shortest=new Map(cfg.labels.map(label=>{
      const alt=aliases.find(pair=>pair[1]===label)?.[0]
      return [label,alt && size(alt)<size(label)?alt:label]
    }))
    const lines=[cfg.columns.join(sep)]
    for(const r of rows){
      lines.push([r.id,r.lang,r.text,shortest.get(r.label)].map(cell).join(sep))
    }
    return lines.join('\n')
  }

  window.portableRestore=async rawString=>{
    requireValue(typeof rawString==='string' && rawString.length<=maxBytes &&
      size(rawString)<=maxBytes,'请选择不超过 16 MB 的 JSON 进度文件。')
    let file
    try{file=JSON.parse(rawString.replace(/^\uFEFF/,''))}
    catch{throw Error('无法读取进度文件，请选择完整的 UTF-8 JSON 文件。')}
    checkHeader(file)
    const {name,sample}=file
    for(const r of file.rows){
      shape(r,fields,'样本')
      requireValue(typeof r.id==='string' && typeof r.text==='string' &&
        cfg.languages.includes(r.lang) && cfg.labels.includes(r.label) &&
        Array.isArray(r.events),'样本原字段或操作列表无效。')
    }
    let raw=serialize(file.rows,','), format='csv'
    if(size(raw)>1500000){raw=serialize(file.rows,'\t');format='tsv'}
    const {rows,batch}=await window.portableImport({raw,format,name,sample})
    requireValue(file.batch===batch && rows.length===file.rows.length,
      '批次校验失败，请检查原始评论、编号和抽检比例是否被改动。')
    rows.forEach((row,index)=>{
      const saved=file.rows[index]
      requireValue(cfg.columns.every(k=>saved[k]===row[k]),'样本原字段与规范化输入不符。')
      try{replay(saved,row)}
      catch(err){throw Error('第 '+(index+1)+' 条记录无法恢复。'+err.message)}
    })
    return {batch,rows,name,sample}
  }
})()
