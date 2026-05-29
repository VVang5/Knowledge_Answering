const statusText = document.querySelector("#statusText");
const askForm = document.querySelector("#askForm");
const uploadForm = document.querySelector("#uploadForm");
const questionInput = document.querySelector("#questionInput");
const strictToggle = document.querySelector("#strictToggle");
const answerBox = document.querySelector("#answerBox");
const sourcesBox = document.querySelector("#sourcesBox");
const askBtn = document.querySelector("#askBtn");
const uploadBtn = document.querySelector("#uploadBtn");
const reindexBtn = document.querySelector("#reindexBtn");
const refreshDocsBtn = document.querySelector("#refreshDocsBtn");
const kylinScopeBtn = document.querySelector("#kylinScopeBtn");
const fileInput = document.querySelector("#fileInput");
const uploadDestinationInputs = document.querySelectorAll('input[name="uploadDestination"]');
const API_BASE = window.location.protocol === "file:" ? "http://127.0.0.1:8765" : "";
let currentScope = "all";

function setBusy(button, busy, label) {
  button.disabled = busy;
  if (label) button.textContent = label;
}

function apiUrl(path) {
  return `${API_BASE}${path}`;
}

function selectedUploadDestination() {
  for (const input of uploadDestinationInputs) {
    if (input.checked) return input.value;
  }
  return "other";
}

function renderSources(sources = []) {
  if (!sources.length) {
    sourcesBox.className = "sources empty";
    sourcesBox.textContent = "还没有来源。";
    return;
  }

  sourcesBox.className = "sources";
  sourcesBox.innerHTML = sources.map((source) => `
    <article class="source-item">
      <strong>${escapeHtml(source.title || source.relative_path || source.path || "未知来源")}</strong>
      <p>${escapeHtml(source.snippet || "")}</p>
    </article>
  `).join("");
}

function renderAnswer(data) {
  answerBox.className = data.found ? "answer" : "answer missing";
  if (data.found) {
    answerBox.innerHTML = markdownToHtml(formatAnswerMarkdown(data));
  } else {
    answerBox.textContent = data.answer || "文档中不存在相关回答。是否允许联网或者调用模型通用知识继续查找？";
  }
  renderSources(data.sources || []);
}

function formatAnswerMarkdown(data) {
  const sources = data.sources || [];
  if (!sources.length) return data.answer || "";

  return sources.slice(0, 3).map((source) => {
    const snippet = source.snippet || "";
    const page = extractPage(snippet);
    const pageText = page ? ` --- page ${page} ---` : "";
    const path = source.relative_path || source.path || source.title || "未知来源";
    const answer = cleanAnswerText(snippet);
    return `**来源：** \`${path}\`${pageText}\n\n${answer}`;
  }).join("\n\n---\n\n");
}

function extractPage(value) {
  const match = String(value).match(/---\s*page\s+(\d+)\s*---/i);
  return match ? match[1] : "";
}

function cleanAnswerText(value) {
  return String(value)
    .replace(/---\s*page\s+\d+\s*---/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function markdownToHtml(markdown) {
  const escaped = escapeHtml(markdown || "");
  return escaped
    .split(/\n{2,}---\n{2,}/)
    .map((section) => `<section class="markdown-section">${renderMarkdownSection(section)}</section>`)
    .join('<hr class="markdown-divider">');
}

function renderMarkdownSection(section) {
  return section
    .split(/\n{2,}/)
    .map((block) => `<p>${renderInlineMarkdown(block).replace(/\n/g, "<br>")}</p>`)
    .join("");
}

function renderInlineMarkdown(value) {
  return value
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function refreshStatus() {
  try {
    const response = await fetch(apiUrl(`/api/status?scope=${encodeURIComponent(currentScope)}`));
    const data = await response.json();
    const scopeText = currentScope === "kylin" ? "Document_official" : "全部文档";
    statusText.textContent = `当前范围：${scopeText}。已索引 ${data.documents || 0} 个文档，${data.chunks || 0} 个片段。`;
  } catch (error) {
    statusText.textContent = "本地服务未就绪。";
  }
}

async function handleAsk(event) {
  event.preventDefault();
  const question = questionInput.value.trim();
  if (!question) return;

  setBusy(askBtn, true, "检索中...");
  answerBox.className = "answer";
  answerBox.textContent = "正在根据本地文档检索答案...";
  renderSources([]);

  try {
    const response = await fetch(apiUrl("/api/ask"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, strict: strictToggle.checked, scope: currentScope }),
    });
    renderAnswer(await response.json());
  } catch (error) {
    answerBox.className = "answer missing";
    answerBox.textContent = `请求失败：${error.message}`;
  } finally {
    setBusy(askBtn, false, "提问");
  }
}

askForm.addEventListener("submit", handleAsk);
askBtn.addEventListener("click", handleAsk);

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!fileInput.files.length) return;

  const formData = new FormData();
  formData.append("destination", selectedUploadDestination());
  for (const file of fileInput.files) {
    formData.append("files", file);
  }

  setBusy(uploadBtn, true, "索引中...");
  try {
    const response = await fetch(apiUrl("/api/upload"), {
      method: "POST",
      body: formData,
    });
    const data = await response.json();
    answerBox.className = "answer";
    answerBox.innerHTML = `<div class="toast">${escapeHtml(data.message || "文档已加入知识库。")}</div>`;
    fileInput.value = "";
    await refreshStatus();
  } catch (error) {
    answerBox.className = "answer missing";
    answerBox.textContent = `上传失败：${error.message}`;
  } finally {
    setBusy(uploadBtn, false, "上传并索引");
  }
});

async function updateDocuments(button) {
  button.disabled = true;
  try {
    const response = await fetch(apiUrl("/api/reindex"), { method: "POST" });
    const data = await response.json();
    answerBox.className = "answer";
    answerBox.innerHTML = `<div class="toast">${escapeHtml(data.message || "文档已更新。")}</div>`;
    await refreshStatus();
  } catch (error) {
    answerBox.className = "answer missing";
    answerBox.textContent = `更新失败：${error.message}`;
  } finally {
    button.disabled = false;
  }
}

reindexBtn.addEventListener("click", async () => {
  await updateDocuments(reindexBtn);
});

refreshDocsBtn.addEventListener("click", async () => {
  await updateDocuments(refreshDocsBtn);
});

kylinScopeBtn.addEventListener("click", async () => {
  currentScope = currentScope === "kylin" ? "all" : "kylin";
  const active = currentScope === "kylin";
  kylinScopeBtn.classList.toggle("active", active);
  kylinScopeBtn.setAttribute("aria-pressed", String(active));
  kylinScopeBtn.textContent = active ? "官方文档 开启" : "官方文档";
  renderSources([]);
  await refreshStatus();
});

refreshStatus();
