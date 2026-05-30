import React from 'react'
import BaseNode, { ParamRow, inputStyle, selectStyle } from './BaseNode.jsx'

const EFFECTS = [
  { v: 'sharpen',              l: 'Sharpen' },
  { v: 'bloom',                l: 'Bloom / Glow' },
  { v: 'film_grain',           l: 'Film Grain' },
  { v: 'chromatic_aberration', l: 'Chromatic Aberration' },
  { v: 'motion_blur',          l: 'Motion Blur' },
  { v: 'dof',                  l: 'Depth of Field' },
  { v: 'color_grade',          l: 'Color Grade' },
]

export default function EffectsNode({ id, data }) {
  const cfg = data.config || {}
  const upd = (patch) => data.onUpdate?.(id, { config: { ...cfg, ...patch } })
  const effect = cfg.effect || 'sharpen'

  return (
    <BaseNode
      id={id} data={data}
      stageName="Effects"
      stageAccent="#f97316"
      inputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Image' }]}
      outputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Processed image' }]}
      importAccept=".png,.jpg,.jpeg,.exr,.tif,.tiff,.webp"
      importLabel="Drop image to process"
      directionLabel="Drop reference for color grade / style"
    >
      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label="EFFECT">
          <select value={effect} onChange={e => upd({ effect: e.target.value })}
            style={{ ...selectStyle }}>
            {EFFECTS.map(e => <option key={e.v} value={e.v}>{e.l}</option>)}
          </select>
        </ParamRow>
        <ParamRow label="INTENSITY">
          <input type="number" min={0} max={1} step={0.05} style={{ ...inputStyle, width: 54 }}
            value={cfg.intensity ?? 0.5} onChange={e => upd({ intensity: +e.target.value })} />
        </ParamRow>
      </div>

      {effect === 'bloom' && (
        <div style={{ display: 'flex', gap: 7 }}>
          <ParamRow label="RADIUS">
            <input type="number" min={1} max={50} style={{ ...inputStyle, width: '100%' }}
              value={cfg.bloom_radius ?? 10} onChange={e => upd({ bloom_radius: +e.target.value })} />
          </ParamRow>
          <ParamRow label="THRESHOLD">
            <input type="number" min={0} max={1} step={0.05} style={{ ...inputStyle, width: '100%' }}
              value={cfg.bloom_threshold ?? 0.5} onChange={e => upd({ bloom_threshold: +e.target.value })} />
          </ParamRow>
        </div>
      )}

      {effect === 'film_grain' && (
        <ParamRow label="GRAIN AMOUNT">
          <input type="number" min={0} max={1} step={0.05} style={{ ...inputStyle, width: '100%' }}
            value={cfg.grain_amount ?? 0.3} onChange={e => upd({ grain_amount: +e.target.value })} />
        </ParamRow>
      )}

      {effect === 'chromatic_aberration' && (
        <ParamRow label="SHIFT (px)">
          <input type="number" min={1} max={20} style={{ ...inputStyle, width: '100%' }}
            value={cfg.ca_shift ?? 3} onChange={e => upd({ ca_shift: +e.target.value })} />
        </ParamRow>
      )}

      {effect === 'motion_blur' && (
        <ParamRow label="ANGLE (°)">
          <input type="number" min={0} max={360} style={{ ...inputStyle, width: '100%' }}
            value={cfg.mb_angle ?? 0} onChange={e => upd({ mb_angle: +e.target.value })} />
        </ParamRow>
      )}

      {effect === 'color_grade' && (
        <div style={{ display: 'flex', gap: 7 }}>
          <ParamRow label="TEMPERATURE">
            <input type="number" min={-50} max={50} style={{ ...inputStyle, width: '100%' }}
              value={cfg.cg_temperature ?? 0} onChange={e => upd({ cg_temperature: +e.target.value })} />
          </ParamRow>
          <ParamRow label="SATURATION">
            <input type="number" min={0} max={2} step={0.05} style={{ ...inputStyle, width: '100%' }}
              value={cfg.cg_saturation ?? 1.0} onChange={e => upd({ cg_saturation: +e.target.value })} />
          </ParamRow>
        </div>
      )}
    </BaseNode>
  )
}
