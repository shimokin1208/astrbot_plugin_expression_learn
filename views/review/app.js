(function () {
  const statusEl = document.querySelector("#status");
  const peopleEl = document.querySelector("#people");
  const listEl = document.querySelector("#list");
  const metaEl = document.querySelector("#meta");
  const extraEl = document.querySelector("#extra");
  const editor = document.querySelector("#editor");
  const hint = document.querySelector("#editor-hint");
  const userIdInput = document.querySelector("#user-id");
  const userNameInput = document.querySelector("#user-name");
  const archiveInput = document.querySelector("#archive");

  const state = {
    bridge: null,
    userId: "",
    tab: "pending",
    profile: null,
    ruleId: "",
    openId: "",
  };

  function say(text, bad) {
    statusEl.textContent = text || "";
    statusEl.classList.toggle("bad", Boolean(bad));
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&" + "amp;")
      .replace(/</g, "&" + "lt;")
      .replace(/>/g, "&" + "gt;")
      .replace(/"/g, "&" + "quot;");
  }

  function waitForBridge() {
    return new Promise((resolve) => {
      const found = () => window.AstrBotPluginView || window.AstrBotPluginPage;
      if (found()) {
        resolve(found());
        return;
      }
      let tries = 0;
      const timer = setInterval(() => {
        tries += 1;
        const bridge = found();
        if (bridge || tries > 80) {
          clearInterval(timer);
          resolve(bridge || null);
        }
      }, 50);
    });
  }

  function fillEditor(rule) {
    const fields = ["situation", "pattern", "instruction", "avoid", "intent", "kind"];
    for (const name of fields) {
      const input = editor.elements[name];
      if (!input) continue;
      input.value = rule ? rule[name] || (name === "kind" ? "style" : "") : "";
      input.disabled = !rule;
    }
    hint.textContent = rule
      ? "改完点保存。通过之后，对得上场景才会用进回复。"
      : "先在左边点一条。这里的字会进回复用的参考，不是直接替换发出去的句子。";
  }

  function renderPeople(rows) {
    peopleEl.replaceChildren();
    if (!rows.length) {
      peopleEl.innerHTML = '<li class="empty">还没有档案。上面贴一份，或先在聊天里说话。</li>';
      return;
    }
    for (const row of rows) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "person" + (row.user_id === state.userId ? " on" : "");
      const name = row.user_name || row.title || row.user_id;
      button.innerHTML = escapeHtml(name) + "<small>待审 " + row.pending + " · 已采纳 " + row.approved + "</small>";
      button.addEventListener("click", () => {
        state.userId = row.user_id;
        userIdInput.value = row.user_id;
        state.openId = "";
        state.ruleId = "";
        loadProfile();
      });
      const item = document.createElement("li");
      item.append(button);
      peopleEl.append(item);
    }
  }

  function render() {
    const profile = state.profile;
    if (!profile) {
      metaEl.textContent = "";
      listEl.innerHTML = '<p class="empty">选一个人，或先导入档案。</p>';
      extraEl.replaceChildren();
      fillEditor(null);
      return;
    }
    const tags = (profile.style_tags || []).join("，");
    metaEl.textContent = (profile.title || "表达学习") + " · " + profile.gear + (tags ? " · " + tags : "") + " · 样本 " + (profile.sample_count || 0);
    if (state.tab === "scene") {
      renderScenes(profile.scene_rules || []);
      fillEditor(null);
    } else {
      const rules = (profile.rules || []).filter((rule) => rule.state === state.tab);
      renderRules(rules);
    }
    renderExtra(profile);
  }

  function ensureOneOpen(rules) {
    if (!rules.length) {
      state.openId = "";
      return;
    }
    if (!rules.some((rule) => rule.id === state.ruleId)) {
      state.ruleId = rules[0].id;
    }
    if (!rules.some((rule) => rule.id === state.openId)) {
      state.openId = state.ruleId || rules[0].id;
    }
  }

  function fieldBlock(kind, label, bodyHtml) {
    return '<div class="field field-' + kind + '">' +
      '<span class="field-label">' + escapeHtml(label) + "</span>" +
      '<div class="field-body">' + bodyHtml + "</div>" +
      "</div>";
  }

  function evidenceHtml(rule) {
    const quotes = Array.isArray(rule.evidence) ? rule.evidence.filter(Boolean) : [];
    if (!quotes.length) {
      return '<p class="evidence-empty">这条还没有挂上事例原句。学习时会把样本里的原话挂在这里。</p>';
    }
    return '<ul class="evidence-list">' +
      quotes.map((item) => "<li>" + escapeHtml(item) + "</li>").join("") +
      "</ul>";
  }

  function renderRules(rules) {
    listEl.replaceChildren();
    if (!rules.length) {
      listEl.innerHTML = '<p class="empty">这一栏是空的。</p>';
      state.openId = "";
      if (!state.ruleId) fillEditor(null);
      return;
    }
    ensureOneOpen(rules);

    for (const rule of rules) {
      const open = rule.id === state.openId;
      const selected = rule.id === state.ruleId;
      const card = document.createElement("article");
      card.className = "rule-card state-" + (rule.state || "pending") +
        (selected ? " on" : "") +
        (open ? " open" : "");
      card.dataset.id = rule.id;

      const head = document.createElement("button");
      head.type = "button";
      head.className = "rule-head";
      const kindLabel = rule.kind === "grammar" ? "句式" : "说法";
      const evidenceCount = rule.evidence_count || (rule.evidence || []).length || 0;
      const metaBits = [kindLabel, rule.intent || "casual", "原句 " + evidenceCount];
      const stateLabel = rule.state === "approved" ? "已采纳" : rule.state === "rejected" ? "已拒绝" : "待审";
      head.innerHTML = '<div class="rule-topline">' +
        '<span class="badge">' + escapeHtml(stateLabel) + "</span>" +
        "<span>" + escapeHtml(metaBits.join(" · ")) + "</span>" +
        '<span class="chevron">' + (open ? "收起" : "展开") + "</span>" +
        "</div>" +
        fieldBlock("situation", "情境", escapeHtml(rule.situation || "没写情境")) +
        fieldBlock("pattern", "说法", escapeHtml(rule.pattern || "（没有固定说法）"));

      head.addEventListener("click", () => {
        state.ruleId = rule.id;
        if (state.openId === rule.id) {
          state.openId = "";
        } else {
          state.openId = rule.id;
        }
        render();
      });

      const body = document.createElement("div");
      body.className = "rule-body";
      body.innerHTML = fieldBlock("instruction", "用法", escapeHtml(rule.instruction || "（空）")) +
        fieldBlock("avoid", "别用", escapeHtml(rule.avoid || "（没有）")) +
        fieldBlock("evidence", "事例原句", evidenceHtml(rule));

      card.append(head, body);
      listEl.append(card);
    }
    fillEditor(rules.find((rule) => rule.id === state.ruleId) || null);
  }

  function renderScenes(rows) {
    listEl.replaceChildren();
    if (!rows.length) {
      listEl.innerHTML = '<p class="empty">还没有场景习惯。</p>';
      return;
    }
    for (const rule of rows) {
      const card = document.createElement("article");
      card.className = "scene-card";
      card.innerHTML = fieldBlock("situation", "场景", escapeHtml((rule.label || rule.scene) + " · " + (rule.state || ""))) +
        fieldBlock("instruction", "习惯", escapeHtml(rule.instruction || ""));
      const actions = document.createElement("div");
      actions.className = "actions";
      const on = document.createElement("button");
      on.type = "button";
      on.className = "primary";
      on.textContent = "启用";
      on.addEventListener("click", () => review({ action: "approve_scene", scene: rule.scene }));
      const off = document.createElement("button");
      off.type = "button";
      off.textContent = "改回待审";
      off.addEventListener("click", () => review({ action: "reset_scene", scene: rule.scene }));
      actions.append(on, off);
      card.append(actions);
      listEl.append(card);
    }
  }

  function renderExtra(profile) {
    extraEl.replaceChildren();
    const banned = profile.banned || [];
    const samples = profile.recent_samples || [];
    const block = document.createElement("div");
    block.className = "extra";
    block.innerHTML = "<h2>别说</h2><p>" + (banned.length ? escapeHtml(banned.join("、")) : "没有") + "</p>" +
      "<h2>最近原话</h2>" +
      (samples.length ? "<ul class=\"quotes\">" + samples.map((item) => "<li>" + escapeHtml(item) + "</li>").join("") + "</ul>" : "<p class=\"empty\">没有原话样本。</p>");
    extraEl.append(block);
  }

  async function loadPeople() {
    const rows = await state.bridge.apiGet("profiles");
    const list = Array.isArray(rows) ? rows : [];
    if (!state.userId && list.length) state.userId = list[0].user_id;
    if (state.userId && !userIdInput.value) userIdInput.value = state.userId;
    renderPeople(list);
    return list;
  }

  async function loadProfile() {
    if (!state.userId) {
      state.profile = null;
      render();
      return;
    }
    say("在读档案…");
    state.profile = await state.bridge.apiGet("profile/" + encodeURIComponent(state.userId));
    say("");
    render();
    await loadPeople();
  }

  async function review(body) {
    say("在写…");
    try {
      const result = await state.bridge.apiPost("review", Object.assign({ user_id: state.userId }, body));
      if (result && result.profile) {
        state.profile = result.profile;
        if (result.profile.user_id) {
          state.userId = result.profile.user_id;
          userIdInput.value = state.userId;
        }
      }
      say(result && result.note ? result.note : (result && result.changed ? "改了 " + result.changed + " 条" : "好了"));
      render();
      await loadPeople();
      return true;
    } catch (error) {
      say(error && error.message ? error.message : "没写成", true);
      return false;
    }
  }

  function currentFields() {
    const form = new FormData(editor);
    return {
      situation: form.get("situation"),
      pattern: form.get("pattern"),
      instruction: form.get("instruction"),
      avoid: form.get("avoid"),
      intent: form.get("intent"),
      kind: form.get("kind"),
    };
  }

  document.querySelectorAll(".tabs button").forEach((button) => {
    button.addEventListener("click", () => {
      state.tab = button.dataset.state;
      state.ruleId = "";
      state.openId = "";
      document.querySelectorAll(".tabs button").forEach((item) => {
        item.classList.toggle("on", item === button);
      });
      render();
    });
  });

  document.querySelector("#refresh").addEventListener("click", async () => {
    try {
      await loadPeople();
      await loadProfile();
    } catch (error) {
      say(error && error.message ? error.message : "刷新失败", true);
    }
  });

  editor.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!state.ruleId) return;
    review(Object.assign({ action: "save", rule_id: state.ruleId }, currentFields()));
  });

  document.querySelector("#do-approve").addEventListener("click", () => {
    if (!state.ruleId) return;
    review(Object.assign({ action: "approve", rule_id: state.ruleId }, currentFields()));
  });

  document.querySelector("#do-reject").addEventListener("click", () => {
    if (!state.ruleId) return;
    review({ action: "reject", rule_id: state.ruleId });
  });

  document.querySelector("#approve-all").addEventListener("click", () => {
    review({ action: "approve_pending" });
  });

  document.querySelector("#do-import").addEventListener("click", () => {
    const text = archiveInput.value.trim();
    if (!text) {
      say("先贴档案", true);
      return;
    }
    review({
      action: "import",
      user_id: state.userId || userIdInput.value.trim(),
      user_name: userNameInput.value.trim(),
      text: text,
    }).then((ok) => {
      if (ok) archiveInput.value = "";
    });
  });

  (async function boot() {
    const bridge = await waitForBridge();
    if (!bridge) {
      say("页面桥没挂上，刷新插件详情再试。", true);
      return;
    }
    state.bridge = bridge;
    try {
      if (typeof bridge.ready === "function") await bridge.ready();
    } catch (_) {}
    try {
      await loadPeople();
      await loadProfile();
      say("可以审了。");
    } catch (error) {
      say(error && error.message ? error.message : "读档案失败", true);
    }
  })();
})();
