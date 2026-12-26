// Keep temporary work scoped to this document and this browser tab.
;(() => {
  'use strict'
  let key='labellens:session:'+location.pathname
  const batches=new Map()
  let demo, cached=false
  function snapshot(id){
    const entry=batches.get(id)
    if(!entry)throw Error('找不到该批次，请重新选择。')
    const groups=new Map(), keys=new Map()
    for(const row of entry.rows){
      if(!row.final)continue
      const k=window.portableGroupKey(row.text)
      if(!groups.has(k))groups.set(k,new Set())
      groups.get(k).add(row.final)
      keys.set(row.id,k)
    }
    const conflicts=Array.from(keys).filter(([,k])=>groups.get(k).size>1).map(([id])=>id)
    return {batch:id,rows:entry.rows,demo,conflicts,model:false,
      batches:Array.from(batches.values(),b=>b.meta).reverse()}
  }
  function save(id){
    try{
      sessionStorage.setItem(key,JSON.stringify({active:id,entries:[...batches.values()]}))
      cached=true
    }catch{
      // Do not silently reload a stale revision after the tab quota is exceeded.
      cached=false
      try{sessionStorage.removeItem(key)}catch{}
    }
    return cached
  }
  function init(seed){
    demo=seed.demo
    let active=demo
    try{
      // Reuse an existing tab's versioned key until that tab closes.
      if(sessionStorage.getItem(key)===null){
        const old=Object.keys(sessionStorage).find(k=>{
          const prefix=k.match(/^labellens:\d+\.\d+:/)
          return prefix&&k.slice(prefix[0].length)===location.pathname
        })
        if(old)key=old
      }
      const saved=JSON.parse(sessionStorage.getItem(key))
      if(saved){
        for(const entry of saved.entries){
          if(!/^[0-9a-f]{20}$/.test(entry.meta.id)||!entry.rows.length||
             entry.rows[0].version!==seed.rows[0].version)throw Error()
          batches.set(entry.meta.id,entry)
        }
        active=saved.active
        if(!batches.has(demo)||!batches.has(active))throw Error()
      }
    }catch{
      batches.clear()
      active=demo
    }
    if(!batches.has(demo))batches.set(demo,{meta:seed.batches[0],rows:seed.rows})
    return snapshot(active)
  }
  function insert(data){
    const {batch,rows,name,sample}=data
    if(!batches.has(batch)){
      batches.set(batch,{rows,meta:{id:batch,name,sample,created:new Date().toISOString()}})
    }
    return snapshot(batch)
  }
  async function request(path,p,state){
    if(path==='state')return snapshot(p.batch)
    if(path==='export')return window.portableExport(state,p.mode)
    if(path==='preview'||path==='import'){
      const {batch,rows}=await window.portableImport(p)
      if(path==='preview')return {count:rows.length,pending:rows.filter(r=>!r.final).length,
        first:rows.slice(0,3),exists:batches.has(batch)}
      return insert({batch,rows,name:p.name,sample:p.sample})
    }
    throw Error('当前操作需要启动本机服务。')
  }
  window.portableStore={init,save,request,snapshot,insert,has:id=>batches.has(id)}
})()
