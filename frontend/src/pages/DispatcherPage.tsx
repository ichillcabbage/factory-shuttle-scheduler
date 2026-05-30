import { useState, useEffect } from 'react'
import { useAuth } from '../hooks/useAuth'

const ALL_ROUTES = ['全球通','茶园','肖家河','西区','鱼嘴','木耳','汉渝','双龙','大石坝','石坪']
const WORKSHOPS = ['总装车间','涂装车间','焊接车间','电池车间','冲压车间','总装交付车间']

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
  const seen = new Set<string>()
  return text.split('、').filter(s => { if (seen.has(s)) return false; seen.add(s); return true }).join('、')
}

export default function DispatcherPage() {
  const { user, token, logout } = useAuth()
  const [tab, setTab] = useState('dashboard')
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10))
  const [dashData, setDashData] = useState<any>({})
  const [schedules, setSchedules] = useState<any>(null)
  const [reports, setReports] = useState<any[]>([])
  const [reportShift, setReportShift] = useState('白班下班')
  const [fixedVehicles, setFixedVehicles] = useState<any[]>([])
  const [message, setMessage] = useState('')
  const [mode, setMode] = useState('single')
  const [shift, setShift] = useState('白班下班')
  const [fixStart, setFixStart] = useState(new Date().toISOString().slice(0, 10))
  const [fixEnd, setFixEnd] = useState(() => {
    const d = new Date(); d.setDate(d.getDate() + 30);
    return d.toISOString().slice(0, 10)
  })

  // 手动排程表单 - 多选
  const [manualDate, setManualDate] = useState(new Date().toISOString().slice(0, 10))
  const [manualShift, setManualShift] = useState('白班下班')
  const [manualDepTime, setManualDepTime] = useState('08:00')
  const [manualRoutes, setManualRoutes] = useState<string[]>([])
  const [manualSources, setManualSources] = useState<string[]>([])
  const [manualVehicles, setManualVehicles] = useState(1)
  const [manualPassengers, setManualPassengers] = useState(0)

  // 锁定状态
  const [isLocked, setIsLocked] = useState(false)

  // 合并阈值 + 车辆详情弹窗
  const [mergeThreshold, setMergeThreshold] = useState(15)
  const [detailModal, setDetailModal] = useState<{ route: string; vehicles: number; depTime: string; source: string } | null>(null)
  const [detailData, setDetailData] = useState<any>(null)

  // 告警操作：合并/取消 + 批量清除
  const [mergeTarget, setMergeTarget] = useState<{ route: string; fromTime: string; toTime: string } | null>(null)
  const [dismissedAlerts, setDismissedAlerts] = useState<Set<string>>(new Set())

  // 生产模式：选好后点"锁定"才生效
  const [modeLocked, setModeLocked] = useState(false)
  const handleModeChange = (newMode: string) => {
    setMode(newMode)
    setModeLocked(false)  // 改了模式就解除锁定状态
  }
  const handleLockMode = async () => {
    try {
      await api('/api/dispatcher/production-mode', {
        method: 'PUT',
        body: JSON.stringify({ target_date: date, mode }),
      })
      setModeLocked(true)
      setMessage(`已锁定 ${date} 生产模式为 ${mode === 'single' ? '单班' : '双班'}，车间主管将默认使用此模式`)
    } catch { setMessage('锁定失败') }
  }
  // 加载当前日期的生产模式
  const loadProductionMode = async (d: string) => {
    try {
      const res = await api(`/api/dispatcher/production-mode?date=${d}`)
      if (res.is_set) {
        setMode(res.mode)
        setModeLocked(true)
      } else {
        setMode('single')
        setModeLocked(false)
      }
    } catch { /* 使用默认单班 */ }
  }

  const handleForceMerge = async () => {
    if (!mergeTarget) return
    await api(`/api/dispatcher/force-merge?date=${date}&shift=${encodeURIComponent(shift)}&route=${encodeURIComponent(mergeTarget.route)}&from_time=${mergeTarget.fromTime}&to_time=${mergeTarget.toTime}`, { method: 'POST' })
    setMergeTarget(null)
    loadDashboard()
    loadSchedules()
  }

  const handleCancelRoute = async (route: string, depTime: string) => {
    if (!confirm(`确定取消 ${route} 线 ${depTime} 的发车吗？将清除相关上报和排程。`)) return
    await api(`/api/dispatcher/cancel-route?date=${date}&shift=${encodeURIComponent(shift)}&route=${encodeURIComponent(route)}&dep_time=${depTime}`, { method: 'POST' })
    loadDashboard()
    loadSchedules()
  }

  const api = async (path: string, opts?: RequestInit) => {
    const res = await fetch(path, { ...opts, headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` } })
    if (res.status === 401) logout()
    return res.json()
  }

  useEffect(() => { if (tab === 'dashboard') loadDashboard(); loadProductionMode(date) }, [tab, date])
  useEffect(() => { if (tab === 'schedules') loadSchedules() }, [tab, date, shift])
  useEffect(() => { if (tab === 'reports') loadReports() }, [tab, date, reportShift])
  useEffect(() => { if (tab === 'fixed') loadFixedVehicles() }, [tab])
  useEffect(() => { checkLock() }, [tab, date, shift])


  const [subStatus, setSubStatus] = useState<any>(null)

  const checkLock = async () => {
    try {
      const d = await api(`/api/dispatcher/schedule-lock?date=${date}&shift=${encodeURIComponent(shift)}`)
      setIsLocked(d.is_locked)
    } catch { setIsLocked(false) }
  }

  const loadDashboard = async () => {
    const d = await api(`/api/dispatcher/dashboard?date=${date}&shift=${encodeURIComponent(shift)}`)
    setDashData(d)
    const s = await api(`/api/dispatcher/submission-status?date=${date}&shift=${encodeURIComponent(shift)}`)
    setSubStatus(s)
  }
  const loadSchedules = async () => { const d = await api(`/api/schedules?date=${date}&shift=${encodeURIComponent(shift)}`); setSchedules(d) }
  const loadReports = async () => {
    const d = await api(`/api/dispatcher/reports?date=${date}&shift=${encodeURIComponent(reportShift)}`)
    setReports(Array.isArray(d) ? d : [])
  }
  const deleteReport = async (id: number) => {
    if (!confirm('确定删除该条上报记录？')) return
    await api(`/api/dispatcher/reports/${id}`, { method: 'DELETE' })
    loadReports()
  }
  const clearReports = async () => {
    if (!confirm(`确定清除 ${date} ${reportShift} 的全部上报记录吗？此操作不可恢复。`)) return
    await api(`/api/dispatcher/reports?date=${date}&shift=${encodeURIComponent(reportShift)}`, { method: 'DELETE' })
    setReports([])
    loadReports()
  }
  const deleteReportRow = async (source: string, offTime: string, shiftType: string) => {
    if (!confirm(`确定删除 ${source} 在 ${shiftType} ${offTime} 的全部上报吗？`)) return
    // 找到该行的所有 report IDs 并逐个删除
    const ids = reports.filter((r: any) => r.source_name === source && r.off_duty_time === offTime && r.shift_type === shiftType).map((r: any) => r.id)
    for (const id of ids) {
      await api(`/api/dispatcher/reports/${id}`, { method: 'DELETE' })
    }
    loadReports()
  }
  const loadFixedVehicles = async () => {
    const d = await api(`/api/dispatcher/fixed-vehicles?start=${fixStart}&end=${fixEnd}`)
    setFixedVehicles(Array.isArray(d) ? d : [])
  }

  const runSchedule = async () => {
    setMessage('排程中...')
    await api(`/api/dispatcher/schedule/run?date=${date}&shift=${encodeURIComponent(shift)}&mode=${mode}&merge_minutes=${mergeThreshold}`, { method: 'POST' })
    setMessage('排程完成')
    loadSchedules()
    loadDashboard()
  }

  const submitManualSchedule = async () => {
    if (manualRoutes.length === 0) { setMessage('请选择至少一条线路'); return }
    if (manualSources.length === 0) { setMessage('请选择至少一个车间'); return }
    setMessage('创建中...')
    // 为每个 selected route × source 组合创建排程
    for (const route of manualRoutes) {
      for (const source of manualSources) {
        await api('/api/dispatcher/schedule-manual', {
          method: 'POST',
          body: JSON.stringify({
            target_date: manualDate,
            shift_type: manualShift,
            source_name: source,
            departure_time: manualDepTime,
            route: route,
            vehicle_count: manualVehicles,
            total_passengers: manualPassengers,
          })
        })
      }
    }
    setMessage(`已创建 ${manualRoutes.length * manualSources.length} 条排程`)
    loadSchedules()
  }

  const toggleRoute = (r: string) => {
    setManualRoutes(prev => prev.includes(r) ? prev.filter(x => x !== r) : [...prev, r])
  }
  const toggleSource = (s: string) => {
    setManualSources(prev => prev.includes(s) ? prev.filter(x => x !== s) : [...prev, s])
  }

  const handleLock = async () => {
    if (!confirm(`确定要锁定 ${date} ${shift} 的排程吗？将清除所有排程并阻止车间上报自动重算。`)) return
    const d = await api(`/api/dispatcher/schedule-lock?date=${date}&shift=${encodeURIComponent(shift)}`, { method: 'POST' })
    setMessage(d.message)
    setIsLocked(true)
    loadSchedules()
    loadDashboard()
  }

  const handleUnlock = async () => {
    const d = await api(`/api/dispatcher/schedule-lock?date=${date}&shift=${encodeURIComponent(shift)}`, { method: 'DELETE' })
    setMessage(d.message)
    setIsLocked(false)
    loadSchedules()
    loadDashboard()
  }

  const handleClear = async () => {
    if (!confirm(`确定要清除 ${date} ${shift} 的所有排程吗？（不锁定）`)) return
    const d = await api(`/api/dispatcher/schedules?date=${date}&shift=${encodeURIComponent(shift)}`, { method: 'DELETE' })
    setMessage(d.message)
    loadSchedules()
    loadDashboard()
  }

  // 点击车辆数 → 弹窗展示车间上报明细
  const showVehicleDetail = async (route: string, vehicles: number, depTime: string, source: string) => {
    setDetailModal({ route, vehicles, depTime, source })
    try {
      const d = await api(`/api/reports/breakdown?date=${date}&shift=${encodeURIComponent(shift)}&route=${encodeURIComponent(route)}`)
      setDetailData(d)
    } catch { setDetailData(null) }
  }

  const toggleFixedVehicle = async (id: number, cancel: boolean) => {
    await api(`/api/dispatcher/fixed-vehicles/${id}`, {
      method: 'PUT',
      body: JSON.stringify({ is_cancelled: cancel, reason: '调度员手动调整' })
    })
    loadFixedVehicles()
  }

  // 上报数据转矩阵
  const buildReportMatrix = () => {
    const rowMap = new Map<string, { source: string; offTime: string; shiftType: string; routes: Record<string, number> }>()
    reports.forEach((r: any) => {
      const key = `${r.source_name}|${r.off_duty_time}|${r.shift_type}`
      if (!rowMap.has(key)) rowMap.set(key, { source: r.source_name, offTime: r.off_duty_time, shiftType: r.shift_type, routes: {} })
      rowMap.get(key)!.routes[r.route] = r.passenger_count
    })
    return Array.from(rowMap.values())
  }

  // 排程数据转矩阵
  const buildScheduleMatrix = (shiftData: any) => {
    // API 可能返回直接矩阵对象或 {shift_name: matrix} 包装
    const data = shiftData?.rows ? shiftData : (shiftData ? Object.values(shiftData)[0] : null)
    if (!data || !data.rows) return { rows: [], totals: {} as Record<string, number> }
    const rows = data.rows.map((r: any) => ({
      depTime: r.departure_time,
      source: r.source_name,
      vehicles: r.vehicles || {},
      passengers: r.total_passengers || 0,
    }))
    const totals: Record<string, number> = {}
    ALL_ROUTES.forEach(r => { totals[r] = 0 })
    let totalPassengers = 0
    rows.forEach((row: any) => {
      Object.entries(row.vehicles).forEach(([route, v]) => { totals[route] = (totals[route] || 0) + (v as number) })
      totalPassengers += row.passengers
    })
    return { rows, totals, totalPassengers }
  }

  const navStyle = (t: string) => ({
    padding: '10px 20px', color: tab === t ? '#fff' : '#ffffffaa',
    cursor: 'pointer', background: tab === t ? '#1677ff' : 'transparent', display: 'block'
  })

  const reportRows = buildReportMatrix()

  return (
    <div className="layout">
      <div className="sidebar">
        <h2>调度员后台</h2>
        <a style={navStyle('dashboard')} onClick={() => setTab('dashboard')}>仪表盘</a>
        <a style={navStyle('schedules')} onClick={() => setTab('schedules')}>排程管理</a>
        <a style={navStyle('reports')} onClick={() => setTab('reports')}>上报查看</a>
        <a style={navStyle('manual')} onClick={() => setTab('manual')}>手动排程</a>
        <a style={navStyle('fixed')} onClick={() => setTab('fixed')}>固定车管理</a>
        <a href="#" onClick={logout} style={{ marginTop: 20, opacity: 0.6, display: 'block', padding: '10px 20px', color: '#ffffffaa' }}>退出</a>
      </div>
      <div className="main-content">
        <h2 style={{ marginBottom: 16 }}>{user?.full_name}</h2>

        {/* 锁定状态横幅 */}
        {isLocked && (
          <div className="alert" style={{ background: '#fff2f0', border: '1px solid #ff4d4f', color: '#cf1322', marginBottom: 16, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span>🔒 当前日期+班次已被锁定，车间上报不会触发自动重算。请手动管理排程。</span>
            <button className="btn btn-sm btn-primary" onClick={handleUnlock}>解锁</button>
          </div>
        )}

        {/* 日期选择 */}
        <div style={{ marginBottom: 16, display: 'flex', gap: 12, alignItems: 'flex-end' }}>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label style={{ fontSize: 12 }}>日期</label>
            <input type="date" value={date} onChange={e => setDate(e.target.value)} />
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label style={{ fontSize: 12 }}>生产模式</label>
            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <select value={mode} onChange={e => handleModeChange(e.target.value)}>
                <option value="single">单班</option>
                <option value="double">双班</option>
              </select>
              {modeLocked ? (
                <span style={{ fontSize: 11, color: '#52c41a', fontWeight: 600, whiteSpace: 'nowrap', padding: '4px 8px', background: '#f6ffed', borderRadius: 4, border: '1px solid #b7eb8f' }}>🔒 已锁定</span>
              ) : (
                <button className="btn btn-sm btn-primary" onClick={handleLockMode} style={{ fontSize: 11, whiteSpace: 'nowrap', padding: '4px 10px' }}>
                  🔒 锁定模式
                </button>
              )}
            </div>
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label style={{ fontSize: 12 }}>班次</label>
            <select value={shift} onChange={e => setShift(e.target.value)}>
              <option value="白班下班">白班下班</option>
              <option value="夜班下班">夜班下班</option>
            </select>
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            {!isLocked && (
              <button className="btn btn-danger" onClick={handleLock} style={{ fontSize: 12 }} title="清空所有排程并阻止车间上报触发重算">🔒 清空并锁定</button>
            )}
            {!isLocked && (
              <button className="btn btn-default" onClick={handleClear} style={{ fontSize: 12 }} title="仅清除排程，不锁定">🗑 清除排程</button>
            )}
          </div>
        </div>

        {/* ==================== 仪表盘 ==================== */}
        {tab === 'dashboard' && (
          <>
            <div className="stat-row">
              <div className="stat-card"><div className="num">{dashData.pending_reports || 0}</div><div className="label">待确认上报</div></div>
              <div className="stat-card"><div className="num">{dashData.total_schedules || 0}</div><div className="label">排程结果</div></div>
              <div className="stat-card"><div className="num">{dashData.total_vehicles || 0}</div><div className="label">总车辆数</div></div>
              <div className="stat-card">
                <div className="num" style={{ color: subStatus && subStatus.missing > 0 ? '#ff4d4f' : '#52c41a' }}>
                  {subStatus ? `${subStatus.submitted}/${subStatus.total}` : '-'}
                </div>
                <div className="label">车间已上报</div>
              </div>
            </div>
            {subStatus && subStatus.missing > 0 && (
              <div className="card" style={{ borderLeft: '3px solid #fa8c16' }}>
                <h3 style={{ color: '#fa8c16' }}>未上报车间（{subStatus.missing}个）</h3>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  {subStatus.workshops.filter((w: any) => !w.submitted).map((w: any) => (
                    <span key={w.workshop} className="badge badge-orange" style={{ fontSize: 13, padding: '4px 12px' }}>{w.workshop}</span>
                  ))}
                </div>
              </div>
            )}
            {subStatus && subStatus.missing === 0 && (
              <div className="alert" style={{ background: '#f6ffed', border: '1px solid #b7eb8f', color: '#52c41a' }}>
                全部 {subStatus.total} 个车间已上报完成
              </div>
            )}
            {(() => {
              if (!dashData.alerts?.length) return null
              const visibleAlerts = dashData.alerts.filter((_: any, i: number) => !dismissedAlerts.has(`alert-${i}`))
              if (!visibleAlerts.length) return null
              const visibleWarnings = visibleAlerts.filter((a: any) => a.level === 'warning').length
              const visibleInfos = visibleAlerts.filter((a: any) => a.level === 'info').length
              return (
              <div className="card" style={{ padding: '14px 18px' }}>
                <details open>
                  <summary style={{ cursor: 'pointer', fontWeight: 600, fontSize: 14, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <span>
                      ⚠️ 排程告警（{visibleAlerts.length} 条）
                      {visibleWarnings > 0 && (
                        <span style={{ color: '#fa8c16', marginLeft: 8, fontSize: 12 }}>
                          {visibleWarnings} 警告
                        </span>
                      )}
                      {visibleInfos > 0 && (
                        <span style={{ color: '#1677ff', marginLeft: 8, fontSize: 12 }}>
                          {visibleInfos} 提示
                        </span>
                      )}
                    </span>
                    <button className="btn btn-sm btn-default" style={{ fontSize: 11, padding: '2px 8px' }}
                      onClick={(e) => { e.preventDefault(); setDismissedAlerts(new Set(dashData.alerts.map((_: any, i: number) => `alert-${i}`))) }}>
                      ✕ 清除全部
                    </button>
                  </summary>
                  <table style={{ width: '100%', fontSize: 12, marginTop: 8, borderCollapse: 'collapse' }}>
                    <tbody>
                      {visibleAlerts.map((a: any, i: number) => {
                        const alertIndex = dashData.alerts.indexOf(a)
                        return (
                        <tr key={i} style={{ borderBottom: '1px solid #f0f0f0' }}>
                          <td style={{ padding: '4px 6px', width: 50 }}>
                            <span style={{
                              display: 'inline-block', padding: '1px 6px', borderRadius: 3, fontSize: 11,
                              background: a.level === 'warning' ? '#fff7e6' : a.level === 'error' ? '#fff2f0' : '#e6f7ff',
                              color: a.level === 'warning' ? '#d46b08' : a.level === 'error' ? '#cf1322' : '#1677ff',
                            }}>{a.level === 'warning' ? '⚠' : a.level === 'error' ? '✕' : 'ℹ'}</span>
                          </td>
                          <td style={{ padding: '4px 6px' }}>{a.message}</td>
                          {a.detail && <td style={{ padding: '4px 6px', color: '#999', fontSize: 11, maxWidth: 400 }}>{a.detail}</td>}
                          {a.route && a.dep_time && a.level === 'warning' ? (
                            <td style={{ padding: '4px 6px', whiteSpace: 'nowrap', textAlign: 'right' }}>
                              <button className="btn btn-sm btn-primary" style={{ fontSize: 11, padding: '2px 8px', marginRight: 4 }}
                                onClick={() => setMergeTarget({ route: a.route, fromTime: a.dep_time, toTime: a.dep_time })}>
                                合并到...
                              </button>
                              <button className="btn btn-sm btn-danger" style={{ fontSize: 11, padding: '2px 8px' }}
                                onClick={() => handleCancelRoute(a.route, a.dep_time)}>
                                取消发车
                              </button>
                            </td>
                          ) : <td />}
                        </tr>
                      )})}
                    </tbody>
                  </table>
                </details>
              </div>
            )})()}
            <div className="card">
              <h3>自动排程</h3>
              <p style={{ color: '#666', marginBottom: 12, fontSize: 13 }}>
                当前模式：<b>{mode === 'single' ? '单班' : '双班'}</b>，班次：<b>{shift}</b>，日期：<b>{date}</b>
              </p>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8 }}>
                <label style={{ fontSize: 12, whiteSpace: 'nowrap' }}>合并范围：</label>
                <input type="number" min={5} max={120} value={mergeThreshold} onChange={e => setMergeThreshold(parseInt(e.target.value) || 15)} style={{ width: 60 }} />
                <span style={{ fontSize: 12, color: '#999' }}>分钟（同线路时间差≤此值即合并）</span>
              </div>
              <button className="btn btn-primary" onClick={runSchedule} style={{ marginRight: 8 }} disabled={isLocked}>运行自动排程</button>
              {isLocked && <span style={{ color: '#999', fontSize: 12 }}>排程已锁定，请先解锁</span>}
              {message && <p style={{ marginTop: 8, color: '#52c41a' }}>{message}</p>}
            </div>
          </>
        )}

        {/* ==================== 排程管理 ==================== */}
        {tab === 'schedules' && (
          <div className="card">
            <h3>排程结果 — {date} · {shift}</h3>
            {schedules && Object.keys(schedules).length > 0 ? (
              (schedules.rows
                ? [[schedules.shift_type || shift, schedules]]
                : Object.entries(schedules) as [string, any][]
              ).map(([st, data]: [string, any]) => {
                  const { rows, totals, totalPassengers } = buildScheduleMatrix(data)
                  if (!rows.length) return null
                  const totalVehicles = Object.values(totals).reduce((s: number, v: number) => s + v, 0)
                  return (
                    <div key={st} style={{ marginBottom: 24 }}>
                      <h4 style={{ fontSize: 14, color: '#555', marginBottom: 8 }}>📋 {st}</h4>
                    <div style={{ overflowX: 'auto' }}>
                      <table style={{ minWidth: 900, fontSize: 13, borderCollapse: 'collapse' }}>
                        <thead>
                          <tr style={{ background: '#f5f5f5' }}>
                            <th style={{ ...thStyle, minWidth: 60 }}>发车时间</th>
                            <th style={{ ...thStyle, minWidth: 150, maxWidth: 300 }}>服务车间</th>
                            {ALL_ROUTES.map(r => <th key={r} style={{ ...thStyle, minWidth: 50, textAlign: 'center' }}>{r}</th>)}
                            <th style={{ ...thStyle, textAlign: 'center', minWidth: 60 }}>乘车人数</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((row: any, i: number) => (
                            <tr key={i} style={{ borderBottom: '1px solid #f0f0f0' }}>
                              <td style={{ ...tdStyle, fontWeight: 600, color: '#1677ff' }}>{row.depTime}</td>
                              <td style={{ ...tdStyle, whiteSpace: 'normal', wordBreak: 'break-all', lineHeight: 1.5, fontSize: 12 }}>{dedupSource(row.source)}</td>
                              {ALL_ROUTES.map(r => (
                                <td key={r} style={{ ...tdStyle, textAlign: 'center', fontWeight: row.vehicles[r] ? 700 : 'normal', color: row.vehicles[r] ? '#1677ff' : '#ccc', background: row.vehicles[r] ? '#e6f7ff' : 'transparent', cursor: row.vehicles[r] ? 'pointer' : 'default' }}
                                    onClick={() => row.vehicles[r] && showVehicleDetail(r, row.vehicles[r], row.depTime, row.source)}
                                    title={row.vehicles[r] ? `点击查看 ${r} 线 ${row.vehicles[r]} 辆车详情` : ''}>
                                  {row.vehicles[r] || '-'}
                                </td>
                              ))}
                              <td style={{ ...tdStyle, textAlign: 'center', fontWeight: 500, color: '#333' }}>
                                {row.passengers > 0 ? row.passengers : '-'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                        <tfoot>
                          <tr style={{ background: '#fafafa', borderTop: '2px solid #1677ff' }}>
                            <td style={{ ...tdStyle, fontWeight: 700 }}>合计</td>
                            <td style={tdStyle}>-</td>
                            {ALL_ROUTES.map(r => (
                              <td key={r} style={{ ...tdStyle, textAlign: 'center', fontWeight: 700, color: totals[r] > 0 ? '#1677ff' : '#bbb' }}>
                                {totals[r] > 0 ? totals[r] : '-'}
                              </td>
                            ))}
                            <td style={{ ...tdStyle, textAlign: 'center', fontWeight: 700, color: '#333' }}>
                              {totalPassengers > 0 ? totalPassengers : '-'}
                            </td>
                          </tr>
                        </tfoot>
                      </table>
                    </div>
                    <div style={{ marginTop: 12, fontSize: 12, color: '#666', display: 'flex', gap: 16 }}>
                      <span>📋 {rows.length} 趟</span>
                      <span>🚌 {totalVehicles} 辆车</span>
                      <span>👥 {totalPassengers} 人</span>
                    </div>
                  </div>
                )
              })
            ) : <p style={{ color: '#999' }}>暂无排程数据</p>}
          </div>
        )}

        {/* ==================== 上报查看（矩阵格式）==================== */}
        {tab === 'reports' && (
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <h3 style={{ margin: 0 }}>上报数据 — {date}</h3>
              <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label style={{ fontSize: 12 }}>班次</label>
                  <select value={reportShift} onChange={e => setReportShift(e.target.value)}>
                    <option value="白班下班">白班下班</option>
                    <option value="夜班下班">夜班下班</option>
                  </select>
                </div>
                {reportRows.length > 0 && (
                  <button className="btn btn-danger" onClick={clearReports} style={{ fontSize: 12 }}>🗑 清除全部</button>
                )}
              </div>
            </div>
            {reportRows.length > 0 ? (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ minWidth: 900, fontSize: 13, borderCollapse: 'collapse' }}>
                  <thead>
                    <tr style={{ background: '#f5f5f5' }}>
                      <th style={thStyle}>车间</th>
                      <th style={thStyle}>班次</th>
                      <th style={thStyle}>下班时间</th>
                      {ALL_ROUTES.map(r => <th key={r} style={{ ...thStyle, minWidth: 50, textAlign: 'center' }}>{r}</th>)}
                      <th style={{ ...thStyle, width: 50 }}>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reportRows.map((row: any, i: number) => (
                      <tr key={i} style={{ borderBottom: '1px solid #f0f0f0' }}>
                        <td style={{ ...tdStyle, fontWeight: 600 }}>{dedupSource(row.source)}</td>
                        <td style={tdStyle}>{row.shiftType}</td>
                        <td style={{ ...tdStyle, color: '#1677ff', fontWeight: 500 }}>{row.offTime}</td>
                        {ALL_ROUTES.map(r => (
                          <td key={r} style={{ ...tdStyle, textAlign: 'center', fontWeight: row.routes[r] ? 700 : 'normal', color: row.routes[r] ? '#1677ff' : '#ccc' }}>
                            {row.routes[r] || '-'}
                          </td>
                        ))}
                        <td style={{ ...tdStyle, textAlign: 'center' }}>
                          <button className="btn btn-sm btn-danger" onClick={() => deleteReportRow(row.source, row.offTime, row.shiftType)} style={{ fontSize: 11, padding: '2px 6px' }}>删除</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (<p style={{ color: '#999' }}>暂无上报数据</p>)}
          </div>
        )}

        {/* ==================== 手动排程 ==================== */}
        {tab === 'manual' && (
          <div className="card">
            <h3>手动排程 — 直接创建排程（无需车间上报）</h3>
            <div style={{ display: 'flex', gap: 12, marginBottom: 16, flexWrap: 'wrap', alignItems: 'flex-end' }}>
              <div className="form-group" style={{ marginBottom: 0 }}><label>日期</label><input type="date" value={manualDate} onChange={e => setManualDate(e.target.value)} /></div>
              <div className="form-group" style={{ marginBottom: 0 }}><label>班次</label><select value={manualShift} onChange={e => setManualShift(e.target.value)}><option value="白班下班">白班下班</option><option value="夜班下班">夜班下班</option></select></div>
              <div className="form-group" style={{ marginBottom: 0 }}><label>发车时间</label><input list="time-opts-dispatcher" value={manualDepTime} onChange={e => setManualDepTime(e.target.value)} style={{ width: 80 }} placeholder="HH:MM" /><datalist id="time-opts-dispatcher">{ALL_TIMES.map(t => <option key={t} value={t} />)}</datalist></div>
              <div className="form-group" style={{ marginBottom: 0 }}><label>车辆数</label><input type="number" min={1} value={manualVehicles} onChange={e => setManualVehicles(parseInt(e.target.value) || 1)} style={{ width: 60 }} /></div>
              <div className="form-group" style={{ marginBottom: 0 }}><label>乘车人数</label><input type="number" min={0} value={manualPassengers} onChange={e => setManualPassengers(parseInt(e.target.value) || 0)} style={{ width: 60 }} /></div>
            </div>

            {/* 车间多选 */}
            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: 13, fontWeight: 600, marginBottom: 4, display: 'block' }}>选择车间（可多选）</label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {WORKSHOPS.map(w => (
                  <label key={w} style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '4px 10px', border: `1px solid ${manualSources.includes(w) ? '#1677ff' : '#d9d9d9'}`, borderRadius: 4, cursor: 'pointer', background: manualSources.includes(w) ? '#e6f7ff' : '#fff', fontSize: 13 }}>
                    <input type="checkbox" checked={manualSources.includes(w)} onChange={() => toggleSource(w)} style={{ margin: 0 }} />
                    {w}
                  </label>
                ))}
                <label style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '4px 10px', border: `1px solid ${manualSources.includes('') ? '#1677ff' : '#d9d9d9'}`, borderRadius: 4, cursor: 'pointer', background: manualSources.includes('') ? '#e6f7ff' : '#fff', fontSize: 13 }}>
                  <input type="checkbox" checked={manualSources.includes('')} onChange={() => toggleSource('')} style={{ margin: 0 }} />
                  自定义 →
                </label>
              </div>
              {manualSources.includes('') && (
                <input style={{ marginTop: 8 }} placeholder="输入自定义车间名，用逗号分隔" onChange={e => {
                  const names = e.target.value.split(',').map(s => s.trim()).filter(Boolean)
                  setManualSources(prev => [...prev.filter(x => x !== ''), ...names])
                }} />
              )}
            </div>

            {/* 路线多选 */}
            <div style={{ marginBottom: 16 }}>
              <label style={{ fontSize: 13, fontWeight: 600, marginBottom: 4, display: 'block' }}>选择路线（可多选）</label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {ALL_ROUTES.map(r => (
                  <label key={r} style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '4px 10px', border: `1px solid ${manualRoutes.includes(r) ? '#52c41a' : '#d9d9d9'}`, borderRadius: 4, cursor: 'pointer', background: manualRoutes.includes(r) ? '#f6ffed' : '#fff', fontSize: 13 }}>
                    <input type="checkbox" checked={manualRoutes.includes(r)} onChange={() => toggleRoute(r)} style={{ margin: 0 }} />
                    {r}
                  </label>
                ))}
              </div>
              <div style={{ marginTop: 8, fontSize: 11, color: '#999' }}>
                将创建 {manualSources.length || 0} 个车间 × {manualRoutes.length || 0} 条路线 = <b>{manualSources.length * manualRoutes.length || 0}</b> 条排程
              </div>
            </div>

            <button className="btn btn-primary" onClick={submitManualSchedule}>创建排程</button>
            {message && <p style={{ marginTop: 8, color: '#52c41a' }}>{message}</p>}
          </div>
        )}

        {/* ==================== 固定车管理 ==================== */}
        {tab === 'fixed' && (
          <div className="card">
            <h3>17:15 固定车管理</h3>
            <div style={{ display: 'flex', gap: 12, marginBottom: 16, alignItems: 'flex-end' }}>
              <div className="form-group" style={{ marginBottom: 0 }}><label style={{ fontSize: 12 }}>开始日期</label><input type="date" value={fixStart} onChange={e => setFixStart(e.target.value)} /></div>
              <div className="form-group" style={{ marginBottom: 0 }}><label style={{ fontSize: 12 }}>结束日期</label><input type="date" value={fixEnd} onChange={e => setFixEnd(e.target.value)} /></div>
              <button className="btn btn-primary" onClick={loadFixedVehicles}>查询</button>
            </div>
            <table>
              <thead><tr><th>日期</th><th>线路</th><th>状态</th><th>节假日</th><th>操作</th></tr></thead>
              <tbody>
                {fixedVehicles.map((f: any) => (
                  <tr key={f.id}>
                    <td>{f.target_date}</td><td>{f.route}</td>
                    <td><span className={`badge ${f.is_cancelled ? 'badge-orange' : 'badge-green'}`}>{f.is_cancelled ? '已取消' : '正常'}</span></td>
                    <td>{f.is_holiday ? '是' : '否'}</td>
                    <td>
                      {f.is_cancelled
                        ? <button className="btn btn-sm btn-primary" onClick={() => toggleFixedVehicle(f.id, false)}>恢复</button>
                        : <button className="btn btn-sm btn-danger" onClick={() => toggleFixedVehicle(f.id, true)}>取消</button>
                      }
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* 车辆详情弹窗 */}
        {detailModal && (
          <div className="modal-overlay" onClick={() => setDetailModal(null)}>
            <div className="modal" onClick={e => e.stopPropagation()} style={{ minWidth: 450, maxWidth: 550 }}>
              <h3>🚌 {detailModal.route}线 · {detailModal.depTime} 发车 · {detailModal.vehicles} 辆车</h3>
              <p style={{ color: '#666', fontSize: 12, marginBottom: 4 }}>
                合并车间：<b>{dedupSource(detailModal.source)}</b> | 日期：{date} | 班次：{shift}
              </p>
              {detailData ? (
                <table style={{ width: '100%', fontSize: 13, marginTop: 8 }}>
                  <thead><tr style={{ background: '#f5f5f5' }}><th>车间</th><th style={{ textAlign: 'right' }}>上报人数</th><th>原始下班时间</th></tr></thead>
                  <tbody>
                    {(detailData.breakdown?.[detailModal.route] || []).map((item: any, i: number) => (
                      <tr key={i}>
                        <td style={{ fontWeight: 500 }}>{item.source_name}</td>
                        <td style={{ textAlign: 'right', fontWeight: 700, color: '#1677ff' }}>{item.passenger_count} 人</td>
                        <td style={{ color: '#666' }}>{item.off_duty_time}</td>
                      </tr>
                    ))}
                    {(!detailData.breakdown || !detailData.breakdown[detailModal.route]?.length) && (
                      <tr><td colSpan={3} style={{ color: '#999', textAlign: 'center', padding: 12 }}>无上报数据（可能为手动创建或固定车）</td></tr>
                    )}
                  </tbody>
                  {detailData.breakdown?.[detailModal.route]?.length > 0 && (
                    <tfoot>
                      <tr style={{ background: '#fafafa', borderTop: '1px solid #e8e8e8' }}>
                        <td style={{ fontWeight: 700 }}>合计</td>
                        <td style={{ textAlign: 'right', fontWeight: 700, color: '#1677ff' }}>
                          {detailData.breakdown[detailModal.route].reduce((s: number, i: any) => s + i.passenger_count, 0)} 人
                        </td>
                        <td></td>
                      </tr>
                    </tfoot>
                  )}
                </table>
              ) : (
                <p style={{ color: '#999', textAlign: 'center', padding: 20 }}>加载中...</p>
              )}
              <p style={{ fontSize: 11, color: '#999', marginTop: 8 }}>
                💡 多个车间的原始下班时间可能不同（系统按合并范围自动合并到 {detailModal.depTime} 发车）
              </p>
              <div style={{ marginTop: 8, textAlign: 'right' }}>
                <button className="btn btn-default" onClick={() => setDetailModal(null)}>关闭</button>
              </div>
            </div>
          </div>
        )}

        {/* 合并时间选择弹窗 */}
        {mergeTarget && (
          <div className="modal-overlay" onClick={() => setMergeTarget(null)}>
            <div className="modal" onClick={e => e.stopPropagation()} style={{ minWidth: 350 }}>
              <h3>🔀 合并发车</h3>
              <p style={{ color: '#666', fontSize: 13, marginBottom: 12 }}>
                将 <b>{mergeTarget.route}</b> 线 <b>{mergeTarget.fromTime}</b> 的上报合并到：
              </p>
              <div className="form-group">
                <label>目标发车时间</label>
                <input list="merge-times" value={mergeTarget.toTime} onChange={e => setMergeTarget({ ...mergeTarget, toTime: e.target.value })} style={{ width: 100 }} />
                <datalist id="merge-times">{ALL_TIMES.map(t => <option key={t} value={t} />)}</datalist>
              </div>
              <p style={{ fontSize: 11, color: '#999', marginBottom: 12 }}>
                选择已有排程的发车时间进行合并
              </p>
              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
                <button className="btn btn-default" onClick={() => setMergeTarget(null)}>取消</button>
                <button className="btn btn-primary" onClick={handleForceMerge}>确认合并</button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

const thStyle: React.CSSProperties = {
  padding: '8px 10px', textAlign: 'left', fontSize: 12, fontWeight: 600,
  color: '#555', borderBottom: '2px solid #e8e8e8', whiteSpace: 'nowrap',
}

const tdStyle: React.CSSProperties = {
  padding: '8px 10px', fontSize: 13, borderBottom: '1px solid #f0f0f0',
}
