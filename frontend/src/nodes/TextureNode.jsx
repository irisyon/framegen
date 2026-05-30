import React from 'react'
import BaseNode, { ParamRow, inputStyle, selectStyle } from './BaseNode.jsx'

const MODELS = [
  { v: 'mv_adapter',  l: 'MV-Adapter',       d: 'Best multi-view consistency. Good default.' },
  { v: 'texture_gen', l: 'Stable3D Texture',  d: 'Good for photorealistic surfaces.' },
  { v: 'text2tex',    l: 'Text2Tex',          d: 'Best when a text prompt is driving the look.' },
]

export default function TextureNode({ id, data }) {
  const cfg = data.config || {}
  const upd = (patch) => data.onUpdate?.(id, { config: { ...cfg, ...patch } })

  return (
    <BaseNode
      id={id} data={data}
      stageName="Texture"
      stageAccent="#a78bfa"
      inputPorts={[
        { id: 'MESH',  type: 'MESH',  label: 'Mesh' },
        { id: 'IMAGE', type: 'IMAGE', label: 'Concept image' },
      ]}
      outputPorts={[{ id: 'MESH', type: 'MESH', label: 'Textured mesh' }]}
      importAccept=".png,.jpg,.jpeg,.exr,.tif,.tiff,.psd,.hdr"
      importLabel="Drop texture map (PNG / EXR / PSD)"
      directionLabel="Drop surface reference photo"
    >
      {data.mode !== 'import' && (
        <ParamRow label="TEXTURE PROMPT">
          <input type="text"
            value={cfg.prompt || ''}
            onChange={e => upd({ prompt: e.target.value })}
            placeholder="Describe the surface material…"
            style={inputStyle}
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
        <ParamRow label="RES">
          <select value={cfg.resolution || '1024'} onChange={e => upd({ resolution: e.target.value })}
            style={{ ...selectStyle, width: 68 }}>
            {['512','1024','2048'].map(r => <option key={r} value={r}>{r}</option>)}
          </select>
        </ParamRow>
      </div>

      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label="STEPS">
          <input type="number" min={10} max={80} style={{ ...inputStyle, width: '100%' }}
            value={cfg.steps ?? 30} onChange={e => upd({ steps: +e.target.value })} />
        </ParamRow>
        <ParamRow label="VIEWS">
          <input type="number" min={1} max={8} style={{ ...inputStyle, width: '100%' }}
            value={cfg.views ?? 6} onChange={e => upd({ views: +e.target.value })} />
        </ParamRow>
      </div>
    </BaseNode>
  )
}
