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

function staffTodayLabel(person) {
  if (person.schedule_today) return `本日 ${person.schedule_today}`;
  const weekly = (state.data.schedule || []).find((g) => g.name === person.name);
  if (weekly) return todayTime(weekly);
  return "本日シフト未掲載";
}

function commentsFor(name) {
  const aliases = (state.data.aliases && state.data.aliases[name]) || [name];
  return (state.data.comments || []).filter((c) => {
    if ((c.names || []).includes(name)) return true;
    const blob = `${c.body || ""}\n${c.quote || ""}`;
    return aliases.some((a) => blob.includes(a));
  });
}

function castPhotoHtml(person) {
  return person.photo
    ? `<img class="cast-photo" src="${escapeAttr(person.photo)}" alt="${escapeAttr(person.name)}" loading="lazy" referrerpolicy="no-referrer" />`
    : `<span class="cast-photo placeholder" aria-hidden="true">${escapeHtml((person.name || "?").slice(0, 1))}</span>`;
}

function makeCastButton(person, opts = {}) {
  const hits = commentsFor(person.name).length;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "cast" + (state.selected === person.name ? " active" : "");
  const age = person.age ? `(${escapeHtml(person.age)})` : "";
  const size = person.size
    ? `<span class="size">${escapeHtml(person.size)}</span>`
    : "";
  const today = opts.todayLabel
    ? `<span class="today">${escapeHtml(opts.todayLabel)}</span>`
    : "";
  btn.innerHTML = `
      ${castPhotoHtml(person)}
      <span class="cast-body">
        <span class="nm">${escapeHtml(person.name)} <span class="age">${age}</span></span>
        ${size}
        ${today}
        <span class="hits ${hits ? "has" : "zero"}">コメント ${hits}</span>
      </span>
    `;
  btn.addEventListener("click", () => selectName(person.name, opts.scrollToDetail !== false));
  return btn;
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
    root.appendChild(
      makeCastButton(g, {
        todayLabel: todayTime(g),
        scrollToDetail: true,
      })
    );
  }
}

function staffList() {
  const staff = state.data.staff;
  if (Array.isArray(staff) && staff.length) return staff;
  // Fallback: weekly schedule only
  return (state.data.schedule || []).map((g) => ({
    name: g.name,
    age: g.age,
    size: "",
    photo: g.photo,
    schedule_today: "",
    official_href: "",
  }));
}

function renderRosterAll() {
  const root = $("rosterAll");
  if (!root) return;
  root.innerHTML = "";
  const people = [...staffList()].sort((a, b) => {
    const ca = commentsFor(a.name).length;
    const cb = commentsFor(b.name).length;
    if (cb !== ca) return cb - ca;
    return a.name.localeCompare(b.name, "ja");
  });
  const lead = $("rosterAllLead");
  if (lead) {
    lead.textContent = `公式の在籍 ${people.length} 名。カードを押すと上の対照表でコメントが開きます。`;
  }
  for (const p of people) {
    root.appendChild(
      makeCastButton(p, {
        todayLabel: staffTodayLabel(p),
        scrollToDetail: true,
      })
    );
  }
}

function findPerson(name) {
  const weekly = (state.data.schedule || []).find((g) => g.name === name);
  const staff = staffList().find((g) => g.name === name);
  return { weekly, staff };
}

function renderDetail(name) {
  const { weekly, staff } = findPerson(name);
  const person = weekly || staff;
  $("selectedName").textContent = person
    ? `${person.name}${person.age ? `（${person.age}）` : ""}`
    : name;

  const meta = $("selectedMeta");
  if (meta) {
    const bits = [];
    if (staff?.size) bits.push(staff.size);
    if (staff?.schedule_today) bits.push(`本日 ${staff.schedule_today}`);
    else if (weekly) bits.push(todayTime(weekly));
    if (staff?.official_href) {
      bits.push(
        `<a href="${escapeAttr(staff.official_href)}" target="_blank" rel="noopener">公式プロフィール</a>`
      );
    }
    meta.innerHTML = bits.join(" · ");
  }

  const week = $("selectedWeek");
  week.innerHTML = "";
  if (weekly) {
    for (const d of weekly.week || []) {
      const chip = document.createElement("span");
      const on = d.time && d.time !== "—";
      chip.className = "chip " + (on ? "on" : "off");
      chip.textContent = `${d.date} ${on ? d.time : "休"}`;
      week.appendChild(chip);
    }
  } else if (staff) {
    const chip = document.createElement("span");
    chip.className = "chip off";
    chip.textContent = "今週の出勤表には未掲載";
    week.appendChild(chip);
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
    const score = Number(c.score ?? 0);
    const scoreLabel =
      c.score_method === "votes"
        ? `投票 ${c.good ?? 0}-${c.bad ?? 0}`
        : score > 0
          ? "極性 +"
          : score < 0
            ? "極性 −"
            : "極性 0";
    const scoreClass = score > 0 ? "pos" : score < 0 ? "neg" : "neu";
    el.innerHTML = `
      <div class="meta">
        <span>#${c.res ?? "?"}</span>
        <span>${escapeHtml(c.datetime || "")}</span>
        <span>${escapeHtml(c.thread_title || "")}</span>
        <span class="score-pill ${scoreClass}">${escapeHtml(scoreLabel)} (${score > 0 ? "+" : ""}${score})</span>
        ${link}
      </div>
      <p class="body">${escapeHtml(c.body || "")}</p>
      ${c.quote ? `<p class="quote">引用: ${escapeHtml(c.quote)}</p>` : ""}
    `;
    box.appendChild(el);
  }
}

function selectName(name, scroll = true) {
  state.selected = name;
  renderRoster();
  renderRosterAll();
  renderDetail(name);
  if (scroll) {
    document.querySelector(".detail")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function renderMeta() {
  const shop = state.data.shop || {};
  $("shopName").textContent = `${shop.name || ""}（${shop.area || ""}）`;
  $("updated").textContent = `データ更新: ${state.data.updated_at || "—"}`;
  $("note").textContent = state.data.note || "";
  $("officialLink").href = shop.official || "#";
  const links = [
    ["公式トップ", shop.official],
    ["在籍一覧（公式）", shop.staff],
    ["週間出勤（出典）", shop.weekly],
    ["爆サイスレ", shop.bakusai],
  ];
  $("extLinks").innerHTML = links
    .filter(([, href]) => href)
    .map(([label, href]) => `<a href="${escapeAttr(href)}" target="_blank" rel="noopener">${escapeHtml(label)}</a>`)
    .join("");
}

function syncViewNav() {
  const hash = location.hash || "#board";
  document.querySelectorAll(".view-link").forEach((a) => {
    const target = a.getAttribute("href");
    a.classList.toggle("active", target === hash || (hash === "" && target === "#board"));
  });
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
  renderRosterAll();
  syncViewNav();
  window.addEventListener("hashchange", syncViewNav);

  const fromQuery = new URLSearchParams(location.search).get("name");
  if (fromQuery) {
    selectName(fromQuery, true);
    return;
  }

  const preferred =
    (state.data.schedule || []).find((g) => commentsFor(g.name).length) ||
    staffList().find((g) => commentsFor(g.name).length);
  if (preferred) selectName(preferred.name, false);
}

boot().catch((err) => {
  $("comments").innerHTML = `<p class="empty">データの読み込みに失敗しました: ${escapeHtml(err.message)}</p>`;
});
