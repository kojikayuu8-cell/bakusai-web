/* Shared bakusai comment tree helpers */
(function (global) {
  function replyParentRes(body) {
    const m = String(body || "").match(/>>(\d+)/);
    return m ? Number(m[1]) : null;
  }

  function stripReplyMarkers(body) {
    return String(body || "")
      .replace(/^(?:[\s\u3000]*>>\d+)+/g, "")
      .replace(/^[\s\u3000]+/, "")
      .trimEnd();
  }

  function quoteKey(quote) {
    return String(quote || "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 180);
  }

  function commentTimeMs(c) {
    const raw = String((c && c.datetime) || "").trim();
    if (!raw) return Number.POSITIVE_INFINITY;
    const m = raw.match(
      /(\d{4})\/(\d{1,2})\/(\d{1,2})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?/
    );
    if (!m) return Number.POSITIVE_INFINITY;
    return Date.UTC(
      Number(m[1]),
      Number(m[2]) - 1,
      Number(m[3]),
      Number(m[4] || 0),
      Number(m[5] || 0),
      Number(m[6] || 0)
    );
  }

  function sortNodes(arr) {
    arr.sort((a, b) => {
      const ta = commentTimeMs(a);
      const tb = commentTimeMs(b);
      if (ta !== tb) return ta - tb; // 日付昇順（古い→新しい）
      const ra = Number(a.res);
      const rb = Number(b.res);
      const aRes = Number.isFinite(ra) ? ra : Number.POSITIVE_INFINITY;
      const bRes = Number.isFinite(rb) ? rb : Number.POSITIVE_INFINITY;
      if (aRes !== bRes) return aRes - bRes;
      return String(a.datetime || "").localeCompare(String(b.datetime || ""));
    });
    for (const n of arr) sortNodes(n._children || []);
  }

  function buildCommentForest(list) {
    const source = Array.isArray(list) ? list : [];
    const nodes = source.map((c, i) => ({
      ...c,
      _id: `${c.tid ?? "t"}:${c.res ?? "x"}:${i}`,
      _children: [],
      _synthetic: false,
      _hideQuote: false,
    }));

    const byTidRes = new Map();
    for (const n of nodes) {
      if (n.tid != null && n.res != null && !byTidRes.has(`${n.tid}:${n.res}`)) {
        byTidRes.set(`${n.tid}:${n.res}`, n);
      }
    }

    const pending = [];
    const attached = new Set();

    for (const n of nodes) {
      const parentRes = replyParentRes(n.body);
      if (parentRes == null || n.tid == null) {
        pending.push(n);
        continue;
      }
      const parent = byTidRes.get(`${n.tid}:${parentRes}`);
      if (parent && parent !== n) {
        parent._children.push(n);
        n._hideQuote = true;
        attached.add(n);
        continue;
      }
      pending.push(n);
    }

    const roots = [];
    const synthGroups = new Map();

    for (const n of pending) {
      if (attached.has(n)) continue;
      const parentRes = replyParentRes(n.body);
      const qk = quoteKey(n.quote);
      if (qk && (parentRes != null || qk.length >= 12)) {
        const key = `${n.tid ?? ""}|${parentRes ?? "q"}|${qk}`;
        if (!synthGroups.has(key)) synthGroups.set(key, []);
        synthGroups.get(key).push(n);
      } else {
        roots.push(n);
      }
    }

    for (const [key, kids] of synthGroups.entries()) {
      if (kids.length === 1 && !kids[0].quote) {
        roots.push(kids[0]);
        continue;
      }
      const sample = kids[0];
      const parentRes = replyParentRes(sample.body);
      let earliest = sample;
      for (const kid of kids) {
        if (commentTimeMs(kid) < commentTimeMs(earliest)) earliest = kid;
      }
      const synth = {
        body: sample.quote || "",
        quote: "",
        res: parentRes,
        tid: sample.tid,
        datetime: earliest.datetime || sample.datetime || "",
        thread_title: sample.thread_title || "",
        thread_url: "",
        names: [],
        score: null,
        score_method: "",
        cast_name: sample.cast_name || "",
        _id: `synth:${key}`,
        _children: kids,
        _synthetic: true,
        _hideQuote: true,
      };
      for (const kid of kids) kid._hideQuote = true;
      roots.push(synth);
    }

    sortNodes(roots);
    return roots;
  }

  function displayBody(c, { nested = false } = {}) {
    const raw = c && c.body != null ? String(c.body) : "";
    if (nested || (c && c._synthetic)) return stripReplyMarkers(raw) || raw;
    return raw;
  }

  global.MitechoComments = {
    replyParentRes,
    stripReplyMarkers,
    commentTimeMs,
    buildCommentForest,
    displayBody,
  };
})(typeof window !== "undefined" ? window : globalThis);
