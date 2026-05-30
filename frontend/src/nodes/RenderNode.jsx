import React from 'react'
import BaseNode, { ParamRow, inputStyle, selectStyle } from './BaseNode.jsx'
import useComfyModels from '../hooks/useComfyModels.js'

const KNOWN_UPSCALERS = {
  'RealESRGAN_x4plus.pth':       { l: 'Real-ESRGAN x4',   d: 'Best general-purpose upscaler. Start here.' },
  'RealESRGAN_x4plus_anime.pth': { l: 'Real-ESRGAN Anime', d: 'Optimized for stylized or animated content.' },
  'ESRGAN_SRx4_DF2KOST.pth':    { l: 'ESRGAN x4',         d: 'Good for photorealistic renders.' },
  '4x_NMKD-Superscale.pth':     { l: 'NMKD Superscale',   d: 'Best for preserving fine detail and sharp textures.' },
}

export default function RenderNode({ id, data }) {
  const cfg = data.config || {}
  const upd = (patch) => data.onUpdate?.(id, { config: { ...cfg, ...patch } })
  const { upscalers } = useComfyModels()

  const modelList = upscalers.length > 0
    ? upscalers.map(v => ({ v, l: KNOWN_UPSCALERS[v]?.l ?? v.replace(/\.pth$/i, ''), d: KNOWN_UPSCALERS[v]?.d ?? '' }))
    : MODELS

  return (
    <BaseNode
      id={id} data={data}
      stageName="Render"
      stageAccent="#f472b6"
      inputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Image' }]}
      outputPorts={[{ id: 'IMAGE', type: 'IMAGE', label: 'Upscaled image' }]}
      importAccept=".png,.jpg,.jpeg,.exr,.tif,.tiff"
      importLabel="Drop render image (PNG / EXR)"
      directionLabel="Drop grade / style reference"
    >
      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label={`UPSCALE MODEL${upscalers.length ? ` · ${upscalers.length} installed` : ''}`}>
          <select value={cfg.model || modelList[0]?.v || ''} onChange={e => upd({ model: e.target.value })}
            style={{ ...selectStyle }}>
            {modelList.map(m => <option key={m.v} value={m.v}>{m.l}</option>)}
          </select>
          <div style={{ fontSize: 10, color: '#52525b', marginTop: 3, lineHeight: 1.4 }}>
            {modelList.find(m => m.v === (cfg.model || modelList[0]?.v))?.d}
          </div>
        </ParamRow>
      </div>

      <div style={{ display: 'flex', gap: 7 }}>
        <ParamRow label="SCALE">
          <select value={cfg.scale || '4'} onChange={e => upd({ scale: +e.target.value })}
            style={{ ...selectStyle, width: '100%' }}>
            <option value="2">2×</option>
            <option value="4">4×</option>
          </select>
        </ParamRow>
        <ParamRow label="TILE SIZE">
          <input type="number" min={128} max={1024} step={64} style={{ ...inputStyle, width: '100%' }}
            value={cfg.tile ?? 512} onChange={e => upd({ tile: +e.target.value })} />
        </ParamRow>
      </div>

      {/* Denoise pass toggle */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <input type="checkbox" id={`${id}-denoise`}
          checked={cfg.denoise ?? false}
          onChange={e => upd({ denoise: e.target.checked })}
          style={{ accentColor: '#f472b6', width: 12, height: 12 }}
        />
        <label htmlFor={`${id}-denoise`} style={{ fontSize: 11, color: '#71717a', cursor: 'pointer' }}>
          AI denoise pass after upscale
        </label>
      </div>

      {cfg.denoise && (
        <div style={{ display: 'flex', gap: 7 }}>
          <ParamRow label="DENOISE STRENGTH">
            <input type="range" min={0} max={1} step={0.05} style={{ width: '100%', accentColor: '#f472b6' }}
              value={cfg.denoise_strength ?? 0.35}
              onChange={e => upd({ denoise_strength: +e.target.value })} />
          </ParamRow>
          <span style={{ fontSize: 11, color: '#71717a', alignSelf: 'flex-end', paddingBottom: 1 }}>
            {(cfg.denoise_strength ?? 0.35).toFixed(2)}
          </span>
        </div>
      )}
    </BaseNode>
  )
}
