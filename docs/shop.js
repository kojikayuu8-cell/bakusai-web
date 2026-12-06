/** 店舗切替: ?shop=bra|kazarimado|ayame|oshinoko|gokujo （localStorage に記憶） */
(function (global) {
  const DEFAULT_SHOP = "bra";
  const KEY = "nippori_heaven_shop";
  const APP_PAGES = new Set(["index", "staff", "rank"]);

  /**
   * サイト根（末尾スラッシュ付き）。
   * Cloudflare の /staff/ や /rank でも /staff/ をベースにしない。
   * GitHub Pages の /repo/ 配下も維持する。
   */
  function siteBase() {
    let path = location.pathname || "/";
    path = path.replace(/\/(index|staff|rank)(\.html)?\/?$/i, "/");
    path = path.replace(/\/[^/]+\.html?$/i, "/");
    if (!path.endsWith("/")) path += "/";
    return path;
  }

  /** いま表示中のアプリページ（index.html / staff.html / rank.html） */
  function currentPageFile() {
    const raw = (location.pathname || "/").replace(/\/+$/, "");
    const seg = (raw.split("/").pop() || "index").toLowerCase();
    const name = seg.replace(/\.html?$/i, "") || "index";
    if (APP_PAGES.has(name)) return `${name}.html`;
    return "index.html";
  }

  function pageUrl(file, shop, hash, params) {
    const url = new URL(siteBase() + (file || "index.html"), location.origin);
    if (params) {
      Object.entries(params).forEach(([key, value]) => {
        if (value == null || value === "") return;
        url.searchParams.set(key, String(value));
      });
    }
    if (shop) url.searchParams.set("shop", shop);
    if (hash) url.hash = hash.startsWith("#") ? hash : `#${hash}`;
    return url.pathname + url.search + url.hash;
  }

  function currentShop() {
    const q = new URLSearchParams(location.search).get("shop");
    if (q) {
      try {
        localStorage.setItem(KEY, q);
      } catch (_) {
        /* ignore */
      }
      return q;
    }
    try {
      return localStorage.getItem(KEY) || DEFAULT_SHOP;
    } catch (_) {
      return DEFAULT_SHOP;
    }
  }

  function dataUrl(shop) {
    const id = shop || currentShop();
    // siteBase 付きのルート相対にして、/bakusai-web（スラッシュ無し）でも
    // /data/... に飛ばないようにする
    return `${siteBase()}data/${id}.json`;
  }

  function withShop(href) {
    const shop = currentShop();
    const raw = href || "index.html";
    if (raw.startsWith("#")) {
      return pageUrl("index.html", shop, raw);
    }
    const url = new URL(raw, location.origin + siteBase());
    const seg = (url.pathname.replace(/\/+$/, "").split("/").pop() || "index")
      .toLowerCase()
      .replace(/\.html?$/i, "");
    const known = APP_PAGES.has(seg) ? `${seg}.html` : "index.html";
    // name など既存クエリを残し、shop だけ現在店舗で上書きする
    const params = {};
    url.searchParams.forEach((value, key) => {
      if (key === "shop") return;
      params[key] = value;
    });
    return pageUrl(known, shop, url.hash || "", params);
  }

  async function loadShops() {
    try {
      const res = await fetch(`${siteBase()}data/shops.json`, {
        cache: "no-store",
      });
      if (!res.ok) return [];
      return await res.json();
    } catch (_) {
      return [];
    }
  }

  const CATEGORY_ORDER = ["デリヘル", "ソープ", "メンエス"];

  function groupShopsByCategory(shops) {
    const buckets = new Map(CATEGORY_ORDER.map((c) => [c, []]));
    const extras = [];
    shops.forEach((s) => {
      const cat = s.category || "デリヘル";
      if (buckets.has(cat)) buckets.get(cat).push(s);
      else extras.push(s);
    });
    const groups = CATEGORY_ORDER.filter((c) => buckets.get(c).length).map(
      (c) => ({ category: c, shops: buckets.get(c) })
    );
    if (extras.length) groups.push({ category: "その他", shops: extras });
    return groups;
  }

  function renderShopSwitch(containerId) {
    const el = document.getElementById(containerId);
    if (!el) return Promise.resolve();
    const active = currentShop();
    return loadShops().then((shops) => {
      if (!shops.length) {
        el.innerHTML = "";
        return;
      }
      el.className = "shop-switch";
      el.setAttribute("aria-label", "店舗切替");
      // いまのページ種を保ったまま shop だけ差し替え（/staff/ でも staff.html）
      const file = currentPageFile();
      el.innerHTML = groupShopsByCategory(shops)
        .map((group) => {
          const chips = group.shops
            .map((s) => {
              const href = pageUrl(file, s.id, location.hash || "");
              const cls = s.id === active ? "shop-chip active" : "shop-chip";
              return `<a class="${cls}" href="${href}">${escape(
                s.short_name || s.name
              )}</a>`;
            })
            .join("");
          return `<div class="shop-cat" data-category="${escape(
            group.category
          )}"><span class="shop-cat-label">${escape(
            group.category
          )}</span><div class="shop-cat-chips">${chips}</div></div>`;
        })
        .join("");
    });
  }

  function escape(s) {
    return String(s)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function rewriteInternalLinks() {
    document.querySelectorAll("a[href]").forEach((a) => {
      const href = a.getAttribute("href") || "";
      if (a.classList.contains("shop-chip")) return;
      if (a.classList.contains("bakusai-link")) return;
      if (a.classList.contains("cast-bakusai")) return;
      if (a.classList.contains("cast-photo-link")) return;
      if (a.classList.contains("hit-cast")) return;
      if (a.classList.contains("comment-cast")) return;
      if (a.classList.contains("rank-bakusai")) return;
      if (a.classList.contains("comment-open")) return;
      if (a.classList.contains("comment-res")) return;
      if (href.startsWith("http") || href.startsWith("mailto:")) return;
      const isInternal =
        href.startsWith("#") ||
        href === "index.html" ||
        href.startsWith("index.html") ||
        href.startsWith("staff.html") ||
        href.startsWith("rank.html") ||
        href === "#board" ||
        href === "#today" ||
        href === "#week" ||
        href === "#fav" ||
        href === "#visited";
      if (!isInternal) return;
      a.setAttribute("href", withShop(href));
    });
  }

  /** 店舗ごとのヒーロー左右カット（雰囲気生成 / ポーズ系） */
  const HERO_SETS = {
    bra: {
      left: "assets/hero/bra-l.jpg",
      right: "assets/hero/bra-r.jpg",
      style: "glow",
    },
    kazarimado: {
      left: "assets/hero/kazarimado-l.jpg",
      right: "assets/hero/kazarimado-r.jpg",
      style: "pose",
    },
    ayame: {
      left: "assets/hero/ayame-l.jpg",
      right: "assets/hero/ayame-r.jpg",
      style: "mspread",
    },
    oshinoko: {
      left: "assets/hero/oshinoko-l.jpg",
      right: "assets/hero/oshinoko-r.jpg",
      style: "glow",
    },
    gokujo: {
      left: "assets/hero/gokujo-l.jpg",
      right: "assets/hero/gokujo-r.jpg",
      style: "pose",
    },
  };

  function applyHeroForShop(shopId) {
    const hero = document.getElementById("hero");
    const left = document.getElementById("heroShotL");
    const right = document.getElementById("heroShotR");
    if (!hero || !left || !right) return;
    const id = shopId || currentShop() || DEFAULT_SHOP;
    const set = HERO_SETS[id] || HERO_SETS[DEFAULT_SHOP];
    const base = siteBase();
    const leftSrc = base + set.left;
    const rightSrc = base + set.right;
    if (left.getAttribute("src") !== leftSrc) left.setAttribute("src", leftSrc);
    if (right.getAttribute("src") !== rightSrc) {
      right.setAttribute("src", rightSrc);
    }
    hero.dataset.shop = id;
    hero.dataset.heroStyle = set.style || "glow";
  }

  global.MitechoShop = {
    siteBase,
    currentPageFile,
    currentShop,
    dataUrl,
    withShop,
    pageUrl,
    renderShopSwitch,
    rewriteInternalLinks,
    applyHeroForShop,
    HERO_SETS,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => applyHeroForShop());
  } else {
    applyHeroForShop();
  }
})(window);
