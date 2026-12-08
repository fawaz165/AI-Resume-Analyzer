import test from 'node:test'
import assert from 'node:assert/strict'

import api, {
  ANALYSIS_TIMEOUT_MESSAGE,
  ANALYSIS_TIMEOUT_MS,
  DEFAULT_API_HEADERS,
  formatHistoryError,
  formatParseError,
} from '../src/services/api.js'

test('analysis timeout and ngrok browser-warning skip header are configured', () => {
  assert.equal(ANALYSIS_TIMEOUT_MS, 300000)
  assert.equal(DEFAULT_API_HEADERS['ngrok-skip-browser-warning'], 'true')
  assert.equal(api.defaults.headers['ngrok-skip-browser-warning'], 'true')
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
