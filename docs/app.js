const state = {
  data: null,
  selected: null,
  query: "",
  boardMode: "today", // today | week | fav
  watchFavorites: null,
};

const $ = (id) => document.getElementById(id);

function todayKey() {
  const d = new Date();
  const m = d.getMonth() + 1;
  const day = d.getDate();
  return `${m}/${String(day).padStart(2, "0")}`;
}

function todayMd() {
  const d = new Date();
  return `${d.getMonth() + 1}/${d.getDate()}`;
}

function todayWeekRow(girl) {
  const key = todayKey();
  const md = todayMd();
  const week = girl.week || [];
  const hit = week.find(
    (w) => w.date.startsWith(key) || w.date.includes(`/${String(new Date().getDate()).padStart(2, "0")}`)
  );
  const hit2 = week.find((w) => {
    const m = w.date.match(/(\d{1,2})\/(\d{1,2})/);
    if (!m) return false;
    return `${Number(m[1])}/${Number(m[2])}` === md;
  });
  return hit2 || hit || null;
}

function todayTime(girl) {
  const row = todayWeekRow(girl);
  if (!row) return "今週の枠を確認";
  if (!row.time || row.time === "—") return "本日休み / 未掲載";
  return `本日 ${row.time}`;
}

function isWorkingToday(girl) {
  const row = todayWeekRow(girl);
  return !!(row && row.time && row.time !== "—");
}

function bookingStatusKind(status) {
  const s = String(status || "");
  if (/満枠|満員御礼|満員/.test(s)) return "manwaku";
  if (/受付終了/.test(s)) return "closed";
  return "";
}

function todayStatusFor(girl, staff) {
  const row = todayWeekRow(girl);
  if (row) {
    // 当日枠があるときはその日の status を優先（古い出勤ページの status_today で誤表示しない）
    if ((row.status || "").trim()) return row.status;
    return "";
  }
  return (
    (girl && girl.status_today) ||
    (staff && staff.status_today) ||
    ""
  );
}

function todayLabelFor(girl, staff) {
  const row = todayWeekRow(girl);
  let label = "";
  if (row && row.time && row.time !== "—") label = `本日 ${row.time}`;
  else {
    const st = (staff && staff.schedule_today) || "";
    // 「出勤」だけの曖昧ラベルは週次の本日枠を優先。時刻付きだけ採用する
    if (st && /\d/.test(st) && !/休|未掲載|なし|休み/.test(st)) {
      label = st.startsWith("本日") ? st : `本日 ${st}`;
    } else {
      label = todayTime(girl);
    }
  }
  return label;
}

function todayHtmlFor(girl, staff) {
  const label = todayLabelFor(girl, staff);
  if (!label) return "";
  const kind = bookingStatusKind(todayStatusFor(girl, staff));
  const pill =
    kind === "manwaku"
      ? `<span class="status-pill manwaku">満枠</span>`
      : kind === "closed"
        ? `<span class="status-pill closed">受付終了</span>`
        : "";
  return `<span class="today${kind ? ` is-${kind}` : ""}">${escapeHtml(
    label
  )}${pill ? ` ${pill}` : ""}</span>`;
}

function boardModeFromHash() {
  const h = (location.hash || "").replace(/^#/, "");
  if (h === "week" || h === "board") return "week";
  if (h === "fav" || h === "favorites") return "fav";
  if (h === "visited" || h === "haitta") return "visited";
  return "today";
}

function hashForBoardMode(mode) {
  if (mode === "week") return "#week";
  if (mode === "fav") return "#fav";
  if (mode === "visited") return "#visited";
  return "#today";
}

function syncBoardChrome() {
  const title = $("boardTitle");
  const lead = $("boardLead");
  if (!title || !lead) return;
  if (state.boardMode === "week") {
    title.textContent = "週間出勤";
    lead.innerHTML =
      "今週掲載のキャストです。名前を押すと、右に爆サイコメントが出ます。全キャストは <a href=\"staff.html\">在籍一覧</a> から選べます。";
  } else if (state.boardMode === "fav") {
    const n =
      (window.MitechoFavorites && MitechoFavorites.count("fav")) || 0;
    title.textContent = "お気に入り";
    lead.textContent = `登録 ${n} 名。各カードの「★ 解除」で削除できます（この端末に保存）。出勤通知は下の通知リストに載せた名前だけです。`;
  } else if (state.boardMode === "visited") {
    const n =
      (window.MitechoFavorites && MitechoFavorites.count("visited")) || 0;
    title.textContent = "入った女の子";
    lead.textContent = `登録 ${n} 名。各カードの「入 解除」で削除できます（この端末に保存）。`;
  } else {
    title.textContent = "当日出勤";
    lead.textContent =
      "本日シフトがあるキャストです。名前を押すと、右に爆サイコメントが出ます。";
  }
  const board = $("board");
  if (board) board.dataset.mode = state.boardMode;
  syncWatchPanel();
}

async function loadServerWatchFavorites() {
  if (state.watchFavorites) return state.watchFavorites;
  try {
    const res = await fetch("./data/watch_favorites.json", { cache: "no-store" });
    if (!res.ok) throw new Error(String(res.status));
    state.watchFavorites = await res.json();
  } catch (_) {
    state.watchFavorites = { shops: {} };
  }
  return state.watchFavorites;
}

function syncWatchPanel() {
  const panel = $("watchSync");
  if (!panel) return;
  const show = state.boardMode === "fav";
  panel.hidden = !show;
  if (!show) return;
  const shopId =
    (window.MitechoFavorites && MitechoFavorites.currentShopId()) ||
    (state.data && state.data.shop_id) ||
    "bra";
  const localNames =
    (window.MitechoFavorites && MitechoFavorites.list("fav", shopId)) || [];
  const status = $("watchSyncStatus");
  const hint = $("watchSyncHint");
  const server = state.watchFavorites || { shops: {} };
  const serverNames = Array.isArray(server.shops && server.shops[shopId])
    ? server.shops[shopId]
    : [];
  if (status) {
    status.textContent = `この店舗の端末お気に入り ${localNames.length} 名 / 通知リスト ${serverNames.length} 名`;
  }
  if (hint) {
    if (!localNames.length) {
      hint.textContent =
        "★ で登録すると、このページを開いただけで通知用リストへ自動送信します。";
    } else if (!serverNames.length) {
      hint.textContent =
        "端末のお気に入りは自動送信済みです。エージェントが数分以内に拾って通知リストへ反映します。";
    } else {
      const localSet = new Set(localNames);
      const missing = serverNames.filter((n) => !localSet.has(n));
      const extra = localNames.filter((n) => !serverNames.includes(n));
      if (!missing.length && !extra.length) {
        hint.textContent = "端末のお気に入りと通知リストは一致しています。";
      } else {
        const bits = [];
        if (extra.length) bits.push(`未反映 ${extra.length} 名`);
        if (missing.length) bits.push(`端末に無い通知名 ${missing.length} 名`);
        hint.textContent = bits.join(" / ") + "。このページを開けば自動再送信します。";
      }
    }
  }
}

function setupWatchSync() {
  const exportBtn = $("watchExportBtn");
  const copyBtn = $("watchCopyBtn");
  if (exportBtn && !exportBtn.dataset.bound) {
    exportBtn.dataset.bound = "1";
    exportBtn.addEventListener("click", async () => {
      if (!window.MitechoFavorites) return;
      const payload = await MitechoFavorites.pushWatchFavoritesRemote();
      MitechoFavorites.downloadWatchFavorites();
      const shopId = MitechoFavorites.currentShopId();
      const n = (payload.shops[shopId] || []).length;
      const hint = $("watchSyncHint");
      if (hint) {
        hint.textContent = `自動送信しました（${shopId}: ${n} 名）。バックアップ用 JSON も保存しています。`;
      }
    });
  }
  if (copyBtn && !copyBtn.dataset.bound) {
    copyBtn.dataset.bound = "1";
    copyBtn.addEventListener("click", async () => {
      if (!window.MitechoFavorites) return;
      const names = await MitechoFavorites.copyWatchFavoriteNames();
      const hint = $("watchSyncHint");
      if (hint) {
        hint.textContent = names.length
          ? `${names.length} 名をコピーしました。チャットに貼って「これで通知して」と送ってください。`
          : "コピーするお気に入りがありません。";
      }
    });
  }
  loadServerWatchFavorites().then(() => syncWatchPanel());
  window.addEventListener("mitecho:marks-change", () => {
    if (state.boardMode === "fav") syncWatchPanel();
  });
  window.addEventListener("mitecho:favorites-synced", (ev) => {
    const hint = $("watchSyncHint");
    if (!hint || state.boardMode !== "fav") return;
    const detail = (ev && ev.detail) || {};
    if (detail.ok) {
      const shopId =
        (window.MitechoFavorites && MitechoFavorites.currentShopId()) || "bra";
      const n =
        (detail.payload &&
          detail.payload.shops &&
          detail.payload.shops[shopId] &&
          detail.payload.shops[shopId].length) ||
        0;
      hint.textContent = `通知用に自動送信しました（この店舗 ${n} 名）。エージェントが反映します。`;
    } else {
      hint.textContent =
        "自動送信に失敗しました。「今すぐ再送信」を押すか、名前をコピーしてチャットに貼ってください。";
    }
  });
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

function commentAboutCast(c, name) {
  const aliases = (state.data.aliases && state.data.aliases[name]) || [name];
  const keys = [name, ...aliases].filter(Boolean);
  const body = c.body || "";
  const quote = c.quote || "";
  const names = c.names || [];
  if (keys.some((a) => aliasInText(a, body))) return true;
  if (names.length === 1 && names[0] === name && body.trim()) return true;
  if (
    keys.some((a) => aliasInText(a, quote)) &&
    names.length === 1 &&
    names[0] === name &&
    body.length <= 40
  ) {
    return true;
  }
  return false;
}

function commentsFor(name) {
  const aliases = (state.data.aliases && state.data.aliases[name]) || [name];
  return (state.data.comments || []).filter((c) => {
    if ((c.names || []).includes(name) && commentAboutCast(c, name)) return true;
    const blob = `${c.body || ""}\n${c.quote || ""}`;
    return aliases.some((a) => aliasInText(a, blob));
  });
}

function castPhotoHtml(person) {
  return person.photo
    ? `<img class="cast-photo" src="${escapeAttr(person.photo)}" alt="${escapeAttr(person.name)}" loading="lazy" referrerpolicy="no-referrer" />`
    : `<span class="cast-photo placeholder" aria-hidden="true">${escapeHtml((person.name || "?").slice(0, 1))}</span>`;
}

function bakusaiUrlForName(name) {
  const list = commentsFor(name);
  const hit = list.find((c) => c.thread_url) || list[0];
  return (hit && hit.thread_url) || (state.data.shop && state.data.shop.bakusai) || "";
}

function personFromName(name) {
  const staffByName = new Map(staffList().map((s) => [s.name, s]));
  const weekly = (state.data.schedule || []).find((g) => g.name === name);
  const staff = staffByName.get(name) || null;
  return {
    name,
    age: (weekly && weekly.age) || (staff && staff.age) || "",
    size: (staff && staff.size) || "",
    photo:
      (weekly && weekly.photo) || (staff && staff.photo) || "",
    week: (weekly && weekly.week) || [],
    staff,
  };
}

function makeCastButton(person, opts = {}) {
  const q = (state.query || "").trim();
  const hits = q && window.MitechoSearch
    ? MitechoSearch.countCommentHits(state.data, person.name, q)
    : commentsFor(person.name).length;
  const hitLabel = q ? `一致 ${hits}` : `コメント ${hits}`;
  const card = document.createElement("div");
  const favOn =
    window.MitechoFavorites && MitechoFavorites.isMarked("fav", person.name);
  const visitedOn =
    window.MitechoFavorites &&
    MitechoFavorites.isMarked("visited", person.name);
  card.className =
    "cast cast-card" +
    (state.selected === person.name ? " active" : "") +
    (favOn ? " is-fav" : "") +
    (visitedOn ? " is-visited" : "");
  const age = person.age ? `(${escapeHtml(person.age)})` : "";
  const size = person.size
    ? `<span class="size">${escapeHtml(person.size)}</span>`
    : "";
  const today =
    opts.todayHtml ||
    (opts.todayLabel
      ? `<span class="today">${escapeHtml(opts.todayLabel)}</span>`
      : "");
  const bakHref = bakusaiUrlForName(person.name);
  const marksOnTop =
    state.boardMode === "fav" || state.boardMode === "visited";
  card.innerHTML = `
      <button type="button" class="cast-main">
        ${castPhotoHtml(person)}
        <span class="cast-body">
          <span class="nm">${markQueryText(person.name)} <span class="age">${age}</span></span>
          ${size}
          ${today}
        </span>
      </button>
      <div class="cast-card-foot${marksOnTop ? " is-marks-first" : ""}">
        <div class="cast-marks-slot"></div>
        ${
          bakHref
            ? `<a class="hits ${hits ? "has" : "zero"} cast-bakusai" href="${escapeAttr(bakHref)}" target="_blank" rel="noopener">${escapeHtml(hitLabel)}</a>`
            : `<span class="hits ${hits ? "has" : "zero"}">${escapeHtml(hitLabel)}</span>`
        }
      </div>
    `;
  card.querySelector(".cast-main").addEventListener("click", () =>
    selectName(person.name, opts.scrollToDetail !== false)
  );
  const slot = card.querySelector(".cast-marks-slot");
  if (slot && window.MitechoFavorites) {
    slot.appendChild(
      MitechoFavorites.makeToolbar(person.name, {
        onChange: () => {
          if (state.boardMode === "fav" || state.boardMode === "visited") {
            const still =
              state.boardMode === "fav"
                ? MitechoFavorites.isMarked("fav", person.name)
                : MitechoFavorites.isMarked("visited", person.name);
            renderRoster();
            if (still && state.selected) renderDetail(state.selected);
            else if (!still && state.selected === person.name) {
              state.selected = null;
              const dn = $("selectedName");
              if (dn) dn.textContent = "キャストを選ぶと詳細が出ます";
              const meta = $("selectedMeta");
              if (meta) meta.innerHTML = "";
              const week = $("selectedWeek");
              if (week) week.innerHTML = "";
              const box = $("comments");
              if (box) box.innerHTML = "";
            }
          } else {
            const onFav = MitechoFavorites.isMarked("fav", person.name);
            const onVis = MitechoFavorites.isMarked("visited", person.name);
            card.classList.toggle("is-fav", onFav);
            card.classList.toggle("is-visited", onVis);
            if (state.selected === person.name) renderDetail(person.name);
          }
          syncBoardChrome();
          syncViewNav();
        },
      })
    );
  }
  return card;
}

function rosterPeople() {
  const staffByName = new Map(staffList().map((s) => [s.name, s]));
  const weekly = state.data.schedule || [];
  const byName = new Map();

  for (const g of weekly) {
    byName.set(g.name, {
      name: g.name,
      age: g.age,
      size: (staffByName.get(g.name) || {}).size || "",
      photo: g.photo || (staffByName.get(g.name) || {}).photo || "",
      week: g.week || [],
      staff: staffByName.get(g.name) || null,
    });
  }

  // お気に入り / 入った: 出勤表に無い登録名も在籍から拾う
  if (
    (state.boardMode === "fav" || state.boardMode === "visited") &&
    window.MitechoFavorites
  ) {
    const kind = state.boardMode === "fav" ? "fav" : "visited";
    for (const name of MitechoFavorites.list(kind)) {
      if (!byName.has(name)) byName.set(name, personFromName(name));
    }
  }

  let people = [...byName.values()];
  // ワード検索中は当日出勤に限定するとヒットが一人（例: キヨシ）に見えるので全員対象
  if (state.boardMode === "today" && !(state.query || "").trim()) {
    people = people.filter((p) => isWorkingToday(p));
  }
  if (state.boardMode === "fav" && window.MitechoFavorites) {
    const set = new Set(MitechoFavorites.list("fav"));
    people = people.filter((p) => set.has(p.name));
  }
  if (state.boardMode === "visited" && window.MitechoFavorites) {
    const set = new Set(MitechoFavorites.list("visited"));
    people = people.filter((p) => set.has(p.name));
  }
  return people;
}

function renderRoster() {
  const root = $("roster");
  if (!root || !state.data) return;
  root.innerHTML = "";
  syncBoardChrome();
  const q = state.query || "";
  const girls = rosterPeople()
    .filter((g) =>
      window.MitechoSearch
        ? MitechoSearch.castMatches(state.data, g.name, q)
        : true
    )
    .sort((a, b) => {
      if (state.boardMode !== "fav" && state.boardMode !== "visited") {
        const favA =
          window.MitechoFavorites &&
          MitechoFavorites.isMarked("fav", a.name)
            ? 1
            : 0;
        const favB =
          window.MitechoFavorites &&
          MitechoFavorites.isMarked("fav", b.name)
            ? 1
            : 0;
        if (favB !== favA) return favB - favA;
        const visA =
          window.MitechoFavorites &&
          MitechoFavorites.isMarked("visited", a.name)
            ? 1
            : 0;
        const visB =
          window.MitechoFavorites &&
          MitechoFavorites.isMarked("visited", b.name)
            ? 1
            : 0;
        if (visB !== visA) return visB - visA;
      }
      const ca = commentsFor(a.name).length;
      const cb = commentsFor(b.name).length;
      if (cb !== ca) return cb - ca;
      return a.name.localeCompare(b.name, "ja");
    });

  const hint = $("searchHint");
  if (hint) {
    if (q.trim()) {
      const totalHits = window.MitechoSearch
        ? MitechoSearch.searchComments(state.data, q, 5000).length
        : 0;
      hint.hidden = false;
      hint.textContent = `「${q.trim()}」コメント ${totalHits} 件 · 出勤一致 ${girls.length} 名`;
    } else {
      hint.hidden = true;
      hint.textContent = "";
    }
  }

  if (!girls.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = q.trim()
      ? "一致するキャストがありません。検索語を変えてみてください。"
      : state.boardMode === "today"
        ? "本日の出勤データがありません。"
        : state.boardMode === "fav"
          ? "お気に入りはまだありません。キャストカードの ★ で登録できます。"
          : state.boardMode === "visited"
            ? "入った登録はまだありません。キャストカードの「入」で登録できます。"
            : "週間出勤データがありません。";
    root.appendChild(empty);
    return;
  }

  for (const g of girls) {
    root.appendChild(
      makeCastButton(g, {
        todayHtml: todayHtmlFor(g, g.staff),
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

function findPerson(name) {
  const weekly = (state.data.schedule || []).find((g) => g.name === name);
  const staff = staffList().find((g) => g.name === name);
  return { weekly, staff };
}

function summaryTone(summary) {
  if (summary.tone) return summary.tone;
  const pos = Number(summary.pos || 0);
  const neg = Number(summary.neg || 0);
  if (pos >= Math.max(3, neg * 2)) return "好評寄り";
  if (neg >= Math.max(3, pos * 2)) return "厳しい声が目立つ";
  if (pos || neg) return "賛否あり";
  return "言及は控えめ";
}

function cleanSummaryPoint(raw) {
  const s = String(raw || "");
  const m =
    s.match(/^「(.+?)」[（(](\d+)\s*件[）)]$/) ||
    s.match(/^(.+?)[（(](\d+)\s*件[）)]$/) ||
    s.match(/^(.+?)[（(](\d+)[）)]$/);
  if (m) return { label: m[1].trim(), count: m[2] };
  return { label: s.replace(/^「|」$/g, "").trim(), count: "" };
}

function summaryLeadText(summary) {
  if (summary.lead) return summary.lead;
  const tone = summaryTone(summary);
  const appeals = (summary.appeal_points || summary.good_points || [])
    .slice(0, 4)
    .map((p) => cleanSummaryPoint(p).label)
    .filter(Boolean);
  const cautions = (summary.caution_points || summary.bad_points || [])
    .slice(0, 3)
    .map((p) => cleanSummaryPoint(p).label)
    .filter(Boolean);
  return (
    `${tone}。コメント${summary.comment_count || 0}件のうち` +
    `良い傾向${summary.pos || 0}・悪い傾向${summary.neg || 0}・中立${summary.neu || 0}。` +
    `アピールは「${appeals.join("、") || "目立つ語は少ない"}」。` +
    `注意点は「${cautions.join("、") || "目立つ語は少ない"}」。`
  );
}

function summaryPointChips(points, kind) {
  const list = (points || []).map(cleanSummaryPoint).filter((p) => p.label);
  if (!list.length) {
    return `<p class="muted">${
      kind === "appeal" ? "目立つアピールは少ないです。" : "目立つ注意点は少ないです。"
    }</p>`;
  }
  return `<ul class="summary-chips">${list
    .map(
      (p) =>
        `<li class="summary-chip ${kind}">${escapeHtml(p.label)}${
          p.count ? `<span class="chip-count">${escapeHtml(p.count)}</span>` : ""
        }</li>`
    )
    .join("")}</ul>`;
}

function summaryEpisodeCards(examples, kind, castName) {
  const rows = (examples || []).filter((x) => {
    if (!castName) return true;
    const fake = {
      body: x.text || "",
      quote: "",
      names: [castName],
      res: x.res,
    };
    // 保存済み要約でも本文に名前が無いものは落とす
    const aliases =
      (state.data.aliases && state.data.aliases[castName]) || [castName];
    if (aliases.some((a) => aliasInText(a, x.text || ""))) return true;
    return false;
  });
  if (!rows.length) {
    return `<p class="muted">${
      kind === "good" ? "良いエピソード例はまだ少ないです。" : "厳しいエピソード例はまだ少ないです。"
    }</p>`;
  }
  return `<div class="summary-episodes">${rows
    .map((x) => {
      const score = Number(x.score ?? 0);
      const scoreLabel = `${score > 0 ? "+" : ""}${score}`;
      const meta = [
        x.res != null ? `#${x.res}` : "",
        x.datetime || "",
        scoreLabel,
      ]
        .filter(Boolean)
        .join(" · ");
      const body = escapeHtml(x.text || "");
      if (x.thread_url) {
        return `<a class="summary-episode ${kind}" href="${escapeAttr(
          x.thread_url
        )}" target="_blank" rel="noopener"><span class="ex-meta">${escapeHtml(
          meta
        )}</span><span class="ex-body">${body}</span><span class="ex-open">爆サイで読む</span></a>`;
      }
      return `<div class="summary-episode ${kind}"><span class="ex-meta">${escapeHtml(
        meta
      )}</span><span class="ex-body">${body}</span></div>`;
    })
    .join("")}</div>`;
}

function renderCastSummary(summary, name) {
  const el = document.createElement("section");
  el.className = "cast-summary";
  el.setAttribute("aria-label", `${name}のコメント要約`);
  const tone = summaryTone(summary);
  const lead = summaryLeadText(summary);
  const profile = summary.profile_points || [];
  const appeals = summary.appeal_points || summary.good_points || [];
  const cautions = summary.caution_points || summary.bad_points || [];
  const hasEpisodes =
    (summary.good_examples && summary.good_examples.length) ||
    (summary.bad_examples && summary.bad_examples.length);
  const count = Number(summary.comment_count || 0);
  el.innerHTML = `
    <div class="cast-summary-head">
      <div class="summary-kicker">
        <h3>ひとこと要約</h3>
        <span class="summary-tone-pill">${escapeHtml(tone)}</span>
      </div>
      <p class="summary-stats">${
        count
          ? `${escapeHtml(String(count))}件 · 良い ${escapeHtml(String(summary.pos || 0))} · 悪い ${escapeHtml(String(summary.neg || 0))} · 中立 ${escapeHtml(String(summary.neu || 0))}`
          : "コメント未取込 · プロフィールから特徴を表示"
      }</p>
    </div>
    <div class="summary-lead">
      <p class="summary-lead-text">${escapeHtml(lead)}</p>
      ${
        profile.length
          ? `<div class="summary-lead-col profile"><h4>特徴</h4>${summaryPointChips(
              profile,
              "profile"
            )}</div>`
          : ""
      }
      <div class="summary-lead-grid">
        <div class="summary-lead-col appeal">
          <h4>アピールポイント</h4>
          ${summaryPointChips(appeals, "appeal")}
        </div>
        <div class="summary-lead-col caution">
          <h4>注意・異論</h4>
          ${summaryPointChips(cautions, "caution")}
        </div>
      </div>
    </div>
    ${
      hasEpisodes
        ? `<details class="summary-detail" open>
      <summary>詳細エピソード</summary>
      <div class="summary-detail-grid">
        <div class="summary-detail-col good">
          <h4>良かった声</h4>
          ${summaryEpisodeCards(summary.good_examples, "good", name)}
        </div>
        <div class="summary-detail-col bad">
          <h4>厳しかった声</h4>
          ${summaryEpisodeCards(summary.bad_examples, "bad", name)}
        </div>
      </div>
      <p class="cast-summary-note">${escapeHtml(summary.method || "プロフィールと本文キーワード極性の集計です。")}</p>
    </details>`
        : `<p class="cast-summary-note">${escapeHtml(
            summary.method ||
              "コメントが少ないため、在籍プロフィールの特徴をリード表示しています。"
          )}</p>`
    }
  `;
  return el;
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
    if (staff?.size) bits.push(escapeHtml(staff.size));
    const todayBit = weekly || staff ? todayHtmlFor(weekly || {}, staff) : "";
    if (todayBit) bits.push(todayBit);
    else if (staff?.schedule_today) bits.push(escapeHtml(`本日 ${staff.schedule_today}`));
    else if (weekly) bits.push(escapeHtml(todayTime(weekly)));
    if (staff?.official_href) {
      bits.push(
        `<a href="${escapeAttr(staff.official_href)}" target="_blank" rel="noopener">公式プロフィール</a>`
      );
    }
    meta.innerHTML = bits.join(" · ");
    if (window.MitechoFavorites && name) {
      const tools = document.createElement("div");
      tools.className = "detail-marks";
      tools.appendChild(
        MitechoFavorites.makeToolbar(name, {
          onChange: () => {
            renderRoster();
            syncBoardChrome();
            syncViewNav();
          },
        })
      );
      meta.appendChild(tools);
    }
  }

  const week = $("selectedWeek");
  week.innerHTML = "";
  if (weekly) {
    for (const d of weekly.week || []) {
      const chip = document.createElement("span");
      const on = d.time && d.time !== "—";
      const kind = bookingStatusKind(d.status);
      chip.className =
        "chip " + (on ? "on" : "off") + (kind ? ` is-${kind}` : "");
      const statusText =
        kind === "manwaku" ? " 満枠" : kind === "closed" ? " 受付終了" : "";
      chip.textContent = `${d.date} ${on ? d.time : "休"}${statusText}`;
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
  const summary =
    (state.data.summaries && state.data.summaries[name]) ||
    null;
  if (summary && !(state.query || "").trim()) {
    box.appendChild(renderCastSummary(summary, name));
  }
  const shown =
    window.MitechoSearch && (state.query || "").trim()
      ? MitechoSearch.filterComments(list, state.query, name, state.data)
      : list;
  if ((state.query || "").trim() && shown.length !== list.length) {
    const note = document.createElement("p");
    note.className = "search-filter-note";
    note.textContent = `コメント ${list.length} 件中、キーワード一致 ${shown.length} 件を表示`;
    box.appendChild(note);
  }
  if (!shown.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = `「${state.query.trim()}」に一致するコメントはありません。`;
    box.appendChild(empty);
    return;
  }
  appendCommentForest(box, shown);
}

function appendCommentForest(box, list, { showCast = false } = {}) {
  const forest =
    window.MitechoComments && MitechoComments.buildCommentForest
      ? MitechoComments.buildCommentForest(list)
      : (list || []).map((c) => ({ ...c, _children: [], _hideQuote: false }));
  const wrap = document.createElement("div");
  wrap.className = "comment-forest";
  const walk = (nodes, parentEl, depth) => {
    for (const n of nodes) {
      const item = document.createElement("div");
      item.className =
        "comment-node" + (depth ? ` is-nested depth-${Math.min(depth, 5)}` : "");
      appendCommentArticle(item, n, {
        showCast,
        depth,
        hideQuote: depth > 0 || !!n._hideQuote || !!n._synthetic,
        nested: depth > 0,
      });
      if (n._children && n._children.length) {
        const kids = document.createElement("div");
        kids.className = "comment-replies";
        walk(n._children, kids, depth + 1);
        item.appendChild(kids);
      }
      parentEl.appendChild(item);
    }
  };
  walk(forest, wrap, 0);
  box.appendChild(wrap);
}

function highlightTermsForComment(text, castName) {
  if (!window.MitechoSearch || !MitechoSearch.highlightHtml) {
    return escapeHtml(text || "");
  }
  const terms = [];
  const q = (state.query || "").trim();
  const parts =
    q && MitechoSearch.queryTerms
      ? MitechoSearch.queryTerms(q)
      : q
        ? [q]
        : [];
  for (const part of parts) {
    terms.push({ q: part, className: "search-hit" });
  }

  const name = String(
    castName != null && castName !== ""
      ? castName
      : state.selected || ""
  ).trim();
  if (name && state.data) {
    const aliases =
      (state.data.aliases && state.data.aliases[name]) || [name];
    const seen = new Set();
    for (const a of [name, ...aliases]) {
      const s = String(a || "").trim();
      if (!s || seen.has(s)) continue;
      seen.add(s);
      // 1文字略は誤爆しやすいので本文ハイライト対象外
      if ([...s].length < 2) continue;
      terms.push({ q: s, className: "cast-hit" });
    }
  }

  if (!terms.length) return escapeHtml(text || "");
  return MitechoSearch.highlightHtml(text, terms, escapeHtml);
}

function markSearchText(text, castName) {
  return highlightTermsForComment(text, castName);
}

function markQueryText(text) {
  const q = (state.query || "").trim();
  if (q && window.MitechoSearch && MitechoSearch.highlightHtml) {
    return MitechoSearch.highlightHtml(text, q, escapeHtml);
  }
  return escapeHtml(text || "");
}

function appendCommentArticle(
  box,
  c,
  { showCast = false, depth = 0, hideQuote = false, nested = false } = {}
) {
  const el = document.createElement("article");
  const url = c._synthetic ? "" : c.thread_url || "";
  const isOsusumejou = c.source === "osusumejou" || c.source_file === "osusumejou.json";
  el.className =
    "comment" +
    (url ? " is-link" : "") +
    (c._synthetic ? " is-context" : "") +
    (nested ? " is-reply" : "");
  if (url) {
    el.dataset.href = url;
    el.setAttribute("role", "link");
    el.tabIndex = 0;
    el.title = isOsusumejou
      ? "クリックでオススメ嬢の口コミを開く"
      : "クリックで爆サイの該当レスを開く";
  }
  const score = Number(c.score ?? 0);
  const hasScore = c.score != null && c.score !== "";
  const scoreLabel = c._synthetic
    ? "引用元"
    : c.score_method === "votes"
      ? `投票 ${c.good ?? 0}-${c.bad ?? 0}`
      : score > 0
        ? "極性 +"
        : score < 0
          ? "極性 −"
          : "極性 0";
  const scoreClass = c._synthetic
    ? "ctx"
    : score > 0
      ? "pos"
      : score < 0
        ? "neg"
        : "neu";
  const profileHref = (() => {
    if (!showCast || !c.cast_name || !state.data) return "";
    const person = staffList().find((p) => p.name === c.cast_name);
    return (person && person.official_href) || "";
  })();
  const castForHighlight = c.cast_name || state.selected || "";
  const castNameHtml = castForHighlight
    ? markSearchText(c.cast_name || castForHighlight, castForHighlight)
    : "";
  const castBit =
    showCast && c.cast_name && !c._synthetic
      ? profileHref
        ? `<a class="comment-cast" href="${escapeAttr(
            profileHref
          )}" target="_blank" rel="noopener" title="公式プロフィール">${castNameHtml}</a>`
        : `<button type="button" class="comment-cast" data-name="${escapeAttr(
            c.cast_name
          )}">${castNameHtml}</button>`
      : "";
  const openLabel = isOsusumejou ? "オススメ嬢で開く" : "爆サイで開く";
  const openBit = url
    ? `<a class="comment-open" href="${escapeAttr(url)}" target="_blank" rel="noopener">${openLabel}</a>`
    : "";
  const resLabel = c._synthetic
    ? "引用"
    : isOsusumejou
      ? "口コミ"
      : c.res != null && c.res !== ""
        ? `#${escapeHtml(String(c.res))}`
        : "#?";
  const resBit = url
    ? `<a class="comment-res" href="${escapeAttr(url)}" target="_blank" rel="noopener">${resLabel}</a>`
    : `<span>${resLabel}</span>`;
  const bodyText =
    window.MitechoComments && MitechoComments.displayBody
      ? MitechoComments.displayBody(c, { nested: nested || !!c._synthetic })
      : c.body || "";
  const showQuote = !hideQuote && !c._synthetic && c.quote;
  const scoreBit =
    c._synthetic || hasScore
      ? `<span class="score-pill ${scoreClass}">${escapeHtml(scoreLabel)}${
          c._synthetic || !hasScore
            ? ""
            : ` (${score > 0 ? "+" : ""}${score})`
        }</span>`
      : "";
  el.innerHTML = `
      <div class="meta">
        ${castBit}
        ${resBit}
        <span>${escapeHtml(c.datetime || "")}</span>
        ${
          depth === 0 && c.thread_title
            ? `<span>${markSearchText(c.thread_title || "", castForHighlight)}</span>`
            : ""
        }
        ${scoreBit}
        ${openBit}
      </div>
      <p class="body">${markSearchText(bodyText || "", castForHighlight)}</p>
      ${
        showQuote
          ? `<p class="quote">引用: ${markSearchText(c.quote, castForHighlight)}</p>`
          : ""
      }
    `;
  const castBtn = el.querySelector("button.comment-cast");
  if (castBtn) {
    castBtn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      selectName(castBtn.dataset.name, true);
    });
  }
  const castLink = el.querySelector("a.comment-cast");
  if (castLink) {
    castLink.addEventListener("click", (e) => e.stopPropagation());
  }
  if (url) {
    const open = () => window.open(url, "_blank", "noopener");
    el.addEventListener("click", (e) => {
      if (e.target.closest("a, button, .comment-cast")) return;
      open();
    });
    el.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      if (e.target.closest("a, button, .comment-cast")) return;
      e.preventDefault();
      open();
    });
  }
  box.appendChild(el);
}

function renderCommentSearchResults() {
  const q = (state.query || "").trim();
  const box = $("comments");
  if (!q || !window.MitechoSearch) return false;
  const hits = MitechoSearch.searchComments(state.data, q, 80);
  $("selectedName").textContent = `コメント検索「${q}」`;
  if ($("selectedMeta")) {
    $("selectedMeta").textContent = `${hits.length} 件表示（多い場合は先頭のみ）`;
  }
  if ($("selectedWeek")) $("selectedWeek").innerHTML = "";
  box.innerHTML = "";
  if (!hits.length) {
    box.innerHTML = `<p class="empty">「${escapeHtml(q)}」に一致するコメントはありません。</p>`;
    return true;
  }
  const note = document.createElement("p");
  note.className = "search-filter-note";
  note.textContent =
    "ヒットしたコメントをツリー表示しています。名前を押すと公式プロフィールが別タブで開きます。";
  box.appendChild(note);
  appendCommentForest(box, hits, { showCast: true });
  return true;
}

function selectName(name, scroll = true) {
  state.selected = name;
  renderRoster();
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
  const bakusaiNav = $("bakusaiNav");
  if (bakusaiNav) {
    if (shop.bakusai) {
      bakusaiNav.href = shop.bakusai;
      bakusaiNav.hidden = false;
    } else {
      bakusaiNav.hidden = true;
    }
  }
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
  const mode = state.boardMode;
  document.querySelectorAll(".view-link").forEach((a) => {
    const view = a.getAttribute("data-view");
    if (!view) return;
    a.classList.toggle("active", view === mode);
  });
}

function applyBoardMode(mode, { scroll } = {}) {
  if (mode === "week") state.boardMode = "week";
  else if (mode === "fav") state.boardMode = "fav";
  else if (mode === "visited") state.boardMode = "visited";
  else state.boardMode = "today";
  const wantHash = hashForBoardMode(state.boardMode);
  if (location.hash !== wantHash && location.hash !== "#board") {
    history.replaceState(null, "", `${location.pathname}${location.search}${wantHash}`);
  } else if (location.hash === "#board") {
    history.replaceState(null, "", `${location.pathname}${location.search}${wantHash}`);
  }
  syncBoardChrome();
  syncViewNav();
  renderRoster();
  if (scroll) {
    const board = $("board");
    if (board) board.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function setupBoardMode() {
  state.boardMode = boardModeFromHash();
  const wantHash = hashForBoardMode(state.boardMode);
  if (!location.hash || location.hash === "#board") {
    history.replaceState(
      null,
      "",
      `${location.pathname}${location.search}${wantHash}`
    );
  }
  syncBoardChrome();
  window.addEventListener("hashchange", () => {
    const next = boardModeFromHash();
    if (next === state.boardMode) {
      syncViewNav();
      return;
    }
    applyBoardMode(next, { scroll: true });
  });
  window.addEventListener("mitecho:marks-change", () => {
    if (state.boardMode === "fav" || state.boardMode === "visited") {
      renderRoster();
    }
    syncBoardChrome();
    syncViewNav();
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

function applySearch(q) {
  state.query = q || "";
  if (window.MitechoSearch) MitechoSearch.syncQueryParam(state.query);
  const needle = (state.query || "").trim();
  if (needle) {
    // ワード検索は常に店舗全体のヒットを出す。
    // 選択中キャスト（自動選択のキヨシ等）に張り付くと他キャストの結果が見えない。
    state.selected = null;
    renderRoster();
    renderCommentSearchResults();
    return;
  }
  renderRoster();
  if (state.selected) {
    renderDetail(state.selected);
  }
}

function setupSearch() {
  const input = $("castSearch");
  if (!input || !window.MitechoSearch) return;
  const shop = state.data.shop || {};
  input.placeholder = MitechoSearch.placeholderFor(shop);
  const initial = new URLSearchParams(location.search).get("q") || "";
  if (initial) input.value = initial;
  state.query = initial;
  MitechoSearch.bindSearchBox(input, (q) => applySearch(q));
}

async function boot() {
  if (window.MitechoShop) {
    await MitechoShop.renderShopSwitch("shopSwitch");
  }
  const wanted =
    (window.MitechoShop && MitechoShop.currentShop()) || "bra";
  if (window.MitechoShop && MitechoShop.applyHeroForShop) {
    MitechoShop.applyHeroForShop(wanted);
  }
  const dataUrl =
    (window.MitechoShop && MitechoShop.dataUrl(wanted)) ||
    `./data/${wanted}.json`;
  const res = await fetch(dataUrl, { cache: "no-store" });
  if (!res.ok) throw new Error(`${res.status} ${dataUrl}`);
  state.data = await res.json();
  if (state.data.shop_id && state.data.shop_id !== wanted) {
    throw new Error(
      `店舗データの不一致: 要求=${wanted} 実際=${state.data.shop_id}`
    );
  }
  renderMeta();
  setupBoardMode();
  setupWatchSync();
  setupSearch();
  renderRoster();
  syncViewNav();
  if (window.MitechoShop) MitechoShop.rewriteInternalLinks();

  const params = new URLSearchParams(location.search);
  const fromQuery = params.get("name");
  if (fromQuery) {
    selectName(fromQuery, true);
    if ((state.query || "").trim()) renderDetail(fromQuery);
    return;
  }

  if ((state.query || "").trim()) {
    applySearch(state.query);
    return;
  }

  const pool =
    state.boardMode === "today" ||
    state.boardMode === "fav" ||
    state.boardMode === "visited"
      ? rosterPeople()
      : state.data.schedule || [];
  const preferred =
    pool.find((g) => commentsFor(g.name).length) ||
    pool[0] ||
    staffList().find((g) => commentsFor(g.name).length);
  if (preferred) selectName(preferred.name, false);
}

boot().catch((err) => {
  $("comments").innerHTML = `<p class="empty">データの読み込みに失敗しました: ${escapeHtml(err.message)}</p>`;
});
