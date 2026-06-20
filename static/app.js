function slugify(text) {
  return (text || "")
    .toString()
    .trim()
    .toLowerCase()
    .replace(/[^\w\u4e00-\u9fa5\s-]/g, "")
    .replace(/\s+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "");
}

function initUserMenu() {
  const trigger = document.querySelector("[data-user-trigger]");
  const menu = document.querySelector("[data-user-menu]");
  if (!trigger || !menu) return;

  function close() {
    menu.classList.remove("open");
  }
  function toggle() {
    menu.classList.toggle("open");
  }

  trigger.addEventListener("click", (e) => {
    e.stopPropagation();
    toggle();
  });
  document.addEventListener("click", (e) => {
    if (!menu.contains(e.target) && !trigger.contains(e.target)) close();
  });
}

function initTOC() {
  const tocRoot = document.getElementById("toc");
  const content = document.querySelector(".post-content");
  if (!tocRoot || !content) return;

  const headings = Array.from(content.querySelectorAll("h2, h3"));
  if (headings.length === 0) {
    tocRoot.innerHTML = '<div class="toc-title">目录</div><div class="meta">暂无目录</div>';
    return;
  }

  const used = new Set();
  const items = [];

  headings.forEach((h) => {
    const level = h.tagName.toLowerCase() === "h3" ? 3 : 2;
    const raw = h.textContent || "";
    let id = h.id || slugify(raw) || `sec-${items.length + 1}`;
    while (used.has(id)) id = `${id}-${Math.floor(Math.random() * 1000)}`;
    used.add(id);
    h.id = id;
    items.push({ id, text: raw, level });
  });

  const html = [
    '<div class="toc-title">目录</div>',
    ...items.map((it) => {
      const cls = it.level === 3 ? "toc-level-3" : "";
      return `<a class="${cls}" href="#${it.id}">${it.text}</a>`;
    }),
  ].join("");
  tocRoot.innerHTML = html;
}

function initCodeHighlight() {
  if (window.hljs && typeof window.hljs.highlightAll === "function") {
    window.hljs.highlightAll();
  }
}

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

function updateActionButton(kind, button, data) {
  if (!button) return;

  if (kind === "like") {
    const active = !!data.is_liked;
    button.classList.toggle("btn-danger", active);
    button.classList.toggle("btn-muted", !active);
    if (typeof data.like_count === "number") button.textContent = `👍 ${data.like_count}`;
    return;
  }

  if (kind === "favorite") {
    const active = !!data.is_favorited;
    button.classList.toggle("btn-warning", active);
    button.classList.toggle("btn-muted", !active);
    if (typeof data.favorite_count === "number") button.textContent = `⭐ ${data.favorite_count}`;
    return;
  }

  if (kind === "follow") {
    const active = !!data.is_following;
    button.classList.toggle("btn-muted", active);
    button.classList.toggle("btn-success", !active);
    const cnt = typeof data.followers_count === "number" ? data.followers_count : null;
    const label = active ? "已关注" : "+ 关注";
    button.textContent = cnt === null ? label : `${label} (${cnt})`;
  }
}

function initAjaxPostActions() {
  const csrfToken = getCsrfToken();
  if (!csrfToken) return;

  document.addEventListener(
    "submit",
    async (e) => {
      const form = e.target;
      if (!form || form.tagName !== "FORM") return;
      const kind = form.getAttribute("data-ajax");
      if (!kind) return;

      e.preventDefault();

      const button = form.querySelector('button[type="submit"], input[type="submit"]');
      if (button) button.disabled = true;

      try {
        const res = await fetch(form.action, {
          method: "POST",
          headers: {
            "X-Requested-With": "fetch",
            "X-CSRFToken": csrfToken,
          },
          body: new FormData(form),
          credentials: "same-origin",
        });

        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        if (!data || data.ok !== true) throw new Error("Bad response");

        updateActionButton(kind, button, data);
      } catch (_err) {
        // 请求失败就回退为正常刷新（最稳）
        try {
          form.removeAttribute("data-ajax");
          form.submit();
        } catch (_err2) {
          // ignore
        }
      } finally {
        if (button) button.disabled = false;
      }
    },
    true
  );
}

document.addEventListener("DOMContentLoaded", () => {
  initUserMenu();
  initTOC();
  initCodeHighlight();
  initAjaxPostActions();
});

