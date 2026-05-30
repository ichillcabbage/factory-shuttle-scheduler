import { useState } from 'react'

const ALL_ROUTES = ['全球通', '茶园', '肖家河', '西区', '鱼嘴', '木耳', '汉渝', '双龙', '大石坝', '石坪']

export default function EmployeePage() {
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10))
  const [shift, setShift] = useState('白班下班')
  const [timetable, setTimetable] = useState<any[]>([])
  const [changes, setChanges] = useState<any[]>([])
  const [loading, setLoading] = useState(false)

  const loadTimetable = async () => {
    setLoading(true)
    try {
      const [ttRes, chRes] = await Promise.all([
        fetch(`/api/employee/timetable?date=${date}&shift=${encodeURIComponent(shift)}`),
        fetch(`/api/employee/changes?limit=10`),
      ])
      const d = await ttRes.json()
      setTimetable(d.timetable || [])
      const cd = await chRes.json()
      setChanges(cd.changes || [])
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  // 将 timetable 转为矩阵格式：行 = 发车时间，列 = 线路（同发车时间多车间合并）
  const buildMatrix = () => {
    // 按 departure_time 分组，合并同时间的所有车间和线路
    const rowMap = new Map<string, { depTime: string; sources: Set<string>; vehicles: Record<string, number>; passengers: number }>()
    timetable.forEach((t: any) => {
      const key = t.departure_time
      if (!rowMap.has(key)) {
        rowMap.set(key, { depTime: t.departure_time, sources: new Set(), vehicles: {}, passengers: 0 })
      }
      const row = rowMap.get(key)!
      // 按 "、" 拆分后逐个去重，避免 "总装、焊接" 和 "总装" 变成两条
      t.source_name.split('、').forEach((s: string) => row.sources.add(s.trim()))
      row.vehicles[t.route] = Math.max(row.vehicles[t.route] || 0, t.vehicle_count)
      row.passengers += t.total_passengers
    })

    // 按发车时间排序
    const rows = Array.from(rowMap.values()).sort((a, b) => a.depTime.localeCompare(b.depTime))

    // 汇总：每列车辆数之和
    const totals: Record<string, number> = {}
    ALL_ROUTES.forEach(r => { totals[r] = 0 })
    rows.forEach(row => {
      Object.entries(row.vehicles).forEach(([route, v]) => {
        totals[route] = (totals[route] || 0) + v
      })
    })

    return { rows, totals }
  }

  const { rows, totals } = buildMatrix()
  const totalVehicles = Object.values(totals).reduce((s, v) => s + v, 0)
  const totalPassengers = rows.reduce((s, r) => s + r.passengers, 0)

  return (
    <div style={{ maxWidth: 1100, margin: '0 auto', padding: 20 }}>
      {/* 头部 */}
      <div style={{ background: 'linear-gradient(135deg, #1677ff, #0958d9)', color: '#fff', borderRadius: 12, padding: '24px 28px', marginBottom: 20 }}>
        <h1 style={{ fontSize: 22, marginBottom: 4 }}>🚌 数智工厂班车时刻表</h1>
        <p style={{ opacity: 0.85, fontSize: 13 }}>公开查询，无需登录</p>
      </div>

      {/* 查询区 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div style={{ display: 'flex', gap: 12, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label>日期</label>
            <input type="date" value={date} onChange={e => setDate(e.target.value)} />
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label>班次</label>
            <select value={shift} onChange={e => setShift(e.target.value)}>
              <option value="白班下班">白班下班</option>
              <option value="夜班下班">夜班下班</option>
            </select>
          </div>
          <button className="btn btn-primary" onClick={loadTimetable} disabled={loading}>
            {loading ? '查询中...' : '查询'}
          </button>
        </div>
      </div>

      {/* 加载中 */}
      {loading && <p style={{ textAlign: 'center', color: '#999', padding: 40 }}>查询中...</p>}

      {/* 空状态 */}
      {!loading && timetable.length === 0 && (
        <div style={{ textAlign: 'center', color: '#999', padding: 60 }}>
          <div style={{ fontSize: 48, marginBottom: 12 }}>🚌</div>
          <p>选择日期后点击「查询」查看班车信息</p>
        </div>
      )}

      {/* 结果矩阵表格 */}
      {!loading && rows.length > 0 && (
        <div className="card" style={{ padding: '20px 24px' }}>
          <h3 style={{ fontSize: 16, marginBottom: 16, color: '#333' }}>
            排程结果矩阵 · {date} · 共 {rows.length} 行
          </h3>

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
                        title={Array.from(row.sources).join('、')}>
                      {Array.from(row.sources).join('、')}
                    </td>
                    {ALL_ROUTES.map(r => {
                      const v = row.vehicles[r]
                      return (
                        <td key={r} style={{
                          ...tdStyle,
                          textAlign: 'center',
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
              {/* 汇总行 */}
              <tfoot>
                <tr style={{ background: '#fafafa', borderTop: '2px solid #1677ff' }}>
                  <td style={{ ...tdStyle, fontWeight: 700 }}>合计</td>
                  <td style={tdStyle}>-</td>
                  {ALL_ROUTES.map(r => (
                    <td key={r} style={{
                      ...tdStyle,
                      textAlign: 'center',
                      fontWeight: 700,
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

          {/* 汇总信息 */}
          <div style={{ marginTop: 16, padding: '10px 14px', background: '#fafafa', borderRadius: 8, fontSize: 13, color: '#666', display: 'flex', gap: 24, flexWrap: 'wrap' }}>
            <span>📋 {rows.length} 趟行程</span>
            <span>🚌 {totalVehicles} 辆车</span>
            <span>👥 约 {totalPassengers} 人</span>
          </div>
        </div>
      )}

      {/* 排程变动信息 */}
      {!loading && changes.length > 0 && (
        <div className="card" style={{ marginTop: 20, padding: '20px 24px' }}>
          <h3 style={{ fontSize: 16, marginBottom: 16, color: '#333' }}>
            📢 排程变动通知
          </h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {changes.map((c: any, i: number) => {
              const isNew = i === 0
              return (
                <div key={c.id} style={{
                  padding: '10px 14px',
                  background: isNew ? '#fff7e6' : '#fafafa',
                  borderLeft: `3px solid ${isNew ? '#fa8c16' : '#d9d9d9'}`,
                  borderRadius: '0 6px 6px 0',
                  fontSize: 13,
                }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 4 }}>
                    <span style={{ color: '#333' }}>{c.description}</span>
                    <span style={{ fontSize: 11, color: '#999', whiteSpace: 'nowrap' }}>{c.created_at?.slice(5, 16)}</span>
                  </div>
                  {isNew && (
                    <span style={{ fontSize: 11, color: '#fa8c16', marginTop: 2, display: 'inline-block' }}>
                      🆕 最近更新
                    </span>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      )}

      <div style={{ marginTop: 30, textAlign: 'center', fontSize: 12, color: '#ccc' }}>
        <a href="/">管理登录</a>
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
