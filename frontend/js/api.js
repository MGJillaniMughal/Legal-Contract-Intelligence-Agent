const API_BASE = '';   // same origin; update if backend is on a different host

/**
 * Core fetch wrapper with error handling.
 * @param {string} url
 * @param {RequestInit} options
 * @returns {Promise<any>}
 */
async function apiFetch(url, options = {}) {
  let response;
  try {
    response = await fetch(API_BASE + url, options);
  } catch (networkErr) {
    throw new Error(`Network error: ${networkErr.message}`);
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      detail = body.detail || JSON.stringify(body);
    } catch (_) { /* ignore parse error */ }
    throw new Error(detail);
  }

  return response.json();
}

// ── Documents ──────────────────────────────────────────────────────────────────

/**
 * Upload a PDF file for ingestion.
 * @param {File} file
 * @param {function(number): void} [onProgress]  callback with 0-100 progress value
 * @returns {Promise<{doc_id, filename, total_pages, total_chunks, message}>}
 */
async function apiUploadDocument(file, onProgress) {
  const formData = new FormData();
  formData.append('file', file);

  // Use XMLHttpRequest to get upload progress events
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_BASE}/api/documents/upload`);

    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) {
        onProgress(Math.round((e.loaded / e.total) * 100));
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch (e) {
          reject(new Error('Invalid response from server.'));
        }
      } else {
        let msg = `HTTP ${xhr.status}`;
        try {
          const body = JSON.parse(xhr.responseText);
          msg = body.detail || msg;
        } catch (_) {}
        reject(new Error(msg));
      }
    };

    xhr.onerror = () => reject(new Error('Upload failed due to a network error.'));
    xhr.send(formData);
  });
}

/**
 * Fetch the list of all ingested documents.
 * @returns {Promise<Array<{id, filename, total_pages, total_chunks, upload_timestamp, status}>>}
 */
async function apiListDocuments() {
  return apiFetch('/api/documents/');
}

/**
 * Delete a document by its UUID.
 * @param {string} docId
 * @returns {Promise<{message, doc_id}>}
 */
async function apiDeleteDocument(docId) {
  return apiFetch(`/api/documents/${docId}`, { method: 'DELETE' });
}

// ── Query ──────────────────────────────────────────────────────────────────────

/**
 * Send a query against a specific document.
 * @param {string} query
 * @param {string} docId
 * @param {string} sessionId
 * @returns {Promise<{answer, citations, query_type, session_id}>}
 */
async function apiQuery(query, docId, sessionId) {
  return apiFetch('/api/query', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, doc_id: docId, session_id: sessionId }),
  });
}

// ── Reports ────────────────────────────────────────────────────────────────────

/**
 * Request a full risk report for a document.
 * @param {string} docId
 * @returns {Promise<{doc_id, filename, report_markdown, overall_risk, generated_at}>}
 */
async function apiRiskReport(docId) {
  return apiFetch('/api/reports/risk', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ doc_id: docId }),
  });
}

// ── Health ─────────────────────────────────────────────────────────────────────

/**
 * Check backend health.
 * @returns {Promise<{status, app_env, database, pinecone}>}
 */
async function apiHealth() {
  return apiFetch('/api/health');
}