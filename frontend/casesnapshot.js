// Freeze the investigator's currently loaded graph as case evidence.
// Network facts remain the records already loaded into FC; analyst links and memos
// are preserved in distinct fields and are not promoted to observed transfers.
'use strict';

function buildCaseGraphSnapshot(canvas) {
  if (!canvas || canvas.kind !== 'canvas' || !Array.isArray(canvas.nodes) || !Array.isArray(canvas.transfers)) {
    throw new Error('The current canvas is not available for snapshotting.');
  }
  const edges = canvas.transfers.map(transfer => ({
    ...transfer,
    evidence_type: 'observed_transfer'
  }));
  return {
    schema_version: 1,
    graph: {
      kind: 'canvas',
      version: Number.isInteger(canvas.version) ? canvas.version : null,
      network: canvas.network || null,
      seed: canvas.seed || null,
      exported_at: canvas.exported_at || null,
      nodes: canvas.nodes,
      edges,
      analyst_links: Array.isArray(canvas.links) ? canvas.links : [],
      analyst_memos: Array.isArray(canvas.memos) ? canvas.memos : [],
      collapsed: Array.isArray(canvas.collapsed) ? canvas.collapsed : [],
      statement: canvas.statement || null
    }
  };
}

function setCaseSnapshotUiState(button, status, state, message) {
  const states = {
    loading: {button: 'Freezing snapshot…', status: 'message', disabled: true},
    success: {button: 'Freeze graph to case evidence', status: 'message success', disabled: false},
    error: {button: 'Freeze graph to case evidence', status: 'message error', disabled: false}
  };
  const config = states[state];
  if (!config) throw new Error('Unknown snapshot UI state.');
  button.disabled = config.disabled;
  button.textContent = config.button;
  status.className = config.status;
  status.textContent = String(message || '');
}

async function postCaseGraphSnapshot(apiCall, caseId, canvas) {
  const id = typeof caseId === 'string' ? caseId.trim() : '';
  if (!id || id.length > 200) throw new Error('Enter a valid existing case ID (1–200 characters).');
  const snapshot = buildCaseGraphSnapshot(canvas);
  return apiCall('/api/v1/cases/' + encodeURIComponent(id) + '/evidence/snapshots', {
    method: 'POST', body: JSON.stringify(snapshot)
  });
}

(function initCaseGraphSnapshot() {
  const save = document.getElementById('fcSave');
  if (!save || document.getElementById('fcFreezeSnapshot')) return;
  const button = document.createElement('button');
  button.id = 'fcFreezeSnapshot';
  button.type = 'button';
  button.className = 'btn secondary';
  button.textContent = 'Freeze graph to case evidence';
  button.setAttribute('aria-describedby', 'fcFreezeSnapshotStatus');
  save.after(button);
  const status = document.createElement('div');
  status.id = 'fcFreezeSnapshotStatus';
  status.className = 'message hidden';
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  save.parentNode.appendChild(status);

  button.addEventListener('click', async () => {
    if (button.disabled) return;
    let current;
    try {
      if (!FC.seed || !FC.nodes.size) throw new Error('Load or open a graph before freezing a snapshot.');
      const caseId = window.prompt('Enter the existing case ID for this snapshot. The server will verify your case access.');
      if (caseId === null) return;
      const id = caseId.trim();
      if (!id || id.length > 200) throw new Error('Enter a valid existing case ID (1–200 characters).');
      current = buildCaseGraphSnapshot(fcExportObject());
      if (!window.confirm('Freeze ' + current.graph.nodes.length + ' graph node(s) and ' + current.graph.edges.length +
          ' observed transfer(s) as case evidence? Analyst links and memos remain separately labelled. Review the current graph before continuing.')) return;
      setCaseSnapshotUiState(button, status, 'loading', 'Saving the current graph snapshot to the case evidence vault…');
      const result = await postCaseGraphSnapshot(api, id, fcExportObject());
      const digest = typeof result.sha256 === 'string' && /^[a-f0-9]{64}$/i.test(result.sha256) ? result.sha256 : 'Digest unavailable in response';
      const snapshotId = typeof result.snapshot_id === 'string' ? result.snapshot_id : 'Snapshot ID unavailable in response';
      setCaseSnapshotUiState(button, status, 'success', 'Snapshot saved as case evidence. ID: ' + snapshotId + ' · SHA-256: ' + digest +
        ' · ' + (Number.isSafeInteger(result.size_bytes) ? result.size_bytes + ' bytes' : 'size unavailable') +
        '. This records the submitted graph; it does not establish ownership, control, or wrongdoing.');
    } catch (error) {
      setCaseSnapshotUiState(button, status, 'error', error && error.message ? error.message : 'Snapshot could not be saved. The graph remains unchanged.');
    } finally {
      button.disabled = false;
      button.textContent = 'Freeze graph to case evidence';
    }
  });
})();
