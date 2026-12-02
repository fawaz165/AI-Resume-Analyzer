import axios from 'axios'

export const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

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

export async function parseResume(file, jobDescription = '') {
  const formData = new FormData()
  formData.append('file', file)
  if (typeof jobDescription === 'string' && jobDescription.trim()) {
    formData.append('job_description', jobDescription.trim())
  }

  try {
    const response = await api.post('/api/resumes/parse', formData, { timeout: 60000 })
    return response.data
  } catch (error) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string' && detail.trim()) throw new Error(detail)
    if (error.code === 'ECONNABORTED') throw new Error('PDF parsing took too long. Please try again with a smaller file.')
    if (!error.response) throw new Error('Unable to reach the resume parsing service. Check that the backend is running.')
    throw new Error('The resume could not be parsed. Please check the PDF and try again.')
  }
}
