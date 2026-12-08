/**
 * KILN Studio - 16 New Carousel Design Templates (v2 Pack)
 * Scales the 540x675 designs 2x to exact 1080x1350 (Portrait 4:5) and
 * adapts vertical rhythm cleanly for 1080x1080 (Square 1:1) with strict safe margins.
 */

function esc(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function fmtBody(str) {
  if (!str) return '';
  return esc(str)
    .replace(/&lt;br\s*\/?&gt;/gi, '<br/>')
    .replace(/\r?\n/g, '<br/>');
}

function fmtHeadline(headline, highlight, hlStyle, fallbackHl = '') {
  if (!headline) return '';
  let text = esc(headline);
  const target = (highlight || fallbackHl || '').trim();
  if (target) {
    const safeTarget = esc(target).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    text = text.replace(new RegExp(`(${safeTarget})`, 'gi'), `<span style="${hlStyle}">$1</span>`);
  }
  return text.replace(/&lt;br\s*\/?&gt;/gi, '<br/>').replace(/\r?\n/g, '<br/>');
}

function fitPx(text, basePx, isSquare, minPx = 42) {
  const len = String(text || '').length;
  let px = isSquare ? Math.round(basePx * 0.84) : basePx;
  if (len > 85) px = Math.round(px * 0.72);
  else if (len > 55) px = Math.round(px * 0.84);
  else if (len > 36) px = Math.round(px * 0.92);
  return Math.max(minPx, px);
}

function slideBodyCopy(slide) {
  if (slide.type === 'source' && slide.quote) {
    const domain = slide.domain ? `${esc(slide.domain)} — ` : '';
    return `${domain}${fmtBody(slide.quote)}`;
  }
  if (slide.type === 'metric' && slide.metricValue) {
    return `${esc(slide.metricValue)} ${esc(slide.metricLabel || '')}${slide.body ? ' · ' + fmtBody(slide.body) : ''}`;
  }
  return fmtBody(slide.body || '');
}

function stepCounter(currentIndex, totalCount, sep = ' / ') {
  return `${String(currentIndex + 1).padStart(2, '0')}${sep}${String(totalCount).padStart(2, '0')}`;
}

export const NEW_16_THEMES = {
  amber_crt: {
    id: 'amber_crt',
    name: 'Amber CRT',
    subtitle: 'Phosphor amber scanline terminal, VT323 caps & blinking cursor bar',
    badge: 'Terminal',
    fontHeadline: "'VT323', monospace",
    fontBody: "'IBM Plex Mono', monospace",
    fontMono: "'IBM Plex Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  swiss_teal: {
    id: 'swiss_teal',
    name: 'Swiss Teal',
    subtitle: 'Architectural off-white grid, teal quarter-orb accent & heavy 12px rule',
    badge: 'Swiss Grid',
    fontHeadline: "'Inter Tight', 'Inter', sans-serif",
    fontBody: "'Inter Tight', 'Inter', sans-serif",
    fontMono: "'IBM Plex Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  caution_tape: {
    id: 'caution_tape',
    name: 'Caution Tape',
    subtitle: 'High-voltage yellow hazard stripes, Anton all-caps & stark black inverted pills',
    badge: 'Warning',
    fontHeadline: "'Anton', sans-serif",
    fontBody: "'Archivo', sans-serif",
    fontMono: "'IBM Plex Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  sticky_notebook: {
    id: 'sticky_notebook',
    name: 'Sticky Notebook',
    subtitle: 'Blue graph grid paper, taped pink & yellow sticky notes, Caveat handwriting',
    badge: 'Handwritten',
    fontHeadline: "'Caveat', cursive",
    fontBody: "'Caveat', cursive",
    fontMono: "'Space Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  y2k_chrome: {
    id: 'y2k_chrome',
    name: 'Y2K Chrome',
    subtitle: 'Iridescent holographic gradient, chrome sparkles, pill glass & Unbounded type',
    badge: 'Holo Y2K',
    fontHeadline: "'Unbounded', 'DM Sans', sans-serif",
    fontBody: "'DM Sans', sans-serif",
    fontMono: "'Space Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  dark_bento: {
    id: 'dark_bento',
    name: 'Dark Bento',
    subtitle: 'Obsidian modular bento grid, cobalt slide tile & Sora geometric hierarchy',
    badge: 'Bento Grid',
    fontHeadline: "'Sora', sans-serif",
    fontBody: "'Sora', sans-serif",
    fontMono: "'IBM Plex Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  thermal_receipt: {
    id: 'thermal_receipt',
    name: 'Thermal Receipt',
    subtitle: 'Centered crisp thermal paper strip on slate dark backing with barcode footer',
    badge: 'Receipt',
    fontHeadline: "'Courier Prime', monospace",
    fontBody: "'Courier Prime', monospace",
    fontMono: "'Courier Prime', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  soft_clay: {
    id: 'soft_clay',
    name: 'Soft Clay',
    subtitle: 'Peach-rose pastel claymorphism with 3D mint/lilac spheres & Fredoka rounded type',
    badge: '3D Clay',
    fontHeadline: "'Fredoka', sans-serif",
    fontBody: "'Nunito', sans-serif",
    fontMono: "'IBM Plex Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  oxblood_cover: {
    id: 'oxblood_cover',
    name: 'Oxblood Cover',
    subtitle: 'Luxury oxblood wine magazine cover, giant KILN masthead & italic Playfair Display',
    badge: 'Magazine',
    fontHeadline: "'Playfair Display', serif",
    fontBody: "'DM Sans', sans-serif",
    fontMono: "'DM Sans', sans-serif",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  pixel_arcade: {
    id: 'pixel_arcade',
    name: 'Pixel Arcade',
    subtitle: '8-bit starfield cabinet with cyan border, hot pink drop shadow & Press Start 2P',
    badge: '8-Bit',
    fontHeadline: "'Press Start 2P', monospace",
    fontBody: "'VT323', monospace",
    fontMono: "'Press Start 2P', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  breaking_ticker: {
    id: 'breaking_ticker',
    name: 'Breaking Ticker',
    subtitle: 'Broadcast newsroom chyron, crimson BREAKING badge, condensed headline & bottom ticker',
    badge: 'Broadcast',
    fontHeadline: "'Barlow Condensed', sans-serif",
    fontBody: "'Barlow', sans-serif",
    fontMono: "'Barlow Condensed', sans-serif",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  lock_screen_alert: {
    id: 'lock_screen_alert',
    name: 'Lock Screen Alert',
    subtitle: 'Twilight glassmorphism phone lock screen (9:41) with frosted push notification card',
    badge: 'Notification',
    fontHeadline: "'Inter', sans-serif",
    fontBody: "'Inter', sans-serif",
    fontMono: "'IBM Plex Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  dev_feed: {
    id: 'dev_feed',
    name: 'Dev Feed',
    subtitle: 'GitHub dark mode engineering post card with gradient avatar, link chip & action row',
    badge: 'Social Dev',
    fontHeadline: "'Inter', sans-serif",
    fontBody: "'Inter', sans-serif",
    fontMono: "'IBM Plex Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  blueprint: {
    id: 'blueprint',
    name: 'Blueprint',
    subtitle: 'Engineering cobalt grid schematic, dashed callout, dimension ruler & REV-A spec bar',
    badge: 'Schematic',
    fontHeadline: "'Space Grotesk', sans-serif",
    fontBody: "'Space Mono', monospace",
    fontMono: "'Space Mono', monospace",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  front_page: {
    id: 'front_page',
    name: 'Front Page',
    subtitle: 'Classic broadsheet newsprint, blackletter masthead, Abril Fatface & italic Lora lead',
    badge: 'Broadsheet',
    fontHeadline: "'Abril Fatface', serif",
    fontBody: "'Lora', serif",
    fontMono: "'Libre Franklin', sans-serif",
    defaultRatio: 'portrait',
    group: 'new16',
  },
  big_number: {
    id: 'big_number',
    name: 'Big Number',
    subtitle: 'Electric cobalt canvas, giant outlined Anton slide numeral & crisp bottom progress ticks',
    badge: 'Numeral',
    fontHeadline: "'Archivo', sans-serif",
    fontBody: "'Archivo', sans-serif",
    fontMono: "'Anton', sans-serif",
    defaultRatio: 'portrait',
    group: 'new16',
  },
};

function makePresetDeck(themeId, name, badge, icon, description, highlightWord) {
  return {
    id: themeId,
    theme: themeId,
    ratio: 'portrait',
    name,
    badge,
    icon,
    description,
    slides: [
      {
        id: `${themeId}-1`,
        type: 'hook',
        badge: 'ALERT',
        headline: 'AI Labs Hold Encryption Secrets',
        highlight_word: highlightWord || 'Encryption',
        body: 'Experts warn undisclosed AI capabilities threaten global financial security. This is not a hypothetical future risk.',
        stepNumber: '01',
      },
      {
        id: `${themeId}-2`,
        type: 'step',
        badge: 'SIGNAL 02',
        headline: 'Zero-day synthesis outpaces legacy defense cycles',
        highlight_word: 'outpaces',
        body: 'Autonomous discovery models find exploitable protocol flaws in minutes instead of months.',
        stepNumber: '02',
      },
      {
        id: `${themeId}-3`,
        type: 'source',
        badge: 'VERIFIED SOURCE',
        headline: 'Frontier labs restrict internal red-team weight logs',
        highlight_word: 'restrict',
        domain: 'kiln-intel.org',
        quote: '"Model weight audits remain behind air-gapped enclaves as banking regulators push for disclosure."',
        body: 'Model weight audits remain behind air-gapped enclaves as banking regulators push for disclosure.',
        stepNumber: '03',
      },
      {
        id: `${themeId}-4`,
        type: 'metric',
        badge: 'BENCHMARK GAP',
        metricValue: '4.2x',
        metricLabel: 'FASTER CRYPTO AUDIT DISCOVERY',
        headline: 'Automated frontier agents ship 4.2x faster vulnerability probes',
        highlight_word: '4.2x',
        body: 'Independent cyber evaluations measured sustained speedup across TLS and key-exchange primitives.',
        stepNumber: '04',
      },
      {
        id: `${themeId}-5`,
        type: 'cta',
        badge: 'BUILD SAFELY',
        headline: 'Upgrade key agility before automated probes hit production',
        highlight_word: 'agility',
        body: 'Save this brief and follow for verified deep-dives across AI security and creator infrastructure.',
        stepNumber: '05',
      },
    ],
  };
}

export const NEW_16_PRESET_DECKS = {
  amber_crt: makePresetDeck('amber_crt', 'Amber CRT Brief', 'TERMINAL', '📟', 'Phosphor amber scanlines & CRT monospace alert', 'Encryption'),
  swiss_teal: makePresetDeck('swiss_teal', 'Swiss Teal Grid', 'SWISS', '🟢', 'Clean Swiss off-white & deep teal orb', 'Encryption'),
  caution_tape: makePresetDeck('caution_tape', 'Caution Tape Alert', 'HAZARD', '⚠️', 'Hazard stripe tape & Anton punch caps', 'Encryption'),
  sticky_notebook: makePresetDeck('sticky_notebook', 'Sticky Notebook Notes', 'NOTES', '📝', 'Graph paper, pink & yellow post-its', 'Encryption'),
  y2k_chrome: makePresetDeck('y2k_chrome', 'Y2K Chrome Deck', 'HOLO Y2K', '✨', 'Pastel holographic chrome & glass capsules', 'Encryption'),
  dark_bento: makePresetDeck('dark_bento', 'Dark Bento System', 'BENTO', '⬛', 'Modular dark bento cards & cobalt tile', 'Encryption'),
  thermal_receipt: makePresetDeck('thermal_receipt', 'Thermal Receipt Log', 'RECEIPT', '🧾', 'Crisp paper receipt tape & barcode footer', 'Encryption'),
  soft_clay: makePresetDeck('soft_clay', 'Soft Clay Edition', '3D CLAY', '🫧', 'Pastel matte 3D spheres & rounded clay card', 'Encryption'),
  oxblood_cover: makePresetDeck('oxblood_cover', 'Oxblood Magazine Cover', 'MAGAZINE', '📕', 'Oxblood editorial cover & KILN masthead', 'Encryption'),
  pixel_arcade: makePresetDeck('pixel_arcade', 'Pixel Arcade Quest', '8-BIT', '👾', 'Arcade starfield, cyan/pink shadow bezel', 'Encryption'),
  breaking_ticker: makePresetDeck('breaking_ticker', 'Breaking News Ticker', 'BROADCAST', '📺', 'Broadcast chyron, crimson BREAKING & ticker', 'Encryption'),
  lock_screen_alert: makePresetDeck('lock_screen_alert', 'Lock Screen Alert', 'LOCKSCREEN', '🔔', '9:41 lock screen + push alert glass card', 'Encryption'),
  dev_feed: makePresetDeck('dev_feed', 'Dev Feed Thread', 'DEV FEED', '💻', 'Dark developer social post card & icons', 'Encryption'),
  blueprint: makePresetDeck('blueprint', 'Engineering Blueprint', 'SCHEMATIC', '📐', 'Cobalt grid schematic, dimension rule & titleblock', 'Encryption'),
  front_page: makePresetDeck('front_page', 'The Kiln Daily', 'FRONT PAGE', '🗞️', 'Blackletter masthead, newsprint & serif lead', 'Encryption'),
  big_number: makePresetDeck('big_number', 'Big Number Series', 'NUMERAL', '🔢', 'Cobalt canvas, outlined stencil number & bars', 'Encryption'),
};

export function renderNew16Slide(slide, themeId, w, h, currentIndex, totalCount, handle) {
  const isSquare = h <= 1120;
  const stepStr = stepCounter(currentIndex, totalCount, '/');
  const stepSpaced = stepCounter(currentIndex, totalCount, ' / ');
  const badgeText = esc((slide.badge || 'ALERT').toUpperCase());
  const bodyCopy = slideBodyCopy(slide) || 'Verified multi-source analysis distilled for practical builders.';
  const isLast = currentIndex === totalCount - 1 || slide.type === 'cta';
  const cleanHandle = esc(handle || '@kilnstudio');
  const rootStyle = `position:relative;width:${w}px;height:${h}px;box-sizing:border-box;overflow:hidden;word-break:break-word;overflow-wrap:break-word;`;

  switch (themeId) {
    case 'amber_crt': {
      const pad = isSquare ? 58 : 72;
      const hPx = fitPx(slide.headline, 130, isSquare, 70);
      return `
        <div style="${rootStyle}padding:${pad}px;background:#0B0A06;background-image:repeating-linear-gradient(0deg,rgba(255,176,0,0.06) 0 4px,transparent 4px 8px),radial-gradient(ellipse at 50% 40%,#1c1505 0,#0B0A06 75%);display:flex;flex-direction:column;color:#FFB000;font-family:'IBM Plex Mono',monospace;">
          <div style="display:flex;justify-content:space-between;font-size:28px;border-bottom:4px solid #FFB000;padding-bottom:24px;">
            <span>kiln@studio:~$ ./${esc((slide.badge || 'alert').toLowerCase().replace(/\s+/g, '_').slice(0, 18))}</span>
            <span>[${stepStr}]</span>
          </div>
          <div style="flex:1;display:flex;flex-direction:column;justify-content:center;gap:${isSquare ? 30 : 44}px;">
            <h1 style="margin:0;font-family:'VT323',monospace;font-weight:400;font-size:${hPx}px;line-height:1.18;letter-spacing:2px;text-transform:uppercase;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'background:#FFB000;color:#0B0A06;padding:2px 14px;box-decoration-break:clone;-webkit-box-decoration-break:clone;', 'Encryption')}
            </h1>
            <p style="margin:0;font-size:${isSquare ? 28 : 30}px;line-height:1.58;color:#F2C96B;max-width:860px;">
              &gt; ${bodyCopy}
            </p>
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;font-size:28px;border-top:4px solid #FFB000;padding-top:24px;">
            <span>${cleanHandle}</span>
            <span>${isLast ? 'kiln-studioai.vercel.app' : 'swipe'}<span style="display:inline-block;width:20px;height:32px;background:#FFB000;margin-left:12px;vertical-align:-4px;"></span></span>
          </div>
        </div>
      `;
    }

    case 'swiss_teal': {
      const pad = isSquare ? 58 : 72;
      const hPx = fitPx(slide.headline, 134, isSquare, 68);
      const orb = isSquare ? 480 : 600;
      const orbOff = isSquare ? -145 : -180;
      return `
        <div style="${rootStyle}padding:${pad}px;background:#F1F1EE;display:flex;flex-direction:column;font-family:'Inter Tight','Inter',sans-serif;color:#111111;">
          <div style="position:absolute;right:${orbOff}px;top:${orbOff}px;width:${orb}px;height:${orb}px;border-radius:50%;background:#0B7A6B;"></div>
          <div style="position:relative;display:flex;justify-content:space-between;font-size:26px;font-weight:600;letter-spacing:0.08em;text-transform:uppercase;">
            <span>No. ${String(currentIndex + 1).padStart(2, '0')}</span>
            <span style="color:#FFFFFF;">${badgeText}</span>
          </div>
          <div style="position:relative;flex:1;display:flex;flex-direction:column;justify-content:flex-end;gap:${isSquare ? 28 : 40}px;padding-bottom:${isSquare ? 36 : 56}px;">
            <h1 style="margin:0;font-size:${hPx}px;font-weight:800;line-height:1.08;letter-spacing:-0.03em;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'color:#0B7A6B;', 'Encryption')}
            </h1>
            <p style="margin:0;font-size:${isSquare ? 30 : 32}px;line-height:1.45;max-width:740px;color:#2B2B2B;">
              ${bodyCopy}
            </p>
          </div>
          <div style="position:relative;border-top:12px solid #111111;padding-top:24px;display:flex;justify-content:space-between;font-size:26px;font-weight:700;">
            <span>${isLast ? 'kiln-studioai.vercel.app' : 'Kiln Studio'}</span>
            <span>${cleanHandle}</span>
            <span>${stepSpaced}</span>
          </div>
        </div>
      `;
    }

    case 'caution_tape': {
      const hPx = fitPx(slide.headline, 146, isSquare, 76);
      const stripeH = isSquare ? 56 : 68;
      return `
        <div style="${rootStyle}background:#FFD60A;display:flex;flex-direction:column;font-family:'Archivo',sans-serif;color:#0A0A0A;">
          <div style="height:${stripeH}px;background:repeating-linear-gradient(-45deg,#0A0A0A 0 36px,#FFD60A 36px 72px);flex-shrink:0;"></div>
          <div style="flex:1;padding:${isSquare ? '38px 64px' : '54px 72px'};display:flex;flex-direction:column;justify-content:center;gap:${isSquare ? 26 : 38}px;">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <span style="background:#0A0A0A;color:#FFD60A;font-weight:800;font-size:30px;letter-spacing:0.14em;padding:12px 24px;">${badgeText}</span>
              <span style="font-weight:800;font-size:30px;">${stepSpaced}</span>
            </div>
            <h1 style="margin:0;font-family:'Anton',sans-serif;font-weight:400;font-size:${hPx}px;line-height:1.20;text-transform:uppercase;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'background:#0A0A0A;color:#FFD60A;padding:2px 18px;box-decoration-break:clone;-webkit-box-decoration-break:clone;', 'Encryption')}
            </h1>
            <p style="margin:0;font-size:${isSquare ? 31 : 34}px;font-weight:600;line-height:1.4;max-width:860px;">
              ${bodyCopy}
            </p>
          </div>
          <div style="background:#0A0A0A;color:#FFD60A;display:flex;justify-content:space-between;padding:24px 72px;font-weight:800;font-size:28px;letter-spacing:0.1em;">
            <span>${esc((handle || '@KILNSTUDIO').toUpperCase())}</span>
            <span>${isLast ? 'SAVE & SHARE >>' : 'SWIPE >>'}</span>
          </div>
          <div style="height:${stripeH}px;background:repeating-linear-gradient(-45deg,#0A0A0A 0 36px,#FFD60A 36px 72px);flex-shrink:0;"></div>
        </div>
      `;
    }

    case 'sticky_notebook': {
      const hPx = fitPx(slide.headline, 116, isSquare, 64);
      const padTop = isSquare ? 72 : 102;
      return `
        <div style="${rootStyle}padding:${padTop}px 74px 56px;background-color:#E9F1F8;background-image:linear-gradient(#C8D8E8 2px,transparent 2px),linear-gradient(90deg,#C8D8E8 2px,transparent 2px);background-size:54px 54px;font-family:'Caveat',cursive;color:#1E1B2E;display:flex;flex-direction:column;justify-content:space-between;">
          <div style="position:relative;max-width:880px;box-sizing:border-box;padding:${isSquare ? '58px 54px 44px' : '78px 64px 58px'};background:#FFC2D9;transform:rotate(-2deg);box-shadow:12px 20px 0 rgba(30,27,46,0.18);">
            <div style="position:absolute;left:300px;top:-28px;width:240px;height:62px;background:rgba(255,255,255,0.58);transform:rotate(3deg);"></div>
            <div style="font-size:44px;font-weight:700;letter-spacing:0.05em;">${badgeText}!! ${stepStr}</div>
            <h1 style="margin:18px 0 0;font-size:${hPx}px;line-height:1.16;font-weight:700;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'background:linear-gradient(transparent 45%,#FFEE58 45% 90%,transparent 90%);padding:0 12px;', 'Encryption')}
            </h1>
          </div>
          <div style="align-self:flex-end;width:780px;max-width:100%;box-sizing:border-box;padding:${isSquare ? '34px 42px' : '44px 52px'};background:#FFF176;transform:rotate(1.6deg);box-shadow:10px 16px 0 rgba(30,27,46,0.18);font-size:${isSquare ? 46 : 52}px;line-height:1.15;margin-top:${isSquare ? 18 : 28}px;">
            ${bodyCopy}
          </div>
          <div style="display:flex;justify-content:space-between;font-size:54px;font-weight:700;padding-top:16px;">
            <span>${cleanHandle}</span>
            <span>${isLast ? 'kiln-studioai.vercel.app' : 'swipe →'}</span>
          </div>
        </div>
      `;
    }

    case 'y2k_chrome': {
      const pad = isSquare ? 58 : 72;
      const hPx = fitPx(slide.headline, 80, isSquare, 48);
      return `
        <div style="${rootStyle}padding:${pad}px;background:linear-gradient(135deg,#FFD0EE 0%,#C8E7FF 35%,#E3D3FF 65%,#CFFFEF 100%);display:flex;flex-direction:column;font-family:'DM Sans',sans-serif;color:#262C4A;">
          <svg width="140" height="140" viewBox="0 0 24 24" style="position:absolute;right:60px;top:${isSquare ? 130 : 180}px" aria-hidden="true"><path d="M12 0Q13 11 24 12Q13 13 12 24Q11 13 0 12Q11 11 12 0Z" fill="#fff"></path></svg>
          <svg width="68" height="68" viewBox="0 0 24 24" style="position:absolute;left:110px;bottom:${isSquare ? 220 : 300}px" aria-hidden="true"><path d="M12 0Q13 11 24 12Q13 13 12 24Q11 13 0 12Q11 11 12 0Z" fill="#fff"></path></svg>
          <div style="display:flex;justify-content:space-between;align-items:center;position:relative;">
            <span style="background:rgba(255,255,255,0.65);border:3px solid #fff;border-radius:999px;padding:14px 32px;font-weight:700;font-size:26px;letter-spacing:0.12em;">${badgeText}</span>
            <span style="font-size:28px;font-weight:700;">${stepStr}</span>
          </div>
          <div style="flex:1;display:flex;flex-direction:column;justify-content:center;gap:${isSquare ? 32 : 48}px;position:relative;">
            <h1 style="margin:0;font-family:'Unbounded',sans-serif;font-weight:800;font-size:${hPx}px;line-height:1.24;letter-spacing:-0.02em;color:#232A4D;text-shadow:0 3px 0 rgba(255,255,255,0.65);">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'background:rgba(255,255,255,0.72);border-radius:16px;padding:2px 14px;color:#39467A;box-decoration-break:clone;-webkit-box-decoration-break:clone;', 'Encryption')}
            </h1>
            <p style="margin:0;background:rgba(255,255,255,0.68);border:3px solid #fff;border-radius:42px;padding:${isSquare ? '28px 32px' : '36px 40px'};font-size:${isSquare ? 29 : 32}px;line-height:1.5;">
              ${bodyCopy}
            </p>
          </div>
          <div style="display:flex;justify-content:space-between;font-weight:700;font-size:28px;position:relative;">
            <span>${cleanHandle}</span>
            <span>${isLast ? 'kiln-studioai.vercel.app' : 'swipe ✦'}</span>
          </div>
        </div>
      `;
    }

    case 'dark_bento': {
      const hPx = fitPx(slide.headline, 84, isSquare, 48);
      const pad = isSquare ? 42 : 48;
      return `
        <div style="${rootStyle}padding:${pad}px;background:#0D0E12;display:grid;grid-template-columns:1fr 1fr;grid-template-rows:${isSquare ? '1.35fr 1fr .42fr' : '1.55fr 1fr .45fr'};gap:24px;font-family:'Sora',sans-serif;color:#F4F5F8;">
          <div style="grid-column:1/3;background:#171920;border:2px solid #2A2D3A;border-radius:48px;padding:${isSquare ? 42 : 52}px;display:flex;flex-direction:column;justify-content:space-between;">
            <span style="align-self:flex-start;font-size:24px;font-weight:600;letter-spacing:0.12em;color:#9FB0FF;border:2px solid #3A4170;border-radius:999px;padding:10px 24px;">${badgeText}</span>
            <h1 style="margin:0;font-size:${hPx}px;line-height:1.14;font-weight:700;letter-spacing:-0.03em;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'color:#8FA2FF;', 'Encryption')}
            </h1>
          </div>
          <div style="background:#3F5BEF;border-radius:48px;padding:${isSquare ? 36 : 44}px;display:flex;flex-direction:column;justify-content:space-between;color:#fff;">
            <span style="font-size:24px;font-weight:600;letter-spacing:0.1em;">SLIDE</span>
            <span style="font-size:${isSquare ? 96 : 112}px;font-weight:700;letter-spacing:-0.04em;line-height:1;">${String(currentIndex + 1).padStart(2, '0')}<span style="font-size:44px;">/${String(totalCount).padStart(2, '0')}</span></span>
          </div>
          <div style="background:#171920;border:2px solid #2A2D3A;border-radius:48px;padding:${isSquare ? 32 : 40}px;font-size:${isSquare ? 25 : 27}px;line-height:1.5;color:#C9CEDB;display:flex;align-items:center;">
            <span>${bodyCopy}</span>
          </div>
          <div style="background:#171920;border:2px solid #2A2D3A;border-radius:40px;display:flex;align-items:center;gap:20px;padding:0 40px;font-size:28px;font-weight:600;">
            <span style="width:52px;height:52px;border-radius:50%;background:#3F5BEF;flex-shrink:0;"></span>
            <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${cleanHandle}</span>
          </div>
          <div style="background:#F4F5F8;color:#0D0E12;border-radius:40px;display:flex;align-items:center;justify-content:center;font-size:28px;font-weight:700;">
            ${isLast ? 'Save Deck ✓' : 'Swipe →'}
          </div>
        </div>
      `;
    }

    case 'thermal_receipt': {
      const hPx = fitPx(slide.headline, 54, isSquare, 38);
      return `
        <div style="${rootStyle}background:#26262B;display:flex;justify-content:center;align-items:center;font-family:'Courier Prime',monospace;padding:${isSquare ? 48 : 64}px;">
          <div style="width:760px;max-width:100%;background:#FAFAF7;color:#1A1A1A;padding:${isSquare ? '40px 48px 34px' : '52px 56px 44px'};box-shadow:0 24px 60px rgba(0,0,0,0.45);">
            <div style="text-align:center;font-weight:700;font-size:44px;letter-spacing:0.12em;">KILN STUDIO</div>
            <div style="text-align:center;font-size:26px;margin-top:8px;">*** ${badgeText} ***</div>
            <div style="border-top:4px dashed #1A1A1A;margin:${isSquare ? 22 : 32}px 0;"></div>
            <div style="display:flex;justify-content:space-between;font-size:24px;"><span>SLIDE</span><span>${stepSpaced}</span></div>
            <h1 style="margin:${isSquare ? 20 : 28}px 0;font-size:${hPx}px;line-height:1.28;font-weight:700;text-transform:uppercase;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'background:#1A1A1A;color:#FAFAF7;padding:2px 10px;box-decoration-break:clone;-webkit-box-decoration-break:clone;', 'Encryption')}
            </h1>
            <div style="border-top:4px dashed #1A1A1A;margin:${isSquare ? 22 : 32}px 0;"></div>
            <p style="margin:0;font-size:${isSquare ? 27 : 29}px;line-height:1.55;">
              ${bodyCopy}
            </p>
            <div style="border-top:4px dashed #1A1A1A;margin:${isSquare ? 22 : 32}px 0;"></div>
            <div style="display:flex;justify-content:space-between;font-size:26px;font-weight:700;">
              <span>${esc((handle || '@KILNSTUDIO').toUpperCase())}</span>
              <span>${isLast ? 'VERIFIED >>' : 'SWIPE >>'}</span>
            </div>
            <div style="height:${isSquare ? 72 : 92}px;margin-top:${isSquare ? 22 : 32}px;background:repeating-linear-gradient(90deg,#1A1A1A 0 4px,transparent 4px 10px,#1A1A1A 10px 12px,transparent 12px 20px,#1A1A1A 20px 26px,transparent 26px 32px);"></div>
          </div>
        </div>
      `;
    }

    case 'soft_clay': {
      const pad = isSquare ? 54 : 68;
      const hPx = fitPx(slide.headline, 98, isSquare, 56);
      return `
        <div style="${rootStyle}padding:${pad}px;background:linear-gradient(160deg,#FFE3D3 0%,#F9CFE0 100%);display:flex;flex-direction:column;font-family:'Nunito',sans-serif;color:#3A2A48;">
          <div style="position:absolute;right:-90px;top:-70px;width:360px;height:360px;border-radius:50%;background:radial-gradient(circle at 30% 28%,#fff 0,#B7F0D8 35%,#7FD8B4 100%);box-shadow:inset -24px -28px 48px rgba(40,120,90,0.35),28px 36px 60px rgba(120,60,90,0.25);"></div>
          <div style="position:absolute;left:-70px;bottom:90px;width:250px;height:250px;border-radius:50%;background:radial-gradient(circle at 30% 28%,#fff 0,#E3D3FF 38%,#BFA6F2 100%);box-shadow:inset -20px -24px 40px rgba(90,60,160,0.3),24px 32px 52px rgba(120,60,90,0.25);"></div>
          <div style="position:relative;flex:1;background:#FFF6F1;border-radius:80px;padding:${isSquare ? '52px 48px' : '68px 60px'};display:flex;flex-direction:column;justify-content:space-between;box-shadow:24px 32px 60px rgba(150,80,100,0.25),-16px -16px 40px rgba(255,255,255,0.8);">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <span style="background:#FFD9E6;border-radius:999px;padding:16px 36px;font-weight:800;font-size:28px;letter-spacing:0.1em;">${badgeText}</span>
              <span style="font-weight:800;font-size:30px;">${stepStr}</span>
            </div>
            <div style="display:flex;flex-direction:column;gap:${isSquare ? 26 : 36}px;">
              <h1 style="margin:0;font-family:'Fredoka',sans-serif;font-weight:600;font-size:${hPx}px;line-height:1.24;">
                ${fmtHeadline(slide.headline, slide.highlight_word, 'background:#B7F0D8;border-radius:36px;padding:2px 24px;display:inline;box-decoration-break:clone;-webkit-box-decoration-break:clone;box-shadow:inset 6px 6px 14px rgba(255,255,255,0.9),inset -8px -10px 18px rgba(40,140,100,0.35);', 'Encryption')}
              </h1>
              <p style="margin:0;font-size:${isSquare ? 30 : 32}px;line-height:1.5;font-weight:600;color:#5A4668;">
                ${bodyCopy}
              </p>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;font-weight:800;font-size:30px;">
              <span>${cleanHandle}</span>
              <span style="width:92px;height:92px;border-radius:50%;background:#3A2A48;color:#FFF6F1;display:flex;align-items:center;justify-content:center;font-size:40px;">${isLast ? '✓' : '→'}</span>
            </div>
          </div>
        </div>
      `;
    }

    case 'oxblood_cover': {
      const hPx = fitPx(slide.headline, 98, isSquare, 54);
      const mastSize = isSquare ? 168 : 210;
      return `
        <div style="${rootStyle}padding:${isSquare ? '48px 60px' : '60px 68px'};background:#4A0F1C;display:flex;flex-direction:column;font-family:'Playfair Display',serif;color:#F7E8DC;">
          <div style="display:flex;justify-content:space-between;font-family:'DM Sans',sans-serif;font-size:22px;font-weight:700;letter-spacing:0.2em;">
            <span>VOL. 01</span>
            <span>ISSUE ${String(totalCount).padStart(2, '0')}</span>
          </div>
          <div style="font-size:${mastSize}px;font-weight:900;line-height:1;letter-spacing:0.02em;text-align:center;border-top:6px solid #F7E8DC;border-bottom:2px solid #F7E8DC;margin-top:20px;padding:12px 0;">
            KILN
          </div>
          <div style="flex:1;display:flex;flex-direction:column;justify-content:flex-end;gap:${isSquare ? 22 : 32}px;padding-bottom:${isSquare ? 30 : 48}px;">
            <span style="font-family:'DM Sans',sans-serif;font-size:24px;font-weight:700;letter-spacing:0.2em;color:#FF9FB4;">${badgeText}</span>
            <h1 style="margin:0;font-size:${hPx}px;font-weight:800;font-style:italic;line-height:1.14;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'color:#FF9FB4;', 'Encryption')}
            </h1>
            <p style="margin:0;font-family:'DM Sans',sans-serif;font-size:${isSquare ? 28 : 30}px;line-height:1.5;max-width:720px;color:#F1D9CC;">
              ${bodyCopy}
            </p>
          </div>
          <div style="display:flex;justify-content:space-between;font-family:'DM Sans',sans-serif;font-size:26px;font-weight:700;border-top:2px solid #F7E8DC;padding-top:26px;">
            <span>${cleanHandle}</span>
            <span>${stepSpaced}</span>
          </div>
        </div>
      `;
    }

    case 'pixel_arcade': {
      const pad = isSquare ? 48 : 56;
      const hPx = fitPx(slide.headline, 52, isSquare, 34);
      return `
        <div style="${rootStyle}padding:${pad}px;background:#07070C;background-image:radial-gradient(#fff 2px,transparent 3px),radial-gradient(#00F0FF 2px,transparent 3px);background-size:94px 106px,178px 142px;background-position:0 0,40px 60px;display:flex;flex-direction:column;font-family:'Press Start 2P',monospace;color:#fff;">
          <div style="display:flex;justify-content:space-between;font-size:24px;color:#FFE600;">
            <span>1UP 000${currentIndex + 1}00</span>
            <span>${stepStr}</span>
          </div>
          <div style="flex:1;margin:${isSquare ? 30 : 44}px 0;border:8px solid #00F0FF;box-shadow:14px 14px 0 #FF2E93;background:#07070C;padding:${isSquare ? '40px 36px' : '56px 48px'};display:flex;flex-direction:column;justify-content:center;gap:${isSquare ? 34 : 50}px;">
            <span style="align-self:flex-start;background:#FF2E93;color:#07070C;font-size:24px;padding:16px 20px;">${badgeText}</span>
            <h1 style="margin:0;font-weight:400;font-size:${hPx}px;line-height:1.45;color:#00F0FF;">
              ${fmtHeadline(String(slide.headline || '').toUpperCase(), String(slide.highlight_word || '').toUpperCase(), 'color:#FF2E93;', 'ENCRYPTION')}
            </h1>
            <p style="margin:0;font-family:'VT323',monospace;font-size:${isSquare ? 46 : 52}px;line-height:1.18;color:#E8E8F0;">
              ${bodyCopy}
            </p>
          </div>
          <div style="display:flex;justify-content:space-between;font-size:24px;">
            <span>${esc((handle || '@KILNSTUDIO').toUpperCase())}</span>
            <span style="color:#FFE600;">${isLast ? 'STAGE CLEAR' : 'PRESS START'}</span>
          </div>
        </div>
      `;
    }

    case 'breaking_ticker': {
      const hPx = fitPx(slide.headline, 146, isSquare, 76);
      return `
        <div style="${rootStyle}background:#0A0A0C;background-image:radial-gradient(ellipse at 70% 20%,#2A0B0B 0,transparent 60%);display:flex;flex-direction:column;font-family:'Barlow',sans-serif;color:#fff;">
          <div style="display:flex;justify-content:space-between;align-items:center;padding:${isSquare ? '44px 56px 0' : '56px 60px 0'};">
            <div style="display:flex;">
              <span style="background:#E10600;font-family:'Barlow Condensed',sans-serif;font-weight:800;font-size:48px;letter-spacing:0.08em;padding:8px 28px;">${badgeText}</span>
              <span style="background:#2B2B30;font-family:'Barlow Condensed',sans-serif;font-weight:700;font-size:48px;letter-spacing:0.08em;padding:8px 28px;">AI &amp; TECH</span>
            </div>
            <span style="font-weight:700;font-size:30px;color:#C9C9D1;">${stepStr}</span>
          </div>
          <div style="flex:1;padding:0 60px;display:flex;align-items:center;">
            <h1 style="margin:0;font-family:'Barlow Condensed',sans-serif;font-weight:800;font-size:${hPx}px;line-height:1.18;text-transform:uppercase;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'background:#E10600;padding:2px 16px;box-decoration-break:clone;-webkit-box-decoration-break:clone;', 'Encryption')}
            </h1>
          </div>
          <div style="margin:0 60px ${isSquare ? 28 : 36}px;background:#fff;color:#111;border-top:16px solid #E10600;padding:${isSquare ? '26px 34px' : '32px 40px'};font-size:${isSquare ? 29 : 32}px;font-weight:500;line-height:1.42;">
            ${bodyCopy}
          </div>
          <div style="background:#E10600;display:flex;justify-content:space-between;padding:20px 60px;font-family:'Barlow Condensed',sans-serif;font-weight:700;font-size:40px;letter-spacing:0.1em;">
            <span>${esc((handle || '@KILNSTUDIO').toUpperCase())}</span>
            <span>${isLast ? 'AI • TECH • SAVE & FOLLOW' : 'AI • TECH • NEWS • SWIPE >>'}</span>
          </div>
        </div>
      `;
    }

    case 'lock_screen_alert': {
      const hPx = fitPx(slide.headline, 54, isSquare, 40);
      return `
        <div style="${rootStyle}padding:0 56px;background:radial-gradient(circle at 80% 15%,#5B34B8 0,transparent 45%),radial-gradient(circle at 10% 85%,#0E6B8C 0,transparent 50%),#0B1230;display:flex;flex-direction:column;align-items:center;font-family:'Inter',sans-serif;color:#fff;">
          <div style="margin-top:${isSquare ? 72 : 112}px;font-size:30px;font-weight:600;letter-spacing:0.12em;color:#CFE0FF;">${badgeText} • AI &amp; TECH</div>
          <div style="font-size:${isSquare ? 172 : 220}px;font-weight:300;line-height:1;margin-top:12px;letter-spacing:-0.03em;">9:41</div>
          <div style="margin-top:${isSquare ? 42 : 68}px;width:100%;box-sizing:border-box;background:rgba(255,255,255,0.18);border:1.5px solid rgba(255,255,255,0.22);border-radius:52px;padding:${isSquare ? '30px 36px' : '36px 40px'};">
            <div style="display:flex;align-items:center;gap:20px;font-size:26px;color:#E4ECFF;">
              <span style="width:52px;height:52px;border-radius:14px;background:#fff;color:#0B1230;font-weight:700;display:flex;align-items:center;justify-content:center;">K</span>
              <span style="font-weight:600;letter-spacing:0.06em;">KILN STUDIO</span>
              <span style="margin-left:auto;">now</span>
            </div>
            <div style="margin-top:24px;font-size:${hPx}px;font-weight:700;line-height:1.26;letter-spacing:-0.02em;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'background:rgba(255,255,255,0.24);border-radius:16px;padding:2px 12px;box-decoration-break:clone;-webkit-box-decoration-break:clone;', 'Encryption')}
            </div>
            <div style="margin-top:20px;font-size:${isSquare ? 29 : 32}px;line-height:1.42;color:#EAF0FF;">
              ${bodyCopy}
            </div>
          </div>
          <div style="margin-top:24px;width:92%;box-sizing:border-box;background:rgba(255,255,255,0.1);border-radius:48px;padding:26px 40px;font-size:28px;color:#D5E0FA;display:flex;justify-content:space-between;">
            <span>${cleanHandle}</span>
            <span>${isLast ? 'kiln-studioai.vercel.app' : `Swipe → ${stepStr}`}</span>
          </div>
          <div style="margin-top:auto;margin-bottom:${isSquare ? 30 : 44}px;width:280px;height:10px;border-radius:6px;background:#fff;"></div>
        </div>
      `;
    }

    case 'dev_feed': {
      const hPx = fitPx(slide.headline, 74, isSquare, 46);
      return `
        <div style="${rootStyle}padding:${isSquare ? 52 : 60}px;background:#0E1116;background-image:radial-gradient(circle at 0 0,#16304F 0,transparent 55%);display:flex;flex-direction:column;justify-content:center;font-family:'Inter',sans-serif;color:#E6EDF3;">
          <div style="background:#161B22;border:2px solid #30363D;border-radius:44px;padding:${isSquare ? 46 : 56}px;">
            <div style="display:flex;align-items:center;gap:24px;">
              <span style="width:96px;height:96px;border-radius:50%;background:linear-gradient(135deg,#58A6FF,#8B5CF6);display:flex;align-items:center;justify-content:center;font-weight:700;color:#0E1116;font-size:40px;flex-shrink:0;">K</span>
              <div>
                <div style="font-weight:700;font-size:32px;">Kiln Studio</div>
                <div style="font-size:28px;color:#9AA7B4;">${cleanHandle} · ${badgeText}</div>
              </div>
            </div>
            <div style="margin-top:${isSquare ? 32 : 44}px;font-size:${hPx}px;font-weight:700;line-height:1.16;letter-spacing:-0.02em;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'color:#58A6FF;', 'Encryption')}
            </div>
            <div style="margin-top:${isSquare ? 24 : 32}px;font-size:${isSquare ? 32 : 36}px;line-height:1.45;color:#C3CCD6;">
              ${bodyCopy}
            </div>
            <div style="margin-top:${isSquare ? 32 : 44}px;border:2px solid #30363D;border-radius:28px;padding:24px 32px;font-size:28px;color:#9AA7B4;display:flex;justify-content:space-between;">
              <span>kiln-studioai.vercel.app</span>
              <span>${stepSpaced}</span>
            </div>
            <div style="margin-top:${isSquare ? 28 : 40}px;display:flex;justify-content:space-between;padding:0 12px;">
              <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#9AA7B4" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 4h16v12H9l-5 4z"></path></svg>
              <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#9AA7B4" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9l4-4 4 4M8 5v9a3 3 0 003 3h5M20 15l-4 4-4-4M16 19V10a3 3 0 00-3-3H8"></path></svg>
              <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#9AA7B4" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20s-8-5-8-11a4.5 4.5 0 018-2.5A4.5 4.5 0 0120 9c0 6-8 11-8 11z"></path></svg>
              <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#9AA7B4" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12M7 8l5-5 5 5M5 14v6h14v-6"></path></svg>
            </div>
          </div>
        </div>
      `;
    }

    case 'blueprint': {
      const hPx = fitPx(slide.headline, 104, isSquare, 56);
      const pad = isSquare ? 52 : 60;
      return `
        <div style="${rootStyle}padding:${pad}px;background-color:#0F4C8A;background-image:linear-gradient(rgba(255,255,255,0.22) 2px,transparent 2px),linear-gradient(90deg,rgba(255,255,255,0.22) 2px,transparent 2px),linear-gradient(rgba(255,255,255,0.09) 2px,transparent 2px),linear-gradient(90deg,rgba(255,255,255,0.09) 2px,transparent 2px);background-size:200px 200px,200px 200px,40px 40px,40px 40px;display:flex;flex-direction:column;font-family:'Space Mono',monospace;color:#fff;">
          <div style="display:flex;justify-content:space-between;font-size:24px;letter-spacing:0.1em;">
            <span>KILN STUDIO / ${badgeText}</span>
            <span>SHEET ${stepStr}</span>
          </div>
          <div style="flex:1;display:flex;flex-direction:column;justify-content:center;gap:${isSquare ? 28 : 40}px;">
            <h1 style="margin:0;font-family:'Space Grotesk',sans-serif;font-weight:700;font-size:${hPx}px;line-height:1.24;letter-spacing:-0.02em;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'display:inline;border:4px dashed #fff;padding:2px 16px;box-decoration-break:clone;-webkit-box-decoration-break:clone;', 'Encryption')}
            </h1>
            <svg width="600" height="40" viewBox="0 0 300 20" aria-hidden="true"><path d="M2 10H298M2 3V17M298 3V17M2 10l8-4M2 10l8 4M298 10l-8-4M298 10l-8 4" stroke="#fff" fill="none" stroke-width="1.5"></path></svg>
            <p style="margin:0;font-size:${isSquare ? 26 : 28}px;line-height:1.6;color:#DCEBFF;max-width:820px;background:#0F4C8A;padding:12px 16px;">
              ${bodyCopy}
            </p>
          </div>
          <div style="display:grid;grid-template-columns:1.4fr 1fr 1fr;border:3px solid #fff;font-size:24px;background:#0F4C8A;">
            <span style="padding:20px 24px;border-right:3px solid #fff;">${esc((handle || '@KILNSTUDIO').toUpperCase())}</span>
            <span style="padding:20px 24px;border-right:3px solid #fff;">REV ${String(currentIndex + 1).padStart(2, '0')}</span>
            <span style="padding:20px 24px;">${badgeText}</span>
          </div>
        </div>
      `;
    }

    case 'front_page': {
      const hPx = fitPx(slide.headline, 102, isSquare, 54);
      const pad = isSquare ? '48px 58px' : '56px 64px';
      return `
        <div style="${rootStyle}padding:${pad};background:#E4E2DC;display:flex;flex-direction:column;color:#171717;">
          <div style="display:flex;justify-content:space-between;font-family:'Libre Franklin',sans-serif;font-size:20px;font-weight:700;letter-spacing:0.16em;text-transform:uppercase;">
            <span>Vol. 1</span>
            <span>${badgeText} Edition</span>
            <span>${stepSpaced}</span>
          </div>
          <div style="font-family:'UnifrakturCook',serif;font-weight:700;font-size:${isSquare ? 102 : 124}px;text-align:center;line-height:1.05;margin-top:18px;border-top:6px solid #171717;border-bottom:2px solid #171717;padding:12px 0;">
            The Kiln Daily
          </div>
          <div style="height:6px;background:#171717;margin-top:6px;"></div>
          <div style="flex:1;display:flex;flex-direction:column;justify-content:center;gap:${isSquare ? 24 : 36}px;">
            <h1 style="margin:0;font-family:'Abril Fatface',serif;font-weight:400;font-size:${hPx}px;line-height:1.26;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'background:#171717;color:#E4E2DC;padding:2px 14px;box-decoration-break:clone;-webkit-box-decoration-break:clone;', 'Encryption')}
            </h1>
            <div style="border-top:2px solid #171717;border-bottom:2px solid #171717;padding:${isSquare ? '22px 0' : '28px 0'};font-family:'Lora',serif;font-style:italic;font-size:${isSquare ? 29 : 32}px;line-height:1.55;">
              ${bodyCopy}
            </div>
          </div>
          <div style="display:flex;justify-content:space-between;font-family:'Libre Franklin',sans-serif;font-size:24px;font-weight:700;">
            <span>${cleanHandle}</span>
            <span>${isLast ? 'kiln-studioai.vercel.app' : 'Continued →'}</span>
          </div>
        </div>
      `;
    }

    case 'big_number': {
      const hPx = fitPx(slide.headline, 80, isSquare, 48);
      const numSize = isSquare ? 360 : 480;
      const slideNum = String(currentIndex + 1).padStart(2, '0');
      let bars = '';
      for (let i = 0; i < totalCount; i++) {
        const bg = i === currentIndex ? '#fff' : 'rgba(255,255,255,0.35)';
        bars += `<span style="width:68px;height:10px;background:${bg};"></span>`;
      }
      return `
        <div style="${rootStyle}padding:${isSquare ? 54 : 64}px;background:#2040FF;display:flex;flex-direction:column;font-family:'Archivo',sans-serif;color:#fff;">
          <div style="display:flex;justify-content:space-between;font-size:26px;font-weight:800;letter-spacing:0.14em;">
            <span>${badgeText}</span>
            <span>STORY</span>
          </div>
          <div style="font-family:'Anton',sans-serif;font-size:${numSize}px;line-height:0.94;color:transparent;-webkit-text-stroke:6px #fff;margin-top:8px;">
            ${slideNum}
          </div>
          <div style="flex:1;display:flex;flex-direction:column;justify-content:flex-end;gap:${isSquare ? 20 : 28}px;">
            <h1 style="margin:0;font-size:${hPx}px;font-weight:800;line-height:1.22;letter-spacing:-0.02em;">
              ${fmtHeadline(slide.headline, slide.highlight_word, 'background:#fff;color:#2040FF;padding:2px 14px;box-decoration-break:clone;-webkit-box-decoration-break:clone;', 'Encryption')}
            </h1>
            <p style="margin:0;font-size:${isSquare ? 29 : 32}px;line-height:1.45;font-weight:500;color:#E8ECFF;max-width:860px;">
              ${bodyCopy}
            </p>
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-top:${isSquare ? 28 : 44}px;">
            <span style="font-weight:800;font-size:28px;">${cleanHandle}</span>
            <div style="display:flex;gap:12px;">${bars}</div>
          </div>
        </div>
      `;
    }

    default:
      return '';
  }
}
