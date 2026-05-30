import { useState } from 'react'
import { useAuth } from '../hooks/useAuth'

export default function LoginPage() {
  const { login } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await login(username, password)
    } catch (err: any) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      <div className="login-box">
        {/* 品牌区 */}
        <div className="brand">
          <div className="icon">🚌</div>
          <h1>数智工厂交通车排程助手</h1>
          <p>Smart Factory Shuttle Scheduler</p>
        </div>

        {/* 表单 */}
        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>用户名</label>
            <input
              value={username}
              onChange={e => setUsername(e.target.value)}
              placeholder="输入用户名"
              autoFocus
              autoComplete="username"
            />
          </div>
          <div className="form-group">
            <label>密码</label>
            <input
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              placeholder="输入密码"
              autoComplete="current-password"
            />
          </div>

          {error && <div className="alert alert-error" style={{ marginBottom: 12 }}>{error}</div>}

          <button
            className="btn btn-primary"
            style={{ width: '100%', padding: '11px 0', fontSize: 15, fontWeight: 600 }}
            disabled={loading}
          >
            {loading ? '登录中...' : '登 录'}
          </button>
        </form>

        {/* 演示账号提示 */}
        <div className="demo-hint">
          <div style={{ marginBottom: 4 }}>
            <strong>演示账号</strong>：zongzhuang / diaodu / employee1 / driver1
          </div>
          <div>密码：<strong>123456</strong></div>
          <a href="/timetable">免登录查看班车时刻表 →</a>
        </div>
      </div>
    </div>
  )
}
