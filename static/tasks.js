(() => {
  const el = id => document.getElementById(id);
  const board = el('board'), editor = el('editor'), form = el('createTask');
  let tasks = [], pins = [], point = center, busy = false, version = 0, selectedIds;
  const button = (label, action) => {
    const b = document.createElement('button');
    b.textContent = label;
    b.onclick = action;
    return b;
  };
  function pan([lat,lon]) {
    if (raster) raster.panTo([lat,lon], {animate:false});
    else vector.setCenter([lon,lat]);
  }
  function showBoard(items) {
    selectedIds = items ? new Set(items.map(task => task.id)) : null;
    renderList();
    board.showModal();
    el('tally').setAttribute('aria-expanded','true');
    board.scrollTop = 0;
    board.querySelector('.selected')?.scrollIntoView({block:'nearest'});
  }
  function renderList() {
    const open = tasks.filter(task => ['open', 'reported'].includes(task.status));
    const expired = tasks.filter(task => task.status === 'expired');
    const count = open.length + ' open · ' + (tasks.length - open.length - expired.length) + ' done';
    el('counts').textContent = count;
    const active = selectedIds ? open.filter(task => selectedIds.has(task.id)) : open;
    el('boardTitle').textContent = selectedIds
      ? active.length + (active.length === 1 ? ' task here' : ' tasks here')
      : count;
    if (selectedIds && !active.length && board.open) board.close();
    const rows = el('rows');
    const expanded = new Set();
    if (board.open) {
      for (const item of rows.querySelectorAll('details[open]')) expanded.add(item.dataset.key);
    }
    rows.replaceChildren();
    if (!tasks.length) rows.textContent = 'Use New task to assign a task to your partner.';
    const groups = [
      ['For you', active.filter(task => task.incoming)],
      ['You assigned', active.filter(task => !task.incoming)],
      ['Expired', selectedIds ? [] : expired],
      ['Completed', selectedIds ? [] : tasks.filter(task => task.status === 'confirmed')]
    ];
    for (const [label, items] of groups) {
      if (!items.length) continue;
      const archived = label === 'Completed' || label === 'Expired';
      const section = document.createElement(archived ? 'details' : 'div');
      const heading = document.createElement(archived ? 'summary' : 'h3');
      heading.textContent = label + ' (' + items.length + ')';
      if (archived) {
        section.dataset.key = label;
        section.open = expanded.has(label);
      }
      section.append(heading);
      for (const task of items) {
        const row = document.createElement('details');
        row.className = 'taskRow';
        row.dataset.key = String(task.id);
        row.open = expanded.has(row.dataset.key);
        if (!board.open && selectedIds && active.length === 1) {
          row.open = true;
          row.classList.add('selected');
        }
        const title = document.createElement('summary');
        const avatar = document.createElement('span');
        avatar.className = 'avatar';
        avatar.setAttribute('aria-hidden', 'true');
        avatar.textContent = Array.from(task.sender)[0].toUpperCase();
        const detail = document.createElement('p');
        const name = document.createElement('span');
        name.textContent = task.title;
        title.append(avatar, name);
        const confirmed = task.status === 'confirmed';
        const reported = task.status === 'reported';
        const missed = task.status === 'expired';
        if (task.deadline) {
          const timing = document.createElement('span');
          timing.className = 'due';
          const due = new Date(task.deadline * 1000).toLocaleString(undefined,
            {dateStyle:'medium', timeStyle:'short'});
          let prefix = task.expires ? 'Expires' : 'Due';
          if (confirmed || reported) prefix = 'Deadline';
          if (task.penalty) prefix = missed ? 'Expired · −1 point' : 'Late · −1 point';
          timing.textContent = prefix + ' · ' + due;
          name.append(timing);
        }
        if (missed) {
          detail.textContent = 'Assigned to ' + task.assignee + ' by ' + task.sender;
        } else if (confirmed) {
          detail.textContent = task.sender + ' confirmed · Assigned to ' + task.assignee;
        } else if (task.incoming) {
          detail.textContent = task.sender + ' will appreciate this' +
            (reported ? ' · Awaiting confirmation' : '');
        } else {
          detail.textContent = reported ? task.assignee + ' marked this done · Confirm to finish'
            : 'Assigned to ' + task.assignee;
        }
        if (task.incoming && !archived) {
          const heart = document.createElement('span');
          heart.className = 'reward';
          heart.setAttribute('aria-hidden', 'true');
          heart.textContent = '+ ';
          const icon = document.createElement('span');
          icon.textContent = '♥︎';
          heart.append(icon);
          detail.prepend(heart);
        }
        row.append(title, detail);
        if (task.description) {
          const description = document.createElement('p');
          description.className = 'description';
          description.textContent = task.description;
          row.append(description);
        }
        if (!archived) {
          row.append(button('Show on map', () => {
            board.close();
            pan([task.lat, task.lon]);
          }));
        }
        if (!missed && (!confirmed || !task.incoming) && !(task.locked && (confirmed || task.incoming))) {
          const undo = confirmed || (task.incoming && reported);
          let action = task.incoming ? 'Mark done' : 'Confirm done';
          if (undo) action = confirmed ? 'Reopen' : 'Undo';
          row.append(button(action, () => sync('/tasks/' + task.id, {done:undo ? '0' : '1'})));
        }
        section.append(row);
      }
      rows.append(section);
    }
  }
  function groupWaypoints() {
    // Measure in screen pixels so nearby pins separate as the map zooms in.
    const groups = [];
    for (const task of tasks) {
      if (['confirmed','expired'].includes(task.status)) continue;
      const position = raster
        ? raster.latLngToContainerPoint([task.lat, task.lon])
        : vector.project([task.lon, task.lat]);
      const group = groups.find(({ anchor }) =>
        Math.hypot(anchor.x - position.x, anchor.y - position.y) < 52
      );
      if (group) group.items.push(task);
      else groups.push({ anchor: position, items: [task] });
    }
    return groups;
  }

  function drawPins() {
    pins.forEach(pin => pin.remove());
    pins = [];
    for (const { items } of groupWaypoints()) {
      const first = items[0];
      const cluster = items.length > 1;
      const node = button(cluster ? String(items.length) : '', event => {
        event.stopPropagation();
        showBoard(items);
      });
      node.className = 'waypoint';
      node.classList.add(cluster ? 'cluster' : 'checklist');
      if (items.every(task => task.status === 'reported')) node.classList.add('pending');
      node.title = items.map(task => task.title).join(' · ');
      node.setAttribute('aria-label', cluster ? items.length + ' tasks here: ' + node.title : first.title);
      if (raster) {
        const icon = L.divIcon({html:node, className:'taskPin', iconSize:[40,40], iconAnchor:[20,55]});
        pins.push(L.marker([first.lat,first.lon], {icon, zIndexOffset:500}).addTo(raster));
      } else {
        pins.push(new maplibregl.Marker({element:node, anchor:'bottom', offset:[0,-15]})
          .setLngLat([first.lon,first.lat]).addTo(vector));
      }
    }
  }

  function watchZoom() {
    (raster || vector).on('zoomend', drawPins);
    drawPins();
  }
  async function sync(path='/tasks', data) {
    if (busy) return;
    const ticket = ++version;
    busy = Boolean(data);
    try {
      const response = await fetch(path,data ? {method:'POST',body:new URLSearchParams({...data,csrf:form.elements.csrf.value})} : {});
      if (response.status === 401 || response.redirected) {
        location.replace('/');
        return;
      }
      if (!response.ok) throw Error(response.status===429?'Please wait a minute and retry.':'Could not sync tasks. Check your connection or reload.');
      const next = await response.json();
      if (ticket!==version) return;
      el('notice').hidden=true;
      if (data || JSON.stringify(next)!==JSON.stringify(tasks) || !el('tally').dataset.ready) {
        tasks=next;
        renderStats(tasks);
        el('tally').dataset.ready='yes';
        renderList();
        drawPins();
      }
      if (data && path==='/tasks') {editor.close();pan(point);}
    } catch (error) {
      if (ticket!==version) return;
      const notice=el('notice');
      (document.querySelector('dialog[open]') || document.body).append(notice);
      notice.textContent=error.message;
      notice.hidden=false;
    } finally {if (ticket===version) busy=false;}
  }
  document.querySelectorAll('dialog .close').forEach(b=>b.onclick=()=>b.closest('dialog').close());
  el('tally').onclick = () => showBoard();
  board.onclose = () => el('tally').setAttribute('aria-expanded', 'false');
  board.onclick = event => {
    if (event.target !== board) return;
    const bounds = board.getBoundingClientRect();
    if (event.clientX > bounds.right || event.clientY > bounds.bottom ||
        event.clientX < bounds.left || event.clientY < bounds.top) board.close();
  };
  const destination = el('destination');
  const suggestions = el('suggestions');
  const nearby = new Map();
  const home = vector && !switched ? new maplibregl.LngLat(center[1], center[0]) : null;
  function indexPlaces() {
    if (!vector.getSource('openmaptiles') || vector.getZoom() < 10) return;
    for (const sourceLayer of ['poi','transportation_name','place']) {
      const features = vector.querySourceFeatures('openmaptiles', {sourceLayer});
      for (const feature of features) {
        const props = feature.properties;
        const name = props['name:en'] || props.name;
        if (!name) continue;
        const geometry = feature.geometry;
        let coordinates = geometry.coordinates;
        while (Array.isArray(coordinates[0])) {
          coordinates = coordinates[Math.floor(coordinates.length / 2)];
        }
        const [lon, lat] = coordinates;
        const distance = home.distanceTo(new maplibregl.LngLat(lon, lat));
        const key = name.toLowerCase() + (sourceLayer === 'poi' ? ':' + lat.toFixed(3) + lon.toFixed(3) : '');
        if (nearby.has(key) && nearby.get(key).distance <= distance) continue;
        nearby.set(key, {name, distance, point:[lat,lon]});
      }
    }
    if (destination.value && !point) suggest();
  }
  if (vector && !switched) {
    vector.on('idle', indexPlaces);
    if (vector.loaded()) indexPlaces();
  }
  function choosePlace(name, coords) {
    destination.value = name;
    destination.setCustomValidity('');
    point = coords;
    suggestions.replaceChildren();
  }
  function suggest() {
    const query = destination.value.trim().toLowerCase();
    suggestions.replaceChildren();
    point = query ? null : center;
    destination.setCustomValidity(query ? 'Choose a suggestion or pick on the map.' : '');
    if (!query) return;
    const matches = [...nearby.values()].filter(item => item.name.toLowerCase().includes(query))
      .sort((a,b) => a.distance - b.distance).slice(0,5);
    for (const item of matches) {
      const distance = item.distance < 1000 ? Math.round(item.distance) + ' m'
        : (item.distance / 1000).toFixed(1) + ' km';
      const option = button(item.name + ' · ' + distance, () => choosePlace(item.name,item.point));
      option.type = 'button';
      suggestions.append(option);
    }
    if (!matches.length) suggestions.textContent = 'No matches in the loaded map. Pan to search another area or pick a spot.';
  }
  destination.oninput = suggest;
  destination.onfocus = () => destination.select();
  const timing = el('timing');
  const deadline = el('deadline');
  function updateTiming() {
    const timed = timing.value !== 'forever';
    el('deadlineFields').hidden = !timed;
    deadline.disabled = !timed;
    deadline.required = timed;
    deadline.setCustomValidity('');
    el('deadlineHelp').textContent = timing.value === 'expire'
      ? 'Miss the deadline and the task closes with a one-point penalty.'
      : 'Miss the deadline and lose one point. Finish later to earn it back.';
  }
  timing.onchange = updateTiming;
  deadline.oninput = () => deadline.setCustomValidity('');
  el('newTask').onclick=()=>{
    form.reset();
    updateTiming();
    choosePlace('Home', center);
    editor.showModal();
    form.elements.title.focus();
  };
  el('place').onclick=()=>{
    editor.close();
    document.body.classList.add('picking');
    el('picker').hidden=false;
  };
  function finishPick(){
    document.body.classList.remove('picking');
    el('picker').hidden=true;
    editor.showModal();
  }
  el('cancelPick').onclick=finishPick;
  el('usePoint').onclick=()=>{
    const p=(raster || vector).getCenter();
    choosePlace('Map waypoint', [p.lat,p.wrap().lng]);
    finishPick();
  };
  form.onsubmit=e=>{
    e.preventDefault();
    const title=form.elements.title.value.trim();
    const due = deadline.disabled ? '' : new Date(deadline.value).getTime() / 1000;
    if (!deadline.disabled && !(due > Date.now() / 1000)) {
      deadline.setCustomValidity('Choose a future date and time.');
      deadline.reportValidity();
      return;
    }
    if (title) sync('/tasks', {
      timing: timing.value, deadline: due,
      title, description: form.elements.description.value.trim(), lat:point[0], lon:point[1]
    });
  };
  window.addEventListener('mapfallback', watchZoom);
  watchZoom();
  setInterval(()=>{if (!document.hidden) sync();},5000);
  document.addEventListener('visibilitychange',()=>{if (!document.hidden) sync();});
  async function openNotification() {
    const hash = location.hash;
    if (hash !== '#new-task' && !/^#task-\d+$/.test(hash)) return;
    history.replaceState(null, '', '/');
    if (hash === '#new-task') {
      el('newTask').click();
      return;
    }
    await sync();
    const task = tasks.find(item => item.id === Number(hash.slice(6)));
    if (task && ['open','reported'].includes(task.status)) {
      pan([task.lat, task.lon]);
      showBoard([task]);
    } else {
      showBoard();
    }
  }
  navigator.serviceWorker?.addEventListener('message', event => {
    if (event.data?.type !== 'notification') return;
    if (event.data.hash === location.hash) {
      sync();
      return;
    }
    location.hash = event.data.hash;
  });
  window.addEventListener('hashchange', openNotification);
  if (location.hash.startsWith('#task-')) openNotification();
  else {
    sync();
    openNotification();
  }
})();
