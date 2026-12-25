"use strict";

/* Common Ground front end. Statement files are read here in the browser and
   are never uploaded. Only chosen profile fields are sent to the server. */

const $ = (id) => document.getElementById(id);
const INTEREST_LABELS = Object.fromEntries(
  window.StatementParser.INTERESTS.map((i) => [i.id, i.label])
);

const state = {
  meta: { regions: [], languages: [], demo_mode: true },
  profile: null,              // logged-in profile from the server
  loggedIn: false,
  draft: null,                // profile being built in step 2
  counts: {},                 // private purchase counts, never sent anywhere
  selected: new Set(),
  accountMode: "signup",
  matches: [],
  conversations: [],
  openChatId: null,
  openChatProfile: null,
  chatSignature: "",
  matchesSignature: "",
  reportTarget: null,
  pollTimer: null,
};

/* ---------- small helpers ---------- */

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function showError(id, message) {
  const box = $(id);
  box.textContent = message || "";
  box.hidden = !message;
}

let toastTimer = null;
function toast(message) {
  const box = $("toast");
  box.textContent = message;
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 4200);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    method: options.method || "GET",
    headers: options.body ? { "Content-Type": "application/json" } : {},
    body: options.body ? JSON.stringify(options.body) : undefined,
    credentials: "same-origin",
  });
  let data = {};
  try { data = await response.json(); } catch (_) { /* empty body */ }
  if (!response.ok) throw new Error(data.error || "Something went wrong. Please try again.");
  return data;
}

/* Simple cartoon faces, drawn from a seed so each person keeps their face. */
function faceSvg(seedText) {
  let seed = 0;
  for (const ch of String(seedText)) seed = (seed * 31 + ch.charCodeAt(0)) >>> 0;
  const pick = (list) => list[seed % list.length];
  const skin = pick(["#ffd9b3", "#f2b98a", "#c68642", "#8d5524", "#ffdfc4", "#e0ac69"]);
  const hair = pick(["#351c3a", "#6b3a2a", "#d9a441", "#222222", "#b5533c", "#5b4364"]);
  const shirt = pick(["#ff6b5e", "#2f6fed", "#ffd93d", "#37b98a", "#ff9ecb"]);
  const style = seed % 3;
  const hairShape = style === 0
    ? `<path d="M22 44 Q50 8 78 44 L78 34 Q50 16 22 34 Z" fill="${hair}"/>`
    : style === 1
      ? `<circle cx="50" cy="26" r="17" fill="${hair}"/><rect x="24" y="24" width="10" height="34" rx="5" fill="${hair}"/><rect x="66" y="24" width="10" height="34" rx="5" fill="${hair}"/>`
      : `<path d="M24 40 Q30 14 50 14 Q72 14 76 40 Q62 26 50 27 Q36 26 24 40Z" fill="${hair}"/>`;
  return `<svg viewBox="0 0 100 100" role="img" aria-hidden="true" focusable="false">
    <circle cx="50" cy="50" r="47" fill="#fff3c9"/>
    <path d="M18 100 Q22 76 50 76 Q78 76 82 100 Z" fill="${shirt}"/>
    <circle cx="50" cy="48" r="27" fill="${skin}"/>
    ${hairShape}
    <circle cx="40" cy="49" r="3.2" fill="#351c3a"/>
    <circle cx="60" cy="49" r="3.2" fill="#351c3a"/>
    <circle cx="33" cy="58" r="4.5" fill="#ff9e9e" opacity="0.75"/>
    <circle cx="67" cy="58" r="4.5" fill="#ff9e9e" opacity="0.75"/>
    <path d="M41 60 Q50 68 59 60" stroke="#351c3a" stroke-width="3.4" fill="none" stroke-linecap="round"/>
  </svg>`;
}

/* ---------- view switching ---------- */

function showView(name, moveFocus = true) {
  for (const view of ["start", "choose", "account", "app"]) {
    $("view-" + view).hidden = view !== name;
  }
  $("header-login").hidden = state.loggedIn;
  $("header-logout").hidden = !state.loggedIn;
  window.scrollTo({ top: 0 });
  const heading = document.querySelector("#view-" + name + " h1, #view-" + name + " h2");
  if (heading && moveFocus) {
    heading.setAttribute("tabindex", "-1");
    heading.focus({ preventScroll: true });
  }
}

/* ---------- step 1: statement ---------- */

async function readPdfText(file) {
  if (!window.pdfjsLib) {
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "/static/vendor/pdf.min.js";
      script.onload = resolve;
      script.onerror = () => reject(new Error(
        "The PDF reader could not load. Please use a CSV, OFX or QFX statement instead."));
      document.head.appendChild(script);
    });
    window.pdfjsLib.GlobalWorkerOptions.workerSrc =
      "/static/vendor/pdf.worker.min.js";
  }
  const data = await file.arrayBuffer();
  const pdf = await window.pdfjsLib.getDocument({ data }).promise;
  const lines = [];
  for (let pageNo = 1; pageNo <= pdf.numPages; pageNo++) {
    const page = await pdf.getPage(pageNo);
    const content = await page.getTextContent();
    let currentY = null;
    let line = [];
    for (const item of content.items) {
      const y = Math.round(item.transform[5]);
      if (currentY !== null && Math.abs(y - currentY) > 2) {
        lines.push(line.join(" "));
        line = [];
      }
      currentY = y;
      line.push(item.str);
    }
    if (line.length) lines.push(line.join(" "));
  }
  return lines.join("\n");
}

async function handleStatementFile(file) {
  showError("start-error", "");
  try {
    let result;
    if (/\.pdf$/i.test(file.name) || file.type === "application/pdf") {
      const text = await readPdfText(file);
      const transactions = window.StatementParser.parsePdfText(text);
      result = { transactions, counts: window.StatementParser.countInterests(transactions) };
    } else {
      const text = await file.text(); // read locally; never uploaded
      result = window.StatementParser.parseStatementText(text, file.name);
    }
    if (!result.transactions.length) {
      throw new Error("We could not read purchases from that file. Try a CSV, PDF, OFX or QFX statement, or pick interests by hand.");
    }
    startChoosing(result.counts, "statement");
  } catch (error) {
    showError("start-error", error.message);
  }
}

function startChoosing(counts, source) {
  state.counts = counts || {};
  state.selected = new Set(Object.keys(state.counts));
  if (state.profile) {
    for (const id of state.profile.interests) state.selected.add(id);
  }
  $("choose-intro").textContent = source === "manual"
    ? "Pick the interests you want to share. You can change them any time."
    : source === "edit"
      ? "Update what others see. Purchase counts from a statement are only ever shown to you."
      : "These interests were found in your statement. The purchase counts are only for you — nobody else ever sees them. Remove anything you do not want to share.";
  renderChoose();
  showView("choose");
}

function renderChoose() {
  const found = $("found-interests");
  found.replaceChildren();
  const foundIds = Object.keys(state.counts)
    .sort((a, b) => state.counts[b] - state.counts[a]);
  if (!foundIds.length) {
    found.appendChild(el("p", "hint", "No interests found yet — add some below."));
  }
  for (const id of foundIds) {
    if (!state.selected.has(id)) continue;
    const chip = el("button", "chip selected");
    chip.type = "button";
    chip.setAttribute("aria-pressed", "true");
    chip.append(
      el("span", "", INTEREST_LABELS[id]),
      el("span", "count", state.counts[id] + (state.counts[id] === 1 ? " purchase" : " purchases")),
      el("span", "remove", "✕")
    );
    chip.title = "Remove " + INTEREST_LABELS[id];
    chip.addEventListener("click", () => { state.selected.delete(id); renderChoose(); });
    found.appendChild(chip);
  }

  const all = $("all-interests");
  all.replaceChildren();
  for (const interest of window.StatementParser.INTERESTS) {
    const selected = state.selected.has(interest.id);
    const chip = el("button", "chip" + (selected ? " selected" : ""), interest.label);
    chip.type = "button";
    chip.setAttribute("aria-pressed", String(selected));
    chip.addEventListener("click", () => {
      if (selected) state.selected.delete(interest.id);
      else state.selected.add(interest.id);
      renderChoose();
    });
    all.appendChild(chip);
  }
  renderPreview();
}

function draftFromForm() {
  const languages = [...document.querySelectorAll("#language-options input:checked")]
    .map((input) => input.value);
  return {
    nickname: $("nickname").value.trim(),
    city: $("city").value.trim(),
    region: $("region").value,
    languages,
    interests: [...state.selected],
    age_confirmed: $("age-confirmed").checked,
  };
}

function profileCard(profile, sharedIds) {
  const card = el("div", "profile-card");
  const face = el("div", "face");
  face.innerHTML = faceSvg(profile.nickname || "friend"); // generated SVG, no user text
  card.appendChild(face);
  const nameRow = el("h4", "", profile.nickname || "Your nickname");
  card.appendChild(nameRow);
  if (profile.is_demo) card.appendChild(el("span", "demo-flag", "Demo person"));
  const where = [profile.city, profile.region].filter(Boolean).join(" · ");
  card.appendChild(el("p", "where", where || "Somewhere in the world"));
  const tags = el("div", "tag-cloud");
  for (const id of profile.interests || []) {
    tags.appendChild(el("span", "tag" + (sharedIds && sharedIds.includes(id) ? " shared" : ""),
      INTEREST_LABELS[id] || id));
  }
  if (!(profile.interests || []).length) {
    tags.appendChild(el("span", "tag", "Pick at least 3 interests"));
  }
  card.appendChild(tags);
  if ((profile.languages || []).length) {
    card.appendChild(el("p", "languages", "Speaks " + profile.languages.join(", ")));
  }
  return card;
}

function renderPreview() {
  const preview = $("profile-preview");
  preview.replaceChildren(profileCard(draftFromForm(), null));
  preview.firstChild.classList.remove("profile-card");
  preview.classList.add("profile-card");
}

/* ---------- step 3: account ---------- */

function setAccountMode(mode) {
  state.accountMode = mode;
  $("tab-signup").setAttribute("aria-selected", String(mode === "signup"));
  $("tab-login").setAttribute("aria-selected", String(mode === "login"));
  $("account-heading").textContent = mode === "signup" ? "Create your account" : "Welcome back";
  $("account-submit").textContent = mode === "signup"
    ? "Create account and see matches" : "Log in and see matches";
  $("password").autocomplete = mode === "signup" ? "new-password" : "current-password";
  $("password-hint").hidden = mode !== "signup";
  showError("account-error", "");
}

/* ---------- step 4: matches ---------- */

function filterQuery() {
  const params = new URLSearchParams();
  if ($("filter-region").value) params.set("region", $("filter-region").value);
  if ($("filter-language").value) params.set("language", $("filter-language").value);
  if ($("filter-interest").value) params.set("interest", $("filter-interest").value);
  params.set("demo", $("demo-toggle").checked && state.meta.demo_mode ? "1" : "0");
  return params.toString();
}

async function loadMatches(force) {
  const data = await api("/api/matches?" + filterQuery());
  const signature = JSON.stringify(data.matches.map((m) => [m.profile.id, m.state, m.score]));
  if (!force && signature === state.matchesSignature) return;
  /* Never rebuild the list while someone is typing. */
  const active = document.activeElement;
  if (!force && active && (active.tagName === "TEXTAREA" || active.tagName === "INPUT")) return;
  state.matchesSignature = signature;
  state.matches = data.matches;
  renderMatches();
}

function renderMatches() {
  const wrap = $("matches");
  wrap.replaceChildren();
  $("matches-empty").hidden = state.matches.length > 0;
  $("demo-note").hidden = !($("demo-toggle").checked && state.meta.demo_mode);

  for (const match of state.matches) {
    const profile = match.profile;
    const card = profileCard(profile, match.shared_interests);
    card.classList.add("match-card");
    const score = el("span", "score", match.score + "% match");
    card.insertBefore(score, card.firstChild);

    const sharedNames = match.shared_interests.map((id) => INTEREST_LABELS[id]).join(", ");
    card.appendChild(el("p", "shared-line", "You both like: " + sharedNames));
    if (match.shared_languages.length) {
      card.appendChild(el("p", "languages", "Shared language: " + match.shared_languages.join(", ")));
    }

    if (match.state === "mutual") {
      card.appendChild(el("p", "state-line", "You both said hi — chat is open."));
    } else if (match.state === "waiting") {
      card.appendChild(el("p", "state-line", "You said hi. Waiting for them."));
    } else if (match.state === "they_said_hi") {
      card.appendChild(el("p", "state-line", profile.nickname + " said hi to you."));
    }

    const actions = el("div", "match-actions");
    if (match.state === "mutual") {
      const chat = el("button", "button button-primary", "Open chat");
      chat.type = "button";
      chat.addEventListener("click", () => openChat(profile));
      actions.appendChild(chat);
    } else if (match.state !== "waiting") {
      const hi = el("button", "button button-primary",
        match.state === "they_said_hi" ? "Say hi back" : "Say hi");
      hi.type = "button";
      hi.addEventListener("click", async () => {
        hi.disabled = true;
        try {
          const result = await api("/api/say-hi", { method: "POST", body: { user_id: profile.id } });
          toast(result.mutual
            ? "You and " + profile.nickname + " both said hi. Chat is open."
            : "Hi sent to " + profile.nickname + ".");
          await refreshAll(true);
        } catch (error) { toast(error.message); hi.disabled = false; }
      });
      actions.appendChild(hi);
    }
    const hide = el("button", "button button-light", "Hide");
    hide.type = "button";
    hide.addEventListener("click", async () => {
      try {
        await api("/api/hide", { method: "POST", body: { user_id: profile.id } });
        toast(profile.nickname + " is hidden.");
        await loadMatches(true);
      } catch (error) { toast(error.message); }
    });
    const report = el("button", "button button-light", "Report & block");
    report.type = "button";
    report.addEventListener("click", () => openReport(profile));
    actions.append(hide, report);
    card.appendChild(actions);
    wrap.appendChild(card);
  }
}

/* ---------- chat ---------- */

async function loadConversations() {
  const data = await api("/api/conversations");
  const previousIds = new Set(state.conversations.map((c) => c.profile.id));
  state.conversations = data.conversations;
  const unread = data.conversations.reduce((sum, c) => sum + c.unread, 0);
  const badge = $("unread-badge");
  badge.textContent = String(unread);
  badge.hidden = unread === 0;

  const newOnes = data.conversations.filter((c) => !previousIds.has(c.profile.id));
  if (previousIds.size && newOnes.length) {
    toast("New match: you and " + newOnes[0].profile.nickname + " both said hi.");
  }
  renderConversations();
}

function renderConversations() {
  const wrap = $("conversations");
  wrap.replaceChildren();
  $("conversations-empty").hidden = state.conversations.length > 0;
  for (const convo of state.conversations) {
    const button = el("button", "conversation");
    button.type = "button";
    button.setAttribute("aria-current", String(convo.profile.id === state.openChatId));
    const face = el("span");
    face.innerHTML = faceSvg(convo.profile.nickname);
    const text = el("span");
    const who = el("span", "who", convo.profile.nickname +
      (convo.profile.is_demo ? " (demo)" : ""));
    const last = el("span", "last", convo.last_message || "Say hello!");
    text.append(who, document.createElement("br"), last);
    button.append(face, text);
    if (convo.unread) button.appendChild(el("span", "badge", String(convo.unread)));
    button.addEventListener("click", () => openChat(convo.profile));
    wrap.appendChild(button);
  }
}

function setAppTab(tab) {
  $("tab-matches").setAttribute("aria-selected", String(tab === "matches"));
  $("tab-chats").setAttribute("aria-selected", String(tab === "chats"));
  $("panel-matches").hidden = tab !== "matches";
  $("panel-chats").hidden = tab !== "chats";
  $("panel-settings").hidden = tab !== "settings";
}

async function openChat(profile) {
  state.openChatId = profile.id;
  state.openChatProfile = profile;
  state.chatSignature = "";
  setAppTab("chats");
  $("chat-box").hidden = false;
  const title = $("chat-title");
  title.replaceChildren();
  const who = el("span", "who");
  const face = el("span");
  face.innerHTML = faceSvg(profile.nickname);
  who.append(face, el("span", "", profile.nickname + (profile.is_demo ? " (demo person)" : "")));
  title.appendChild(who);
  $("chat-demo-note").hidden = !profile.is_demo;
  renderConversations();
  await loadMessages(true);
  $("chat-input").focus();
}

async function loadMessages(force) {
  if (!state.openChatId) return;
  let data;
  try {
    data = await api("/api/messages?user_id=" + state.openChatId);
  } catch (error) {
    if (force) toast(error.message);
    return;
  }
  const signature = JSON.stringify(data.messages.map((m) => m.id));
  if (!force && signature === state.chatSignature) return;
  const isNew = state.chatSignature && signature !== state.chatSignature;
  state.chatSignature = signature;

  const wrap = $("chat-messages");
  const nearBottom = wrap.scrollHeight - wrap.scrollTop - wrap.clientHeight < 120;
  /* Only the message list is rebuilt — the typing box is never touched. */
  wrap.replaceChildren();
  if (!data.messages.length) {
    wrap.appendChild(el("p", "hint", "No messages yet. A friendly hello about a shared interest is a great start."));
  }
  for (const message of data.messages) {
    wrap.appendChild(el("div", "bubble" + (message.mine ? " mine" : ""), message.body));
  }
  if (force || nearBottom || isNew) wrap.scrollTop = wrap.scrollHeight;
  loadConversations().catch(() => {});
}

/* ---------- report / block ---------- */

function openReport(profile) {
  state.reportTarget = profile;
  $("report-who").textContent = "Report " + profile.nickname + "?";
  $("report-reason").value = "";
  $("report-details").value = "";
  showError("report-error", "");
  $("report-dialog").showModal();
}

/* ---------- polling: new matches/messages without reloading ---------- */

async function refreshAll(force) {
  if (!state.profile) return;
  await Promise.all([
    loadMatches(force).catch(() => {}),
    loadConversations().catch(() => {}),
    loadMessages(false).catch(() => {}),
  ]);
}

function startPolling() {
  stopPolling();
  state.pollTimer = setInterval(() => refreshAll(false), 4000);
}
function stopPolling() {
  if (state.pollTimer) clearInterval(state.pollTimer);
  state.pollTimer = null;
}

/* ---------- entering the app ---------- */

async function enterApp() {
  $("app-greeting").textContent = "Matches for " + state.profile.nickname;
  showView("app");
  setAppTab("matches");
  await refreshAll(true);
  startPolling();
}

function fillProfileForm(profile) {
  $("nickname").value = profile.nickname || "";
  $("city").value = profile.city || "";
  if (profile.region) $("region").value = profile.region;
  for (const input of document.querySelectorAll("#language-options input")) {
    input.checked = (profile.languages || []).includes(input.value);
  }
  $("age-confirmed").checked = true;
}

/* ---------- wiring ---------- */

function buildStaticOptions() {
  $("brand-faces").innerHTML = faceSvg("Maya") + faceSvg("Liam") + faceSvg("Sofia");

  const region = $("region");
  region.replaceChildren(el("option", "", "Choose your region"));
  region.firstChild.value = "";
  for (const name of state.meta.regions) {
    const option = el("option", "", name);
    option.value = name;
    region.appendChild(option);
    const filterOption = el("option", "", name);
    filterOption.value = name;
    $("filter-region").appendChild(filterOption);
  }
  const languageWrap = $("language-options");
  languageWrap.replaceChildren();
  for (const name of state.meta.languages) {
    const label = el("label");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.value = name;
    if (name === "English") input.checked = true;
    label.append(input, el("span", "", name));
    languageWrap.appendChild(label);
    const filterOption = el("option", "", name);
    filterOption.value = name;
    $("filter-language").appendChild(filterOption);
  }
  for (const interest of window.StatementParser.INTERESTS) {
    const option = el("option", "", interest.label);
    option.value = interest.id;
    $("filter-interest").appendChild(option);
  }
  $("demo-toggle-wrap").hidden = !state.meta.demo_mode;
}

function wireEvents() {
  $("statement-file").addEventListener("change", (event) => {
    if (event.target.files[0]) handleStatementFile(event.target.files[0]);
    event.target.value = "";
  });
  const drop = $("drop-zone");
  for (const name of ["dragenter", "dragover"]) {
    drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.add("dragging"); });
  }
  for (const name of ["dragleave", "drop"]) {
    drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.remove("dragging"); });
  }
  drop.addEventListener("drop", (event) => {
    const file = event.dataTransfer.files[0];
    if (file) handleStatementFile(file);
  });
  $("use-sample").addEventListener("click", () => {
    const result = window.StatementParser.parseStatementText(
      window.StatementParser.SAMPLE_STATEMENT, "sample.csv");
    startChoosing(result.counts, "statement");
    toast("Sample statement read in your browser. Nothing was uploaded.");
  });
  $("pick-by-hand").addEventListener("click", () => startChoosing({}, "manual"));

  for (const button of document.querySelectorAll("[data-back]")) {
    button.addEventListener("click", () => showView(button.dataset.back));
  }
  $("brand-home").addEventListener("click", (event) => {
    event.preventDefault();
    showView(state.profile ? "app" : "start");
  });

  for (const id of ["nickname", "city", "region"]) {
    $(id).addEventListener("input", renderPreview);
    $(id).addEventListener("change", renderPreview);
  }
  $("language-options").addEventListener("change", renderPreview);

  $("profile-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const draft = draftFromForm();
    if (draft.interests.length < 3) {
      showError("choose-error", "Please pick at least 3 interests.");
      return;
    }
    if (draft.nickname.length < 2) {
      showError("choose-error", "Please add a nickname (2 characters or more).");
      $("nickname").focus();
      return;
    }
    if (!draft.region) {
      showError("choose-error", "Please choose your region.");
      $("region").focus();
      return;
    }
    if (!draft.languages.length) {
      showError("choose-error", "Please choose at least one language.");
      return;
    }
    if (!draft.age_confirmed) {
      showError("choose-error", "Please confirm you are 18 or older.");
      $("age-confirmed").focus();
      return;
    }
    showError("choose-error", "");
    state.draft = draft;
    if (state.loggedIn) {
      try {
        const data = await api("/api/profile", { method: "PUT", body: { profile: draft } });
        state.profile = data.profile;
        toast("Profile saved.");
        await enterApp();
      } catch (error) { showError("choose-error", error.message); }
    } else {
      setAccountMode("signup");
      showView("account");
    }
  });

  $("tab-signup").addEventListener("click", () => setAccountMode("signup"));
  $("tab-login").addEventListener("click", () => setAccountMode("login"));
  $("header-login").addEventListener("click", () => {
    state.draft = null;
    setAccountMode("login");
    showView("account");
  });

  $("account-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = $("email").value.trim();
    const password = $("password").value;
    if (state.accountMode === "signup" && !state.draft) {
      showError("account-error", "First choose your interests and profile, then create your account.");
      showView("start");
      return;
    }
    if (state.accountMode === "signup" && password.length < 10) {
      showError("account-error", "Use a password of at least 10 characters.");
      return;
    }
    $("account-submit").disabled = true;
    try {
      const body = { email, password };
      if (state.draft) body.profile = state.draft;
      const data = await api(
        state.accountMode === "signup" ? "/api/signup" : "/api/login",
        { method: "POST", body });
      state.profile = data.profile;
      state.loggedIn = true;
      state.draft = null;
      $("password").value = "";
      if (!state.profile) {
        toast("Welcome back. Now choose what to share.");
        startChoosing({}, "manual");
        return;
      }
      await enterApp();
    } catch (error) {
      showError("account-error", error.message);
    } finally {
      $("account-submit").disabled = false;
    }
  });

  async function logout() {
    try { await api("/api/logout", { method: "POST", body: {} }); } catch (_) {}
    state.profile = null;
    state.loggedIn = false;
    state.openChatId = null;
    stopPolling();
    showView("start");
    toast("You are logged out.");
  }
  $("header-logout").addEventListener("click", logout);
  $("settings-logout").addEventListener("click", logout);

  $("edit-profile").addEventListener("click", () => {
    fillProfileForm(state.profile);
    startChoosing({}, "edit");
  });
  $("open-settings").addEventListener("click", () => setAppTab("settings"));
  $("tab-matches").addEventListener("click", () => setAppTab("matches"));
  $("tab-chats").addEventListener("click", () => setAppTab("chats"));

  for (const id of ["filter-region", "filter-language", "filter-interest"]) {
    $(id).addEventListener("change", () => loadMatches(true).catch((e) => toast(e.message)));
  }
  $("demo-toggle").addEventListener("change", () => {
    if (state.profile) loadMatches(true).catch((e) => toast(e.message));
  });

  $("chat-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("chat-input");
    const body = input.value.trim();
    if (!body || !state.openChatId) return;
    try {
      await api("/api/messages", {
        method: "POST", body: { user_id: state.openChatId, body },
      });
      input.value = "";
      await loadMessages(true);
    } catch (error) { toast(error.message); }
  });
  $("chat-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      $("chat-form").requestSubmit();
    }
  });
  $("chat-report").addEventListener("click", () => {
    if (state.openChatProfile) openReport(state.openChatProfile);
  });

  $("report-cancel").addEventListener("click", () => $("report-dialog").close());
  $("report-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.reportTarget) return;
    if (!$("report-reason").value) {
      showError("report-error", "Please choose a reason.");
      return;
    }
    try {
      await api("/api/report", {
        method: "POST",
        body: {
          user_id: state.reportTarget.id,
          reason: $("report-reason").value,
          details: $("report-details").value.trim(),
        },
      });
      $("report-dialog").close();
      toast(state.reportTarget.nickname + " has been reported and blocked.");
      if (state.openChatId === state.reportTarget.id) {
        state.openChatId = null;
        state.openChatProfile = null;
        $("chat-box").hidden = true;
      }
      state.reportTarget = null;
      await refreshAll(true);
    } catch (error) { showError("report-error", error.message); }
  });

  $("delete-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!window.confirm("Permanently delete your account? This cannot be undone.")) return;
    try {
      await api("/api/delete-account", {
        method: "POST", body: { password: $("delete-password").value },
      });
      state.profile = null;
      state.loggedIn = false;
      stopPolling();
      showView("start");
      toast("Your account has been permanently deleted.");
    } catch (error) { showError("delete-error", error.message); }
  });
}

async function init() {
  wireEvents();
  try {
    state.meta = await api("/api/interests");
  } catch (_) { /* fall back to defaults; server errors will surface later */ }
  buildStaticOptions();
  try {
    const me = await api("/api/me");
    state.meta.demo_mode = me.demo_mode;
    $("demo-toggle-wrap").hidden = !state.meta.demo_mode;
    state.loggedIn = Boolean(me.authenticated);
    if (me.profile) {
      state.profile = me.profile;
      await enterApp();
      return;
    }
  } catch (_) {}
  showView("start", false);
}

document.addEventListener("DOMContentLoaded", init);
