import { useState, useEffect } from 'react'
import { useAuth } from '../hooks/useAuth'

const ALL_ROUTES = ['全球通','茶园','肖家河','西区','鱼嘴','木耳','汉渝','双龙','大石坝','石坪']

// 生成 5 分钟间隔的时间选项
function genTimeOptions(): string[] {
  const opts: string[] = []
  for (let h = 0; h < 24; h++) {
    for (let m = 0; m < 60; m += 5) {
      opts.push(`${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`)
    }
  }
  return opts
}
const ALL_TIMES = genTimeOptions()

function dedupSource(text: string): string {
  // "总装车间、总装车间、焊接车间" → "总装车间、焊接车间"
  const seen = new Set<string>()
  return text.split('、').filter(s => { if (seen.has(s)) return false; seen.add(s); return true }).join('、')
}

function MatrixTable({ rows, totals, totalPassengers }: {
  rows: { depTime: string; source: string; vehicles: Record<string, number>; passengers: number }[]
  totals: Record<string, number>
  totalPassengers: number
}) {
  const totalVehicles = Object.values(totals).reduce((s, v) => s + v, 0)

  return (
    <div>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ minWidth: 900, fontSize: 13, borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ background: '#f5f5f5' }}>
              <th style={thStyle}>发车时间</th>
              <th style={thStyle}>服务车间</th>
              {ALL_ROUTES.map(r => (
                <th key={r} style={{ ...thStyle, minWidth: 55, textAlign: 'center' }}>{r}</th>
              ))}
              <th style={{ ...thStyle, textAlign: 'center' }}>乘车人数</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} style={{ borderBottom: '1px solid #f0f0f0' }}>
                <td style={{ ...tdStyle, fontWeight: 600, color: '#1677ff', whiteSpace: 'nowrap' }}>
                  {row.depTime}
                </td>
                <td style={{ ...tdStyle, maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                    title={dedupSource(row.source)}>
                  {dedupSource(row.source)}
                </td>
                {ALL_ROUTES.map(r => {
                  const v = row.vehicles[r]
                  return (
                    <td key={r} style={{
                      ...tdStyle, textAlign: 'center',
                      fontWeight: v ? 700 : 'normal',
                      color: v ? '#1677ff' : '#ccc',
                      background: v ? '#e6f7ff' : 'transparent',
                    }}>
                      {v ? v : '-'}
                    </td>
                  )
                })}
                <td style={{ ...tdStyle, textAlign: 'center', color: '#666' }}>
                  {row.passengers}
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr style={{ background: '#fafafa', borderTop: '2px solid #1677ff' }}>
              <td style={{ ...tdStyle, fontWeight: 700 }}>合计</td>
              <td style={tdStyle}>-</td>
              {ALL_ROUTES.map(r => (
                <td key={r} style={{
                  ...tdStyle, textAlign: 'center', fontWeight: 700,
                  color: totals[r] > 0 ? '#1677ff' : '#bbb',
                }}>
                  {totals[r] > 0 ? totals[r] : '-'}
                </td>
              ))}
              <td style={{ ...tdStyle, textAlign: 'center', fontWeight: 700, color: '#333' }}>
                {totalPassengers}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
      <div style={{ marginTop: 16, padding: '10px 14px', background: '#fafafa', borderRadius: 8, fontSize: 13, color: '#666', display: 'flex', gap: 24, flexWrap: 'wrap' }}>
        <span>📋 {rows.length} 趟行程</span>
        <span>🚌 {totalVehicles} 辆车</span>
        <span>👥 约 {totalPassengers} 人</span>
      </div>
    </div>
  )
}

export default function SupervisorPage() {
  const { user, token, logout } = useAuth()
  const [tab, setTab] = useState<'submit' | 'history' | 'timetable'>('submit')
  const [date, setDate] = useState('')
  const [shift, setShift] = useState('白班下班')
  const [offTime, setOffTime] = useState('17:15')
  const [mode, setMode] = useState('single')
  const [counts, setCounts] = useState<Record<string, number>>({})
  const [notes, setNotes] = useState('')
  const [message, setMessage] = useState('')
  const [history, setHistory] = useState<any[]>([])
  const [preview, setPreview] = useState<any>(null)
  const [confirming, setConfirming] = useState(false)
  const [submitting, setSubmitting] = useState(false)       // 提交中状态
  const [deletingKey, setDeletingKey] = useState<string | null>(null)  // 正在删除的批次 key
  const [batches, setBatches] = useState<Record<string, { offTime: string; counts: Record<string, number>; notes: string }>>({})  // 已有申报批次
  const [editingBatchOffTime, setEditingBatchOffTime] = useState<string | null>(null)  // 当前正在编辑的批次下班时间

  // 交通车信息 tab 状态
  const [timetableShift, setTimetableShift] = useState('白班下班')
  const [scheduleData, setScheduleData] = useState<any>(null)
  const [timetableLoading, setTimetableLoading] = useState(false)

  useEffect(() => {
    const today = new Date().toISOString().slice(0, 10)
    setDate(today)
    fetchProductionMode(today)
  }, [])

  // 获取调度员设置的默认生产模式
  const fetchProductionMode = async (d: string) => {
    try {
      const res = await api(`/api/reports/production-mode?date=${d}`)
      setMode(res.mode || 'single')
    } catch { /* 默认单班 */ }
  }

  const api = async (path: string, opts?: RequestInit) => {
    const res = await fetch(path, {
      ...opts,
      headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
    })
    if (res.status === 401) logout()
    return res.json()
  }

  // 从数据库加载我的上报，按 off_duty_time 分组为"批次"
  const loadMyReports = async () => {
    const data = await api(`/api/reports/mine?date=${date}&shift=${encodeURIComponent(shift)}`)
    const list = Array.isArray(data) ? data : []
    // 按 off_duty_time 分组，每个下班时间视为一个"申报批次"
    const batchMap: Record<string, { offTime: string; counts: Record<string, number>; notes: string }> = {}
    list.forEach((r: any) => {
      const key = r.off_duty_time
      if (!batchMap[key]) {
        batchMap[key] = { offTime: key, counts: {}, notes: r.notes || '' }
      }
      batchMap[key].counts[r.route] = r.passenger_count
      if (r.notes) batchMap[key].notes = r.notes
    })
    setBatches(batchMap)
    // 如果当前编辑的批次在列表中，刷新其数据到表单
    if (editingBatchOffTime && batchMap[editingBatchOffTime]) {
      const b = batchMap[editingBatchOffTime]
      setCounts(b.counts)
      setOffTime(b.offTime)
      setNotes(b.notes)
    } else if (!editingBatchOffTime && Object.keys(batchMap).length > 0) {
      // 默认选中第一个批次
      const firstKey = Object.keys(batchMap)[0]
      const b = batchMap[firstKey]
      setCounts(b.counts)
      setOffTime(b.offTime)
      setNotes(b.notes)
      setEditingBatchOffTime(firstKey)
    }
    // 同时也更新 history（用于 histor tab）
    setHistory(list)
  }

  const loadHistory = async () => {
    const data = await api(`/api/reports/mine?date=${date}`)
    setHistory(Array.isArray(data) ? data : [])
  }

  // 车间主管删除自己某条上报（按日期+班次+下班时间）
  const deleteMyRow = async (d: string, s: string, offTime?: string) => {
    const key = `${d}|${s}${offTime ? '|' + offTime : ''}`
    if (!confirm(`确定删除 ${d} ${s}${offTime ? ' ' + offTime : ''} 的全部上报吗？将同步更新排程。`)) return
    setDeletingKey(key)
    try {
      await api(
        `/api/reports/mine?date=${d}&shift=${encodeURIComponent(s)}${offTime ? '&off_duty_time=' + encodeURIComponent(offTime) : ''}`,
        { method: 'DELETE' }
      )
      await loadHistory()
      // 同时刷新批次列表（如果在提交 tab）
      await loadMyReports()
      setMessage(`已删除 ${d} ${s}${offTime ? ' ' + offTime : ''} 的上报记录`)
    } catch (e: any) {
      setMessage(`删除失败: ${e.message || '未知错误'}`)
    } finally {
      setDeletingKey(null)
    }
  }

  // 车间主管清除全部自己的上报
  const clearAllMyReports = async () => {
    if (!confirm(`确定清除 ${date} 全部上报记录吗？（含所有班次）此操作不可恢复。`)) return
    setDeletingKey('__clear_all__')
    try {
      for (const s of ['白班下班', '夜班下班']) {
        await api(`/api/reports/mine?date=${date}&shift=${encodeURIComponent(s)}`, { method: 'DELETE' })
      }
      await loadHistory()
      await loadMyReports()
      setMessage(`已清除 ${date} 的全部上报记录`)
    } catch (e: any) {
      setMessage(`清除失败: ${e.message || '未知错误'}`)
    } finally {
      setDeletingKey(null)
    }
  }

  // 选择一个批次进行编辑
  const selectBatch = (offTime: string) => {
    const b = batches[offTime]
    if (!b) return
    setOffTime(b.offTime)
    setCounts(b.counts)
    setNotes(b.notes)
    setEditingBatchOffTime(offTime)
    setPreview(null)
    setConfirming(false)
    setMessage('')
  }

  // 新建一个空白申报批次
  const newBatch = () => {
    // 默认下班时间：如果已有批次，用最晚的 +15 分钟；否则用 17:15
    const existingTimes = Object.keys(batches).sort()
    let defaultTime = '17:15'
    if (existingTimes.length > 0) {
      const lastTime = existingTimes[existingTimes.length - 1]
      const mins = parseInt(lastTime.split(':')[0]) * 60 + parseInt(lastTime.split(':')[1]) + 15
      const h = Math.floor(mins / 60) % 24
      const m = mins % 60
      defaultTime = `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
    }
    setOffTime(defaultTime)
    setCounts({})
    setNotes('')
    setEditingBatchOffTime(null)
    setPreview(null)
    setConfirming(false)
    setMessage('')
  }

  const loadTimetable = async () => {
    setTimetableLoading(true)
    try {
      const data = await api(`/api/schedules?date=${date}&shift=${encodeURIComponent(timetableShift)}`)
      setScheduleData(data)
    } catch (e) {
      console.error(e)
    } finally {
      setTimetableLoading(false)
    }
  }

  // 将 schedules API 数据转为矩阵格式
  const buildScheduleMatrix = () => {
    if (!scheduleData) return { rows: [], totals: {}, totalPassengers: 0 }

    // API 带 shift 参数时返回直接矩阵对象，不带时返回 {shift_name: matrix} 包装
    const shiftData = scheduleData.rows ? scheduleData : (scheduleData[timetableShift] || Object.values(scheduleData)[0])
    if (!shiftData || !shiftData.rows) return { rows: [], totals: {}, totalPassengers: 0 }

    const rows = shiftData.rows.map((r: any) => ({
      depTime: r.departure_time,
      source: r.source_name,
      vehicles: r.vehicles || {},
      passengers: r.total_passengers || 0,
    }))

    const totals: Record<string, number> = {}
    let totalPassengers = 0
    ALL_ROUTES.forEach(r => { totals[r] = 0 })
    rows.forEach((row: any) => {
      Object.entries(row.vehicles).forEach(([route, v]) => {
        totals[route] = (totals[route] || 0) + (v as number)
      })
      totalPassengers += row.passengers
    })

    return { rows, totals, totalPassengers }
  }

  const handlePreview = async () => {
    const routes = ALL_ROUTES.filter(r => (counts[r] || 0) > 0).map(r => ({
      route: r, passenger_count: counts[r] || 0
    }))
    if (!routes.length) { setMessage('请至少填写一条线路的人数'); return }
    setMessage('')
    setSubmitting(true)
    try {
      const data = await api('/api/reports/preview', {
        method: 'POST',
        body: JSON.stringify({ target_date: date, shift_type: shift, off_duty_time: offTime, production_mode: mode, routes, notes })
      })
      setPreview(data)
      setConfirming(true)
    } catch (e: any) {
      setMessage(`预览失败: ${e.message || '网络错误，请重试'}`)
    } finally {
      setSubmitting(false)
    }
  }

  const handleSubmit = async () => {
    const routes = ALL_ROUTES.filter(r => (counts[r] || 0) > 0).map(r => ({
      route: r, passenger_count: counts[r] || 0
    }))
    if (!routes.length) { setMessage('请至少填写一条线路的人数'); return }
    setSubmitting(true)
    try {
      const data = await api('/api/reports/submit', {
        method: 'POST',
        body: JSON.stringify({ target_date: date, shift_type: shift, off_duty_time: offTime, production_mode: mode, routes, notes })
      })
      setMessage(data.message || '提交成功')
      setConfirming(false)
      setPreview(null)
      // 提交后刷新批次列表和编辑状态
      setEditingBatchOffTime(offTime)
      await loadHistory()
      await loadMyReports()
    } catch (e: any) {
      setMessage(`提交失败: ${e.message || '网络错误，请重试'}`)
    } finally {
      setSubmitting(false)
    }
  }

  const { rows: matrixRows, totals: matrixTotals, totalPassengers } = buildScheduleMatrix()

  return (
    <div className="layout">
      <div className="sidebar">
        <div className="sidebar-logo">
          <h2>🏭 车间主管</h2>
          <div className="subtitle">Workshop Supervisor</div>
        </div>
        <div className="sidebar-nav">
          <div className="nav-section">功能导航</div>
          <a className={tab === 'submit' ? 'active' : ''} onClick={() => { setTab('submit'); loadMyReports(); }}>📤 提交需求</a>
          <a className={tab === 'history' ? 'active' : ''} onClick={() => { setTab('history'); loadHistory(); }}>📜 上报历史</a>
          <a className={tab === 'timetable' ? 'active' : ''} onClick={() => { setTab('timetable'); loadTimetable(); }}>🚌 交通车信息</a>
        </div>
        <div className="sidebar-footer">
          <a href="#" onClick={logout}>🚪 退出登录</a>
        </div>
      </div>
      <div className="main-content">
        <h2 style={{ marginBottom: 20 }}>{user?.full_name}（{user?.workshop}）</h2>

        {/* ==================== 提交需求 ==================== */}
        {tab === 'submit' && (
          <div className="card">
            <h3>提交用车需求</h3>
            {/* ─── 顶部配置栏 ─── */}
            <div style={{ display: 'flex', gap: 12, marginBottom: 16, flexWrap: 'wrap', alignItems: 'flex-end' }}>
              <div className="form-group"><label>日期</label><input type="date" value={date} onChange={e => { setDate(e.target.value); fetchProductionMode(e.target.value) }} /></div>
              <div className="form-group"><label>班次</label><select value={shift} onChange={e => { setShift(e.target.value); setEditingBatchOffTime(null); }}>
                <option>白班下班</option>
                <option>夜班下班</option>
              </select></div>
              <div className="form-group">
                <label>模式</label>
                <span style={{ display: 'inline-block', padding: '6px 12px', background: '#f0f5ff', borderRadius: 4, fontSize: 13, color: '#1677ff', fontWeight: 600 }}>
                  {mode === 'single' ? '单班' : '双班'}
                  <span style={{ fontSize: 10, color: '#999', marginLeft: 4 }}>(调度员已设置)</span>
                </span>
              </div>
              <button className="btn btn-default" onClick={loadMyReports} style={{ fontSize: 12 }} title="从数据库同步最新上报数据">🔄 同步</button>
              <button className="btn btn-default" onClick={newBatch} style={{ fontSize: 12, background: '#f6ffed', borderColor: '#b7eb8f', color: '#52c41a' }} title="新建一个申报批次">➕ 新增批次</button>
            </div>

            {/* ─── 已有批次列表 ─── */}
            {Object.keys(batches).length > 0 && (
              <div style={{ marginBottom: 16, padding: '10px 14px', background: '#fafafa', borderRadius: 8 }}>
                <div style={{ fontSize: 12, color: '#999', marginBottom: 8, fontWeight: 600 }}>📋 已申报批次（点击编辑）</div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  {Object.entries(batches).map(([offTimeKey, batch]) => {
                    const totalPax = Object.values(batch.counts).reduce((s, v) => s + v, 0)
                    const routeSummary = Object.entries(batch.counts)
                      .filter(([, v]) => v > 0)
                      .map(([r, v]) => `${r}${v}人`)
                      .join(' ')
                    const isEditing = editingBatchOffTime === offTimeKey
                    return (
                      <div key={offTimeKey} style={{
                        padding: '6px 12px',
                        borderRadius: 6,
                        border: isEditing ? '2px solid #1677ff' : '1px solid #d9d9d9',
                        background: isEditing ? '#e6f7ff' : '#fff',
                        cursor: 'pointer',
                        fontSize: 12,
                        transition: 'all 0.2s',
                      }}>
                        <div onClick={() => selectBatch(offTimeKey)} style={{ marginBottom: 4 }}>
                          <b style={{ color: '#1677ff' }}>🕐 {offTimeKey}</b>
                          <span style={{ marginLeft: 8, color: '#666' }}>👥 {totalPax}人</span>
                          {isEditing && <span style={{ marginLeft: 6, color: '#1677ff', fontSize: 10 }}>◀ 编辑中</span>}
                        </div>
                        <div style={{ color: '#999', fontSize: 11, maxWidth: 400, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={routeSummary}>
                          {routeSummary || '未填写'}
                        </div>
                        <div style={{ marginTop: 4 }}>
                          <button
                            className="btn btn-sm btn-danger"
                            style={{ fontSize: 10, padding: '1px 6px' }}
                            disabled={deletingKey === `${date}|${shift}|${offTimeKey}`}
                            onClick={(e) => { e.stopPropagation(); deleteMyRow(date, shift, offTimeKey) }}
                          >
                            {deletingKey === `${date}|${shift}|${offTimeKey}` ? '删除中...' : '删除'}
                          </button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}

            {/* ─── 当前编辑表单 ─── */}
            <div style={{ borderTop: '1px solid #f0f0f0', paddingTop: 12 }}>
              <div style={{ display: 'flex', gap: 12, marginBottom: 12, alignItems: 'flex-end' }}>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label>下班时间</label>
                  <input
                    list="time-opts"
                    value={offTime}
                    onChange={e => setOffTime(e.target.value)}
                    style={{ width: 80 }}
                    placeholder="HH:MM"
                  />
                  <datalist id="time-opts">
                    {ALL_TIMES.map(t => <option key={t} value={t} />)}
                  </datalist>
                </div>
                {editingBatchOffTime && (
                  <span style={{ fontSize: 11, color: '#1677ff' }}>
                    📝 正在编辑 {editingBatchOffTime} 批次
                  </span>
                )}
                {!editingBatchOffTime && Object.keys(batches).length > 0 && (
                  <span style={{ fontSize: 11, color: '#52c41a' }}>
                    🆕 新建批次（与已有批次分开保存）
                  </span>
                )}
              </div>

              <h4 style={{ marginBottom: 8 }}>各线路乘车人数</h4>
              <div className="route-grid">
                {ALL_ROUTES.map(r => (
                  <div key={r}>
                    <div className="route-label">{r}</div>
                    <input type="number" min="0" value={counts[r] || ''} onChange={e => setCounts({ ...counts, [r]: parseInt(e.target.value) || 0 })} placeholder="0" />
                  </div>
                ))}
              </div>

              <div className="form-group"><label>备注</label><input value={notes} onChange={e => setNotes(e.target.value)} placeholder="选填" /></div>

              <button className="btn btn-primary" onClick={handlePreview} disabled={submitting} style={{ marginTop: 8 }}>
                {submitting ? '⏳ 加载中...' : '预览排程影响'}
              </button>
            </div>

            {/* ─── 消息区域 ─── */}
            {message && (
              <div className={`alert ${message.includes('失败') ? 'alert-error' : 'alert-success'}`} style={{ marginTop: 12 }}>
                {message}
                <button onClick={() => setMessage('')} style={{ marginLeft: 12, fontSize: 11, background: 'none', border: 'none', cursor: 'pointer', color: '#999' }}>✕</button>
              </div>
            )}
          </div>
        )}

        {/* ==================== 上报历史 ==================== */}
        {tab === 'history' && (
          <div className="card">
            <h3>上报历史</h3>
            <div style={{ display: 'flex', gap: 12, marginBottom: 12, alignItems: 'flex-end', justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', gap: 12, alignItems: 'flex-end' }}>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label style={{ fontSize: 12 }}>日期</label>
                  <input type="date" value={date} onChange={e => setDate(e.target.value)} />
                </div>
                <button className="btn btn-primary" onClick={loadHistory}>查询</button>
              </div>
              {history.length > 0 && (
                <button className="btn btn-danger" onClick={clearAllMyReports} disabled={deletingKey !== null} style={{ fontSize: 12 }}>
                  {deletingKey === '__clear_all__' ? '⏳ 清除中...' : '🗑 清除全部'}
                </button>
              )}
            </div>
            {history.length > 0 ? (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ minWidth: 800 }}>
                  <thead>
                    <tr>
                      <th>日期</th>
                      <th>班次</th>
                      <th>下班时间</th>
                      <th>模式</th>
                      {ALL_ROUTES.map(r => <th key={r} style={{ fontSize: 11 }}>{r}</th>)}
                      <th>提交时间</th>
                      <th style={{ width: 60 }}>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(() => {
                      const groups: Record<string, any[]> = {}
                      history.forEach((r: any) => {
                        const key = `${r.target_date}|${r.shift_type}|${r.off_duty_time}`
                        if (!groups[key]) groups[key] = []
                        groups[key].push(r)
                      })
                      return Object.entries(groups).map(([key, items]) => {
                        const [d, s, t] = key.split('|')
                        const routeMap: Record<string, number> = {}
                        items.forEach((it: any) => { routeMap[it.route] = it.passenger_count })
                        const delKey = `${d}|${s}|${t}`
                        const isDeleting = deletingKey === delKey
                        return (
                          <tr key={key} style={{ opacity: isDeleting ? 0.5 : 1 }}>
                            <td>{d}</td>
                            <td>{s}</td>
                            <td>{t}</td>
                            <td>{items[0].production_mode}</td>
                            {ALL_ROUTES.map(r => (
                              <td key={r} style={{ textAlign: 'center' }}>
                                {routeMap[r] ? <b>{routeMap[r]}</b> : <span style={{ color: '#ccc' }}>-</span>}
                              </td>
                            ))}
                            <td style={{ fontSize: 11, color: '#999' }}>{items[0].submitted_at?.slice(5, 16)}</td>
                            <td style={{ textAlign: 'center' }}>
                              <button
                                className="btn btn-sm btn-danger"
                                onClick={() => deleteMyRow(d, s, t)}
                                disabled={isDeleting}
                                style={{ fontSize: 11, padding: '2px 6px' }}
                              >
                                {isDeleting ? '⏳' : '删除'}
                              </button>
                            </td>
                          </tr>
                        )
                      })
                    })()}
                  </tbody>
                </table>
              </div>
            ) : (
              <p style={{ color: '#999' }}>暂无上报记录，选择日期后点击查询</p>
            )}
          </div>
        )}

        {/* ==================== 交通车信息 ==================== */}
        {tab === 'timetable' && (
          <div className="card">
            <h3>交通车排程信息</h3>
            <div style={{ display: 'flex', gap: 12, marginBottom: 16, alignItems: 'flex-end' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label>日期</label>
                <input type="date" value={date} onChange={e => setDate(e.target.value)} />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label>班次</label>
                <select value={timetableShift} onChange={e => setTimetableShift(e.target.value)}>
                  <option>白班下班</option>
                  <option>夜班下班</option>
                </select>
              </div>
              <button className="btn btn-primary" onClick={loadTimetable} disabled={timetableLoading}>
                {timetableLoading ? '查询中...' : '查询'}
              </button>
            </div>

            {timetableLoading && <p style={{ textAlign: 'center', color: '#999', padding: 24 }}>查询中...</p>}

            {!timetableLoading && matrixRows.length === 0 && (
              <div style={{ color: '#999', textAlign: 'center', padding: 40 }}>
                <p style={{ fontSize: 36, marginBottom: 8 }}>📭</p>
                <p>当前日期（{date}）{timetableShift} 暂无排程数据</p>
                <p style={{ fontSize: 12, marginTop: 4 }}>请确认：① 日期是否正确  ② 调度员是否已运行自动排程  ③ 车间是否已完成上报</p>
              </div>
            )}

            {!timetableLoading && matrixRows.length > 0 && (
              <MatrixTable rows={matrixRows} totals={matrixTotals} totalPassengers={totalPassengers} />
            )}
          </div>
        )}

        {/* 确认弹窗 */}
        {confirming && preview && (
          <div className="modal-overlay" onClick={() => setConfirming(false)}>
            <div className="modal" onClick={e => e.stopPropagation()} style={{ minWidth: 550 }}>
              <h3>确认提交？</h3>
              <p style={{ marginBottom: 12, color: '#666' }}>
                您是 <b>{user?.workshop}</b> 的 <b>{user?.full_name}</b>
              </p>

              <table style={{ marginBottom: 16, fontSize: 13 }}>
                <thead>
                  <tr><th>线路</th><th>你本次</th><th>其他车间已报</th><th>上报后合计</th></tr>
                </thead>
                <tbody>
                  {(preview.route_summary || []).filter((s: any) => s.my_count > 0 || s.others_count > 0).map((s: any) => (
                    <tr key={s.route}>
                      <td><b>{s.route}</b></td>
                      <td>{s.my_count > 0 ? s.my_count : '-'}</td>
                      <td style={{ fontSize: 11, color: '#666' }}>
                        {s.others_count > 0
                          ? `${s.others_count}人 (${s.other_sources.join('、')})`
                          : '暂无'}
                      </td>
                      <td style={{ fontWeight: 'bold', color: s.total_after >= 36 ? '#52c41a' : '#fa8c16' }}>
                        {s.total_after}人
                        {s.total_after >= 36 ? ' ✓ 满足发车门槛' : s.total_after >= 20 ? ' (夜间门槛)' : ' (不足门槛)'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {/* 排程详情：显示合并时间与车间 */}
              {preview.results && preview.results.length > 0 && (
                <div style={{ marginBottom: 12 }}>
                  <h4 style={{ fontSize: 13, marginBottom: 6 }}>📋 合并后排程预览</h4>
                  <table style={{ fontSize: 12, width: '100%', borderCollapse: 'collapse' }}>
                    <thead>
                      <tr style={{ background: '#f5f5f5' }}>
                        <th style={{ padding: '4px 8px', textAlign: 'left' }}>发车时间</th>
                        <th style={{ padding: '4px 8px', textAlign: 'left' }}>合并车间</th>
                        <th style={{ padding: '4px 8px', textAlign: 'left' }}>线路</th>
                        <th style={{ padding: '4px 8px', textAlign: 'center' }}>车辆</th>
                        <th style={{ padding: '4px 8px', textAlign: 'center' }}>人数</th>
                      </tr>
                    </thead>
                    <tbody>
                      {preview.results.map((r: any, i: number) => (
                        <tr key={i} style={{ borderBottom: '1px solid #f0f0f0' }}>
                          <td style={{ padding: '4px 8px', fontWeight: 600, color: '#1677ff' }}>{r.departure_time}</td>
                          <td style={{ padding: '4px 8px', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.source_name}>{r.source_name}</td>
                          <td style={{ padding: '4px 8px' }}>{r.route}</td>
                          <td style={{ padding: '4px 8px', textAlign: 'center', fontWeight: 700, color: '#1677ff' }}>{r.vehicle_count}</td>
                          <td style={{ padding: '4px 8px', textAlign: 'center' }}>{r.total_passengers}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <p style={{ marginBottom: 12, fontSize: 13 }}>
                预计产生 <b>{preview.estimated_trips}</b> 趟行程，共 <b>{preview.estimated_vehicles}</b> 辆车
              </p>

              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
                <button className="btn btn-default" onClick={() => setConfirming(false)} disabled={submitting}>取消</button>
                <button className="btn btn-primary" onClick={handleSubmit} disabled={submitting}>
                  {submitting ? '⏳ 提交中...' : '确认提交'}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

const thStyle: React.CSSProperties = {
  padding: '8px 10px',
  textAlign: 'left',
  fontSize: 12,
  fontWeight: 600,
  color: '#555',
  borderBottom: '2px solid #e8e8e8',
  whiteSpace: 'nowrap',
}

const tdStyle: React.CSSProperties = {
  padding: '8px 10px',
  fontSize: 13,
  borderBottom: '1px solid #f0f0f0',
}
