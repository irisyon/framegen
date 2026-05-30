import React from 'react'
import BaseNode, { ParamRow, inputStyle, selectStyle } from './BaseNode.jsx'

const MUSIC_MODELS = [
  { v: 'facebook/musicgen-small',  l: 'MusicGen Small',  d: 'Fastest, lowest VRAM. Good for quick drafts.' },
  { v: 'facebook/musicgen-medium', l: 'MusicGen Medium', d: 'Best balance of quality and speed.' },
  { v: 'facebook/musicgen-large',  l: 'MusicGen Large',  d: 'Highest quality. Slow — needs 16GB+ VRAM.' },
]

const SFX_MODELS = [
  { v: 'facebook/audiogen-medium', l: 'AudioGen Medium', d: 'Specialized for environmental and sound effects.' },
]

export default function AudioNode({ id, data }) {
  const cfg  = data.config || {}
  const upd  = (patch) => data.onUpdate?.(id, { config: { ...cfg, ...patch } })
  const type = cfg.audio_type || 'music'

  const promptPlaceholder = {
    music: 'Cinematic orchestral score, tense, building…',
    sfx:   'Metallic clang, reverb tail, industrial space…',
    voice: 'Text to speak aloud…',
  }[type]

  return (
    <BaseNode
      id={id} data={data}
      stageName="Audio"
      stageAccent="#e879f9"
      inputPorts={[]}
      outputPorts={[{ id: 'AUDIO', type: 'AUDIO', label: 'Audio' }]}
      importAccept=".mp3,.wav,.aiff,.aif,.flac,.ogg"
      importLabel="Drop audio file (.mp3 / .wav)"
      directionAccept=".mp3,.wav,.aiff,.aif,.flac,.ogg,.mp4,.mov"
      directionLabel="Drop reference audio or video"
    >
      {/* Type tabs */}
      <div style={{ display: 'flex', gap: 2 }}>
        {['music', 'sfx', 'voice'].map(t => (
          <button key={t}
            onClick={() => upd({ audio_type: t })}
            style={{
              flex: 1, fontSize: 10, padding: '4px 0', borderRadius: 4, border: 'none',
              cursor: 'pointer', fontWeight: type === t ? 700 : 400,
              background: type === t ? 'rgba(232,121,249,0.18)' : 'rgba(255,255,255,0.04)',
              color: type === t ? '#e879f9' : '#52525b',
              letterSpacing: '0.05em', transition: 'all 0.15s',
            }}
          >
            {t === 'sfx' ? 'SFX' : t[0].toUpperCase() + t.slice(1)}
          </button>
        ))}
      </div>

      {data.mode !== 'import' && (
        <ParamRow label={type === 'voice' ? 'SCRIPT' : 'PROMPT'}>
          <textarea
            value={cfg.prompt || ''}
            onChange={e => upd({ prompt: e.target.value })}
            placeholder={promptPlaceholder}
            rows={3}
            style={{ ...inputStyle, resize: 'vertical', lineHeight: 1.5 }}
          />
        </ParamRow>
      )}

      {data.mode !== 'import' && type !== 'voice' && (
        <>
          <div style={{ display: 'flex', gap: 7 }}>
            <ParamRow label="MODEL">
              {(() => {
                const list = type === 'sfx' ? SFX_MODELS : MUSIC_MODELS
                const val  = cfg.model || list[0].v
                return (
                  <>
                    <select value={val} onChange={e => upd({ model: e.target.value })}
                      style={{ ...selectStyle }}>
                      {list.map(m => <option key={m.v} value={m.v}>{m.l}</option>)}
                    </select>
                    <div style={{ fontSize: 10, color: '#52525b', marginTop: 3, lineHeight: 1.4 }}>
                      {list.find(m => m.v === val)?.d}
                    </div>
                  </>
                )
              })()}
            </ParamRow>
            <ParamRow label="DURATION (s)">
              <input type="number" min={5} max={120} step={5} style={{ ...inputStyle, width: 60 }}
                value={cfg.duration ?? 10} onChange={e => upd({ duration: +e.target.value })} />
            </ParamRow>
          </div>
        </>
      )}

      {data.mode !== 'import' && type === 'voice' && (
        <>
          <ParamRow label="ELEVENLABS API KEY">
            <input
              type="password"
              value={cfg.elevenlabs_api_key || ''}
              onChange={e => upd({ elevenlabs_api_key: e.target.value })}
              placeholder="sk-..."
              style={inputStyle}
            />
          </ParamRow>
          <ParamRow label="VOICE ID">
            <input
              type="text"
              value={cfg.voice_id || '21m00Tcm4TlvDq8ikWAM'}
              onChange={e => upd({ voice_id: e.target.value })}
              placeholder="ElevenLabs voice ID"
              style={inputStyle}
            />
          </ParamRow>
          <div style={{ display: 'flex', gap: 7 }}>
            <ParamRow label="STABILITY">
              <input type="number" min={0} max={1} step={0.05} style={{ ...inputStyle, width: '100%' }}
                value={cfg.stability ?? 0.5} onChange={e => upd({ stability: +e.target.value })} />
            </ParamRow>
            <ParamRow label="SIMILARITY">
              <input type="number" min={0} max={1} step={0.05} style={{ ...inputStyle, width: '100%' }}
                value={cfg.similarity ?? 0.75} onChange={e => upd({ similarity: +e.target.value })} />
            </ParamRow>
          </div>
        </>
      )}
    </BaseNode>
  )
}
