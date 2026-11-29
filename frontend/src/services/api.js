import axios from 'axios'

export const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')

const api = axios.create({ baseURL: API_BASE_URL, timeout: 5000, headers: { Accept: 'application/json' } })

export async function checkHealth() {
  try {
    const response = await api.get('/api/health')
    return response.data
  } catch (error) {
    const detail = error.response?.data?.detail || error.message || 'Unable to reach the backend.'
    throw new Error(detail)
  }
}
