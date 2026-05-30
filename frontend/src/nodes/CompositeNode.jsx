import React from 'react'
import BaseNode, { ParamRow, inputStyle, selectStyle } from './BaseNode.jsx'

const CONTROLNET_MODES = [
  { v: 'depth',       l: 'Depth (preserve structure)' },
  { v: 'canny',       l: 'Canny (edge preserve)' },
  { v: 'normal_map',  l: 'Normal map' },
  { v: 'openpose',    l: 'OpenPose (match pose)' },
  { v: 'img2img',     l: 'img2img (style transfer)' },
]

export default function CompositeNode({ id, data }) {
  const cfg = data.config || {}
  const upd = (patch) => data.onUpdate?.(id, { config: { ...cfg, ...patch } })

  return (
    <BaseNode
      id={id} data={data}
      stageName="Composite"
      stageAccent="#60a5fa"
      inputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Image' }]}
      outputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Composited image' }]}
      importAccept=".png,.jpg,.jpeg,.exr,.psd,.tif,.tiff"
      importLabel="Drop layers / comp image (PNG / EXR / PSD)"
      directionLabel="Drop comp reference or grade target"
    >
      {data.mode !== 'import' && (
        <ParamRow label="COMP PROMPT">
          <textarea
            value={cfg.prompt || ''}
            onChange={e => upd({ prompt: e.target.value })}
            placeholder="Describe the desired comp look…"
            rows={2}
            style={{ ...inputStyle, resize: 'none', lineHeight: 1.5 }}
          />
        </ParamRow>
      )}

      <ParamRow label="CONTROLNET MODE">
        <select value={cfg.controlnet_mode || 'depth'} onChange={e => upd({ controlnet_mode: e.target.value })}
          style={{ ...selectStyle }}>
          {CONTROLNET_MODES.map(m => <option key={m.v} value={m.v}>{m.l}</option>)}
        </select>
      </ParamRow>

      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label="STRENGTH">
          <input type="number" min={0} max={1} step={0.05} style={{ ...inputStyle, width: '100%' }}
            value={cfg.strength ?? 0.75} onChange={e => upd({ strength: +e.target.value })} />
        </ParamRow>
        <ParamRow label="STEPS">
          <input type="number" min={10} max={60} style={{ ...inputStyle, width: '100%' }}
            value={cfg.steps ?? 20} onChange={e => upd({ steps: +e.target.value })} />
        </ParamRow>
        <ParamRow label="CFG">
          <input type="number" min={1} max={15} step={0.5} style={{ ...inputStyle, width: '100%' }}
            value={cfg.cfg ?? 7} onChange={e => upd({ cfg: +e.target.value })} />
        </ParamRow>
      </div>
    </BaseNode>
  )
}
