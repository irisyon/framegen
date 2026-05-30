import React from 'react'
import BaseNode, { ParamRow, inputStyle, selectStyle } from './BaseNode.jsx'

const MODELS = [
  { v: 'trellis',      l: 'TRELLIS',       d: 'Best overall 3D quality. Good default.' },
  { v: 'hunyuan3d_v2', l: 'Hunyuan3D v2',  d: 'Strong on organic shapes and characters.' },
  { v: 'stablefast3d', l: 'StableFast3D',  d: 'Fastest generation. Good for quick blocking.' },
  { v: 'triposg',      l: 'TripoSG',       d: 'Best for hard surface and mechanical objects.' },
  { v: 'zero123plus',  l: 'Zero123++',     d: 'Best multi-view consistency.' },
]

export default function MeshNode({ id, data }) {
  const cfg = data.config || {}
  const upd = (patch) => data.onUpdate?.(id, { config: { ...cfg, ...patch } })

  return (
    <BaseNode
      id={id} data={data}
      stageName="3D Mesh"
      stageAccent="#34d399"
      inputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Image' }]}
      outputPorts={[{ id: 'MESH', type: 'MESH', label: 'Mesh' }]}
      importAccept=".glb,.obj,.fbx,.abc,.usd,.usda,.usdc,.usdz"
      importLabel="Drop GLB / OBJ / FBX / ABC"
      directionLabel="Drop silhouette / shape reference"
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

      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label="STEPS">
          <input type="number" min={10} max={100} style={{ ...inputStyle, width: '100%' }}
            value={cfg.steps ?? 50} onChange={e => upd({ steps: +e.target.value })} />
        </ParamRow>
        <ParamRow label="GUIDANCE">
          <input type="number" min={1} max={15} step={0.5} style={{ ...inputStyle, width: '100%' }}
            value={cfg.guidance_scale ?? 7.5} onChange={e => upd({ guidance_scale: +e.target.value })} />
        </ParamRow>
      </div>

      <ParamRow label="OUTPUT FORMAT">
        <select value={cfg.output_format || 'glb'} onChange={e => upd({ output_format: e.target.value })}
          style={{ ...selectStyle }}>
          <option value="glb">GLB</option>
          <option value="obj">OBJ + MTL</option>
          <option value="usdz">USDZ</option>
        </select>
      </ParamRow>
    </BaseNode>
  )
}
