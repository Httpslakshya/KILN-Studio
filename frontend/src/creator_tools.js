import { API_URL, apiFetch, apiGet, apiPost } from './api.js';

const byId = id => document.getElementById(id);
const safe = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[ch]));

export function bindCreatorTools() {
  const status = byId('creator-provider-status');
  const trendsList = byId('creator-trends-list');
  const ideasList = byId('creator-ideas-list');
  const calendarList = byId('creator-calendar-list');
  const calendarWeek = byId('creator-calendar-week');
  const competitorsList = byId('creator-competitors-list');
  const gapsList = byId('creator-gaps-list');
  const todayTrends = byId('today-trends');
  const todayCalendar = byId('today-calendar');
  const todayIdeas = byId('today-ideas');
  const todaySetup = byId('today-setup');
  const loadInstagramStatus = async () => {
    const output = byId('instagram-connection-status');
    const button = byId('instagram-check');
    if (button) button.disabled = true;
    if (output) output.textContent = 'Checking the configured Instagram account and public URL…';
    try {
      const res = await apiGet('/api/creator/instagram/status');
      const data = res.data;
      const publicUrl = data.public_url?.message || 'Public URL health not checked.';
      if (data.connected) {
        const account = data.account || {};
        if (output) output.textContent = `Connected as @${account.username || 'unknown'} · ID ${account.id || 'unavailable'} · ${account.followers_count ?? '—'} followers · ${account.media_count ?? '—'} posts · token accepted; expiry ${account.token_expiry ?? 'not returned by Meta'}. ${publicUrl}`;
      } else if (output) output.textContent = `${data.token_status || 'Not connected'}${data.error ? `: ${data.error}` : data.message ? `: ${data.message}` : ''} ${publicUrl}`;
    } catch (error) {
      if (output) output.textContent = `Instagram status check failed: ${error.message}`;
    } finally {
      if (button) button.disabled = false;
    }
  };
  const loadInstagramPosts = async () => {
    const table = byId('instagram-posts-table');
    const statusText = byId('instagram-posts-status');
    if (!table) return;
    try {
      const res = await apiGet('/api/creator/instagram/my-posts');
      const posts = res.data.posts || [];
      table.replaceChildren();
      if (!posts.length) {
        if (statusText) statusText.textContent = 'No posts published through Kiln yet.';
        return;
      }
      if (statusText) statusText.textContent = `${posts.length} published post${posts.length === 1 ? '' : 's'} · values refresh from Instagram when available.`;
      const tableElement = document.createElement('table');
      tableElement.className = 'min-w-full border-collapse text-left text-xs';
      tableElement.innerHTML = '<thead><tr class="border-b-2 border-ink"><th class="p-2">Post</th><th class="p-2">Reach</th><th class="p-2">Views</th><th class="p-2">Likes</th><th class="p-2">Comments</th><th class="p-2">Saves</th></tr></thead>';
      const body = document.createElement('tbody');
      posts.forEach(post => {
        const metrics = post.insights || {};
        const row = document.createElement('tr');
        row.className = 'border-b border-ink/20';
        row.innerHTML = `<td class="p-2"><b>${safe(post.topic)}</b><div class="mt-1 max-w-xs truncate text-muted">${safe(post.caption)}</div>${post.permalink ? `<a class="underline" href="${safe(post.permalink)}" target="_blank" rel="noopener">Open</a>` : ''}</td><td class="p-2">${safe(metrics.reach ?? '—')}</td><td class="p-2">${safe(metrics.views ?? '—')}</td><td class="p-2">${safe(metrics.likes ?? '—')}</td><td class="p-2">${safe(metrics.comments ?? '—')}</td><td class="p-2">${safe(metrics.saved ?? '—')}</td>`;
        body.append(row);
      });
      tableElement.append(body);
      table.append(tableElement);
    } catch (error) {
      if (statusText) statusText.textContent = `Could not load Kiln posts: ${error.message}`;
    }
  };
  const showSourceStatuses = (container, sources) => {
    if (!container) return;
    container.replaceChildren();
    for (const source of sources || []) {
      const chip = document.createElement('span');
      const state = source.status || 'unknown';
      chip.className = `inline-flex border px-2 py-1 text-[11px] font-bold ${state === 'ok' ? 'border-success/50 bg-green-50 text-green-900' : state === 'not_configured' ? 'border-ink/30 bg-soft text-ink' : state === 'error' ? 'border-red-500/50 bg-red-50 text-red-900' : 'border-ink/30 bg-white text-ink'}`;
      const count = Number(source.count ?? source.items ?? 0);
      chip.textContent = `${source.source}: ${state}${count ? ` · ${count}` : ''}`;
      chip.title = source.message || '';
      container.append(chip);
    }
  };
  let latestTopics = [];
  let latestSources = [];
  const supportedRegions = ['IN', 'US', 'GB', 'CA', 'AU', 'SG', 'DE', 'FR', 'JP', 'BR', 'MX', 'ID', 'MY', 'PH', 'NG', 'ZA', 'KR', 'IT', 'ES', 'NL', 'AE', 'TR', 'NZ'];
  const savedRegion = localStorage.getItem('kiln_trends_region') || 'IN';
  const storedRegion = supportedRegions.includes(savedRegion) ? savedRegion : 'IN';
  const getRegion = () => byId('today-region')?.value || localStorage.getItem('kiln_trends_region') || 'IN';
  document.querySelectorAll('.creator-trends-region').forEach(select => { select.value = storedRegion; });

  const writeThis = topic => {
    if (!topic) return;
    window.kilnNavigate?.('create');
    const input = byId('pipeline-topic-input');
    if (input) {
      input.value = topic;
      setTimeout(() => { input.focus(); input.scrollIntoView({ behavior: 'smooth', block: 'center' }); }, 30);
    }
  };

  const addToCalendar = async topic => {
    if (!topic) return;
    try {
      await apiPost('/api/creator/calendar/plan', { slots: 1, platform: 'linkedin_post', topics: [topic] });
      await loadCalendar();
      alert('Added to your calendar as a planned slot.');
    } catch (error) {
      alert(`Could not add this topic to the calendar: ${error.message}`);
    }
  };

  const renderTopic = (topic, compact = false) => {
    const title = topic.title || '';
    const node = document.createElement('article');
    node.className = 'border border-ink/30 bg-white p-3';
    const freshBadge = topic.freshness_label
      ? `<span class="shrink-0 border border-ink/30 bg-amberSoft px-1.5 py-0.5 text-[10px] font-black">${safe(topic.freshness_label)}</span>`
      : '';
    const reasonText = topic.trend_reason || `${topic.source || 'Trend signal'} · ${topic.angle || 'Fresh topic signal'}`;
    node.innerHTML = `<div class="flex items-start justify-between gap-2"><a class="font-black underline" href="${safe(topic.url || '#')}" target="_blank" rel="noopener">${safe(title)}</a><div class="flex items-center gap-1 shrink-0">${freshBadge}<span class="bg-forgeSoft px-1.5 py-0.5 text-[10px] font-black">${Number(topic.score || 0).toFixed(0)} pts</span></div></div>
      <div class="mt-1 text-xs text-muted">${safe(reasonText)}</div>
      <div class="mt-2 flex flex-wrap gap-2"><button class="creator-write-topic border border-ink bg-ink px-2 py-1 text-xs font-black text-white" data-topic="${safe(title)}">Write this</button><button class="creator-add-calendar border border-ink bg-white px-2 py-1 text-xs font-black" data-topic="${safe(title)}">Add to calendar</button></div>`;
    if (compact) node.classList.add('text-sm');
    return node;
  };

  const loadTodayCalendar = async () => {
    if (!todayCalendar) return;
    const res = await apiGet('/api/creator/calendar');
    const items = res.data.items || [];
    todayCalendar.replaceChildren();
    if (!items.length) {
      todayCalendar.innerHTML = '<p class="text-muted">No slots planned yet.</p><button class="creator-screen-link border border-ink px-2 py-1 text-xs font-black" data-target="calendar">Plan your week</button>';
      return;
    }
    items.slice(0, 3).forEach(item => {
      const row = document.createElement('div');
      row.className = 'flex items-center justify-between gap-2 border-t border-ink/20 py-2';
      const statusTone = item.status === 'approved' || item.status === 'published' ? 'bg-successSoft' : item.status === 'draft' ? 'bg-amberSoft' : 'bg-soft';
      row.innerHTML = `<div class="min-w-0"><b>${safe(item.slot_date)}</b><div class="truncate">${safe(item.topic)}</div></div><span class="shrink-0 border border-ink ${statusTone} px-2 py-0.5 text-[10px] font-black uppercase">${safe(item.status)}</span>`;
      todayCalendar.append(row);
    });
  };

  const loadToday = async (refreshTrends = true) => {
    if (!todayTrends) return;
    const [trendsRes, ideasRes] = await Promise.allSettled([
      refreshTrends ? apiGet(`/api/creator/trending?niche=${encodeURIComponent(byId('creator-niche')?.value.trim() || 'AI and technology')}&limit=20&region=${encodeURIComponent(getRegion())}`) : Promise.resolve({ data: { topics: latestTopics, sources: latestSources } }),
      apiGet('/api/creator/ideas')
    ]);
    todayTrends.replaceChildren();
    if (trendsRes.status === 'fulfilled') {
      const topics = trendsRes.value.data.topics || [];
      latestTopics = topics;
      latestSources = trendsRes.value.data.sources || latestSources;
      const status = byId('today-source-status');
      if (status) showSourceStatuses(status, latestSources);
      if (topics.length) topics.slice(0, 3).forEach(topic => todayTrends.append(renderTopic(topic, true)));
      else todayTrends.textContent = 'No trend topics yet. Refresh to check your sources.';
    } else {
      todayTrends.textContent = `Trends unavailable: ${trendsRes.reason.message}`;
      const status = byId('today-source-status');
      if (status) status.textContent = `Trend request failed: ${trendsRes.reason.message}`;
    }
    todayIdeas.replaceChildren();
    if (ideasRes.status === 'fulfilled') {
      const ideas = ideasRes.value.data.ideas || [];
      if (!ideas.length) todayIdeas.innerHTML = '<p class="text-muted">Your saved ideas will show up here.</p><button class="creator-screen-link border border-ink px-2 py-1 text-xs font-black" data-target="trends">Save an idea</button>';
      ideas.slice(0, 3).forEach(idea => {
        const topic = idea.title || idea.note || idea.url;
        const row = document.createElement('div');
        row.className = 'border-t border-ink/20 py-2';
        row.innerHTML = `<div class="font-bold">${safe(topic)}</div><div class="mt-1 flex gap-2"><button class="creator-decode border border-ink bg-white px-2 py-1 text-xs font-black" data-id="${idea.id}" data-topic="${safe(topic)}">Decode</button><button class="creator-write-topic border border-ink bg-ink px-2 py-1 text-xs font-black text-white" data-topic="${safe(topic)}">Write this</button><button class="creator-add-calendar border border-ink px-2 py-1 text-xs font-black" data-topic="${safe(topic)}">Add to calendar</button></div>`;
        todayIdeas.append(row);
      });
    } else todayIdeas.textContent = `Ideas unavailable: ${ideasRes.reason.message}`;
    await loadTodayCalendar().catch(error => { todayCalendar.textContent = error.message; });
  };

  const loadProviders = async () => {
    try {
      const res = await apiGet('/api/creator/providers');
      const providers = res.data.providers || [];
      const configured = providers.filter(p => p.configured).map(p => p.provider);
      const routes = res.data.orders || {};
      const routeLabel = task => (routes[task] || []).map(name => name === 'ollama' ? 'local' : name).join(' → ');
      status.textContent = `Task routes · research ${routeLabel('researcher')} · write ${routeLabel('writer')}`;
      status.title = `Configured: ${configured.join(', ') || 'none'}\nVerify free-tier account limits before enabling remote fallbacks.`;
      status.className = 'border-2 border-ink bg-successSoft px-3 py-1 text-xs font-black';
      const byProvider = Object.fromEntries(providers.map(provider => [provider.provider, provider]));
      const checklist = [
        ['Ollama', byProvider.ollama?.configured, 'Local model configured'],
        ['Groq / Gemini keys', Boolean(byProvider.groq?.configured || byProvider.gemini?.configured), `${byProvider.groq?.configured ? 'Groq' : ''}${byProvider.groq?.configured && byProvider.gemini?.configured ? ' + ' : ''}${byProvider.gemini?.configured ? 'Gemini' : ''}${!byProvider.groq?.configured && !byProvider.gemini?.configured ? 'Add a free-tier key' : 'key configured'}`],
        ['Telegram', null, 'Check TELEGRAM_BOT_TOKEN in .env'],
        ['Instagram', byProvider.instagram?.configured, byProvider.instagram?.configured ? 'Publishing credentials configured' : 'Optional · configure in .env']
      ];
      const dot = configured => configured === true ? 'bg-success' : configured === false ? 'bg-amber' : 'bg-muted';
      const checklistMarkup = checklist.map(([label, configured, hint]) => `<div class="flex gap-2 border border-ink/30 bg-white p-2.5"><span class="mt-1 h-2.5 w-2.5 shrink-0 rounded-full ${dot(configured)}"></span><div><b class="block text-xs">${safe(label)}</b><span class="text-[11px] text-muted">${safe(hint)}</span></div></div>`).join('');
      if (todaySetup) todaySetup.innerHTML = checklistMarkup;
      const settingsList = byId('settings-provider-list');
      if (settingsList) settingsList.innerHTML = providers.map(provider => `<div class="flex items-center gap-3 border border-ink/30 bg-white p-3"><span class="h-2.5 w-2.5 rounded-full ${dot(provider.configured)}"></span><div><b class="block capitalize">${safe(provider.provider)}</b><span class="text-xs text-muted">${safe(provider.model || (provider.configured ? 'Configured' : 'Not configured'))}${provider.local ? ' · local' : ''}</span></div></div>`).join('');
      try {
        const featureRes = await apiGet('/api/creator/features');
        const youtube = featureRes.data.features?.youtube_runtime || {};
        const setup = byId('settings-youtube-status');
        if (setup) setup.textContent = `yt-dlp ${youtube.yt_dlp_version || 'unknown'} · JS runtime ${youtube.js_runtime || (youtube.deno_available ? 'deno' : 'missing')} · yt-dlp-ejs ${youtube.ejs_installed ? 'installed' : 'missing'} · captions ${youtube.captions_installed ? 'installed' : 'missing'}${youtube.messages?.length ? ` — ${youtube.messages.join(' ')}` : ''}`;
      } catch (featureError) {
        const setup = byId('settings-youtube-status');
        if (setup) setup.textContent = `YouTube runtime status unavailable: ${featureError.message}`;
      }
    } catch (error) {
      status.textContent = `Model setup unavailable: ${error.message}`;
      status.className = 'border-2 border-ink bg-dangerSoft px-3 py-1 text-xs font-black';
    }
  };

  const loadIdeas = async () => {
    const res = await apiGet('/api/creator/ideas');
    const ideas = res.data.ideas || [];
    ideasList.replaceChildren();
    if (!ideas.length) {
      ideasList.innerHTML = '<div class="border border-ink/30 bg-white p-3"><b class="text-sm">Start your idea bank</b><p class="mt-1 text-xs text-muted">Save a post or video URL with optional notes, then decode it into a writing brief.</p><button class="creator-focus-input mt-2 border border-ink px-2 py-1 text-xs font-black" data-target="trends" data-input="creator-idea-url">Save your first idea</button></div>';
      return;
    }
    ideas.forEach(idea => {
      const row = document.createElement('div');
      row.className = 'flex items-center gap-2 border-t border-ink/20 pt-2';
      const topic = idea.title || idea.note || idea.url;
      row.className = 'flex flex-wrap items-center gap-2 border-t border-ink/20 pt-2';
      row.innerHTML = `<a class="min-w-0 flex-1 truncate font-bold underline" href="${safe(idea.url)}" target="_blank" rel="noopener">${safe(idea.title || idea.url)}</a>
        <button class="creator-decode border border-ink px-2 py-1 text-xs font-black" data-id="${idea.id}" data-topic="${safe(topic)}">Decode</button>
        <button class="creator-write-topic border border-ink bg-ink px-2 py-1 text-xs font-black text-white" data-topic="${safe(topic)}">Write this</button>
        <button class="creator-add-calendar border border-ink px-2 py-1 text-xs font-black" data-topic="${safe(topic)}">Add to calendar</button>
        <button class="creator-delete-idea border border-ink px-2 py-1 text-xs font-black" data-id="${idea.id}" aria-label="Delete idea">×</button>`;
      ideasList.append(row);
    });
  };

  const toIsoLocal = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  let calView = 'month';
  let calStatusFilter = 'all';
  let calAnchorDate = new Date();
  calAnchorDate.setHours(0, 0, 0, 0);
  let calSelectedIso = toIsoLocal(calAnchorDate);
  let calSelectedItemId = null;
  let cachedCalendarItems = [];

  const calPlatformBadge = platform => {
    const p = String(platform || '');
    if (p.includes('reel')) return { label: 'IG Reel', accent: 'border-l-4 border-l-forge', pill: 'bg-forgeSoft text-forge' };
    if (p.includes('carousel')) return { label: 'Carousel', accent: 'border-l-4 border-l-amber', pill: 'bg-amberSoft text-ink' };
    return { label: p.replace('_', ' ') || 'Post', accent: 'border-l-4 border-l-ink', pill: 'bg-soft text-ink' };
  };

  const calStatusTone = status => (
    status === 'published' ? 'bg-successSoft text-success'
      : status === 'approved' ? 'bg-successSoft text-ink'
      : status === 'draft' ? 'bg-amberSoft text-ink'
      : 'bg-soft text-muted'
  );

  const calActionButtons = item => {
    if (item.status === 'planned') {
      return `<button class="creator-draft border-2 border-ink bg-white hover:bg-soft px-2.5 py-1 text-[11px] font-black" data-id="${item.id}">Generate Draft</button>`;
    }
    if (item.status === 'draft') {
      return `<button class="creator-preview border border-ink bg-white hover:bg-soft px-2.5 py-1 text-[11px] font-black" data-id="${item.id}">Review</button>
        <button class="creator-approve border-2 border-ink bg-successSoft hover:bg-success/30 px-2.5 py-1 text-[11px] font-black" data-id="${item.id}">Approve</button>`;
    }
    if (item.status === 'approved' && item.media_path) {
      return `<button class="creator-preview border border-ink bg-white hover:bg-soft px-2.5 py-1 text-[11px] font-black" data-id="${item.id}">Review</button>
        <button class="creator-validate-instagram border border-ink bg-white hover:bg-soft px-2.5 py-1 text-[11px] font-black" data-id="${item.id}">Validate IG</button>
        <button class="creator-publish border-2 border-ink bg-forge text-white px-2.5 py-1 text-[11px] font-black" data-id="${item.id}">Publish</button>`;
    }
    if (item.status === 'published') {
      return `<a class="inline-flex items-center gap-1 border border-ink bg-successSoft px-2.5 py-1 text-[11px] font-black text-success underline" href="${safe(item.permalink || '#')}" target="_blank" rel="noopener">View Published Reel</a>`;
    }
    return '<span class="text-[11px] font-black text-success">Approved · attach a clip in Video Clips to publish</span>';
  };

  const renderDayInspector = () => {
    const labelEl = byId('cal-selected-date-label');
    const countEl = byId('cal-selected-date-count');
    const slotsEl = byId('cal-day-slots-list');
    if (!slotsEl) return;

    const todayIso = toIsoLocal(new Date());
    const [yy, mm, dd] = (calSelectedIso || todayIso).split('-').map(Number);
    const parsedDay = new Date(yy, (mm || 1) - 1, dd || 1);
    const niceDay = Number.isNaN(parsedDay.getTime())
      ? calSelectedIso
      : parsedDay.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
    if (labelEl) labelEl.textContent = calSelectedIso === todayIso ? `${niceDay} · Today` : niceDay;

    const dayItems = cachedCalendarItems.filter(it => (
      it.slot_date === calSelectedIso && (calStatusFilter === 'all' || it.status === calStatusFilter)
    ));
    if (countEl) countEl.textContent = `${dayItems.length} slot${dayItems.length === 1 ? '' : 's'}`;

    slotsEl.replaceChildren();
    if (!dayItems.length) {
      slotsEl.innerHTML = `<div class="border border-dashed border-ink/40 bg-paper p-3 text-xs text-muted">
        Nothing scheduled for <b>${safe(niceDay)}</b>. Add a topic above or drag an existing card onto this day.
      </div>`;
      return;
    }

    dayItems.forEach(item => {
      const pInfo = calPlatformBadge(item.platform);
      const isSelected = Number(calSelectedItemId) === Number(item.id);
      const card = document.createElement('div');
      card.className = `border-2 ${isSelected ? 'border-forge bg-forgeSoft/30' : 'border-ink bg-paper'} ${pInfo.accent} p-2.5 space-y-2 transition-colors`;
      card.innerHTML = `<div class="flex flex-wrap items-center justify-between gap-1.5">
          <span class="border border-ink px-1.5 py-0.5 text-[10px] font-black uppercase ${pInfo.pill}">${safe(pInfo.label)}</span>
          <span class="border border-ink px-1.5 py-0.5 text-[10px] font-black uppercase ${calStatusTone(item.status)}">${safe(item.status)}</span>
        </div>
        <p class="text-xs font-black leading-snug text-ink">${safe(item.topic)}</p>
        <div class="grid grid-cols-2 gap-1.5 text-[11px]">
          <input type="date" class="cal-edit-date border border-ink/50 bg-white px-1.5 py-1 font-bold" value="${safe(item.slot_date)}" data-id="${item.id}" aria-label="Slot date" />
          <input type="time" class="cal-edit-time border border-ink/50 bg-white px-1.5 py-1 font-bold" value="${safe(item.slot_time || '10:00')}" data-id="${item.id}" aria-label="Slot time" />
        </div>
        <div class="flex flex-wrap items-center gap-1.5 pt-1 border-t border-ink/15">${calActionButtons(item)}</div>`;
      slotsEl.append(card);
    });
  };

  const renderCalendarWorkspace = () => {
    const items = cachedCalendarItems;
    const todayIso = toIsoLocal(new Date());
    const filtered = items.filter(it => calStatusFilter === 'all' || it.status === calStatusFilter);

    // Update KPI counters
    if (byId('cal-stat-total')) byId('cal-stat-total').textContent = String(items.length);
    if (byId('cal-stat-planned')) byId('cal-stat-planned').textContent = String(items.filter(i => i.status === 'planned').length);
    if (byId('cal-stat-draft')) byId('cal-stat-draft').textContent = String(items.filter(i => i.status === 'draft').length);
    if (byId('cal-stat-approved')) byId('cal-stat-approved').textContent = String(items.filter(i => i.status === 'approved').length);
    if (byId('cal-stat-published')) byId('cal-stat-published').textContent = String(items.filter(i => i.status === 'published').length);

    const byDate = new Map();
    filtered.forEach(item => {
      if (!byDate.has(item.slot_date)) byDate.set(item.slot_date, []);
      byDate.get(item.slot_date).push(item);
    });

    const weekdayHeader = byId('cal-weekday-header');
    const monthLabel = byId('cal-month-label');

    if (calView === 'agenda') {
      weekdayHeader?.classList.add('hidden');
      weekdayHeader?.classList.remove('sm:grid');
      calendarWeek?.classList.add('hidden');
      calendarList?.classList.remove('hidden');
      if (monthLabel) monthLabel.textContent = 'Upcoming Agenda';
    } else {
      weekdayHeader?.classList.remove('hidden');
      weekdayHeader?.classList.add('sm:grid');
      calendarWeek?.classList.remove('hidden');
      calendarList?.classList.add('hidden');
    }

    const bindDropTarget = (el, iso) => {
      el.addEventListener('dragover', ev => { ev.preventDefault(); el.classList.add('bg-amberSoft/60'); });
      el.addEventListener('dragleave', () => { el.classList.remove('bg-amberSoft/60'); });
      el.addEventListener('drop', async ev => {
        ev.preventDefault();
        el.classList.remove('bg-amberSoft/60');
        const calId = ev.dataTransfer?.getData('text/kiln-cal-id');
        if (!calId) return;
        try {
          await apiFetch(`/api/creator/calendar/${encodeURIComponent(calId)}`, {
            method: 'PATCH',
            body: JSON.stringify({ slot_date: iso }),
            headers: { 'Content-Type': 'application/json' }
          });
          calSelectedIso = iso;
          await loadCalendar();
        } catch (err) {
          alert(`Move failed: ${err.message}`);
        }
      });
    };

    if (calendarWeek && calView !== 'agenda') {
      calendarWeek.replaceChildren();
      const dates = [];
      let activeMonth = calAnchorDate.getMonth();

      if (calView === 'week') {
        const dow = (calAnchorDate.getDay() + 6) % 7; // Mon=0..Sun=6
        const weekStart = new Date(calAnchorDate);
        weekStart.setDate(calAnchorDate.getDate() - dow);
        for (let i = 0; i < 7; i += 1) {
          const d = new Date(weekStart);
          d.setDate(weekStart.getDate() + i);
          dates.push(d);
        }
        if (monthLabel) {
          const endD = dates[6];
          monthLabel.textContent = `${weekStart.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} – ${endD.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`;
        }
      } else {
        const y = calAnchorDate.getFullYear();
        activeMonth = calAnchorDate.getMonth();
        if (monthLabel) monthLabel.textContent = calAnchorDate.toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
        const first = new Date(y, activeMonth, 1);
        const last = new Date(y, activeMonth + 1, 0);
        const startOffset = (first.getDay() + 6) % 7;
        const gridStart = new Date(first);
        gridStart.setDate(first.getDate() - startOffset);
        const totalDays = Math.ceil((startOffset + last.getDate()) / 7) * 7;
        for (let i = 0; i < totalDays; i += 1) {
          const d = new Date(gridStart);
          d.setDate(gridStart.getDate() + i);
          dates.push(d);
        }
      }

      dates.forEach(day => {
        const iso = toIsoLocal(day);
        const dayItems = byDate.get(iso) || [];
        const isToday = iso === todayIso;
        const isSelected = iso === calSelectedIso;
        const inMonth = calView === 'week' || day.getMonth() === activeMonth;

        const cell = document.createElement('div');
        cell.className = [
          'group relative border-b border-r border-ink/20 p-1.5 flex flex-col justify-between gap-1 transition-colors cursor-pointer min-w-0',
          calView === 'week' ? 'min-h-[240px]' : 'min-h-[108px]',
          isSelected ? 'bg-forgeSoft/40 ring-2 ring-inset ring-forge' : inMonth ? 'bg-white hover:bg-paper' : 'bg-soft/50 text-muted hover:bg-soft'
        ].join(' ');
        cell.dataset.slotDate = iso;

        const topBar = document.createElement('div');
        topBar.className = 'flex items-center justify-between gap-1';
        const dateBadge = document.createElement('span');
        dateBadge.className = isToday
          ? 'inline-flex items-center justify-center h-5 min-w-[20px] px-1.5 bg-forge text-white text-[10px] font-black'
          : `text-[11px] font-black ${inMonth ? 'text-ink' : 'text-muted'}`;
        dateBadge.textContent = day.getDate() === 1 && calView === 'month'
          ? day.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
          : String(day.getDate());

        const addHint = document.createElement('button');
        addHint.type = 'button';
        addHint.className = 'cal-cell-quick-add opacity-0 group-hover:opacity-100 border border-ink/50 bg-white hover:bg-amberSoft px-1 text-[10px] font-black transition-opacity';
        addHint.title = `Schedule on ${iso}`;
        addHint.textContent = '+';
        addHint.addEventListener('click', ev => {
          ev.stopPropagation();
          calSelectedIso = iso;
          renderCalendarWorkspace();
          byId('cal-quick-topic')?.focus();
        });
        topBar.append(dateBadge, addHint);
        cell.append(topBar);

        const pillsWrap = document.createElement('div');
        pillsWrap.className = 'space-y-1 flex-1 min-w-0';
        const maxVisible = calView === 'week' ? 8 : 3;
        dayItems.slice(0, maxVisible).forEach(item => {
          const pInfo = calPlatformBadge(item.platform);
          const pill = document.createElement('button');
          pill.type = 'button';
          pill.draggable = true;
          pill.className = `w-full text-left border border-ink/60 ${pInfo.accent} ${calStatusTone(item.status)} px-1.5 py-1 text-[10px] leading-tight cursor-grab hover:border-ink transition-all block truncate`;
          pill.title = `${item.slot_time || '10:00'} · ${item.topic} (${item.status})`;
          pill.innerHTML = `<span class="font-black">${safe(item.slot_time || '10:00')}</span> ${safe(item.topic)}`;
          pill.addEventListener('dragstart', ev => { ev.dataTransfer?.setData('text/kiln-cal-id', String(item.id)); });
          pill.addEventListener('click', ev => {
            ev.stopPropagation();
            calSelectedIso = iso;
            calSelectedItemId = item.id;
            renderCalendarWorkspace();
          });
          pillsWrap.append(pill);
        });
        if (dayItems.length > maxVisible) {
          const more = document.createElement('div');
          more.className = 'text-[10px] font-black text-forge px-1';
          more.textContent = `+${dayItems.length - maxVisible} more`;
          pillsWrap.append(more);
        }
        cell.append(pillsWrap);

        cell.addEventListener('click', () => {
          calSelectedIso = iso;
          calSelectedItemId = dayItems[0]?.id || null;
          renderCalendarWorkspace();
        });
        bindDropTarget(cell, iso);
        calendarWeek.append(cell);
      });
    }

    if (calendarList) {
      calendarList.replaceChildren();
      if (!filtered.length) {
        calendarList.innerHTML = '<div class="border-2 border-dashed border-ink/40 bg-white p-5 text-center space-y-2"><b>Your calendar is open.</b><p class="text-xs text-muted">Click any day on the calendar to quick-schedule, or use Plan 3 slots / Fill my week / Batch week.</p><button class="creator-screen-link border-2 border-ink bg-amberSoft px-3 py-1.5 text-xs font-black" data-target="trends">Find Trending Topics</button></div>';
      } else {
        filtered.forEach(item => {
          const pInfo = calPlatformBadge(item.platform);
          const row = document.createElement('div');
          row.className = `flex flex-wrap items-center justify-between gap-3 border-2 border-ink bg-white ${pInfo.accent} p-3 cursor-grab shadow-xs`;
          row.draggable = true;
          row.addEventListener('dragstart', ev => { ev.dataTransfer?.setData('text/kiln-cal-id', String(item.id)); });
          row.innerHTML = `<div class="min-w-0 flex-1 space-y-1">
              <div class="flex flex-wrap items-center gap-1.5">
                <b class="text-xs">${safe(item.slot_date)} · ${safe(item.slot_time)}</b>
                <span class="border border-ink px-1.5 py-0.5 text-[10px] font-black uppercase ${pInfo.pill}">${safe(pInfo.label)}</span>
                <span class="border border-ink px-1.5 py-0.5 text-[10px] font-black uppercase ${calStatusTone(item.status)}">${safe(item.status)}</span>
              </div>
              <div class="text-sm font-bold">${safe(item.topic)}</div>
            </div>
            <div class="flex flex-wrap items-center gap-1.5 shrink-0">${calActionButtons(item)}</div>`;
          row.addEventListener('click', ev => {
            if (ev.target.closest('button, a')) return;
            calSelectedIso = item.slot_date;
            calSelectedItemId = item.id;
            renderDayInspector();
          });
          calendarList.append(row);
        });
      }
    }

    renderDayInspector();
  };

  const loadCalendar = async () => {
    const res = await apiGet('/api/creator/calendar?days=60');
    cachedCalendarItems = res.data.items || [];
    renderCalendarWorkspace();
    await loadTodayCalendar().catch(() => {});
  };

  byId('cal-prev-btn')?.addEventListener('click', () => {
    if (calView === 'week') calAnchorDate.setDate(calAnchorDate.getDate() - 7);
    else calAnchorDate.setMonth(calAnchorDate.getMonth() - 1);
    renderCalendarWorkspace();
  });
  byId('cal-next-btn')?.addEventListener('click', () => {
    if (calView === 'week') calAnchorDate.setDate(calAnchorDate.getDate() + 7);
    else calAnchorDate.setMonth(calAnchorDate.getMonth() + 1);
    renderCalendarWorkspace();
  });
  byId('cal-today-btn')?.addEventListener('click', () => {
    calAnchorDate = new Date();
    calAnchorDate.setHours(0, 0, 0, 0);
    calSelectedIso = toIsoLocal(calAnchorDate);
    renderCalendarWorkspace();
  });
  byId('cal-view-switcher')?.addEventListener('click', ev => {
    const btn = ev.target.closest('.cal-view-btn');
    if (!btn) return;
    calView = btn.dataset.calView || 'month';
    document.querySelectorAll('.cal-view-btn').forEach((b, idx) => {
      const active = b === btn;
      const borderCls = idx > 0 ? 'border-l border-ink/20 ' : '';
      b.className = `cal-view-btn px-3 py-1.5 ${borderCls}${active ? 'bg-ink text-white' : 'bg-white text-ink hover:bg-soft'}`;
    });
    renderCalendarWorkspace();
  });
  byId('cal-status-filters')?.addEventListener('click', ev => {
    const btn = ev.target.closest('.cal-status-btn');
    if (!btn) return;
    calStatusFilter = btn.dataset.status || 'all';
    document.querySelectorAll('.cal-status-btn').forEach(b => {
      const active = b === btn;
      b.className = `cal-status-btn border-2 border-ink ${active ? 'bg-ink text-white' : 'bg-white hover:bg-soft'} px-2.5 py-1`;
    });
    renderCalendarWorkspace();
  });
  byId('cal-quick-add-btn')?.addEventListener('click', async ev => {
    const btn = ev.currentTarget;
    const topicInput = byId('cal-quick-topic');
    const topic = topicInput?.value.trim() || '';
    if (!topic) { topicInput?.focus(); return; }
    const platform = byId('cal-quick-platform')?.value || 'instagram_reel';
    const slotTime = byId('cal-quick-time')?.value || '10:00';
    btn.disabled = true;
    btn.textContent = 'Scheduling…';
    try {
      const planned = await apiPost('/api/creator/calendar/plan', { slots: 1, platform, topics: [topic] });
      const created = planned?.data?.items?.[0];
      if (created?.id) {
        await apiFetch(`/api/creator/calendar/${encodeURIComponent(created.id)}`, {
          method: 'PATCH',
          body: JSON.stringify({ slot_date: calSelectedIso, slot_time: slotTime }),
          headers: { 'Content-Type': 'application/json' }
        });
        calSelectedItemId = created.id;
      }
      if (topicInput) topicInput.value = '';
      await loadCalendar();
    } catch (error) {
      alert(`Could not schedule slot: ${error.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = '+ Schedule on This Day';
    }
  });
  byId('cal-day-slots-list')?.addEventListener('change', async ev => {
    const dateInput = ev.target.closest('.cal-edit-date');
    const timeInput = ev.target.closest('.cal-edit-time');
    const target = dateInput || timeInput;
    if (!target) return;
    const id = target.dataset.id;
    const body = dateInput ? { slot_date: dateInput.value } : { slot_time: timeInput.value };
    if (!id || !(dateInput ? dateInput.value : timeInput.value)) return;
    try {
      await apiFetch(`/api/creator/calendar/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: JSON.stringify(body),
        headers: { 'Content-Type': 'application/json' }
      });
      if (dateInput) calSelectedIso = dateInput.value;
      await loadCalendar();
    } catch (err) {
      alert(`Update failed: ${err.message}`);
    }
  });

  const loadCompetitors = async () => {
    const res = await apiGet('/api/creator/competitors');
    competitorsList.replaceChildren();
    const feeds = res.data.competitors || [];
    if (!feeds.length) competitorsList.innerHTML = '<div class="border border-ink/30 bg-white p-3 text-xs text-muted">No feeds saved yet. Add a public YouTube channel feed to compare its topics.</div>';
    feeds.forEach(feed => {
      const row = document.createElement('div');
      row.className = 'border-t border-ink/20 pt-2 text-xs';
      const title = document.createElement('b');
      title.textContent = feed.label;
      const count = document.createElement('span');
      count.className = 'ml-2 border border-ink/30 bg-soft px-1.5 py-0.5 font-bold';
      count.textContent = `${Number(feed.last_post_count || 0)} recent posts`;
      const url = document.createElement('div');
      url.className = 'mt-1 break-all text-muted';
      url.textContent = feed.feed_url;
      row.append(title, count, url);
      if (feed.last_error) {
        const error = document.createElement('div');
        error.className = 'mt-1 font-bold text-red-800';
        error.textContent = feed.last_error;
        row.append(error);
      } else if (feed.last_checked_at) {
        const checked = document.createElement('div');
        checked.className = 'mt-1 text-muted';
        checked.textContent = `Last checked ${feed.last_checked_at}`;
        row.append(checked);
      }
      competitorsList.append(row);
    });
  };

  const loadGaps = async () => {
    const res = await apiGet('/api/creator/gaps');
    gapsList.replaceChildren();
    const gaps = res.data.gaps || [];
    if (!gaps.length) {
      gapsList.innerHTML = '<div class="border border-ink/30 bg-white p-3 text-xs text-muted">Collect competitor posts, then compare them with your saved trend topics to reveal gaps.</div>';
      return;
    }
    gaps.forEach(gap => {
      const row = document.createElement('div');
      row.className = 'border-t border-ink/20 pt-2';
      row.innerHTML = `<b>${safe(gap.title)}</b><div class="text-xs text-muted">Gap score ${gap.gap_score} · competitor title overlap ${gap.competitor_coverage}</div><div class="mt-2 flex gap-2"><button class="creator-write-topic border border-ink bg-ink px-2 py-1 text-xs font-black text-white" data-topic="${safe(gap.title)}">Write this</button><button class="creator-add-calendar border border-ink px-2 py-1 text-xs font-black" data-topic="${safe(gap.title)}">Add to calendar</button></div>`;
      gapsList.append(row);
    });
  };

  byId('creator-trends-refresh')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    trendsList.textContent = 'Fetching Google Trends, Google News, Hacker News, GDELT, and regional YouTube sources…';
    try {
      const niche = byId('creator-niche').value.trim() || 'AI and technology';
      const res = await apiGet(`/api/creator/trending?niche=${encodeURIComponent(niche)}&limit=20&region=${encodeURIComponent(getRegion())}`);
      const topics = res.data.topics || [];
      latestTopics = topics;
      latestSources = res.data.sources || [];
      trendsList.replaceChildren();
      const sourceSummary = document.createElement('div');
      sourceSummary.className = 'mb-2 flex flex-wrap gap-1.5';
      const sourceRows = res.data.sources || [];
      showSourceStatuses(sourceSummary, sourceRows);
      trendsList.append(sourceSummary);
      if (!topics.length) {
        const empty = document.createElement('div');
        empty.className = 'border border-ink/30 bg-white p-4';
        empty.innerHTML = '<b>No topic signals yet.</b><p class="mt-1 text-xs text-muted">Review the source statuses above, check your network, and try again.</p>';
        trendsList.append(empty);
        await loadToday(false);
        return;
      }
      topics.forEach(topic => trendsList.append(renderTopic(topic)));
      await loadToday(false);
      loadCalendar().catch(() => {});
    } catch (error) {
      trendsList.textContent = `Trend refresh failed: ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });

  byId('creator-idea-save')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await apiPost('/api/creator/ideas', {
        url: byId('creator-idea-url').value.trim(),
        title: byId('creator-idea-title').value.trim(),
        note: byId('creator-idea-note').value.trim()
      });
      byId('creator-idea-url').value = '';
      byId('creator-idea-title').value = '';
      byId('creator-idea-note').value = '';
      await loadIdeas();
      await loadToday(false);
    } catch (error) {
      alert(`Could not save idea: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  });

  document.addEventListener('click', async event => {
    const decodeButton = event.target.closest('.creator-decode');
    const deleteButton = event.target.closest('.creator-delete-idea');
    if (!decodeButton && !deleteButton) return;
    try {
      if (deleteButton) {
        await apiFetch(`/api/creator/ideas/${deleteButton.dataset.id}`, { method: 'DELETE' });
        await loadIdeas();
        await loadToday(false);
      } else if (decodeButton) {
        const result = byId('creator-idea-decode-result');
        result.classList.remove('hidden');
        result.textContent = 'Analyzing transcript/notes with your selected local-first model…';
        const res = await apiPost(`/api/creator/ideas/${decodeButton.dataset.id}/decode`, { transcript: '' });
        const topic = decodeButton.dataset.topic || decodeButton.parentElement.querySelector('a')?.textContent || 'Decoded idea';
        result.innerHTML = `<p class="whitespace-pre-wrap">${safe(res.data.analysis)}</p><div class="mt-3 flex gap-2"><button class="creator-write-topic border border-ink bg-ink px-2 py-1 text-xs font-black text-white" data-topic="${safe(topic)}">Write this</button><button class="creator-add-calendar border border-ink px-2 py-1 text-xs font-black" data-topic="${safe(topic)}">Add to calendar</button></div>`;
        await loadToday(false);
      }
    } catch (error) {
      const result = byId('creator-idea-decode-result');
      result.classList.remove('hidden');
      result.textContent = error.message;
    }
  });

  byId('creator-calendar-plan')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await apiPost('/api/creator/calendar/plan', { slots: 3, platform: 'linkedin_post', topics: [] });
      await loadCalendar();
    } catch (error) {
      alert(`Could not plan calendar: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  });

  document.querySelector('[data-creator-screen="calendar"]')?.addEventListener('click', async event => {
    const draftButton = event.target.closest('.creator-draft');
    const previewButton = event.target.closest('.creator-preview');
    const publishButton = event.target.closest('.creator-publish');
    const validateButton = event.target.closest('.creator-validate-instagram');
    const button = event.target.closest('.creator-approve');
    if (draftButton) {
      draftButton.disabled = true;
      const preview = byId('creator-calendar-preview');
      preview.classList.remove('hidden');
      preview.textContent = 'Generating with your local-first model and public sources…';
      try {
        const res = await apiPost(`/api/creator/calendar/${draftButton.dataset.id}/draft`, {});
        preview.textContent = res.data.content;
        await loadCalendar();
      } catch (error) {
        preview.textContent = error.message;
        draftButton.disabled = false;
      }
      return;
    }
    if (previewButton) {
      let item = cachedCalendarItems.find(row => String(row.id) === previewButton.dataset.id);
      if (!item) {
        const res = await apiGet('/api/creator/calendar?days=60');
        item = (res.data.items || []).find(row => String(row.id) === previewButton.dataset.id);
      }
      const preview = byId('creator-calendar-preview');
      preview.classList.remove('hidden');
      preview.textContent = item?.content || 'No draft saved.';
      return;
    }
    if (validateButton) {
      validateButton.disabled = true;
      const preview = byId('creator-calendar-preview');
      preview.classList.remove('hidden');
      preview.textContent = 'Creating an Instagram Reel container for validation. This will not publish…';
      try {
        const res = await apiPost(`/api/creator/calendar/${validateButton.dataset.id}/validate-instagram`, {});
        preview.textContent = `${res.message} Specs: ${JSON.stringify(res.data.media_specs)}`;
      } catch (error) {
        preview.textContent = `Instagram validation failed: ${error.message}`;
      } finally {
        validateButton.disabled = false;
      }
      return;
    }
    if (publishButton) {
      if (!window.confirm('Publish this approved reel to your Instagram account now?')) return;
      publishButton.disabled = true;
      publishButton.textContent = 'Publishing…';
      try {
        const res = await apiPost(`/api/creator/calendar/${publishButton.dataset.id}/publish`, {});
        const preview = byId('creator-calendar-preview');
        preview.classList.remove('hidden');
        preview.innerHTML = `Published: <a class="underline font-black" href="${safe(res.data.permalink)}" target="_blank" rel="noopener">Open Instagram reel</a>`;
        await loadCalendar();
      } catch (error) {
        alert(`Instagram publishing failed: ${error.message}`);
        publishButton.disabled = false;
        publishButton.textContent = 'Publish';
      }
      return;
    }
    if (!button) return;
    button.disabled = true;
    try {
      await apiFetch(`/api/creator/calendar/${button.dataset.id}`, {
        method: 'PATCH', body: JSON.stringify({ status: 'approved' }),
        headers: { 'Content-Type': 'application/json' }
      });
      await loadCalendar();
    } catch (error) {
      alert(`Could not approve slot: ${error.message}`);
      button.disabled = false;
    }
  });

  byId('creator-competitor-add')?.addEventListener('click', async () => {
    const output = byId('creator-competitor-status');
    if (output) output.textContent = 'Resolving and saving YouTube channel…';
    try {
      const saved = await apiPost('/api/creator/competitors', {
        label: byId('creator-competitor-label').value.trim(),
        feed_url: byId('creator-competitor-url').value.trim()
      });
      byId('creator-competitor-label').value = '';
      byId('creator-competitor-url').value = '';
      await loadCompetitors();
      if (output) output.textContent = saved.message || 'YouTube channel feed saved.';
    } catch (error) {
      if (output) output.textContent = `Could not save competitor: ${error.message}`;
    }
  });

  byId('creator-competitor-collect')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    const output = byId('creator-competitor-status');
    button.disabled = true;
    if (output) output.textContent = 'Collecting recent public channel videos…';
    try {
      const res = await apiPost('/api/creator/competitors/collect', {});
      const feeds = res.data.feeds || [];
      if (output) output.textContent = feeds.map(feed => `${feed.label}: ${feed.post_count} posts${feed.error ? ` · ${feed.error}` : ''}`).join(' | ') || `Collected ${res.data.collected} public videos.`;
      await loadCompetitors();
      await loadGaps();
    } catch (error) {
      if (output) output.textContent = `Could not collect feeds: ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });
  byId('creator-gaps-refresh')?.addEventListener('click', () => loadGaps().catch(error => { gapsList.textContent = error.message; }));

  document.addEventListener('click', event => {
    const writeButton = event.target.closest('.creator-write-topic, .creator-use-topic');
    if (writeButton) writeThis(writeButton.dataset.topic);
    const calendarButton = event.target.closest('.creator-add-calendar');
    if (calendarButton) addToCalendar(calendarButton.dataset.topic);
  });
  byId('studio-dock-calendar-btn')?.addEventListener('click', () => addToCalendar(byId('pipeline-topic-input')?.value.trim()));

  byId('today-refresh')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    button.textContent = 'Refreshing…';
    todayTrends.textContent = 'Checking public trend and news sources…';
    try { await loadToday(); }
    catch (error) { todayTrends.textContent = `Could not refresh trends: ${error.message}`; }
    finally { button.disabled = false; button.textContent = 'Refresh trends'; }
  });
  trendsList?.addEventListener('click', event => {
    if (event.target.closest('.creator-refresh-empty')) byId('creator-trends-refresh')?.click();
  });
  document.querySelectorAll('.creator-niche-chip').forEach(chip => chip.addEventListener('click', () => {
    byId('creator-niche').value = chip.dataset.niche;
    byId('creator-trends-refresh')?.click();
  }));
  document.querySelectorAll('.creator-trends-region').forEach(select => select.addEventListener('change', () => {
    const region = select.value;
    localStorage.setItem('kiln_trends_region', region);
    document.querySelectorAll('.creator-trends-region').forEach(other => { other.value = region; });
    if (!byId('workspace-today').classList.contains('hidden')) byId('today-refresh')?.click();
    else if (!byId('creator-tools').classList.contains('hidden')) byId('creator-trends-refresh')?.click();
  }));
  document.addEventListener('click', event => {
    const focusButton = event.target.closest('.creator-focus-input');
    if (!focusButton) return;
    window.kilnNavigate?.(focusButton.dataset.target || 'trends');
    setTimeout(() => byId(focusButton.dataset.input)?.focus(), 30);
  });

  byId('creator-voice-videos')?.addEventListener('change', event => {
    const files = [...(event.currentTarget?.files || [])];
    const lbl = byId('creator-voice-videos-label');
    if (lbl) lbl.textContent = files.length ? `${files.length} video sample${files.length === 1 ? '' : 's'} selected (${files.map(f => f.name).join(', ')})` : 'Or select 3–4 sample videos to transcribe…';
  });

  byId('creator-voice-build')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    const output = byId('creator-voice-result');
    try {
      const videos = [...(byId('creator-voice-videos')?.files || [])];
      let res;
      if (videos.length) {
        const form = new FormData();
        videos.forEach(file => form.append('files', file));
        form.append('niche', byId('creator-niche').value.trim() || 'AI and technology');
        res = await apiFetch('/api/creator/voice-profile/videos', { method: 'POST', body: form });
      } else {
        const sample_texts = byId('creator-voice-samples').value.split(/\n\s*---+\s*\n/).map(s => s.trim()).filter(Boolean);
        res = await apiPost('/api/creator/voice-profile', {
          sample_texts, niche: byId('creator-niche').value.trim() || 'AI and technology'
        });
      }
      const profile = res.data.voice_profile;
      output.innerHTML = `<div class="border border-ink/30 bg-white p-3"><b>Profile analyzed from ${profile.sample_count} samples</b><div class="mt-2 flex flex-wrap gap-1.5"><span class="border border-ink/40 bg-soft px-2 py-1 text-xs">${profile.average_words_per_sentence} words / sentence</span><span class="border border-ink/40 bg-soft px-2 py-1 text-xs">${profile.contractions_per_100} contractions / 100 words</span><span class="border border-ink/40 bg-soft px-2 py-1 text-xs">${profile.first_person_words_per_100} first-person / 100 words</span></div></div><div><b class="text-xs uppercase tracking-wide">Signature openings</b><div class="mt-1 flex flex-wrap gap-1.5">${(profile.opening_examples || []).map(phrase => `<span class="border border-ink/30 bg-forgeSoft px-2 py-1 text-xs">${safe(phrase)}</span>`).join('') || '<span class="text-xs text-muted">No repeated opening pattern yet.</span>'}</div></div><div><b class="text-xs uppercase tracking-wide">Repeated phrases</b><div class="mt-1 flex flex-wrap gap-1.5">${(profile.repeated_phrases || []).map(phrase => `<span class="border border-ink/30 bg-soft px-2 py-1 text-xs">${safe(phrase)}</span>`).join('') || '<span class="text-xs text-muted">No repeated phrases detected.</span>'}</div></div><p class="text-[11px] text-muted">${safe(profile.guidance || 'Sample text was analyzed in memory.')}</p>`;
    } catch (error) {
      output.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  const clipsById = new Map();
  let editingClipId = 0;
  let editingClipRawDuration = 30;
  const templatePresets = {
    viral_pop: { layout: 'blur', caption: 'highlight', speed: '1.0', boost: true },
    cinematic_letterbox: { layout: 'blur', caption: 'background', speed: '1.0', boost: true },
    podcast_card: { layout: 'blur', caption: 'paper', speed: '1.0', boost: true },
    kinetic_zoom: { layout: 'face_crop', caption: 'smash', speed: '1.1', boost: true },
    clean_minimal: { layout: 'blur', caption: 'classic', speed: '1.0', boost: false }
  };

  const CAPTION_STYLE_ALIASES = { bold_pop: 'highlight', yellow_box: 'outline', clean_bar: 'background' };
  const normalizeCapStyle = v => CAPTION_STYLE_ALIASES[v] || v || 'highlight';
  const CAPTION_COLORS = [
    { hex: '#FFE820', name: 'Yellow' },
    { hex: '#7C3AED', name: 'Purple' },
    { hex: '#22C55E', name: 'Green' },
    { hex: '#FF5B22', name: 'Kiln Orange' },
    { hex: '#EC4899', name: 'Neon Pink' },
    { hex: '#38BDF8', name: 'Sky Blue' }
  ];
  const CAPTION_CARDS = [
    { id: 'classic', label: 'Classic', fn: () => '<span style="color:#fff;font-weight:700">Hey everyone.</span>' },
    { id: 'highlight', label: 'Highlight', fn: c => `<span style="color:#fff;font-weight:900">QUICK </span><span style="color:${c};font-weight:900">10-MIN</span>` },
    { id: 'smash', label: 'Smash', fn: () => '<span style="color:#fff;font-weight:900;letter-spacing:0.04em">10-MINUTE</span>' },
    { id: 'box', label: 'Box', fn: c => `<span style="color:#fff;font-weight:700">a </span><span style="background:${c};color:#fff;padding:0 4px;border-radius:3px;font-weight:800">10-min</span>` },
    { id: 'push', label: 'Push', fn: () => '<span style="color:#fff;font-weight:900">DOING </span><span style="color:#22C55E;font-weight:900">QUICK</span>' },
    { id: 'outline', label: 'Outline', fn: () => '<span style="color:#FACC15;font-weight:800">Today we</span>' },
    { id: 'karaoke', label: 'Karaoke', fn: c => `<span style="color:${c};font-weight:900">10-MIN </span><span style="color:#fff;font-weight:900">WORK</span>` },
    { id: 'glow', label: 'Glow', fn: c => `<span style="color:#fff;font-weight:800;text-shadow:0 0 8px ${c}">a quick 10m</span>` },
    { id: 'paper', label: 'Paper', fn: () => '<span style="background:#f8f8fa;color:#111;padding:1px 5px;border-radius:2px;font-weight:800">Hey everyone.</span>' },
    { id: 'background', label: 'Dark Box', fn: () => '<span style="background:#1c1c24;color:#fff;padding:1px 5px;border-radius:3px;border:1px solid #3f3f46;font-weight:700">Today we</span>' },
    { id: 'none', label: 'Off', fn: () => '<span style="color:#9ca3af;font-weight:700">No captions</span>' }
  ];

  const syncCaptionStyleWidget = (cardsId, hiddenId, colorId, onPick) => {
    const container = byId(cardsId);
    const hidden = byId(hiddenId);
    if (!container || !hidden) return () => {};
    const paint = () => {
      const active = normalizeCapStyle(hidden.value);
      const accent = byId(colorId)?.value || '#FFE820';
      container.replaceChildren();
      CAPTION_CARDS.forEach(item => {
        const isSelected = active === item.id;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.dataset.capStyle = item.id;
        btn.className = `text-left rounded-sm border-2 p-1.5 transition ${isSelected ? 'border-forge bg-forgeSoft/60 shadow-xs' : 'border-ink/40 bg-white hover:border-ink'}`;
        btn.innerHTML = `
          <div class="h-8 bg-[#121218] rounded-[2px] flex items-center justify-center px-1 text-[10px] leading-tight overflow-hidden whitespace-nowrap">${item.fn(accent)}</div>
          <div class="mt-1 flex items-center justify-between text-[10px] font-black text-ink">
            <span>${item.label}</span>
            ${isSelected ? '<span class="text-forge">●</span>' : ''}
          </div>
        `;
        btn.addEventListener('click', () => {
          hidden.value = item.id;
          paint();
          onPick?.();
        });
        container.append(btn);
      });
    };
    paint();
    return paint;
  };

  const syncColorSwatchesWidget = (swatchesId, hiddenId, onPick) => {
    const container = byId(swatchesId);
    const hidden = byId(hiddenId);
    if (!container || !hidden) return () => {};
    const paint = () => {
      const current = String(hidden.value || '#FFE820').toUpperCase();
      container.replaceChildren();
      CAPTION_COLORS.forEach(sw => {
        const active = current === sw.hex.toUpperCase();
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.title = sw.name;
        btn.setAttribute('aria-label', sw.name);
        btn.className = `h-4 w-4 rounded-full border-2 ${active ? 'border-ink scale-125 ring-2 ring-forge/60' : 'border-ink/50'}`;
        btn.style.background = sw.hex;
        btn.addEventListener('click', () => {
          hidden.value = sw.hex;
          paint();
          onPick?.();
        });
        container.append(btn);
      });
    };
    paint();
    return paint;
  };

  const updateClipsLiveMockup = () => {
    const capEl = byId('clips-live-caption');
    const titleEl = byId('clips-live-title');
    const handleEl = byId('clips-live-handle');
    const progEl = byId('clips-live-progress');
    const metaEl = byId('clips-live-meta');
    if (!capEl) return;

    const style = normalizeCapStyle(byId('creator-video-captions')?.value);
    const accent = byId('creator-video-caption-color')?.value || '#FFE820';
    const capY = Number(byId('creator-video-caption-y')?.value || 67);
    const capSize = Number(byId('creator-video-caption-size')?.value || 64);
    const titlePos = byId('creator-video-title-pos')?.value || 'top';
    const titleFont = byId('creator-video-title-font')?.value || 'impact';
    const handle = (byId('creator-video-handle')?.value || '').trim();
    const tpl = byId('creator-video-template')?.value || 'viral_pop';
    const spd = byId('creator-video-speed')?.value || '1.0';
    const showProg = Boolean(byId('creator-video-progress-bar')?.checked);

    const cardDef = CAPTION_CARDS.find(c => c.id === style) || CAPTION_CARDS[1];
    capEl.innerHTML = cardDef.fn(accent);
    capEl.style.top = `${capY}%`;
    capEl.style.fontSize = `${Math.max(8, Math.round(capSize * 0.16))}px`;

    if (titleEl) {
      titleEl.classList.toggle('hidden', titlePos === 'none');
      titleEl.style.top = titlePos === 'bottom' ? 'auto' : '10px';
      titleEl.style.bottom = titlePos === 'bottom' ? '14px' : 'auto';
      titleEl.style.fontFamily = titleFont === 'georgia_bold' ? 'Georgia, serif'
        : titleFont === 'consolas_bold' ? 'Consolas, monospace'
        : 'inherit';
    }
    if (handleEl) {
      handleEl.textContent = handle;
      handleEl.classList.toggle('hidden', !handle);
    }
    if (progEl) progEl.classList.toggle('hidden', !showProg);
    if (metaEl) metaEl.textContent = `${tpl} · ${spd}x`;
  };

  const paintMainCaptionCards = syncCaptionStyleWidget('creator-video-caption-cards', 'creator-video-captions', 'creator-video-caption-color', updateClipsLiveMockup);
  const paintMainColorSwatches = syncColorSwatchesWidget('creator-video-color-swatches', 'creator-video-caption-color', () => {
    paintMainCaptionCards();
    updateClipsLiveMockup();
  });
  updateClipsLiveMockup();

  byId('clips-studio-tabs')?.addEventListener('click', event => {
    const btn = event.target.closest('.clips-tab-btn');
    if (!btn) return;
    const targetTab = btn.dataset.clipsTab || 'captions';
    document.querySelectorAll('.clips-tab-btn').forEach((b, idx) => {
      const active = b === btn;
      const borderCls = idx > 0 ? 'border-l border-ink/20 ' : '';
      b.className = `clips-tab-btn px-3 py-1.5 ${borderCls}${active ? 'bg-ink text-white' : 'bg-white text-ink hover:bg-soft'}`;
    });
    document.querySelectorAll('[data-clips-panel]').forEach(panel => {
      panel.classList.toggle('hidden', panel.dataset.clipsPanel !== targetTab);
    });
  });

  byId('creator-video-file')?.addEventListener('change', event => {
    const file = event.currentTarget?.files?.[0];
    const lbl = byId('creator-video-file-label');
    const clr = byId('creator-video-file-clear');
    if (lbl) lbl.textContent = file ? `${file.name} (${(file.size / (1024 * 1024)).toFixed(1)} MB)` : 'Click to browse MP4, MOV, MKV, WebM…';
    if (clr) clr.classList.toggle('hidden', !file);
  });
  byId('creator-video-file-clear')?.addEventListener('click', () => {
    const input = byId('creator-video-file');
    if (input) input.value = '';
    const lbl = byId('creator-video-file-label');
    if (lbl) lbl.textContent = 'Click to browse MP4, MOV, MKV, WebM…';
    byId('creator-video-file-clear')?.classList.add('hidden');
  });

  ['creator-video-caption-y', 'creator-video-caption-size', 'creator-video-title-size', 'creator-video-title-pos', 'creator-video-title-font', 'creator-video-handle', 'creator-video-template', 'creator-video-speed', 'creator-video-progress-bar'].forEach(id => {
    byId(id)?.addEventListener('input', updateClipsLiveMockup);
    byId(id)?.addEventListener('change', updateClipsLiveMockup);
  });

  byId('creator-video-template')?.addEventListener('change', event => {
    const preset = templatePresets[event.currentTarget.value];
    if (!preset) return;
    if (byId('creator-video-layout')) byId('creator-video-layout').value = preset.layout;
    if (byId('creator-video-captions')) byId('creator-video-captions').value = preset.caption;
    if (byId('creator-video-speed')) byId('creator-video-speed').value = preset.speed;
    if (byId('creator-video-boost')) byId('creator-video-boost').checked = preset.boost;
    paintMainCaptionCards();
    updateClipsLiveMockup();
  });

  const formatSubtitleLines = subtitles => (subtitles || []).map(cue => {
    const s = Number(cue.start || 0).toFixed(2);
    const e = Number(cue.end || 0).toFixed(2);
    return `[${s} - ${e}] ${String(cue.text || '').trim()}`;
  }).join('\n');

  const parseSubtitleLines = raw => {
    const cues = [];
    String(raw || '').split(/\r?\n/).forEach((line, idx) => {
      const trimmed = line.trim();
      if (!trimmed) return;
      const match = trimmed.match(/^\[(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\]\s*(.+)$/);
      if (match) {
        const start = Number(match[1]);
        const end = Number(match[2]);
        if (end > start) cues.push({ start, end, text: match[3].trim() });
      } else {
        const start = idx * 2.5;
        cues.push({ start, end: start + 2.4, text: trimmed });
      }
    });
    return cues;
  };

  const bindSizeRange = (rangeId, labelId, unit = 'px') => {
    const input = byId(rangeId);
    const label = byId(labelId);
    if (!input || !label) return;
    const sync = () => { label.textContent = `${input.value}${unit}`; };
    input.addEventListener('input', sync);
    sync();
  };
  bindSizeRange('creator-video-title-size', 'creator-video-title-size-label', 'px');
  bindSizeRange('creator-video-caption-size', 'creator-video-caption-size-label', 'px');
  bindSizeRange('creator-video-caption-y', 'creator-video-caption-y-label', '%');
  bindSizeRange('clip-edit-title-size', 'clip-edit-title-size-label', 'px');
  bindSizeRange('clip-edit-caption-size', 'clip-edit-caption-size-label', 'px');
  bindSizeRange('clip-edit-caption-y', 'clip-edit-caption-y-label', '%');

  const CAPTION_Y_PRESETS = { top: '22', center: '52', bottom: '67' };
  byId('creator-video-caption-pos')?.addEventListener('change', event => {
    const val = CAPTION_Y_PRESETS[event.currentTarget.value] || '67';
    if (byId('creator-video-caption-y')) byId('creator-video-caption-y').value = val;
    if (byId('creator-video-caption-y-label')) byId('creator-video-caption-y-label').textContent = `${val}%`;
  });
  byId('clip-edit-caption-pos')?.addEventListener('change', event => {
    const val = CAPTION_Y_PRESETS[event.currentTarget.value] || '67';
    if (byId('clip-edit-caption-y')) byId('clip-edit-caption-y').value = val;
    if (byId('clip-edit-caption-y-label')) byId('clip-edit-caption-y-label').textContent = `${val}%`;
  });

  const formatDurationBadge = sec => {
    const total = Math.max(0, Math.round(Number(sec) || 0));
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}:${String(s).padStart(2, '0')}`;
  };

  const handleInput = byId('creator-video-handle');
  if (handleInput) {
    const savedHandle = localStorage.getItem('kiln_page_handle');
    if (savedHandle !== null) handleInput.value = savedHandle;
    handleInput.addEventListener('input', () => {
      localStorage.setItem('kiln_page_handle', handleInput.value.trim());
    });
  }

  const updateStudioDurationPill = () => {
    const pill = byId('clip-edit-duration-pill');
    if (!pill) return;
    const tStart = Math.max(0, Number(byId('clip-edit-trim-start')?.value || 0));
    const rawEnd = byId('clip-edit-trim-end')?.value.trim();
    const tEnd = rawEnd ? Number(rawEnd) : editingClipRawDuration;
    const speed = Math.max(0.5, Number(byId('clip-edit-speed')?.value || 1));
    const out = Math.max(0.5, (tEnd - tStart) / speed);
    pill.textContent = `${out.toFixed(1)}s output`;
  };

  const updateLiveMockup = () => {
    const layer = byId('clip-edit-mockup-layer');
    const toggle = byId('clip-edit-live-preview-toggle');
    if (!layer || !toggle) return;
    if (!toggle.checked) {
      layer.classList.add('hidden');
      return;
    }
    layer.classList.remove('hidden');
    const title = byId('clip-edit-title')?.value.trim() || '';
    const titlePos = byId('clip-edit-title-pos')?.value || 'top';
    const titleFont = byId('clip-edit-title-font')?.value || 'impact';
    const titleSize = Math.max(11, Math.round(Number(byId('clip-edit-title-size')?.value || 44) * 0.34));
    const capPos = byId('clip-edit-caption-pos')?.value || 'bottom';
    const capStyle = normalizeCapStyle(byId('clip-edit-caption-style')?.value || 'highlight');
    const capColor = byId('clip-edit-caption-color')?.value || '#FFE820';
    const capSize = Math.max(10, Math.round(Number(byId('clip-edit-caption-size')?.value || 64) * 0.25));
    const handle = byId('clip-edit-handle')?.value.trim() || '';
    const showBar = Boolean(byId('clip-edit-progress-bar')?.checked);

    const fontMap = {
      impact: 'Impact, Arial Black, sans-serif',
      arial_black: '"Arial Black", Arial, sans-serif',
      segoe_bold: '"Segoe UI", Arial, sans-serif',
      georgia_bold: 'Georgia, serif',
      consolas_bold: 'Consolas, monospace',
      nirmala: '"Nirmala UI", sans-serif'
    };
    const topEl = byId('clip-mockup-title-top');
    const botEl = byId('clip-mockup-title-bottom');
    [topEl, botEl].forEach(el => {
      if (!el) return;
      el.textContent = title;
      el.style.fontFamily = fontMap[titleFont] || 'Impact, sans-serif';
      el.style.fontSize = `${titleSize}px`;
    });
    if (topEl) topEl.classList.toggle('hidden', !(title && titlePos === 'top'));
    if (botEl) botEl.classList.toggle('hidden', !(title && titlePos === 'bottom'));

    const handleEl = byId('clip-mockup-handle');
    if (handleEl) {
      handleEl.textContent = handle;
      handleEl.classList.toggle('hidden', !handle);
    }
    const barEl = byId('clip-mockup-progress');
    if (barEl) {
      barEl.style.background = capColor;
      barEl.classList.toggle('hidden', !showBar);
    }

    const capSlot = byId('clip-mockup-caption-slot');
    const capY = Math.max(12, Math.min(88, Number(byId('clip-edit-caption-y')?.value || 76)));
    const sampleHtml = capStyle === 'none'
      ? ''
      : (CAPTION_CARDS.find(c => c.id === capStyle)?.fn(capColor) || '');
    if (capSlot) {
      capSlot.innerHTML = sampleHtml;
      capSlot.style.fontSize = `${capSize}px`;
      capSlot.style.top = `${capY}%`;
      capSlot.classList.toggle('hidden', capStyle === 'none');
    }
  };

  const paintEditCaptionCards = syncCaptionStyleWidget('clip-edit-caption-cards', 'clip-edit-caption-style', 'clip-edit-caption-color', updateLiveMockup);
  const paintEditColorSwatches = syncColorSwatchesWidget('clip-edit-color-swatches', 'clip-edit-caption-color', () => {
    paintEditCaptionCards();
    updateLiveMockup();
  });

  const syncCuesFromRows = () => {
    const rowsEl = byId('clip-edit-cue-rows');
    const textarea = byId('clip-edit-subtitles');
    if (!rowsEl || !textarea) return;
    const cues = [];
    rowsEl.querySelectorAll('.clip-cue-row').forEach(row => {
      const start = Number(row.querySelector('.cue-start')?.value || 0);
      const end = Number(row.querySelector('.cue-end')?.value || 0);
      const text = row.querySelector('.cue-text')?.value.trim() || '';
      if (text && end > start) cues.push({ start, end, text });
    });
    textarea.value = formatSubtitleLines(cues);
  };

  const renderCueRows = (cues = []) => {
    const rowsEl = byId('clip-edit-cue-rows');
    if (!rowsEl) return;
    rowsEl.replaceChildren();
    cues.forEach(cue => {
      const row = document.createElement('div');
      row.className = 'clip-cue-row flex items-center gap-1.5 border border-ink/40 bg-paper p-1.5';
      row.innerHTML = `
        <button type="button" class="cue-seek border border-ink bg-white hover:bg-soft px-1.5 py-0.5 text-[10px] font-black" title="Seek preview to start">▶</button>
        <input type="number" step="0.1" min="0" class="cue-start w-14 border border-ink bg-white px-1 py-0.5 text-[11px] font-mono font-bold" value="${Number(cue.start || 0).toFixed(2)}" />
        <input type="number" step="0.1" min="0.1" class="cue-end w-14 border border-ink bg-white px-1 py-0.5 text-[11px] font-mono font-bold" value="${Number(cue.end || 0).toFixed(2)}" />
        <input type="text" class="cue-text min-w-0 flex-1 border border-ink bg-white px-2 py-0.5 text-xs font-semibold" value="${safe(cue.text || '')}" />
        <button type="button" class="cue-del border border-ink/40 bg-white hover:bg-danger hover:text-white px-1.5 py-0.5 text-[11px] font-black" title="Remove cue">&times;</button>
      `;
      row.querySelector('.cue-seek')?.addEventListener('click', () => {
        const video = byId('clip-edit-preview');
        const t = Number(row.querySelector('.cue-start')?.value || 0);
        if (video) {
          video.currentTime = Math.max(0, t);
          video.play().catch(() => {});
        }
      });
      row.querySelectorAll('input').forEach(inp => inp.addEventListener('input', syncCuesFromRows));
      row.querySelector('.cue-del')?.addEventListener('click', () => {
        row.remove();
        syncCuesFromRows();
      });
      rowsEl.append(row);
    });
  };

  const openStudioTab = tabName => {
    document.querySelectorAll('.studio-tab-btn').forEach(btn => {
      const active = btn.dataset.studioTab === tabName;
      btn.classList.toggle('bg-card', active);
      btn.classList.toggle('bg-soft', !active);
      btn.classList.toggle('text-muted', !active);
    });
    document.querySelectorAll('.studio-tab-panel').forEach(panel => {
      panel.classList.toggle('hidden', panel.dataset.studioPanel !== tabName);
    });
  };
  document.querySelectorAll('.studio-tab-btn').forEach(btn => {
    btn.addEventListener('click', () => openStudioTab(btn.dataset.studioTab));
  });

  byId('clip-edit-add-cue')?.addEventListener('click', () => {
    const existing = parseSubtitleLines(byId('clip-edit-subtitles')?.value || '');
    const lastEnd = existing.length ? Number(existing[existing.length - 1].end || 0) : 0;
    const video = byId('clip-edit-preview');
    const start = video && video.currentTime > 0 ? Number(video.currentTime.toFixed(2)) : Number(lastEnd.toFixed(2));
    existing.push({ start, end: Number((start + 2.0).toFixed(2)), text: 'New caption line' });
    if (byId('clip-edit-subtitles')) byId('clip-edit-subtitles').value = formatSubtitleLines(existing);
    renderCueRows(existing);
  });

  byId('clip-edit-toggle-raw')?.addEventListener('click', event => {
    const rowsEl = byId('clip-edit-cue-rows');
    const rawEl = byId('clip-edit-subtitles');
    if (!rowsEl || !rawEl) return;
    const showRaw = rawEl.classList.contains('hidden');
    if (showRaw) {
      syncCuesFromRows();
      rowsEl.classList.add('hidden');
      rawEl.classList.remove('hidden');
      event.currentTarget.textContent = 'Visual Cue Rows';
    } else {
      renderCueRows(parseSubtitleLines(rawEl.value));
      rawEl.classList.add('hidden');
      rowsEl.classList.remove('hidden');
      event.currentTarget.textContent = 'Raw Text Mode';
    }
  });

  const clipPreviewVideo = byId('clip-edit-preview');
  clipPreviewVideo?.addEventListener('timeupdate', () => {
    const readout = byId('clip-edit-playhead-readout');
    if (!readout) return;
    const cur = Number(clipPreviewVideo.currentTime || 0).toFixed(1);
    const total = Number(clipPreviewVideo.duration || editingClipRawDuration || 0).toFixed(1);
    readout.textContent = `Playhead: ${cur}s / ${total}s`;
  });
  byId('clip-edit-mark-start')?.addEventListener('click', () => {
    if (!clipPreviewVideo) return;
    if (byId('clip-edit-trim-start')) byId('clip-edit-trim-start').value = Number(clipPreviewVideo.currentTime || 0).toFixed(1);
    updateStudioDurationPill();
  });
  byId('clip-edit-mark-end')?.addEventListener('click', () => {
    if (!clipPreviewVideo) return;
    if (byId('clip-edit-trim-end')) byId('clip-edit-trim-end').value = Math.max(0.5, Number(clipPreviewVideo.currentTime || 0)).toFixed(1);
    updateStudioDurationPill();
  });
  byId('clip-edit-reset-trim')?.addEventListener('click', () => {
    if (byId('clip-edit-trim-start')) byId('clip-edit-trim-start').value = '0';
    if (byId('clip-edit-trim-end')) byId('clip-edit-trim-end').value = '';
    updateStudioDurationPill();
  });

  ['clip-edit-trim-start', 'clip-edit-trim-end', 'clip-edit-speed'].forEach(id => {
    byId(id)?.addEventListener('input', updateStudioDurationPill);
    byId(id)?.addEventListener('change', updateStudioDurationPill);
  });
  [
    'clip-edit-live-preview-toggle', 'clip-edit-title', 'clip-edit-title-pos',
    'clip-edit-title-font', 'clip-edit-title-size', 'clip-edit-handle',
    'clip-edit-caption-pos', 'clip-edit-caption-y', 'clip-edit-caption-size', 'clip-edit-progress-bar'
  ].forEach(id => {
    byId(id)?.addEventListener('input', updateLiveMockup);
    byId(id)?.addEventListener('change', updateLiveMockup);
  });

  const openClipEditor = clip => {
    editingClipId = Number(clip.id);
    const meta = clip.meta || {};
    editingClipRawDuration = Number(meta.raw_duration || clip.duration || 30);
    const modal = byId('clip-editor-modal');
    const preview = byId('clip-edit-preview');
    const errEl = byId('clip-edit-error');
    const statusEl = byId('clip-edit-status');
    if (errEl) { errEl.classList.add('hidden'); errEl.textContent = ''; }
    if (statusEl) statusEl.textContent = 'Changes re-render non-destructively from the raw segment.';
    if (preview) preview.src = `${API_URL}${clip.url}?t=${Date.now()}`;
    if (byId('clip-edit-title')) byId('clip-edit-title').value = clip.title || '';
    if (byId('clip-edit-handle')) byId('clip-edit-handle').value = meta.page_handle || localStorage.getItem('kiln_page_handle') || '';
    if (byId('clip-edit-title-pos')) byId('clip-edit-title-pos').value = meta.title_overlay === false ? 'none' : (meta.title_position || 'top');
    if (byId('clip-edit-caption-pos')) byId('clip-edit-caption-pos').value = meta.caption_position || 'bottom';
    const capYPct = Math.max(12, Math.min(88, Number(meta.caption_y_pct || CAPTION_Y_PRESETS[meta.caption_position || 'bottom'] || 76)));
    if (byId('clip-edit-caption-y')) byId('clip-edit-caption-y').value = String(capYPct);
    if (byId('clip-edit-caption-y-label')) byId('clip-edit-caption-y-label').textContent = `${capYPct}%`;
    if (byId('clip-edit-title-font')) byId('clip-edit-title-font').value = meta.title_font || 'impact';
    const fontSize = Math.max(28, Math.min(64, Number(meta.title_size) || 44));
    if (byId('clip-edit-title-size')) byId('clip-edit-title-size').value = String(fontSize);
    if (byId('clip-edit-title-size-label')) byId('clip-edit-title-size-label').textContent = `${fontSize}px`;
    const capSize = Math.max(46, Math.min(88, Number(meta.caption_size) || 64));
    if (byId('clip-edit-caption-size')) byId('clip-edit-caption-size').value = String(capSize);
    if (byId('clip-edit-caption-size-label')) byId('clip-edit-caption-size-label').textContent = `${capSize}px`;
    if (byId('clip-edit-social-caption')) byId('clip-edit-social-caption').value = clip.caption || '';
    if (byId('clip-edit-template')) byId('clip-edit-template').value = meta.template || 'viral_pop';
    if (byId('clip-edit-layout')) byId('clip-edit-layout').value = meta.layout || 'blur';
    if (byId('clip-edit-filter')) byId('clip-edit-filter').value = meta.filter_preset || 'none';
    if (byId('clip-edit-caption-style')) byId('clip-edit-caption-style').value = normalizeCapStyle(meta.caption_style || 'highlight');
    if (byId('clip-edit-caption-color')) byId('clip-edit-caption-color').value = meta.caption_color || '#FFE820';
    if (byId('clip-edit-speed')) byId('clip-edit-speed').value = String(meta.speed || 1);
    if (byId('clip-edit-trim-start')) byId('clip-edit-trim-start').value = String(meta.trim_start ?? 0);
    if (byId('clip-edit-trim-end')) byId('clip-edit-trim-end').value = meta.trim_end != null ? String(meta.trim_end) : '';
    if (byId('clip-edit-color-boost')) byId('clip-edit-color-boost').checked = meta.color_boost ?? true;
    if (byId('clip-edit-progress-bar')) byId('clip-edit-progress-bar').checked = meta.progress_bar ?? false;
    if (byId('clip-edit-norm-audio')) byId('clip-edit-norm-audio').checked = meta.normalize_audio ?? true;
    if (byId('clip-edit-fade-transitions')) byId('clip-edit-fade-transitions').checked = meta.fade_transitions ?? true;
    if (byId('clip-edit-center')) byId('clip-edit-center').checked = meta.center_foreground ?? true;
    if (byId('clip-edit-live-preview-toggle')) byId('clip-edit-live-preview-toggle').checked = false;
    const cues = meta.subtitles || [];
    if (byId('clip-edit-subtitles')) byId('clip-edit-subtitles').value = formatSubtitleLines(cues);
    renderCueRows(cues);
    paintEditColorSwatches();
    paintEditCaptionCards();
    openStudioTab('captions');
    updateStudioDurationPill();
    updateLiveMockup();
    modal?.classList.remove('hidden');
  };

  const closeClipEditor = () => {
    byId('clip-editor-modal')?.classList.add('hidden');
    editingClipId = 0;
  };
  byId('clip-edit-close')?.addEventListener('click', closeClipEditor);
  byId('clip-edit-cancel')?.addEventListener('click', closeClipEditor);

  byId('clip-edit-transcribe-btn')?.addEventListener('click', async event => {
    if (!editingClipId) return;
    const btn = event.currentTarget;
    const statusEl = byId('clip-edit-status');
    btn.disabled = true;
    btn.textContent = 'Transcribing…';
    if (statusEl) statusEl.textContent = 'Extracting timed Hinglish/English speech cues…';
    try {
      const res = await apiPost(`/api/creator/shorts/${editingClipId}/transcribe`, {});
      const cues = res.data?.subtitles || [];
      if (byId('clip-edit-subtitles')) byId('clip-edit-subtitles').value = formatSubtitleLines(cues);
      renderCueRows(cues);
      const cached = clipsById.get(Number(editingClipId));
      if (cached) {
        cached.meta = { ...(cached.meta || {}), subtitles: cues };
      }
      if (statusEl) statusEl.textContent = `Extracted ${cues.length} caption cues. Edit or click Render Edited Clip.`;
    } catch (err) {
      if (statusEl) statusEl.textContent = `Auto-transcribe failed: ${err.message}`;
    } finally {
      btn.disabled = false;
      btn.textContent = 'Auto-Transcribe Cues';
    }
  });

  byId('clip-edit-gen-hooks-btn')?.addEventListener('click', async event => {
    const btn = event.currentTarget;
    const box = byId('clip-edit-hooks-suggestions');
    const topic = byId('clip-edit-title')?.value.trim() || byId('clip-edit-social-caption')?.value.trim().slice(0, 120) || 'Short form reel';
    btn.disabled = true;
    btn.textContent = 'Generating…';
    try {
      const res = await apiPost('/api/creator/hooks/generate', {
        topic,
        niche: byId('creator-niche')?.value.trim() || 'AI and technology',
        transcript_excerpt: byId('clip-edit-social-caption')?.value.trim().slice(0, 600) || '',
      });
      if (box) {
        box.classList.remove('hidden');
        box.replaceChildren();
        (res.data?.hooks || []).slice(0, 7).forEach(h => {
          const itemBtn = document.createElement('button');
          itemBtn.type = 'button';
          itemBtn.className = 'w-full text-left border border-ink/30 bg-white hover:bg-amberSoft px-2 py-1.5 flex items-center justify-between gap-2';
          itemBtn.innerHTML = `<span class="truncate"><b>${safe(h.on_screen_text || h.spoken_hook)}</b> · ${safe(h.spoken_hook)}</span><span class="shrink-0 text-[10px] font-black text-forge">Use</span>`;
          itemBtn.addEventListener('click', () => {
            if (byId('clip-edit-title')) byId('clip-edit-title').value = h.on_screen_text || h.spoken_hook;
            updateLiveMockup();
          });
          box.append(itemBtn);
        });
      }
    } catch (err) {
      if (box) { box.classList.remove('hidden'); box.textContent = err.message; }
    } finally {
      btn.disabled = false;
      btn.textContent = '10 Viral Hooks';
    }
  });

  byId('clip-edit-humanize-btn')?.addEventListener('click', async event => {
    const btn = event.currentTarget;
    const capEl = byId('clip-edit-social-caption');
    const text = capEl?.value.trim() || '';
    if (!text) return;
    btn.disabled = true;
    btn.textContent = 'Humanizing…';
    try {
      const res = await apiPost('/api/creator/humanize', { text });
      if (capEl && res.data?.text) capEl.value = res.data.text;
    } catch (err) {
      alert(`Humanizer failed: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = 'Humanize Caption';
    }
  });

  byId('clip-edit-vo-btn')?.addEventListener('click', async event => {
    if (!editingClipId) return;
    const btn = event.currentTarget;
    const text = byId('clip-edit-vo-text')?.value.trim() || '';
    if (!text) { byId('clip-edit-vo-text')?.focus(); return; }
    const voiceId = byId('clip-edit-vo-voice')?.value || 'bernard';
    const replaceOriginal = Boolean(byId('clip-edit-vo-replace')?.checked);
    const statusEl = byId('clip-edit-status');
    btn.disabled = true;
    btn.textContent = 'Dubbing…';
    if (statusEl) statusEl.textContent = 'Generating VoiceFinder speech and muxing onto clip…';
    try {
      const res = await apiPost(`/api/creator/shorts/${editingClipId}/voiceover`, {
        text, voice_id: voiceId, replace_original: replaceOriginal,
      });
      const updated = res.data?.clip;
      if (updated) {
        clipsById.set(Number(updated.id), updated);
        const preview = byId('clip-edit-preview');
        if (preview) {
          preview.src = `${API_URL}${updated.url}?t=${Date.now()}`;
          preview.load();
        }
        await loadSavedClips();
      }
      if (statusEl) statusEl.textContent = res.message || 'Voiceover dubbed onto clip.';
    } catch (err) {
      if (statusEl) statusEl.textContent = `Voiceover dub failed: ${err.message}`;
    } finally {
      btn.disabled = false;
      btn.textContent = 'Dub Voiceover onto Clip';
    }
  });

  byId('clip-edit-template')?.addEventListener('change', event => {
    const preset = templatePresets[event.currentTarget.value];
    if (!preset) return;
    if (byId('clip-edit-layout')) byId('clip-edit-layout').value = preset.layout;
    if (byId('clip-edit-caption-style')) byId('clip-edit-caption-style').value = preset.caption;
    if (byId('clip-edit-speed')) byId('clip-edit-speed').value = preset.speed === '1.0' ? '1' : preset.speed;
    if (byId('clip-edit-color-boost')) byId('clip-edit-color-boost').checked = preset.boost;
    paintEditCaptionCards();
    updateLiveMockup();
    updateStudioDurationPill();
  });

  byId('clip-edit-save-btn')?.addEventListener('click', async event => {
    if (!editingClipId) return;
    const btn = event.currentTarget;
    const errEl = byId('clip-edit-error');
    const statusEl = byId('clip-edit-status');
    const showErr = msg => {
      if (errEl) { errEl.textContent = msg; errEl.classList.remove('hidden'); }
    };
    const rawEl = byId('clip-edit-subtitles');
    if (rawEl && rawEl.classList.contains('hidden')) syncCuesFromRows();
    const trimStart = Number(byId('clip-edit-trim-start')?.value || 0);
    const rawTrimEnd = byId('clip-edit-trim-end')?.value.trim();
    const trimEnd = rawTrimEnd ? Number(rawTrimEnd) : null;
    if (trimStart < 0 || (trimEnd !== null && trimEnd <= trimStart)) {
      showErr('Trim End must be greater than Trim Start.');
      return;
    }
    if (errEl) errEl.classList.add('hidden');
    btn.disabled = true;
    const orig = btn.textContent;
    btn.textContent = 'Rendering…';
    if (statusEl) statusEl.textContent = 'Re-rendering clip with updated framing, filters, and burned-in captions…';
    try {
      const titlePosition = byId('clip-edit-title-pos')?.value || 'top';
      const payload = {
        title: byId('clip-edit-title')?.value.trim() || '',
        trim_start: trimStart,
        trim_end: trimEnd,
        template: byId('clip-edit-template')?.value || 'viral_pop',
        layout: byId('clip-edit-layout')?.value || 'blur',
        caption_style: byId('clip-edit-caption-style')?.value || 'highlight',
        caption_position: byId('clip-edit-caption-pos')?.value || 'bottom',
        caption_y_pct: Number(byId('clip-edit-caption-y')?.value || 76),
        caption_color: byId('clip-edit-caption-color')?.value || '#FFE820',
        caption_size: Number(byId('clip-edit-caption-size')?.value || 64),
        title_position: titlePosition,
        title_font: byId('clip-edit-title-font')?.value || 'impact',
        title_size: Number(byId('clip-edit-title-size')?.value || 44),
        page_handle: byId('clip-edit-handle')?.value.trim() || '',
        speed: Number(byId('clip-edit-speed')?.value || 1),
        color_boost: byId('clip-edit-color-boost')?.checked ?? true,
        filter_preset: byId('clip-edit-filter')?.value || 'none',
        progress_bar: byId('clip-edit-progress-bar')?.checked ?? false,
        normalize_audio: byId('clip-edit-norm-audio')?.checked ?? true,
        fade_transitions: byId('clip-edit-fade-transitions')?.checked ?? true,
        title_overlay: titlePosition !== 'none',
        center_foreground: byId('clip-edit-center')?.checked ?? true,
        subtitles: parseSubtitleLines(byId('clip-edit-subtitles')?.value || ''),
        social_caption: byId('clip-edit-social-caption')?.value.trim() || ''
      };
      const res = await apiPost(`/api/creator/shorts/${editingClipId}/edit`, payload);
      const updated = res.data.clip;
      clipsById.set(Number(updated.id), updated);
      if (byId('clip-edit-live-preview-toggle')) byId('clip-edit-live-preview-toggle').checked = false;
      updateLiveMockup();
      const preview = byId('clip-edit-preview');
      if (preview) {
        preview.src = `${API_URL}${updated.url}?t=${Date.now()}`;
        preview.load();
      }
      if (statusEl) statusEl.textContent = `Re-rendered (${updated.duration}s · ${updated.encoder || 'FFmpeg'}).`;
      await loadSavedClips();
    } catch (error) {
      showErr(error.message);
      if (statusEl) statusEl.textContent = `Edit failed: ${error.message}`;
    } finally {
      btn.disabled = false;
      btn.textContent = orig;
    }
  });

  let activeAnalysisJobId = '';

  const pollClipJob = async (jobId, progressLabel, terminalStatuses = ['completed', 'failed']) => {
    let job;
    let transientFailures = 0;
    const startedAt = Date.now();
    while (Date.now() - startedAt < 45 * 60 * 1000) {
      await new Promise(resolve => setTimeout(resolve, 2000));
      try {
        const update = await apiGet(`/api/creator/shorts/jobs/${encodeURIComponent(jobId)}`);
        job = update.data;
        transientFailures = 0;
        const progressValue = Math.max(0, Math.min(100, Number(job.progress) || 0));
        const fill = byId('creator-video-progress-fill');
        if (fill) fill.style.width = `${progressValue}%`;
        const eta = Number(job.eta_seconds) > 0 ? ` · about ${Math.ceil(job.eta_seconds / 60)} min left` : '';
        const elapsed = Number(job.elapsed_seconds) > 0 ? ` · ${Math.floor(job.elapsed_seconds / 60)}m ${Math.round(job.elapsed_seconds % 60)}s elapsed` : '';
        if (progressLabel) progressLabel.textContent = `${job.phase || 'queued'} · ${progressValue}%${eta}${elapsed} · ${job.message || 'Working locally…'}`;
        if (terminalStatuses.includes(job.status)) break;
      } catch (error) {
        transientFailures += 1;
        if (transientFailures >= 5) throw new Error(`Lost connection while checking the clip job: ${error.message}`);
      }
    }
    if (!job || !terminalStatuses.includes(job.status)) {
      throw new Error('Clip job is still running after 45 minutes. Check the Clips page again after backend recovery.');
    }
    if (job.status === 'failed') throw new Error(job.error || job.message || 'Local clip processing failed.');
    return job;
  };

  const renderClipCard = (clip, calendarItems = []) => {
    clipsById.set(Number(clip.id), clip);
    const items = Array.isArray(calendarItems) ? calendarItems : [];
    const card = document.createElement('div');
    card.className = 'kiln-clip-card border-2 border-ink bg-white p-2.5 shadow-xs space-y-2 flex flex-col justify-between';
    const captionContext = [clip.hook, clip.caption].filter(Boolean).join(' ').slice(0, 3000);
    const tplName = clip.meta?.template ? ` · ${clip.meta.template}` : '';
    const dur = Number(clip.duration || 0).toFixed(1);
    card.innerHTML = `<div class="space-y-1.5">
        <div class="flex items-start justify-between gap-2">
          <b class="text-xs font-black leading-snug line-clamp-2 min-w-0 flex-1" title="${safe(clip.title || 'Rendered Clip')}">${safe(clip.title || 'Rendered Clip')}</b>
          <span class="shrink-0 border border-ink bg-soft px-1.5 py-0.5 text-[10px] font-black">${dur}s</span>
        </div>
        <div class="text-[10px] font-bold text-muted truncate">${safe(clip.platform || 'reel')}${safe(tplName)}${clip.hook ? ` · ${safe(clip.hook)}` : ''}</div>
        <div class="w-full h-[200px] border-2 border-ink bg-black flex items-center justify-center overflow-hidden">
          <video class="h-full w-auto max-w-full object-contain" controls preload="metadata" src="${API_URL}${safe(clip.url)}?t=${Date.now()}"></video>
        </div>
        <p class="text-[11px] text-muted line-clamp-2 leading-snug">${safe(clip.caption || clip.hook || '')}</p>
      </div>
      <div class="space-y-1.5 pt-1.5 border-t border-ink/15">
        <div class="flex flex-wrap items-center gap-1">
          <button class="creator-edit-clip border-2 border-ink bg-white hover:bg-soft px-2 py-1 text-[11px] font-black" data-clip="${clip.id}">Edit</button>
          ${clip.meta?.source === 'faceless' ? `<button class="creator-rerender-faceless border border-ink bg-violetSoft hover:bg-violet hover:text-white px-2 py-1 text-[11px] font-black" data-clip="${clip.id}" title="Re-render captions/background with cached voiceover ($0 extra TTS)">Re-render</button>` : ''}
          <button class="creator-save-clip border-2 border-ink bg-paper hover:bg-soft px-2 py-1 text-[11px] font-black" data-clip="${clip.id}">Save 7d</button>
          <button class="creator-schedule-clip border border-ink bg-amberSoft hover:bg-amber px-2 py-1 text-[11px] font-black" data-clip="${clip.id}" title="Save to Vault and Schedule Autopost">Sched</button>
          <a class="border border-ink/40 bg-paper hover:bg-soft px-2 py-1 text-[11px] font-black ml-auto" href="${API_URL}${safe(clip.url)}" download>DL</a>
        </div>
        <div class="flex items-center gap-1">
          <select class="creator-attach-target min-w-0 flex-1 border border-ink bg-white px-1.5 py-1 text-[11px]" aria-label="Calendar item"><option value="">Calendar…</option></select>
          <button class="creator-attach-clip border border-ink bg-white hover:bg-soft px-2 py-1 text-[11px] font-black" data-clip="${clip.id}">Link</button>
          <button class="creator-post-short border-2 border-ink bg-forge text-white px-2 py-1 text-[11px] font-black" data-clip="${clip.id}" data-title="${safe(clip.title)}" data-source="${safe(captionContext)}">Post</button>
        </div>
      </div>`;
    const select = card.querySelector('.creator-attach-target');
    items.forEach(item => {
      const option = document.createElement('option');
      option.value = item.id;
      option.textContent = `${item.slot_date}: ${item.topic}`;
      select.append(option);
    });
    return card;
  };

  const syncSelectedCandidateCount = () => {
    const countEl = byId('creator-clip-selected-count');
    if (!countEl) return;
    const checked = document.querySelectorAll('#creator-clip-candidates-list .creator-cand-check:checked').length;
    countEl.textContent = `${checked} clip${checked === 1 ? '' : 's'} selected`;
  };

  const renderCandidateTopics = (candidates = []) => {
    const panel = byId('creator-clip-candidates-panel');
    const list = byId('creator-clip-candidates-list');
    if (!panel || !list) return;
    list.replaceChildren();
    candidates.forEach((cand, idx) => {
      const card = document.createElement('div');
      card.className = 'border-2 border-ink bg-white p-2.5 space-y-1.5';
      const checked = idx < 3 ? 'checked' : '';
      const range = `${formatDurationBadge(cand.start)} – ${formatDurationBadge(cand.end)}`;
      const dur = Math.max(1, Math.round(Number(cand.duration || (cand.end - cand.start)) || 0));
      const cueCount = Array.isArray(cand.subtitles) ? cand.subtitles.length : 0;
      card.innerHTML = `
        <div class="flex flex-wrap items-center justify-between gap-2">
          <label class="flex items-center gap-2 cursor-pointer text-xs font-black text-ink">
            <input type="checkbox" class="creator-cand-check h-4 w-4 accent-forge" data-cand-index="${cand.index}" ${checked} />
            <span>Clip #${idx + 1} · ${safe(range)} (${dur}s)</span>
          </label>
          <span class="text-[10px] font-black uppercase text-muted border border-ink/30 px-1.5 py-0.5 bg-paper">Score ${safe(String(cand.score || 80))} · ${cueCount} caption cues</span>
        </div>
        <div>
          <input type="text" class="creator-cand-title w-full border border-ink bg-paper px-2 py-1 text-xs font-bold" data-cand-index="${cand.index}" value="${safe(cand.title || `Clip ${idx + 1}`)}" placeholder="Edit on-video title…" />
        </div>
        ${cand.score_reason ? `<div class="text-[10px] font-bold text-muted">Why this score: ${safe(cand.score_reason)}</div>` : ''}
        ${cand.hook ? `<div class="text-[11px] font-bold text-forge">Hook: ${safe(cand.hook)}</div>` : ''}
        ${cand.excerpt ? `<p class="text-[11px] text-muted line-clamp-2">${safe(cand.excerpt)}</p>` : ''}
      `;
      card.querySelector('.creator-cand-check')?.addEventListener('change', syncSelectedCandidateCount);
      list.append(card);
    });
    panel.classList.remove('hidden');
    syncSelectedCandidateCount();
  };

  byId('creator-clips-select-all')?.addEventListener('click', () => {
    document.querySelectorAll('#creator-clip-candidates-list .creator-cand-check').forEach(cb => { cb.checked = true; });
    syncSelectedCandidateCount();
  });
  byId('creator-clips-select-none')?.addEventListener('click', () => {
    document.querySelectorAll('#creator-clip-candidates-list .creator-cand-check').forEach(cb => { cb.checked = false; });
    syncSelectedCandidateCount();
  });

  const videoFileInput = byId('creator-video-file');
  const videoUrlInput = byId('creator-video-url');
  videoFileInput?.addEventListener('change', () => {
    if (videoFileInput.files?.length && videoUrlInput) videoUrlInput.value = '';
  });
  videoUrlInput?.addEventListener('input', () => {
    if (videoUrlInput.value.trim() && videoFileInput) videoFileInput.value = '';
  });
  byId('creator-video-url-clear')?.addEventListener('click', () => {
    if (videoUrlInput) videoUrlInput.value = '';
  });

  const getClipSourceInput = () => {
    const file = videoFileInput?.files?.[0] || null;
    const url = videoUrlInput?.value.trim() || '';
    if (!file && !url) {
      alert('Choose a video file or paste a video link first.');
      return null;
    }
    if (file && file.size > 1024 * 1024 * 1024) {
      alert('Choose a video smaller than 1 GB.');
      return null;
    }
    if (!file && url && !/^https?:\/\//i.test(url)) {
      alert('Paste a valid http:// or https:// video link.');
      return null;
    }
    return { file, url };
  };

  byId('creator-video-make')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    const source = getClipSourceInput();
    if (!source) return;
    const results = byId('creator-video-results');
    const candPanel = byId('creator-clip-candidates-panel');
    button.disabled = true;
    const progress = byId('creator-video-progress');
    const progressLabel = byId('creator-video-progress-label');
    progress?.classList.remove('hidden');
    if (progressLabel) {
      progressLabel.textContent = source.file
        ? 'Uploading video to transcribe & discover up to 10 clip topics…'
        : 'Downloading video from link to transcribe & discover up to 10 clip topics…';
    }
    results.replaceChildren();
    candPanel?.classList.add('hidden');
    try {
      const form = new FormData();
      if (source.file) form.append('file', source.file);
      else form.append('video_url', source.url);
      const platform = byId('creator-video-platform').value;
      const queued = await apiFetch(
        `/api/creator/shorts/analyze?platform=${encodeURIComponent(platform)}&count=10`,
        { method: 'POST', body: form }
      );
      const jobId = queued.data.job_id;
      if (!jobId) throw new Error('The server did not return an analysis job ID. Restart the Kiln backend and retry.');
      const job = await pollClipJob(jobId, progressLabel, ['analyzed', 'completed', 'failed']);
      activeAnalysisJobId = jobId;
      const candidates = job.clips || [];
      if (!candidates.length) throw new Error('No clip topics could be extracted from this video.');
      renderCandidateTopics(candidates);
      if (progressLabel) progressLabel.textContent = `Found ${candidates.length} clip topics across the video. Choose clips below & click "2. Cut & Render Selected Reels".`;
    } catch (error) {
      const hint = error.message === 'Failed to fetch'
        ? 'Could not reach Kiln. Confirm the backend is running at the configured API URL, then retry.'
        : error.message;
      results.textContent = `Topic analysis failed: ${hint}`;
      if (progressLabel) progressLabel.textContent = hint;
    } finally {
      button.disabled = false;
    }
  });

  byId('creator-video-auto-best3')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    const source = getClipSourceInput();
    if (!source) return;
    const results = byId('creator-video-results');
    const progress = byId('creator-video-progress');
    const progressLabel = byId('creator-video-progress-label');
    button.disabled = true;
    progress?.classList.remove('hidden');
    if (progressLabel) {
      progressLabel.textContent = source.file
        ? 'Auto-making the best 3 clips with your default preset…'
        : 'Downloading video from link & auto-making the best 3 clips…';
    }
    results.replaceChildren();
    try {
      const form = new FormData();
      if (source.file) form.append('file', source.file);
      else form.append('video_url', source.url);
      const platform = byId('creator-video-platform')?.value || 'instagram_reel';
      const queued = await apiFetch(`/api/creator/shorts/auto-best-3?platform=${encodeURIComponent(platform)}`, { method: 'POST', body: form });
      const job = await pollClipJob(queued.data.job_id, progressLabel, ['completed', 'failed']);
      results.replaceChildren(...(job.clips || []).map(clip => renderClipCard(clip, [])));
      await loadSavedClips();
    } catch (err) {
      results.textContent = `Auto-best-3 failed: ${err.message}`;
    } finally {
      button.disabled = false;
    }
  });

  byId('creator-video-import-short')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    const source = getClipSourceInput();
    if (!source) return;
    const results = byId('creator-video-results');
    const progress = byId('creator-video-progress');
    const progressLabel = byId('creator-video-progress-label');
    const fill = byId('creator-video-progress-fill');
    const autoTranscribe = Boolean(byId('creator-video-import-transcribe')?.checked);
    button.disabled = true;
    progress?.classList.remove('hidden');
    if (fill) fill.style.width = '45%';
    if (progressLabel) {
      progressLabel.textContent = autoTranscribe
        ? 'Importing short clip & generating Hinglish/English cues for editing…'
        : 'Importing short clip directly…';
    }
    try {
      const form = new FormData();
      if (source.file) form.append('file', source.file);
      else form.append('video_url', source.url);
      form.append('platform', byId('creator-video-platform')?.value || 'instagram_reel');
      form.append('auto_transcribe', autoTranscribe ? 'true' : 'false');
      const res = await apiFetch('/api/creator/shorts/import-short', { method: 'POST', body: form });
      const clip = res.data?.clip;
      if (fill) fill.style.width = '100%';
      if (progressLabel) progressLabel.textContent = 'Short ready! Click Edit to style/caption, or Post / Sched directly.';
      if (clip) {
        results.replaceChildren(renderClipCard(clip, []));
        await loadSavedClips();
      }
    } catch (err) {
      results.textContent = `Ready-short upload failed: ${err.message}`;
      if (progressLabel) progressLabel.textContent = err.message;
    } finally {
      button.disabled = false;
    }
  });

  byId('creator-video-raw-reel')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    const source = getClipSourceInput();
    if (!source) return;
    const results = byId('creator-video-results');
    const progress = byId('creator-video-progress');
    const progressLabel = byId('creator-video-progress-label');
    const defaultTitle = source.file ? source.file.name.replace(/\.[^.]+$/, '') : 'Raw Recording Reel';
    const title = window.prompt('Reel title overlay:', defaultTitle) || 'Raw Recording Reel';
    button.disabled = true;
    progress?.classList.remove('hidden');
    if (progressLabel) {
      progressLabel.textContent = source.file
        ? 'Removing silences & filler words and cutting jump cuts…'
        : 'Downloading video from link & trimming silences/fillers…';
    }
    results.replaceChildren();
    try {
      const form = new FormData();
      if (source.file) form.append('file', source.file);
      else form.append('video_url', source.url);
      form.append('title', title);
      const queued = await apiFetch('/api/creator/shorts/raw-to-reel', { method: 'POST', body: form });
      const job = await pollClipJob(queued.data.job_id, progressLabel, ['completed', 'failed']);
      results.replaceChildren(...(job.clips || []).map(clip => renderClipCard(clip, [])));
      await loadSavedClips();
    } catch (err) {
      results.textContent = `Raw-to-Reel failed: ${err.message}`;
    } finally {
      button.disabled = false;
    }
  });

  byId('creator-video-save-preset')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    const preset = {
      template: byId('creator-video-template')?.value || 'viral_pop',
      layout: byId('creator-video-layout')?.value || 'blur',
      filter_preset: byId('creator-video-filter')?.value || 'none',
      speed: Number(byId('creator-video-speed')?.value || 1.0),
      caption_style: byId('creator-video-captions')?.value || 'highlight',
      caption_color: byId('creator-video-caption-color')?.value || '#FFE820',
      caption_position: byId('creator-video-caption-pos')?.value || 'bottom',
      caption_y_pct: Number(byId('creator-video-caption-y')?.value || 67),
      caption_size: Number(byId('creator-video-caption-size')?.value || 64),
      page_handle: byId('creator-video-handle')?.value.trim() || '',
      title_position: byId('creator-video-title-pos')?.value || 'top',
      title_font: byId('creator-video-title-font')?.value || 'impact',
      title_size: Number(byId('creator-video-title-size')?.value || 44),
      color_boost: Boolean(byId('creator-video-boost')?.checked),
      progress_bar: Boolean(byId('creator-video-progress-bar')?.checked),
      normalize_audio: Boolean(byId('creator-video-norm-audio')?.checked),
    };
    button.disabled = true;
    try {
      await apiPost('/api/creator/shorts/default-preset', preset);
      button.textContent = '⭐ Saved as default!';
      setTimeout(() => { button.textContent = '⭐ Save preset as default'; }, 2000);
    } catch (err) {
      alert(`Could not save default preset: ${err.message}`);
    } finally {
      button.disabled = false;
    }
  });

  byId('creator-video-render-selected')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    const results = byId('creator-video-results');
    if (!activeAnalysisJobId) {
      alert('Transcribe and find clip topics first.');
      return;
    }
    const checkedBoxes = Array.from(document.querySelectorAll('#creator-clip-candidates-list .creator-cand-check:checked'));
    const selectedIndices = checkedBoxes.map(cb => Number(cb.dataset.candIndex));
    if (!selectedIndices.length) {
      alert('Select at least 1 clip topic to cut and render.');
      return;
    }
    const customTitles = {};
    document.querySelectorAll('#creator-clip-candidates-list .creator-cand-title').forEach(input => {
      const idx = String(input.dataset.candIndex ?? '');
      const val = input.value.trim();
      if (idx && val) customTitles[idx] = val;
    });

    button.disabled = true;
    const origLabel = button.textContent;
    button.textContent = 'Cutting & Rendering…';
    const progress = byId('creator-video-progress');
    const progressLabel = byId('creator-video-progress-label');
    progress?.classList.remove('hidden');
    if (progressLabel) progressLabel.textContent = `Queuing ${selectedIndices.length} selected clip(s) with captions and chosen font…`;
    results.replaceChildren();
    try {
      const platform = byId('creator-video-platform').value;
      const layout = byId('creator-video-layout').value;
      const template = byId('creator-video-template')?.value || 'viral_pop';
      const captionStyle = byId('creator-video-captions')?.value || 'highlight';
      const captionPosition = byId('creator-video-caption-pos')?.value || 'bottom';
      const captionYPct = Number(byId('creator-video-caption-y')?.value || 76);
      const captionColor = byId('creator-video-caption-color')?.value || '#FFE820';
      const captionSize = Number(byId('creator-video-caption-size')?.value || 64);
      const titlePosition = byId('creator-video-title-pos')?.value || 'top';
      const titleFont = byId('creator-video-title-font')?.value || 'impact';
      const titleSize = Number(byId('creator-video-title-size')?.value || 44);
      const pageHandle = byId('creator-video-handle')?.value.trim() || '';
      const speed = Number(byId('creator-video-speed')?.value || 1);
      const colorBoost = byId('creator-video-boost')?.checked ?? true;
      const filterPreset = byId('creator-video-filter')?.value || 'none';
      const progressBar = byId('creator-video-progress-bar')?.checked ?? false;
      const normalizeAudio = byId('creator-video-norm-audio')?.checked ?? true;
      const center = byId('creator-video-center')?.checked ?? true;

      const queued = await apiPost('/api/creator/shorts/render', {
        job_id: activeAnalysisJobId,
        selected_indices: selectedIndices,
        custom_titles: customTitles,
        platform,
        template,
        layout,
        caption_style: captionStyle,
        caption_position: captionPosition,
        caption_y_pct: captionYPct,
        caption_color: captionColor,
        caption_size: captionSize,
        title_position: titlePosition,
        title_font: titleFont,
        title_size: titleSize,
        page_handle: pageHandle,
        speed,
        color_boost: colorBoost,
        filter_preset: filterPreset,
        progress_bar: progressBar,
        normalize_audio: normalizeAudio,
        center_foreground: center,
        title_overlay: titlePosition !== 'none'
      });
      const renderJobId = queued.data.job_id;
      if (!renderJobId) throw new Error('The server did not return a render job ID.');
      const job = await pollClipJob(renderJobId, progressLabel, ['completed', 'failed']);
      const calendar = await apiGet('/api/creator/calendar');
      if (progressLabel) progressLabel.textContent = `Rendered ${(job.clips || []).length} selected Reel(s). Preview, edit captions/font, save to collection, or post.`;
      results.replaceChildren();
      (job.clips || []).forEach(clip => results.append(renderClipCard(clip, calendar.data.items || [])));
      loadSavedClips().catch(() => {});
    } catch (error) {
      const hint = error.message === 'Failed to fetch'
        ? 'Could not reach Kiln. Confirm the backend is running at the configured API URL, then retry.'
        : error.message;
      results.textContent = `Clip rendering failed: ${hint}`;
      if (progressLabel) progressLabel.textContent = hint;
    } finally {
      button.disabled = false;
      button.textContent = origLabel;
    }
  });

  const handleClipActionClick = async event => {
    const editButton = event.target.closest('.creator-edit-clip');
    if (editButton) {
      const clip = clipsById.get(Number(editButton.dataset.clip));
      if (clip) openClipEditor(clip);
      return;
    }
    const rerenderBtn = event.target.closest('.creator-rerender-faceless');
    if (rerenderBtn) {
      const clip = clipsById.get(Number(rerenderBtn.dataset.clip));
      if (clip && window.kilnOpenFacelessReel) {
        const m = clip.meta || {};
        window.kilnOpenFacelessReel({
          title: clip.title || '',
          script_text: m.script_text || clip.caption || '',
          voice_id: m.voice_id || 'bernard',
          speed: m.speed || 1.0,
          caption_style: m.caption_style || 'pop_highlight',
          caption_color: m.caption_color || '#FFD400',
          caption_y_pct: m.caption_y_pct || 67,
          page_handle: m.page_handle || '',
          background_mode: m.background_mode || 'ambient_loop',
          background_preset: m.background_preset || 'neon_flow',
        });
      }
      return;
    }
    const saveButton = event.target.closest('.creator-save-clip');
    if (saveButton) {
      saveButton.disabled = true;
      saveButton.textContent = 'Saving…';
      try {
        await apiPost(`/api/creator/collection/clips/${Number(saveButton.dataset.clip)}`, {});
        saveButton.textContent = 'Saved (7d)';
        window.dispatchEvent(new CustomEvent('kiln-collection-updated'));
      } catch (error) {
        alert(`Could not save clip to collection: ${error.message}`);
        saveButton.disabled = false;
        saveButton.textContent = 'Save 7d';
      }
      return;
    }
    const schedClipBtn = event.target.closest('.creator-schedule-clip');
    if (schedClipBtn) {
      schedClipBtn.disabled = true;
      const orig = schedClipBtn.textContent;
      schedClipBtn.textContent = 'Saving…';
      try {
        const res = await apiPost(`/api/creator/collection/clips/${Number(schedClipBtn.dataset.clip)}`, {});
        const asset = res.data?.asset;
        window.dispatchEvent(new CustomEvent('kiln-collection-updated'));
        if (asset) openScheduleModal(asset);
      } catch (error) {
        alert(`Could not prepare clip for scheduling: ${error.message}`);
      } finally {
        schedClipBtn.disabled = false;
        schedClipBtn.textContent = orig;
      }
      return;
    }
    const instagramButton = event.target.closest('.creator-post-short');
    if (instagramButton) {
      instagramButton.disabled = true;
      instagramButton.textContent = 'Preparing caption…';
      try {
        const preview = await apiPost('/api/creator/instagram/caption-preview', {
          subject: instagramButton.dataset.title || 'Video highlight',
          source_text: instagramButton.dataset.source || ''
        });
        const caption = window.prompt('Review or edit this generated caption and hashtags before posting to the connected Instagram account:', preview.data.caption);
        if (caption === null) {
          instagramButton.disabled = false;
          instagramButton.textContent = 'Post to Instagram';
          return;
        }
        if (!caption.trim() || caption.length > 2200) throw new Error('Add a caption under 2,200 characters.');
        if (!window.confirm('Publish this short to the connected Instagram account now?')) {
          instagramButton.disabled = false;
          instagramButton.textContent = 'Post to Instagram';
          return;
        }
        instagramButton.textContent = 'Publishing…';
        const result = await apiPost('/api/creator/instagram/post-clip', {
          clip_id: Number(instagramButton.dataset.clip), caption: caption.trim()
        });
        instagramButton.textContent = 'Published';
        if (result.data.permalink) {
          const link = document.createElement('a');
          link.href = result.data.permalink;
          link.target = '_blank';
          link.rel = 'noopener';
          link.textContent = 'Open Instagram post';
          link.className = 'ml-2 text-xs font-black underline';
          instagramButton.after(link);
        }
      } catch (error) {
        const message = error.message === 'Not Found'
          ? 'This backend does not have the Instagram caption route loaded yet. Stop and restart the Kiln backend, then try again.'
          : error.message;
        alert(`Instagram publishing failed: ${message}`);
        instagramButton.disabled = false;
        instagramButton.textContent = 'Post to Instagram';
      }
      return;
    }
    const button = event.target.closest('.creator-attach-clip');
    if (!button) return;
    const card = button.closest('.kiln-clip-card, .border-t-2');
    const itemId = card.querySelector('.creator-attach-target').value;
    if (!itemId) {
      alert('Select a calendar item first.');
      return;
    }
    button.disabled = true;
    try {
      await apiPost(`/api/creator/calendar/${itemId}/attach-short`, { clip_id: Number(button.dataset.clip) });
      await loadCalendar();
      button.textContent = 'Attached';
    } catch (error) {
      alert(`Could not attach clip: ${error.message}`);
      button.disabled = false;
    }
  };
  byId('creator-video-results')?.addEventListener('click', handleClipActionClick);
  byId('creator-saved-clips')?.addEventListener('click', handleClipActionClick);
  byId('fl-result-wrap')?.addEventListener('click', handleClipActionClick);

  const loadSavedClips = async () => {
    const container = byId('creator-saved-clips');
    if (!container) return;
    try {
      const [clipsRes, calRes] = await Promise.all([apiGet('/api/creator/shorts'), apiGet('/api/creator/calendar')]);
      const clips = clipsRes.data.clips || [];
      const calItems = calRes.data.items || [];
      container.replaceChildren();
      if (!clips.length) {
        container.innerHTML = '<p class="col-span-full text-xs text-muted">No clips rendered yet. Upload a video or paste a link above to cut vertical shorts.</p>';
        return;
      }
      clips.slice(0, 12).forEach(clip => {
        container.append(renderClipCard(clip, calItems));
      });
    } catch (error) {
      container.textContent = `Could not load rendered clips: ${error.message}`;
    }
  };
  byId('creator-clips-refresh')?.addEventListener('click', () => loadSavedClips());

  // ======================================================================
  // PROFILE & 7-DAY MY COLLECTION + AUTOPOST SCHEDULER
  // ======================================================================
  let collectionFilter = 'all';
  let cachedCollectionAssets = [];
  let cachedCollectionSchedules = [];
  let scheduleTargetAssetId = '';
  let rescheduleTargetId = 0;

  const formatExpiry = seconds => {
    const secs = Math.max(0, Number(seconds) || 0);
    if (secs <= 0) return 'Expired (auto-cleans soon)';
    const days = Math.floor(secs / 86400);
    const hours = Math.floor((secs % 86400) / 3600);
    if (days >= 1) return `Expires in ${days}d ${hours}h`;
    const mins = Math.max(1, Math.floor((secs % 3600) / 60));
    return `Expires in ${hours}h ${mins}m`;
  };

  const formatLocalDate = iso => {
    if (!iso) return '';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  };

  const renderCollectionView = () => {
    const assetsList = byId('collection-assets-list');
    const schedulesList = byId('collection-schedules-list');
    if (!assetsList || !schedulesList) return;

    const publishedAssetIds = new Set(
      cachedCollectionAssets.filter(a => Boolean(a.published_at)).map(a => a.id)
    );
    const visibleSchedules = cachedCollectionSchedules.filter(
      s => s.status !== 'published' && s.status !== 'cancelled' && !publishedAssetIds.has(s.asset_id)
    );
    const activeSchedules = visibleSchedules.filter(s => ['scheduled', 'creating', 'publishing', 'processing'].includes(s.status));
    const publishedCount = cachedCollectionAssets.filter(a => Boolean(a.published_at)).length;
    if (byId('collection-count-assets')) byId('collection-count-assets').textContent = String(cachedCollectionAssets.length);
    if (byId('collection-count-scheduled')) byId('collection-count-scheduled').textContent = String(activeSchedules.length);
    if (byId('collection-count-published')) byId('collection-count-published').textContent = String(publishedCount);
    const schedBadge = byId('collection-schedules-badge');
    if (schedBadge) schedBadge.textContent = `${activeSchedules.length} active · ${visibleSchedules.length} pending`;

    schedulesList.replaceChildren();
    if (!visibleSchedules.length) {
      schedulesList.innerHTML = '<p class="text-xs text-muted">No pending scheduled autoposts. Uploaded posts are cleared automatically.</p>';
    } else {
      visibleSchedules.forEach(item => {
        const tone = (item.status === 'published' || item.status === 'dry_run_ok') ? 'bg-successSoft text-success'
          : ['scheduled', 'creating', 'publishing', 'processing'].includes(item.status) ? 'bg-amberSoft text-ink'
          : ['failed', 'blocked', 'missed', 'unknown'].includes(item.status) ? 'bg-dangerSoft text-danger'
          : 'bg-soft text-muted';
        const execBadge = item.executor === 'cloud'
          ? '<span class="border border-ink bg-ink text-white px-1.5 py-0.5 text-[9px] font-black uppercase">CLOUD</span>'
          : '<span class="border border-ink/50 bg-white px-1.5 py-0.5 text-[9px] font-black uppercase text-muted">LOCAL</span>';
        const dryBadge = item.dry_run
          ? '<span class="border border-ink px-1.5 py-0.5 text-[9px] font-black uppercase bg-soft">DRY RUN</span>'
          : '';
        const canModify = ['scheduled', 'blocked', 'missed'].includes(item.status);
        const row = document.createElement('div');
        row.className = 'border-2 border-ink/40 bg-paper p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3';
        row.innerHTML = `<div class="min-w-0 flex-1 space-y-1">
          <div class="flex flex-wrap items-center gap-2">
            ${execBadge}
            <span class="border border-ink px-2 py-0.5 text-[10px] font-black uppercase ${tone}">${safe(item.status)}</span>
            ${dryBadge}
            <b class="text-sm">${safe(item.title || 'Scheduled post')}</b>
            <span class="text-xs font-bold text-muted">· ${safe(item.kind || 'media')} · ${safe(formatLocalDate(item.scheduled_at))}</span>
          </div>
          <p class="text-xs text-muted truncate">${safe(item.caption)}</p>
          ${item.last_error ? `<p class="text-xs font-bold text-danger">${safe(item.last_error)}</p>` : ''}
        </div>
          <div class="flex items-center gap-2 shrink-0">
          ${item.permalink ? `<a href="${safe(item.permalink)}" target="_blank" rel="noopener" class="border border-ink bg-white px-2.5 py-1 text-xs font-black underline">Open Post</a>` : ''}
          ${item.require_confirm && !item.confirmed_at && canModify ? `<button class="collection-confirm-schedule border-2 border-ink bg-successSoft px-2.5 py-1 text-xs font-black" data-schedule-id="${item.id}">Confirm</button>` : ''}
          ${canModify ? `<button class="collection-reschedule-schedule border-2 border-ink bg-white hover:bg-amberSoft px-2.5 py-1 text-xs font-black" data-schedule-id="${item.id}" data-title="${safe(item.title || 'Scheduled post')}">Reschedule</button>` : ''}
          ${canModify ? `<button class="collection-cancel-schedule border-2 border-ink bg-white hover:bg-dangerSoft px-2.5 py-1 text-xs font-black" data-schedule-id="${item.id}">Cancel</button>` : ''}
        </div>`;
        schedulesList.append(row);
      });
    }

    const filtered = cachedCollectionAssets.filter(asset => {
      if (collectionFilter === 'all') return true;
      if (collectionFilter === 'reel') return asset.kind === 'reel' || asset.kind === 'clip';
      return asset.kind === collectionFilter;
    });

    assetsList.replaceChildren();
    if (!filtered.length) {
      assetsList.innerHTML = '<div class="col-span-full border-2 border-dashed border-ink/50 bg-paper p-6 text-center space-y-2"><p class="font-black">No saved items in this view.</p><p class="text-xs text-muted">Generate a carousel, clip, or draft in Create / Carousel Forge / Video Clips and click <b>Save to Collection (7d)</b> to store it here without repeating API calls.</p></div>';
      return;
    }

    filtered.forEach(asset => {
      const pendingSchedule = cachedCollectionSchedules.find(s => s.asset_id === asset.id && (s.status === 'scheduled' || s.status === 'processing'));
      const isMedia = asset.kind === 'carousel' || asset.kind === 'reel' || asset.kind === 'clip';
      const urls = Array.isArray(asset.preview_urls) ? asset.preview_urls : (asset.preview_url ? [asset.preview_url] : []);
      const hasSlidesMetadata = Array.isArray(asset.metadata?.slides) && asset.metadata.slides.length > 0;
      const fullContent = asset.metadata?.full_content || asset.caption || '';

      let previewHtml = '';
      if (asset.kind === 'carousel' && urls.length) {
        previewHtml = `<div class="border-2 border-ink bg-soft p-2 space-y-1.5">
          <div class="relative h-[190px] w-full overflow-hidden border border-ink bg-white flex items-center justify-center">
            <img class="collection-slide-img max-h-full w-auto object-contain" src="${API_URL}${safe(urls[0])}" data-index="0" alt="${safe(asset.title)}" />
          </div>
          ${urls.length > 1 ? `<div class="flex items-center justify-between text-[11px] font-black">
            <button class="collection-slide-prev border border-ink bg-white px-2 py-0.5 hover:bg-amberSoft">&larr; Prev</button>
            <span class="collection-slide-counter">Slide 1 / ${urls.length}</span>
            <button class="collection-slide-next border border-ink bg-white px-2 py-0.5 hover:bg-amberSoft">Next &rarr;</button>
          </div>` : ''}
        </div>`;
      } else if ((asset.kind === 'reel' || asset.kind === 'clip') && urls.length) {
        previewHtml = `<div class="w-full h-[190px] border-2 border-ink bg-black flex items-center justify-center overflow-hidden">
          <video class="h-full w-auto max-w-full object-contain" controls preload="metadata" src="${API_URL}${safe(urls[0])}"></video>
        </div>`;
      } else {
        previewHtml = `<div class="border-2 border-ink/30 bg-white p-2.5 h-[190px] overflow-y-auto text-xs whitespace-pre-wrap leading-relaxed">${safe(fullContent.slice(0, 1200))}${fullContent.length > 1200 ? '…' : ''}</div>`;
      }

      const kindLabel = asset.kind === 'carousel' ? `CAROUSEL · ${urls.length} slides`
        : asset.kind === 'content' ? `DRAFT · ${String(asset.metadata?.format_type || 'article').replace('_', ' ').toUpperCase()}`
        : 'REEL / CLIP';

      const card = document.createElement('article');
      card.className = 'border-2 border-ink bg-paper p-3.5 shadow-xs flex flex-col justify-between gap-2.5';
      card.dataset.assetId = asset.id;
      card.innerHTML = `<div class="space-y-2.5">
        <div class="flex flex-wrap items-center justify-between gap-1.5 border-b border-ink/20 pb-2">
          <div class="flex items-center gap-1">
            <span class="border border-ink bg-ink text-white px-2 py-0.5 text-[10px] font-black uppercase">${safe(kindLabel)}</span>
            ${asset.pinned ? '<span class="border border-ink bg-amberSoft px-1.5 py-0.5 text-[10px] font-black uppercase">Pinned</span>' : ''}
            ${asset.archived ? '<span class="border border-ink bg-soft px-1.5 py-0.5 text-[10px] font-black uppercase">Archived</span>' : ''}
          </div>
          <div class="flex flex-wrap items-center gap-1">
            ${asset.published_at ? '<span class="border border-ink bg-successSoft text-success px-1.5 py-0.5 text-[10px] font-black uppercase">Published</span>' : ''}
            ${pendingSchedule ? `<span class="border border-ink bg-amberSoft px-1.5 py-0.5 text-[10px] font-black uppercase">Sched · ${safe(formatLocalDate(pendingSchedule.scheduled_at))}</span>` : ''}
            <span class="border border-ink/40 bg-white px-1.5 py-0.5 text-[10px] font-bold text-muted">${asset.pinned || asset.archived ? 'Protected' : safe(formatExpiry(asset.expires_in_seconds))}</span>
          </div>
        </div>
        <h4 class="font-black text-sm leading-snug line-clamp-2">${safe(asset.title || 'Saved Asset')}</h4>
        ${(asset.tags && asset.tags.length) ? `<div class="flex flex-wrap gap-1">${asset.tags.map(t => `<span class="border border-ink/40 bg-white px-1.5 py-0.5 text-[10px] font-bold">#${safe(t)}</span>`).join('')}</div>` : ''}
        ${previewHtml}
        <div class="space-y-1">
          <label class="block text-[10px] font-black uppercase text-muted">Caption / Copy</label>
          <textarea class="collection-caption-input w-full border border-ink bg-white p-2 text-xs leading-snug" rows="2" maxlength="2200">${safe(asset.caption || '')}</textarea>
        </div>
      </div>
      <div class="flex flex-wrap gap-1.5 pt-2 border-t border-ink/20">
        <button class="collection-save-caption border border-ink bg-white hover:bg-soft px-2 py-1 text-[11px] font-black" data-id="${asset.id}">Save</button>
        <button class="collection-pin-asset border border-ink bg-white hover:bg-amberSoft px-2 py-1 text-[11px] font-black" data-id="${asset.id}" data-val="${asset.pinned ? '0' : '1'}">${asset.pinned ? 'Unpin' : 'Pin'}</button>
        <button class="collection-archive-asset border border-ink bg-white hover:bg-soft px-2 py-1 text-[11px] font-black" data-id="${asset.id}" data-val="${asset.archived ? '0' : '1'}">${asset.archived ? 'Restore' : 'Archive'}</button>
        <button class="collection-tag-asset border border-ink bg-white hover:bg-soft px-2 py-1 text-[11px] font-black" data-id="${asset.id}">Tags</button>
        ${isMedia && !asset.published_at ? `<button class="collection-post-now press border-2 border-ink bg-forge text-white px-2.5 py-1 text-[11px] font-black" data-id="${asset.id}">Post Now</button>
        <button class="collection-open-schedule press border-2 border-ink bg-amberSoft hover:bg-amber px-2.5 py-1 text-[11px] font-black" data-id="${asset.id}">Schedule</button>` : ''}
        ${asset.permalink ? `<a href="${safe(asset.permalink)}" target="_blank" rel="noopener" class="border border-ink bg-successSoft px-2 py-1 text-[11px] font-black underline">Instagram</a>` : ''}
        ${hasSlidesMetadata ? `<button class="collection-reopen-forge border border-ink bg-white hover:bg-amberSoft px-2 py-1 text-[11px] font-black" data-id="${asset.id}">Open Forge</button>` : ''}
        ${asset.kind === 'content' ? `<button class="collection-load-create border border-ink bg-white hover:bg-soft px-2 py-1 text-[11px] font-black" data-id="${asset.id}">Load Create</button>
        <button class="collection-copy-text border border-ink bg-white hover:bg-soft px-2 py-1 text-[11px] font-black" data-id="${asset.id}">Copy</button>` : ''}
        <button class="collection-delete-asset border border-ink bg-white hover:bg-dangerSoft px-2 py-1 text-[11px] font-black ml-auto" data-id="${asset.id}">Delete</button>
      </div>`;

      if (asset.kind === 'carousel' && urls.length > 1) {
        let slideIdx = 0;
        const img = card.querySelector('.collection-slide-img');
        const counter = card.querySelector('.collection-slide-counter');
        const updateSlide = next => {
          slideIdx = (next + urls.length) % urls.length;
          if (img) img.src = `${API_URL}${urls[slideIdx]}`;
          if (counter) counter.textContent = `Slide ${slideIdx + 1} / ${urls.length}`;
        };
        card.querySelector('.collection-slide-prev')?.addEventListener('click', () => updateSlide(slideIdx - 1));
        card.querySelector('.collection-slide-next')?.addEventListener('click', () => updateSlide(slideIdx + 1));
      }
      assetsList.append(card);
    });
  };

  const loadCollection = async () => {
    const assetsList = byId('collection-assets-list');
    try {
      const q = encodeURIComponent(byId('collection-search-input')?.value.trim() || '');
      const tag = encodeURIComponent(byId('collection-tag-filter')?.value.trim() || '');
      const sort = encodeURIComponent(byId('collection-sort-select')?.value || 'pinned_newest');
      const incArch = Boolean(byId('collection-show-archived')?.checked);
      const [res, healthRes] = await Promise.all([
        apiGet(`/api/creator/collection?q=${q}&tag=${tag}&sort=${sort}&include_archived=${incArch}`),
        apiGet('/api/creator/cloud-health').catch(() => ({ data: null }))
      ]);
      cachedCollectionAssets = res.data.assets || [];
      cachedCollectionSchedules = res.data.scheduled_posts || [];
      const storage = res.data.storage || {};
      const storageBadge = byId('collection-storage-badge');
      if (storageBadge) {
        storageBadge.textContent = `Storage: ${storage.total_mb ?? 0} MB · ${storage.pinned_count ?? 0} pinned`;
      }
      const profile = res.data.profile || {};
      const sessionId = localStorage.getItem('session_id') || 'creator@kiln.local';
      const displayHandle = sessionId.split('@')[0] || 'Creator';
      const nameEl = byId('profile-display-name');
      if (nameEl) nameEl.textContent = `${displayHandle} · Creator Vault`;
      const avatarEl = byId('profile-avatar-initial');
      if (avatarEl) avatarEl.textContent = displayHandle.charAt(0).toUpperCase() || 'K';
      if (byId('profile-niche-badge')) byId('profile-niche-badge').textContent = `Niche: ${profile.niche || 'AI and technology'}`;
      if (byId('profile-voice-badge')) {
        byId('profile-voice-badge').textContent = profile.has_voice_profile ? 'Voice profile: Ready' : 'Voice profile: Not built yet';
      }
      if (byId('profile-ig-badge')) {
        byId('profile-ig-badge').textContent = profile.instagram_configured ? 'Instagram: Configured' : 'Instagram: Configure .env to publish';
      }
      const cloudBadge = byId('profile-cloud-health-badge');
      const ch = healthRes?.data;
      if (cloudBadge && ch) {
        cloudBadge.textContent = ch.message || 'Cloud: Unknown';
        cloudBadge.className = ch.enabled
          ? (ch.healthy
            ? 'border border-ink bg-successSoft text-success px-2.5 py-0.5 text-[11px] font-black'
            : 'border border-ink bg-dangerSoft text-danger px-2.5 py-0.5 text-[11px] font-black')
          : 'border border-ink bg-soft px-2.5 py-0.5 text-[11px] font-black';
      }
      renderCollectionView();
    } catch (error) {
      if (assetsList) assetsList.textContent = `Could not load collection: ${error.message}`;
    }
  };

  byId('collection-refresh-btn')?.addEventListener('click', () => loadCollection());
  byId('collection-filter-tabs')?.addEventListener('click', event => {
    const btn = event.target.closest('.collection-filter-btn');
    if (!btn) return;
    collectionFilter = btn.dataset.collectionFilter || 'all';
    document.querySelectorAll('.collection-filter-btn').forEach((tab, idx) => {
      const active = tab === btn;
      const borderCls = idx > 0 ? 'border-l border-ink/20 ' : '';
      tab.className = `collection-filter-btn ${borderCls}${active ? 'bg-ink text-white' : 'bg-white text-ink hover:bg-soft'} px-2.5 py-1 text-xs font-black`;
    });
    renderCollectionView();
  });

  const fillDefaultScheduleTime = dtInput => {
    if (!dtInput) return;
    const tomorrow = new Date(Date.now() + 24 * 60 * 60 * 1000);
    tomorrow.setHours(10, 0, 0, 0);
    const localIso = new Date(tomorrow.getTime() - tomorrow.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    const minIso = new Date(Date.now() + 2 * 60000 - tomorrow.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    dtInput.min = minIso;
    dtInput.value = localIso;
  };

  const openScheduleModal = asset => {
    rescheduleTargetId = 0;
    scheduleTargetAssetId = asset.id;
    const modal = byId('collection-schedule-modal');
    const titleEl = byId('schedule-modal-title');
    const dtInput = byId('schedule-datetime-input');
    const capInput = byId('schedule-caption-input');
    const errEl = byId('schedule-modal-error');
    if (errEl) { errEl.classList.add('hidden'); errEl.textContent = ''; }
    byId('schedule-extra-fields')?.classList.remove('hidden');
    if (titleEl) titleEl.textContent = `Schedule: ${asset.title || 'Saved Asset'}`;
    const card = document.querySelector(`[data-asset-id="${asset.id}"]`);
    const editedCaption = card?.querySelector('.collection-caption-input')?.value ?? asset.caption ?? '';
    if (capInput) capInput.value = editedCaption;
    if (byId('schedule-permission-status')) byId('schedule-permission-status').value = 'own_content';
    if (byId('schedule-dry-run')) byId('schedule-dry-run').checked = false;
    fillDefaultScheduleTime(dtInput);
    modal?.classList.remove('hidden');
  };

  const openRescheduleModal = (scheduleId, title) => {
    scheduleTargetAssetId = '';
    rescheduleTargetId = Number(scheduleId);
    const modal = byId('collection-schedule-modal');
    const titleEl = byId('schedule-modal-title');
    const errEl = byId('schedule-modal-error');
    if (errEl) { errEl.classList.add('hidden'); errEl.textContent = ''; }
    byId('schedule-extra-fields')?.classList.add('hidden');
    if (titleEl) titleEl.textContent = `Reschedule: ${title || 'Scheduled post'}`;
    fillDefaultScheduleTime(byId('schedule-datetime-input'));
    modal?.classList.remove('hidden');
  };

  const closeScheduleModal = () => {
    byId('collection-schedule-modal')?.classList.add('hidden');
    scheduleTargetAssetId = '';
    rescheduleTargetId = 0;
  };
  byId('schedule-modal-close')?.addEventListener('click', closeScheduleModal);
  byId('schedule-modal-cancel')?.addEventListener('click', closeScheduleModal);

  byId('schedule-confirm-btn')?.addEventListener('click', async event => {
    const btn = event.currentTarget;
    const dtInput = byId('schedule-datetime-input');
    const capInput = byId('schedule-caption-input');
    const errEl = byId('schedule-modal-error');
    const rawDt = dtInput?.value || '';
    const showErr = msg => {
      if (errEl) { errEl.textContent = msg; errEl.classList.remove('hidden'); }
    };
    if (!rawDt) { showErr('Choose a future date and time.'); return; }
    const parsed = new Date(rawDt);
    if (Number.isNaN(parsed.getTime()) || parsed.getTime() <= Date.now() + 30000) {
      showErr('Choose a date and time at least 1 minute in the future.');
      return;
    }

    if (rescheduleTargetId) {
      btn.disabled = true;
      btn.textContent = 'Updating…';
      try {
        await apiPost(`/api/creator/collection/schedules/${rescheduleTargetId}/reschedule`, {
          scheduled_at: parsed.toISOString()
        });
        closeScheduleModal();
        await loadCollection();
      } catch (error) {
        showErr(error.message);
      } finally {
        btn.disabled = false;
        btn.textContent = 'Confirm Schedule';
      }
      return;
    }

    const caption = capInput?.value.trim() || '';
    const permissionStatus = byId('schedule-permission-status')?.value || 'own_content';
    const sourceCreator = byId('schedule-source-creator')?.value.trim() || '';
    const dryRun = Boolean(byId('schedule-dry-run')?.checked);
    const requireConfirm = Boolean(byId('schedule-require-confirm')?.checked);
    if (!caption || caption.length > 2200) {
      showErr('Caption must contain 1–2,200 characters.');
      return;
    }
    if (!['own_content', 'granted'].includes(permissionStatus)) {
      showErr('Permission not granted: set rights to Own Content or Permission Granted before scheduling.');
      return;
    }
    btn.disabled = true;
    btn.textContent = 'Scheduling…';
    try {
      const res = await apiPost(`/api/creator/collection/${encodeURIComponent(scheduleTargetAssetId)}/schedule`, {
        scheduled_at: parsed.toISOString(),
        caption,
        permission_status: permissionStatus,
        source_creator: sourceCreator,
        dry_run: dryRun,
        require_confirm: requireConfirm
      });
      closeScheduleModal();
      await loadCollection();
      if (res?.message) alert(res.message);
    } catch (error) {
      showErr(error.message);
    } finally {
      btn.disabled = false;
      btn.textContent = 'Confirm Schedule';
    }
  });

  byId('collection-schedules-list')?.addEventListener('click', async event => {
    const confirmBtn = event.target.closest('.collection-confirm-schedule');
    if (confirmBtn) {
      confirmBtn.disabled = true;
      try {
        await apiPost(`/api/creator/collection/schedules/${Number(confirmBtn.dataset.scheduleId)}/confirm`, {});
        await loadCollection();
      } catch (error) {
        alert(`Could not confirm schedule: ${error.message}`);
        confirmBtn.disabled = false;
      }
      return;
    }
    const reschedBtn = event.target.closest('.collection-reschedule-schedule');
    if (reschedBtn) {
      openRescheduleModal(reschedBtn.dataset.scheduleId, reschedBtn.dataset.title);
      return;
    }
    const cancelBtn = event.target.closest('.collection-cancel-schedule');
    if (!cancelBtn) return;
    if (!window.confirm('Cancel this scheduled autopost?')) return;
    cancelBtn.disabled = true;
    try {
      await apiPost(`/api/creator/collection/schedules/${Number(cancelBtn.dataset.scheduleId)}/cancel`, {});
      await loadCollection();
    } catch (error) {
      alert(`Could not cancel schedule: ${error.message}`);
      cancelBtn.disabled = false;
    }
  });

  byId('collection-assets-list')?.addEventListener('click', async event => {
    const saveCapBtn = event.target.closest('.collection-save-caption');
    if (saveCapBtn) {
      const id = saveCapBtn.dataset.id;
      const card = saveCapBtn.closest('[data-asset-id]');
      const caption = card?.querySelector('.collection-caption-input')?.value.trim() || '';
      saveCapBtn.disabled = true;
      try {
        await apiFetch(`/api/creator/collection/${encodeURIComponent(id)}/caption`, {
          method: 'PATCH',
          body: JSON.stringify({ caption })
        });
        saveCapBtn.textContent = 'Saved!';
        setTimeout(() => { saveCapBtn.textContent = 'Save Caption'; }, 1500);
        await loadCollection();
      } catch (error) {
        alert(`Could not save caption: ${error.message}`);
      } finally {
        saveCapBtn.disabled = false;
      }
      return;
    }

    const postBtn = event.target.closest('.collection-post-now');
    if (postBtn) {
      const id = postBtn.dataset.id;
      const card = postBtn.closest('[data-asset-id]');
      const caption = card?.querySelector('.collection-caption-input')?.value.trim() || '';
      if (!caption || caption.length > 2200) {
        alert('Add a caption under 2,200 characters before posting.');
        return;
      }
      if (!window.confirm('Publish this saved item to your connected Instagram account now?')) return;
      postBtn.disabled = true;
      postBtn.textContent = 'Publishing…';
      try {
        await apiPost(`/api/creator/collection/${encodeURIComponent(id)}/publish`, { caption });
        await loadCollection();
      } catch (error) {
        alert(`Instagram publishing failed: ${error.message}`);
        postBtn.disabled = false;
        postBtn.textContent = 'Post Now';
      }
      return;
    }

    const schedBtn = event.target.closest('.collection-open-schedule');
    if (schedBtn) {
      const asset = cachedCollectionAssets.find(item => item.id === schedBtn.dataset.id);
      if (asset) openScheduleModal(asset);
      return;
    }

    const reopenBtn = event.target.closest('.collection-reopen-forge');
    if (reopenBtn) {
      const asset = cachedCollectionAssets.find(item => item.id === reopenBtn.dataset.id);
      if (asset && Array.isArray(asset.metadata?.slides)) {
        sessionStorage.setItem('kiln_carousel_export_data', JSON.stringify({
          topic: asset.title || 'Saved Carousel',
          slides: asset.metadata.slides,
          theme: asset.metadata.theme || '',
          aspectRatio: asset.metadata.aspect_ratio || '',
          authorHandle: asset.metadata.author_handle || ''
        }));
        window.location.href = '/carousel.html';
      }
      return;
    }

    const loadBtn = event.target.closest('.collection-load-create');
    if (loadBtn) {
      const asset = cachedCollectionAssets.find(item => item.id === loadBtn.dataset.id);
      if (asset && window.kilnLoadSavedDraft) window.kilnLoadSavedDraft(asset);
      return;
    }

    const copyBtn = event.target.closest('.collection-copy-text');
    if (copyBtn) {
      const asset = cachedCollectionAssets.find(item => item.id === copyBtn.dataset.id);
      const text = asset?.metadata?.full_content || asset?.caption || '';
      if (text) {
        await navigator.clipboard.writeText(text);
        copyBtn.textContent = 'Copied!';
        setTimeout(() => { copyBtn.textContent = 'Copy Full Text'; }, 1500);
      }
      return;
    }

    const delBtn = event.target.closest('.collection-delete-asset');
    if (delBtn) {
      if (!window.confirm('Delete this saved item from your local collection?')) return;
      delBtn.disabled = true;
      try {
        await apiFetch(`/api/creator/collection/${encodeURIComponent(delBtn.dataset.id)}`, { method: 'DELETE' });
        await loadCollection();
      } catch (error) {
        alert(error.message);
        delBtn.disabled = false;
      }
      return;
    }

    const pinBtn = event.target.closest('.collection-pin-asset');
    if (pinBtn) {
      await apiPost(`/api/creator/collection/${encodeURIComponent(pinBtn.dataset.id)}/pin`, { value: pinBtn.dataset.val === '1' });
      await loadCollection();
      return;
    }

    const archBtn = event.target.closest('.collection-archive-asset');
    if (archBtn) {
      await apiPost(`/api/creator/collection/${encodeURIComponent(archBtn.dataset.id)}/archive`, { value: archBtn.dataset.val === '1' });
      await loadCollection();
      return;
    }

    const tagBtn = event.target.closest('.collection-tag-asset');
    if (tagBtn) {
      const asset = cachedCollectionAssets.find(item => item.id === tagBtn.dataset.id);
      const cur = (asset?.tags || []).join(', ');
      const raw = window.prompt('Comma-separated tags (no # needed):', cur);
      if (raw === null) return;
      const tags = raw.split(',').map(s => s.trim()).filter(Boolean);
      await apiPost(`/api/creator/collection/${encodeURIComponent(tagBtn.dataset.id)}/tags`, { tags });
      await loadCollection();
    }
  });

  ['collection-search-input', 'collection-tag-filter'].forEach(id => {
    byId(id)?.addEventListener('input', () => { loadCollection().catch(() => {}); });
  });
  ['collection-show-archived', 'collection-sort-select'].forEach(id => {
    byId(id)?.addEventListener('change', () => { loadCollection().catch(() => {}); });
  });

  const applyScheduleCollapse = collapsed => {
    const body = byId('collection-schedules-body');
    const chevron = byId('collection-schedules-chevron');
    const toggle = byId('collection-schedules-toggle');
    if (body) body.classList.toggle('hidden', collapsed);
    if (chevron) chevron.textContent = collapsed ? 'expand_more' : 'expand_less';
    if (toggle) toggle.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  };
  applyScheduleCollapse(localStorage.getItem('kiln_schedules_collapsed') === '1');
  byId('collection-schedules-toggle')?.addEventListener('click', () => {
    const isHidden = byId('collection-schedules-body')?.classList.contains('hidden');
    const nextCollapsed = !isHidden;
    localStorage.setItem('kiln_schedules_collapsed', nextCollapsed ? '1' : '0');
    applyScheduleCollapse(nextCollapsed);
  });

  // ======================================================================
  // VOICEFINDER STUDIO (BERNARD) & CLAUDE CONTENT SKILLS HOOK LAB
  // ======================================================================
  const loadVoiceFinderVoices = async () => {
    const selects = document.querySelectorAll('.vf-voice-select');
    if (!selects.length) return;
    try {
      const res = await apiGet('/api/creator/voicefinder/voices?limit=50');
      const voices = res.data?.voices || [];
      if (!voices.length) return;
      selects.forEach(sel => {
        const cur = sel.value;
        sel.replaceChildren();
        voices.forEach(v => {
          const opt = document.createElement('option');
          opt.value = v.voice_id;
          const desc = [v.accent || v.language, v.use_case || v.descriptive].filter(Boolean).join(' · ');
          opt.textContent = desc ? `${v.name} (${desc})` : v.name;
          sel.append(opt);
        });
        if (cur && [...sel.options].some(o => o.value === cur)) sel.value = cur;
      });
    } catch {
      // Keep default Bernard option if offline or unconfigured.
    }
  };

  document.querySelectorAll('.vf-tag-chip').forEach(chip => chip.addEventListener('click', () => {
    const ta = byId('vf-tts-text');
    if (!ta) return;
    const tag = chip.dataset.tag || '';
    const pos = ta.selectionStart ?? ta.value.length;
    ta.value = `${ta.value.slice(0, pos)}${pos > 0 && !ta.value.slice(0, pos).endsWith(' ') ? ' ' : ''}${tag} ${ta.value.slice(pos)}`;
    ta.focus();
  }));

  byId('vf-tts-btn')?.addEventListener('click', async event => {
    const btn = event.currentTarget;
    const text = byId('vf-tts-text')?.value.trim() || '';
    if (!text) { byId('vf-tts-text')?.focus(); return; }
    const voiceId = byId('vf-voice-select')?.value || 'bernard';
    const speed = Number(byId('vf-tts-speed')?.value || 1.0);
    btn.disabled = true;
    const orig = btn.textContent;
    btn.textContent = 'Synthesizing…';
    try {
      const res = await apiPost('/api/creator/voicefinder/tts', { text, voice_id: voiceId, speed });
      const audio = res.data?.audio;
      if (audio?.url) {
        const wrap = byId('vf-audio-wrap');
        const player = byId('vf-audio-player');
        const meta = byId('vf-audio-meta');
        const dl = byId('vf-audio-download');
        if (wrap) wrap.classList.remove('hidden');
        if (player) { player.src = `${API_URL}${audio.url}?t=${Date.now()}`; player.load(); }
        if (meta) meta.textContent = `${audio.voice_name} · ${audio.duration}s`;
        if (dl) dl.href = `${API_URL}${audio.url}`;
      }
    } catch (err) {
      alert(`VoiceFinder failed: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = orig;
    }
  });

  byId('humanizer-toggle-btn')?.addEventListener('click', () => {
    byId('humanizer-box')?.classList.toggle('hidden');
  });

  byId('humanizer-run-btn')?.addEventListener('click', async event => {
    const btn = event.currentTarget;
    const input = byId('humanizer-input');
    const text = input?.value.trim() || '';
    if (!text) { input?.focus(); return; }
    btn.disabled = true;
    btn.textContent = 'Humanizing…';
    try {
      const res = await apiPost('/api/creator/humanize', { text });
      if (input && res.data?.text) input.value = res.data.text;
    } catch (err) {
      alert(`Humanizer failed: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = 'Humanize Now';
    }
  });

  byId('hook-lab-gen-btn')?.addEventListener('click', async event => {
    const btn = event.currentTarget;
    const topic = byId('hook-lab-topic')?.value.trim() || '';
    const box = byId('hook-lab-results');
    if (!topic) { byId('hook-lab-topic')?.focus(); return; }
    btn.disabled = true;
    btn.textContent = 'Generating…';
    if (box) box.innerHTML = '<p class="text-muted">Crafting 10 first-3-second hooks…</p>';
    try {
      const res = await apiPost('/api/creator/hooks/generate', {
        topic,
        goal: byId('hook-lab-goal')?.value || 'saves',
        niche: byId('creator-niche')?.value.trim() || 'AI and technology',
      });
      const d = res.data || {};
      const hooksHtml = (d.hooks || []).map(h => `<div class="border border-ink/30 bg-paper p-2 space-y-0.5">
        <div class="flex items-center justify-between gap-1">
          <span class="text-[10px] font-black uppercase text-forge">${safe(h.angle || 'Hook')}</span>
          ${h.top_pick ? '<span class="border border-ink bg-amberSoft px-1.5 py-0.2 text-[9px] font-black uppercase">Top Pick</span>' : ''}
        </div>
        <div class="font-bold">${safe(h.spoken_hook)}</div>
        <div class="text-[11px] text-muted">On-screen: <b>${safe(h.on_screen_text)}</b>${h.why ? ` · ${safe(h.why)}` : ''}</div>
      </div>`).join('');
      const captionHtml = d.caption_first_line
        ? `<div class="border border-ink bg-amberSoft/40 p-2 space-y-1">
            <b>Caption Hook + Hashtags</b>
            <div>${safe(d.caption_first_line)} ${safe(d.caption_body || '')}</div>
            <div class="text-[10px] text-muted">${(d.first_comment_hashtags || []).map(t => `#${safe(t)}`).join(' ')}</div>
          </div>`
        : '';
      if (box) box.innerHTML = hooksHtml + captionHtml;
    } catch (err) {
      if (box) box.textContent = `Hook generation failed: ${err.message}`;
    } finally {
      btn.disabled = false;
      btn.textContent = 'Generate 10 Hooks + Caption';
    }
  });

  byId('creator-calendar-fill-week')?.addEventListener('click', async ev => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    try {
      const res = await apiPost('/api/creator/calendar/fill-week', {});
      await loadCalendar();
      if (res?.message) alert(res.message);
    } catch (err) {
      alert(`Fill week failed: ${err.message}`);
    } finally {
      btn.disabled = false;
    }
  });

  const renderBatchPanel = batch => {
    const panel = byId('creator-batch-panel');
    if (!panel || !batch) return;
    panel.classList.remove('hidden');
    panel.innerHTML = `<div class="flex items-center justify-between font-black border-b border-ink pb-1">
      <span>Batch Week (${batch.items.length} days)</span>
      <button type="button" id="creator-batch-close" class="border border-ink px-1.5 py-0.5 text-[10px]">Close</button>
    </div>` + batch.items.map(it => {
      const badge = it.decision === 'approved' ? 'bg-successSoft' : it.decision === 'skipped' ? 'bg-soft text-muted' : 'bg-amberSoft';
      return `<div class="border border-ink/30 bg-paper p-2 flex flex-wrap items-center justify-between gap-2">
        <div class="min-w-0 flex-1">
          <b>${safe(it.slot_date)} · ${safe(it.kind.toUpperCase())}</b> — ${safe(it.title)}
          <div class="text-[11px] text-muted truncate">${safe(it.caption)}</div>
        </div>
        <span class="border border-ink px-1.5 py-0.5 text-[10px] font-black uppercase ${badge}">${safe(it.decision)}</span>
        <div class="flex gap-1">
          <button type="button" class="batch-act-btn border border-ink bg-successSoft px-2 py-0.5 font-black" data-bid="${safe(batch.batch_id)}" data-idx="${it.idx}" data-act="approve">Approve</button>
          <button type="button" class="batch-act-btn border border-ink bg-white px-2 py-0.5 font-black" data-bid="${safe(batch.batch_id)}" data-idx="${it.idx}" data-act="regen">Regen</button>
          <button type="button" class="batch-act-btn border border-ink bg-white px-2 py-0.5 font-black" data-bid="${safe(batch.batch_id)}" data-idx="${it.idx}" data-act="skip">Skip</button>
        </div>
      </div>`;
    }).join('');
    byId('creator-batch-close')?.addEventListener('click', () => panel.classList.add('hidden'));
    panel.querySelectorAll('.batch-act-btn').forEach(b => {
      b.addEventListener('click', async () => {
        b.disabled = true;
        try {
          const r = await apiPost(`/api/creator/batch/${encodeURIComponent(b.dataset.bid)}/action`, {
            idx: Number(b.dataset.idx),
            action: b.dataset.act
          });
          renderBatchPanel(r.data.batch);
          if (b.dataset.act === 'approve') await loadCalendar();
        } catch (err) {
          alert(err.message);
          b.disabled = false;
        }
      });
    });
  };

  byId('creator-calendar-batch')?.addEventListener('click', async ev => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    try {
      const res = await apiPost('/api/creator/batch/generate', { days: 5, push_telegram: true });
      renderBatchPanel(res.data.batch);
    } catch (err) {
      alert(`Batch generation failed: ${err.message}`);
    } finally {
      btn.disabled = false;
    }
  });

  const setSeriesStatus = (msg, isError = false) => {
    const el = byId('series-status');
    if (!el) return;
    if (!msg) {
      el.classList.add('hidden');
      el.textContent = '';
      return;
    }
    el.textContent = msg;
    el.className = `text-[11px] font-bold ${isError ? 'text-red-700' : 'text-emerald-700'}`;
    el.classList.remove('hidden');
  };

  let carouselThemeLabels = {};
  const hydrateSeriesThemes = async () => {
    const sel = byId('series-carousel-theme');
    if (!sel) return;
    try {
      const res = await apiGet('/api/creator/carousel/themes');
      const themes = res.data?.themes || [];
      if (!themes.length) return;
      const prev = sel.value;
      const new16 = themes.filter(t => t.group === 'new16');
      const classic11 = themes.filter(t => t.group !== 'new16');
      sel.innerHTML = [
        `<optgroup label="16 New Studio Templates">${new16.map(t => `<option value="${safe(t.id)}">${safe(t.name)}</option>`).join('')}</optgroup>`,
        `<optgroup label="11 Classic Studio Templates">${classic11.map(t => `<option value="${safe(t.id)}">${safe(t.name)}</option>`).join('')}</optgroup>`,
      ].join('');
      themes.forEach(t => { carouselThemeLabels[t.id] = t.name; });
      if (prev && themes.some(t => t.id === prev)) sel.value = prev;
    } catch {
      // Keep static fallback options in HTML.
    }
  };
  hydrateSeriesThemes();

  const loadSeriesTemplates = async () => {
    const list = byId('series-list');
    if (!list) return;
    try {
      const res = await apiGet('/api/creator/series');
      const items = res.data.series || [];
      if (!items.length) {
        list.innerHTML = '<p class="text-muted">No series templates saved yet.</p>';
        return;
      }
      list.innerHTML = items.map(s => {
        const st = s.structure || {};
        const topic = st.topic || s.name;
        const themeId = st.carousel_theme || (s.default_preset || {}).carousel_theme || '';
        const themeLabel = carouselThemeLabels[themeId] || themeId;
        const autoTag = st.auto_weekly ? '<span class="px-1.5 py-0.5 bg-amberSoft border border-ink text-[10px] font-black">AUTO WEEKLY</span>' : '';
        const lastRun = st.last_generated_at ? `Last: ${safe(String(st.last_generated_at).slice(0, 10))}` : 'Not generated yet';
        return `<div class="border border-ink/30 bg-white p-2.5 space-y-1.5">
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="flex flex-wrap items-center gap-1.5">
                <b>${safe(s.name)}</b>
                <span class="uppercase text-[10px] font-black px-1.5 py-0.5 bg-soft border border-ink/30">${safe(s.kind)}</span>
                ${autoTag}
              </div>
              <div class="text-[11px] text-muted mt-0.5">
                Topic: <b>${safe(topic)}</b>${themeLabel ? ` · Template: <b>${safe(themeLabel)}</b>` : ''} · CTA: ${safe(s.cta_variant)} · ${lastRun}
              </div>
              <div class="text-[11px] text-muted">${(s.hashtags || []).map(h => `#${safe(h)}`).join(' ')}</div>
            </div>
            <div class="flex items-center gap-1.5 shrink-0">
              <button type="button" class="series-run-btn border border-ink bg-forge text-white px-2 py-0.5 text-[11px] font-black hover:bg-ink" data-id="${s.id}">Generate Carousel</button>
              <button type="button" class="series-del-btn border border-ink px-2 py-0.5 text-[11px] font-black hover:bg-soft" data-id="${s.id}">Delete</button>
            </div>
          </div>
        </div>`;
      }).join('');
      list.querySelectorAll('.series-run-btn').forEach(b => {
        b.addEventListener('click', async () => {
          const orig = b.textContent;
          b.disabled = true;
          b.textContent = 'Generating…';
          setSeriesStatus('Generating weekly carousel slides and saving to Collection Vault…');
          try {
            const gen = await apiPost(`/api/creator/series/${Number(b.dataset.id)}/generate-carousel`, {});
            const title = gen.data?.asset?.title || 'Weekly Carousel';
            setSeriesStatus(`Saved "${title}" to Collection Vault!`);
            await loadSeriesTemplates();
            await loadCollection();
          } catch (err) {
            setSeriesStatus(`Could not generate carousel: ${err.message || 'error'}`, true);
          } finally {
            b.disabled = false;
            b.textContent = orig;
          }
        });
      });
      list.querySelectorAll('.series-del-btn').forEach(b => {
        b.addEventListener('click', async () => {
          await apiFetch(`/api/creator/series/${Number(b.dataset.id)}`, { method: 'DELETE' });
          await loadSeriesTemplates();
        });
      });
    } catch {
      list.innerHTML = '<p class="text-muted">Could not load series templates.</p>';
    }
  };

  byId('series-save')?.addEventListener('click', async () => {
    const name = byId('series-name')?.value.trim() || '';
    const topic = byId('series-topic')?.value.trim() || name;
    if (!name) { alert('Enter a series template name.'); return; }
    const hashtags = (byId('series-hashtags')?.value || '').split(',').map(x => x.trim().replace(/^#/, '')).filter(Boolean).slice(0, 5);
    const carouselTheme = byId('series-carousel-theme')?.value || 'amber_crt';
    const aspectRatio = byId('series-ratio')?.value || 'portrait';
    const handle = byId('series-handle')?.value.trim() || '@kilnstudio';
    const autoWeekly = Boolean(byId('series-auto-weekly')?.checked);
    await apiPost('/api/creator/series', {
      name,
      kind: byId('series-kind')?.value || 'carousel',
      cta_variant: byId('series-cta')?.value || 'save',
      hashtags,
      structure: {
        topic,
        carousel_theme: carouselTheme,
        aspect_ratio: aspectRatio,
        handle,
        auto_weekly: autoWeekly,
      },
      default_preset: {
        carousel_theme: carouselTheme,
        aspect_ratio: aspectRatio,
        handle,
      },
    });
    if (byId('series-name')) byId('series-name').value = '';
    if (byId('series-topic')) byId('series-topic').value = '';
    setSeriesStatus(`Saved weekly series "${name}" (${carouselTheme}). Click Generate Carousel anytime or let the weekly worker run automatically.`);
    await loadSeriesTemplates();
  });

  const loadSystemHealth = async () => {
    const box = byId('settings-system-health');
    if (!box) return;
    try {
      const res = await apiGet('/api/creator/system-health');
      const h = res.data || {};
      const badge = (label, ok, detail) => `<div class="border border-ink/30 bg-white p-2.5"><div class="flex items-center gap-1.5 font-black"><span class="h-2.5 w-2.5 rounded-full ${ok ? 'bg-success' : 'bg-danger'}"></span>${safe(label)}</div><div class="mt-1 text-[11px] text-muted break-words">${safe(detail)}</div></div>`;
      box.innerHTML = [
        badge('Ollama', h.ollama?.ok, `${h.ollama?.detail || ''} (${h.ollama?.model || ''})`),
        badge('FFmpeg & FFprobe', h.ffmpeg?.ok, h.ffmpeg?.ok ? 'Both binaries detected' : 'Missing ffmpeg or ffprobe'),
        badge('API Keys', Boolean(h.keys?.groq || h.keys?.gemini), `Groq: ${h.keys?.groq ? 'yes' : 'no'} · Gemini: ${h.keys?.gemini ? 'yes' : 'no'} · IG: ${h.keys?.instagram ? 'yes' : 'no'} · TG: ${h.keys?.telegram ? 'yes' : 'no'}`),
        badge('Tunnel / Public Media', Boolean(h.tunnel?.ready), `${h.tunnel?.mode || 'unknown'}: ${h.tunnel?.message || ''}`),
        badge('Cloud Publisher', Boolean(h.cloud_publisher?.healthy), h.cloud_publisher?.message || 'Disabled'),
        badge('SQLite Backups', (h.backups || []).length > 0, `${(h.backups || []).length} snapshot(s) · Vault: ${h.storage?.total_mb ?? 0} MB`),
      ].join('');
    } catch (err) {
      box.innerHTML = `<p class="text-danger">${safe(err.message)}</p>`;
    }
  };

  const loadUsageMetrics = async () => {
    const box = byId('settings-usage-metrics');
    if (!box) return;
    try {
      const res = await apiGet('/api/creator/usage-metrics');
      const d = res.data || {};
      const provHtml = (d.providers_24h || []).map(p => `<span class="border border-ink/40 bg-white px-2 py-1 font-bold">${safe(p.provider)}: ${p.calls} calls (${p.succeeded} ok · ${p.avg_ms}ms avg)</span>`).join(' ') || '<span class="text-muted">No LLM calls recorded in last 24h.</span>';
      const quotaEntries = Object.entries(d.quotas || {});
      const quotaHtml = quotaEntries.map(([prov, q]) => `<span class="border border-ink bg-amberSoft px-2 py-1 font-bold">${safe(prov)} quota: ${safe(q.remaining_requests || '?')} req / ${safe(q.remaining_tokens || '?')} tok left</span>`).join(' ');
      const phaseHtml = (d.phase_timings_24h || []).slice(0, 6).map(ph => `<span class="border border-ink/30 bg-paper px-2 py-0.5">${safe(ph.phase)}: ${ph.avg_ms}ms</span>`).join(' ');
      const jobsHtml = (d.recent_jobs || []).slice(0, 6).map(j => `<div class="flex items-center justify-between gap-2 border-t border-ink/20 pt-1">
        <span><b>${safe(j.job_type)}</b> (${safe(j.job_id)}) · ${safe(j.status)} · ${safe(j.step)} (${j.progress}%)${j.error ? ` — ${safe(j.error)}` : ''}</span>
        ${['timeout', 'failed'].includes(j.status) ? `<button type="button" class="resume-job-btn border border-ink bg-white px-2 py-0.5 font-black" data-jid="${safe(j.job_id)}">Resume</button>` : ''}
      </div>`).join('');
      box.innerHTML = `<div class="flex flex-wrap gap-1.5">${provHtml} ${quotaHtml}</div>
        ${phaseHtml ? `<div class="flex flex-wrap gap-1.5 pt-1">${phaseHtml}</div>` : ''}
        ${jobsHtml ? `<div class="pt-1 space-y-1">${jobsHtml}</div>` : '<div class="text-muted">No recent background jobs.</div>'}`;
      box.querySelectorAll('.resume-job-btn').forEach(b => {
        b.addEventListener('click', async () => {
          await apiPost(`/api/creator/jobs/${encodeURIComponent(b.dataset.jid)}/resume`, {});
          await loadUsageMetrics();
        });
      });
    } catch (err) {
      box.innerHTML = `<p class="text-muted">${safe(err.message)}</p>`;
    }
  };

  const renderLearnings = learnings => {
    const box = byId('instagram-learnings-box');
    if (!box || !learnings) return;
    const hours = (learnings.best_hours || []).join(', ') || 'Needs more published data';
    const formats = (learnings.top_formats || []).join(', ') || 'Needs more published data';
    const hooks = (learnings.winning_patterns || []).join(' · ') || 'Refresh insights after your posts gather views/saves.';
    box.innerHTML = `<b>Performance Learnings (${learnings.posts_analyzed || 0} posts):</b> Best hours: ${safe(hours)} · Top formats: ${safe(formats)}<br/><span>${safe(hooks)}</span>`;
  };

  byId('settings-health-refresh')?.addEventListener('click', loadSystemHealth);
  byId('settings-usage-refresh')?.addEventListener('click', loadUsageMetrics);
  byId('settings-backup-now')?.addEventListener('click', async ev => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    try {
      await apiPost('/api/creator/backups/run', {});
      await loadSystemHealth();
      alert('SQLite database backup created.');
    } finally {
      btn.disabled = false;
    }
  });

  byId('instagram-check')?.addEventListener('click', loadInstagramStatus);
  byId('instagram-refresh-insights')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    const statusText = byId('instagram-posts-status');
    if (statusText) statusText.textContent = 'Refreshing published post insights…';
    try {
      const res = await apiPost('/api/creator/instagram/refresh-insights', {});
      if (statusText) statusText.textContent = `Updated ${res.data.updated} posts${res.data.errors?.length ? ` · ${res.data.errors.join(' | ')}` : ''}.`;
      if (res.data.learnings) renderLearnings(res.data.learnings);
      await loadInstagramPosts();
    } catch (error) {
      if (statusText) statusText.textContent = `Insight refresh failed: ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });
  byId('create-instagram-prepare')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    const caption = byId('create-instagram-caption')?.value.trim() || '';
    const topic = byId('pipeline-topic-input')?.value.trim() || 'Creator Studio draft';
    const statusText = byId('create-instagram-status');
    if (!caption) {
      if (statusText) statusText.textContent = 'Generate content, then review the caption first.';
      return;
    }
    if (caption.length > 2200) {
      if (statusText) statusText.textContent = 'Instagram captions cannot exceed 2,200 characters.';
      return;
    }
    if (!window.confirm('Save this caption as a draft in Calendar? It will not publish. You must approve it and attach a generated clip before the separate Publish action is enabled.')) return;
    button.disabled = true;
    try {
      const res = await apiPost('/api/creator/calendar/from-create', { topic, caption });
      if (statusText) statusText.textContent = res.message;
      window.kilnNavigate?.('calendar');
      await loadCalendar();
    } catch (error) {
      if (statusText) statusText.textContent = `Could not save the calendar draft: ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });

  window.addEventListener('kiln-collection-updated', () => loadCollection());
  window.addEventListener('kiln-screen-change', event => {
    if (event.detail?.screen === 'collection') loadCollection();
    if (event.detail?.screen === 'clips') loadSavedClips();
  });

  apiGet('/api/creator/shorts/default-preset').then(res => {
    const p = res?.data?.preset || {};
    if (!Object.keys(p).length) return;
    if (p.template && byId('creator-video-template')) byId('creator-video-template').value = p.template;
    if (p.layout && byId('creator-video-layout')) byId('creator-video-layout').value = p.layout;
    if (p.filter_preset && byId('creator-video-filter')) byId('creator-video-filter').value = p.filter_preset;
    if (p.speed != null && byId('creator-video-speed')) {
      const speedVal = Number(p.speed) === 1 ? '1.0' : String(p.speed);
      const speedEl = byId('creator-video-speed');
      if ([...speedEl.options].some(o => o.value === speedVal)) speedEl.value = speedVal;
    }
    if (p.caption_style && byId('creator-video-captions')) byId('creator-video-captions').value = p.caption_style;
    if (p.caption_color && byId('creator-video-caption-color')) byId('creator-video-caption-color').value = p.caption_color;
    if (p.caption_position && byId('creator-video-caption-pos')) byId('creator-video-caption-pos').value = p.caption_position;
    if (p.caption_y_pct != null && byId('creator-video-caption-y')) {
      byId('creator-video-caption-y').value = String(p.caption_y_pct);
      if (byId('creator-video-caption-y-label')) byId('creator-video-caption-y-label').textContent = `${p.caption_y_pct}%`;
    }
    if (p.page_handle && byId('creator-video-handle')) byId('creator-video-handle').value = p.page_handle;
    paintMainCaptionCards();
    paintMainColorSwatches();
    updateClipsLiveMockup();
  }).catch(() => {});

  loadProviders();
  loadVoiceFinderVoices().catch(() => {});

  // ======================================================================
  // FACELESS SCRIPT -> 9:16 REEL STUDIO & 1-CLICK RESEARCH REELS (v3)
  // ======================================================================
  let selectedBgPreset = 'neon_flow';
  let bgCatalogLoaded = false;

  const paintBgPresetCards = () => {
    document.querySelectorAll('#fl-bg-grid [data-bg-id]').forEach(btn => {
      const active = btn.dataset.bgId === selectedBgPreset;
      btn.classList.toggle('ring-2', active);
      btn.classList.toggle('ring-forge', active);
      btn.classList.toggle('border-forge', active);
    });
  };

  const loadFacelessBackgrounds = async () => {
    const grid = byId('fl-bg-grid');
    if (!grid || bgCatalogLoaded) return;
    try {
      const res = await apiGet('/api/creator/shorts/backgrounds');
      const bgs = res.data?.backgrounds || [];
      grid.replaceChildren();
      bgs.forEach(bg => {
        const card = document.createElement('button');
        card.type = 'button';
        card.dataset.bgId = bg.id;
        card.title = `${bg.name} (${bg.mood})`;
        card.className = 'border-2 border-ink bg-white p-1 text-left transition hover:border-forge flex flex-col gap-1';
        const thumbSrc = bg.thumbnail_url ? `${API_URL}${bg.thumbnail_url}` : '';
        card.innerHTML = thumbSrc
          ? `<img src="${safe(thumbSrc)}" alt="${safe(bg.name)}" class="w-full h-14 object-cover border border-ink/30" /><span class="text-[9px] font-black leading-tight truncate">${safe(bg.name)}</span>`
          : `<div class="w-full h-14 border border-ink/30" style="background:${safe(bg.colors?.[1] || '#1E293B')}"></div><span class="text-[9px] font-black leading-tight truncate">${safe(bg.name)}</span>`;
        card.addEventListener('click', () => {
          selectedBgPreset = bg.id;
          paintBgPresetCards();
        });
        grid.append(card);
      });
      bgCatalogLoaded = true;
      paintBgPresetCards();
    } catch {
      // Leave grid empty silently if offline
    }
  };

  const refreshCarouselSelect = async () => {
    const sel = byId('fl-carousel-asset');
    if (!sel) return;
    try {
      const res = await apiGet('/api/creator/collection?kind=carousel&limit=20');
      const items = res.data?.assets || [];
      sel.replaceChildren();
      if (!items.length) {
        const opt = document.createElement('option');
        opt.value = '';
        opt.textContent = 'No saved carousel decks in Vault yet';
        sel.append(opt);
        return;
      }
      items.forEach(a => {
        const opt = document.createElement('option');
        opt.value = a.id;
        opt.textContent = `${a.title} (${(a.files || []).length} slides)`;
        sel.append(opt);
      });
    } catch {}
  };

  const updateFacelessEstimate = async () => {
    const badge = byId('fl-estimate');
    const txt = byId('fl-script')?.value || '';
    const spd = Number(byId('fl-speed')?.value || 1.0);
    if (!badge) return;
    const wordsLocal = txt.replace(/\[[^\]]+\]/g, ' ').trim().split(/\s+/).filter(Boolean).length;
    const estLocal = (wordsLocal / (2.5 * spd)).toFixed(1);
    badge.textContent = `${wordsLocal} words · ~${estLocal}s${wordsLocal > 150 ? ' (long)' : ''}`;
    badge.className = `text-[11px] font-black border border-ink px-2 py-0.5 ${wordsLocal > 220 ? 'bg-dangerSoft text-danger' : wordsLocal > 150 ? 'bg-amberSoft text-ink' : 'bg-paper text-ink'}`;
    try {
      const res = await apiGet(`/api/creator/shorts/faceless-estimate?text=${encodeURIComponent(txt)}&speed=${spd}`);
      const d = res.data || {};
      if (typeof d.words === 'number') {
        badge.textContent = `${d.words} words · ~${d.estimated_seconds}s${d.over_150_words ? ' (trim <150w ideal)' : ''}`;
      }
    } catch {}
  };

  let estimateTimer = null;
  byId('fl-script')?.addEventListener('input', () => {
    clearTimeout(estimateTimer);
    estimateTimer = setTimeout(updateFacelessEstimate, 220);
  });
  byId('fl-speed')?.addEventListener('change', updateFacelessEstimate);
  byId('fl-caption-y')?.addEventListener('input', e => {
    if (byId('fl-caption-y-val')) byId('fl-caption-y-val').textContent = `${e.target.value}%`;
  });

  const ANIM_MODES = new Set([
    'ember_brief_host', 'ember_brief',
    'flat_vector', 'stick_figure', 'corkboard_pin', 'dark_bento_chibi', 'paper_doodle', 'cozy_dialogue', 'brick_world',
  ]);
  const EMBER_MODES = new Set(['ember_brief_host', 'ember_brief']);
  const STYLE_PALETTES = {
    ember_brief_host: { bg: '#120e0c', fg: '#fff4e6', hero: 'Ember Hoodie Host' },
    ember_brief: { bg: '#120e0c', fg: '#fff4e6', hero: 'Kinetic Data (No Host)' },
    cozy_dialogue: { bg: '#cf893e', fg: '#14261b', hero: 'Warm Storybook Hero' },
    dark_bento_chibi: { bg: '#0c0806', fg: '#fff4e6', hero: 'Obsidian Glow Hero' },
    corkboard_pin: { bg: '#6c4829', fg: '#fdfbf7', hero: 'Detective Corkboard' },
    paper_doodle: { bg: '#f4efe8', fg: '#18181b', hero: 'Inked Sketch Hero' },
    brick_world: { bg: '#1e40af', fg: '#ffffff', hero: 'Modular Brick Hero' },
    flat_vector: { bg: '#8fab7c', fg: '#14261b', hero: 'Vector Studio Hero' },
    stick_figure: { bg: '#b4dffb', fg: '#16171c', hero: 'Stick Ink Hero' },
    ambient_loop: { bg: '#0f172a', fg: '#ffffff', hero: '9:16 Motion Loop' },
    ambient_gradient: { bg: '#1e2952', fg: '#ffffff', hero: 'Smooth Gradient' },
    uploaded_broll: { bg: '#18181b', fg: '#ffffff', hero: 'Uploaded B-Roll' },
    carousel_slides: { bg: '#1f2937', fg: '#ffffff', hero: 'Carousel Slides' },
  };

  const syncStageMockup = () => {
    const mode = byId('fl-bg-mode')?.value || 'ambient_loop';
    const pal = STYLE_PALETTES[mode] || STYLE_PALETTES.ambient_loop;
    const mock = byId('fl-stage-mockup');
    if (mock) {
      mock.style.background = pal.bg;
      mock.style.color = pal.fg;
    }
    const selOpt = byId('fl-bg-mode')?.selectedOptions?.[0];
    const modeLabel = selOpt ? selOpt.textContent.trim() : mode;
    if (byId('fl-stage-badge')) byId('fl-stage-badge').textContent = modeLabel;

    document.querySelectorAll('.fl-style-card').forEach(card => {
      const active = card.dataset.mode === mode;
      card.classList.toggle('ring-2', active);
      card.classList.toggle('ring-forge', active);
      card.classList.toggle('bg-amberSoft', active && !EMBER_MODES.has(card.dataset.mode));
      card.classList.toggle('shadow-xs', active);
    });

    if (byId('fl-mock-handle')) byId('fl-mock-handle').textContent = byId('fl-handle')?.value.trim() || '@kilnstudio';
    if (byId('fl-mock-title')) byId('fl-mock-title').textContent = (byId('fl-title')?.value.trim() || 'HOOK TITLE').toUpperCase();
    const charSel = byId('fl-anim-character');
    const heroLabel = mode === 'ember_brief'
      ? 'NO HOST · KINETIC'
      : mode === 'ember_brief_host'
        ? 'EMBER HOST'
        : ANIM_MODES.has(mode)
          ? (charSel?.selectedOptions?.[0]?.textContent.split('(')[0].trim() || pal.hero)
          : pal.hero;
    if (byId('fl-mock-hero')) {
      byId('fl-mock-hero').textContent = heroLabel;
      byId('fl-mock-hero').classList.toggle('opacity-70', mode === 'ember_brief');
    }

    const yVal = Number(byId('fl-caption-y')?.value || 67);
    const capStyle = byId('fl-caption-style')?.value || 'pop_highlight';
    const capBar = byId('fl-mock-caption');
    if (capBar) {
      capBar.classList.toggle('hidden', capStyle === 'none');
      capBar.style.top = `${Math.max(18, Math.min(82, yVal))}%`;
      capBar.style.color = byId('fl-caption-color')?.value || '#FFD400';
    }
    const voiceLabel = byId('fl-voice')?.selectedOptions?.[0]?.textContent.split('·')[0].trim() || 'Kokoro';
    if (byId('fl-mock-summary')) {
      byId('fl-mock-summary').textContent = `${modeLabel} · ${voiceLabel} · Captions ${yVal}%`;
    }
  };

  const syncFacelessBgPanels = () => {
    const mode = byId('fl-bg-mode')?.value || 'ambient_loop';
    byId('fl-bg-loop-panel')?.classList.toggle('hidden', mode !== 'ambient_loop');
    byId('fl-bg-broll-panel')?.classList.toggle('hidden', mode !== 'uploaded_broll');
    byId('fl-bg-carousel-panel')?.classList.toggle('hidden', mode !== 'carousel_slides');
    byId('fl-bg-anim-panel')?.classList.toggle('hidden', !ANIM_MODES.has(mode));
    byId('fl-anim-character-wrap')?.classList.toggle('hidden', EMBER_MODES.has(mode));
    byId('fl-ember-note')?.classList.toggle('hidden', !EMBER_MODES.has(mode));
    if (mode === 'carousel_slides') refreshCarouselSelect();
    syncStageMockup();
  };
  byId('fl-bg-mode')?.addEventListener('change', () => {
    const mode = byId('fl-bg-mode')?.value || 'ambient_loop';
    if (ANIM_MODES.has(mode) && Number(byId('fl-caption-y')?.value || 67) === 67) {
      const targetY = EMBER_MODES.has(mode) ? 83 : 81;
      if (byId('fl-caption-y')) byId('fl-caption-y').value = String(targetY);
      if (byId('fl-caption-y-val')) byId('fl-caption-y-val').textContent = `${targetY}%`;
    }
    syncFacelessBgPanels();
  });

  document.querySelectorAll('.fl-style-card').forEach(btn => btn.addEventListener('click', () => {
    const sel = byId('fl-bg-mode');
    if (!sel || !btn.dataset.mode) return;
    sel.value = btn.dataset.mode;
    sel.dispatchEvent(new Event('change'));
  }));

  document.querySelectorAll('.fl-y-preset').forEach(btn => btn.addEventListener('click', () => {
    const y = btn.dataset.y;
    if (!y || !byId('fl-caption-y')) return;
    byId('fl-caption-y').value = y;
    if (byId('fl-caption-y-val')) byId('fl-caption-y-val').textContent = `${y}%`;
    syncStageMockup();
  }));

  document.querySelectorAll('.fl-tag-chip').forEach(chip => chip.addEventListener('click', () => {
    const ta = byId('fl-script');
    if (!ta) return;
    const tag = chip.dataset.tag || '';
    const pos = ta.selectionStart ?? ta.value.length;
    ta.value = `${ta.value.slice(0, pos)}${pos > 0 && !ta.value.slice(0, pos).endsWith(' ') ? ' ' : ''}${tag} ${ta.value.slice(pos)}`;
    ta.focus();
    updateFacelessEstimate();
  }));

  ['fl-title', 'fl-handle', 'fl-voice', 'fl-caption-style', 'fl-caption-color', 'fl-caption-y', 'fl-anim-character', 'fl-anim-accent'].forEach(id => {
    byId(id)?.addEventListener('input', syncStageMockup);
    byId(id)?.addEventListener('change', syncStageMockup);
  });

  const trackFacelessJob = async (jobId) => {
    const wrap = byId('fl-progress-wrap');
    const fill = byId('fl-progress-fill');
    const label = byId('fl-progress-label');
    const resWrap = byId('fl-result-wrap');
    const errEl = byId('fl-error');
    wrap?.classList.remove('hidden');
    resWrap?.classList.add('hidden');
    errEl?.classList.add('hidden');
    if (fill) fill.style.width = '10%';
    if (label) label.textContent = '[TTS] Queued…';

    const finishWithJob = async (job) => {
      if (!job) return;
      if (job.status === 'failed') {
        if (errEl) {
          errEl.textContent = job.error || job.message || 'Faceless Reel generation failed.';
          errEl.classList.remove('hidden');
        }
        return;
      }
      const clip = (job.clips || [])[0];
      if (clip && resWrap) {
        resWrap.replaceChildren();
        const calRes = await apiGet('/api/creator/calendar').catch(() => ({ data: { items: [] } }));
        resWrap.append(renderClipCard(clip, calRes.data?.items || []));
        resWrap.classList.remove('hidden');
      }
      loadSavedClips().catch(() => {});
    };

    let job = null;
    let transientFailures = 0;
    const startedAt = Date.now();
    while (Date.now() - startedAt < 15 * 60 * 1000) {
      await new Promise(resolve => setTimeout(resolve, 900));
      try {
        const update = await apiGet(`/api/creator/shorts/jobs/${encodeURIComponent(jobId)}`);
        job = update.data;
        transientFailures = 0;
        const pct = Math.max(5, Math.min(100, Number(job.progress) || 0));
        if (fill) fill.style.width = `${pct}%`;
        if (label) label.textContent = job.message || `${job.phase || 'working'} · ${pct}%`;
        if (['completed', 'done', 'failed'].includes(job.status)) break;
      } catch (err) {
        transientFailures += 1;
        if (transientFailures >= 6) {
          throw new Error(`Lost connection checking Faceless Reel job: ${err.message}`);
        }
      }
    }
    if (!job || !['completed', 'done', 'failed'].includes(job.status)) {
      throw new Error('Faceless Reel job timed out while rendering.');
    }
    if (fill) fill.style.width = '100%';
    await finishWithJob(job);
  };

  const openFacelessReelModal = (opts = {}) => {
    const modal = byId('faceless-reel-modal');
    if (!modal) return;
    if (opts.title !== undefined && byId('fl-title')) byId('fl-title').value = opts.title;
    if (opts.script_text !== undefined && byId('fl-script')) byId('fl-script').value = opts.script_text;
    if (opts.voice_id && byId('fl-voice')) byId('fl-voice').value = opts.voice_id;
    if (opts.speed && byId('fl-speed')) byId('fl-speed').value = String(opts.speed);
    if (opts.caption_style && byId('fl-caption-style')) byId('fl-caption-style').value = opts.caption_style;
    if (opts.caption_color && byId('fl-caption-color')) byId('fl-caption-color').value = opts.caption_color;
    if (opts.caption_y_pct && byId('fl-caption-y')) {
      byId('fl-caption-y').value = String(opts.caption_y_pct);
      if (byId('fl-caption-y-val')) byId('fl-caption-y-val').textContent = `${opts.caption_y_pct}%`;
    }
    if (opts.page_handle !== undefined && byId('fl-handle')) byId('fl-handle').value = opts.page_handle;
    else if (byId('fl-handle') && !byId('fl-handle').value && byId('creator-video-handle')?.value) {
      byId('fl-handle').value = byId('creator-video-handle').value;
    }
    if (opts.background_mode && byId('fl-bg-mode')) byId('fl-bg-mode').value = opts.background_mode;
    if (opts.background_preset) selectedBgPreset = opts.background_preset;
    byId('fl-error')?.classList.add('hidden');
    byId('fl-lint-report')?.classList.add('hidden');
    if (!opts.keepProgress) {
      byId('fl-progress-wrap')?.classList.add('hidden');
      byId('fl-result-wrap')?.classList.add('hidden');
    }
    modal.classList.remove('hidden');
    loadFacelessBackgrounds().then(paintBgPresetCards);
    syncFacelessBgPanels();
    updateFacelessEstimate();
  };

  const closeFacelessReelModal = () => {
    byId('faceless-reel-modal')?.classList.add('hidden');
  };
  byId('fl-close-btn')?.addEventListener('click', closeFacelessReelModal);
  byId('fl-cancel-btn')?.addEventListener('click', closeFacelessReelModal);

  byId('vf-faceless-reel-btn')?.addEventListener('click', () => {
    openFacelessReelModal({
      script_text: byId('vf-tts-text')?.value.trim() || '',
      voice_id: byId('vf-voice-select')?.value || 'bernard',
      speed: Number(byId('vf-tts-speed')?.value || 1.0),
    });
  });

  byId('creator-open-faceless-btn')?.addEventListener('click', () => {
    openFacelessReelModal();
  });

  byId('fl-lint-btn')?.addEventListener('click', async () => {
    const scriptText = byId('fl-script')?.value.trim() || '';
    const box = byId('fl-lint-report');
    const errEl = byId('fl-error');
    if (!scriptText) {
      if (errEl) { errEl.textContent = 'Enter a script first to run hook & pacing check.'; errEl.classList.remove('hidden'); }
      return;
    }
    errEl?.classList.add('hidden');
    if (box) {
      box.textContent = 'Analyzing 165 WPM beats & hook quality…';
      box.classList.remove('hidden');
    }
    try {
      const res = await apiPost('/api/creator/skills/lint-reel', { script_text: scriptText, target_seconds: 30 });
      const pacing = res.data?.pacing || {};
      const hook = pacing.hook_score || {};
      const slop = res.data?.slop || {};
      const warns = [...(pacing.warnings || []), ...(slop.flags || []), ...(hook.dealbreakers || [])];
      if (box) {
        box.replaceChildren();
        const head = document.createElement('div');
        head.className = 'font-black flex flex-wrap gap-3';
        head.textContent = `Hook: ${hook.score ?? 0}/100 (${hook.grade || 'N/A'}) · Beats: ${(pacing.beats || []).length} (~${pacing.est_seconds ?? 0}s) · Human Score: ${slop.human_score ?? 100}/100`;
        box.append(head);
        if (warns.length) {
          const ul = document.createElement('ul');
          ul.className = 'list-disc pl-4 text-[11px] font-bold text-ink space-y-0.5';
          for (const w of warns.slice(0, 4)) {
            const li = document.createElement('li');
            li.textContent = w;
            ul.append(li);
          }
          box.append(ul);
        } else {
          const ok = document.createElement('p');
          ok.className = 'text-[11px] font-bold text-success';
          ok.textContent = 'Clean pacing, strong opening tension, zero AI slop tells detected.';
          box.append(ok);
        }
      }
    } catch (err) {
      if (box) box.textContent = `Lint check error: ${err.message}`;
    }
  });

  byId('fl-render-btn')?.addEventListener('click', async event => {
    const btn = event.currentTarget;
    const scriptText = byId('fl-script')?.value.trim() || '';
    const errEl = byId('fl-error');
    if (!scriptText) {
      if (errEl) { errEl.textContent = 'Enter a script first.'; errEl.classList.remove('hidden'); }
      byId('fl-script')?.focus();
      return;
    }
    const mode = byId('fl-bg-mode')?.value || 'ambient_loop';
    const brollInput = byId('fl-broll-file');
    if (mode === 'uploaded_broll' && !brollInput?.files?.[0]) {
      if (errEl) { errEl.textContent = 'Upload a silent B-roll video file first.'; errEl.classList.remove('hidden'); }
      brollInput?.focus();
      return;
    }
    const wordsCount = scriptText.replace(/\[[^\]]+\]/g, ' ').trim().split(/\s+/).filter(Boolean).length;
    const allowLong = wordsCount > 220;

    btn.disabled = true;
    const orig = btn.textContent;
    btn.textContent = 'Rendering…';
    errEl?.classList.add('hidden');
    try {
      let queued;
      if (mode === 'uploaded_broll' && brollInput?.files?.[0]) {
        const fd = new FormData();
        fd.append('script_text', scriptText);
        fd.append('title', byId('fl-title')?.value.trim() || 'Faceless Reel');
        fd.append('voice_id', byId('fl-voice')?.value || 'bernard');
        fd.append('speed', byId('fl-speed')?.value || '1.0');
        fd.append('caption_style', byId('fl-caption-style')?.value || 'pop_highlight');
        fd.append('caption_color', byId('fl-caption-color')?.value || '#FFD400');
        fd.append('caption_y_pct', byId('fl-caption-y')?.value || '67');
        fd.append('page_handle', byId('fl-handle')?.value.trim() || '');
        fd.append('background_mode', mode);
        fd.append('renderer', byId('fl-renderer')?.value || 'ffmpeg');
        fd.append('allow_long', String(allowLong));
        fd.append('background_file', brollInput.files[0]);
        queued = await apiFetch('/api/creator/shorts/faceless-reel', { method: 'POST', body: fd });
      } else {
        queued = await apiPost('/api/creator/shorts/faceless-reel', {
          script_text: scriptText,
          title: byId('fl-title')?.value.trim() || 'Faceless Reel',
          voice_id: byId('fl-voice')?.value || 'bernard',
          speed: Number(byId('fl-speed')?.value || 1.0),
          caption_style: byId('fl-caption-style')?.value || 'pop_highlight',
          caption_color: byId('fl-caption-color')?.value || '#FFD400',
          caption_y_pct: Number(byId('fl-caption-y')?.value || 67),
          page_handle: byId('fl-handle')?.value.trim() || '',
          background_mode: mode,
          background_preset: selectedBgPreset,
          carousel_asset_id: byId('fl-carousel-asset')?.value || '',
          anim_sfx: Boolean(byId('fl-anim-sfx')?.checked ?? true),
          anim_music: Boolean(byId('fl-anim-music')?.checked ?? false),
          character_preset: byId('fl-anim-character')?.value || 'auto',
          character_accent: byId('fl-anim-accent')?.value || '#ff5b22',
          renderer: byId('fl-renderer')?.value || 'ffmpeg',
          allow_long: allowLong,
        });
      }
      const jobId = queued.data?.job_id;
      if (!jobId) throw new Error('Backend did not return a Faceless job ID.');
      await trackFacelessJob(jobId);
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      }
    } finally {
      btn.disabled = false;
      btn.textContent = orig;
    }
  });

  window.kilnOpenFacelessReel = openFacelessReelModal;
  window.kilnStartResearchReel = async (payload = {}) => {
    openFacelessReelModal({
      title: payload.title || 'Verified 60s Reel',
      script_text: 'Distilling 45-60s narration script from research sources…',
      keepProgress: true,
    });
    const wrap = byId('fl-progress-wrap');
    const fill = byId('fl-progress-fill');
    const label = byId('fl-progress-label');
    const errEl = byId('fl-error');
    wrap?.classList.remove('hidden');
    if (fill) fill.style.width = '5%';
    if (label) label.textContent = '[Script] Distilling verified research into 60s spoken script…';
    try {
      const res = await apiPost('/api/creator/shorts/from-research', {
        source_type: payload.source_type || 'pdf',
        title: payload.title || '',
        summary_text: payload.summary_text || '',
        document_filename: payload.document_filename || '',
        claims: payload.claims || [],
        voice_id: byId('fl-voice')?.value || 'bernard',
        background_preset: selectedBgPreset || 'neon_flow',
        page_handle: byId('fl-handle')?.value.trim() || byId('creator-video-handle')?.value.trim() || '',
      });
      if (byId('fl-script') && res.data?.script_text) {
        byId('fl-script').value = res.data.script_text;
        updateFacelessEstimate();
      }
      if (res.data?.job_id) {
        await trackFacelessJob(res.data.job_id);
      }
    } catch (err) {
      if (errEl) {
        errEl.textContent = `Research Reel failed: ${err.message}`;
        errEl.classList.remove('hidden');
      }
    }
  };
  loadSystemHealth().catch(() => {});
  loadUsageMetrics().catch(() => {});
  loadSeriesTemplates().catch(() => {});
  apiGet('/api/creator/instagram/learnings').then(r => renderLearnings(r?.data?.learnings)).catch(() => {});
  loadInstagramPosts().catch(() => {});
  loadCollection().catch(() => {});
  loadSavedClips().catch(() => {});
  loadToday().catch(error => { todayTrends.textContent = `Today could not load: ${error.message}`; });
  loadIdeas().catch(error => { ideasList.textContent = `Idea bank unavailable: ${error.message}`; });
  loadCalendar().catch(error => { calendarList.textContent = `Calendar unavailable: ${error.message}`; });
  loadCompetitors().catch(error => { competitorsList.textContent = error.message; });
  loadGaps().catch(error => { gapsList.textContent = error.message; });
}
