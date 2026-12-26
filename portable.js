// All work stays in memory. Data is persisted only by the surrounding UI.
;(() => {
  'use strict'
  const cfg = JSON.parse(document.getElementById('portable-rules').textContent)
  const rules = Object.entries(cfg.keywords).map(([key, expr]) => [key, new RegExp(expr, 'u')])
  const negative = new RegExp(cfg.negative, 'u')
  const encoder = new TextEncoder()
  const alias = (map, key) => Object.prototype.hasOwnProperty.call(map, key) ? map[key] : key
  const length = s => Array.from(s).length
  const isSpace = /[\p{White_Space}\x1c-\x1f]/u
  function trim(s) {
    let i=0, j=s.length
    while (i<j && isSpace.test(s[i])) i++
    while (j>i && isSpace.test(s[j-1])) j--
    return s.slice(i,j)
  }
  const words = s => trim(s).replace(/[\p{White_Space}\x1c-\x1f]+/gu, ' ')
  const norm = s => words(Array.from(s.normalize('NFKC'), ch => alias(cfg.casefold, ch)).join(''))
  const group = s => s.replace(/[ !?。…~]+$/u, '') || s
  window.portableGroupKey = text => group(norm(text))

  // Local interoperability fallback for HTTP origins without Web Crypto.
  // Standard SHA-256, used only for non-secret batch IDs and audit buckets.
  const K = new Uint32Array([
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
  ])
  const ror = (x, n) => (x >>> n) | (x << (32 - n))

  function checksum(bytes) {
    const data = new Uint8Array(Math.ceil((bytes.length + 9) / 64) * 64)
    data.set(bytes)
    data[bytes.length] = 128
    const view = new DataView(data.buffer)
    // Maximum supported upload is 1.5 MB, below the 32-bit length limit.
    view.setUint32(data.length - 4, bytes.length * 8)
    const H = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                               0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19])
    const w = new Uint32Array(64)
    for (let offset=0; offset<data.length; offset+=64) {
      for (let i=0; i<16; i++) w[i] = view.getUint32(offset + 4*i)
      for (let i=16; i<64; i++) {
        const x = w[i-15], y = w[i-2]
        w[i] = w[i-16] + (ror(x,7)^ror(x,18)^(x>>>3)) +
               w[i-7] + (ror(y,17)^ror(y,19)^(y>>>10))
      }
      let [a,b,c,d,e,f,g,h] = H
      for (let i=0; i<64; i++) {
        const p = h + (ror(e,6)^ror(e,11)^ror(e,25)) + ((e&f)^(~e&g)) + K[i] + w[i]
        const q = (ror(a,2)^ror(a,13)^ror(a,22)) + ((a&b)^(a&c)^(b&c))
        h=g; g=f; f=e; e=(d+p)>>>0; d=c; c=b; b=a; a=(p+q)>>>0
      }
      H[0]+=a; H[1]+=b; H[2]+=c; H[3]+=d; H[4]+=e; H[5]+=f; H[6]+=g; H[7]+=h
    }
    const digest = new DataView(new ArrayBuffer(32))
    H.forEach((v,i) => digest.setUint32(i*4,v))
    return new Uint8Array(digest.buffer)
  }

  async function batchId(rows, sample) {
    // Match json.dumps(..., ensure_ascii=True) exactly, including spaces.
    const quote = s => JSON.stringify(s).replace(/[\x7f-\uffff]/g,
      c => '\\u' + c.charCodeAt(0).toString(16).padStart(4,'0'))
    const data = rows.map(x => '[' + cfg.columns.map(k => quote(x[k])).join(', ') + ']').join(', ')
    const bytes = encoder.encode('[' + quote(cfg.version) + ', ' + sample + ', false, [' + data + ']]')
    let digest
    try {
      if (window.crypto?.subtle) digest = new Uint8Array(await window.crypto.subtle.digest('SHA-256', bytes))
    } catch {
      // Some restricted viewers expose SubtleCrypto but deny its use.
    }
    if (!digest) digest = checksum(bytes)
    return Array.from(digest.slice(0,10), n => n.toString(16).padStart(2,'0')).join('')
  }

  // Quoted delimiters, escaped quotes, embedded newlines and CRLF are supported.
  function* records(raw, delimiter) {
    let line=1, start=1, fields=[], value='', quoted=false, closed=false
    for (let i=0; i<raw.length; i++) {
      const ch = raw[i]
      if (quoted) {
        if (ch === '"') {
          if (raw[i+1] === '"') { value+='"'; i++ }
          else { quoted=false; closed=true }
        } else {
          if (ch === '\n' || (ch === '\r' && raw[i+1] !== '\n')) line++
          value+=ch
        }
      } else if (ch === delimiter) {
        fields.push(value)
        if (fields.length >= 4) throw Error('第 '+start+' 行超过 4 列，请为带分隔符的评论加英文双引号')
        value=''; closed=false
      } else if (ch === '\r' || ch === '\n') {
        if (ch === '\r' && raw[i+1] === '\n') i++
        if (value || closed || fields.length || line === 1) yield [start, fields.concat(value)]
        line++; start=line; fields=[]; value=''; closed=false
      } else if (closed) {
        throw Error('第 '+line+' 行附近 CSV 解析失败，请检查引号')
      } else if (!value && ch === '"') {
        quoted=true
      } else {
        value+=ch
      }
      if (value.length > 131072) throw Error('第 '+line+' 行字段过长')
    }
    if (quoted) throw Error('第 '+line+' 行附近 CSV 解析失败，请检查引号')
    if (value || closed || fields.length) yield [start, fields.concat(value)]
  }

  function parse(raw, format) {
    if (typeof raw !== 'string' || encoder.encode(raw).length > 1500000)
      throw Error('每批最多 1.5 MB，请拆分后导入')
    if (!['csv','tsv'].includes(format)) throw Error('仅支持 CSV 或表格粘贴')
    const input = records(raw.replace(/^\uFEFF+/u,''), format === 'csv' ? ',' : '\t')
    const header = (input.next().value?.[1] || []).map(x => alias(cfg.headers,norm(x)))
    if (new Set(header).size !== header.length) throw Error('第 1 行表头重复，请仅保留一列')
    if (header.length !== 4 || !cfg.columns.every(x => header.includes(x)))
      throw Error('第 1 行表头需要 id、lang、text、label 各一列')
    const rows=[], seen=new Map()
    for (const [line,fields] of input) {
      const fail = msg => { throw Error('第 '+line+' 行 '+msg) }
      if (fields.length !== 4) fail('需要 4 列，实际 '+fields.length+' 列')
      if (rows.length >= cfg.maxRows) fail('超出上限，每批最多 '+cfg.maxRows+' 条记录')
      const row = {}
      header.forEach((key,i) => {
        const v = trim(fields[i])
        if (!v) fail(key+' 不能为空')
        if (/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffd]/u.test(v))
          fail(key+' 含异常字符，请检查 UTF-8 编码')
        row[key] = v
      })
      if (length(row.id) > cfg.maxId || /[\r\n\t]/.test(row.id)) fail('id 须为单行且最多 '+cfg.maxId+' 个字符')
      if (seen.has(row.id)) fail('id 与第 '+seen.get(row.id)+' 行重复')
      seen.set(row.id,line)
      if (length(row.text) > cfg.maxText) fail('text 超过 '+cfg.maxText+' 个字符')
      row.lang = alias(cfg.langAliases, norm(row.lang))
      row.label = alias(cfg.labelAliases, norm(row.label))
      if (!cfg.languages.includes(row.lang)) fail('lang 需为 zh、en 或 es')
      if (!cfg.labels.includes(row.label)) fail('label 需为 '+cfg.labels.join('、'))
      rows.push(row)
    }
    if (!rows.length) throw Error('未找到评论，请在表头后添加数据')
    return rows
  }

  function surface(source, match) {
    if (!match) return null
    const s = words(source), v = s.slice(match.index, match.index + match[0].length)
    if (norm(v) === match[0]) return v
    return s.split(' ').find(w => norm(w).includes(match[0])) || source
  }

  function route(rows, sample) {
    const clusters=new Map()
    const texts=rows.map(r=>norm(r.text))
    rows.forEach((r,i) => {
      const key=group(texts[i])
      if (!clusters.has(key)) clusters.set(key,new Map())
      const peers=clusters.get(key)
      if (!peers.has(r.label)) peers.set(r.label,[])
      peers.get(r.label).push(r.id)
    })
    return rows.map((row,i) => {
      const text=texts[i], peers=clusters.get(group(text))
      const related_ids=[]
      let related_count=0
      for (const [label,ids] of peers) {
        if (label === row.label) continue
        related_count+=ids.length
        related_ids.push(...ids.slice(0,5-related_ids.length))
      }
      const evidence={}
      for (const [label,re] of rules) {
        const m=re.exec(text)
        if (m) evidence[label]=surface(row.text,m)
      }
      const hits=Object.keys(evidence)
      const negation=surface(row.text,negative.exec(text))
      const suggestion=hits.length===1 && !negation ? hits[0] : null
      let reason
      if (related_count) reason='conflict'
      else if (hits.length>1) reason='ambiguous'
      else if (!hits.length) reason='unknown'
      else if (negation) reason='negation'
      else if (suggestion!==row.label) reason='mismatch'
      else {
        const bucket=checksum(encoder.encode(row.id)).reduce((n,b)=>(n*256+b)%100,0)
        reason=bucket<sample?'audit':'pass'
      }
      let explanation=cfg.explanations[reason]
      if (negation && (reason==='conflict' || reason==='ambiguous'))
        explanation+=' 留意否定词，排除被否认的意图。'
      return {...row,reason,evidence,suggestion,final:reason==='pass'?row.label:null,
              version:cfg.version,negation,explanation,related_ids,related_count,
              history:[],revision:0,reopened:false,escalated:false}
    })
  }

  window.portableImport=async ({raw,sample=10,format='csv',name='本地导入'})=>{
    if (typeof name!=='string' || !trim(name) || length(trim(name))>64)
      throw Error('批次名需填写 1–64 个字符')
    if (!Number.isInteger(sample) || sample<0 || sample>100)
      throw Error('抽检比例需为 0–100 的整数')
    const parsed=parse(raw,format)
    const batch=await batchId(parsed,sample)
    return {rows:route(parsed,sample),batch}
  }
})()
