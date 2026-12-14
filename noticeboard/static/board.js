const byId = (id) => document.getElementById(id);
const list = byId("notice-list");
const boardStatus = byId("board-status");
const retry = byId("retry");
const instructor = byId("instructor");
const instructorToggle = byId("instructor-toggle");
const loginForm = byId("login-form");
const form = byId("notice-form");
const instructorStatus = byId("instructor-status");
const publish = byId("publish");
const student = byId("student");
const studentToggle = byId("student-toggle");
const studentForm = byId("student-login");
const studentStatus = byId("student-status");
const studentProfile = byId("student-profile");
const studentSignOut = byId("student-sign-out");
const view = byId("view-filter");
const course = byId("course-filter");
const type = byId("type-filter");
const search = byId("search");
const reader = byId("reader");
const clearFilters = byId("clear-filters");
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const shortDate = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" });
const todayFormat = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric" });
const clockFormat = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" });
const typeNames = { announcement: "Announcement", lab: "Lab reminder", deadline: "Deadline" };
let password = "";
let studentPassword = "";
let editing = "";
let loadVersion = 0;
let searchTimer;
let currentNotices = [];
let readerIndex = 0;

function updateClock() {
  const now = new Date();
  byId("today").textContent = todayFormat.format(now);
  byId("local-time").textContent = clockFormat.format(now);
  setTimeout(updateClock, 60000 - (now.getTime() % 60000));
}

function icon(name, className = "") {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "icon " + className);
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "/static/icons.svg#" + name);
  svg.append(use);
  return svg;
}

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function setStatus(node, text = "", tone = "") {
  node.textContent = text;
  if (tone) node.dataset.tone = tone;
  else delete node.dataset.tone;
}

async function api(path, { method = "GET", data, instructorSecret = password, studentSecret = studentPassword } = {}) {
  const headers = {};
  if (instructorSecret) headers["X-Instructor-Password"] = instructorSecret;
  if (studentSecret) headers["X-Student-Password"] = studentSecret;
  if (data) headers["Content-Type"] = "application/json";
  let response;
  let result;
  try {
    response = await fetch(path, { method, headers, body: data ? JSON.stringify(data) : undefined });
    result = await response.json();
  } catch {
    throw new Error("The request failed. Try again shortly.");
  }
  if (!response.ok) throw new Error(result.error || "The request failed.");
  return result;
}

function openInstructor() {
  instructor.showModal();
  instructorToggle.setAttribute("aria-expanded", "true");
}

for (const dialog of document.querySelectorAll("dialog")) {
  dialog.querySelector(".close").addEventListener("click", () => dialog.close());
}
reader.addEventListener("click", (event) => {
  if (event.target !== reader) return;
  const rect = reader.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right ||
      event.clientY < rect.top || event.clientY > rect.bottom) reader.close();
});
for (const [dialog, toggle, login, status] of [
  [student, studentToggle, studentForm, studentStatus],
  [instructor, instructorToggle, loginForm, instructorStatus],
]) {
  dialog.addEventListener("close", () => {
    toggle.setAttribute("aria-expanded", "false");
    login.elements.password.value = "";
    setStatus(status);
    if (dialog === instructor && editing) resetEditor();
  });
}

function resetEditor() {
  editing = "";
  form.reset();
  publish.textContent = "Publish notice";
  byId("cancel-edit").hidden = true;
  byId("instructor-title").textContent = password ? "New notice" : "Instructor sign-in";
}

function editNotice(notice) {
  editing = notice.id;
  for (const field of ["course", "title", "body", "type", "due_date"]) {
    form.elements[field].value = notice[field] || "";
  }
  form.elements.pinned.checked = notice.pinned;
  publish.textContent = "Save changes";
  byId("cancel-edit").hidden = false;
  byId("instructor-title").textContent = "Edit notice";
  setStatus(instructorStatus);
  openInstructor();
  form.elements.title.focus();
}

function cardButton(label, action) {
  const button = element("button", label, "secondary");
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

async function changeState(notice, button, status) {
  const state = notice.state === "archived" ? "published" : "archived";
  const buttonHadFocus = document.activeElement === button;
  button.disabled = true;
  setStatus(status);
  try {
    await api("/api/notices/" + notice.id, { method: "PATCH", data: { state } });
    if (editing === notice.id) resetEditor();
    await loadNotices(state === "archived" ? "Notice archived." : "Notice restored.");
  } catch (error) {
    setStatus(status, error.message, "error");
  } finally {
    button.disabled = false;
    if (buttonHadFocus && document.activeElement === document.body) {
      (button.isConnected ? button : view).focus();
    }
  }
}

function dateElement(value, prefix = "", short = false) {
  const dateValue = value.length === 10 ? value + "T12:00:00" : value;
  const date = new Date(dateValue);
  const time = element("time", prefix + (short ? shortDate : dateFormat).format(date));
  time.dateTime = value;
  time.title = prefix + dateFormat.format(date);
  return time;
}

function noticeMeta(notice) {
  const metadata = element("div", "", "notice-meta");
  metadata.append(icon(notice.type, "art"), element("span", typeNames[notice.type], "type"));
  if (notice.pinned) {
    const pin = element("span", "", "pin");
    pin.title = "Pinned";
    pin.append(icon("pin"), element("span", "Pinned", "sr-only"));
    metadata.append(pin);
  }
  return metadata;
}

function noticeDetails(notice, full = false) {
  const details = element("div", "", "notice-details");
  details.append(element("span", notice.course, "course"));
  if (!notice.due_date || full) details.append(dateElement(notice.created_at, "Posted ", !full));
  if (notice.due_date) {
    const due = dateElement(notice.due_date, "Due ", !full);
    due.className = "due";
    details.append(due);
  }
  if (!full) details.append(icon("arrow"));
  return details;
}

function showNotice(index) {
  const notice = currentNotices[index];
  if (!notice) return;
  readerIndex = index;
  reader.dataset.type = notice.type;
  byId("reader-meta").replaceChildren(noticeMeta(notice));
  const title = element("h2", notice.title);
  title.id = "reader-title";
  byId("reader-content").replaceChildren(title, element("p", notice.body, "notice-body"), noticeDetails(notice, true));
  byId("position").textContent = (index + 1) + " of " + currentNotices.length;
  byId("previous").disabled = index === 0;
  byId("next").disabled = index === currentNotices.length - 1;
  if (!reader.open) reader.showModal();
  reader.scrollTop = 0;
}

byId("previous").addEventListener("click", () => showNotice(readerIndex - 1));
byId("next").addEventListener("click", () => showNotice(readerIndex + 1));
reader.addEventListener("keydown", (event) => {
  if (event.key === "ArrowLeft") showNotice(readerIndex - 1);
  if (event.key === "ArrowRight") showNotice(readerIndex + 1);
});

function noticeCard(notice, index) {
  const article = element("article", "", notice.pinned ? "notice pinned" : "notice");
  article.dataset.type = notice.type;
  const heading = element("h3");
  const open = element("button", notice.title, "notice-open");
  open.type = "button";
  open.setAttribute("aria-haspopup", "dialog");
  open.addEventListener("click", () => showNotice(index));
  heading.append(open);
  article.append(noticeMeta(notice), heading, element("p", notice.body, "notice-body"), noticeDetails(notice));

  if (password) {
    const actions = element("div", "", "notice-actions");
    const status = element("p", "", "status");
    status.setAttribute("role", "status");
    const archive = cardButton(notice.state === "archived" ? "Restore" : "Archive", () => changeState(notice, archive, status));
    actions.append(cardButton("Edit", () => editNotice(notice)), archive);
    article.append(actions, status);
  }
  return article;
}

async function loadNotices(message = "") {
  clearTimeout(searchTimer);
  const version = ++loadVersion;
  const params = new URLSearchParams({ course: course.value, type: type.value, q: search.value, state: view.value });
  retry.hidden = true;
  clearFilters.hidden = true;
  try {
    const result = await api("/api/notices?" + params);
    if (version !== loadVersion) return;
    const selected = course.value;
    const options = result.courses.map((code) => new Option(code, code));
    if (selected && !result.courses.includes(selected)) options.push(new Option(selected, selected));
    course.replaceChildren(new Option("All courses", ""), ...options);
    course.value = selected;
    if (reader.open) reader.close();
    currentNotices = result.notices;
    list.replaceChildren(...currentNotices.map(noticeCard));
    byId("notice-count").textContent = currentNotices.length === 100 ? "100+" : String(currentNotices.length);
    const filtered = Boolean(search.value || course.value || type.value);
    const empty = filtered ? "No notices match these filters." : "There are no notices in this view.";
    clearFilters.hidden = !filtered || currentNotices.length > 0;
    setStatus(boardStatus, message || (currentNotices.length ? "" : empty), message ? "success" : "");
    byId("deployment").replaceChildren(element("span", result.deployment + " · Instance " + result.instance));
    byId("deployment").hidden = false;
  } catch (error) {
    if (version !== loadVersion) return;
    list.replaceChildren();
    byId("notice-count").textContent = "";
    setStatus(boardStatus, error.message, "error");
    retry.hidden = false;
  }
}

instructorToggle.addEventListener("click", () => {
  openInstructor();
  (password ? form.elements.title : loginForm.elements.password).focus();
});

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const secret = loginForm.elements.password.value;
  const submit = loginForm.querySelector("button");
  submit.disabled = true;
  studentToggle.disabled = true;
  instructorToggle.disabled = true;
  setStatus(instructorStatus);
  try {
    await api("/api/instructor", { method: "POST", instructorSecret: secret });
    if (!instructor.open) return;
    password = secret;
    loginForm.reset();
    loginForm.hidden = true;
    form.hidden = false;
    byId("sign-out").hidden = false;
    byId("view-label").hidden = false;
    studentToggle.hidden = true;
    byId("instructor-action").textContent = "New notice";
    resetEditor();
    form.elements.title.focus();
    await loadNotices();
  } catch (error) {
    setStatus(instructorStatus, error.message, "error");
    loginForm.elements.password.focus();
  } finally {
    submit.disabled = false;
    studentToggle.disabled = false;
    instructorToggle.disabled = false;
  }
});

studentToggle.addEventListener("click", () => {
  student.showModal();
  studentToggle.setAttribute("aria-expanded", "true");
  studentForm.elements.password.focus();
});
studentForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const secret = studentForm.elements.password.value;
  const submit = studentForm.querySelector("button");
  submit.disabled = true;
  instructorToggle.disabled = true;
  studentToggle.disabled = true;
  setStatus(studentStatus);
  try {
    const profile = await api("/api/student", {
      method: "POST", data: { username: studentForm.elements.username.value }, studentSecret: secret,
    });
    if (!student.open) return;
    studentPassword = secret;
    studentForm.reset();
    student.close();
    studentProfile.textContent = profile.name + " · Read-only";
    studentProfile.hidden = false;
    studentSignOut.hidden = false;
    studentToggle.hidden = true;
    instructorToggle.hidden = true;
    studentSignOut.focus();
    await loadNotices();
  } catch (error) {
    setStatus(studentStatus, error.message, "error");
    studentForm.elements.password.focus();
  } finally {
    submit.disabled = false;
    instructorToggle.disabled = false;
    studentToggle.disabled = false;
  }
});

studentSignOut.addEventListener("click", () => {
  studentPassword = "";
  studentProfile.hidden = true;
  studentSignOut.hidden = true;
  studentToggle.hidden = false;
  instructorToggle.hidden = false;
  studentToggle.focus();
  loadNotices();
});

byId("sign-out").addEventListener("click", () => {
  password = "";
  view.value = "published";
  course.value = "";
  byId("view-label").hidden = true;
  byId("sign-out").hidden = true;
  form.hidden = true;
  loginForm.hidden = false;
  studentToggle.hidden = false;
  byId("instructor-action").textContent = "Instructor sign-in";
  setStatus(instructorStatus);
  resetEditor();
  instructorToggle.focus();
  loadNotices();
});
byId("cancel-edit").addEventListener("click", () => {
  resetEditor();
  instructor.close();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const fields = new FormData(form);
  const data = {
    course: fields.get("course"), title: fields.get("title"), body: fields.get("body"),
    type: fields.get("type"), due_date: fields.get("due_date"), pinned: form.elements.pinned.checked,
  };
  publish.disabled = true;
  instructor.querySelector(".close").disabled = true;
  setStatus(instructorStatus, "Saving…");
  try {
    await api(editing ? "/api/notices/" + editing : "/api/notices", { method: editing ? "PUT" : "POST", data });
    const message = editing ? "Changes saved." : "Notice published.";
    if (!editing) view.value = "published";
    course.value = "";
    type.value = "";
    search.value = "";
    resetEditor();
    instructor.close();
    await loadNotices(message);
    boardStatus.scrollIntoView({ block: "nearest" });
  } catch (error) {
    setStatus(instructorStatus, error.message, "error");
  } finally {
    publish.disabled = false;
    instructor.querySelector(".close").disabled = false;
  }
});
instructor.addEventListener("cancel", (event) => {
  if (publish.disabled) event.preventDefault();
});

function filterNotices() {
  const board = document.querySelector(".board");
  if (board.getBoundingClientRect().top < 0) board.scrollIntoView();
  loadNotices();
}
for (const filter of [view, course, type]) filter.addEventListener("change", filterNotices);
search.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(filterNotices, 180);
});
retry.addEventListener("click", () => loadNotices());
clearFilters.addEventListener("click", () => {
  search.value = "";
  course.value = "";
  type.value = "";
  search.focus();
  filterNotices();
});
for (const mode of ["grid", "list"]) {
  byId(mode + "-layout").addEventListener("click", () => {
    list.classList.toggle("compact", mode === "list");
    byId("grid-layout").setAttribute("aria-pressed", String(mode === "grid"));
    byId("list-layout").setAttribute("aria-pressed", String(mode === "list"));
  });
}
updateClock();
loadNotices();
