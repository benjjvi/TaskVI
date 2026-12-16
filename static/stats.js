const statsPage = document.getElementById('statsPage');

function displayPage() {
  const showingStats = location.hash === '#stats';
  document.body.classList.toggle('showStats', showingStats);
  statsPage.hidden = !showingStats;
  document.querySelectorAll('dialog[open]').forEach(dialog => dialog.close());
  window.scrollTo(0, 0);
  if (!showingStats) {
    if (raster) raster.invalidateSize();
    else vector.resize();
  }
}

function renderStats(tasks) {
  const completed = tasks.filter(task => task.status === 'confirmed');
  const pending = tasks.filter(task => task.status === 'reported').length;
  const missed = tasks.filter(task => task.penalty);
  const expired = tasks.filter(task => task.status === 'expired').length;
  const points = completed.length - missed.length;
  const levels = ['Running on Empty', 'Partners in Crime', 'Crazy in Love', 'Hot Together'];
  const step = 5;
  const level = Math.min(levels.length, 1 + Math.floor(Math.max(0, points) / step));
  const name = levels[level - 1];
  const next = level * step - points;
  const progress = Math.min(100, Math.max(0, 25 + points * 25 / step));
  const score = points + (Math.abs(points) === 1 ? ' point' : ' points');
  document.documentElement.style.setProperty('--bond', progress + '%');
  document.getElementById('levelName').textContent = name;
  document.getElementById('rank').textContent = level + '/4';
  document.getElementById('bond').setAttribute('aria-label',
    'Relationship stats · ' + name + ' · Level ' + level + ' of 4 · ' + score);
  document.getElementById('levelTitle').textContent = '♥︎ ' + name + ' · ' + level + '/4';
  const milestone = level === levels.length ? 'Highest level reached'
    : next + (next === 1 ? ' more task' : ' more tasks') + ' to reach ' + levels[level];
  document.getElementById('progressText').textContent =
    score + ' · ' + milestone + '. +1 per confirmation · −1 per missed deadline.';

  const totals = document.getElementById('totals');
  totals.replaceChildren();
  const rate = tasks.length ? Math.round(100 * completed.length / tasks.length) + '%' : '—';
  for (const [label, value] of [['Completed', completed.length], ['To do', tasks.length - completed.length - pending - expired],
    ['Awaiting confirmation', pending], ['Completion rate', rate]]) {
    const tile = document.createElement('div');
    const number = document.createElement('b');
    number.textContent = value;
    tile.append(number, label);
    totals.append(tile);
  }
  for (const card of statsPage.querySelectorAll('[data-partner]')) {
    const received = tasks.filter(task => task.partner_id === Number(card.dataset.partner));
    const done = received.filter(task => task.status === 'confirmed').length;
    const waiting = received.filter(task => task.status === 'reported').length;
    card.querySelector('p').textContent = done + ' of ' + received.length + ' completed · ' +
      waiting + ' awaiting confirmation · ' + (tasks.length - received.length) + ' assigned to partner';
  }

  const penalties = document.getElementById('penalties');
  penalties.replaceChildren();
  if (missed.length) {
    const heading = document.createElement('h2');
    heading.textContent = 'Missed deadlines · −' + missed.length;
    penalties.append(heading);
    for (const task of missed) {
      const row = document.createElement('p');
      const status = task.status === 'expired' ? 'Expired' :
        task.status === 'confirmed' ? 'Completed late' : 'Overdue';
      row.textContent = task.title + ' · ' + task.assignee + ' · ' + status + ' · ' +
        new Date(task.deadline * 1000).toLocaleString();
      penalties.append(row);
    }
  }

  const history = document.getElementById('history');
  history.replaceChildren();
  if (!completed.length) history.textContent = 'Your first confirmed task will appear here.';
  completed.sort((a,b) => (b.confirmed_at || '').localeCompare(a.confirmed_at || '') || b.id - a.id);
  for (const task of completed) {
    const entry = document.createElement('div');
    const title = document.createElement('b');
    title.textContent = task.title;
    const date = task.confirmed_at ? new Date(task.confirmed_at).toLocaleString(undefined,
      {dateStyle:'medium', timeStyle:'short'}) : 'Date unavailable';
    const details = document.createElement('p');
    details.textContent = task.assignee + ' completed · ' + task.sender + ' confirmed · ' + date;
    entry.append(title);
    if (task.description) {
      const description = document.createElement('p');
      description.textContent = task.description;
      entry.append(description);
    }
    entry.append(details);
    history.append(entry);
  }
}
window.addEventListener('hashchange', displayPage);
displayPage();
