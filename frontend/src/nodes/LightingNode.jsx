import React from 'react'
import BaseNode, { ParamRow, inputStyle, selectStyle } from './BaseNode.jsx'

const MODELS = [
  { v: 'ic_light',        l: 'IC-Light',       d: 'More controllable. Best for studio and product lighting.' },
  { v: 'diffusion_light', l: 'DiffusionLight',  d: 'More natural. Best for outdoor and environmental scenes.' },
]

export default function LightingNode({ id, data }) {
  const cfg = data.config || {}
  const upd = (patch) => data.onUpdate?.(id, { config: { ...cfg, ...patch } })

  return (
    <BaseNode
      id={id} data={data}
      stageName="Lighting"
      stageAccent="#a78bfa"
      inputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Image' }]}
      outputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Relit image' }]}
      importAccept=".hdr,.exr"
      importLabel="Drop HDRI (.hdr / .exr)"
      directionAccept=".png,.jpg,.jpeg,.webp,.hdr,.exr"
      directionLabel="Drop lighting reference photo"
    >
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

      <ParamRow label="LIGHT DIRECTION">
        <select value={cfg.light_dir || 'natural'} onChange={e => upd({ light_dir: e.target.value })}
          style={{ ...selectStyle }}>
          <option value="natural">Natural (from reference)</option>
          <option value="top">Top</option>
          <option value="top_left">Top-left</option>
          <option value="top_right">Top-right</option>
          <option value="left">Left</option>
          <option value="right">Right</option>
          <option value="bottom">Bottom</option>
          <option value="dramatic">Dramatic (low angle)</option>
          <option value="studio">Studio (three-point)</option>
        </select>
      </ParamRow>

      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label="STEPS">
          <input type="number" min={10} max={60} style={{ ...inputStyle, width: '100%' }}
            value={cfg.steps ?? 25} onChange={e => upd({ steps: +e.target.value })} />
        </ParamRow>
        <ParamRow label="CFG">
          <input type="number" min={1} max={5} step={0.1} style={{ ...inputStyle, width: '100%' }}
            value={cfg.cfg ?? 1.5} onChange={e => upd({ cfg: +e.target.value })} />
        </ParamRow>
        <ParamRow label="STRENGTH">
          <input type="number" min={0} max={1} step={0.05} style={{ ...inputStyle, width: '100%' }}
            value={cfg.strength ?? 0.9} onChange={e => upd({ strength: +e.target.value })} />
        </ParamRow>
      </div>
    </BaseNode>
  )
}
