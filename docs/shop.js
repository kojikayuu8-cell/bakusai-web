/** 店舗切替: ?shop=bra|kazarimado （localStorage に記憶） */
(function (global) {
  const DEFAULT_SHOP = "bra";
  const KEY = "nippori_heaven_shop";

  /** GitHub Pages の /repo/ 配下でも壊れないベースパス（末尾スラッシュ付き） */
  function siteBase() {
    const path = location.pathname || "/";
    if (/\.html?$/i.test(path)) {
      return path.replace(/[^/]+$/, "");
    }
    return path.endsWith("/") ? path : `${path}/`;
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
    const file = (url.pathname.split("/").pop() || "index.html").replace(
      /^\s*$/,
      "index.html"
    );
    const known = /^(index|staff|rank)\.html$/i.test(file) ? file : "index.html";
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
      // いまのページ種を保ったまま shop だけ差し替え
      const file =
        (location.pathname.split("/").pop() || "index.html").match(
          /^(index|staff|rank)\.html$/i
        )?.[0] || "index.html";
      el.innerHTML = shops
        .map((s) => {
          const href = pageUrl(file, s.id, location.hash || "");
          const cls = s.id === active ? "shop-chip active" : "shop-chip";
          return `<a class="${cls}" href="${href}">${escape(
            s.short_name || s.name
          )}</a>`;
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
      if (href.startsWith("http") || href.startsWith("mailto:")) return;
      const isInternal =
        href.startsWith("#") ||
        href === "index.html" ||
        href.startsWith("index.html") ||
        href.startsWith("staff.html") ||
        href.startsWith("rank.html") ||
        href === "#board";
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
