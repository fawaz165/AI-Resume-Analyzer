import { useRef, useState } from 'react'
import { FileText, FileUp, RotateCcw, Trash2, UploadCloud } from 'lucide-react'

const MAX_SIZE = 5 * 1024 * 1024
const formatSize = (size) => size < 1024 * 1024 ? `${(size / 1024).toFixed(0)} KB` : `${(size / 1024 / 1024).toFixed(2)} MB`

export default function ResumeUpload({ file, onChange }) {
  const inputRef = useRef(null)
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState('')

  function acceptFile(candidate) {
    setError('')
    if (!candidate) return
    const hasPdfExtension = candidate.name.toLowerCase().endsWith('.pdf')
    if (!hasPdfExtension || (candidate.type && candidate.type !== 'application/pdf')) { setError('Please choose a PDF file.'); return }
    if (candidate.size > MAX_SIZE) { setError('Your PDF must be 5 MB or smaller.'); return }
    if (candidate.size === 0) { setError('This file is empty. Choose another PDF.'); return }
    onChange(candidate)
  }

  return <div className="upload-area-wrap">
    {file ? <div className="file-selected"><div className="file-icon"><FileText size={21} /></div><div className="file-details"><strong title={file.name}>{file.name}</strong><span>PDF document · {formatSize(file.size)}</span></div><div className="file-check"><FileUp size={15} /></div><div className="file-actions"><button type="button" className="icon-button" aria-label="Replace resume" title="Replace resume" onClick={() => inputRef.current?.click()}><RotateCcw size={16} /></button><button type="button" className="icon-button remove-file" aria-label="Remove resume" title="Remove resume" onClick={() => { onChange(null); setError('') }}><Trash2 size={16} /></button></div></div> : <button type="button" className={`dropzone ${dragging ? 'dropzone-dragging' : ''}`} onClick={() => inputRef.current?.click()} onDragOver={(event) => { event.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)} onDrop={(event) => { event.preventDefault(); setDragging(false); acceptFile(event.dataTransfer.files?.[0]) }}>
      <div className="upload-icon"><UploadCloud size={23} /></div><strong>Drop your resume here</strong><span>or <em>browse files</em> from your device</span><small>PDF only <i /> MAX 5 MB</small>
    </button>}
    <input ref={inputRef} className="visually-hidden" type="file" accept="application/pdf,.pdf" onChange={(event) => { acceptFile(event.target.files?.[0]); event.target.value = '' }} />
    {error && <p className="field-error" role="alert">{error}</p>}
  </div>
}
