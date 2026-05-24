
// ── State ──────────────────────────────────────────────────────────────────────
let documents = [];         // full document list from server
let activeDocId = null;     // currently selected document UUID

// ── DOM refs ───────────────────────────────────────────────────────────────────
const uploadArea    = document.getElementById('upload-area');
const fileInput     = document.getElementById('file-input');
const docList       = document.getElementById('doc-list');
const docsTableBody = document.getElementById('docs-table-body');
const activeDocName = document.getElementById('active-doc-name');
const progressWrap  = document.getElementById('upload-progress-wrap');
const progressBar   = document.getElementById('progress-bar');

// ── Initialisation ─────────────────────────────────────────────────────────────

/** Load documents from the API and restore previously active doc from storage. */
async function initDocuments() {
  const savedId = localStorage.getItem('active_doc_id');
  try {
    documents = await apiListDocuments();
    renderDocList();
    renderDocsTable();
    // Restore active doc if it still exists
    if (savedId && documents.find(d => d.id === savedId)) {
      setActiveDoc(savedId);
    } else if (documents.length > 0) {
      setActiveDoc(documents[0].id);
    }
  } catch (err) {
    showToast(`Failed to load documents: ${err.message}`, 'error');
  }
}

// ── Upload ─────────────────────────────────────────────────────────────────────

/** Trigger the hidden file input when the upload area is clicked. */
uploadArea.addEventListener('click', () => fileInput.click());

fileInput.addEventListener('change', (e) => {
  const file = e.target.files[0];
  if (file) handleFileUpload(file);
  fileInput.value = '';   // reset so same file can be re-uploaded
});

uploadArea.addEventListener('dragover', (e) => {
  e.preventDefault();
  uploadArea.classList.add('drag-over');
});
uploadArea.addEventListener('dragleave', () => uploadArea.classList.remove('drag-over'));
uploadArea.addEventListener('drop', (e) => {
  e.preventDefault();
  uploadArea.classList.remove('drag-over');
  const file = e.dataTransfer.files[0];
  if (file) handleFileUpload(file);
});

/**
 * Upload a PDF file, showing progress in the sidebar.
 * @param {File} file
 */
async function handleFileUpload(file) {
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    showToast('Only PDF files are supported.', 'error');
    return;
  }

  // Show progress bar
  progressWrap.style.display = 'block';
  progressBar.style.width = '0%';
  uploadArea.style.pointerEvents = 'none';

  try {
    const result = await apiUploadDocument(file, (pct) => {
      progressBar.style.width = `${pct}%`;
    });

    showToast(`✅ "${result.filename}" ingested (${result.total_pages} pages, ${result.total_chunks} chunks)`, 'success');

    // Refresh doc list and select the new document
    documents = await apiListDocuments();
    renderDocList();
    renderDocsTable();
    setActiveDoc(result.doc_id);
  } catch (err) {
    showToast(`Upload failed: ${err.message}`, 'error');
  } finally {
    progressWrap.style.display = 'none';
    uploadArea.style.pointerEvents = 'auto';
  }
}

// ── Render helpers ─────────────────────────────────────────────────────────────

/** Re-render the sidebar document list. */
function renderDocList() {
  if (documents.length === 0) {
    docList.innerHTML = '<p style="font-size:11px;color:var(--text-muted);padding:10px 12px;">No documents yet. Upload a PDF to begin.</p>';
    return;
  }

  docList.innerHTML = documents.map(doc => `
    <div class="doc-item ${doc.id === activeDocId ? 'active' : ''}"
         data-id="${doc.id}"
         onclick="setActiveDoc('${doc.id}')">
      <div class="doc-status-dot"></div>
      <div class="doc-info">
        <div class="doc-name" title="${escapeHtml(doc.filename)}">${escapeHtml(doc.filename)}</div>
        <div class="doc-meta">${doc.total_pages} pages · ${doc.total_chunks} chunks</div>
      </div>
      <button class="doc-delete" title="Delete document"
              onclick="event.stopPropagation(); confirmDeleteDoc('${doc.id}', '${escapeHtml(doc.filename)}')">✕</button>
    </div>
  `).join('');
}

/** Re-render the Documents tab table. */
function renderDocsTable() {
  if (documents.length === 0) {
    docsTableBody.innerHTML = `
      <tr>
        <td colspan="6" style="text-align:center;color:var(--text-muted);padding:28px;">
          No documents uploaded yet.
        </td>
      </tr>`;
    return;
  }

  docsTableBody.innerHTML = documents.map(doc => `
    <tr>
      <td>${escapeHtml(doc.filename)}</td>
      <td>${doc.total_pages}</td>
      <td>${doc.total_chunks}</td>
      <td>${formatDate(doc.upload_timestamp)}</td>
      <td><span class="status-badge status-${doc.status}">${doc.status}</span></td>
      <td>
        <button class="action-btn btn-select" onclick="setActiveDoc('${doc.id}'); switchTab('chat')">Select</button>
        <button class="action-btn btn-delete" onclick="confirmDeleteDoc('${doc.id}', '${escapeHtml(doc.filename)}')">Delete</button>
      </td>
    </tr>
  `).join('');
}

// ── Active document ────────────────────────────────────────────────────────────

/**
 * Set the active document, update UI, and persist to localStorage.
 * @param {string} docId
 */
function setActiveDoc(docId) {
  activeDocId = docId;
  localStorage.setItem('active_doc_id', docId);

  const doc = documents.find(d => d.id === docId);
  if (doc) {
    activeDocName.textContent = `📄 ${doc.filename}`;
  }

  // Ensure correct session ID per document
  if (!localStorage.getItem(`session_${docId}`)) {
    localStorage.setItem(`session_${docId}`, crypto.randomUUID());
  }

  renderDocList();   // update active highlight
}

/** Return the session ID for the active document. */
function getSessionId() {
  if (!activeDocId) return crypto.randomUUID();
  return localStorage.getItem(`session_${activeDocId}`) || crypto.randomUUID();
}

// ── Delete ─────────────────────────────────────────────────────────────────────

/**
 * Confirm and delete a document.
 * @param {string} docId
 * @param {string} filename
 */
async function confirmDeleteDoc(docId, filename) {
  if (!confirm(`Delete "${filename}" and all its vectors? This cannot be undone.`)) return;

  try {
    await apiDeleteDocument(docId);
    showToast(`"${filename}" deleted.`, 'success');

    documents = documents.filter(d => d.id !== docId);
    if (activeDocId === docId) {
      activeDocId = documents.length > 0 ? documents[0].id : null;
      if (activeDocId) setActiveDoc(activeDocId);
      else activeDocName.textContent = 'No document selected';
    }

    renderDocList();
    renderDocsTable();

    // Clear stored messages for this doc
    localStorage.removeItem(`messages_${docId}`);
    localStorage.removeItem(`session_${docId}`);
  } catch (err) {
    showToast(`Delete failed: ${err.message}`, 'error');
  }
}

// ── Utilities ──────────────────────────────────────────────────────────────────

/** Escape HTML special characters to prevent XSS. */
function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/** Format an ISO timestamp string to a human-readable local date. */
function formatDate(iso) {
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      year: 'numeric', month: 'short', day: 'numeric',
    });
  } catch (_) {
    return iso;
  }
}