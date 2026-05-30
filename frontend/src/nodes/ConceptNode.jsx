import React from 'react'
import BaseNode, { ParamRow, inputStyle, selectStyle } from './BaseNode.jsx'
import useComfyModels from '../hooks/useComfyModels.js'

const MODELS = [
  { v: 'sd_xl_base_1.0.safetensors', l: 'SDXL Base',     d: 'Best all-rounder. High quality, widely supported. Start here.' },
  { v: 'flux1-dev.safetensors',       l: 'Flux Dev',      d: 'Highest quality & text accuracy. Slow — use for final hero shots.' },
  { v: 'flux1-schnell.safetensors',   l: 'Flux Schnell',  d: 'Fast Flux variant. Great for iteration, slightly less detail.' },
  { v: 'v1-5-pruned.ckpt',            l: 'SD 1.5',        d: 'Fastest & lowest VRAM. Good for quick blocking only.' },
]

// Known models with descriptions — merged with live ComfyUI list
const KNOWN = {
  'sd_xl_base_1.0.safetensors': { l: 'SDXL Base',    d: 'Best all-rounder. High quality, widely supported. Start here.' },
  'flux1-dev.safetensors':       { l: 'Flux Dev',     d: 'Highest quality & text accuracy. Slow — use for final hero shots.' },
  'flux1-schnell.safetensors':   { l: 'Flux Schnell', d: 'Fast Flux variant. Great for iteration, slightly less detail.' },
  'v1-5-pruned.ckpt':            { l: 'SD 1.5',       d: 'Fastest & lowest VRAM. Good for quick blocking only.' },
}

export default function ConceptNode({ id, data }) {
  const cfg        = data.config || {}
  const upd        = (patch) => data.onUpdate?.(id, { config: { ...cfg, ...patch } })
  const { checkpoints } = useComfyModels()

  const modelList = checkpoints.length > 0
    ? checkpoints.map(v => ({ v, l: KNOWN[v]?.l ?? v.replace(/\.(safetensors|ckpt|pt|bin)$/i, ''), d: KNOWN[v]?.d ?? '' }))
    : MODELS

  return (
    <BaseNode
      id={id} data={data}
      stageName="Concept"
      stageAccent="#60a5fa"
      inputPorts={[]}
      outputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Image' }]}
      importAccept=".png,.jpg,.jpeg,.psd,.webp,.tif,.tiff"
      importLabel="Drop PNG / JPG / PSD"
      directionLabel="Drop style or reference image"
    >
      {data.mode !== 'import' && (
        <ParamRow label="PROMPT">
          <textarea
            value={cfg.prompt || ''}
            onChange={e => upd({ prompt: e.target.value })}
            placeholder="Describe the concept…"
            rows={3}
            style={{ ...inputStyle, resize: 'vertical', lineHeight: 1.5 }}
          />
        </ParamRow>
      )}

      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label={`MODEL${checkpoints.length ? ` · ${checkpoints.length} installed` : ''}`}>
          <select value={cfg.model || modelList[0]?.v || ''} onChange={e => upd({ model: e.target.value })}
            style={{ ...selectStyle, flex: 1 }}>
            {modelList.map(m => <option key={m.v} value={m.v}>{m.l}</option>)}
          </select>
          <div style={{ fontSize: 10, color: '#52525b', marginTop: 3, lineHeight: 1.4 }}>
            {modelList.find(m => m.v === (cfg.model || modelList[0]?.v))?.d}
          </div>
        </ParamRow>

        <ParamRow label="STEPS">
          <input type="number" min={1} max={150} style={{ ...inputStyle, width: 52 }}
            value={cfg.steps ?? 20} onChange={e => upd({ steps: +e.target.value })} />
        </ParamRow>

        <ParamRow label="CFG">
          <input type="number" min={1} max={20} step={0.5} style={{ ...inputStyle, width: 46 }}
            value={cfg.cfg ?? 7} onChange={e => upd({ cfg: +e.target.value })} />
        </ParamRow>
      </div>

      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label="WIDTH">
          <input type="number" min={256} max={2048} step={64} style={{ ...inputStyle, width: '100%' }}
            value={cfg.width ?? 1024} onChange={e => upd({ width: +e.target.value })} />
        </ParamRow>
        <ParamRow label="HEIGHT">
          <input type="number" min={256} max={2048} step={64} style={{ ...inputStyle, width: '100%' }}
            value={cfg.height ?? 1024} onChange={e => upd({ height: +e.target.value })} />
        </ParamRow>
      </div>
    </BaseNode>
  )
}
