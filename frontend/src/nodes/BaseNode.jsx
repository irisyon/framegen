import React, { useState, useRef, useCallback } from 'react'
import { Handle, Position } from 'reactflow'
import { getServerUrl } from '../serverConfig.js'

export const PORT_COLORS = {
  IMAGE:  '#60a5fa',
  MESH:   '#34d399',
  VIDEO:  '#f59e0b',
  HDRI:   '#a78bfa',
  LAYERS: '#f472b6',
  AUDIO:  '#e879f9',
}

const STATUS = {
  idle:    { dot: 'rgba(255,255,255,0.2)',  ring: false },
  queued:  { dot: '#f59e0b',               ring: false },
  running: { dot: '#60a5fa',               ring: true  },
  done:    { dot: '#34d399',               ring: false },
  error:   { dot: '#f87171',               ring: false },
}

// ── Drop zone for files ────────────────────────────────────────
function DropZone({ label, accept, value, onChange, dim }) {
  const [over, setOver] = useState(false)
  const inputRef = useRef()

  const onDrop = useCallback((e) => {
    e.preventDefault(); setOver(false)
    const f = e.dataTransfer.files[0]
    if (f) onChange(f)
  }, [onChange])

  const shortName = typeof value === 'string'
    ? value.split('/').pop().split('_').slice(2).join('_') || value  // strip node_id prefix
    : value?.name

  return (
    <div
      onClick={() => inputRef.current?.click()}
      onDragOver={e => { e.preventDefault(); setOver(true) }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
      style={{
        border: `1px dashed ${over ? 'rgba(255,255,255,0.35)' : 'rgba(255,255,255,0.1)'}`,
        borderRadius: 6, padding: '7px 9px', cursor: 'pointer',
        background: over ? 'rgba(255,255,255,0.04)' : 'transparent',
        transition: 'all 0.15s', minHeight: 38,
        display: 'flex', alignItems: 'center', gap: 6,
      }}
    >
      <input ref={inputRef} type="file" accept={accept} style={{ display: 'none' }}
        onChange={e => e.target.files[0] && onChange(e.target.files[0])} />
      {value ? (
        <span style={{ fontSize: 11, color: '#a1a1aa', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 210 }}>
          <span style={{ color: '#34d399', marginRight: 5 }}>✓</span>{shortName}
        </span>
      ) : (
        <span style={{ fontSize: 11, color: dim ? '#3f3f46' : '#52525b' }}>
          <span style={{ marginRight: 5, opacity: 0.5 }}>⊕</span>{label}
        </span>
      )}
    </div>
  )
}

// ── Param row helper ───────────────────────────────────────────
export function ParamRow({ label, children }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
      <div style={{ fontSize: 9, color: '#3f3f46', letterSpacing: '0.08em', fontWeight: 600 }}>{label}</div>
      {children}
    </div>
  )
}

export const inputStyle = {
  background: '#0a0a0a',
  border: '1px solid rgba(255,255,255,0.08)',
  borderRadius: 5, color: '#e4e4e7',
  fontSize: 11, padding: '4px 7px', outline: 'none', width: '100%',
  fontFamily: 'inherit',
}

export const selectStyle = { ...inputStyle, cursor: 'pointer', appearance: 'none' }

// ── BaseNode ───────────────────────────────────────────────────
export default function BaseNode({
  id,
  data,
  stageName,
  stageAccent = '#60a5fa',
  inputPorts  = [],   // [{ id, type, label, position }]  — left handles
  outputPorts = [],   // [{ id, type, label }]            — right handles
  importAccept,
  importLabel  = 'Drop file to import',
  directionAccept = '.png,.jpg,.jpeg,.webp',
  directionLabel  = 'Drop style / direction reference',
  children,
}) {
  const {
    mode = 'generate', status = 'idle',
    importFile, directionFile, output, error,
    onUpdate,
  } = data

  const upd = (patch) => onUpdate?.(id, patch)

  const uploadFile = async (file, slot) => {
    const form = new FormData()
    form.append('file', file)
    form.append('node_id', id)
    form.append('slot', slot)
    try {
      const res = await fetch(`${getServerUrl()}/api/upload`, { method: 'POST', body: form })
      const j   = await res.json()
      upd(slot === 'import' ? { importFile: j.filename } : { directionFile: j.filename })
    } catch {
      upd(slot === 'import' ? { importFile: file.name } : { directionFile: file.name })
    }
  }

  const st = STATUS[status] || STATUS.idle

  return (
    <div
      className="pipeline-node"
      style={{
        background: '#141414',
        border: `1px solid ${status === 'running' ? `${stageAccent}55` : 'rgba(255,255,255,0.08)'}`,
        borderRadius: 10, width: 290,
        boxShadow: status === 'running'
          ? `0 0 0 1px ${stageAccent}30, 0 8px 32px rgba(0,0,0,0.5)`
          : '0 4px 20px rgba(0,0,0,0.4)',
        transition: 'border 0.3s, box-shadow 0.3s',
        fontFamily: 'system-ui, sans-serif',
        overflow: 'hidden',
      }}
    >
      {/* ── Header ── */}
      <div style={{
        background: '#0f0f0f',
        borderBottom: '1px solid rgba(255,255,255,0.06)',
        padding: '9px 11px',
        display: 'flex', alignItems: 'center', gap: 7,
      }}>
        {/* Status dot */}
        <div style={{
          width: 7, height: 7, borderRadius: '50%', flexShrink: 0,
          background: st.dot,
          boxShadow: st.ring ? `0 0 8px ${st.dot}` : 'none',
          animation: st.ring ? 'spin-pulse 1.2s ease-in-out infinite' : 'none',
        }} />

        <span style={{ fontSize: 11, fontWeight: 700, color: '#fff', letterSpacing: '0.07em', flex: 1 }}>
          {stageName.toUpperCase()}
        </span>

        {/* Mode tabs */}
        <div style={{ display: 'flex', gap: 2 }}>
          {['generate', 'import', 'refine'].map(m => (
            <button key={m}
              onClick={() => upd({ mode: m })}
              style={{
                fontSize: 9, padding: '3px 7px', borderRadius: 4, border: 'none',
                cursor: 'pointer', fontWeight: mode === m ? 700 : 400,
                background: mode === m ? 'rgba(255,255,255,0.14)' : 'transparent',
                color: mode === m ? '#e4e4e7' : '#3f3f46',
                letterSpacing: '0.04em', transition: 'all 0.15s',
              }}
            >
              {m[0].toUpperCase() + m.slice(1)}
            </button>
          ))}
        </div>
      </div>

      {/* ── Input handles (left) ── */}
      {inputPorts.map((p, i) => {
        const total = inputPorts.length
        const pct   = total === 1 ? 50 : 30 + (i / (total - 1)) * 40
        return (
          <Handle key={p.id} type="target" position={Position.Left} id={p.id}
            style={{
              top: `calc(${pct}% + 50px)`,
              borderColor: PORT_COLORS[p.type] || '#fff',
              left: -6, background: '#0a0a0a',
            }}
            title={`${p.label} (${p.type})`}
          />
        )
      })}

      {/* ── Body ── */}
      <div style={{ padding: '10px 11px', display: 'flex', flexDirection: 'column', gap: 9 }}>

        {/* File import zone */}
        {(mode === 'import' || mode === 'refine') && (
          <div>
            <div style={{ fontSize: 9, color: '#3f3f46', marginBottom: 4, letterSpacing: '0.08em', fontWeight: 600 }}>
              {mode === 'refine' ? 'BASE FILE' : 'IMPORT FILE'}
            </div>
            <DropZone label={importLabel} accept={importAccept}
              value={importFile} onChange={f => uploadFile(f, 'import')} />
          </div>
        )}

        {/* Direction / reference zone */}
        {(mode === 'generate' || mode === 'refine') && (
          <div>
            <div style={{ fontSize: 9, color: '#3f3f46', marginBottom: 4, letterSpacing: '0.08em', fontWeight: 600 }}>
              DIRECTION
            </div>
            <DropZone label={directionLabel} accept={directionAccept}
              value={directionFile} onChange={f => uploadFile(f, 'direction')} dim />
          </div>
        )}

        {/* Stage-specific controls */}
        {children}

        {/* Output preview */}
        {output && (
          <div style={{ marginTop: 2 }}>
            <div style={{
              fontSize: 9, color: '#3f3f46', marginBottom: 5,
              letterSpacing: '0.08em', fontWeight: 600,
              display: 'flex', justifyContent: 'space-between', alignItems: 'center',
            }}>
              <span>OUTPUT</span>
              {output.url && (
                <a href={output.url} target="_blank" rel="noreferrer"
                  style={{ fontSize: 9, color: '#52525b', textDecoration: 'none' }}
                  onMouseEnter={e => e.target.style.color = '#a1a1aa'}
                  onMouseLeave={e => e.target.style.color = '#52525b'}
                >
                  ↗ open
                </a>
              )}
            </div>
            {output.type === 'image' && (
              <>
                <img src={output.url} alt="output" style={{
                  width: '100%', borderRadius: 6,
                  border: '1px solid rgba(255,255,255,0.08)',
                  display: 'block',
                }} />
                <div style={{ fontSize: 10, color: '#3f3f46', marginTop: 4 }}>
                  Saved to ComfyUI/output/
                </div>
              </>
            )}
            {output.type === 'mesh' && (
              <div style={{
                background: '#0a0a0a', borderRadius: 6, padding: '10px 12px',
                border: '1px solid rgba(255,255,255,0.08)',
                display: 'flex', alignItems: 'center', gap: 8,
              }}>
                <span style={{ fontSize: 16 }}>◎</span>
                <div>
                  <div style={{ fontSize: 11, color: '#34d399' }}>{output.filename}</div>
                  <div style={{ fontSize: 10, color: '#52525b' }}>Saved to ComfyUI/output/</div>
                </div>
              </div>
            )}
            {output.type === 'video' && (
              <>
                <video src={output.url} controls style={{ width: '100%', borderRadius: 6 }} />
                <div style={{ fontSize: 10, color: '#3f3f46', marginTop: 4 }}>
                  Saved to ComfyUI/output/
                </div>
              </>
            )}
            {output.type === 'hdri' && (
              <div style={{
                background: '#0a0a0a', borderRadius: 6, padding: '10px 12px',
                border: '1px solid rgba(255,255,255,0.08)',
                fontSize: 11, color: '#a78bfa',
              }}>
                ◐ {output.filename}
                <div style={{ fontSize: 10, color: '#52525b', marginTop: 3 }}>Saved to server/uploads/</div>
              </div>
            )}
            {output.type === 'audio' && (
              <>
                <audio controls src={output.url}
                  style={{ width: '100%', height: 32, borderRadius: 6 }} />
                <div style={{ fontSize: 10, color: '#3f3f46', marginTop: 4 }}>
                  Saved to server/uploads/
                </div>
              </>
            )}
          </div>
        )}

        {/* Error */}
        {status === 'error' && error && (
          <div style={{ position: 'relative' }}>
            <div
              style={{
                fontSize: 11, color: '#f87171', padding: '8px 32px 8px 8px',
                wordBreak: 'break-word', whiteSpace: 'pre-wrap',
                background: 'rgba(248,113,113,0.08)', borderRadius: 6,
                border: '1px solid rgba(248,113,113,0.2)',
                userSelect: 'text', cursor: 'text', lineHeight: 1.5,
              }}
            >
              {error}
            </div>
            <button
              onClick={() => navigator.clipboard.writeText(error)}
              title="Copy error"
              style={{
                position: 'absolute', top: 6, right: 6,
                background: 'none', border: 'none', cursor: 'pointer',
                color: '#71717a', fontSize: 11, padding: '2px 4px', lineHeight: 1,
              }}
              onMouseEnter={e => e.target.style.color = '#f87171'}
              onMouseLeave={e => e.target.style.color = '#71717a'}
            >
              ⎘
            </button>
          </div>
        )}
      </div>

      {/* ── Output handles (right) ── */}
      {outputPorts.map((p, i) => {
        const total = outputPorts.length
        const pct   = total === 1 ? 50 : 30 + (i / (total - 1)) * 40
        return (
          <Handle key={p.id} type="source" position={Position.Right} id={p.id}
            style={{
              top: `calc(${pct}% + 50px)`,
              borderColor: PORT_COLORS[p.type] || '#fff',
              right: -6, background: '#0a0a0a',
            }}
            title={`${p.label} (${p.type})`}
          />
        )
      })}
    </div>
  )
}
