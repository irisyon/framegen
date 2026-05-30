import React from 'react'
import BaseNode, { ParamRow, inputStyle, selectStyle } from './BaseNode.jsx'

const MODELS = [
  { v: 'mm_sd_v15_v2.ckpt',           l: 'AnimateDiff v2',   d: 'Most stable motion. Best default for general animation.' },
  { v: 'mm_sdxl_v10_beta.ckpt',       l: 'AnimateDiff SDXL', d: 'Higher-res output. Needs more VRAM.' },
  { v: 'stabilityai/stable-video-diffusion-img2vid', l: 'SVD img2vid', d: 'Smoothest motion from a still image. Best for hero shots.' },
]

export default function PrevisNode({ id, data }) {
  const cfg = data.config || {}
  const upd = (patch) => data.onUpdate?.(id, { config: { ...cfg, ...patch } })

  return (
    <BaseNode
      id={id} data={data}
      stageName="Previs"
      stageAccent="#f59e0b"
      inputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Image' }]}
      outputPorts={[{ id: 'VIDEO', type: 'VIDEO', label: 'Video' }]}
      importAccept=".mp4,.mov,.avi,.webm"
      importLabel="Drop video file (.mp4 / .mov)"
      directionLabel="Drop camera ref or animatic sketch"
    >
      {data.mode !== 'import' && (
        <ParamRow label="MOTION PROMPT">
          <textarea
            value={cfg.prompt || ''}
            onChange={e => upd({ prompt: e.target.value })}
            placeholder="Camera movement, action…"
            rows={2}
            style={{ ...inputStyle, resize: 'none', lineHeight: 1.5 }}
          />
        </ParamRow>
      )}

      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label="MODEL">
          <select value={cfg.model || MODELS[0].v} onChange={e => upd({ model: e.target.value })}
            style={{ ...selectStyle }}>
            {MODELS.map(m => <option key={m.v} value={m.v}>{m.l}</option>)}
          </select>
          <div style={{ fontSize: 10, color: '#52525b', marginTop: 3, lineHeight: 1.4 }}>
            {MODELS.find(m => m.v === (cfg.model || MODELS[0].v))?.d}
          </div>
        </ParamRow>
      </div>

      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label="FRAMES">
          <input type="number" min={8} max={64} step={8} style={{ ...inputStyle, width: '100%' }}
            value={cfg.frames ?? 16} onChange={e => upd({ frames: +e.target.value })} />
        </ParamRow>
        <ParamRow label="FPS">
          <input type="number" min={4} max={30} style={{ ...inputStyle, width: '100%' }}
            value={cfg.fps ?? 8} onChange={e => upd({ fps: +e.target.value })} />
        </ParamRow>
        <ParamRow label="STEPS">
          <input type="number" min={1} max={60} style={{ ...inputStyle, width: '100%' }}
            value={cfg.steps ?? 20} onChange={e => upd({ steps: +e.target.value })} />
        </ParamRow>
      </div>
    </BaseNode>
  )
}
