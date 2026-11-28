const bridge = window.AstrBotPluginView || window.AstrBotPluginPage;
const peopleEl = document.querySelector("#people");
const listEl = document.querySelector("#list");
const metaEl = document.querySelector("#meta");
const statusEl = document.querySelector("#status");
const approveAll = document.querySelector("#approve-all");

const state = {
  userId: "",
  tab: "pending",
  profile: null,
};

function say(text) {
  statusEl.textContent = text || "";
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&")
    .replaceAll("<", "<")
    .replaceAll(">", ">")
    .replaceAll('"', """);
}

async function loadPeople() {
  const rows = await bridge.apiGet("profiles");
  peopleEl.replaceChildren();
  if (!rows.length) {
    peopleEl.innerHTML = `<li class="empty">还没有人产生档案。先在聊天里说几句。</li>`;
    state.userId = "";
    state.profile = null;
    render();
    return;
  }
  if (!rows.some((row) => row.user_id === state.userId)) {
    state.userId = rows[0].user_id;
  }
  for (const row of rows) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "person" + (row.user_id === state.userId ? " on" : "");
    const name = row.user_name || row.title || row.user_id;
    button.innerHTML = `${escapeHtml(name)}<small>待审 ${row.pending} · ${escapeHtml(row.user_id)}</small>`;
    button.addEventListener("click", () => {
      state.userId = row.user_id;
      loadProfile();
      loadPeople();
    });
    const item = document.createElement("li");
    item.append(button);
    peopleEl.append(item);
  }
}

async function loadProfile() {
  if (!state.userId) return;
  say("在读档案…");
  state.profile = await bridge.apiGet(`profile/${encodeURIComponent(state.userId)}`);
  say("");
  render();
}

function render() {
  const profile = state.profile;
  approveAll.hidden = state.tab !== "pending";
  if (!profile) {
    metaEl.textContent = "";
    listEl.innerHTML = `<p class="empty">选一个人，或者等聊天里学出第一条。</p>`;
    return;
  }
  const tags = (profile.style_tags || []).join("，") || "还没写标签";
  metaEl.textContent = `${profile.title || "表达学习"} · ${profile.gear} · ${tags} · 样本 ${profile.sample_count ?? 0} · 更新 ${profile.updated_at || "—"}`;
  if (state.tab === "scene") {
    renderScenes(profile.scene_rules || []);
    return;
  }
  const rules = (profile.rules || []).filter((rule) => rule.state === state.tab);
  if (!rules.length) {
    listEl.innerHTML = `<p class="empty">这一栏是空的。</p>`;
    return;
  }
  listEl.replaceChildren();
  for (const rule of rules) {
    listEl.append(ruleCard(rule));
  }
}

function ruleCard(rule) {
  const card = document.createElement("article");
  card.className = "card";
  const quotes = (rule.evidence || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  card.innerHTML = `
    <p class="situation">${escapeHtml(rule.situation)}</p>
    <h3 class="pattern">${escapeHtml(rule.pattern || "（没有固定说法）")}</h3>
    <p class="detail"><span>用法</span> ${escapeHtml(rule.instruction || "—")}</p>
    <p class="detail"><span>别用</span> ${escapeHtml(rule.avoid || "—")}</p>
    <p class="detail"><span>${escapeHtml(rule.kind)} / ${escapeHtml(rule.intent)}</span> · 证据 ${rule.evidence_count} · 用过 ${rule.use_count} · 置信 ${rule.confidence}</p>
    ${quotes ? `<ul class="quotes">${quotes}</ul>` : ""}
    <div class="actions">
      ${state.tab !== "approved" ? `<button type="button" data-act="approve" class="primary">通过</button>` : ""}
      ${state.tab !== "rejected" ? `<button type="button" data-act="reject" class="danger">拒绝</button>` : ""}
      <button type="button" data-act="edit">修改</button>
    </div>
    <form class="editor">
      <label>情境<input name="situation" value="${escapeHtml(rule.situation)}" /></label>
      <label>说法<input name="pattern" value="${escapeHtml(rule.pattern)}" /></label>
      <label class="wide">用法<textarea name="instruction">${escapeHtml(rule.instruction)}</textarea></label>
      <label class="wide">别用<textarea name="avoid">${escapeHtml(rule.avoid)}</textarea></label>
      <label>意向<input name="intent" value="${escapeHtml(rule.intent)}" /></label>
      <label>类型
        <select name="kind">
          <option value="style" ${rule.kind === "style" ? "selected" : ""}>style</option>
          <option value="grammar" ${rule.kind === "grammar" ? "selected" : ""}>grammar</option>
        </select>
      </label>
      <div class="actions wide"><button type="submit" class="primary">保存修改</button></div>
    </form>
  `;
  card.querySelectorAll("[data-act]").forEach((button) => {
    button.addEventListener("click", () => {
      if (button.dataset.act === "edit") {
        card.querySelector(".editor").classList.toggle("open");
        return;
      }
      review({ action: button.dataset.act, rule_id: rule.id });
    });
  });
  card.querySelector("form").addEventListener("submit", (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    review({
      action: "save",
      rule_id: rule.id,
      situation: form.get("situation"),
      pattern: form.get("pattern"),
      instruction: form.get("instruction"),
      avoid: form.get("avoid"),
      intent: form.get("intent"),
      kind: form.get("kind"),
    });
  });
  return card;
}

function renderScenes(rows) {
  if (!rows.length) {
    listEl.innerHTML = `<p class="empty">样本还不够，场景习惯还没出来。</p>`;
    return;
  }
  listEl.replaceChildren();
  for (const rule of rows) {
    const card = document.createElement("article");
    card.className = "card";
    card.innerHTML = `
      <p class="situation">${escapeHtml(rule.label || rule.scene)} · ${escapeHtml(rule.state)} · 证据 ${rule.evidence ?? 0}</p>
      <h3 class="pattern">${escapeHtml(rule.instruction || "")}</h3>
      <div class="actions">
        <button type="button" class="primary" data-scene="approve">启用</button>
        <button type="button" data-scene="reset">改回待审</button>
      </div>
    `;
    card.querySelector('[data-scene="approve"]').addEventListener("click", () => {
      review({ action: "approve_scene", scene: rule.scene });
    });
    card.querySelector('[data-scene="reset"]').addEventListener("click", () => {
      review({ action: "reset_scene", scene: rule.scene });
    });
    listEl.append(card);
  }
}

async function review(body) {
  say("在写…");
  try {
    const result = await bridge.apiPost("review", { user_id: state.userId, state: state.tab, ...body });
    if (result?.profile) state.profile = result.profile;
    say(result?.changed ? `改了 ${result.changed} 条` : "好了");
    await loadPeople();
    render();
  } catch (error) {
    say(error?.message || "没写成");
  }
}

document.querySelectorAll(".tabs button").forEach((button) => {
  button.addEventListener("click", () => {
    state.tab = button.dataset.state;
    document.querySelectorAll(".tabs button").forEach((item) => item.classList.toggle("on", item === button));
    render();
  });
});

approveAll.addEventListener("click", () => review({ action: "approve_pending" }));
document.querySelector("#refresh").addEventListener("click", async () => {
  await loadPeople();
  await loadProfile();
});

const context = await bridge.ready();
if (context?.isDark) document.body.classList.add("dark");
await loadPeople();
await loadProfile();
