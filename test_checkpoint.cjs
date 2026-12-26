// Node 18+. Run after python build_ui.py, or set PYTHON_BIN to test source rules.
'use strict'
const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')
const {execFileSync}=require('node:child_process')
const html=fs.readFileSync(path.join(__dirname,'index.html'),'utf8')
const embedded=html.match(/<script[^>]*id="portable-rules"[^>]*>(.*?)<\/script>/s)
const config=process.env.PYTHON_BIN || !embedded
  ?execFileSync(process.env.PYTHON_BIN||'python',['-c',
    'import json,portable_rules;print(json.dumps(portable_rules.portable_rules()))'],
    {cwd:__dirname,encoding:'utf8'})
  :embedded[1]

global.window={}
global.document={getElementById:id=>id==='portable-rules'?{textContent:config}:null}
require('./portable.js')
require('./portable_checkpoint.js')

const {portableImport:ingest,portableRestore:restore,portableBackup:backup,portableUpdate:update}=window
const reviewer='复核一组'
const action=(r,a,extra={})=>update(r,{action:a,reviewer,note:'结合上下文核查',...extra})
const decide=(r,label,category='标签误选')=>action(r,'review',{label,category})

async function test(){
  const name='单机进度',sample=0
  const {batch,rows}=await ingest({name,sample,raw:
    'id,lang,text,label\n1,en,"Refund, ""please""",delivery\n2,zh,物流跟踪,delivery\n'+
    '3,es,¿Hay descuentos?,promo\n4,zh,🙂,other\n5,en,"multi\nline",product\n6,zh,介绍物流,delivery'})
  const state={batch,demo:'demo',batches:[{id:batch,name,sample}],rows}
  assert.throws(()=>backup({...state,demo:batch}),/演练/)
  assert.throws(()=>decide(rows[1],'product'),/重开/)
  assert.throws(()=>action(rows[0],'reopen'),/已完成/)
  assert.throws(()=>action(rows[0],'escalate',{revision:2}),/记录已变更/)
  assert.throws(()=>decide(rows[0],'promo','确认原标'),/归因/)
  assert.throws(()=>action(rows[0],'escalate',{note:' '}),/依据/)
  assert.equal(rows[0].revision,0)
  action(rows[0],'escalate')
  assert.throws(()=>action(rows[0],'escalate'),/待复核/)
  decide(rows[0],'refund')
  action(rows[0],'reopen')
  decide(rows[0],'other','语义歧义')
  decide(rows[0],'refund')
  action(rows[1],'reopen',{category:'扩大复核'})
  decide(rows[1],'delivery','确认原标')
  action(rows[2],'reopen')
  action(rows[3],'escalate')
  const blob=backup(state)
  assert.ok(blob instanceof Blob)
  const raw=await blob.text()
  const loaded=await restore('\ufeff'+raw)
  assert.deepEqual(loaded,{batch,rows,name,sample})
  assert.notEqual(loaded.rows, rows)
  assert.equal(loaded.rows[0].revision,5)
  assert.equal(loaded.rows[3].escalated,true)
  assert.equal(loaded.rows[4].final,null)
  assert.equal(loaded.rows[5].final,'delivery')
  assert.equal(await backup({...state,...loaded}).text(),raw)
  decide(loaded.rows[3],'other','确认原标')
  assert.equal(loaded.rows[3].revision,2)
  assert.equal(rows[3].revision,1)
  for(const change of [
    x=>x.schema='audit', x=>x.version='old', x=>x.sample=1, x=>x.sample='0',
    x=>x.rows.reverse(), x=>x.batch='00000000000000000000', x=>x.name=''.padEnd(65,'a'),
    x=>x.rows[0].id='1 ', x=>x.rows[0].lang='zh', x=>x.rows[0].text='replacement',
    x=>x.rows[0].label='other', x=>x.rows[0].events.pop(),
    x=>x.rows[0].events[0].action='review',x=>x.rows[0].events[0].stamp='2025-02-30 02:00:00',
    x=>x.rows[0].events[2].stamp='2001-01-01 12:00:00',x=>x.rows[0].events[4].stamp='2099-12-12 12:12:12',
    x=>x.rows[0].events[2].label='refund',x=>x.rows[0].events[1].label='bad',
    x=>x.rows[0].events[3].reviewer='',x=>x.rows[0].events[0].reviewer='X'.repeat(41),
    x=>x.rows[0].events[3].note='X'.repeat(301), x=>x.rows[0].events[1].category='确认原标',
    x=>x.rows[0].events[2].category='扩大复核', x=>x.rows[0].events[3].category='未知',
    x=>x.rows[0].events[0].extra='foo',x=>x.rows[0].events[1].reviewer={},
    x=>x.rows[0].explanation='foo',x=>x.rows[0].reason='pass',x=>x.rows[3].escalated=false,
    x=>x.rows[5].final='other', x=>x.rows[5].reopened=true,
    x=>Object.defineProperty(x.rows[1],'__proto__',{value:{polluted:true},enumerable:true}),
  ]){
    const altered=JSON.parse(raw)
    change(altered)
    await assert.rejects(restore(JSON.stringify(altered)),/[\u4e00-\u9fff]/,String(change))
  }
  await assert.rejects(restore('{'),/无法读取/)
  await assert.rejects(restore(' '.repeat(16000001)),/16 MB/)
  assert.equal({}.polluted,undefined)
  console.log('Checkpoint roundtrip, replay guards, size limits and mutation tests passed')
}
test().catch(error=>{console.error(error);process.exitCode=1})
