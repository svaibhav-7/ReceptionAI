import axios from 'axios'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000',
  timeout: 45000,
})

api.interceptors.request.use((config) => {
  const isPlatformAdminRequest = config.url?.startsWith('/platform-admin')
  const token = localStorage.getItem(
    isPlatformAdminRequest ? 'receptionai_platform_admin_token' : 'receptionai_token',
  )
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

export function getErrorMessage(error) {
  if (error.code === 'ERR_NETWORK') {
    return 'Cannot reach the ReceptionAI API. Check that the deployed API is available and VITE_API_URL points to its HTTPS URL.'
  }
  const detail = error.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((item) => item.msg).join(', ')
  return error.message || 'Something went wrong. Please try again.'
}

export default api
