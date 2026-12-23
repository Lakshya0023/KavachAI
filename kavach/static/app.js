/* Kavach AI web chat: plain JavaScript, no framework, no build step.
 *
 * Safety rule: text from the user or the LLM only ever reaches the page
 * through textContent or text nodes, never innerHTML. So a reply that
 * contains "<script>" is shown as those characters instead of running.
 * This is what stops cross-site scripting (XSS).
 */
"use strict";

const form = document.getElementById("chat-form");
const input = document.getElementById("prompt");
const sendButton = document.getElementById("send");
const transcript = document.getElementById("transcript");
const empty = document.getElementById("empty");
const preview = document.getElementById("preview");
const previewText = document.getElementById("preview-text");

const TOKEN_PATTERN = /\[[A-Z_]+_\d+\]/g; // [EMAIL_1], [IP_ADDRESS_2], ...

// ------------------------------------------------------------ talking to Kavach

async function postJson(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Could not reach Kavach. Is the server still running?");
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    // not JSON: fall through to the generic message below
  }
  if (!response.ok) throw new Error(errorMessage(response.status, data));
  return data;
}

function errorMessage(status, data) {
  const detail = data && data.detail;
  if (typeof detail === "string") return detail; // e.g. the rate-limit message
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; "); // e.g. message too long
  return `Kavach returned an error (HTTP ${status}).`;
}

// ------------------------------------------------------------ building the page safely

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// Text with some parts wrapped in <mark>. `spans` must be sorted and must not overlap:
// [{ start, end, className, title }]
function highlighted(text, spans) {
  const fragment = document.createDocumentFragment();
  let position = 0;
  for (const span of spans) {
    fragment.append(text.slice(position, span.start)); // a plain string becomes a text node
    const mark = el("mark", span.className, text.slice(span.start, span.end));
    if (span.title) mark.title = span.title;
    fragment.append(mark);
    position = span.end;
  }
  fragment.append(text.slice(position));
  return fragment;
}

// Python counts positions in characters, but JavaScript strings count UTF-16 units,
// and an emoji is two of those. This table converts one into the other.
function pythonToJsPositions(text) {
  const table = [];
  let unit = 0;
  for (const char of text) { // for...of walks whole characters
    table.push(unit);
    unit += char.length;
  }
  table.push(unit);
  return table;
}

function findingSpans(text, findings) {
  const js = pythonToJsPositions(text);
  return findings.map((f) => ({
    start: js[f.start], end: js[f.end], className: "found", title: f.type,
  }));
}

function tokenSpans(text) {
  return [...text.matchAll(TOKEN_PATTERN)].map((m) => ({
    start: m.index, end: m.index + m[0].length, className: "token", title: "token",
  }));
}

// Where the real values were put back in the reply. Longest first, so that
// "Rahul Verma" is marked as a whole rather than just "Rahul".
function restoredSpans(text, findings) {
  const typeOf = new Map(findings.map((f) => [f.value, f.type]));
  const values = [...typeOf.keys()].sort((a, b) => b.length - a.length);
  const spans = tokenSpans(text); // tokens the LLM changed so they could not be put back
  for (const value of values) {
    let from = 0;
    let at;
    while ((at = text.indexOf(value, from)) !== -1) {
      const end = at + value.length;
      if (!spans.some((s) => at < s.end && end > s.start)) {
        spans.push({ start: at, end, className: "restored", title: `${typeOf.get(value)} (put back)` });
      }
      from = end;
    }
  }
  return spans.sort((a, b) => a.start - b.start);
}

// ------------------------------------------------------------ one exchange (a card)

function panel(label, className) {
  const root = el("div", `panel ${className}`);
  const text = el("div", "panel-text");
  root.append(el("span", "panel-label", label), text);
  return { root, text };
}

function addExchange(prompt) {
  empty.hidden = true;
  const card = el("article", "exchange");
  const you = panel("You wrote", "you");
  const saw = panel("The LLM saw", "saw");
  const reply = panel("Reply, with your values put back", "reply");
  const meta = el("div", "meta");

  you.text.textContent = prompt;
  saw.root.hidden = true;
  meta.hidden = true;
  reply.text.textContent = "Waiting for the LLM…";
  reply.text.classList.add("pending");

  card.append(you.root, saw.root, reply.root, meta);
  transcript.append(card);
  card.scrollIntoView({ behavior: "smooth", block: "end" });

  return {
    showFound(findings) {
      you.text.replaceChildren(highlighted(prompt, findingSpans(prompt, findings)));
    },
    showReply(chat, findings) {
      saw.text.replaceChildren(highlighted(chat.masked_prompt, tokenSpans(chat.masked_prompt)));
      saw.root.hidden = false;
      reply.text.classList.remove("pending");
      reply.text.replaceChildren(highlighted(chat.reply, restoredSpans(chat.reply, findings)));

      const counts = Object.entries(chat.detected);
      meta.replaceChildren(
        ...(counts.length
          ? counts.map(([type, n]) => el("span", "badge", `${type} × ${n}`))
          : [el("span", "", "Nothing private found")]),
        el("span", "", `Model: ${chat.model}`),
      );
      meta.hidden = false;
      card.scrollIntoView({ behavior: "smooth", block: "end" });
    },
    showError(error) {
      reply.text.classList.remove("pending");
      reply.text.classList.add("error");
      reply.text.textContent = error.message;
    },
  };
}

// ------------------------------------------------------------ sending

function setBusy(busy) {
  sendButton.disabled = busy;
  sendButton.textContent = busy ? "Sending…" : "Send";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault(); // handle it here instead of reloading the page
  const prompt = input.value;
  if (!prompt.trim() || sendButton.disabled) return;

  setBusy(true);
  const card = addExchange(prompt);
  input.value = "";
  hidePreview();

  // /detect says *where* the private values are (for the colours);
  // /chat does the real work. Both run at the same time.
  const [detected, chat] = await Promise.allSettled([
    postJson("/detect", { text: prompt }),
    postJson("/chat", { prompt }),
  ]);

  const findings = detected.status === "fulfilled" ? detected.value.findings : [];
  card.showFound(findings);
  if (chat.status === "fulfilled") {
    card.showReply(chat.value, findings);
  } else {
    card.showError(chat.reason);
    if (!input.value) input.value = prompt; // give the text back so it can be resent
  }
  setBusy(false);
  input.focus();
});

// Enter sends; Shift+Enter starts a new line. (isComposing: don't send while
// an input method, e.g. for Hindi, is still building a character.)
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

// ------------------------------------------------------------ live preview

let previewTimer = null;
let latestPreview = 0; // numbers each preview request, so a slow old answer is ignored

function hidePreview() {
  clearTimeout(previewTimer);
  latestPreview += 1;
  preview.hidden = true;
}

async function updatePreview() {
  const text = input.value;
  const ticket = ++latestPreview;
  if (!text.trim()) {
    preview.hidden = true;
    return;
  }
  try {
    const data = await postJson("/detect", { text });
    if (ticket !== latestPreview) return; // the user kept typing; a newer preview is coming
    preview.classList.remove("error");
    previewText.replaceChildren(highlighted(data.masked_text, tokenSpans(data.masked_text)));
  } catch (error) {
    if (ticket !== latestPreview) return;
    preview.classList.add("error");
    previewText.textContent = error.message;
  }
  preview.hidden = false;
}

input.addEventListener("input", () => {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(updatePreview, 300); // wait until typing pauses
});

for (const button of document.querySelectorAll(".example")) {
  button.addEventListener("click", () => {
    input.value = button.textContent.trim();
    input.focus();
    updatePreview();
  });
}
