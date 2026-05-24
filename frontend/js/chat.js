// ── DOM refs ───────────────────────────────────────────────────────────────────
const chatMessages  = document.getElementById('chat-messages');
const chatInput     = document.getElementById('chat-input');
const sendBtn       = document.getElementById('send-btn');

// ── In-memory message store (also mirrored to localStorage per doc) ────────────
let chatHistory = [];

// ── Initialisation ─────────────────────────────────────────────────────────────

/** Restore messages for the active document when switching docs. */
function loadChatHistory() {
  if (!activeDocId) { chatHistory = []; renderChatMessages(); return; }
  try {
    chatHistory = JSON.parse(localStorage.getItem(`messages_${activeDocId}`)) || [];
  } catch (_) {
    chatHistory = [];
  }
  renderChatMessages();
}

// ── Send message ───────────────────────────────────────────────────────────────

/** Handle send button click. */
sendBtn.addEventListener('click', sendMessage);

/** Handle Enter key (Shift+Enter inserts newline). */
chatInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

/** Auto-grow the textarea up to 120px. */
chatInput.addEventListener('input', () => {
  chatInput.style.height = 'auto';
  chatInput.style.height = Math.min(chatInput.scrollHeight, 120) + 'px';
});

async function sendMessage() {
  const query = chatInput.value.trim();
  if (!query) return;

  if (!activeDocId) {
    showToast('Please select or upload a document first.', 'error');
    return;
  }

  // Clear input
  chatInput.value = '';
  chatInput.style.height = 'auto';
  sendBtn.disabled = true;

  // Append user message
  appendMessage({ role: 'user', content: query });

  // Show typing indicator
  const typingId = appendTypingIndicator();

  try {
    const sessionId = getSessionId();
    const result = await apiQuery(query, activeDocId, sessionId);

    removeTypingIndicator(typingId);
    appendMessage({
      role: 'assistant',
      content: result.answer,
      citations: result.citations || [],
      query_type: result.query_type,
    });
  } catch (err) {
    removeTypingIndicator(typingId);
    appendMessage({
      role: 'assistant',
      content: `⚠️ Error: ${err.message}`,
      citations: [],
    });
    showToast(`Query failed: ${err.message}`, 'error');
  } finally {
    sendBtn.disabled = false;
    chatInput.focus();
  }
}

// ── Message rendering ──────────────────────────────────────────────────────────

/**
 * Add a message to history, render it, and scroll to bottom.
 * @param {{ role: string, content: string, citations?: Array, query_type?: string }} msg
 */
function appendMessage(msg) {
  chatHistory.push(msg);
  saveChatHistory();
  renderMessage(msg, true);
  scrollToBottom();
}

/** Re-render all messages (called when switching documents). */
function renderChatMessages() {
  chatMessages.innerHTML = '';
  if (chatHistory.length === 0) {
    chatMessages.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">💬</div>
        <p>Ask anything about your contract</p>
        <span>Try: "What are the termination clauses?" or "Flag any risky terms."</span>
      </div>`;
    return;
  }
  chatHistory.forEach(msg => renderMessage(msg, false));
  scrollToBottom();
}

/**
 * Render a single message bubble into the chat panel.
 * @param {object} msg
 * @param {boolean} animate  whether to add a fade-in class
 */
function renderMessage(msg, animate) {
  // Remove empty state placeholder if present
  const emptyState = chatMessages.querySelector('.empty-state');
  if (emptyState) emptyState.remove();

  const row = document.createElement('div');
  row.className = `message-row ${msg.role}${animate ? ' new-msg' : ''}`;

  if (msg.role === 'user') {
    row.innerHTML = `<div class="bubble user">${escapeHtml(msg.content)}</div>`;
  } else {
    // AI message — convert simple markdown-like formatting
    const formatted = formatMarkdown(msg.content);
    let citationHtml = '';

    if (msg.citations && msg.citations.length > 0) {
      const pills = msg.citations.map(c => `
        <div class="citation-pill" title="${escapeHtml(c.clause_excerpt)}">
          <span class="page-tag">p.${c.page_number}</span>
          <span>${escapeHtml(truncate(c.clause_excerpt, 55))}</span>
        </div>
      `).join('');
      citationHtml = `<div class="citations-wrap">${pills}</div>`;
    }

    row.innerHTML = `
      <div class="ai-avatar">🤖</div>
      <div>
        <div class="bubble ai">${formatted}</div>
        ${citationHtml}
      </div>`;
  }

  chatMessages.appendChild(row);
}

// ── Typing indicator ───────────────────────────────────────────────────────────

let typingCounter = 0;

function appendTypingIndicator() {
  const id = `typing-${++typingCounter}`;
  const row = document.createElement('div');
  row.className = 'message-row ai';
  row.id = id;
  row.innerHTML = `
    <div class="ai-avatar">🤖</div>
    <div class="bubble ai">
      <div class="typing-indicator">
        <span></span><span></span><span></span>
      </div>
    </div>`;
  chatMessages.appendChild(row);
  scrollToBottom();
  return id;
}

function removeTypingIndicator(id) {
  const el = document.getElementById(id);
  if (el) el.remove();
}

// ── Persistence ────────────────────────────────────────────────────────────────

function saveChatHistory() {
  if (!activeDocId) return;
  try {
    localStorage.setItem(`messages_${activeDocId}`, JSON.stringify(chatHistory));
  } catch (_) { /* storage full — silently ignore */ }
}

// ── Utilities ──────────────────────────────────────────────────────────────────

function scrollToBottom() {
  requestAnimationFrame(() => {
    chatMessages.scrollTop = chatMessages.scrollHeight;
  });
}

/** Minimal markdown renderer: bold, italic, inline code, line breaks. */
function formatMarkdown(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`(.+?)`/g, '<code style="background:var(--card-border);padding:1px 5px;border-radius:3px;font-size:12px;">$1</code>')
    .replace(/\n/g, '<br>');
}

/** Truncate a string to maxLen characters, appending ellipsis if needed. */
function truncate(str, maxLen) {
  if (!str) return '';
  return str.length <= maxLen ? str : str.slice(0, maxLen) + '…';
}