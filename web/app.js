const state = {
  data: null,
  selected: null,
};

const $ = (id) => document.getElementById(id);

function todayKey() {
  const d = new Date();
  const m = d.getMonth() + 1;
  const day = d.getDate();
  return `${m}/${String(day).padStart(2, "0")}`;
}

function todayTime(girl) {
  const key = todayKey();
  const hit = (girl.week || []).find((w) => w.date.startsWith(key) || w.date.includes(`/${String(new Date().getDate()).padStart(2, "0")}`));
  // softer match: compare month/day numbers
  const md = `${new Date().getMonth() + 1}/${new Date().getDate()}`;
  const hit2 = (girl.week || []).find((w) => {
    const m = w.date.match(/(\d{1,2})\/(\d{1,2})/);
    if (!m) return false;
    return `${Number(m[1])}/${Number(m[2])}` === md;
  });
  const row = hit2 || hit;
  if (!row) return "今週の枠を確認";
  if (!row.time || row.time === "—") return "本日休み / 未掲載";
  return `本日 ${row.time}`;
}

function commentsFor(name) {
  const aliases = (state.data.aliases && state.data.aliases[name]) || [name];
  return (state.data.comments || []).filter((c) => {
    if ((c.names || []).includes(name)) return true;
    const blob = `${c.body || ""}\n${c.quote || ""}`;
    return aliases.some((a) => blob.includes(a));
  });
}

function renderRoster() {
  const root = $("roster");
  root.innerHTML = "";
  const girls = [...(state.data.schedule || [])].sort((a, b) => {
    const ca = commentsFor(a.name).length;
    const cb = commentsFor(b.name).length;
    if (cb !== ca) return cb - ca;
    return a.name.localeCompare(b.name, "ja");
  });

  for (const g of girls) {
    const hits = commentsFor(g.name).length;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cast" + (state.selected === g.name ? " active" : "");
    const photo = g.photo
      ? `<img class="cast-photo" src="${escapeAttr(g.photo)}" alt="${escapeAttr(g.name)}" loading="lazy" referrerpolicy="no-referrer" />`
      : `<span class="cast-photo placeholder" aria-hidden="true">${escapeHtml((g.name || "?").slice(0, 1))}</span>`;
    btn.innerHTML = `
      ${photo}
      <span class="cast-body">
        <span class="nm">${escapeHtml(g.name)} <span class="age">${g.age ? `(${escapeHtml(g.age)})` : ""}</span></span>
        <span class="today">${escapeHtml(todayTime(g))}</span>
        <span class="hits ${hits ? "has" : "zero"}">コメント ${hits}</span>
      </span>
    `;
    btn.addEventListener("click", () => selectName(g.name));
    root.appendChild(btn);
  }
}

function renderDetail(name) {
  const girl = (state.data.schedule || []).find((g) => g.name === name);
  $("selectedName").textContent = girl ? `${girl.name}${girl.age ? `（${girl.age}）` : ""}` : name;
  const week = $("selectedWeek");
  week.innerHTML = "";
  if (girl) {
    for (const d of girl.week || []) {
      const chip = document.createElement("span");
      const on = d.time && d.time !== "—";
      chip.className = "chip " + (on ? "on" : "off");
      chip.textContent = `${d.date} ${on ? d.time : "休"}`;
      week.appendChild(chip);
    }
  }

  const box = $("comments");
  const list = commentsFor(name);
  if (!list.length) {
    box.innerHTML = `<p class="empty">「${escapeHtml(name)}」に一致する爆サイコメントは、まだ取り込んでいません。<br>収集は <code>python3 collect.py --keyword ${escapeHtml(name)}</code> で追加できます。</p>`;
    return;
  }
  box.innerHTML = "";
  for (const c of list) {
    const el = document.createElement("article");
    el.className = "comment";
    const link = c.thread_url
      ? `<a href="${escapeAttr(c.thread_url)}" target="_blank" rel="noopener">スレを開く</a>`
      : "";
    el.innerHTML = `
      <div class="meta">
        <span>#${c.res ?? "?"}</span>
        <span>${escapeHtml(c.datetime || "")}</span>
        <span>${escapeHtml(c.thread_title || "")}</span>
        ${link}
      </div>
      <p class="body">${escapeHtml(c.body || "")}</p>
      ${c.quote ? `<p class="quote">引用: ${escapeHtml(c.quote)}</p>` : ""}
    `;
    box.appendChild(el);
  }
}

function selectName(name) {
  state.selected = name;
  renderRoster();
  renderDetail(name);
  document.querySelector(".detail")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderMeta() {
  const shop = state.data.shop || {};
  $("shopName").textContent = `${shop.name || ""}（${shop.area || ""}）`;
  $("updated").textContent = `データ更新: ${state.data.updated_at || "—"}`;
  $("note").textContent = state.data.note || "";
  $("officialLink").href = shop.official || "#";
  const links = [
    ["公式トップ", shop.official],
    ["在籍一覧", shop.staff],
    ["週間出勤（出典）", shop.weekly],
    ["爆サイスレ", shop.bakusai],
  ];
  $("extLinks").innerHTML = links
    .filter(([, href]) => href)
    .map(([label, href]) => `<a href="${escapeAttr(href)}" target="_blank" rel="noopener">${escapeHtml(label)}</a>`)
    .join("");
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
function escapeAttr(s) {
  return escapeHtml(s).replaceAll("'", "&#39;");
}

async function boot() {
  const res = await fetch("./data/app.json", { cache: "no-store" });
  state.data = await res.json();
  renderMeta();
  renderRoster();
  const preferred = (state.data.schedule || []).find((g) => commentsFor(g.name).length);
  if (preferred) selectName(preferred.name);
}

boot().catch((err) => {
  $("comments").innerHTML = `<p class="empty">データの読み込みに失敗しました: ${escapeHtml(err.message)}</p>`;
});
