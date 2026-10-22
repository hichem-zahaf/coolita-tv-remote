const statusDot = document.getElementById('status-dot');
const statusText = document.getElementById('status-text');
const portInfo = document.getElementById('port-info');
const log = document.getElementById('log');

let ws = null;
let reconnectTimer = null;

function connect() {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  ws = new WebSocket(`${protocol}//${location.host}/ws`);

  ws.onopen = () => {
    addLog('Connected to server', 'ok');
    clearTimeout(reconnectTimer);
  };

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === 'status') {
      updateStatus(msg.connected, msg.port);
    } else if (msg.type === 'result') {
      const key = msg.key || msg.voice || '';
      const code = msg.result?.code ?? '?';
      addLog(`${key} → code ${code}`, code === 0 ? 'ok' : 'err');
    } else if (msg.type === 'error') {
      addLog(`Error: ${msg.message}`, 'err');
    }
  };

  ws.onclose = () => {
    updateStatus(false, null);
    addLog('Disconnected, reconnecting...', 'err');
    reconnectTimer = setTimeout(connect, 3000);
  };

  ws.onerror = () => {
    ws.close();
  };
}

function updateStatus(connected, port) {
  statusDot.className = 'dot ' + (connected ? 'connected' : 'disconnected');
  statusText.textContent = connected ? 'Connected to TV' : 'Disconnected';
  portInfo.textContent = port ? `port ${port}` : '';
}

function addLog(text, cls) {
  const entry = document.createElement('div');
  entry.className = 'log-entry ' + (cls || '');
  entry.textContent = new Date().toLocaleTimeString() + ' ' + text;
  log.appendChild(entry);
  log.scrollTop = log.scrollHeight;
}

function sendKey(key) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'key', key }));
  }
}

function sendVoice(text) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'voice', text }));
  }
}

// Button click handlers
document.querySelectorAll('[data-key]').forEach(btn => {
  btn.addEventListener('click', () => {
    sendKey(btn.dataset.key);
    // Visual feedback
    btn.style.transform = 'scale(0.9)';
    setTimeout(() => btn.style.transform = '', 100);
  });
});

// App launch handlers
document.querySelectorAll('[data-app]').forEach(btn => {
  btn.addEventListener('click', () => {
    const app = btn.dataset.app;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'app', app: app }));
    }
    btn.style.transform = 'scale(0.9)';
    setTimeout(() => btn.style.transform = '', 100);
  });
});

// Keyboard toggle
document.getElementById('kb-toggle').addEventListener('click', () => {
  const kb = document.getElementById('keyboard');
  kb.classList.toggle('hidden');
});

// Keyboard key handlers
document.querySelectorAll('.kb-key').forEach(btn => {
  btn.addEventListener('click', () => {
    const code = parseInt(btn.dataset.keycode);
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'key', key: String(code) }));
    }
    btn.style.transform = 'scale(0.9)';
    setTimeout(() => btn.style.transform = '', 100);
  });
});

// Voice send
document.getElementById('voice-send').addEventListener('click', () => {
  const input = document.getElementById('voice-input');
  const text = input.value.trim();
  if (text) {
    sendVoice(text);
    input.value = '';
  }
});

document.getElementById('voice-input').addEventListener('keypress', (e) => {
  if (e.key === 'Enter') {
    document.getElementById('voice-send').click();
  }
});

// Keyboard shortcuts
const KEYBOARD_MAP = {
  'ArrowUp': 'up',
  'ArrowDown': 'down',
  'ArrowLeft': 'left',
  'ArrowRight': 'right',
  'Enter': 'ok',
  '+': 'volume_up',
  '=': 'volume_up',
  '-': 'volume_down',
  'Backspace': 'back',
  'Escape': 'menu',
  ' ': 'home',
  'p': 'media_play',
  'P': 'media_play',
  's': 'media_pause',
  'S': 'media_pause',
  'n': 'media_next',
  'N': 'media_next',
  'b': 'media_prev',
  'B': 'media_prev',
  'm': 'menu',
  'M': 'menu',
  'h': 'home',
  'H': 'home',
};

document.addEventListener('keydown', (e) => {
  // Don't intercept when typing in input fields
  if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;

  const keyName = KEYBOARD_MAP[e.key];
  if (keyName) {
    e.preventDefault();
    sendKey(keyName);
    // Visual feedback: flash the corresponding button
    const btn = document.querySelector(`[data-key="${keyName}"]`);
    if (btn) {
      btn.style.transform = 'scale(0.9)';
      btn.style.background = '#f59e0b';
      btn.style.color = '#000';
      setTimeout(() => {
        btn.style.transform = '';
        btn.style.background = '';
        btn.style.color = '';
      }, 150);
    }
  }
});

// Prevent double-tap zoom on mobile
document.addEventListener('touchend', (e) => {
  if (e.target.tagName === 'BUTTON') {
    e.preventDefault();
  }
}, { passive: false });

connect();