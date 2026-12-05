/** キャスト名・別名・コメント本文のキーワード検索 */
(function (global) {
  function kanaToHiragana(s) {
    return String(s || "").replace(/[\u30a1-\u30f6]/g, (ch) =>
      String.fromCharCode(ch.charCodeAt(0) - 0x60)
    );
  }

  function normalize(q) {
    let s = String(q || "").trim();
    try {
      s = s.normalize("NFKC");
    } catch (_) {
      /* ignore */
    }
    s = kanaToHiragana(s).toLowerCase();
    s = s.replace(/\s+/g, " ");
    return s;
  }

  function buildNormMap(text) {
    const orig = String(text || "");
    let norm = "";
    const map = [];
    let lastWasSpace = false;
    for (let i = 0; i < orig.length; i++) {
      let piece = orig[i];
      try {
        piece = piece.normalize("NFKC");
      } catch (_) {
        /* ignore */
      }
      piece = kanaToHiragana(piece).toLowerCase();
      for (let j = 0; j < piece.length; j++) {
        let ch = piece[j];
        if (/\s/.test(ch)) {
          if (lastWasSpace) continue;
          ch = " ";
          lastWasSpace = true;
        } else {
          lastWasSpace = false;
        }
        map.push(i);
        norm += ch;
      }
    }
    return { norm, map };
  }

  function mergeRanges(ranges) {
    if (!ranges.length) return [];
    ranges.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const out = [ranges[0].slice()];
    for (let i = 1; i < ranges.length; i++) {
      const cur = ranges[i];
      const last = out[out.length - 1];
      if (cur[0] <= last[1]) last[1] = Math.max(last[1], cur[1]);
      else out.push(cur.slice());
    }
    return out;
  }

  /** Escape + wrap normalized keyword hits in <mark class="search-hit"> */
  function highlightHtml(text, q, escapeHtml) {
    const esc =
      typeof escapeHtml === "function"
        ? escapeHtml
        : (s) =>
            String(s)
              .replaceAll("&", "&amp;")
              .replaceAll("<", "&lt;")
              .replaceAll(">", "&gt;")
              .replaceAll('"', "&quot;");
    const orig = String(text || "");
    const needle = normalize(q);
    if (!needle || !orig) return esc(orig);

    const { norm, map } = buildNormMap(orig);
    const ranges = [];
    let from = 0;
    while (from <= norm.length) {
      const idx = norm.indexOf(needle, from);
      if (idx < 0) break;
      const endNorm = idx + needle.length - 1;
      if (endNorm >= map.length) break;
      const startOrig = map[idx];
      const endOrig = map[endNorm] + 1;
      ranges.push([startOrig, endOrig]);
      from = idx + Math.max(1, needle.length);
    }

    const merged = mergeRanges(ranges);
    if (!merged.length) return esc(orig);

    let html = "";
    let cursor = 0;
    for (const [a, b] of merged) {
      html += esc(orig.slice(cursor, a));
      html += `<mark class="search-hit">${esc(orig.slice(a, b))}</mark>`;
      cursor = b;
    }
    html += esc(orig.slice(cursor));
    return html;
  }

  function aliasesFor(data, name) {
    const raw = (data.aliases && data.aliases[name]) || [name];
    return raw.map((a) => String(a));
  }

  function aliasInText(alias, text) {
    const kw = String(alias || "").trim();
    const blob = String(text || "");
    if (!kw || !blob) return false;
    if ([...kw].length <= 2) {
      const esc = kw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      return new RegExp(
        `(?<![ぁ-んァ-ヶー一-龥A-Za-z0-9])${esc}(?![ぁ-んァ-ヶー一-龥A-Za-z0-9])`
      ).test(blob);
    }
    return blob.includes(kw);
  }

  function nameMatches(data, name, q) {
    if (!q) return true;
    const needle = normalize(q);
    if (!needle) return true;
    if (normalize(name).includes(needle)) return true;
    return aliasesFor(data, name).some((a) => normalize(a).includes(needle));
  }

  function commentTextMatches(c, q) {
    const needle = normalize(q);
    if (!needle) return true;
    const blob = `${c.body || ""}\n${c.quote || ""}\n${c.thread_title || ""}`;
    return normalize(blob).includes(needle);
  }

  function castHasCommentHit(data, name, q) {
    const needle = normalize(q);
    if (!needle) return false;
    const aliases = aliasesFor(data, name);
    return (data.comments || []).some((c) => {
      const blob = `${c.body || ""}\n${c.quote || ""}`;
      const named =
        (c.names || []).includes(name) ||
        aliases.some((a) => aliasInText(a, blob));
      if (!named) return false;
      return commentTextMatches(c, q);
    });
  }

  function castMatches(data, name, q) {
    if (!normalize(q)) return true;
    return nameMatches(data, name, q) || castHasCommentHit(data, name, q);
  }

  function filterComments(list, q) {
    if (!normalize(q)) return list;
    return list.filter((c) => commentTextMatches(c, q));
  }

  function primaryCastName(data, c) {
    const names = c.names || [];
    if (names.length) return names[0];
    // fallback: longest alias hit in body (短い略称の誤爆を避ける)
    const blob = `${c.body || ""}\n${c.quote || ""}`;
    let best = "";
    let bestLen = -1;
    for (const [canon, aliases] of Object.entries(data.aliases || {})) {
      for (const a of aliases || []) {
        if (!a || !aliasInText(a, blob)) continue;
        const len = [...String(a)].length;
        if (len > bestLen) {
          best = canon;
          bestLen = len;
        }
      }
    }
    return best;
  }

  /** 店舗全体からコメント本文ヒットを集める */
  function searchComments(data, q, limit = 80) {
    const needle = normalize(q);
    if (!needle) return [];
    const out = [];
    for (const c of data.comments || []) {
      if (!commentTextMatches(c, q)) continue;
      out.push({
        ...c,
        cast_name: primaryCastName(data, c),
      });
      if (out.length >= limit) break;
    }
    return out;
  }

  function countCommentHits(data, name, q) {
    if (!normalize(q)) return commentsForCompat(data, name).length;
    return filterComments(commentsForCompat(data, name), q).length;
  }

  function commentsForCompat(data, name) {
    const aliases = aliasesFor(data, name);
    return (data.comments || []).filter((c) => {
      if ((c.names || []).includes(name)) return true;
      const blob = `${c.body || ""}\n${c.quote || ""}`;
      return aliases.some((a) => aliasInText(a, blob));
    });
  }

  function placeholderFor(shop) {
    const samples = (shop && shop.search_placeholders) || [];
    if (samples.length) {
      return `コメント検索（例: ${samples.slice(0, 3).join("、")}）`;
    }
    return "コメント本文をキーワード検索";
  }

  function bindSearchBox(input, onChange) {
    if (!input) return;
    let timer = null;
    let composing = false;
    const fire = () => onChange(input.value || "");
    const schedule = () => {
      clearTimeout(timer);
      timer = setTimeout(fire, 120);
    };
    input.addEventListener("compositionstart", () => {
      composing = true;
    });
    input.addEventListener("compositionend", () => {
      composing = false;
      schedule();
    });
    input.addEventListener("input", () => {
      if (composing) return;
      schedule();
    });
    input.addEventListener("search", () => {
      clearTimeout(timer);
      fire();
    });
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        clearTimeout(timer);
        fire();
      }
      if (ev.key === "Escape") {
        input.value = "";
        clearTimeout(timer);
        fire();
      }
    });
  }

  function syncQueryParam(q) {
    const url = new URL(location.href);
    const needle = String(q || "").trim();
    if (needle) url.searchParams.set("q", needle);
    else url.searchParams.delete("q");
    history.replaceState(null, "", url.pathname + url.search + url.hash);
  }

  global.MitechoSearch = {
    normalize,
    nameMatches,
    castMatches,
    filterComments,
    searchComments,
    countCommentHits,
    highlightHtml,
    placeholderFor,
    bindSearchBox,
    syncQueryParam,
  };
})(window);
