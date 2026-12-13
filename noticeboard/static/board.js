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
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const typeNames = { announcement: "Announcement", lab: "Lab reminder", deadline: "Deadline" };
let password = "";
let studentPassword = "";
let editing = "";
let loadVersion = 0;
let searchTimer;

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
  setStudentPanel(false);
  instructor.hidden = false;
  instructorToggle.setAttribute("aria-expanded", "true");
}

function setStudentPanel(open) {
  student.hidden = !open;
  studentToggle.setAttribute("aria-expanded", String(open));
  if (open) {
    instructor.hidden = true;
    instructorToggle.setAttribute("aria-expanded", "false");
    studentForm.elements.password.focus();
  }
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

function dateElement(value, prefix = "") {
  const dateValue = value.length === 10 ? value + "T12:00:00" : value;
  const time = element("time", prefix + dateFormat.format(new Date(dateValue)));
  time.dateTime = value;
  return time;
}

function noticeCard(notice) {
  const article = element("article", "", notice.pinned ? "notice pinned" : "notice");
  const metadata = element("div", "", "notice-meta");
  metadata.append(element("span", notice.course, "course"), element("span", typeNames[notice.type], "type"));
  if (notice.pinned) metadata.append(element("span", "Pinned", "pin"));
  article.append(metadata, element("h3", notice.title), element("p", notice.body, "notice-body"));

  const details = element("div", "", "notice-details");
  details.append(dateElement(notice.created_at, "Posted "));
  if (notice.due_date) details.append(dateElement(notice.due_date, "Due "));
  article.append(details);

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
  const version = ++loadVersion;
  const params = new URLSearchParams({ course: course.value, type: type.value, q: search.value, state: view.value });
  retry.hidden = true;
  try {
    const result = await api("/api/notices?" + params);
    if (version !== loadVersion) return;
    const selected = course.value;
    const options = result.courses.map((code) => new Option(code, code));
    if (selected && !result.courses.includes(selected)) options.push(new Option(selected, selected));
    course.replaceChildren(new Option("All courses", ""), ...options);
    course.value = selected;
    list.replaceChildren(...result.notices.map(noticeCard));
    byId("notice-count").textContent = result.notices.length === 100 ? "Showing 100" : String(result.notices.length);
    setStatus(boardStatus, message || (result.notices.length ? "" : "No notices match these filters."), message ? "success" : "");
    byId("deployment").textContent = result.deployment + " · Instance " + result.instance;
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
  if (instructor.hidden) {
    openInstructor();
    (password ? form.elements.title : loginForm.elements.password).focus();
  } else {
    instructor.hidden = true;
    instructorToggle.setAttribute("aria-expanded", "false");
  }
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
    password = secret;
    loginForm.reset();
    loginForm.hidden = true;
    form.hidden = false;
    byId("sign-out").hidden = false;
    byId("view-label").hidden = false;
    studentToggle.hidden = true;
    instructorToggle.textContent = "Notice editor";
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

studentToggle.addEventListener("click", () => setStudentPanel(student.hidden));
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
    studentPassword = secret;
    studentForm.reset();
    setStudentPanel(false);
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
  instructorToggle.textContent = "Instructor sign-in";
  setStatus(instructorStatus);
  resetEditor();
  loginForm.elements.password.focus();
  loadNotices();
});
byId("cancel-edit").addEventListener("click", () => {
  resetEditor();
  setStatus(instructorStatus);
  form.elements.title.focus();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const fields = new FormData(form);
  const data = {
    course: fields.get("course"), title: fields.get("title"), body: fields.get("body"),
    type: fields.get("type"), due_date: fields.get("due_date"), pinned: form.elements.pinned.checked,
  };
  publish.disabled = true;
  setStatus(instructorStatus, "Saving…");
  try {
    await api(editing ? "/api/notices/" + editing : "/api/notices", { method: editing ? "PUT" : "POST", data });
    setStatus(instructorStatus, editing ? "Changes saved." : "Notice published.", "success");
    if (!editing) view.value = "published";
    course.value = "";
    type.value = "";
    search.value = "";
    resetEditor();
    await loadNotices();
  } catch (error) {
    setStatus(instructorStatus, error.message, "error");
  } finally {
    publish.disabled = false;
  }
});

for (const filter of [view, course, type]) filter.addEventListener("change", () => loadNotices());
search.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadNotices(), 180);
});
retry.addEventListener("click", () => loadNotices());
loadNotices();
