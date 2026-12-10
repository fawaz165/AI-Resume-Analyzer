import axios from 'axios'

const LOCAL_DEV_HOSTNAMES = new Set(['127.0.0.1', 'localhost', '::1'])
export const AUTH_TOKEN_STORAGE_KEY = 'resumeai_auth_token'

export function resolveApiBaseUrl(
  env = import.meta.env,
  locationObj = typeof window !== 'undefined' ? window.location : undefined
) {
  const configured = (env?.VITE_API_URL || '').trim().replace(/\/+$/, '')
  if (configured) return configured
  const hostname = locationObj?.hostname || ''
  if (!locationObj || LOCAL_DEV_HOSTNAMES.has(hostname)) {
    return 'http://127.0.0.1:8000'
  }
  return ''
}

export const API_BASE_URL = resolveApiBaseUrl()
export const API_TIMEOUT_MS = 20000
export const ANALYSIS_TIMEOUT_MS = 300000
export const ANALYSIS_TIMEOUT_MESSAGE = 'AI analysis is taking longer than expected.'
export const API_UNCONFIGURED_MESSAGE =
  'Backend API URL is not configured. Set VITE_API_URL in your frontend environment.'

export const DEFAULT_API_HEADERS = {
  Accept: 'application/json',
}

let inMemoryAuthToken = null
const unauthorizedListeners = new Set()

function getStorage() {
  try {
    return typeof window !== 'undefined' && window.localStorage ? window.localStorage : null
  } catch {
    return null
  }
}

export function getAuthToken() {
  const storage = getStorage()
  if (storage) {
    try {
      return storage.getItem(AUTH_TOKEN_STORAGE_KEY) || null
    } catch {
      return inMemoryAuthToken
    }
  }
  return inMemoryAuthToken
}

export function setAuthToken(token) {
  const cleaned = typeof token === 'string' && token.trim() ? token.trim() : null
  inMemoryAuthToken = cleaned
  const storage = getStorage()
  if (storage) {
    try {
      if (cleaned) {
        storage.setItem(AUTH_TOKEN_STORAGE_KEY, cleaned)
      } else {
        storage.removeItem(AUTH_TOKEN_STORAGE_KEY)
      }
    } catch {
      // Ignore storage quota/privacy-mode errors; inMemoryAuthToken remains active.
    }
  }
}

export function clearAuthToken() {
  setAuthToken(null)
}

export function onUnauthorized(listener) {
  if (typeof listener !== 'function') return () => {}
  unauthorizedListeners.add(listener)
  return () => unauthorizedListeners.delete(listener)
}

const api = axios.create({
  baseURL: API_BASE_URL || undefined,
  timeout: API_TIMEOUT_MS,
  headers: DEFAULT_API_HEADERS,
})

api.interceptors.request.use((config) => {
  const token = getAuthToken()
  if (token) {
    config.headers = config.headers || {}
    if (!config.headers.Authorization && !config.headers.authorization) {
      config.headers.Authorization = `Bearer ${token}`
    }
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status
    const url = String(error?.config?.url || '')
    const isAuthAttempt = url.includes('/api/auth/login') || url.includes('/api/auth/register')
    if (status === 401 && !isAuthAttempt && getAuthToken()) {
      clearAuthToken()
      for (const listener of unauthorizedListeners) {
        try {
          listener(error)
        } catch {
          // Ignore listener exceptions.
        }
      }
    }
    return Promise.reject(error)
  }
)

export default api

let inFlightAnalysis = null

function ensureApiConfigured() {
  if (!API_BASE_URL) {
    throw new Error(API_UNCONFIGURED_MESSAGE)
  }
}

function extractApiDetail(error) {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail) && detail.length > 0) {
    const firstMsg = detail.find((item) => typeof item?.msg === 'string')?.msg
    if (firstMsg) return firstMsg
  }
  return null
}

export async function checkHealth() {
  ensureApiConfigured()
  try {
    const response = await api.get('/api/health')
    if (!response?.data || typeof response.data !== 'object' || typeof response.data.status !== 'string') {
      throw new Error('Unexpected health-check response from backend. Verify VITE_API_URL.')
    }
    return response.data
  } catch (error) {
    const detail = extractApiDetail(error) || error.message || 'Unable to reach the backend.'
    throw new Error(detail)
  }
}

export function formatAuthError(error, fallback = 'Authentication failed. Please try again.') {
  const detail = extractApiDetail(error)
  if (detail) return detail
  if (!error?.response) {
    return 'Unable to reach the authentication service. Check that the backend is running.'
  }
  return fallback
}

export async function registerUser({ email, password, fullName }) {
  ensureApiConfigured()
  try {
    const response = await api.post('/api/auth/register', {
      email,
      password,
      full_name: fullName || null,
    })
    const data = response?.data
    if (!data || typeof data.access_token !== 'string' || !data.user) {
      throw new Error('Unexpected response from registration service. Verify VITE_API_URL.')
    }
    setAuthToken(data.access_token)
    return data
  } catch (error) {
    if (error?.message?.startsWith('Unexpected response from')) throw error
    throw new Error(formatAuthError(error, 'Unable to create your account.'))
  }
}

export async function loginUser({ email, password }) {
  ensureApiConfigured()
  try {
    const response = await api.post('/api/auth/login', { email, password })
    const data = response?.data
    if (!data || typeof data.access_token !== 'string' || !data.user) {
      throw new Error('Unexpected response from login service. Verify VITE_API_URL.')
    }
    setAuthToken(data.access_token)
    return data
  } catch (error) {
    if (error?.message?.startsWith('Unexpected response from')) throw error
    throw new Error(formatAuthError(error, 'Unable to sign in.'))
  }
}

export async function fetchCurrentUser() {
  ensureApiConfigured()
  try {
    const response = await api.get('/api/auth/me')
    if (!response?.data || typeof response.data !== 'object' || typeof response.data.id !== 'string') {
      throw new Error('Unexpected response from session verification endpoint.')
    }
    return response.data
  } catch (error) {
    throw new Error(formatAuthError(error, 'Unable to verify your session.'))
  }
}

export function logoutUser() {
  clearAuthToken()
}

export function formatParseError(error) {
  const detail = extractApiDetail(error)
  if (detail) return detail
  if (
    error?.code === 'ECONNABORTED' ||
    (typeof error?.message === 'string' && error.message.toLowerCase().includes('timeout'))
  ) {
    return ANALYSIS_TIMEOUT_MESSAGE
  }
  if (!error?.response) {
    return 'Unable to reach the resume analysis service. Check that the backend is running.'
  }
  return 'The resume could not be analyzed. Please check the PDF and try again.'
}

export async function parseResume(file, jobDescription = '', options = {}) {
  ensureApiConfigured()
  if (inFlightAnalysis) {
    return inFlightAnalysis
  }

  const formData = new FormData()
  formData.append('file', file)
  if (typeof jobDescription === 'string' && jobDescription.trim()) {
    formData.append('job_description', jobDescription.trim())
  }

  const requestPromise = api
    .post('/api/resumes/parse', formData, {
      timeout: ANALYSIS_TIMEOUT_MS,
      signal: options?.signal,
    })
    .then((response) => {
      if (!response?.data || typeof response.data !== 'object' || typeof response.data.filename !== 'string') {
        throw new Error('Unexpected response from resume analysis server. Verify VITE_API_URL.')
      }
      return response.data
    })
    .catch((error) => {
      if (error?.message?.startsWith('Unexpected response from')) {
        throw error
      }
      throw new Error(formatParseError(error))
    })
    .finally(() => {
      inFlightAnalysis = null
    })

  inFlightAnalysis = requestPromise
  return requestPromise
}

export function formatHistoryError(error, fallback = 'Unable to load analysis history.') {
  const detail = extractApiDetail(error)
  if (detail) return detail
  if (!error?.response) {
    return 'Unable to reach the resume analysis service. Check that the backend is running.'
  }
  return fallback
}

export async function listAnalysisHistory({ limit = 50, offset = 0 } = {}) {
  ensureApiConfigured()
  try {
    const response = await api.get('/api/history', { params: { limit, offset } })
    if (!response?.data || typeof response.data !== 'object' || !Array.isArray(response.data.items)) {
      throw new Error('Unexpected response from analysis history API. Verify VITE_API_URL.')
    }
    return response.data
  } catch (error) {
    if (error?.message?.startsWith('Unexpected response from')) {
      throw error
    }
    throw new Error(formatHistoryError(error, 'Unable to load saved analysis history.'))
  }
}

export async function getAnalysisHistoryRecord(analysisId) {
  ensureApiConfigured()
  try {
    const response = await api.get(`/api/history/${encodeURIComponent(analysisId)}`)
    if (!response?.data || typeof response.data !== 'object' || typeof response.data.id !== 'string') {
      throw new Error('Unexpected response from analysis history API. Verify VITE_API_URL.')
    }
    return response.data
  } catch (error) {
    if (error?.message?.startsWith('Unexpected response from')) {
      throw error
    }
    throw new Error(formatHistoryError(error, 'Unable to open the selected analysis record.'))
  }
}

export async function deleteAnalysisHistoryRecord(analysisId) {
  ensureApiConfigured()
  try {
    const response = await api.delete(`/api/history/${encodeURIComponent(analysisId)}`)
    return response.data
  } catch (error) {
    throw new Error(formatHistoryError(error, 'Unable to delete the selected analysis record.'))
  }
}

export async function getCareerInsights({ limit = 200 } = {}) {
  ensureApiConfigured()
  try {
    const response = await api.get('/api/history/insights', { params: { limit } })
    if (
      !response?.data ||
      typeof response.data !== 'object' ||
      typeof response.data.total_analyses !== 'number'
    ) {
      throw new Error('Unexpected response from career insights API. Verify VITE_API_URL.')
    }
    return response.data
  } catch (error) {
    if (error?.message?.startsWith('Unexpected response from')) {
      throw error
    }
    throw new Error(formatHistoryError(error, 'Unable to load career insights.'))
  }
}
