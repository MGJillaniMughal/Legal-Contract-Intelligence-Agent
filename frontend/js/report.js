// ── DOM refs ───────────────────────────────────────────────────────────────────
const genReportBtn  = document.getElementById('gen-report-btn');
const dlPdfBtn      = document.getElementById('dl-pdf-btn');
const reportBody    = document.getElementById('report-body');

// Store the last generated markdown
let lastReportMarkdown = '';

// ── Generate ───────────────────────────────────────────────────────────────────

genReportBtn.addEventListener('click', generateReport);

async function generateReport() {
  if (!activeDocId) {
    showToast('Please select a document first.', 'error');
    return;
  }

  genReportBtn.disabled = true;
  genReportBtn.textContent = '⏳ Generating…';
  dlPdfBtn.style.display = 'none';
  reportBody.innerHTML = `
    <div class="empty-state">
      <div class="empty-icon" style="animation:spin 1.5s linear infinite;">⚙️</div>
      <p>Analysing clauses and assessing risk…</p>
      <span>This may take 15–30 seconds for long contracts.</span>
    </div>`;

  // CSS spin keyframe
  if (!document.getElementById('spin-style')) {
    const s = document.createElement('style');
    s.id = 'spin-style';
    s.textContent = '@keyframes spin { from{transform:rotate(0deg)} to{transform:rotate(360deg)} }';
    document.head.appendChild(s);
  }

  try {
    const result = await apiRiskReport(activeDocId);
    lastReportMarkdown = result.report_markdown;

    renderReport(result.report_markdown, result.overall_risk);
    dlPdfBtn.style.display = 'inline-flex';
    showToast(`Risk report generated — Overall: ${result.overall_risk}`, 'success');
  } catch (err) {
    reportBody.innerHTML = `<p style="color:var(--red);">⚠️ Report generation failed: ${escapeHtml(err.message)}</p>`;
    showToast(`Report failed: ${err.message}`, 'error');
  } finally {
    genReportBtn.disabled = false;
    genReportBtn.textContent = '🔍 Generate Risk Report';
  }
}

// ── Render ─────────────────────────────────────────────────────────────────────

/**
 * Convert Markdown to HTML and inject coloured risk badges.
 * @param {string} markdown
 * @param {string} overallRisk  LOW | MEDIUM | HIGH
 */
function renderReport(markdown, overallRisk) {
  // Basic Markdown → HTML conversion
  let html = markdownToHtml(markdown);

  // Inject risk badge spans for **[HIGH]**, **[MEDIUM]**, **[LOW]** patterns
  html = html.replace(/\b(HIGH)\b/g, '<span class="risk-HIGH">HIGH</span>');
  html = html.replace(/\b(MEDIUM)\b/g, '<span class="risk-MEDIUM">MEDIUM</span>');
  html = html.replace(/\b(LOW)\b/g, '<span class="risk-LOW">LOW</span>');

  reportBody.innerHTML = html;
}

// ── Download as PDF ────────────────────────────────────────────────────────────

dlPdfBtn.addEventListener('click', downloadPdf);

function downloadPdf() {
  const printWin = window.open('', '_blank');
  if (!printWin) { showToast('Pop-up blocked. Please allow pop-ups to download PDF.', 'error'); return; }

  const doc = documents.find(d => d.id === activeDocId);
  const title = doc ? `Risk Report — ${doc.filename}` : 'Risk Report';

  printWin.document.write(`
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="UTF-8">
      <title>${escapeHtml(title)}</title>
      <style>
        body { font-family: 'Inter', Arial, sans-serif; line-height: 1.7; color: #1a1a2e; padding: 40px; max-width: 900px; margin: 0 auto; }
        h1 { font-size: 22px; font-weight: 700; margin-bottom: 4px; }
        h2 { font-size: 13px; color: #555; font-weight: 400; margin-bottom: 20px; }
        h3 { font-size: 15px; font-weight: 600; color: #1d4ed8; border-bottom: 1px solid #e5e7eb; padding-bottom: 5px; margin: 20px 0 10px; }
        p, li { font-size: 13.5px; color: #374151; }
        strong { color: #111827; }
        hr { border: none; border-top: 1px solid #e5e7eb; margin: 14px 0; }
        .risk-HIGH   { background: #fee2e2; color: #b91c1c; padding: 2px 7px; border-radius: 10px; font-size: 11px; font-weight: 700; }
        .risk-MEDIUM { background: #fef3c7; color: #92400e; padding: 2px 7px; border-radius: 10px; font-size: 11px; font-weight: 700; }
        .risk-LOW    { background: #dcfce7; color: #166534; padding: 2px 7px; border-radius: 10px; font-size: 11px; font-weight: 700; }
        @media print { body { padding: 20px; } }
      </style>
    </head>
    <body>${reportBody.innerHTML}</body>
    </html>
  `);

  printWin.document.close();
  printWin.onload = () => {
    printWin.focus();
    printWin.print();
  };
}

// ── Markdown renderer ──────────────────────────────────────────────────────────

/**
 * Minimal Markdown → HTML converter sufficient for the risk report structure.
 * Handles: h1-h3, bold, italic, hr, ordered + unordered lists, paragraphs.
 * @param {string} md
 * @returns {string}
 */
function markdownToHtml(md) {
  const lines = md.split('\n');
  const out = [];
  let inList = false;
  let listType = '';

  function closeList() {
    if (inList) { out.push(`</${listType}>`); inList = false; listType = ''; }
  }

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    if (/^### (.+)/.test(line)) {
      closeList();
      out.push(`<h3>${escapeHtml(line.slice(4).trim())}</h3>`);
    } else if (/^## (.+)/.test(line)) {
      closeList();
      out.push(`<h2>${escapeHtml(line.slice(3).trim())}</h2>`);
    } else if (/^# (.+)/.test(line)) {
      closeList();
      out.push(`<h1>${escapeHtml(line.slice(2).trim())}</h1>`);
    } else if (/^---+$/.test(line.trim())) {
      closeList();
      out.push('<hr>');
    } else if (/^\d+\. (.+)/.test(line)) {
      if (!inList || listType !== 'ol') { closeList(); out.push('<ol>'); inList = true; listType = 'ol'; }
      out.push(`<li>${inlineFormat(line.replace(/^\d+\. /, ''))}</li>`);
    } else if (/^[-*] (.+)/.test(line)) {
      if (!inList || listType !== 'ul') { closeList(); out.push('<ul>'); inList = true; listType = 'ul'; }
      out.push(`<li>${inlineFormat(line.replace(/^[-*] /, ''))}</li>`);
    } else if (line.trim() === '') {
      closeList();
      out.push('');
    } else {
      closeList();
      out.push(`<p>${inlineFormat(line)}</p>`);
    }
  }
  closeList();
  return out.join('\n');
}

function inlineFormat(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`(.+?)`/g, '<code>$1</code>');
}