// Παράθυρο βοήθειας: εμφανίζει τον Οδηγό Χρήσης (markdown) που φέρνει το IPC `get-user-guide`.
// Αυτόνομος, μικρός renderer — όλο το κείμενο περνά από escape ΠΡΙΝ προστεθεί οποιοδήποτε markup,
// οπότε δεν εκτελείται HTML/JS που τυχόν υπάρχει μέσα στο markdown.

const esc = (s) => String(s)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// GitHub-style slug (ίδιος κανόνας με τους συνδέσμους «#…» του οδηγού): πεζά, αφαίρεση σημείων
// στίξης, κενά → «-». Τα ελληνικά γράμματα και οι τόνοι μένουν.
export function slugify(text) {
  return String(text).toLowerCase()
    .replace(/[`*_~]/g, '')
    .replace(/[^\p{L}\p{N}\s-]/gu, '')
    .trim().replace(/\s/g, '-');
}

// Inline: `code`, **bold**, *em*, [text](url). Τα code spans προστατεύονται πρώτα.
function inline(raw) {
  const codes = [];
  let s = String(raw).replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  s = esc(s);
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/(^|[\s(])\*([^*\s][^*]*)\*(?=[\s).,;:]|$)/g, '$1<em>$2</em>');
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, text, url) => {
    if (url.startsWith('#')) return `<a data-anchor="${url.slice(1)}">${text}</a>`;
    if (/^https?:\/\//.test(url)) return `<a data-ext="${url}">${text}</a>`;
    return text;  // σύνδεσμος σε αρχείο του repo — δεν έχει νόημα μέσα στην εφαρμογή
  });
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${esc(codes[Number(i)])}</code>`);
}

function splitRow(line) {
  let t = line.trim();
  if (t.startsWith('|')) t = t.slice(1);
  if (t.endsWith('|')) t = t.slice(0, -1);
  return t.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, '|'));
}

export function renderMarkdown(md) {
  const lines = String(md).replace(/\r\n?/g, '\n').split('\n');
  const out = [];
  const headings = [];
  const seen = new Map();
  let i = 0;

  const uniqueId = (text) => {
    const base = slugify(text) || 'sec';
    const n = seen.get(base) || 0;
    seen.set(base, n + 1);
    return n ? `${base}-${n}` : base;
  };

  while (i < lines.length) {
    const line = lines[i];

    if (/^```/.test(line)) {                                   // κώδικας
      const buf = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push(`<pre><code>${esc(buf.join('\n'))}</code></pre>`);
      continue;
    }

    const h = line.match(/^(#{1,4})\s+(.*)$/);                  // επικεφαλίδα
    if (h) {
      const level = h[1].length;
      const id = uniqueId(h[2]);
      headings.push({ level, id, text: h[2].replace(/[`*]/g, '') });
      out.push(`<h${level} id="${id}">${inline(h[2])}</h${level}>`);
      i++;
      continue;
    }

    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { out.push('<hr>'); i++; continue; }

    if (/^\s*\|/.test(line) && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] || '')) {   // πίνακας
      const head = splitRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(splitRow(lines[i++]));
      out.push('<table><thead><tr>' + head.map((c) => `<th>${inline(c)}</th>`).join('') + '</tr></thead><tbody>' +
        rows.map((r) => '<tr>' + r.map((c) => `<td>${inline(c)}</td>`).join('') + '</tr>').join('') + '</tbody></table>');
      continue;
    }

    if (/^\s*>/.test(line)) {                                   // παράθεση
      const buf = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) buf.push(lines[i++].replace(/^\s*>\s?/, ''));
      out.push(`<blockquote>${buf.map((l) => (l.trim() ? `<p>${inline(l)}</p>` : '')).join('')}</blockquote>`);
      continue;
    }

    const li = line.match(/^(\s*)([-*]|\d+\.)\s+(.*)$/);        // λίστα (επίπεδη, με συνέχεια γραμμών)
    if (li) {
      const ordered = /\d/.test(li[2]);
      const items = [];
      while (i < lines.length) {
        const m = lines[i].match(/^(\s*)([-*]|\d+\.)\s+(.*)$/);
        if (m) { items.push(m[3]); i++; continue; }
        if (lines[i].trim() && /^\s{2,}\S/.test(lines[i]) && items.length) { items[items.length - 1] += ' ' + lines[i].trim(); i++; continue; }
        break;
      }
      const tag = ordered ? 'ol' : 'ul';
      out.push(`<${tag}>${items.map((t) => `<li>${inline(t)}</li>`).join('')}</${tag}>`);
      continue;
    }

    if (!line.trim()) { i++; continue; }

    const buf = [line.trim()];                                  // παράγραφος
    i++;
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|\s*>|\s*\||\s*([-*]|\d+\.)\s|\s*(-{3,}|\*{3,})\s*$)/.test(lines[i])) {
      buf.push(lines[i++].trim());
    }
    out.push(`<p>${inline(buf.join(' '))}</p>`);
  }
  return { html: out.join('\n'), headings };
}

async function main() {
  const doc = document.getElementById('doc');
  const tocList = document.getElementById('toc-list');
  const content = document.getElementById('content');

  const [guide, version] = await Promise.all([
    window.api.getUserGuide(),
    window.api.getAppVersion().catch(() => ''),
  ]);
  document.getElementById('toc-version').textContent = version ? `ExpVault+ ${version}` : '';
  if (!guide?.ok) {
    doc.innerHTML = `<div id="err">${esc(guide?.error || 'Δεν ήταν δυνατή η φόρτωση του οδηγού.')}</div>`;
    return;
  }

  const { html, headings } = renderMarkdown(guide.content);
  doc.innerHTML = html;

  const sections = headings.filter((h) => h.level <= 2);
  tocList.innerHTML = sections
    .map((h) => `<a data-anchor="${h.id}" class="lvl${h.level}">${esc(h.text)}</a>`).join('');

  const goTo = (id) => {
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ block: 'start' });
  };
  document.addEventListener('click', (e) => {
    const a = e.target.closest('a');
    if (!a) return;
    e.preventDefault();
    if (a.dataset.anchor) goTo(a.dataset.anchor);
    else if (a.dataset.ext) window.api.openExternal(a.dataset.ext);
  });

  document.getElementById('toc-filter').addEventListener('input', (e) => {
    const q = e.target.value.trim().toLowerCase();
    tocList.querySelectorAll('a').forEach((a) => {
      a.style.display = !q || a.textContent.toLowerCase().includes(q) ? '' : 'none';
    });
  });

  // Επισήμανση της τρέχουσας ενότητας στο ευρετήριο
  const links = [...tocList.querySelectorAll('a')];
  const onScroll = () => {
    let current = null;
    for (const h of sections) {
      const el = document.getElementById(h.id);
      if (el && el.getBoundingClientRect().top - 80 <= 0) current = h.id;
    }
    links.forEach((a) => a.classList.toggle('active', a.dataset.anchor === current));
  };
  content.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}

// Όταν φορτώνεται από το παράθυρο βοήθειας (όχι από δοκιμές)
if (typeof window !== 'undefined' && window.api?.getUserGuide) main();
