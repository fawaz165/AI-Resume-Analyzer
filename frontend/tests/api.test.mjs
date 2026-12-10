import test from 'node:test'
import assert from 'node:assert/strict'

import api, {
  ANALYSIS_TIMEOUT_MESSAGE,
  ANALYSIS_TIMEOUT_MS,
  API_TIMEOUT_MS,
  DEFAULT_API_HEADERS,
  checkHealth,
  clearAuthToken,
  fetchCurrentUser,
  formatAuthError,
  formatHistoryError,
  formatParseError,
  getAuthToken,
  getCareerInsights,
  listAnalysisHistory,
  loginUser,
  logoutUser,
  onUnauthorized,
  registerUser,
  resolveApiBaseUrl,
  setAuthToken,
} from '../src/services/api.js'

test('analysis and API timeouts use clean JSON headers without ngrok headers', () => {
  assert.equal(ANALYSIS_TIMEOUT_MS, 300000)
  assert.equal(API_TIMEOUT_MS, 20000)
  assert.equal(DEFAULT_API_HEADERS.Accept, 'application/json')
  assert.equal('ngrok-skip-browser-warning' in DEFAULT_API_HEADERS, false)
  assert.equal('ngrok-skip-browser-warning' in api.defaults.headers, false)
})

test('resolveApiBaseUrl uses VITE_API_URL in production and never falls back to localhost on public origins', () => {
  assert.equal(
    resolveApiBaseUrl(
      { VITE_API_URL: 'https://resumeai-api.onrender.com/' },
      { hostname: 'ai-resume-analyzer-puce-omega-38.vercel.app' }
    ),
    'https://resumeai-api.onrender.com'
  )
  assert.equal(
    resolveApiBaseUrl(
      { VITE_API_URL: '' },
      { hostname: 'ai-resume-analyzer-puce-omega-38.vercel.app' }
    ),
    ''
  )
  assert.equal(
    resolveApiBaseUrl({}, { hostname: 'localhost' }),
    'http://127.0.0.1:8000'
  )
  assert.equal(
    resolveApiBaseUrl({}, { hostname: '127.0.0.1' }),
    'http://127.0.0.1:8000'
  )
})

test('formatParseError returns clear AI analysis timeout message on timeout', () => {
  assert.equal(
    formatParseError({ code: 'ECONNABORTED', message: 'timeout of 300000ms exceeded' }),
    ANALYSIS_TIMEOUT_MESSAGE
  )
  assert.equal(ANALYSIS_TIMEOUT_MESSAGE, 'AI analysis is taking longer than expected.')
  assert.equal(
    formatParseError({ response: { data: { detail: 'Corrupted PDF' } } }),
    'Corrupted PDF'
  )
  assert.equal(
    formatParseError({ message: 'Network Error' }),
    'Unable to reach the resume analysis service. Check that the backend is running.'
  )
})

test('formatHistoryError extracts server detail and handles offline errors', () => {
  assert.equal(
    formatHistoryError({ response: { data: { detail: 'Analysis record not found.' } } }),
    'Analysis record not found.'
  )
  assert.equal(
    formatHistoryError({ message: 'Network Error' }),
    'Unable to reach the resume analysis service. Check that the backend is running.'
  )
})

test('listAnalysisHistory and getCareerInsights refresh cleanly and reject invalid non-JSON payloads', async () => {
  const originalGet = api.get
  try {
    let historyCalls = 0
    api.get = async (path) => {
      if (path === '/api/history') {
        historyCalls += 1
        return {
          data: {
            items: [{ id: `rec-${historyCalls}`, filename: 'cv.pdf' }],
            total: historyCalls,
          },
        }
      }
      if (path === '/api/history/insights') {
        return {
          data: {
            total_analyses: 0,
            averages: { overall_score: { value: null, count: 0 } },
            categories: [],
            recurring_missing_skills: [],
            trend: [],
          },
        }
      }
      if (path === '/api/health') {
        return { data: { status: 'healthy', history_enabled: true } }
      }
      throw new Error(`Unexpected path: ${path}`)
    }

    const first = await listAnalysisHistory()
    const refreshed = await listAnalysisHistory()
    assert.equal(first.total, 1)
    assert.equal(refreshed.total, 2)
    assert.equal((await getCareerInsights()).total_analyses, 0)
    assert.equal((await checkHealth()).status, 'healthy')

    // If a misconfigured proxy or static host returns HTML instead of JSON, surface a clear error.
    api.get = async () => ({ data: '<!doctype html><html></html>' })
    await assert.rejects(() => listAnalysisHistory(), /Verify VITE_API_URL/)
    await assert.rejects(() => getCareerInsights(), /Verify VITE_API_URL/)
    await assert.rejects(() => checkHealth(), /Verify VITE_API_URL/)
  } finally {
    api.get = originalGet
  }
})

test('auth helpers manage bearer tokens, register/login/logout, and format errors', async () => {
  const originalPost = api.post
  const originalGet = api.get
  try {
    clearAuthToken()
    assert.equal(getAuthToken(), null)

    api.post = async (path, body) => {
      if (path === '/api/auth/register' || path === '/api/auth/login') {
        return {
          data: {
            access_token: `tok-${body.email}`,
            token_type: 'bearer',
            expires_in: 3600,
            user: { id: 'u1', email: body.email, full_name: body.full_name || null, created_at: '2026-12-10T00:00:00Z' },
          },
        }
      }
      throw new Error(`Unexpected path: ${path}`)
    }
    api.get = async (path) => {
      if (path === '/api/auth/me') {
        return { data: { id: 'u1', email: 'a@example.com', full_name: 'Alice', created_at: '2026-12-10T00:00:00Z' } }
      }
      throw new Error(`Unexpected path: ${path}`)
    }

    const reg = await registerUser({ email: 'a@example.com', password: 'Password123!', fullName: 'Alice' })
    assert.equal(reg.user.id, 'u1')
    assert.equal(getAuthToken(), 'tok-a@example.com')

    const me = await fetchCurrentUser()
    assert.equal(me.email, 'a@example.com')

    logoutUser()
    assert.equal(getAuthToken(), null)

    const logged = await loginUser({ email: 'a@example.com', password: 'Password123!' })
    assert.equal(logged.access_token, 'tok-a@example.com')
    assert.equal(getAuthToken(), 'tok-a@example.com')

    setAuthToken('manual-token')
    assert.equal(getAuthToken(), 'manual-token')

    let notified = 0
    const unsub = onUnauthorized(() => {
      notified += 1
    })
    assert.equal(typeof unsub, 'function')
    unsub()

    assert.equal(
      formatAuthError({ response: { data: { detail: 'Invalid email or password.' } } }),
      'Invalid email or password.'
    )
    assert.equal(
      formatAuthError({ response: { data: { detail: [{ msg: 'Field required' }] } } }),
      'Field required'
    )
    assert.equal(notified, 0)
  } finally {
    clearAuthToken()
    api.post = originalPost
    api.get = originalGet
  }
})
