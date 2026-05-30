import { useEffect, useRef } from 'react'
import { getServerUrl } from '../serverConfig.js'

/**
 * Opens a WebSocket to /ws/{runId} and calls onMessage for each JSON message.
 * Automatically reconnects if the connection drops while runId is active.
 * Closes when runId becomes null.
 */
export default function useComfyWS(runId, onMessage) {
  const cbRef  = useRef(onMessage)
  const wsRef  = useRef(null)

  // Keep callback ref fresh without re-triggering the effect
  useEffect(() => { cbRef.current = onMessage }, [onMessage])

  useEffect(() => {
    if (!runId) return

    let cancelled = false

    const connect = () => {
      if (cancelled) return
      const wsBase = getServerUrl().replace(/^http/, 'ws')
      const ws = new WebSocket(`${wsBase}/ws/${runId}`)
      wsRef.current = ws

      ws.onmessage = (evt) => {
        try { cbRef.current(JSON.parse(evt.data)) } catch {}
      }

      ws.onclose = (e) => {
        // Auto-reconnect on non-clean close (e.g. server restarting)
        if (!cancelled && !e.wasClean) {
          setTimeout(connect, 1000)
        }
      }

      ws.onerror = () => ws.close()
    }

    connect()

    return () => {
      cancelled = true
      wsRef.current?.close()
      wsRef.current = null
    }
  }, [runId])
}
