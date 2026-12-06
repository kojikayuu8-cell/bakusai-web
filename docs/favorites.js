/** 店舗ごとのキャスト登録: お気に入り / 入った（localStorage） */
(function (global) {
  const STORAGE_KEY = "nippori_heaven_cast_marks";
  const LEGACY_FAV_KEY = "nippori_heaven_favorites";

  const KINDS = {
    fav: {
      id: "fav",
      label: "お気に入り",
      onLabel: "お気に入りを解除",
      offLabel: "お気に入りに登録",
      onMark: "★",
      offMark: "☆",
      className: "is-fav",
    },
    visited: {
      id: "visited",
      label: "入った",
      onLabel: "入った登録を解除",
      offLabel: "入った女の子に登録",
      onMark: "入",
      offMark: "入",
      className: "is-visited",
    },
  };

  function currentShopId() {
    try {
      const shopApi = global.MitechoShop;
      if (shopApi && typeof shopApi.currentShop === "function") {
        return shopApi.currentShop() || "bra";
      }
    } catch (_) {
      /* ignore */
    }
    return "bra";
  }

  function emptyShop() {
    return { fav: [], visited: [] };
  }

  function migrateLegacy(all) {
    try {
      const raw = localStorage.getItem(LEGACY_FAV_KEY);
      if (!raw) return all;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return all;
      const next = { ...all };
      for (const [shopId, names] of Object.entries(parsed)) {
        if (!Array.isArray(names) || !names.length) continue;
        const slot = { ...(next[shopId] || emptyShop()) };
        const fav = Array.isArray(slot.fav) ? slot.fav.slice() : [];
        for (const n of names) {
          const name = String(n || "").trim();
          if (name && !fav.includes(name)) fav.push(name);
        }
        slot.fav = fav;
        next[shopId] = slot;
      }
      localStorage.removeItem(LEGACY_FAV_KEY);
      return next;
    } catch (_) {
      return all;
    }
  }

  function readAll() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      let all = {};
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") all = parsed;
      }
      all = migrateLegacy(all);
      return all;
    } catch (_) {
      return {};
    }
  }

  function writeAll(all) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(all));
    } catch (_) {
      /* quota / private mode */
    }
  }

  function normalizeKind(kind) {
    return KINDS[kind] ? kind : "fav";
  }

  function list(kind, shopId) {
    const k = normalizeKind(kind);
    const id = shopId || currentShopId();
    const slot = readAll()[id] || emptyShop();
    const names = slot[k];
    return Array.isArray(names) ? names.filter(Boolean) : [];
  }

  function isMarked(kind, name, shopId) {
    const n = String(name || "").trim();
    if (!n) return false;
    return list(kind, shopId).includes(n);
  }

  function setMarked(kind, name, on, shopId) {
    const k = normalizeKind(kind);
    const id = shopId || currentShopId();
    const n = String(name || "").trim();
    if (!n) return list(k, id);
    const all = readAll();
    const slot = { ...(all[id] || emptyShop()) };
    const cur = Array.isArray(slot[k]) ? slot[k].slice() : [];
    const idx = cur.indexOf(n);
    if (on) {
      if (idx < 0) cur.push(n);
    } else if (idx >= 0) {
      cur.splice(idx, 1);
    }
    slot[k] = cur;
    all[id] = slot;
    writeAll(all);
    return cur;
  }

  function toggle(kind, name, shopId) {
    const next = !isMarked(kind, name, shopId);
    setMarked(kind, name, next, shopId);
    return next;
  }

  function count(kind, shopId) {
    return list(kind, shopId).length;
  }

  function paintButton(btn, kind, on) {
    if (!btn) return;
    const meta = KINDS[normalizeKind(kind)];
    btn.classList.toggle("is-on", !!on);
    btn.classList.toggle(meta.className, !!on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    btn.title = on ? meta.onLabel : meta.offLabel;
    btn.setAttribute("aria-label", on ? meta.onLabel : meta.offLabel);
    const mark = btn.querySelector(".fav-mark");
    if (mark) mark.textContent = on ? meta.onMark : meta.offMark;
    const text = btn.querySelector(".fav-text");
    if (text) text.textContent = on ? "解除" : meta.label;
  }

  function makeButton(kind, name, { className = "", onChange } = {}) {
    const k = normalizeKind(kind);
    const meta = KINDS[k];
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `fav-toggle mark-${k}${className ? ` ${className}` : ""}`;
    btn.dataset.kind = k;
    btn.innerHTML = `<span class="fav-mark" aria-hidden="true">${meta.offMark}</span><span class="fav-text">${meta.label}</span>`;
    paintButton(btn, k, isMarked(k, name));
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const on = toggle(k, name);
      paintButton(btn, k, on);
      if (typeof onChange === "function") onChange(on, name, k);
      global.dispatchEvent(
        new CustomEvent("mitecho:marks-change", {
          detail: { kind: k, name, on, shopId: currentShopId() },
        })
      );
    });
    return btn;
  }

  function makeToolbar(name, { onChange } = {}) {
    const wrap = document.createElement("div");
    wrap.className = "cast-marks";
    wrap.appendChild(makeButton("fav", name, { onChange }));
    wrap.appendChild(makeButton("visited", name, { onChange }));
    return wrap;
  }

  // 互換エイリアス
  function listFav(shopId) {
    return list("fav", shopId);
  }
  function isFavorite(name, shopId) {
    return isMarked("fav", name, shopId);
  }
  function toggleFavorite(name, shopId) {
    return toggle("fav", name, shopId);
  }

  function exportWatchFavoritesPayload(extra = {}) {
    const all = readAll();
    const shops = {};
    const shopIds = new Set([
      ...Object.keys(all),
      "ayame",
      "bra",
      "kazarimado",
      "oshinoko",
      "gokujo",
    ]);
    for (const id of shopIds) {
      const slot = all[id] || emptyShop();
      const fav = Array.isArray(slot.fav)
        ? slot.fav.map((n) => String(n || "").trim()).filter(Boolean)
        : [];
      shops[id] = Array.from(new Set(fav));
    }
    return {
      updated_at: new Date().toISOString(),
      note: "Slack / Issue 通知は、ここに載った名前の出勤変化だけ送ります。",
      client: "bakusai-web",
      event: "favorites_update",
      shop_id: currentShopId(),
      shops,
      ...extra,
    };
  }

  function downloadWatchFavorites(filename = "watch_favorites.json") {
    const payload = exportWatchFavoritesPayload();
    const blob = new Blob([JSON.stringify(payload, null, 2) + "\n"], {
      type: "application/json;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return payload;
  }

  async function copyWatchFavoriteNames(shopId) {
    const id = shopId || currentShopId();
    const names = list("fav", id);
    const text = names.join("\n");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return names;
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    return names;
  }

  let syncConfPromise = null;
  let lastPushSig = "";
  let pushTimer = null;

  function loadSyncConf() {
    if (!syncConfPromise) {
      syncConfPromise = fetch("./data/favorites_sync.json", { cache: "no-store" })
        .then((res) => (res.ok ? res.json() : null))
        .catch(() => null);
    }
    return syncConfPromise;
  }

  async function pushWatchFavoritesRemote(opts = {}) {
    const force = !!opts.force;
    const eventName = opts.event || (force ? "page_open" : "favorites_update");
    const payload = exportWatchFavoritesPayload({
      event: eventName,
      opened_at: new Date().toISOString(),
    });
    const sig = `${eventName}|${JSON.stringify(payload.shops)}`;
    if (!force && sig === lastPushSig) return payload;
    const conf = await loadSyncConf();
    const url = conf && conf.inbox_url;
    if (!url) return payload;
    const body = JSON.stringify(payload);
    try {
      // ntfy.sh は CORS *。Content-Type は厳密に text/plain（charset 禁止）
      const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "text/plain" },
        body,
        mode: "cors",
        keepalive: true,
      });
      if (!res.ok) throw new Error(String(res.status));
      lastPushSig = sig;
      showSyncToast(true, payload);
      global.dispatchEvent(
        new CustomEvent("mitecho:favorites-synced", {
          detail: { ok: true, payload },
        })
      );
    } catch (err) {
      try {
        if (navigator.sendBeacon) {
          const ok = navigator.sendBeacon(
            url,
            new Blob([body], { type: "text/plain" })
          );
          if (!ok) throw new Error("beacon failed");
          lastPushSig = sig;
          showSyncToast(true, payload);
          global.dispatchEvent(
            new CustomEvent("mitecho:favorites-synced", {
              detail: { ok: true, via: "beacon", payload },
            })
          );
          return payload;
        }
        throw err;
      } catch (err2) {
        showSyncToast(false, payload, String(err2 && err2.message));
        global.dispatchEvent(
          new CustomEvent("mitecho:favorites-synced", {
            detail: { ok: false, error: String(err2 && err2.message) },
          })
        );
      }
    }
    return payload;
  }

  function showSyncToast(ok, payload, error) {
    try {
      let el = document.getElementById("favSyncToast");
      if (!el) {
        el = document.createElement("div");
        el.id = "favSyncToast";
        el.setAttribute("role", "status");
        el.style.cssText =
          "position:fixed;z-index:9999;left:50%;bottom:1.2rem;transform:translateX(-50%);" +
          "max-width:min(92vw,28rem);padding:0.65rem 0.9rem;border-radius:10px;" +
          "font:600 0.9rem/1.35 sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.18);";
        document.body.appendChild(el);
      }
      const shopId = (payload && payload.shop_id) || currentShopId();
      const n =
        (payload &&
          payload.shops &&
          Array.isArray(payload.shops[shopId]) &&
          payload.shops[shopId].length) ||
        0;
      if (ok) {
        el.style.background = "#e7f6ef";
        el.style.color = "#0f5c4c";
        el.style.border = "1px solid rgba(15,106,98,.35)";
        el.textContent = `通知同期OK（この店舗のお気に入り ${n} 名）`;
      } else {
        el.style.background = "#fdeceb";
        el.style.color = "#8a1f1f";
        el.style.border = "1px solid rgba(176,40,40,.35)";
        el.textContent =
          "通知同期NG（ntfy.sh がブロックされてる可能性）。広告ブロックで ntfy.sh を許可して再読み込みして。";
      }
      clearTimeout(showSyncToast._timer);
      showSyncToast._timer = setTimeout(() => {
        if (el && el.parentNode) el.remove();
      }, 6000);
    } catch (_) {
      /* ignore */
    }
  }

  function schedulePushWatchFavorites(delayMs = 200, opts = {}) {
    if (pushTimer) clearTimeout(pushTimer);
    pushTimer = setTimeout(() => {
      pushTimer = null;
      pushWatchFavoritesRemote(opts);
    }, delayMs);
  }

  global.addEventListener("mitecho:marks-change", (ev) => {
    if (ev && ev.detail && ev.detail.kind === "fav") {
      schedulePushWatchFavorites(120, { event: "favorites_update" });
    }
  });

  // ページを開いたら必ず ping（エージェントが開封を検知して返事する）
  schedulePushWatchFavorites(300, { force: true, event: "page_open" });

  global.MitechoFavorites = {
    STORAGE_KEY,
    KINDS,
    list,
    isMarked,
    setMarked,
    toggle,
    count,
    paintButton,
    makeButton,
    makeToolbar,
    listFav,
    isFavorite,
    toggleFavorite,
    currentShopId,
    exportWatchFavoritesPayload,
    downloadWatchFavorites,
    copyWatchFavoriteNames,
    pushWatchFavoritesRemote,
    schedulePushWatchFavorites,
  };
})(window);
