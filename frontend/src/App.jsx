import React, { useState, useEffect, useRef, useCallback } from 'react'

const KEY_CODES = {
  home: 3, back: 4, up: 19, down: 20, left: 21, right: 22, ok: 23,
  volume_up: 24, volume_down: 25, enter: 66, menu: 82,
  media_next: 87, media_prev: 88, media_play: 126, media_pause: 127,
}

// Physical keyboard → TV key name
const KB_MAP = {
  'ArrowUp': 'up', 'ArrowDown': 'down', 'ArrowLeft': 'left', 'ArrowRight': 'right',
  'Enter': 'ok', '+': 'volume_up', '=': 'volume_up', '-': 'volume_down',
  'Backspace': 'back', 'Escape': 'menu', ' ': 'home',
  'p': 'media_play', 'P': 'media_play', 's': 'media_pause', 'S': 'media_pause',
  'n': 'media_next', 'N': 'media_next', 'b': 'media_prev', 'B': 'media_prev',
  'm': 'menu', 'M': 'menu', 'h': 'home', 'H': 'home',
  'v': 'volume_up', 'V': 'volume_up',
  'c': 'volume_down', 'C': 'volume_down',
}

// Display label for each shortcut key
const KB_LABEL = {
  up: '↑', down: '↓', left: '←', right: '→', ok: 'Enter', back: 'Backspace',
  menu: 'Esc', home: 'Space', volume_up: '+', volume_down: '-', media_play: 'P',
  media_pause: 'S', media_next: 'N', media_prev: 'B',
}

const LETTER_KEYS = [
  { label: 'A', code: 29 }, { label: 'B', code: 30 }, { label: 'C', code: 31 },
  { label: 'D', code: 32 }, { label: 'E', code: 33 }, { label: 'F', code: 34 },
  { label: 'G', code: 35 }, { label: 'H', code: 36 }, { label: 'I', code: 37 },
  { label: 'J', code: 38 }, { label: 'K', code: 39 }, { label: 'L', code: 40 },
  { label: 'M', code: 41 }, { label: 'N', code: 42 }, { label: 'O', code: 43 },
  { label: 'P', code: 44 }, { label: 'Q', code: 45 }, { label: 'R', code: 46 },
  { label: 'S', code: 47 }, { label: 'T', code: 48 }, { label: 'U', code: 49 },
  { label: 'V', code: 50 }, { label: 'W', code: 51 }, { label: 'X', code: 52 },
  { label: 'Y', code: 53 }, { label: 'Z', code: 54 },
]

const NUMBER_KEYS = [
  { label: '0', code: 7 }, { label: '1', code: 8 }, { label: '2', code: 9 },
  { label: '3', code: 10 }, { label: '4', code: 11 }, { label: '5', code: 12 },
  { label: '6', code: 13 }, { label: '7', code: 14 }, { label: '8', code: 15 },
  { label: '9', code: 16 },
]

export default function App() {
  const [connected, setConnected] = useState(false)
  const [port, setPort] = useState(null)
  const [tvIp, setTvIp] = useState(null)
  const [log, setLog] = useState([])
  const [voiceText, setVoiceText] = useState('')
  const [showDebug, setShowDebug] = useState(true)
  const [debugCode, setDebugCode] = useState('')
  const [debugHistory, setDebugHistory] = useState([])
  const [pressedKey, setPressedKey] = useState(null)
  const [showShortcuts, setShowShortcuts] = useState(false)
  const wsRef = useRef(null)
  const pressTimer = useRef(null)

  const addLog = useCallback((text, ok = true) => {
    setLog(prev => [...prev.slice(-100), { text, ok, time: new Date().toLocaleTimeString() }])
  }, [])

  const markPressed = useCallback((key) => {
    setPressedKey(key)
    window.clearTimeout(pressTimer.current)
    pressTimer.current = window.setTimeout(() => setPressedKey(null), 240)
  }, [])

  useEffect(() => () => window.clearTimeout(pressTimer.current), [])

  useEffect(() => {
    let ws
    let reconnectTimer

    function connect() {
      const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
      ws = new WebSocket(`${protocol}//${location.host}/ws`)
      wsRef.current = ws

      ws.onopen = () => {
        addLog('Connected to server', true)
        clearTimeout(reconnectTimer)
      }

      ws.onmessage = (event) => {
        const msg = JSON.parse(event.data)
        if (msg.type === 'status') {
          setConnected(msg.connected)
          setPort(msg.port)
          setTvIp(msg.tv_ip || null)
        } else if (msg.type === 'result') {
          const key = msg.key || msg.voice || msg.app || ''
          const code = msg.result?.code ?? '?'
          addLog(`${key} → code ${code}`, code === 0)
        } else if (msg.type === 'error') {
          addLog(`Error: ${msg.message}`, false)
        }
      }

      ws.onclose = () => {
        setConnected(false)
        addLog('Disconnected, reconnecting...', false)
        reconnectTimer = setTimeout(connect, 3000)
      }
    }

    connect()
    return () => {
      clearTimeout(reconnectTimer)
      ws?.close()
    }
  }, [addLog])

  const sendKey = useCallback((key) => {
    markPressed(key)
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'key', key }))
    }
  }, [markPressed])

  const sendVoice = useCallback(() => {
    const text = voiceText.trim()
    if (text && wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'voice', text }))
      setVoiceText('')
    }
  }, [voiceText])

  const sendApp = useCallback((app) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'app', app }))
      addLog(`Launching ${app}...`, true)
    }
  }, [addLog])

  const sendDebugKey = useCallback((code) => {
    markPressed(`kb-${code}`)
    setDebugHistory(prev => [{ code, time: new Date().toLocaleTimeString() }, ...prev.slice(0, 49)])
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'key', key: String(code) }))
    }
  }, [markPressed])

  useEffect(() => {
    const handler = (e) => {
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return
      const keyName = KB_MAP[e.key]
      if (keyName) {
        e.preventDefault()
        sendKey(keyName)
      }
      if (e.key >= '0' && e.key <= '9' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault()
        const code = parseInt(e.key) + 7
        sendDebugKey(code)
      }
      if (e.key.length === 1 && /[a-zA-Z]/.test(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault()
        const code = e.key.toUpperCase().charCodeAt(0) - 65 + 29
        sendDebugKey(code)
      }
    }
    document.addEventListener('keydown', handler)
    return () => document.removeEventListener('keydown', handler)
  }, [sendKey, sendDebugKey])

  return (
    <div className="h-dvh overflow-hidden bg-gray-50 text-gray-900 flex flex-col">
      {/* Header */}
      <header className="border-b border-gray-200 bg-white px-4 py-3 sm:px-6 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex items-center gap-2 sm:gap-3">
          <div className="w-7 h-7 sm:w-8 sm:h-8 bg-gray-900 flex items-center justify-center">
            <svg className="w-5 h-5 text-white" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <rect x="5" y="2" width="14" height="20" rx="2" />
              <circle cx="12" cy="16" r="2" />
              <line x1="9" y1="6" x2="15" y2="6" />
            </svg>
          </div>
          <h1 className="text-base sm:text-lg font-bold tracking-tight whitespace-nowrap">Coolita TV Remote</h1>
        </div>
        <div className="flex w-full sm:w-auto items-center justify-between sm:justify-end gap-2 sm:gap-3 text-xs sm:text-sm">
          <span className={`w-2 h-2 shrink-0 rounded-full ${connected ? 'bg-green-500' : 'bg-red-500'}`} />
          <span className="text-gray-600 whitespace-nowrap">{connected ? `Connected (port ${port})` : 'Disconnected'}</span>
          <span className="hidden sm:inline text-gray-400 text-xs">{tvIp ?? 'searching…'}</span>
          <button
            type="button"
            aria-pressed={showShortcuts}
            onClick={() => setShowShortcuts(!showShortcuts)}
            className={`remote-key shrink-0 whitespace-nowrap px-2.5 sm:px-3 py-1.5 font-mono text-[10px] sm:text-xs font-bold uppercase tracking-wider ${showShortcuts ? 'remote-key-dark' : ''}`}
          >
            {showShortcuts ? 'HIDE SHORTCUTS' : 'SHOW SHORTCUTS'}
          </button>
        </div>
      </header>

      <main className="w-full max-w-7xl mx-auto p-4 sm:p-6 flex flex-col flex-1 min-h-0 gap-4 sm:gap-6 overflow-y-auto">

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6">

        {/* Left column: Controls */}
        <div className="space-y-4 sm:space-y-5">

          {/* Quick Actions */}
          <section>
            <h2 className="text-xs font-bold uppercase tracking-widest text-gray-500 mb-2">Quick</h2>
            <div className="flex gap-2">
              {[
                { key: 'home', label: 'HOME' },
                { key: 'back', label: 'BACK' },
                { key: 'menu', label: 'MENU' },
              ].map(({ key, label }) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => sendKey(key)}
                  data-pressed={pressedKey === key}
                  className="remote-key flex-1 py-3 px-4 text-sm font-medium uppercase tracking-wide"
                >
                  {label}
                  <ShortcutBadge keyName={key} show={showShortcuts} />
                </button>
              ))}
            </div>
          </section>

          {/* D-pad */}
          <section>
            <h2 className="text-xs font-bold uppercase tracking-widest text-gray-500 mb-2">Navigate</h2>
            <div className="flex flex-col items-center gap-1">
              <button type="button" onClick={() => sendKey('up')} data-pressed={pressedKey === 'up'} className="remote-key w-16 h-12 text-lg">
                &#9650;
                <ShortcutBadge keyName="up" show={showShortcuts} />
              </button>
              <div className="flex gap-1">
                <button type="button" onClick={() => sendKey('left')} data-pressed={pressedKey === 'left'} className="remote-key w-16 h-12 text-lg">
                  &#9664;
                  <ShortcutBadge keyName="left" show={showShortcuts} />
                </button>
                <button type="button" onClick={() => sendKey('ok')} data-pressed={pressedKey === 'ok'} className="remote-key remote-key-dark w-20 h-12 font-bold text-sm">
                  OK
                  <ShortcutBadge keyName="ok" show={showShortcuts} />
                </button>
                <button type="button" onClick={() => sendKey('right')} data-pressed={pressedKey === 'right'} className="remote-key w-16 h-12 text-lg">
                  &#9654;
                  <ShortcutBadge keyName="right" show={showShortcuts} />
                </button>
              </div>
              <button type="button" onClick={() => sendKey('down')} data-pressed={pressedKey === 'down'} className="remote-key w-16 h-12 text-lg">
                &#9660;
                <ShortcutBadge keyName="down" show={showShortcuts} />
              </button>
            </div>
          </section>

          {/* Volume */}
          <section>
            <h2 className="text-xs font-bold uppercase tracking-widest text-gray-500 mb-2">Volume</h2>
            <div className="flex gap-2">
              {[
                { key: 'volume_down', label: 'VOL −' },
                { key: 'volume_up', label: 'VOL +' },
              ].map(({ key, label }) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => sendKey(key)}
                  data-pressed={pressedKey === key}
                  className="remote-key flex-1 py-3 text-sm font-medium"
                >
                  {label}
                  <ShortcutBadge keyName={key} show={showShortcuts} />
                </button>
              ))}
            </div>
          </section>

          {/* Media */}
          <section>
            <h2 className="text-xs font-bold uppercase tracking-widest text-gray-500 mb-2">Media</h2>
            <div className="flex gap-2">
              {[
                { key: 'media_prev', label: '⏮' },
                { key: 'media_play', label: '▶' },
                { key: 'media_pause', label: '⏸' },
                { key: 'media_next', label: '⏭' },
              ].map(({ key, label }) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => sendKey(key)}
                  data-pressed={pressedKey === key}
                  className="remote-key flex-1 py-3 text-lg"
                >
                  {label}
                  <ShortcutBadge keyName={key} show={showShortcuts} />
                </button>
              ))}
            </div>
          </section>

          {/* Apps */}
          <section>
            <h2 className="text-xs font-bold uppercase tracking-widest text-gray-500 mb-2">Apps</h2>
            <div className="flex gap-2">
              <button onClick={() => sendApp('youtube')} className="flex-1 py-3 bg-red-600 text-white rounded text-sm font-bold transition-all hover:bg-red-700 active:scale-95">
                YouTube
              </button>
              <button onClick={() => sendApp('ytkids')} className="flex-1 py-3 bg-red-600 text-white rounded text-sm font-bold transition-all hover:bg-red-700 active:scale-95">
                YT Kids
              </button>
            </div>
          </section>
        </div>

        {/* Middle column: Voice + Keyboard + Debug */}
        <div className="space-y-4 sm:space-y-5">

          {/* Voice */}
          <section>
            <h2 className="text-xs font-bold uppercase tracking-widest text-gray-500 mb-2">Voice Command</h2>
            <div className="flex gap-2">
              <input
                type="text"
                value={voiceText}
                onChange={(e) => setVoiceText(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && sendVoice()}
                placeholder="Type a command..."
                className="flex-1 px-3 py-2 border border-gray-300 rounded text-sm focus:outline-none focus:border-gray-900"
              />
              <button type="button" onClick={sendVoice} className="remote-key remote-key-dark px-4 py-2 text-sm font-medium">
                Send
              </button>
            </div>
          </section>

          {/* Keyboard */}
          <section>
            <h2 className="text-xs font-bold uppercase tracking-widest text-gray-500 mb-2">Keyboard</h2>
            <div className="space-y-1">
              <div className="flex gap-0.5 justify-center">
                {NUMBER_KEYS.map(k => (
                  <KeyboardKey key={k.code} label={k.label} code={k.code} pressed={pressedKey === `kb-${k.code}`} onPress={sendDebugKey} />
                ))}
              </div>
              <div className="flex gap-0.5 justify-center">
                {LETTER_KEYS.slice(0, 10).map(k => (
                  <KeyboardKey key={k.code} label={k.label} code={k.code} pressed={pressedKey === `kb-${k.code}`} onPress={sendDebugKey} />
                ))}
              </div>
              <div className="flex gap-0.5 justify-center">
                {LETTER_KEYS.slice(10, 19).map(k => (
                  <KeyboardKey key={k.code} label={k.label} code={k.code} pressed={pressedKey === `kb-${k.code}`} onPress={sendDebugKey} />
                ))}
              </div>
              <div className="flex gap-0.5 justify-center">
                {LETTER_KEYS.slice(19).map(k => (
                  <KeyboardKey key={k.code} label={k.label} code={k.code} pressed={pressedKey === `kb-${k.code}`} onPress={sendDebugKey} />
                ))}
              </div>
              <div className="flex gap-1 justify-center mt-1">
                <KeyboardKey label="SPACE" code={62} pressed={pressedKey === 'kb-62'} onPress={sendDebugKey} className="px-8 py-1.5" />
                <KeyboardKey label="DEL" code={67} pressed={pressedKey === 'kb-67'} onPress={sendDebugKey} className="px-4 py-1.5" />
                <KeyboardKey label="ENTER" code={66} pressed={pressedKey === 'kb-66'} onPress={sendDebugKey} className="px-4 py-1.5" />
              </div>
            </div>
          </section>

          {/* Debug: Key Code Tester */}
          <section>
            <h2 className="text-xs font-bold uppercase tracking-widest text-gray-500 mb-2">Debug: Key Code Tester</h2>
            <div className="flex gap-2 mb-2">
              <input
                type="number"
                value={debugCode}
                onChange={(e) => setDebugCode(e.target.value)}
                placeholder="Key code (0-284)"
                className="flex-1 px-3 py-2 border border-gray-300 rounded text-sm focus:outline-none focus:border-gray-900 font-mono"
                min="0" max="500"
              />
              <button type="button" onClick={() => { if (debugCode) { sendDebugKey(parseInt(debugCode)); setDebugCode('') } }} className="remote-key remote-key-dark px-4 py-2 text-sm font-medium">
                Send
              </button>
            </div>
            <div className="flex gap-1 flex-wrap mb-2">
              {[3, 4, 19, 20, 21, 22, 23, 24, 25, 62, 66, 67, 82, 87, 88, 126, 127, 100, 170, 200, 256].map(code => (
                <KeyboardKey key={code} label={code} code={code} pressed={pressedKey === `kb-${code}`} onPress={sendDebugKey} className="px-2 py-1" />
              ))}
            </div>
            {debugHistory.length > 0 && (
              <div className="bg-gray-100 border border-gray-200 rounded p-2 max-h-32 overflow-y-auto">
                <div className="text-[10px] font-bold text-gray-500 mb-1 uppercase tracking-wider">History</div>
                {debugHistory.map((h, i) => (
                  <div key={i} className="text-xs font-mono text-gray-600">
                    {h.time} → keyCode {h.code}
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
        </div>

        {/* Activity Log */}
        <section className="flex flex-col min-h-0">
          <h2 className="text-xs font-bold uppercase tracking-widest text-gray-500 mb-2">Activity Log</h2>
          <div className="bg-gray-100 border border-gray-200 rounded p-3 min-h-32 max-h-80 overflow-y-auto font-mono text-xs">
            {log.length === 0 && <span className="text-gray-500">No activity yet...</span>}
            {log.map((entry, i) => (
              <div key={i} className={`mb-0.5 ${entry.ok ? 'text-green-700' : 'text-red-600'}`}>
                <span className="text-gray-500">{entry.time}</span> {entry.text}
              </div>
            ))}
          </div>
        </section>

        <div className="border-t border-gray-200 pt-4 text-xs text-gray-600 font-mono grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-1">
          <p>Keyboard: Arrow keys=Navigate, Enter=OK, Space=Home</p>
          <p>+/-=Volume, Esc=Menu, Backspace=Back</p>
          <p>P=Play, S=Pause, N=Next, B=Prev, M=Menu, H=Home</p>
          <p>V=Vol Up, C=Vol Down, 0-9=Key codes 7-16</p>
        </div>
      </main>
    </div>
  )
}

function KeyboardKey({ label, code, pressed, onPress, className = 'w-8 h-8' }) {
  return (
    <button
      type="button"
      onClick={() => onPress(code)}
      data-pressed={pressed}
      className={`remote-key text-xs font-mono ${className}`}
    >
      {label}
    </button>
  )
}

function ShortcutBadge({ keyName, show }) {
  if (!show || !KB_LABEL[keyName]) return null
  return (
    <span className="shortcut-keycap" aria-hidden="true">
      {KB_LABEL[keyName]}
    </span>
  )
}