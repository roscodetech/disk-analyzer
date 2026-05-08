// Disk Analyzer — frontend logic
(() => {
  'use strict';

  // -------------------- helpers --------------------
  const $ = (id) => document.getElementById(id);
  const api = () => window.pywebview && window.pywebview.api;

  function fmtSize(bytes) {
    if (bytes == null || isNaN(bytes)) return '–';
    const u = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
    let i = 0; let n = Number(bytes);
    while (Math.abs(n) >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return `${n < 10 && i > 0 ? n.toFixed(1) : Math.round(n)} ${u[i]}`;
  }
  function fmtDate(ts) {
    if (!ts) return '';
    const d = new Date(ts * 1000);
    return d.toLocaleDateString();
  }
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }
  function setStatus(left, right) {
    if (left !== undefined) $('statusLeft').innerHTML = left;
    if (right !== undefined) $('statusRight').innerHTML = right ?? '';
  }
  function tilePalette(idx) {
    const p = ['--tile-1','--tile-2','--tile-3','--tile-4','--tile-5','--tile-6'];
    return getComputedStyle(document.documentElement).getPropertyValue(p[idx % p.length]).trim();
  }

  // -------------------- state --------------------
  const state = {
    rootTree: null,         // top-level scan
    currentNode: null,      // currently displayed (drill-down)
    suggestions: [],
    selectedSugg: new Set(),
    largeFiles: [],
    selectedLarge: new Set(),
    pollHandle: null,
  };

  // -------------------- waiting for API --------------------
  function whenApiReady(cb) {
    if (api()) return cb();
    window.addEventListener('pywebviewready', cb);
  }

  // -------------------- tabs --------------------
  document.querySelectorAll('.tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach((b) => b.classList.remove('active'));
      document.querySelectorAll('.pane').forEach((p) => p.classList.remove('active'));
      btn.classList.add('active');
      const tab = btn.dataset.tab;
      $(`${tab}-pane`).classList.add('active');
      if (tab === 'disks') refreshDisks();
    });
  });

  // -------------------- path bar --------------------
  $('pickBtn').addEventListener('click', async () => {
    const p = await api().pick_folder();
    if (p) $('pathInput').value = p;
  });
  $('homeBtn').addEventListener('click', async () => {
    const h = await api().home_dir();
    if (h) $('pathInput').value = h;
  });
  $('cBtn').addEventListener('click', () => { $('pathInput').value = 'C:\\'; });
  $('scanBtn').addEventListener('click', startScan);
  $('pathInput').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') startScan();
  });

  // -------------------- scan --------------------
  async function startScan() {
    const path = $('pathInput').value.trim();
    if (!path) { setStatus('Enter a path first.'); return; }

    setStatus(`<span class="spinner"></span>Starting scan of <code>${escapeHtml(path)}</code>…`);
    $('scanBtn').disabled = true;

    const res = await api().scan_async(path);
    if (res.error) {
      setStatus(`Error: ${escapeHtml(res.error)}`);
      $('scanBtn').disabled = false;
      return;
    }

    if (state.pollHandle) clearInterval(state.pollHandle);
    state.pollHandle = setInterval(pollScan, 400);
  }

  async function pollScan() {
    const status = await api().scan_status();
    if (!status.done) {
      setStatus(
        `<span class="spinner"></span>Scanning · ${status.files_seen.toLocaleString()} files seen`,
        `<span style="font-family:monospace">${escapeHtml(truncMid(status.current || '', 80))}</span>`
      );
      return;
    }
    clearInterval(state.pollHandle);
    state.pollHandle = null;
    $('scanBtn').disabled = false;

    if (status.error) {
      setStatus(`Error: ${escapeHtml(status.error)}`);
      return;
    }
    const result = await api().scan_result(2);
    if (result.error) {
      setStatus(`Error: ${escapeHtml(result.error)}`);
      return;
    }
    state.rootTree = result.tree;
    state.currentNode = result.tree;
    setStatus(`Scan complete: <strong>${fmtSize(result.tree.size)}</strong> across ${result.tree.file_count.toLocaleString()} files.`, '');
    renderTreePane(result.tree);
  }

  function truncMid(s, max) {
    if (!s || s.length <= max) return s;
    const head = Math.ceil(max / 2) - 2;
    const tail = Math.floor(max / 2) - 2;
    return s.slice(0, head) + '…' + s.slice(-tail);
  }

  // -------------------- treemap --------------------
  function renderTreePane(node) {
    state.currentNode = node;
    renderBreadcrumb(node);
    renderTreeMeta(node);
    renderTreemap(node);
    renderTreeTable(node);
  }

  function renderBreadcrumb(node) {
    const root = state.rootTree;
    if (!root) return;
    // Build breadcrumb from rootTree.path → node.path
    const rp = root.path.replace(/\\$/, '');
    const np = node.path;
    let rest = np.slice(rp.length).replace(/^[\\/]/, '');
    const segs = rest ? rest.split(/[\\/]/) : [];

    const el = $('breadcrumb');
    el.innerHTML = '';

    const mkCrumb = (label, path, isCurrent) => {
      const b = document.createElement('button');
      b.className = 'crumb' + (isCurrent ? ' current' : '');
      b.textContent = label;
      if (!isCurrent) b.addEventListener('click', () => drillTo(path));
      return b;
    };

    el.appendChild(mkCrumb(rp, rp, segs.length === 0));
    let acc = rp;
    segs.forEach((s, i) => {
      const sep = document.createElement('span');
      sep.className = 'sep';
      sep.textContent = '\\';
      el.appendChild(sep);
      acc = acc + '\\' + s;
      el.appendChild(mkCrumb(s, acc, i === segs.length - 1));
    });
  }

  function renderTreeMeta(node) {
    $('treeMeta').textContent = `${fmtSize(node.size)} · ${node.file_count.toLocaleString()} files`;
  }

  async function drillTo(path) {
    if (!state.rootTree) return;
    const np = path.replace(/\\+$/, '');
    const rp = state.rootTree.path.replace(/\\+$/, '');
    if (np.toLowerCase() === rp.toLowerCase()) {
      renderTreePane(state.rootTree);
      return;
    }
    const res = await api().get_children(path, 1);
    if (res.error) { setStatus(`Error: ${escapeHtml(res.error)}`); return; }
    renderTreePane(res.node);
  }

  function squarify(items, x, y, w, h) {
    if (!items.length || w <= 0 || h <= 0) return [];
    const total = items.reduce((s, i) => s + Math.max(i.size, 0), 0);
    if (total === 0) return [];
    // scale items to area
    const scaled = items.map((it) => ({ ...it, _area: (it.size / total) * w * h }));

    const result = [];
    let remaining = [...scaled];
    let rx = x, ry = y, rw = w, rh = h;

    function worst(row, side) {
      const sum = row.reduce((s, r) => s + r._area, 0);
      let mx = -Infinity, mn = Infinity;
      for (const r of row) { if (r._area > mx) mx = r._area; if (r._area < mn) mn = r._area; }
      const sideSq = side * side;
      const sumSq = sum * sum;
      return Math.max((sideSq * mx) / sumSq, sumSq / (sideSq * mn));
    }

    while (remaining.length) {
      const side = Math.min(rw, rh);
      if (side <= 0) break;
      let row = [remaining[0]];
      let i = 1;
      while (i < remaining.length) {
        const candidate = [...row, remaining[i]];
        if (worst(candidate, side) <= worst(row, side)) {
          row = candidate; i++;
        } else break;
      }
      const rowSum = row.reduce((s, r) => s + r._area, 0);
      if (rw >= rh) {
        // vertical strip on the left
        const stripW = rowSum / rh;
        let cy = ry;
        for (const it of row) {
          const ih = it._area / stripW;
          result.push({ ...it, x: rx, y: cy, w: stripW, h: ih });
          cy += ih;
        }
        rx += stripW; rw -= stripW;
      } else {
        const stripH = rowSum / rw;
        let cx = rx;
        for (const it of row) {
          const iw = it._area / stripH;
          result.push({ ...it, x: cx, y: ry, w: iw, h: stripH });
          cx += iw;
        }
        ry += stripH; rh -= stripH;
      }
      remaining = remaining.slice(row.length);
    }
    return result;
  }

  function renderTreemap(node) {
    const el = $('treemap');
    el.innerHTML = '';
    const children = (node.children || []).filter((c) => c.size > 0);
    if (!children.length) {
      el.innerHTML = '<div class="empty-state"><div class="empty-title">Nothing to show</div><div class="empty-sub">This folder is empty or all items have zero size.</div></div>';
      return;
    }
    const rect = el.getBoundingClientRect();
    const items = children.slice(0, 200); // cap for perf
    const laid = squarify(items, 1, 1, Math.max(rect.width - 2, 0), Math.max(rect.height - 2, 0));
    laid.forEach((r, idx) => {
      const div = document.createElement('div');
      div.className = 'tile' + (r.is_dir ? ' dir' : '') + (r.error ? ' error' : '');
      div.style.left = r.x + 'px';
      div.style.top = r.y + 'px';
      div.style.width = Math.max(r.w - 2, 0) + 'px';
      div.style.height = Math.max(r.h - 2, 0) + 'px';
      if (!r.error) div.style.background = tilePalette(idx);
      div.title = `${r.path}\n${fmtSize(r.size)}`;
      if (r.w > 60 && r.h > 30) {
        div.innerHTML =
          `<div class="tile-name">${escapeHtml(r.name)}</div>` +
          `<div class="tile-size">${fmtSize(r.size)}</div>`;
      } else if (r.w > 32 && r.h > 16) {
        div.innerHTML = `<div class="tile-name">${escapeHtml(r.name)}</div>`;
      }
      div.addEventListener('click', () => {
        if (r.is_dir) drillTo(r.path);
      });
      el.appendChild(div);
    });
  }

  function renderTreeTable(node) {
    const tb = $('treeTableBody');
    tb.innerHTML = '';
    const total = node.size || 1;
    const children = (node.children || []).slice(0, 500);
    for (const c of children) {
      const tr = document.createElement('tr');
      if (c.is_dir) tr.classList.add('is-dir');
      const pct = Math.min(100, (c.size / total) * 100);
      const icon = c.is_dir ? '📁' : '📄';
      tr.innerHTML =
        `<td class="col-name" title="${escapeHtml(c.path)}"><span class="icon">${icon}</span>${escapeHtml(c.name)}</td>` +
        `<td class="col-size">${fmtSize(c.size)}</td>` +
        `<td class="col-bar"><div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div></td>`;
      tr.addEventListener('click', () => {
        if (c.is_dir) drillTo(c.path);
      });
      tr.addEventListener('contextmenu', (e) => {
        e.preventDefault();
        api().open_in_explorer(c.path);
      });
      tb.appendChild(tr);
    }
  }

  // -------------------- suggestions --------------------
  $('suggLoadBtn').addEventListener('click', loadSuggestions);
  $('cleanBtn').addEventListener('click', confirmCleanSelected);

  async function loadSuggestions() {
    $('suggLoadBtn').disabled = true;
    $('suggestionsList').innerHTML =
      '<div class="empty-state"><div class="empty-title"><span class="spinner"></span>Scanning safe locations…</div><div class="empty-sub">Looking at temp, browser caches, dev tool caches, recycle bin, and stale node_modules.</div></div>';
    setStatus('<span class="spinner"></span>Finding cleanup candidates…');
    const res = await api().get_suggestions();
    $('suggLoadBtn').disabled = false;
    if (res.error) {
      setStatus(`Error: ${escapeHtml(res.error)}`);
      return;
    }
    state.suggestions = res.suggestions || [];
    state.selectedSugg.clear();
    renderSuggestions();
    const total = state.suggestions.reduce((s, x) => s + x.size, 0);
    $('suggSummary').textContent = `Found ${state.suggestions.length} candidates · ${fmtSize(total)} total reclaimable`;
    $('suggBadge').textContent = state.suggestions.length || '';
    setStatus(`Cleanup scan complete. ${fmtSize(total)} potentially reclaimable across ${state.suggestions.length} items.`);
    updateSuggSelection();
  }

  function renderSuggestions() {
    const el = $('suggestionsList');
    el.innerHTML = '';
    if (!state.suggestions.length) {
      el.innerHTML = '<div class="empty-state"><div class="empty-title">Nothing found</div><div class="empty-sub">Either everything is already clean, or these tools haven\'t cached anything yet.</div></div>';
      return;
    }
    // group by category
    const byCat = new Map();
    for (const s of state.suggestions) {
      if (!byCat.has(s.category)) byCat.set(s.category, []);
      byCat.get(s.category).push(s);
    }
    for (const [cat, items] of byCat) {
      const total = items.reduce((sum, x) => sum + x.size, 0);
      const cat_el = document.createElement('div');
      cat_el.className = 'sugg-cat';
      cat_el.innerHTML =
        `<div class="sugg-cat-header">
          <div class="sugg-cat-title">${escapeHtml(cat)}</div>
          <div class="sugg-cat-total">${fmtSize(total)}</div>
        </div>`;
      for (const s of items) {
        const id = `s_${btoa(s.path).replace(/[^a-zA-Z0-9]/g, '')}`;
        const row = document.createElement('div');
        row.className = 'sugg-item';
        row.innerHTML =
          `<input type="checkbox" id="${id}" data-path="${escapeHtml(s.path)}" />
           <div class="sugg-info">
             <div class="sugg-label">${escapeHtml(s.label)}</div>
             <div class="sugg-path" title="${escapeHtml(s.path)}">${escapeHtml(s.path)}</div>
             ${s.note ? `<div class="sugg-note">${escapeHtml(s.note)}</div>` : ''}
           </div>
           <span class="sugg-conf ${s.confidence}">${s.confidence}</span>
           <span class="sugg-size">${fmtSize(s.size)}</span>
           <button class="sugg-open" title="Open in Explorer">Open</button>`;
        const cb = row.querySelector('input');
        cb.addEventListener('change', () => {
          if (cb.checked) state.selectedSugg.add(s.path);
          else state.selectedSugg.delete(s.path);
          updateSuggSelection();
        });
        row.querySelector('.sugg-open').addEventListener('click', (e) => {
          e.stopPropagation();
          api().open_in_explorer(s.path);
        });
        cat_el.appendChild(row);
      }
      el.appendChild(cat_el);
    }
  }

  function updateSuggSelection() {
    let n = 0; let sz = 0;
    for (const s of state.suggestions) {
      if (state.selectedSugg.has(s.path)) { n++; sz += s.size; }
    }
    $('selCount').textContent = n;
    $('selSize').textContent = fmtSize(sz);
    $('cleanBtn').disabled = n === 0;
  }

  function confirmCleanSelected() {
    const items = state.suggestions.filter((s) => state.selectedSugg.has(s.path));
    if (!items.length) return;
    const total = items.reduce((s, x) => s + x.size, 0);
    const list = items.map((s) => `<li><strong>${escapeHtml(s.label)}</strong> — <code>${escapeHtml(s.path)}</code> (${fmtSize(s.size)})</li>`).join('');
    showModal({
      title: 'Move to Recycle Bin?',
      body: `<p>About to move <strong>${items.length} item(s)</strong> totalling <strong>${fmtSize(total)}</strong> to the Windows Recycle Bin. They'll stay there until you empty it.</p>
             <ul>${list}</ul>
             <p>Files locked by running programs will be skipped.</p>`,
      okLabel: 'Move to Recycle Bin',
      onOk: () => doCleanSelected(items),
    });
  }

  async function doCleanSelected(items) {
    setStatus('<span class="spinner"></span>Moving to recycle bin…');
    // Recycle Bin folders are special — can't recycle the recycle bin.
    // For "Recycle Bin" category, the user must empty via Windows; we skip those.
    // For everything else: delete the *contents* (so the folder structure remains where it matters).
    let totalFreed = 0;
    let allDeleted = 0;
    let allSkipped = [];
    let allErrors = [];
    for (const s of items) {
      if (s.category === 'Recycle Bin') {
        allSkipped.push({ path: s.path, reason: 'use Windows "Empty Recycle Bin"' });
        continue;
      }
      // Use delete_contents_to_trash for cache directories so the parent dir stays
      // (some apps recreate them lazily, but it's friendlier).
      const res = await api().delete_contents_to_trash(s.path);
      if (res.error) {
        allErrors.push({ path: s.path, error: res.error });
        continue;
      }
      totalFreed += res.bytes_freed || 0;
      allDeleted += (res.deleted || []).length;
      allErrors = allErrors.concat(res.errors || []);
    }
    const summary =
      `Moved ${allDeleted} item(s) to Recycle Bin · freed ${fmtSize(totalFreed)}` +
      (allSkipped.length ? ` · ${allSkipped.length} skipped` : '') +
      (allErrors.length ? ` · ${allErrors.length} error(s)` : '');
    setStatus(summary);

    // Show summary modal
    const skippedHtml = allSkipped.length
      ? `<p><strong>Skipped:</strong></p><ul>${allSkipped.map((s) => `<li><code>${escapeHtml(s.path)}</code> — ${escapeHtml(s.reason || '')}</li>`).join('')}</ul>`
      : '';
    const errorsHtml = allErrors.length
      ? `<p><strong>Errors (likely files locked by running apps):</strong></p><ul>${allErrors.slice(0, 20).map((e) => `<li><code>${escapeHtml(e.path)}</code> — ${escapeHtml(e.error || '')}</li>`).join('')}</ul>`
      : '';
    showModal({
      title: 'Cleanup complete',
      body: `<p>Freed <strong>${fmtSize(totalFreed)}</strong> across <strong>${allDeleted}</strong> items.</p>${skippedHtml}${errorsHtml}`,
      okLabel: 'OK',
      hideCancel: true,
      onOk: () => {},
    });

    // Reload suggestions
    state.selectedSugg.clear();
    loadSuggestions();
  }

  // -------------------- large files --------------------
  $('largeBtn').addEventListener('click', findLarge);
  $('largeCleanBtn').addEventListener('click', confirmCleanLarge);

  async function findLarge() {
    const root = $('largeRoot').value.trim() || $('pathInput').value.trim() || (await api().home_dir());
    const minMb = parseInt($('largeMinMb').value, 10) || 1000;
    setStatus(`<span class="spinner"></span>Searching for files ≥ ${minMb} MB under <code>${escapeHtml(root)}</code>…`);
    const res = await api().find_large(root, minMb);
    if (res.error) {
      setStatus(`Error: ${escapeHtml(res.error)}`);
      return;
    }
    state.largeFiles = res.items || [];
    state.selectedLarge.clear();
    renderLarge();
    const total = state.largeFiles.reduce((s, x) => s + x.size, 0);
    setStatus(`Found ${state.largeFiles.length} file(s) ≥ ${minMb} MB · ${fmtSize(total)} total.`);
  }

  function renderLarge() {
    const el = $('largeList');
    el.innerHTML = '';
    if (!state.largeFiles.length) {
      el.innerHTML = '<div class="empty-state"><div class="empty-title">No large files matched</div><div class="empty-sub">Try a smaller threshold or a broader path.</div></div>';
      $('largeCleanBtn').disabled = true;
      return;
    }
    const cat = document.createElement('div');
    cat.className = 'sugg-cat';
    cat.innerHTML = '<div class="sugg-cat-header"><div class="sugg-cat-title">Large Files</div><div class="sugg-cat-total">' + fmtSize(state.largeFiles.reduce((s, x) => s + x.size, 0)) + '</div></div>';
    for (const s of state.largeFiles) {
      const row = document.createElement('div');
      row.className = 'sugg-item';
      const dt = s.last_modified ? `· modified ${fmtDate(s.last_modified)}` : '';
      row.innerHTML =
        `<input type="checkbox" data-path="${escapeHtml(s.path)}" />
         <div class="sugg-info">
           <div class="sugg-label">${escapeHtml(s.label)}</div>
           <div class="sugg-path" title="${escapeHtml(s.path)}">${escapeHtml(s.path)} ${dt}</div>
         </div>
         <span class="sugg-conf review">review</span>
         <span class="sugg-size">${fmtSize(s.size)}</span>
         <button class="sugg-open">Open</button>`;
      const cb = row.querySelector('input');
      cb.addEventListener('change', () => {
        if (cb.checked) state.selectedLarge.add(s.path);
        else state.selectedLarge.delete(s.path);
        updateLargeSelection();
      });
      row.querySelector('.sugg-open').addEventListener('click', (e) => {
        e.stopPropagation();
        api().open_in_explorer(s.path);
      });
      cat.appendChild(row);
    }
    el.appendChild(cat);
    updateLargeSelection();
  }

  function updateLargeSelection() {
    let n = 0; let sz = 0;
    for (const s of state.largeFiles) {
      if (state.selectedLarge.has(s.path)) { n++; sz += s.size; }
    }
    $('largeCleanBtn').disabled = n === 0;
    $('largeCleanBtn').textContent = n
      ? `Move ${n} selected (${fmtSize(sz)}) to Recycle Bin`
      : 'Move selected to Recycle Bin';
  }

  function confirmCleanLarge() {
    const items = state.largeFiles.filter((s) => state.selectedLarge.has(s.path));
    if (!items.length) return;
    const total = items.reduce((s, x) => s + x.size, 0);
    const list = items.map((s) => `<li><code>${escapeHtml(s.path)}</code> (${fmtSize(s.size)})</li>`).join('');
    showModal({
      title: 'Move large files to Recycle Bin?',
      body: `<p><strong>Review carefully.</strong> Moving <strong>${items.length}</strong> file(s) totalling <strong>${fmtSize(total)}</strong>:</p><ul>${list}</ul>`,
      okLabel: 'Move to Recycle Bin',
      onOk: async () => {
        setStatus('<span class="spinner"></span>Recycling…');
        const paths = items.map((s) => s.path);
        const res = await api().delete_to_trash(paths);
        const freed = res.bytes_freed || 0;
        const errs = (res.errors || []).length;
        const skip = (res.skipped || []).length;
        setStatus(`Recycled ${(res.deleted || []).length} file(s) · freed ${fmtSize(freed)}` + (errs ? ` · ${errs} error(s)` : '') + (skip ? ` · ${skip} skipped` : ''));
        state.selectedLarge.clear();
        findLarge();
      },
    });
  }

  // -------------------- disks --------------------
  async function refreshDisks() {
    const list = await api().disk_info();
    const el = $('disksList');
    el.innerHTML = '';
    for (const d of list) {
      const card = document.createElement('div');
      card.className = 'disk-card';
      const cls = d.percent >= 90 ? 'crit' : d.percent >= 75 ? 'warn' : '';
      card.innerHTML =
        `<div class="disk-head">
           <div class="disk-name">${escapeHtml(d.mountpoint)} <span class="disk-fs">(${escapeHtml(d.fstype || '')})</span></div>
           <div class="muted">${d.percent.toFixed(1)}% used</div>
         </div>
         <div class="disk-bar"><div class="disk-bar-fill ${cls}" style="width:${d.percent}%"></div></div>
         <div class="disk-stats">
           <span>Used: <strong>${fmtSize(d.used)}</strong></span>
           <span>Free: <strong>${fmtSize(d.free)}</strong></span>
           <span>Total: <strong>${fmtSize(d.total)}</strong></span>
         </div>`;
      card.addEventListener('click', () => {
        $('pathInput').value = d.mountpoint;
        document.querySelector('.tab[data-tab="tree"]').click();
      });
      card.style.cursor = 'pointer';
      el.appendChild(card);
    }
  }

  // -------------------- modal --------------------
  let modalOnOk = null;
  function showModal({ title, body, okLabel = 'Confirm', hideCancel = false, onOk }) {
    $('modalTitle').textContent = title;
    $('modalBody').innerHTML = body;
    $('modalOk').textContent = okLabel;
    $('modalCancel').style.display = hideCancel ? 'none' : '';
    $('modalBackdrop').hidden = false;
    modalOnOk = onOk;
  }
  function closeModal() {
    $('modalBackdrop').hidden = true;
    modalOnOk = null;
  }
  $('modalCancel').addEventListener('click', closeModal);
  $('modalOk').addEventListener('click', () => {
    const fn = modalOnOk;
    closeModal();
    if (fn) fn();
  });
  $('modalBackdrop').addEventListener('click', (e) => {
    if (e.target.id === 'modalBackdrop') closeModal();
  });

  // -------------------- init --------------------
  whenApiReady(async () => {
    const home = await api().home_dir();
    $('pathInput').value = home || 'C:\\';
    refreshDisks();
    setStatus('Ready. Pick a folder and hit Scan.');
  });

  // resize: re-render treemap
  let resizeTO = null;
  window.addEventListener('resize', () => {
    if (resizeTO) clearTimeout(resizeTO);
    resizeTO = setTimeout(() => {
      if (state.currentNode) renderTreemap(state.currentNode);
    }, 150);
  });
})();
