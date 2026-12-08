import axios from 'axios'

export const API_BASE_URL = (import.meta.env?.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
export const ANALYSIS_TIMEOUT_MS = 300000
export const ANALYSIS_TIMEOUT_MESSAGE = 'AI analysis is taking longer than expected.'

export const DEFAULT_API_HEADERS = {
  Accept: 'application/json',
  'ngrok-skip-browser-warning': 'true',
}

const api = axios.create({ baseURL: API_BASE_URL, timeout: 10000, headers: DEFAULT_API_HEADERS })

export default api

let inFlightAnalysis = null

export async function checkHealth() {
  try {
    const response = await api.get('/api/health')
    return response.data
  } catch (error) {
    const detail = error.response?.data?.detail || error.message || 'Unable to reach the backend.'
    throw new Error(detail)
  }
}

export function formatParseError(error) {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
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
    .then((response) => response.data)
    .catch((error) => {
      throw new Error(formatParseError(error))
    })
    .finally(() => {
      inFlightAnalysis = null
    })

  inFlightAnalysis = requestPromise
  return requestPromise
}

export function formatHistoryError(error, fallback = 'Unable to load analysis history.') {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (!error?.response) {
    return 'Unable to reach the resume analysis service. Check that the backend is running.'
  }
  return fallback
}

export async function listAnalysisHistory({ limit = 50, offset = 0 } = {}) {
  try {
    const response = await api.get('/api/history', { params: { limit, offset } })
    return response.data
  } catch (error) {
    throw new Error(formatHistoryError(error, 'Unable to load saved analysis history.'))
  }
}

export async function getAnalysisHistoryRecord(analysisId) {
  try {
    const response = await api.get(`/api/history/${encodeURIComponent(analysisId)}`)
    return response.data
  } catch (error) {
    throw new Error(formatHistoryError(error, 'Unable to open the selected analysis record.'))
  }
}

export async function deleteAnalysisHistoryRecord(analysisId) {
  try {
    const response = await api.delete(`/api/history/${encodeURIComponent(analysisId)}`)
    return response.data
  } catch (error) {
    throw new Error(formatHistoryError(error, 'Unable to delete the selected analysis record.'))
  }
}

export async function getCareerInsights({ limit = 200 } = {}) {
  try {
    const response = await api.get('/api/history/insights', { params: { limit } })
    return response.data
  } catch (error) {
    throw new Error(formatHistoryError(error, 'Unable to load career insights.'))
  }
}
