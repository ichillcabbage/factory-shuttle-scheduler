import { Routes, Route, useLocation } from 'react-router-dom'
import { AuthProvider, useAuth } from './hooks/useAuth'
import LoginPage from './pages/LoginPage'
import SupervisorPage from './pages/SupervisorPage'
import DispatcherPage from './pages/DispatcherPage'
import EmployeePage from './pages/EmployeePage'
import DriverPage from './pages/DriverPage'

function AppRoutes() {
  const { user } = useAuth()
  const loc = useLocation()

  // 员工免登录访问 /timetable
  if (loc.pathname === '/timetable') {
    return <EmployeePage />
  }

  if (!user) return <LoginPage />

  const roles: Record<string, () => JSX.Element> = {
    workshop_admin: SupervisorPage,
    functional_contact: SupervisorPage,
    dispatcher: DispatcherPage,
    employee: EmployeePage,
    driver: DriverPage,
  }
  const Page = roles[user.role]
  return Page ? <Page /> : <LoginPage />
}

export default function App() {
  return (
    <AuthProvider>
      <AppRoutes />
    </AuthProvider>
  )
}
