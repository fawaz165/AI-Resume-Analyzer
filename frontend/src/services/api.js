import axios from 'axios'

export const API_BASE_URL = (import.meta.env?.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
export const ANALYSIS_TIMEOUT_MS = 300000
export const ANALYSIS_TIMEOUT_MESSAGE = 'AI analysis is taking longer than expected.'

const api = axios.create({ baseURL: API_BASE_URL, timeout: 5000, headers: { Accept: 'application/json' } })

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
