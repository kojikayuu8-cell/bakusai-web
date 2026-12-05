/** 店舗切替: ?shop=bra|kazarimado （localStorage に記憶） */
(function (global) {
  const DEFAULT_SHOP = "bra";
  const KEY = "mitecho_shop";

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
    // bra は後方互換で app.json も可だが、shops と揃えて {id}.json を優先
    return `./data/${id}.json`;
  }

  function withShop(href) {
    const shop = currentShop();
    const url = new URL(href, location.href);
    url.searchParams.set("shop", shop);
    // keep relative path + search + hash
    return url.pathname.split("/").pop() + url.search + url.hash;
  }

  async function loadShops() {
    try {
      const res = await fetch("./data/shops.json", { cache: "no-store" });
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
      el.innerHTML = shops
        .map((s) => {
          const href = new URL(location.href);
          href.searchParams.set("shop", s.id);
          const cls = s.id === active ? "shop-chip active" : "shop-chip";
          return `<a class="${cls}" href="${href.pathname.split("/").pop()}${href.search}${href.hash}">${escape(s.short_name || s.name)}</a>`;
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
      if (!/^(index|staff|rank)\.html|^#/.test(href) && href !== "index.html" && !href.startsWith("staff") && !href.startsWith("rank") && href !== "#board") {
        return;
      }
      if (href.startsWith("http") || href.startsWith("mailto:")) return;
      if (a.classList.contains("shop-chip")) return;
      // preserve hash-only
      if (href.startsWith("#")) {
        a.setAttribute("href", withShop("index.html" + href));
        return;
      }
      a.setAttribute("href", withShop(href));
    });
  }

  global.MitechoShop = {
    currentShop,
    dataUrl,
    withShop,
    renderShopSwitch,
    rewriteInternalLinks,
  };
})(window);
