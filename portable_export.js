/* Browser handoff, independent of network connectivity and third-party libraries.
   Keep file names, fields and eligibility in sync with delivery.py. */
;(function () {
  'use strict'
  const encoder = new TextEncoder()
  const labels = new Map(Object.entries({
    product: '商品属性', promo: '优惠', delivery: '物流', refund: '售后', other: '其他'
  }))
  const reasons = new Map(Object.entries({
    conflict: '同文异标', ambiguous: '多意图', mismatch: '标签冲突', unknown: '无规则命中',
    negation: '否定表达', audit: '一致抽检', pass: '规则通过'
  }))
  const languages = new Map([['zh','中文'], ['en','英语'], ['es','西班牙语']])

  function groupKey(input) {
    if (typeof window.portableGroupKey === 'function') return window.portableGroupKey(input)
    const text = input.normalize('NFKC').toLowerCase().replace(/ß/g, 'ss')
      .replace(/ς/g, 'σ').replace(/\s+/gu, ' ').trim()
    return text.replace(/[ !?。…~]+$/u, '') || text
  }

  function classify(rows, conflicts) {
    const ids = new Set(), groups = new Map()
    const entries = rows.map((row, i) => {
      const prefix = '第 ' + (i + 1) + ' 条记录'
      if (!row || !['id','text','lang','label','reason'].every(k =>
        typeof row[k] === 'string' && row[k].trim())) throw Error(prefix + '缺少必需字段')
      if (ids.has(row.id)) throw Error(prefix + '的 ID 重复')
      ids.add(row.id)
      if (!labels.has(row.label) || (row.final != null && row.final !== '' && !labels.has(row.final)))
        throw Error(prefix + '的标签无效')
      const key = groupKey(row.text)
      const handoff = row.escalated ? 'escalate' : row.reopened ? 'reopen' : 'review'
      if (row.final && handoff === 'review') {
        if (!groups.has(key)) groups.set(key, new Set())
        groups.get(key).add(row.final)
      }
      return {key, row, handoff}
    })
    for (const id of conflicts) {
      if (!ids.has(id)) throw Error('冲突记录已变化，请刷新批次')
    }
    for (const entry of entries) {
      const {row, key} = entry
      if (entry.handoff === 'review' && row.final &&
          (conflicts.has(row.id) || groups.get(key).size > 1)) entry.handoff = 'reconcile'
      entry.status = 'pending'
      if (!row.final || entry.handoff !== 'review') continue
      if (row.reviewed_at) entry.status = 'human'
      else if (row.reason === 'pass' && row.label === row.final) entry.status = 'auto'
    }
    return entries
  }

  function csv(fields, rows) {
    function quote(value) {
      let text = value == null ? '' : String(value)
      const clean = text.replace(/^[\s\p{Cf}\p{Cc}]+/u, '').normalize('NFKC')
      if (/^[=+\-@]/.test(clean)) text = "'" + text
      return '"' + text.replace(/"/g, '""') + '"'
    }
    const lines = [fields.map(quote).join(',')]
    for (const row of rows) lines.push(fields.map(key => quote(row[key])).join(','))
    return encoder.encode('\ufeff' + lines.join('\r\n') + '\r\n')
  }

  function jsonl(rows) {
    return encoder.encode(rows.map(row => JSON.stringify(row) + '\n').join(''))
  }

  function counts(entries) {
    const c = {total: entries.length, pending: 0, auto: 0, human: 0, changed: 0, complete: 0}
    for (const {row, status} of entries) {
      c[status]++
      if (status === 'human' && row.label !== row.final) c.changed++
    }
    c.complete = c.human + c.auto
    return c
  }

  function grouped(entries, key) {
    const map = new Map()
    for (const entry of entries) {
      const value = entry.row[key]
      if (!map.has(value)) map.set(value, [])
      map.get(value).push(entry)
    }
    return Object.fromEntries(Array.from(map, ([k, values]) => [k, counts(values)]))
  }

  function esc(value) {
    return String(value).replace(/[&<>"']/g, c => ({
      '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
    })[c])
  }

  function table(headers, rows) {
    if (!rows.length) return '<p>本批暂未记录人工改标。</p>'
    return '<div><table><thead><tr>' + headers.map(h => '<th scope="col">' + esc(h) + '</th>').join('') +
      '</tr></thead><tbody>' + rows.map(row => '<tr>' +
        row.map(v => '<td>' + esc(v) + '</td>').join('') + '</tr>').join('') + '</tbody></table></div>'
  }

  function breakdown(groups, title, names) {
    return table([title,'总量','待复核','自动通过','人工已审','人工改标','人工改标率'],
      Object.entries(groups).sort((a,b) => b[1].pending - a[1].pending)
        .map(([k,v]) => [names.get(k) || k, v.total, v.pending, v.auto, v.human, v.changed,
          v.human ? (100 * v.changed / v.human).toFixed(1) + '%' : '—']))
  }

  function report(meta, entries) {
    const c = meta.counts, h = meta.holds, changes = new Map()
    for (const {row, status} of entries) {
      if (status !== 'human' || row.label === row.final) continue
      const fields = [labels.get(row.label), labels.get(row.final), String(row.category || '未填写')]
      const key = JSON.stringify(fields)
      if (!changes.has(key)) changes.set(key, [...fields, 0])
      changes.get(key)[3]++
    }
    const status = h.reconcile ? '同文终标冲突待处理' : c.pending ? '部分完成' : '复核队列已清空'
    const metrics = [
      ['已完成 / 总量', c.complete + ' / ' + c.total],
      ['暂缓交付', c.pending], ['自动通过', c.auto], ['人工改标 / 已审', c.changed + ' / ' + c.human]
    ]
    const advice = c.pending ?
      '已排除冲突 ' + h.reconcile + ' 条、争议 ' + h.escalate + ' 条、重开 ' + h.reopen +
      ' 条及常规待审 ' + h.review + ' 条。请核对 pending.csv，解决后再导出终版。' :
      '请抽查自动通过项并确认规则版本和标签口径。'
    const html = '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">' +
      '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">' +
      '<meta name="viewport" content="width=device-width,initial-scale=1">' +
      '<title>LabelLens · 批次质检报告</title><style>' +
      'body{margin:auto;max-width:980px;padding:24px;font:15px/1.65 system-ui,sans-serif;color:#163349;overflow-wrap:anywhere}' +
      'h1{border-bottom:3px solid #168678;padding-bottom:12px;font-size:26px}h2{font-size:19px}' +
      'section{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:10px;margin-top:16px}' +
      'article{background:#eaf6f4;border-radius:8px;padding:12px}b{display:block;font-size:24px;color:#03675a}' +
      'div{overflow:auto}table{width:100%;border-collapse:collapse;min-width:550px}th{background:#f2f6f9}' +
      'td,th{border-bottom:1px solid #dde6ec;padding:8px;text-align:right}td:first-child,th:first-child{text-align:left}' +
      '@media print{body{padding:0;font-size:11px}tr{break-inside:avoid}div{overflow:visible}table{min-width:0}}' +
      '</style></head><body><small>LabelLens / ' + (meta.mode === 'final' ? '终版交付' : '进度交接') + '</small>' +
      '<h1>批次质检报告 · ' + status + '</h1><small>批次 ' + esc(meta.batch) + ' / ' +
      esc(meta.versions.join('、')) + ' / ' + esc(meta.created_utc) + '</small><section>' +
      metrics.map(([k,v]) => '<article>' + esc(k) + '<b>' + esc(v) + '</b></article>').join('') +
      '</section><p>' + advice + '</p><h2>按语言分派</h2>' + breakdown(meta.languages, '语言', languages) +
      '<h2>分流与复核</h2>' + breakdown(meta.reasons, '触发原因', reasons) +
      '<p>人工改标率仅统计可交付的人工已审记录。抽检和选择性复核结果不足以推断全量准确率。</p>' +
      '<h2>人工改标流向</h2>' + table(['原标签','终标','复核归因','件数'],
        Array.from(changes.values()).sort((a,b) => b[3]-a[3])) +
      '<h2>交付范围</h2><p>completed.jsonl 保留原文及终标，包含自动通过项。CSV 仅用于表格查看。' +
      'audit.jsonl 含原文、操作人及备注，请限制访问。</p></body></html>'
    return encoder.encode(html)
  }

  // Classic ZIP, STORED entries. CRCs and sizes are known before writing headers.
  const crcTable = Uint32Array.from({length:256}, (_, value) => {
    for (let i=0; i<8; i++) value = (value >>> 1) ^ ((value & 1) ? 0xedb88320 : 0)
    return value >>> 0
  })
  function crc32(bytes) {
    let crc = 0xffffffff
    for (const byte of bytes) crc = (crc >>> 8) ^ crcTable[(crc ^ byte) & 255]
    return (crc ^ 0xffffffff) >>> 0
  }

  function zip(files, now) {
    const parts = [], directory = []
    const date = ((now.getFullYear()-1980) << 9) | ((now.getMonth()+1) << 5) | now.getDate()
    const time = (now.getHours() << 11) | (now.getMinutes() << 5) | (now.getSeconds() >> 1)
    let offset = 0, directorySize = 0
    for (const [name, bytes] of Object.entries(files)) {
      const path = encoder.encode(name)
      const local = new DataView(new ArrayBuffer(30))
      local.setUint32(0, 0x04034b50, true)
      local.setUint16(4, 20, true)
      local.setUint16(6, 0x800, true) // UTF-8 file name
      local.setUint16(10, time, true)
      local.setUint16(12, date, true)
      local.setUint32(14, crc32(bytes), true)
      local.setUint32(18, bytes.length, true)
      local.setUint32(22, bytes.length, true)
      local.setUint16(26, path.length, true)
      parts.push(local, path, bytes)
      const central = new DataView(new ArrayBuffer(46))
      central.setUint32(0, 0x02014b50, true)
      central.setUint16(4, 20, true)
      new Uint8Array(central.buffer,6,26).set(new Uint8Array(local.buffer,4,26))
      central.setUint32(42, offset, true)
      directory.push(central, path)
      directorySize += central.byteLength + path.length
      offset += local.byteLength + path.length + bytes.length
      if (offset + directorySize > 0xffffffff) throw Error('导出数据过大，请拆分批次')
    }
    const end = new DataView(new ArrayBuffer(22))
    end.setUint32(0, 0x06054b50, true)
    end.setUint16(8, directory.length / 2, true)
    end.setUint16(10, directory.length / 2, true)
    end.setUint32(12, directorySize, true)
    end.setUint32(16, offset, true)
    return new Blob([...parts, ...directory, end], {type:'application/zip'})
  }

  async function digests(files) {
    const subtle = globalThis.crypto?.subtle
    if (!subtle) return null
    const pairs = await Promise.all(Object.entries(files).map(async ([name, bytes]) => {
      const hash = await subtle.digest('SHA-256', bytes)
      return [name, Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2,'0')).join('')]
    }))
    return Object.fromEntries(pairs)
  }

  window.portableExport = async function portableExport(state, mode) {
    if (mode !== 'progress' && mode !== 'final') throw Error('请指定导出用途')
    if (typeof state?.batch !== 'string' || !state.batch.trim()) throw Error('缺少批次 ID')
    const rows = state.rows
    if (!Array.isArray(rows) || !rows.length) throw Error('空批次无法交付')
    if (rows.length > 2000) throw Error('请拆分为每批最多 2000 条')
    const entries = classify(rows, new Set(state.conflicts || []))
    const holds = {reconcile:0, escalate:0, reopen:0, review:0}
    const pending = [], completed = []
    for (const {row, status, handoff} of entries) {
      if (status === 'pending') {
        holds[handoff]++
        pending.push({...row, handoff, stamp:row.stamp || row.reviewed_at || ''})
      } else {
        completed.push({id:row.id, lang:row.lang, text:row.text, label:row.final})
      }
    }
    if (mode === 'final' && pending.length)
      throw Error('仍有待处理样本或同文终标冲突，只能导出交接包')
    const now = new Date()
    const meta = {
      schema:'labellens-delivery/2', batch:state.batch, created_utc:now.toISOString(), mode,
      versions:Array.from(new Set(rows.map(r => String(r.version || '未记录')))).sort(),
      counts:counts(entries), languages:grouped(entries,'lang'), reasons:grouped(entries,'reason'), holds
    }
    const fields = ['id','lang','text','label']
    // Capture the entire snapshot before the first await; edits during hashing cannot mix versions.
    const files = {
      'completed.jsonl':jsonl(completed),
      'completed.csv':csv(fields, completed),
      'pending.csv':csv([...fields,'reason','suggestion','reopened','version','handoff',
                         'escalated','reviewer','category','stamp'], pending),
      'audit.jsonl':jsonl(rows),
      'report.html':report(meta,entries)
    }
    meta.sha256 = await digests(files)
    if (!meta.sha256) meta.integrity_note = '当前浏览器上下文不支持 Web Crypto，仅 ZIP CRC32 可用。'
    files['manifest.json'] = encoder.encode(JSON.stringify(meta,null,2))
    return zip(files,now)
  }
})();
