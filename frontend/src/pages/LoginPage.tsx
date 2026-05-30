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
    <div className="login-box">
      <h1>数智工厂交通车排程助手</h1>
      <form onSubmit={handleSubmit}>
        <div className="form-group">
          <label>用户名</label>
          <input value={username} onChange={e => setUsername(e.target.value)} placeholder="输入用户名" autoFocus />
        </div>
        <div className="form-group">
          <label>密码</label>
          <input type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="输入密码" />
        </div>
        {error && <div className="alert alert-error">{error}</div>}
        <button className="btn btn-primary" style={{ width: '100%' }} disabled={loading}>
          {loading ? '登录中...' : '登录'}
        </button>
      </form>
      <div style={{ marginTop: 16, fontSize: 12, color: '#999', textAlign: 'center' }}>
        演示账号: zongzhuang / diaodu / employee1 / driver1 密码: 123456
        <br /><br />
        <a href="/timetable" style={{ fontSize: 14 }}>免登录查看班车时刻表 →</a>
      </div>
    </div>
  )
}
