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

  /** 半角/全角スペース区切りの検索語（空は除く） */
  function queryTerms(q) {
    let s = String(q || "").trim();
    if (!s) return [];
    try {
      s = s.normalize("NFKC");
    } catch (_) {
      /* ignore */
    }
    // NFKC 後も残る空白・全角スペースで分割
    return s
      .split(/[\s\u3000]+/)
      .map((part) => normalize(part))
      .filter(Boolean);
  }

  function termInNormalizedBlob(term, rawBlob) {
    const t = String(term || "");
    if (!t) return true;
    const hay = normalize(rawBlob);
    if ([...t].length <= 2) {
      // 短い語は「ではない」「わからない」への誤爆を抑える
      const esc = t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      return new RegExp(
        `(?<![ぁ-んァ-ヶーa-z0-9])${esc}(?![ぁ-んァ-ヶーa-z0-9])`
      ).test(hay);
    }
    return hay.includes(t);
  }

  function blobMatchesTerms(blob, terms) {
    if (!terms.length) return true;
    return terms.every((t) => termInNormalizedBlob(t, blob));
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

  function collectNormRanges(norm, map, needle) {
    const ranges = [];
    if (!needle || !norm || !map.length) return ranges;
    let from = 0;
    while (from <= norm.length) {
      const idx = norm.indexOf(needle, from);
      if (idx < 0) break;
      const endNorm = idx + needle.length - 1;
      if (endNorm >= map.length) break;
      ranges.push([map[idx], map[endNorm] + 1]);
      from = idx + Math.max(1, needle.length);
    }
    return ranges;
  }

  /**
   * Escape + wrap hits.
   * terms: string | string[] | Array<{ q: string, className?: string }>
   * Longer needles win when ranges overlap.
   */
  function highlightHtml(text, terms, escapeHtml) {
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
    if (!orig) return esc(orig);

    const rawTerms = Array.isArray(terms) ? terms : terms ? [terms] : [];
    const prepared = [];
    for (const t of rawTerms) {
      if (t == null) continue;
      if (typeof t === "string") {
        const needle = normalize(t);
        if (needle) prepared.push({ needle, className: "search-hit", raw: t });
      } else if (typeof t === "object") {
        const needle = normalize(t.q || t.query || "");
        if (needle) {
          prepared.push({
            needle,
            className: t.className || "search-hit",
            raw: t.q || t.query || "",
          });
        }
      }
    }
    if (!prepared.length) return esc(orig);

    prepared.sort((a, b) => b.needle.length - a.needle.length);
    const { norm, map } = buildNormMap(orig);
    const tagged = [];
    for (const term of prepared) {
      for (const [a, b] of collectNormRanges(norm, map, term.needle)) {
        tagged.push({ a, b, className: term.className, len: term.needle.length });
      }
    }
    tagged.sort((x, y) => x.a - y.a || y.len - x.len || y.b - x.b);

    const chosen = [];
    for (const hit of tagged) {
      if (chosen.some((c) => !(hit.b <= c.a || hit.a >= c.b))) continue;
      chosen.push(hit);
    }
    chosen.sort((x, y) => x.a - y.a);
    if (!chosen.length) return esc(orig);

    let html = "";
    let cursor = 0;
    for (const hit of chosen) {
      html += esc(orig.slice(cursor, hit.a));
      html += `<mark class="${hit.className}">${esc(
        orig.slice(hit.a, hit.b)
      )}</mark>`;
      cursor = hit.b;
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
    const terms = queryTerms(q);
    if (!terms.length) return true;
    const hay = [
      normalize(name),
      ...aliasesFor(data, name).map((a) => normalize(a)),
    ].join("\n");
    // 複数語は名前側も AND（「はな みずき」など）
    return terms.every((t) => hay.includes(t));
  }

  function commentTextMatches(c, q) {
    const terms = queryTerms(q);
    if (!terms.length) return true;
    const blob = `${c.body || ""}\n${c.quote || ""}\n${c.thread_title || ""}`;
    return blobMatchesTerms(blob, terms);
  }

  function castHasCommentHit(data, name, q) {
    const terms = queryTerms(q);
    if (!terms.length) return false;
    const aliases = aliasesFor(data, name);
    const nameTerms = terms.filter((t) => {
      const hay = [
        normalize(name),
        ...aliases.map((a) => normalize(a)),
      ].join("\n");
      return hay.includes(t);
    });
    const contentTerms = terms.filter((t) => !nameTerms.includes(t));
    return (data.comments || []).some((c) => {
      const blob = `${c.body || ""}\n${c.quote || ""}`;
      const named =
        (c.names || []).includes(name) ||
        aliases.some((a) => aliasInText(a, blob));
      if (!named) return false;
      // キャスト名に当たる語は本文必須にしない（「ハナ サービス」→ ハナミズキのサービス言及）
      const need = contentTerms.length ? contentTerms : terms;
      return blobMatchesTerms(
        `${blob}\n${c.thread_title || ""}`,
        need
      );
    });
  }

  function castMatches(data, name, q) {
    const terms = queryTerms(q);
    if (!terms.length) return true;
    return nameMatches(data, name, q) || castHasCommentHit(data, name, q);
  }

  function contentTermsForCast(data, castName, q) {
    const terms = queryTerms(q);
    if (!terms.length || !castName) return terms;
    const aliases = aliasesFor(data, castName);
    const hay = [
      normalize(castName),
      ...aliases.map((a) => normalize(a)),
    ].join("\n");
    const nameTerms = terms.filter((t) => hay.includes(t));
    const contentTerms = terms.filter((t) => !nameTerms.includes(t));
    return contentTerms.length ? contentTerms : terms;
  }

  function filterComments(list, q, castName, data) {
    const terms = queryTerms(q);
    if (!terms.length) return list;
    const need =
      castName && data ? contentTermsForCast(data, castName, q) : terms;
    return list.filter((c) =>
      blobMatchesTerms(
        `${c.body || ""}\n${c.quote || ""}\n${c.thread_title || ""}`,
        need
      )
    );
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
    const terms = queryTerms(q);
    if (!terms.length) return [];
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
    if (!queryTerms(q).length) return commentsForCompat(data, name).length;
    return filterComments(commentsForCompat(data, name), q, name, data).length;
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
      const a = samples[0];
      const b = samples[1] || "サービス";
      return `コメント検索（例: ${a}　${b} ※スペースでAND）`;
    }
    return "コメント検索（スペース区切りでAND）";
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
    queryTerms,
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
