import { useEffect, useMemo, useState } from 'react'
import { AuthContext } from './authContext'
import api from '../services/api'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(() => !localStorage.getItem('receptionai_token'))

  useEffect(() => {
    if (!localStorage.getItem('receptionai_token')) {
      return
    }

    api.get('/auth/me')
      .then(({ data }) => setUser(data))
      .catch(() => {
        localStorage.removeItem('receptionai_token')
        setUser(null)
      })
      .finally(() => setReady(true))
  }, [])

  const value = useMemo(() => ({
    user,
    ready,
    async login(email, password) {
      const body = new URLSearchParams({ username: email, password })
      const { data } = await api.post('/auth/login', body, {
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      })
      localStorage.setItem('receptionai_token', data.access_token)
      setUser(data.user)
    },
    async register(values) {
      const { data } = await api.post('/auth/register', values)
      localStorage.setItem('receptionai_token', data.access_token)
      setUser(data.user)
    },
    async authenticateWithGoogle(values) {
      const { data } = await api.post('/auth/google', values)
      localStorage.setItem('receptionai_token', data.access_token)
      setUser(data.user)
    },
    logout() {
      localStorage.removeItem('receptionai_token')
      setUser(null)
    },
  }), [user, ready])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
