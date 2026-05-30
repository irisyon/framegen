import { useState, useEffect } from 'react'

// Module-level cache so all nodes share one fetch
let _cache   = null
let _promise = null

export default function useComfyModels() {
  const [models, setModels] = useState(_cache || { checkpoints: [], upscalers: [] })

  useEffect(() => {
    if (_cache) { setModels(_cache); return }
    if (!_promise) {
      _promise = fetch('/api/comfy/models')
        .then(r => r.json())
        .then(data => { _cache = data; return data })
        .catch(() => ({ checkpoints: [], upscalers: [] }))
    }
    _promise.then(setModels)
  }, [])

  return models
}
