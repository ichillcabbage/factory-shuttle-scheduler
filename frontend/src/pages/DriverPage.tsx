import { useState, useEffect } from 'react'
import { useAuth } from '../hooks/useAuth'

export default function DriverPage() {
  const { user, token, logout } = useAuth()
  const [tasks, setTasks] = useState<any[]>([])

  const api = async (path: string, opts?: RequestInit) => {
    const res = await fetch(path, { ...opts, headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` } })
    if (res.status === 401) logout()
    return res.json()
  }

  const loadTasks = async () => {
    const d = await api('/api/driver/tasks')
    setTasks(d.tasks || [])
  }

  useEffect(() => { loadTasks() }, [])

  const updateTask = async (id: number, action: string) => {
    await api(`/api/driver/tasks/${id}/${action}`, { method: 'PUT' })
    loadTasks()
  }

  const statusLabel: Record<string, string> = {
    assigned: '待接受', accepted: '已接受', completed: '已完成', declined: '已拒绝'
  }
  const statusBadge: Record<string, string> = {
    assigned: 'badge-orange', accepted: 'badge-blue', completed: 'badge-green', declined: 'badge-orange'
  }

  return (
    <div className="layout">
      <div className="sidebar">
        <div className="sidebar-logo">
          <h2>🚛 司机端</h2>
          <div className="subtitle">Driver Portal</div>
        </div>
        <div className="sidebar-nav">
          <div className="nav-section">功能导航</div>
          <a className="active">📋 我的任务</a>
        </div>
        <div className="sidebar-footer">
          <a href="#" onClick={logout}>🚪 退出登录</a>
        </div>
      </div>
      <div className="main-content">
        <h2 style={{ marginBottom: 20 }}>{user?.full_name} — 任务列表</h2>
        <button className="btn btn-default" onClick={loadTasks} style={{ marginBottom: 16 }}>刷新</button>

        {tasks.length === 0 && <p style={{ color: '#999' }}>暂无分配任务</p>}

        {tasks.map((t: any) => (
          <div key={t.task_id} className="card" style={{ maxWidth: 500 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <b>{t.schedule?.departure_time} — {t.schedule?.route}线</b>
              <span className={`badge ${statusBadge[t.status] || 'badge-orange'}`}>{statusLabel[t.status] || t.status}</span>
            </div>
            <p style={{ color: '#666', fontSize: 13, marginBottom: 4 }}>
              日期: {t.schedule?.target_date} | 班次: {t.schedule?.shift_type} | 第{t.vehicle_seq}辆车
            </p>
            <div style={{ marginTop: 12, display: 'flex', gap: 8 }}>
              {t.status === 'assigned' && (
                <>
                  <button className="btn btn-primary btn-sm" onClick={() => updateTask(t.task_id, 'accept')}>接受</button>
                  <button className="btn btn-danger btn-sm" onClick={() => updateTask(t.task_id, 'decline')}>拒绝</button>
                </>
              )}
              {t.status === 'accepted' && (
                <button className="btn btn-primary btn-sm" onClick={() => updateTask(t.task_id, 'complete')}>完成</button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
