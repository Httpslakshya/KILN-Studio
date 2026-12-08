/**
 * KILN Studio - Carousel Forge Controller
 * Handles live preview, scale transformation, slide deck navigation,
 * template theme switching, aspect ratio toggling, and 1080px high-res PNG export.
 */

import html2canvas from 'html2canvas';
import * as htmlToImage from 'html-to-image';
import JSZip from 'jszip';
import { apiFetch, apiPost } from './api.js';
import { 
  CANVAS_SIZES, 
  TEMPLATE_THEMES, 
  DEFAULT_SLIDES, 
  PRESET_DECKS,
  renderSlideHTML 
} from './carousel_templates.js';

// Application State
const state = {
  activeTheme: 'kiln_neobrutalist',
  aspectRatio: 'portrait', // 'portrait' (1080x1350) | 'square' (1080x1080)
  currentSlideIndex: 0,
  slides: JSON.parse(JSON.stringify(DEFAULT_SLIDES)),
  authorHandle: '@kilnstudio',
  zoomMode: 'fit', // 'fit' | 0.35 | 0.5 | 0.75 | 1
  isExporting: false
};

// DOM References
let canvasWrapper = null;
let slideNode = null;
let slideDeckStrip = null;
let currentSlideCounter = null;
let previewScaleFactor = 0.45;

/**
 * Initialize Carousel Forge
 */
export function initCarouselForge() {
  canvasWrapper = document.getElementById('carousel-canvas-wrapper');
  slideNode = document.getElementById('active-slide-canvas');
  slideDeckStrip = document.getElementById('slide-deck-strip');
  currentSlideCounter = document.getElementById('current-slide-counter');

  // Check if content was transferred from Autonomous Creator Studio
  loadTransferredStudioContent();

  // Bind all interactive elements
  bindThemePickers();
  bindThemeFilters();
  bindAspectRatioToggles();
  bindSlideNavigation();
  bindContentEditor();
  bindExportActions();
  bindPresetSelectors();

  // Setup dynamic resize observer for preview container
  setupPreviewScaler();

  // Initial render
  renderDeckStrip();
  renderActiveSlide();
  updateEditorFields();
}

/**
 * Loads content transferred from Creator Studio (via sessionStorage)
 */
function loadTransferredStudioContent() {
  try {
    const rawData = sessionStorage.getItem('kiln_carousel_export_data');
    if (!rawData) return;
    const data = JSON.parse(rawData);

    if (data.slides && Array.isArray(data.slides) && data.slides.length > 0) {
      state.slides = data.slides.map((s, idx) => {
        let cleanBody = '';
        if (Array.isArray(s.body)) {
          cleanBody = s.body.join('\n\n');
        } else if (typeof s.body === 'string') {
          cleanBody = s.body.replace(/\.,\s*/g, '.\n\n').replace(/!,\s*/g, '!\n\n').replace(/\?,\s*/g, '?\n\n');
        } else {
          cleanBody = String(s.body || '');
        }

        return {
          id: `slide-${idx + 1}`,
          type: s.type || (idx === 0 ? 'hook' : (idx === data.slides.length - 1 ? 'cta' : 'step')),
          badge: s.badge || (idx === 0 ? 'VERIFIED TAKEAWAY' : `STEP 0${idx + 1}`),
          headline: s.headline || 'Verified Research Finding',
          highlight_word: s.highlight_word || '',
          body: cleanBody,
          tag: s.source_tag || 'kiln studio',
          source: s.source_tag || 'verified sources',
          stepNumber: String(idx + 1).padStart(2, '0')
        };
      });
      showToast(`Loaded ${state.slides.length} slides from Creator Studio!`);
    }

    if (data.topic) {
      const topicEl = document.getElementById('deck-topic-title');
      if (topicEl) topicEl.textContent = data.topic;
    }

    if (data.theme && TEMPLATE_THEMES[data.theme]) {
      state.activeTheme = data.theme;
      document.querySelectorAll('[data-theme-id]').forEach(card => {
        if (card.getAttribute('data-theme-id') === data.theme) {
          card.classList.add('ring-2', 'ring-forge', 'active-template');
        } else {
          card.classList.remove('ring-2', 'ring-forge', 'active-template', 'active-theme');
        }
      });
    }

    if (data.aspectRatio && CANVAS_SIZES[data.aspectRatio]) {
      state.aspectRatio = data.aspectRatio;
    }

    if (data.authorHandle) {
      state.authorHandle = data.authorHandle;
    }
  } catch (err) {
    console.warn('Failed to parse transferred carousel data:', err);
  }
}

/**
 * Dynamically computes preview scale so 1080px canvas fits neatly on any screen
 */
function setupPreviewScaler() {
  const container = document.getElementById('preview-viewport-container');
  if (!container) return;

  const updateScale = () => {
    const targetSize = CANVAS_SIZES[state.aspectRatio];
    // Subtract only minimal border + shadow margin (14px) so canvas hugs the container vertically
    const availableW = Math.max(container.clientWidth - 16, 100);
    const availableH = Math.max(container.clientHeight - 16, 100);

    if (state.zoomMode === 'fit') {
      const scaleW = availableW / targetSize.width;
      const scaleH = availableH / targetSize.height;
      // Exact fit scaling eliminates blank space above and below the card
      previewScaleFactor = Math.min(scaleW, scaleH);
    } else {
      previewScaleFactor = parseFloat(state.zoomMode) || 0.45;
    }

    // Apply scale to wrapper
    if (canvasWrapper) {
      canvasWrapper.style.width = `${Math.round(targetSize.width * previewScaleFactor)}px`;
      canvasWrapper.style.height = `${Math.round(targetSize.height * previewScaleFactor)}px`;
    }
    if (slideNode) {
      slideNode.style.transform = `scale(${previewScaleFactor})`;
      slideNode.style.transformOrigin = 'top left';
    }

    const zoomLabel = document.getElementById('zoom-percentage-label');
    if (zoomLabel) zoomLabel.textContent = `${Math.round(previewScaleFactor * 100)}%`;
  };

  window.addEventListener('resize', updateScale);
  if (window.ResizeObserver) {
    const ro = new ResizeObserver(() => updateScale());
    ro.observe(container);
  }
  setTimeout(updateScale, 30);
  setTimeout(updateScale, 150);
}

/**
 * Renders the active slide inside the 1080px canvas node
 */
function renderActiveSlide() {
  if (!slideNode) return;
  const currentSlide = state.slides[state.currentSlideIndex] || state.slides[0];
  const targetSize = CANVAS_SIZES[state.aspectRatio];

  // Force exact pixel dimensions on container
  slideNode.style.width = `${targetSize.width}px`;
  slideNode.style.height = `${targetSize.height}px`;

  // Generate HTML from template engine
  const slideHtml = renderSlideHTML(currentSlide, state.activeTheme, {
    aspectRatio: state.aspectRatio,
    currentIndex: state.currentSlideIndex,
    totalCount: state.slides.length,
    handle: state.authorHandle
  });

  slideNode.innerHTML = slideHtml;

  // Update header indicators
  if (currentSlideCounter) {
    currentSlideCounter.textContent = `Slide ${state.currentSlideIndex + 1} of ${state.slides.length}`;
  }

  // Highlight active thumbnail in deck strip
  document.querySelectorAll('.deck-thumb-btn').forEach((btn, idx) => {
    if (idx === state.currentSlideIndex) {
      btn.classList.add('border-forge', 'ring-2', 'ring-forge');
      btn.classList.remove('border-ink');
    } else {
      btn.classList.remove('border-forge', 'ring-2', 'ring-forge');
      btn.classList.add('border-ink');
    }
  });
}

/**
 * Renders the slide navigator deck strip
 */
function renderDeckStrip() {
  if (!slideDeckStrip) return;
  slideDeckStrip.innerHTML = '';

  state.slides.forEach((slide, idx) => {
    const thumbBtn = document.createElement('button');
    const isActive = idx === state.currentSlideIndex;
    thumbBtn.className = `deck-thumb-btn press p-1.5 border-2 ${isActive ? 'border-forge ring-2 ring-forge bg-card' : 'border-ink bg-paper'} shadow-xs flex flex-col justify-between text-left shrink-0 transition w-24 h-14 relative`;
    thumbBtn.innerHTML = `
      <div class="flex items-center justify-between w-full leading-none">
        <span class="text-[8px] font-black uppercase px-1 py-0.5 bg-ink text-white rounded-xs">
          0${idx + 1}
        </span>
        <span class="text-[8px] font-bold text-muted uppercase truncate max-w-[50px]">
          ${escapeHtml(slide.type)}
        </span>
      </div>
      <div class="text-[9px] font-black text-ink line-clamp-1 leading-tight mt-0.5">
        ${escapeHtml(slide.headline)}
      </div>
    `;

    thumbBtn.addEventListener('click', () => {
      state.currentSlideIndex = idx;
      renderActiveSlide();
      updateEditorFields();
    });

    slideDeckStrip.appendChild(thumbBtn);
  });
}

/**
 * Binds theme selection cards
 */
function bindThemePickers() {
  document.querySelectorAll('[data-theme-id]').forEach(card => {
    card.addEventListener('click', (e) => {
      // If user clicked the preset deck button inside, let preset deck handler handle it
      if (e.target.closest('.preset-deck-btn')) return;
      
      const themeId = card.getAttribute('data-theme-id');
      if (themeId && TEMPLATE_THEMES[themeId]) {
        state.activeTheme = themeId;
        document.querySelectorAll('[data-theme-id]').forEach(b => {
          b.classList.remove('ring-2', 'ring-forge', 'active-template', 'active-theme');
        });
        card.classList.add('ring-2', 'ring-forge', 'active-template');
        renderActiveSlide();
        showToast(`Applied ${TEMPLATE_THEMES[themeId].name}`);
      }
    });
  });
}

function bindThemeFilters() {
  const btns = document.querySelectorAll('.theme-filter-btn');
  if (!btns.length) return;
  btns.forEach(btn => {
    btn.addEventListener('click', () => {
      const group = btn.getAttribute('data-theme-filter') || 'all';
      btns.forEach(b => {
        b.classList.toggle('bg-ink', b === btn);
        b.classList.toggle('text-white', b === btn);
        b.classList.toggle('bg-paper', b !== btn);
        b.classList.toggle('text-ink', b !== btn);
      });
      document.querySelectorAll('[data-theme-id]').forEach(card => {
        const cardGroup = card.getAttribute('data-theme-group') || 'classic11';
        const show = group === 'all' || cardGroup === group;
        card.classList.toggle('hidden', !show);
      });
    });
  });
}

/**
 * Binds aspect ratio toggle (1080x1350 vs 1080x1080)
 */
function bindAspectRatioToggles() {
  const togglePortrait = document.getElementById('ratio-toggle-portrait');
  const toggleSquare = document.getElementById('ratio-toggle-square');

  const setRatio = (ratio) => {
    state.aspectRatio = ratio;
    if (ratio === 'portrait') {
      togglePortrait?.classList.add('bg-forge', 'text-white');
      togglePortrait?.classList.remove('bg-card', 'text-ink');
      toggleSquare?.classList.remove('bg-forge', 'text-white');
      toggleSquare?.classList.add('bg-card', 'text-ink');
    } else {
      toggleSquare?.classList.add('bg-forge', 'text-white');
      toggleSquare?.classList.remove('bg-card', 'text-ink');
      togglePortrait?.classList.remove('bg-forge', 'text-white');
      togglePortrait?.classList.add('bg-card', 'text-ink');
    }
    setupPreviewScaler();
    renderActiveSlide();
    showToast(`Aspect ratio switched to ${CANVAS_SIZES[ratio].label}`);
  };

  if (state.aspectRatio === 'square') {
    toggleSquare?.classList.add('bg-forge', 'text-white');
    toggleSquare?.classList.remove('bg-card', 'text-ink');
    togglePortrait?.classList.remove('bg-forge', 'text-white');
    togglePortrait?.classList.add('bg-card', 'text-ink');
  }
  togglePortrait?.addEventListener('click', () => setRatio('portrait'));
  toggleSquare?.addEventListener('click', () => setRatio('square'));
}

/**
 * Slide Navigation (Prev, Next, Add, Delete)
 */
function bindSlideNavigation() {
  document.getElementById('prev-slide-btn')?.addEventListener('click', () => {
    if (state.currentSlideIndex > 0) {
      state.currentSlideIndex--;
      renderActiveSlide();
      updateEditorFields();
    }
  });

  document.getElementById('next-slide-btn')?.addEventListener('click', () => {
    if (state.currentSlideIndex < state.slides.length - 1) {
      state.currentSlideIndex++;
      renderActiveSlide();
      updateEditorFields();
    }
  });

  document.getElementById('add-slide-btn')?.addEventListener('click', () => {
    const newIdx = state.slides.length + 1;
    state.slides.push({
      id: `slide-${Date.now()}`,
      type: 'step',
      badge: `TAKEAWAY 0${newIdx}`,
      headline: 'New Verified Takeaway',
      highlight_word: '',
      body: 'Add your grounded insight, statistical corroboration, or step explanation here.',
      tag: 'kiln studio',
      source: 'primary sources',
      stepNumber: String(newIdx).padStart(2, '0')
    });
    state.currentSlideIndex = state.slides.length - 1;
    renderDeckStrip();
    renderActiveSlide();
    updateEditorFields();
    showToast('Added new slide to carousel deck');
  });

  document.getElementById('duplicate-slide-btn')?.addEventListener('click', () => {
    const current = state.slides[state.currentSlideIndex];
    const clone = JSON.parse(JSON.stringify(current));
    clone.id = `slide-${Date.now()}`;
    state.slides.splice(state.currentSlideIndex + 1, 0, clone);
    state.currentSlideIndex++;
    renderDeckStrip();
    renderActiveSlide();
    updateEditorFields();
    showToast('Duplicated current slide');
  });

  document.getElementById('delete-slide-btn')?.addEventListener('click', () => {
    if (state.slides.length <= 1) {
      showToast('Carousel deck must have at least 1 slide.');
      return;
    }
    state.slides.splice(state.currentSlideIndex, 1);
    if (state.currentSlideIndex >= state.slides.length) {
      state.currentSlideIndex = state.slides.length - 1;
    }
    renderDeckStrip();
    renderActiveSlide();
    updateEditorFields();
    showToast('Slide removed from deck');
  });
}

/**
 * Slide Content Editor Form Binding
 */
function bindContentEditor() {
  const headlineInput = document.getElementById('edit-headline-input');
  const badgeInput = document.getElementById('edit-badge-input');
  const highlightInput = document.getElementById('edit-highlight-input');
  const bodyInput = document.getElementById('edit-body-input');
  const typeSelect = document.getElementById('edit-type-select');
  const handleInput = document.getElementById('edit-handle-input');

  const onFieldChange = () => {
    const cur = state.slides[state.currentSlideIndex];
    if (!cur) return;

    if (headlineInput) cur.headline = headlineInput.value;
    if (badgeInput) cur.badge = badgeInput.value;
    if (highlightInput) cur.highlight_word = highlightInput.value;
    if (bodyInput) cur.body = bodyInput.value;
    if (typeSelect) cur.type = typeSelect.value;
    if (handleInput) state.authorHandle = handleInput.value.trim() || '@kilnstudio';

    renderActiveSlide();
    // Also update thumbnail text
    const activeThumb = document.querySelectorAll('.deck-thumb-btn')[state.currentSlideIndex];
    if (activeThumb) {
      const hEl = activeThumb.querySelector('.text-xs');
      if (hEl) hEl.textContent = cur.headline;
    }
  };

  [headlineInput, badgeInput, highlightInput, bodyInput, handleInput].forEach(el => {
    el?.addEventListener('input', onFieldChange);
  });
  typeSelect?.addEventListener('change', onFieldChange);
}

/**
 * Sync form inputs with active slide content
 */
function updateEditorFields() {
  const cur = state.slides[state.currentSlideIndex];
  if (!cur) return;

  const headlineInput = document.getElementById('edit-headline-input');
  const badgeInput = document.getElementById('edit-badge-input');
  const highlightInput = document.getElementById('edit-highlight-input');
  const bodyInput = document.getElementById('edit-body-input');
  const typeSelect = document.getElementById('edit-type-select');
  const handleInput = document.getElementById('edit-handle-input');

  if (headlineInput) headlineInput.value = cur.headline || '';
  if (badgeInput) badgeInput.value = cur.badge || '';
  if (highlightInput) highlightInput.value = cur.highlight_word || '';
  if (bodyInput) bodyInput.value = cur.body || '';
  if (typeSelect) typeSelect.value = cur.type || 'step';
  if (handleInput) handleInput.value = state.authorHandle || '@kilnstudio';
}

/**
 * High-Res 1080px Canvas Export Actions
 */
function bindExportActions() {
  // 1. Export Current Slide as PNG
  document.getElementById('export-slide-png-btn')?.addEventListener('click', async () => {
    await exportCurrentSlidePNG();
  });

  // 2. Export All Slides as ZIP
  document.getElementById('export-all-zip-btn')?.addEventListener('click', async () => {
    await exportAllSlidesZip();
  });

  // 3. Copy Slide to Clipboard
  document.getElementById('copy-slide-clipboard-btn')?.addEventListener('click', async () => {
    await copySlideToClipboard();
  });

  document.getElementById('post-carousel-instagram-btn')?.addEventListener('click', () => openCarouselActionModal('post'));
  document.getElementById('save-carousel-collection-btn')?.addEventListener('click', () => openCarouselActionModal('save'));
  bindCarouselActionModal();
}

function canvasToJpeg(canvas) {
  return new Promise((resolve, reject) => canvas.toBlob(blob => {
    if (blob) resolve(blob);
    else reject(new Error('Could not encode a carousel slide as JPEG.'));
  }, 'image/jpeg', 0.92));
}

async function buildCarouselFormData(topic, caption, includeMetadata = false, statusEl = null) {
  const form = new FormData();
  form.append('topic', topic);
  form.append('caption', caption);
  if (includeMetadata) {
    form.append('metadata_json', JSON.stringify({
      slides: state.slides,
      theme: state.activeTheme,
      aspect_ratio: state.aspectRatio,
      author_handle: state.authorHandle
    }));
  }
  for (let index = 0; index < state.slides.length; index += 1) {
    if (statusEl) statusEl.textContent = `Rendering slide ${index + 1} of ${state.slides.length}…`;
    const canvas = await captureSlideCanvas(state.slides[index], index);
    const blob = await canvasToJpeg(canvas);
    form.append('slides', blob, `slide-${String(index + 1).padStart(2, '0')}.jpg`);
  }
  return form;
}

async function openCarouselActionModal(mode = 'save') {
  if (state.slides.length < 2 || state.slides.length > 10) {
    showToast('Instagram carousel posts need 2–10 slides.');
    return;
  }
  if (state.isExporting) {
    showToast('Wait for the current export to finish, then try again.');
    return;
  }

  const modal = document.getElementById('carousel-action-modal');
  const titleEl = document.getElementById('carousel-action-title');
  const topicInput = document.getElementById('carousel-action-topic');
  const captionInput = document.getElementById('carousel-action-caption');
  const scheduleToggle = document.getElementById('carousel-schedule-toggle');
  const scheduleWrap = document.getElementById('carousel-schedule-dt-wrap');
  const scheduleDt = document.getElementById('carousel-schedule-datetime');
  const errEl = document.getElementById('carousel-action-error');
  const status = document.getElementById('carousel-instagram-status');

  const subject = (document.getElementById('deck-topic-title')?.textContent || state.slides[0]?.headline || 'Carousel').trim();
  const sourceText = state.slides.map(slide => `${slide.headline || ''}\n${slide.body || ''}`).join('\n\n').slice(0, 3000);

  if (errEl) { errEl.classList.add('hidden'); errEl.textContent = ''; }
  if (titleEl) titleEl.textContent = mode === 'post' ? 'Review & Post Carousel to Instagram' : 'Save Carousel to 7-Day Collection';
  if (topicInput) topicInput.value = subject;
  if (scheduleToggle) scheduleToggle.checked = false;
  if (scheduleWrap) scheduleWrap.classList.add('hidden');
  if (scheduleDt) {
    const tomorrow = new Date(Date.now() + 24 * 60 * 60 * 1000);
    tomorrow.setHours(10, 0, 0, 0);
    scheduleDt.value = new Date(tomorrow.getTime() - tomorrow.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    scheduleDt.min = new Date(Date.now() + 2 * 60000 - tomorrow.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  }
  if (captionInput) captionInput.value = 'Generating caption & hashtags…';
  modal?.classList.remove('hidden');

  try {
    const preview = await apiPost('/api/creator/instagram/caption-preview', { subject, source_text: sourceText });
    if (captionInput) captionInput.value = preview.data.caption;
  } catch (error) {
    if (captionInput) captionInput.value = `${subject}\n\n#kilnstudio`;
    if (status) status.textContent = `Caption preview fallback: ${error.message}`;
  }
}

function bindCarouselActionModal() {
  const modal = document.getElementById('carousel-action-modal');
  const closeModal = () => modal?.classList.add('hidden');
  document.getElementById('carousel-action-close')?.addEventListener('click', closeModal);
  document.getElementById('carousel-action-cancel')?.addEventListener('click', closeModal);

  const scheduleToggle = document.getElementById('carousel-schedule-toggle');
  const scheduleWrap = document.getElementById('carousel-schedule-dt-wrap');
  const saveBtn = document.getElementById('carousel-action-save-btn');
  scheduleToggle?.addEventListener('change', () => {
    scheduleWrap?.classList.toggle('hidden', !scheduleToggle.checked);
    if (saveBtn) saveBtn.textContent = scheduleToggle.checked ? 'Save & Confirm Schedule' : 'Save to Collection (7d)';
  });

  const showModalError = msg => {
    const errEl = document.getElementById('carousel-action-error');
    if (errEl) { errEl.textContent = msg; errEl.classList.remove('hidden'); }
  };

  saveBtn?.addEventListener('click', async () => {
    if (state.isExporting) return;
    const topic = document.getElementById('carousel-action-topic')?.value.trim() || 'Saved Carousel';
    const caption = document.getElementById('carousel-action-caption')?.value.trim() || '';
    const status = document.getElementById('carousel-instagram-status');
    const shouldSchedule = Boolean(scheduleToggle?.checked);
    const rawDt = document.getElementById('carousel-schedule-datetime')?.value || '';
    let scheduledDate = null;

    if (!caption || caption.length > 2200) {
      showModalError('Add a caption under 2,200 characters.');
      return;
    }
    if (shouldSchedule) {
      scheduledDate = new Date(rawDt);
      if (!rawDt || Number.isNaN(scheduledDate.getTime()) || scheduledDate.getTime() <= Date.now() + 30000) {
        showModalError('Choose a future date and time at least 1 minute from now.');
        return;
      }
    }

    state.isExporting = true;
    saveBtn.disabled = true;
    const orig = saveBtn.textContent;
    saveBtn.textContent = 'Rendering slides…';
    try {
      const form = await buildCarouselFormData(topic, caption, true, status);
      saveBtn.textContent = 'Saving locally…';
      const saved = await apiFetch('/api/creator/collection/carousel', { method: 'POST', body: form });
      const assetId = saved.data?.asset?.id;
      let msg = 'Saved to your 7-day Collection.';
      if (shouldSchedule && assetId) {
        saveBtn.textContent = 'Scheduling…';
        await apiPost(`/api/creator/collection/${encodeURIComponent(assetId)}/schedule`, {
          scheduled_at: scheduledDate.toISOString(),
          caption
        });
        msg = 'Saved to Collection and scheduled for Instagram autopost.';
      }
      if (status) {
        status.innerHTML = `${escapeHtml(msg)} <a href="/dashboard.html?tab=collection" class="underline text-forge ml-1">Open Profile & Collection</a>`;
      }
      closeModal();
      showToast(msg);
    } catch (error) {
      showModalError(error.message);
      if (status) status.textContent = `Save failed: ${error.message}`;
    } finally {
      state.isExporting = false;
      saveBtn.disabled = false;
      saveBtn.textContent = orig;
    }
  });

  const postBtn = document.getElementById('carousel-action-post-btn');
  postBtn?.addEventListener('click', async () => {
    if (state.isExporting) return;
    const topic = document.getElementById('carousel-action-topic')?.value.trim() || 'Carousel';
    const caption = document.getElementById('carousel-action-caption')?.value.trim() || '';
    const status = document.getElementById('carousel-instagram-status');
    if (!caption || caption.length > 2200) {
      showModalError('Add a caption under 2,200 characters.');
      return;
    }
    if (!window.confirm(`Publish this ${state.slides.length}-slide carousel to the connected Instagram account now?`)) return;

    state.isExporting = true;
    postBtn.disabled = true;
    const orig = postBtn.textContent;
    postBtn.textContent = 'Rendering & publishing…';
    try {
      const form = await buildCarouselFormData(topic, caption, false, status);
      if (status) status.textContent = 'Uploading slides and publishing the carousel…';
      const result = await apiFetch('/api/creator/instagram/post-carousel', { method: 'POST', body: form });
      if (status) {
        status.textContent = result.data.permalink ? 'Carousel published. Open it on Instagram.' : 'Carousel published to the connected Instagram account.';
        if (result.data.permalink) {
          const link = document.createElement('a');
          link.href = result.data.permalink;
          link.target = '_blank';
          link.rel = 'noopener';
          link.textContent = 'Open Instagram post';
          link.className = 'ml-2 underline';
          status.append(link);
        }
      }
      closeModal();
      showToast('Carousel published to Instagram.');
    } catch (error) {
      showModalError(error.message);
      if (status) status.textContent = `Instagram post failed: ${error.message}`;
    } finally {
      state.isExporting = false;
      postBtn.disabled = false;
      postBtn.textContent = orig;
    }
  });
}

/**
 * Captures an unscaled fixed 1080px canvas element into a clean PNG blob/canvas
 * Uses html-to-image (native browser SVG foreignObject rasterizer) for pixel-perfect fidelity,
 * with automatic fallback to html2canvas if needed.
 */
async function captureSlideCanvas(slideData, slideIdx) {
  const targetSize = CANVAS_SIZES[state.aspectRatio];
  const activeThemeCfg = TEMPLATE_THEMES[state.activeTheme] || {};

  // Force-load active headline/body/mono fonts so Blink SVG rasterization matches preview 1:1
  try {
    await Promise.allSettled([
      document.fonts.ready,
      activeThemeCfg.fontHeadline ? document.fonts.load(`700 48px ${activeThemeCfg.fontHeadline}`) : Promise.resolve(),
      activeThemeCfg.fontBody ? document.fonts.load(`500 28px ${activeThemeCfg.fontBody}`) : Promise.resolve(),
      activeThemeCfg.fontMono ? document.fonts.load(`700 24px ${activeThemeCfg.fontMono}`) : Promise.resolve(),
    ]);
  } catch (_) {}

  const offscreen = document.createElement('div');
  offscreen.style.position = 'fixed';
  offscreen.style.left = '0';
  offscreen.style.top = '0';
  offscreen.style.width = `${targetSize.width}px`;
  offscreen.style.height = `${targetSize.height}px`;
  offscreen.style.margin = '0';
  offscreen.style.padding = '0';
  offscreen.style.border = 'none';
  offscreen.style.zIndex = '-99999';
  offscreen.style.pointerEvents = 'none';
  offscreen.style.visibility = 'visible';
  offscreen.style.overflow = 'hidden';
  offscreen.style.transform = 'none';

  offscreen.innerHTML = renderSlideHTML(slideData, state.activeTheme, {
    aspectRatio: state.aspectRatio,
    currentIndex: slideIdx,
    totalCount: state.slides.length,
    handle: state.authorHandle
  });

  document.body.appendChild(offscreen);

  // Allow browser layout engine 100ms to compute exact font metrics and bounding boxes
  await new Promise(r => setTimeout(r, 100));

  const targetNode = offscreen.firstElementChild || offscreen;

  try {
    // 1. Primary engine: htmlToImage (uses browser's native Blink rasterizer via SVG foreignObject)
    // Renders 100% faithful to the preview: perfect gradients, frosted blur, box shadows, text baselines
    const dataUrl = await htmlToImage.toPng(targetNode, {
      width: targetSize.width,
      height: targetSize.height,
      pixelRatio: 1,
      skipAutoScale: true,
      cacheBust: false
    });

    const img = new Image();
    await new Promise((resolve, reject) => {
      img.onload = resolve;
      img.onerror = reject;
      img.src = dataUrl;
    });

    const canvas = document.createElement('canvas');
    canvas.width = targetSize.width;
    canvas.height = targetSize.height;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(img, 0, 0);

    return canvas;
  } catch (err) {
    console.warn('html-to-image fallback to html2canvas:', err);
    // 2. High-res html2canvas fallback
    const canvas = await html2canvas(targetNode, {
      width: targetSize.width,
      height: targetSize.height,
      scale: 1,
      x: 0,
      y: 0,
      scrollX: 0,
      scrollY: 0,
      windowWidth: targetSize.width,
      windowHeight: targetSize.height,
      useCORS: true,
      allowTaint: true,
      backgroundColor: null,
      logging: false
    });

    return canvas;
  } finally {
    document.body.removeChild(offscreen);
  }
}

/**
 * Downloads current slide as PNG
 */
async function exportCurrentSlidePNG() {
  if (state.isExporting) return;
  state.isExporting = true;
  const btn = document.getElementById('export-slide-png-btn');
  const originalText = btn ? btn.innerHTML : '';
  if (btn) btn.innerHTML = '<span class="material-symbols-outlined text-sm animate-spin">sync</span> Rendering 1080px...';

  try {
    const cur = state.slides[state.currentSlideIndex];
    const canvas = await captureSlideCanvas(cur, state.currentSlideIndex);

    const link = document.createElement('a');
    const safeTitle = (cur.headline || 'carousel-slide').toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 30);
    link.download = `kiln-${state.activeTheme}-slide-${state.currentSlideIndex + 1}-${safeTitle}.png`;
    link.href = canvas.toDataURL('image/png');
    link.click();

    showToast(`Slide ${state.currentSlideIndex + 1} exported at ${CANVAS_SIZES[state.aspectRatio].width}×${CANVAS_SIZES[state.aspectRatio].height}px!`);
  } catch (err) {
    console.error('Export error:', err);
    showToast(`Export error: ${err.message}`);
  } finally {
    state.isExporting = false;
    if (btn) btn.innerHTML = originalText;
  }
}

/**
 * Batch exports entire carousel deck into a ZIP archive
 */
async function exportAllSlidesZip() {
  if (state.isExporting) return;
  state.isExporting = true;
  const btn = document.getElementById('export-all-zip-btn');
  const originalText = btn ? btn.innerHTML : '';

  try {
    const zip = new JSZip();
    const total = state.slides.length;

    for (let i = 0; i < total; i++) {
      if (btn) btn.innerHTML = `<span class="material-symbols-outlined text-sm animate-spin">sync</span> Rendering ${i + 1}/${total}...`;
      const slide = state.slides[i];
      const canvas = await captureSlideCanvas(slide, i);
      const dataUrl = canvas.toDataURL('image/png');
      const base64Data = dataUrl.replace(/^data:image\/png;base64,/, '');

      const fileName = `slide-${String(i + 1).padStart(2, '0')}.png`;
      zip.file(fileName, base64Data, { base64: true });
    }

    if (btn) btn.innerHTML = '<span class="material-symbols-outlined text-sm animate-spin">archive</span> Building ZIP...';
    const content = await zip.generateAsync({ type: 'blob' });

    const link = document.createElement('a');
    link.href = URL.createObjectURL(content);
    link.download = `kiln-carousel-${state.activeTheme}-${Date.now()}.zip`;
    link.click();

    showToast(`Downloaded full carousel (${total} slides in ZIP)!`);
  } catch (err) {
    console.error('ZIP Export error:', err);
    showToast(`ZIP generation failed: ${err.message}`);
  } finally {
    state.isExporting = false;
    if (btn) btn.innerHTML = originalText;
  }
}

/**
 * Copies slide PNG directly to system clipboard
 */
async function copySlideToClipboard() {
  const btn = document.getElementById('copy-slide-clipboard-btn');
  const originalText = btn ? btn.innerHTML : '';
  if (btn) btn.innerHTML = '<span class="material-symbols-outlined text-sm animate-spin">sync</span> Copying...';

  try {
    const cur = state.slides[state.currentSlideIndex];
    const canvas = await captureSlideCanvas(cur, state.currentSlideIndex);

    canvas.toBlob(async (blob) => {
      try {
        await navigator.clipboard.write([
          new ClipboardItem({ 'image/png': blob })
        ]);
        showToast('Slide copied to clipboard as PNG! Ready to paste.');
      } catch (clipErr) {
        showToast('Direct clipboard copy unsupported by browser; downloading image instead.');
        const link = document.createElement('a');
        link.download = `slide-${state.currentSlideIndex + 1}.png`;
        link.href = URL.createObjectURL(blob);
        link.click();
      }
    }, 'image/png');
  } catch (err) {
    showToast(`Clipboard error: ${err.message}`);
  } finally {
    if (btn) btn.innerHTML = originalText;
  }
}

/**
 * Binds Preset Selectors
 */
function bindPresetSelectors() {
  document.querySelectorAll('.preset-deck-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const presetId = btn.getAttribute('data-preset-id');
      const preset = PRESET_DECKS[presetId];
      if (!preset) return;

      // 1. Load slides from preset
      state.slides = JSON.parse(JSON.stringify(preset.slides));
      state.currentSlideIndex = 0;

      // 2. Switch to matching theme
      if (preset.theme && TEMPLATE_THEMES[preset.theme]) {
        state.activeTheme = preset.theme;
        document.querySelectorAll('[data-theme-id]').forEach(b => {
          if (b.getAttribute('data-theme-id') === preset.theme) {
            b.classList.add('ring-2', 'ring-forge', 'active-template');
          } else {
            b.classList.remove('ring-2', 'ring-forge', 'active-template', 'active-theme');
          }
        });
      }

      // 3. Switch to matching aspect ratio
      if (preset.ratio && CANVAS_SIZES[preset.ratio]) {
        state.aspectRatio = preset.ratio;
        const togglePortrait = document.getElementById('ratio-toggle-portrait');
        const toggleSquare = document.getElementById('ratio-toggle-square');
        if (preset.ratio === 'portrait') {
          togglePortrait?.classList.add('bg-forge', 'text-white');
          togglePortrait?.classList.remove('bg-card', 'text-ink');
          toggleSquare?.classList.remove('bg-forge', 'text-white');
          toggleSquare?.classList.add('bg-card', 'text-ink');
        } else {
          toggleSquare?.classList.add('bg-forge', 'text-white');
          toggleSquare?.classList.remove('bg-card', 'text-ink');
          togglePortrait?.classList.remove('bg-forge', 'text-white');
          togglePortrait?.classList.add('bg-card', 'text-ink');
        }
        setupPreviewScaler();
      }

      // 4. Update Header Topic Title
      const topicEl = document.getElementById('deck-topic-title');
      if (topicEl) topicEl.textContent = preset.name;

      // 5. Render
      renderDeckStrip();
      renderActiveSlide();
      updateEditorFields();
      showToast(`Loaded "${preset.name}" (${preset.slides.length} slides)`);
    });
  });
}

function showToast(msg) {
  const toast = document.getElementById('toast');
  if (!toast) return;
  toast.textContent = msg;
  toast.classList.remove('hidden');
  setTimeout(() => toast.classList.add('hidden'), 3500);
}

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// Auto-run if on carousel page
if (typeof window !== 'undefined') {
  window.addEventListener('DOMContentLoaded', () => {
    if (document.getElementById('carousel-canvas-wrapper')) {
      initCarouselForge();
    }
  });
}
