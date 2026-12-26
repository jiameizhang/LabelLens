// Run: node test_portable_export.cjs (Node 18+, no npm dependencies).
// Optional: pass --zip to write the synthetic archive to standard output.
const assert = require('node:assert/strict')
const vm = require('node:vm')
const fs = require('node:fs')
const path = require('node:path')
const {createHash, webcrypto} = require('node:crypto')
const zlib = require('node:zlib')
const source = fs.readFileSync(path.join(__dirname,'portable_export.js'),'utf8')

function load(crypto) {
  const context = {window:{}, Blob, TextEncoder, crypto}
  vm.runInNewContext(source,context)
  return context.window.portableExport
}

async function filesFrom(blob) {
  assert.equal(blob.type,'application/zip')
  const buf = Buffer.from(await blob.arrayBuffer())
  const end = buf.length - 22
  assert.equal(buf.readUInt32LE(end), 0x06054b50)
  assert.equal(buf.readUInt16LE(end+10), 6)
  let cursor = buf.readUInt32LE(end+16)
  assert.equal(cursor + buf.readUInt32LE(end+12),end)
  const files = {}
  for (let i=0; i<6; i++) {
    assert.equal(buf.readUInt32LE(cursor),0x02014b50)
    assert.equal(buf.readUInt16LE(cursor+10),0)
    const start = buf.readUInt32LE(cursor+42)
    const length = buf.readUInt32LE(cursor+24)
    const nameSize = buf.readUInt16LE(cursor+28)
    const name = buf.toString('utf8',cursor+46,cursor+46+nameSize)
    assert.equal(buf.readUInt32LE(start),0x04034b50)
    assert.equal(buf.toString('utf8',start+30,start+30+nameSize),name)
    assert.equal(buf.readUInt32LE(start+22),length)
    const bytes = buf.subarray(start+30+nameSize,start+30+nameSize+length)
    assert.equal(bytes.length,length)
    if (zlib.crc32) assert.equal(zlib.crc32(bytes),buf.readUInt32LE(cursor+16))
    files[name] = bytes.toString('utf8')
    cursor += 46 + nameSize
  }
  assert.equal(cursor,end)
  assert.deepEqual(Object.keys(files).sort(),[
    'audit.jsonl','completed.csv','completed.jsonl','manifest.json','pending.csv','report.html'
  ])
  return files
}

async function main() {
  const exportZip = load(webcrypto)
  const sample = (id, changes={}) => ({
    id,lang:'zh',text:id,label:'product',reason:'pass',final:'product',version:'v2',...changes
  })
  const attack = '<img src=x onerror=alert(1)>'
  const formula = '\t\u200b＝1,"two"\n😀'
  const rows = [
    sample('a',{text:formula}),
    sample('b',{text:'我要退款',reason:'mismatch',final:'refund',reviewed_at:'2026-08-01',
                category:attack,reviewer:'PRIVATE',note:'SENSITIVE',history:[{label:'other'}]}),
    sample('c',{text:'－2',reason:'unknown',final:null}),
    sample('d',{text:'  ＨＥＬＬＯ ？',lang:'en'}),
    sample('e',{text:'hello',lang:'en',final:'refund',reviewed_at:'2026-08-02'}),
    sample('f',{escalated:true,reviewer:'@bob'}),
    sample('g',{reopened:true}),
    sample('h',{reason:'audit'}),
    sample('i',{reason:'pass',final:'refund'}),
    sample('j')
  ]
  const state = {batch:attack, rows, conflicts:['j']}
  await assert.rejects(exportZip(state,'final'),/待处理/)
  await assert.rejects(exportZip({...state,rows:rows.slice(3,5),conflicts:[]},'final'),/终标冲突/)
  await assert.rejects(exportZip({batch:'x',rows:[rows[0],rows[0]]},'progress'),/重复/)
  await assert.rejects(exportZip({batch:'x',rows:[sample('x',{label:'bad'})]},'progress'),/无效/)
  await assert.rejects(exportZip({batch:'x',rows:[]},'progress'),/空批次/)
  await assert.rejects(exportZip(state,'raw'),/用途/)
  const snapshot = JSON.stringify(rows)
  const promise = exportZip(state,'progress')
  assert.equal(JSON.stringify(rows),snapshot)
  rows[0].text = 'changed while hashing'
  const blob = await promise
  const files = await filesFrom(blob)
  const manifest = JSON.parse(files['manifest.json'])
  assert.deepEqual(manifest.counts,{auto:1,human:1,changed:1,pending:8,complete:2,total:10})
  assert.deepEqual(manifest.holds,{reconcile:3,escalate:1,reopen:1,review:3})
  assert.equal(manifest.languages.en.pending,2)
  assert.equal(Object.keys(manifest.sha256).length,5)
  for (const [name,hash] of Object.entries(manifest.sha256)) {
    assert.equal(hash,createHash('sha256').update(files[name]).digest('hex'))
  }
  const unpack = name => files[name].trim().split('\n').map(line => JSON.parse(line))
  assert.deepEqual(unpack('audit.jsonl'),JSON.parse(snapshot))
  assert.deepEqual(unpack('completed.jsonl'),[
    {id:'a',lang:'zh',text:formula,label:'product'},
    {id:'b',lang:'zh',text:'我要退款',label:'refund'}
  ])
  assert.ok(files['completed.csv'].startsWith('\ufeff"id","lang","text","label"\r\n'))
  assert.ok(files['completed.csv'].includes("'\t\u200b＝1,\"\"two\"\"\n😀"))
  assert.ok(files['pending.csv'].includes("'－2"))
  assert.ok(files['pending.csv'].includes("'@bob"))
  assert.ok(files['report.html'].includes('&lt;img src=x onerror=alert(1)&gt;'))
  for (const value of [attack,'PRIVATE','SENSITIVE','我要退款']) {
    assert.ok(!files['report.html'].includes(value))
  }
  const completed = await filesFrom(await load(undefined)({batch:'b',rows:[sample('ok')]},'final'))
  assert.equal(JSON.parse(completed['manifest.json']).sha256,null)
  assert.equal(completed['pending.csv'].trim().split('\n').length,1)
  assert.ok(completed['report.html'].includes('复核队列已清空'))
  const queued = await filesFrom(await exportZip({batch:'b',rows:[sample('id',{final:null})]},'progress'))
  assert.equal(queued['completed.jsonl'],'')
  if (process.argv.includes('--zip')) process.stdout.write(Buffer.from(await blob.arrayBuffer()))
  else console.log('Portable export passed: ZIP, gates, CSV, HTML, SHA-256 and no-Web-Crypto fallback.')
}
main().catch(error=>{console.error(error);process.exitCode=1})
