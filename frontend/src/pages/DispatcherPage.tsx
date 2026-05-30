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

  // 批量设置生产模式
  const [batchModeExpanded, setBatchModeExpanded] = useState(false)
  const [batchModeStart, setBatchModeStart] = useState(new Date().toISOString().slice(0, 10))
  const [batchModeEnd, setBatchModeEnd] = useState(() => {
    const d = new Date(); d.setDate(d.getDate() + 14); return d.toISOString().slice(0, 10)
  })
  const [batchMode, setBatchMode] = useState('single')

  // 批量删除上报
  const [batchDelExpanded, setBatchDelExpanded] = useState(false)
  const [batchDelStart, setBatchDelStart] = useState(new Date().toISOString().slice(0, 10))
  const [batchDelEnd, setBatchDelEnd] = useState(new Date().toISOString().slice(0, 10))
  const [batchDelShifts, setBatchDelShifts] = useState<string[]>(['白班下班', '夜班下班'])

  // 排程变动日志
  const [scheduleLogs, setScheduleLogs] = useState<any[]>([])
  const [logsExpanded, setLogsExpanded] = useState(false)
  const [logsDate, setLogsDate] = useState(new Date().toISOString().slice(0, 10))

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
  // 批量设置生产模式
  const handleBatchLockMode = async () => {
    // 生成日期列表
    const dates: string[] = []
    const cur = new Date(batchModeStart)
    const end = new Date(batchModeEnd)
    while (cur <= end) {
      dates.push(cur.toISOString().slice(0, 10))
      cur.setDate(cur.getDate() + 1)
    }
    if (!confirm(`确定批量设置 ${dates.length} 天 (${batchModeStart} ~ ${batchModeEnd}) 为${batchMode === 'single' ? '单班' : '双班'}模式吗？`)) return
    try {
      const res = await api('/api/dispatcher/production-mode/batch', {
        method: 'PUT',
        body: JSON.stringify({ dates, mode: batchMode }),
      })
      setMessage(res.message)
      setBatchModeExpanded(false)
      loadProductionMode(date)
    } catch { setMessage('批量设置失败') }
  }

  // 批量删除上报
  const handleBatchDeleteReports = async () => {
    const dates: string[] = []
    const cur = new Date(batchDelStart)
    const end = new Date(batchDelEnd)
    while (cur <= end) {
      dates.push(cur.toISOString().slice(0, 10))
      cur.setDate(cur.getDate() + 1)
    }
    const shiftLabel = batchDelShifts.join('、')
    if (!confirm(`确定删除 ${dates.length} 天 × ${batchDelShifts.length} 班次（${shiftLabel}）的全部上报吗？\n共 ${dates.length * batchDelShifts.length} 个日期班次组合，删除后将自动重算排程。此操作不可恢复！`)) return
    try {
      const params = `dates=${encodeURIComponent(dates.join(','))}&shifts=${encodeURIComponent(batchDelShifts.join(','))}`
      const res = await api(`/api/dispatcher/reports/batch?${params}`, { method: 'DELETE' })
      setMessage(res.message)
      setBatchDelExpanded(false)
      loadReports()
      loadDashboard()
    } catch { setMessage('批量删除失败') }
  }

  // 加载排程变动日志
  const loadScheduleLogs = async () => {
    try {
      const d = await api(`/api/dispatcher/schedule-logs?date=${logsDate}&limit=50`)
      setScheduleLogs(Array.isArray(d.logs) ? d.logs : [])
    } catch { setScheduleLogs([]) }
  }

  // 批量删除排程变动日志
  const handleBatchDeleteLogs = async () => {
    if (!confirm(`确定删除 ${logsDate} 的全部排程变动记录吗？此操作不可恢复。`)) return
    try {
      const res = await api(`/api/dispatcher/schedule-logs?dates=${encodeURIComponent(logsDate)}`, { method: 'DELETE' })
      setMessage(res.message)
      setScheduleLogs([])
    } catch { setMessage('删除失败') }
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

  const reportRows = buildReportMatrix()

  return (
    <div className="layout">
      <div className="sidebar">
        <div className="sidebar-logo">
          <h2>🚌 调度员后台</h2>
          <div className="subtitle">Dispatcher Console</div>
        </div>
        <div className="sidebar-nav">
          <div className="nav-section">功能导航</div>
          <a className={tab === 'dashboard' ? 'active' : ''} onClick={() => setTab('dashboard')}>📊 仪表盘</a>
          <a className={tab === 'schedules' ? 'active' : ''} onClick={() => setTab('schedules')}>📋 排程管理</a>
          <a className={tab === 'reports' ? 'active' : ''} onClick={() => setTab('reports')}>📝 上报查看</a>
          <a className={tab === 'manual' ? 'active' : ''} onClick={() => setTab('manual')}>🔧 手动排程</a>
          <a className={tab === 'fixed' ? 'active' : ''} onClick={() => setTab('fixed')}>📌 固定车管理</a>
        </div>
        <div className="sidebar-footer">
          <a href="#" onClick={logout}>🚪 退出登录</a>
        </div>
      </div>
      <div className="main-content">
        <h2 style={{ marginBottom: 16 }}>{user?.full_name}</h2>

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
        </div>

        {/* 批量设置生产模式（展开式） */}
        {tab === 'dashboard' && (
          <div className="card" style={{ marginBottom: 16, padding: batchModeExpanded ? '16px 20px' : '10px 20px', background: '#fafafa' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }}
                 onClick={() => setBatchModeExpanded(!batchModeExpanded)}>
              <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--color-text-secondary)' }}>
                📅 批量设置生产模式 {batchModeExpanded ? '▾' : '▸'}
              </span>
              <span style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>一次设好多天，不用逐天操作</span>
            </div>
            {batchModeExpanded && (
              <div onClick={e => e.stopPropagation()} style={{ marginTop: 12, display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label style={{ fontSize: 11 }}>开始日期</label>
                  <input type="date" value={batchModeStart} onChange={e => setBatchModeStart(e.target.value)} style={{ minWidth: 130 }} />
                </div>
                <span style={{ color: 'var(--color-text-muted)', paddingBottom: 6 }}>→</span>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label style={{ fontSize: 11 }}>结束日期</label>
                  <input type="date" value={batchModeEnd} onChange={e => setBatchModeEnd(e.target.value)} style={{ minWidth: 130 }} />
                </div>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label style={{ fontSize: 11 }}>模式</label>
                  <select value={batchMode} onChange={e => setBatchMode(e.target.value)}>
                    <option value="single">单班</option>
                    <option value="double">双班</option>
                  </select>
                </div>
                <button className="btn btn-primary btn-sm" onClick={handleBatchLockMode}>
                  🔒 批量锁定
                </button>
                <span style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>
                  {(() => {
                    const s = new Date(batchModeStart); const e = new Date(batchModeEnd)
                    const days = Math.max(1, Math.ceil((e.getTime() - s.getTime()) / 86400000) + 1)
                    return `共 ${days} 天`
                  })()}
                </span>
              </div>
            )}
          </div>
        )}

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
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 12, flexWrap: 'wrap', gap: 8 }}>
              <h3 style={{ margin: 0 }}>排程结果 — {date} · {shift}</h3>
              <div style={{ display: 'flex', gap: 6 }}>
                {!isLocked && (
                  <button className="btn btn-default" onClick={handleClear} style={{ fontSize: 12 }} title="仅清除排程，不锁定">🗑 清除排程</button>
                )}
                {!isLocked && (
                  <button className="btn btn-danger" onClick={handleLock} style={{ fontSize: 12 }} title="清空所有排程并阻止车间上报触发重算">🔒 清空并锁定</button>
                )}
                {isLocked && (
                  <button className="btn btn-sm btn-primary" onClick={handleUnlock}>🔓 解锁排程</button>
                )}
              </div>
            </div>

            {/* 锁定状态横幅 */}
            {isLocked && (
              <div className="alert" style={{ background: '#fff2f0', border: '1px solid #ff4d4f', color: '#cf1322', marginBottom: 14 }}>
                🔒 当前日期+班次已被锁定，车间上报不会触发自动重算。请手动管理排程。
              </div>
            )}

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

            {/* 排程变动记录（可展开） */}
            <div style={{ marginTop: 20, borderTop: '1px solid var(--color-border)', paddingTop: 16 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer', marginBottom: logsExpanded ? 12 : 0 }}
                   onClick={() => { if (!logsExpanded) { loadScheduleLogs(); } setLogsExpanded(!logsExpanded); }}>
                <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--color-text-secondary)' }}>
                  📢 排程变动记录 {logsExpanded ? '▾' : '▸'}
                </span>
                {!logsExpanded && <span style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>点击展开查看和批量删除</span>}
              </div>
              {logsExpanded && (
                <div>
                  <div style={{ display: 'flex', gap: 8, marginBottom: 12, alignItems: 'flex-end', flexWrap: 'wrap' }}>
                    <div className="form-group" style={{ marginBottom: 0 }}>
                      <label style={{ fontSize: 11 }}>日期</label>
                      <input type="date" value={logsDate} onChange={e => setLogsDate(e.target.value)} />
                    </div>
                    <button className="btn btn-sm btn-primary" onClick={loadScheduleLogs}>🔍 查询</button>
                    {scheduleLogs.length > 0 && (
                      <button className="btn btn-sm btn-danger" onClick={handleBatchDeleteLogs}>🗑 删除当天全部</button>
                    )}
                  </div>
                  {scheduleLogs.length > 0 ? (
                    <div style={{ maxHeight: 350, overflowY: 'auto', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }}>
                      <table style={{ fontSize: 12, marginBottom: 0 }}>
                        <thead>
                          <tr>
                            <th style={{ width: 140 }}>时间</th>
                            <th style={{ width: 120 }}>操作类型</th>
                            <th>描述</th>
                          </tr>
                        </thead>
                        <tbody>
                          {scheduleLogs.map((log: any) => (
                            <tr key={log.id}>
                              <td style={{ fontSize: 11, color: 'var(--color-text-muted)', whiteSpace: 'nowrap' }}>{log.created_at?.slice(5, 16)}</td>
                              <td>
                                <span className="badge" style={{
                                  fontSize: 10, padding: '1px 6px',
                                  background: log.action.includes('delete') || log.action.includes('clear') ? 'var(--color-danger-light)' :
                                              log.action.includes('lock') ? 'var(--color-warning-light)' :
                                              'var(--color-primary-light)',
                                  color: log.action.includes('delete') || log.action.includes('clear') ? 'var(--color-danger)' :
                                         log.action.includes('lock') ? 'var(--color-warning)' :
                                         'var(--color-primary)',
                                }}>{log.action}</span>
                              </td>
                              <td style={{ fontSize: 12 }}>{log.description}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <p style={{ color: 'var(--color-text-muted)', fontSize: 12, textAlign: 'center', padding: 16 }}>
                      点击「查询」加载变动记录
                    </p>
                  )}
                </div>
              )}
            </div>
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

            {/* 批量删除上报（展开式） */}
            <div style={{ marginBottom: 14, background: '#fef2f2', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-danger-border)' }}>
              <div style={{ padding: '8px 14px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }}
                   onClick={() => setBatchDelExpanded(!batchDelExpanded)}>
                <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--color-danger)' }}>
                  🗑 批量删除上报 {batchDelExpanded ? '▾' : '▸'}
                </span>
                <span style={{ fontSize: 11, color: '#991b1b' }}>跨天+跨班次一键清除</span>
              </div>
              {batchDelExpanded && (
                <div onClick={e => e.stopPropagation()} style={{ padding: '10px 14px', display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap', borderTop: '1px solid var(--color-danger-border)' }}>
                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label style={{ fontSize: 11 }}>开始日期</label>
                    <input type="date" value={batchDelStart} onChange={e => setBatchDelStart(e.target.value)} style={{ minWidth: 130 }} />
                  </div>
                  <span style={{ color: 'var(--color-text-muted)', paddingBottom: 6 }}>→</span>
                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label style={{ fontSize: 11 }}>结束日期</label>
                    <input type="date" value={batchDelEnd} onChange={e => setBatchDelEnd(e.target.value)} style={{ minWidth: 130 }} />
                  </div>
                  <div className="form-group" style={{ marginBottom: 0 }}>
                    <label style={{ fontSize: 11 }}>班次</label>
                    <div style={{ display: 'flex', gap: 6 }}>
                      {['白班下班', '夜班下班'].map(s => (
                        <label key={s} style={{ display: 'flex', alignItems: 'center', gap: 3, fontSize: 12, cursor: 'pointer' }}>
                          <input type="checkbox" checked={batchDelShifts.includes(s)}
                            onChange={() => setBatchDelShifts(prev => prev.includes(s) ? prev.filter(x => x !== s) : [...prev, s])} />
                          {s}
                        </label>
                      ))}
                    </div>
                  </div>
                  <button className="btn btn-danger btn-sm" onClick={handleBatchDeleteReports} disabled={batchDelShifts.length === 0}>
                    ⚠ 批量删除
                  </button>
                  <span style={{ fontSize: 11, color: 'var(--color-text-muted)' }}>
                    {(() => {
                      const s = new Date(batchDelStart); const e = new Date(batchDelEnd)
                      const days = Math.max(1, Math.ceil((e.getTime() - s.getTime()) / 86400000) + 1)
                      return `${days}天 × ${batchDelShifts.length}班次`
                    })()}
                  </span>
                </div>
              )}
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
        {tab === 'fixed' && (() => {
          // 构建路线×日期矩阵
          const ROUTES_1715 = ['茶园','大石坝','西区','双龙','木耳','石坪']
          const matrix: Record<string, Record<string, any>> = {}
          const dateSet = new Set<string>()
          fixedVehicles.forEach((f: any) => {
            if (!matrix[f.route]) matrix[f.route] = {}
            matrix[f.route][f.target_date] = f
            dateSet.add(f.target_date)
          })
          const uniqueDates = Array.from(dateSet).sort()

          const quickRange = (days: number) => {
            const s = new Date().toISOString().slice(0, 10)
            const e = new Date()
            e.setDate(e.getDate() + days)
            setFixStart(s)
            setFixEnd(e.toISOString().slice(0, 10))
          }

          // 统计概览
          const totalCells = fixedVehicles.length
          const cancelledCells = fixedVehicles.filter((f: any) => f.is_cancelled).length

          return (
          <div className="card">
            <h3>数智工厂固定车管理</h3>
            <p style={{ color: 'var(--color-text-secondary)', fontSize: 13, marginBottom: 12 }}>
              固定车仅限<b>白班下班 17:15</b>，覆盖 6 条线路。点击格子切换<b>正常</b>/<b>取消</b>状态。
              {totalCells > 0 && (
                <span style={{ marginLeft: 16 }}>
                  📊 共 {totalCells} 个班次，正常 <b style={{ color: 'var(--color-success)' }}>{totalCells - cancelledCells}</b>，取消 <b style={{ color: 'var(--color-warning)' }}>{cancelledCells}</b>
                </span>
              )}
            </p>

            {/* 日期范围选择 */}
            <div style={{ display: 'flex', gap: 10, marginBottom: 18, alignItems: 'flex-end', flexWrap: 'wrap' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label style={{ fontSize: 12 }}>日期范围</label>
                <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                  <input type="date" value={fixStart} onChange={e => setFixStart(e.target.value)} style={{ minWidth: 130 }} />
                  <span style={{ color: 'var(--color-text-muted)' }}>→</span>
                  <input type="date" value={fixEnd} onChange={e => setFixEnd(e.target.value)} style={{ minWidth: 130 }} />
                </div>
              </div>
              <button className="btn btn-primary" onClick={loadFixedVehicles} style={{ fontSize: 13 }}>🔍 查询</button>
              <span style={{ fontSize: 11, color: 'var(--color-text-muted)', marginLeft: 4 }}>快捷：</span>
              {[7, 14, 30].map(n => (
                <button key={n} className="btn btn-sm btn-default" style={{ fontSize: 11 }}
                  onClick={() => { quickRange(n); setTimeout(loadFixedVehicles, 50) }}>
                  {n}天
                </button>
              ))}
            </div>

            {/* 图例 */}
            <div style={{ display: 'flex', gap: 16, marginBottom: 14, fontSize: 12, color: 'var(--color-text-secondary)' }}>
              <span><span style={{ display: 'inline-block', padding: '3px 12px', borderRadius: 'var(--radius-full)', fontSize: 11, fontWeight: 700, background: '#dcfce7', color: '#16a34a', border: '2px solid #86efac' }}>✓ 正常</span> 按时发车</span>
              <span><span style={{ display: 'inline-block', padding: '3px 12px', borderRadius: 'var(--radius-full)', fontSize: 11, fontWeight: 700, background: '#fee2e2', color: '#dc2626', border: '2px solid #fca5a5', textDecoration: 'line-through' }}>✕ 取消</span> 不发车</span>
              <span style={{ color: 'var(--color-text-muted)' }}>点击格子切换状态</span>
            </div>

            {/* 矩阵表格 */}
            {uniqueDates.length > 0 ? (
              <div style={{ overflowX: 'auto', borderRadius: 'var(--radius-md)', border: '1px solid var(--color-border)' }}>
                <table style={{ minWidth: Math.max(600, uniqueDates.length * 85), fontSize: 12, borderCollapse: 'collapse', marginBottom: 0 }}>
                  <thead>
                    <tr>
                      <th style={{
                        position: 'sticky', left: 0, zIndex: 11,
                        background: '#f1f5f9', minWidth: 70,
                        textAlign: 'center', fontWeight: 700, fontSize: 12,
                        borderRight: '2px solid var(--color-border)',
                      }}>线路</th>
                      {uniqueDates.map(d => {
                        const isWeekend = new Date(d).getDay() % 6 === 0
                        return (
                          <th key={d} style={{
                            textAlign: 'center', minWidth: 80, fontSize: 11, fontWeight: 600,
                            background: isWeekend ? '#fefce8' : '#f8fafc',
                            color: isWeekend ? '#a16207' : 'var(--color-text-secondary)',
                          }}>
                            <div>{d.slice(5)}</div>
                            <div style={{ fontSize: 10, fontWeight: 400, opacity: 0.7 }}>
                              {['日','一','二','三','四','五','六'][new Date(d).getDay()]}
                            </div>
                          </th>
                        )
                      })}
                    </tr>
                  </thead>
                  <tbody>
                    {ROUTES_1715.map((route, ri) => {
                      const rowTotal = uniqueDates.filter(d => matrix[route]?.[d]).length
                      const rowCancelled = uniqueDates.filter(d => matrix[route]?.[d]?.is_cancelled).length
                      return (
                      <tr key={route} style={{ background: ri % 2 === 0 ? '#fff' : '#fafafa' }}>
                        <td style={{
                          position: 'sticky', left: 0, zIndex: 5,
                          background: ri % 2 === 0 ? '#fff' : '#fafafa',
                          fontWeight: 700, fontSize: 13, textAlign: 'center',
                          borderRight: '2px solid var(--color-border)',
                          padding: '10px 10px',
                        }}>
                          <div>{route}</div>
                          <div style={{ fontSize: 10, fontWeight: 400, color: 'var(--color-text-muted)', marginTop: 2 }}>
                            {rowTotal - rowCancelled}/{rowTotal} 正常
                          </div>
                        </td>
                        {uniqueDates.map(date => {
                          const record = matrix[route]?.[date]
                          if (!record) {
                            return <td key={date} style={{ textAlign: 'center', padding: '10px 4px' }}>
                              <span style={{ color: 'var(--color-text-placeholder)', fontSize: 14 }}>·</span>
                            </td>
                          }
                          const cancelled = record.is_cancelled
                          return (
                            <td key={date} style={{ textAlign: 'center', padding: '6px 4px', cursor: 'pointer' }}
                                onClick={() => toggleFixedVehicle(record.id, !cancelled)}
                                title={`${route} ${date}: ${cancelled ? '已取消' : '正常'} — 点击切换`}>
                              <span style={{
                                display: 'inline-block', padding: '3px 10px', borderRadius: 'var(--radius-full)',
                                fontSize: 11, fontWeight: 700, cursor: 'pointer', minWidth: 44,
                                transition: 'all var(--transition-fast)',
                                ...(cancelled ? {
                                  background: '#fee2e2',
                                  color: '#dc2626',
                                  border: '2px solid #fca5a5',
                                  textDecoration: 'line-through',
                                } : {
                                  background: '#dcfce7',
                                  color: '#16a34a',
                                  border: '2px solid #86efac',
                                  boxShadow: '0 1px 3px rgba(22,163,74,0.15)',
                                }),
                              }}>
                                {cancelled ? '✕ 取消' : '✓ 正常'}
                              </span>
                            </td>
                          )
                        })}
                      </tr>
                    )})}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty-state">
                <div className="icon">📅</div>
                <p>选择日期范围后点击「查询」</p>
                <p className="hint">快捷选择 7天 / 14天 / 30天 按钮快速定位</p>
              </div>
            )}
          </div>
        )})()}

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
