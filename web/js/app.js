(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const PHASES = {
    starting: '正在启动后台服务…',
    idle: '空闲',
    connecting: '正在连接设备…',
    tunnel: '正在建立用户态隧道…',
    ddi: '正在准备开发者镜像…',
    session: '正在打开定位通道…',
    setting: '正在发送坐标…',
    ready: '就绪',
  };

  const S = {
    wgs: null,
    crs: 'gcj02',
    layer: 'road',
    logCursor: 0,
    opSeen: 0,
    connected: false,
    busy: false,
    follow: false,
    mode: 'usb',
    bookmarks: [],
    devSig: '',
    applyTimer: null,
  };

  /* ------------------------------------------------------------ 通用工具 */
  async function api(path, body) {
    const options = body === undefined ? {} : {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    };
    const res = await fetch(path, options);
    return res.json();
  }

  let toastTimer = null;
  function toast(message, kind) {
    const el = $('toast');
    el.textContent = message;
    el.className = 'toast show ' + (kind || 'info');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = 'toast ' + (kind || 'info'); }, 3200);
  }

  function setPill(state, text) {
    const pill = $('pill');
    pill.dataset.state = state;
    $('pillText').textContent = text;
  }

  function shortUdid(udid) {
    if (!udid) return '—';
    return udid.length > 20 ? udid.slice(0, 8) + '…' + udid.slice(-4) : udid;
  }

  function fmtTime(ts) {
    const d = new Date((ts || 0) * 1000);
    return d.toTimeString().slice(0, 8);
  }

  /* ------------------------------------------------------------ 地图 */
  const GCJ_ROAD = 'https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}';
  const GCJ_SAT = 'https://webst0{s}.is.autonavi.com/appmaptile?style=6&x={x}&y={y}&z={z}';
  const OSM_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';

  const layers = {
    road: L.tileLayer(GCJ_ROAD, { subdomains: '1234', maxZoom: 19, attribution: '&copy; 高德地图' }),
    sat: L.tileLayer(GCJ_SAT, { subdomains: '1234', maxZoom: 19, attribution: '&copy; 高德地图' }),
    osm: L.tileLayer(OSM_URL, { maxZoom: 19, attribution: '&copy; OpenStreetMap' }),
  };

  const map = L.map('map', { zoomControl: true, attributionControl: true, zoomSnap: 0.5 })
    .setView([39.9092, 116.3975], 11);
  layers.road.addTo(map);

  const pinIcon = L.divIcon({
    className: 'pin-wrap',
    html: '<div class="pin"><div class="pin-pulse"></div><div class="pin-core"></div></div>',
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  });

  let marker = null;
  let ring = null;

  function mapPos(wgs) {
    return S.crs === 'gcj02' ? Geo.wgs2gcj(wgs.lat, wgs.lon) : { lat: wgs.lat, lon: wgs.lon };
  }

  function ensureMarker(pos) {
    if (!marker) {
      marker = L.marker([pos.lat, pos.lon], { icon: pinIcon, draggable: true, zIndexOffset: 800 }).addTo(map);
      marker.on('dragend', () => fromMap(marker.getLatLng()));
      ring = L.circle([pos.lat, pos.lon], {
        radius: 60, color: '#3d8bff', weight: 1, opacity: 0.5,
        fillColor: '#3d8bff', fillOpacity: 0.1, interactive: false,
      }).addTo(map);
    } else {
      marker.setLatLng([pos.lat, pos.lon]);
      ring.setLatLng([pos.lat, pos.lon]);
    }
  }

  function fromMap(latlng) {
    const wgs = S.crs === 'gcj02'
      ? Geo.gcj2wgs(latlng.lat, latlng.lng)
      : { lat: latlng.lat, lon: latlng.lng };
    setPoint(wgs, true);
  }

  function setPoint(wgs, fromMapClick) {
    S.wgs = { lat: Number(wgs.lat), lon: Number(wgs.lon) };
    ensureMarker(mapPos(S.wgs));
    $('inLat').value = S.wgs.lat.toFixed(6);
    $('inLon').value = S.wgs.lon.toFixed(6);
    $('inCrs').value = 'wgs84';
    updateCoords();
    if (fromMapClick && S.follow) queueApply();
  }

  function updateCoords() {
    if (!S.wgs) {
      $('coordWgs').textContent = '—';
      $('coordGcj').textContent = '—';
      $('applyTag').textContent = '未设置';
      $('applyTag').className = 'tag tag-soft';
      return;
    }
    const g = Geo.wgs2gcj(S.wgs.lat, S.wgs.lon);
    $('coordWgs').textContent = S.wgs.lat.toFixed(6) + ', ' + S.wgs.lon.toFixed(6);
    $('coordGcj').textContent = g.lat.toFixed(6) + ', ' + g.lon.toFixed(6);
  }

  function markApplied() {
    $('applyTag').textContent = '已应用';
    $('applyTag').className = 'tag tag-ok';
  }

  map.on('click', (e) => {
    fromMap(e.latlng);
    $('mapHint').classList.add('hide');
    hideResults();
  });

  function switchLayer(name) {
    if (name === S.layer) return;
    const center = map.getCenter();
    const zoom = map.getZoom();
    const centerWgs = S.crs === 'gcj02'
      ? Geo.gcj2wgs(center.lat, center.lng)
      : { lat: center.lat, lon: center.lng };

    map.removeLayer(layers[S.layer]);
    S.layer = name;
    S.crs = name === 'osm' ? 'wgs84' : 'gcj02';
    layers[name].addTo(map);

    const c = S.crs === 'gcj02' ? Geo.wgs2gcj(centerWgs.lat, centerWgs.lon) : centerWgs;
    map.setView([c.lat, c.lon], zoom, { animate: false });
    if (S.wgs) ensureMarker(mapPos(S.wgs));

    document.querySelectorAll('.seg-btn').forEach((b) => b.classList.toggle('active', b.dataset.layer === name));
  }

  document.querySelectorAll('.seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => switchLayer(btn.dataset.layer));
  });

  /* ------------------------------------------------------------ 搜索 */
  let searchTimer = null;
  function hideResults() { $('searchResults').classList.add('hidden'); }

  async function doSearch() {
    const q = $('searchInput').value.trim();
    if (!q) return;
    $('searchSpin').classList.remove('hidden');
    hideResults();
    try {
      const data = await api('/api/search?q=' + encodeURIComponent(q));
      const results = data.results || [];
      const box = $('searchResults');
      if (!results.length) {
        box.innerHTML = '<div class="sr-item"><div class="sr-name">没有找到结果</div><div class="sr-meta">换个关键词，或直接在地图上点选</div></div>';
      } else {
        box.innerHTML = results.map((r, i) => `
          <div class="sr-item" data-idx="${i}">
            <div class="sr-name">${esc(r.short || r.name)}</div>
            <div class="sr-meta"><span>${esc(r.source)}</span><span>${r.lat.toFixed(4)}, ${r.lon.toFixed(4)}</span></div>
          </div>`).join('');
      }
      box.classList.remove('hidden');
      box.querySelectorAll('.sr-item[data-idx]').forEach((el) => {
        el.addEventListener('click', () => {
          const r = results[Number(el.dataset.idx)];
          const wgs = r.crs === 'gcj02' ? Geo.gcj2wgs(r.lat, r.lon) : { lat: r.lat, lon: r.lon };
          setPoint(wgs, false);
          const p = mapPos(wgs);
          map.flyTo([p.lat, p.lon], 16, { duration: 0.8 });
          hideResults();
          $('mapHint').classList.add('hide');
          if (S.follow) queueApply();
        });
      });
    } catch (err) {
      toast('搜索失败：' + err.message, 'err');
    } finally {
      $('searchSpin').classList.add('hidden');
    }
  }

  $('searchInput').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); doSearch(); }
    if (e.key === 'Escape') hideResults();
  });
  $('searchInput').addEventListener('input', () => {
    clearTimeout(searchTimer);
    const v = $('searchInput').value.trim();
    if (v.length >= 2) searchTimer = setTimeout(doSearch, 700);
    else hideResults();
  });

  /* ------------------------------------------------------------ 应用到设备 */
  function queueApply() {
    clearTimeout(S.applyTimer);
    S.applyTimer = setTimeout(() => applyToDevice(true), 280);
  }

  async function applyToDevice(silent) {
    if (!S.wgs) { if (!silent) toast('请先在地图上选一个点', 'err'); return; }
    if (!S.connected) { if (!silent) toast('还没有连接设备，请先点左侧「连接」', 'err'); return; }
    try {
      const r = await api('/api/set', { lat: S.wgs.lat, lon: S.wgs.lon });
      if (r.error) toast(r.error, 'err');
      else if (!silent) toast('正在发送坐标…', 'info');
    } catch (err) {
      toast('请求失败：' + err.message, 'err');
    }
  }

  function readInputs() {
    const lat = parseFloat($('inLat').value);
    const lon = parseFloat($('inLon').value);
    if (!isFinite(lat) || !isFinite(lon)) return null;
    if (lat < -90 || lat > 90 || lon < -180 || lon > 180) return null;
    const crs = $('inCrs').value;
    return { wgs: Geo.toWgs(lat, lon, crs), converted: crs !== 'wgs84' };
  }

  function commitInputs() {
    const parsed = readInputs();
    if (!parsed) { toast('请输入有效的经纬度', 'err'); return false; }
    setPoint(parsed.wgs, false);
    if (parsed.converted) toast('已换算为 WGS-84 坐标', 'info');
    return true;
  }

  $('btnApply').addEventListener('click', async () => {
    if (!commitInputs()) return;
    await applyToDevice(false);
  });

  $('btnJump').addEventListener('click', () => {
    if (!commitInputs()) return;
    const p = mapPos(S.wgs);
    map.flyTo([p.lat, p.lon], 16, { duration: 0.8 });
  });

  $('btnClear').addEventListener('click', async () => {
    if (!S.connected) { toast('还没有连接设备', 'err'); return; }
    const r = await api('/api/clear', {});
    if (r.error) toast(r.error, 'err');
  });

  $('follow').addEventListener('change', (e) => {
    S.follow = e.target.checked;
    localStorage.setItem('locstudio.follow', S.follow ? '1' : '0');
    if (S.follow) toast('已开启：点击地图即刻改定位', 'info');
  });

  /* ------------------------------------------------------------ 设备卡 */
  function phaseText(phase) { return PHASES[phase] || phase || '处理中…'; }

  function renderDevice(st) {
    const sig = JSON.stringify([st.session, st.devices, st.usbmux_ok, st.usbmux_error, st.device, st.busy, st.phase, S.mode, st.remote_paired]);
    if (sig === S.devSig) return;
    S.devSig = sig;

    const body = $('deviceBody');
    const tag = $('devTag');
    const modeBar = '<div class="seg seg-inline">' +
      '<button class="seg-btn ' + (S.mode === 'usb' ? 'active' : '') + '" data-mode="usb">USB 数据线</button>' +
      '<button class="seg-btn ' + (S.mode === 'wifi' ? 'active' : '') + '" data-mode="wifi">Wi-Fi 无线</button>' +
      '</div>';

    if (st.session && st.session.active) {
      const d = st.device || {};
      const dm = d.developer_mode;
      tag.className = 'tag tag-ok';
      tag.textContent = '已连接';
      const dmHtml = dm === true
        ? '<span class="tag tag-ok">已开启</span>'
        : dm === false
          ? '<span class="tag tag-warn">未开启</span>'
          : '<span class="tag">未知</span>';
      body.innerHTML = modeBar + `
        <div class="device-hero">
          <div class="device-icon">📱</div>
          <div style="min-width:0">
            <div class="device-name">${esc(d.name || 'iPhone')}</div>
            <div class="device-sub">${esc(d.product || '')} · iOS ${esc(d.version || '?')}</div>
          </div>
        </div>
        <div class="kv"><span>通道</span><b>${st.session.transport === 'wifi' ? 'Wi-Fi · RemotePairing' : st.session.transport === 'rsd' ? 'RSD 隧道（iOS 17+）' : 'USB Lockdown'}</b></div>
        <div class="kv"><span>开发者模式</span><b>${dmHtml}</b></div>
        <div class="kv"><span>UDID</span><code title="${esc(d.udid)}">${esc(shortUdid(d.udid))}</code></div>
        ${dm === false ? '<button class="btn btn-sm" data-action="reveal">让 iPhone 显示「开发者模式」开关</button>' : ''}
        <button class="btn btn-ghost btn-sm" data-action="disconnect">断开连接</button>
      `;
      return;
    }

    if (st.busy || (st.phase && st.phase !== 'idle')) {
      tag.className = 'tag';
      tag.textContent = '';
      body.innerHTML = `<div class="note">${esc(phaseText(st.phase))}
        <span class="spinner" style="display:inline-block;vertical-align:-2px;margin-left:8px"></span></div>
        <div class="note" style="color:#5d6a7d">首次连接会下载开发者镜像，可能需要 1~3 分钟。</div>`;
      return;
    }

    if (S.mode === 'wifi') {
      const paired = st.remote_paired || [];
      tag.className = 'tag';
      tag.textContent = paired.length ? paired.length + ' 已配对' : '未配对';
      if (!paired.length) {
        body.innerHTML = modeBar +
          '<div class="note">无线模式要先做一次「引导配对」：<b>插上数据线</b>后点下面的按钮，手机上不会弹窗。</div>' +
          '<button class="btn btn-sm btn-primary" data-action="pair">引导配对（需插 USB）</button>';
      } else {
        body.innerHTML = modeBar +
          '<div class="note">手机需和电脑在<b>同一局域网</b>，保持解锁亮屏。首次连接约 5~10 秒。</div>' +
          paired.map((id) => '<div class="kv"><code title="' + esc(id) + '">' + esc(shortUdid(id)) + '</code>' +
            '<button class="btn btn-sm btn-primary" data-action="connect" data-udid="' + esc(id) + '" data-wireless="1">无线连接</button></div>').join('') +
          '<button class="btn btn-ghost btn-sm" data-action="pair">重新引导配对（需插 USB）</button>';
      }
      return;
    }

    tag.className = 'tag';
    if (st.usbmux_ok === false) {
      tag.textContent = '服务未就绪';
      body.innerHTML = modeBar + `<div class="note err">${esc(st.usbmux_error || '未检测到 Apple 移动设备服务')}</div>
        <button class="btn btn-sm" data-action="refresh">重新检测</button>`;
      return;
    }

    const devices = st.devices || [];
    tag.textContent = devices.length ? devices.length + ' 台' : '';
    if (!devices.length) {
      body.innerHTML = modeBar + `<div class="note">请用数据线连接 iPhone，解锁后在手机上点「信任此电脑」，然后点下面的按钮。</div>
        <button class="btn btn-sm" data-action="refresh">扫描设备</button>`;
      return;
    }

    body.innerHTML = modeBar + devices.map((d) => `
      <div class="kv">
        <code title="${esc(d.udid)}">${esc(shortUdid(d.udid))} · ${esc(d.transport || 'USB')}</code>
        <button class="btn btn-sm btn-primary" data-action="connect" data-udid="${esc(d.udid)}">连接</button>
      </div>`).join('');
  }

  $('deviceBody').addEventListener('click', (e) => {
    const modeBtn = e.target.closest('[data-mode]');
    if (modeBtn) {
      S.mode = modeBtn.dataset.mode;
      localStorage.setItem('locstudio.mode', S.mode);
      S.devSig = '';
      return;
    }
    const btn = e.target.closest('[data-action]');
    if (!btn) return;
    const action = btn.dataset.action;
    if (action === 'refresh') api('/api/refresh', {});
    else if (action === 'connect') api('/api/connect', { udid: btn.dataset.udid, wireless: btn.dataset.wireless === '1' });
    else if (action === 'pair') api('/api/pair-remote', { udid: null });
    else if (action === 'disconnect') api('/api/disconnect', {});
    else if (action === 'reveal') api('/api/reveal-dev-mode', {});
  });

  /* ------------------------------------------------------------ 状态轮询 */
  function applyState(data) {
    const st = data.state || {};
    S.connected = !!(st.session && st.session.active);
    S.busy = !!st.busy;
    S.logCursor = data.log_cursor || S.logCursor;

    renderDevice(st);
    appendLogs(data.logs || []);

    if (st.session && st.session.active) {
      const d = st.device || {};
      const via = st.session.transport === 'wifi' ? 'Wi-Fi' : 'USB';
      setPill('ok', `${d.name || 'iPhone'} · iOS ${d.version || '?'} · ${via} 已连接`);
    } else if (st.busy) {
      setPill('busy', phaseText(st.phase));
    } else if (st.usbmux_ok === false) {
      setPill('err', '未检测到 Apple 驱动服务');
    } else if ((st.devices || []).length) {
      setPill('warn', '发现设备，等待连接');
    } else {
      setPill('warn', '等待连接 iPhone');
    }

    $('btnApply').disabled = !S.connected;
    $('btnClear').disabled = !S.connected;

    if (st.op && st.op.id && st.op.id > S.opSeen) {
      S.opSeen = st.op.id;
      if (st.op.status === 'ok' && st.op.message) toast(st.op.message, 'ok');
      if (st.op.status === 'error') toast(st.op.message || '操作失败', 'err');
    }

    if (st.location && S.wgs && Math.abs(st.location.lat) < 90) markApplied();
  }

  function appendLogs(logs) {
    if (!logs.length) return;
    const box = $('logBox');
    logs.forEach((entry) => {
      const line = document.createElement('div');
      line.className = 'log-line ' + (entry.level || 'info');
      line.innerHTML = `<span class="t">${fmtTime(entry.t)}</span>${esc(entry.msg)}`;
      box.appendChild(line);
    });
    while (box.childElementCount > 300) box.removeChild(box.firstChild);
    box.scrollTop = box.scrollHeight;
  }

  async function poll() {
    try {
      const data = await (await fetch('/api/state?since=' + S.logCursor)).json();
      applyState(data);
    } catch (err) {
      setPill('err', '与后台失联');
    }
    setTimeout(poll, 1200);
  }

  /* ------------------------------------------------------------ 收藏 */
  const BM_KEY = 'locstudio.bookmarks.v1';

  function loadBookmarks() {
    try { S.bookmarks = JSON.parse(localStorage.getItem(BM_KEY) || '[]') || []; }
    catch (err) { S.bookmarks = []; }
  }

  function saveBookmarks() {
    try { localStorage.setItem(BM_KEY, JSON.stringify(S.bookmarks)); } catch (err) { /* ignore */ }
  }

  function renderBookmarks() {
    const box = $('bookmarks');
    if (!S.bookmarks.length) {
      box.innerHTML = '<li class="empty">还没有收藏</li>';
      return;
    }
    box.innerHTML = S.bookmarks.map((b, i) => `
      <li class="bookmark" data-idx="${i}">
        <span class="bm-name">${esc(b.name)}</span>
        <span class="bm-coord">${b.lat.toFixed(4)}, ${b.lon.toFixed(4)}</span>
        <button class="bm-del" data-del="${i}" title="删除">✕</button>
      </li>`).join('');
  }

  $('bookmarks').addEventListener('click', (e) => {
    const del = e.target.closest('[data-del]');
    if (del) {
      e.stopPropagation();
      S.bookmarks.splice(Number(del.dataset.del), 1);
      saveBookmarks();
      renderBookmarks();
      return;
    }
    const item = e.target.closest('[data-idx]');
    if (!item) return;
    const b = S.bookmarks[Number(item.dataset.idx)];
    if (!b) return;
    setPoint({ lat: b.lat, lon: b.lon }, false);
    const p = mapPos(S.wgs);
    map.flyTo([p.lat, p.lon], 16, { duration: 0.8 });
  });

  $('btnBookmark').addEventListener('click', () => {
    if (!S.wgs) { toast('先在地图上选个点', 'err'); return; }
    const form = $('bookmarkForm');
    form.classList.toggle('hidden');
    if (!form.classList.contains('hidden')) {
      $('bookmarkName').value = '';
      $('bookmarkName').focus();
    }
  });

  $('bookmarkForm').addEventListener('submit', (e) => {
    e.preventDefault();
    if (!S.wgs) return;
    const name = $('bookmarkName').value.trim() || (S.wgs.lat.toFixed(4) + ', ' + S.wgs.lon.toFixed(4));
    S.bookmarks.unshift({ name, lat: S.wgs.lat, lon: S.wgs.lon });
    saveBookmarks();
    renderBookmarks();
    $('bookmarkForm').classList.add('hidden');
    toast('已收藏：' + name, 'ok');
  });

  $('btnClearLog').addEventListener('click', () => { $('logBox').innerHTML = ''; });

  /* ------------------------------------------------------------ 复制 */
  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('.copy');
    if (!btn) return;
    const text = $(btn.dataset.copy).textContent;
    if (!text || text === '—') return;
    try {
      await navigator.clipboard.writeText(text);
      toast('已复制：' + text, 'ok');
    } catch (err) {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
      toast('已复制：' + text, 'ok');
    }
  });

  /* ------------------------------------------------------------ 启动 */
  $('btnRefresh').addEventListener('click', () => api('/api/refresh', {}));

  loadBookmarks();
  renderBookmarks();
  S.mode = localStorage.getItem('locstudio.mode') || 'usb';
  S.follow = localStorage.getItem('locstudio.follow') === '1';
  $('follow').checked = S.follow;
  poll();
})();
