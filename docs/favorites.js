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

  function exportWatchFavoritesPayload() {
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
      shops,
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

  function pushWatchFavoritesViaForm(url, payload) {
    // クロスオリジン form POST は CORS 不要（hidden iframe へ投げる）
    const iframeName = "mitechoFavSyncFrame";
    let iframe = document.querySelector(`iframe[name="${iframeName}"]`);
    if (!iframe) {
      iframe = document.createElement("iframe");
      iframe.name = iframeName;
      iframe.title = "favorites-sync";
      iframe.setAttribute("aria-hidden", "true");
      iframe.style.cssText =
        "position:absolute;width:0;height:0;border:0;visibility:hidden";
      document.body.appendChild(iframe);
    }
    const form = document.createElement("form");
    form.method = "POST";
    form.action = url;
    form.target = iframeName;
    form.acceptCharset = "UTF-8";
    form.style.display = "none";
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = "payload";
    input.value = JSON.stringify(payload);
    form.appendChild(input);
    document.body.appendChild(form);
    form.submit();
    setTimeout(() => form.remove(), 3000);
  }

  async function pushWatchFavoritesRemote() {
    const payload = exportWatchFavoritesPayload();
    const sig = JSON.stringify(payload.shops);
    if (sig === lastPushSig) return payload;
    const conf = await loadSyncConf();
    const url = conf && conf.inbox_url;
    if (!url) return payload;
    try {
      pushWatchFavoritesViaForm(url, payload);
      // 予備: text/plain beacon（厳密に text/plain。charset 禁止）
      if (navigator.sendBeacon) {
        navigator.sendBeacon(
          url,
          new Blob([JSON.stringify(payload)], { type: "text/plain" })
        );
      }
      lastPushSig = sig;
      global.dispatchEvent(
        new CustomEvent("mitecho:favorites-synced", {
          detail: { ok: true, payload },
        })
      );
    } catch (err) {
      global.dispatchEvent(
        new CustomEvent("mitecho:favorites-synced", {
          detail: { ok: false, error: String(err && err.message) },
        })
      );
    }
    return payload;
  }

  function schedulePushWatchFavorites(delayMs = 200) {
    if (pushTimer) clearTimeout(pushTimer);
    pushTimer = setTimeout(() => {
      pushTimer = null;
      pushWatchFavoritesRemote();
    }, delayMs);
  }

  global.addEventListener("mitecho:marks-change", (ev) => {
    if (ev && ev.detail && ev.detail.kind === "fav") {
      schedulePushWatchFavorites(120);
    }
  });

  // ページを開いただけで端末のお気に入りを吸い上げる
  schedulePushWatchFavorites(400);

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
