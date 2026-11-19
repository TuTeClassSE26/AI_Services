"""Debug viewer for student-assessment AI insight calls (JSON on disk, no DB)."""

from __future__ import annotations

import json
from html import escape
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse

from app.core.config import Settings, get_settings
from app.services.student_insight_debug import (
    list_debug_logs,
    load_debug_log,
    resolve_debug_dir,
)

router = APIRouter()

_VIEWER_HTML = r"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Student Assessment AI Debug</title>
  <style>
    :root {
      --bg: #0f1419;
      --panel: #1a2332;
      --panel-2: #243044;
      --border: #2f3f56;
      --text: #e7eef8;
      --muted: #93a4bb;
      --accent: #3d8bfd;
      --ok: #3dd68c;
      --warn: #f5a524;
      --bad: #f31260;
      --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; font-family: "Segoe UI", system-ui, sans-serif;
      background: radial-gradient(1200px 600px at 10% -10%, #1b2a44, var(--bg));
      color: var(--text); min-height: 100vh;
    }
    header {
      padding: 1rem 1.25rem; border-bottom: 1px solid var(--border);
      display: flex; gap: 1rem; flex-wrap: wrap; align-items: baseline;
      background: rgba(15,20,25,.85); position: sticky; top: 0; z-index: 2;
    }
    h1 { margin: 0; font-size: 1.15rem; font-weight: 650; }
    .meta { color: var(--muted); font-size: .85rem; }
    .layout {
      display: grid; grid-template-columns: minmax(280px, 360px) 1fr;
      min-height: calc(100vh - 64px);
    }
    @media (max-width: 900px) {
      .layout { grid-template-columns: 1fr; }
    }
    aside {
      border-right: 1px solid var(--border); background: rgba(26,35,50,.7);
      overflow: auto; max-height: calc(100vh - 64px);
    }
    .toolbar {
      padding: .75rem; display: flex; gap: .5rem; border-bottom: 1px solid var(--border);
      position: sticky; top: 0; background: var(--panel);
    }
    input, select, button {
      background: var(--panel-2); color: var(--text); border: 1px solid var(--border);
      border-radius: 8px; padding: .45rem .6rem; font: inherit;
    }
    input { flex: 1; min-width: 0; }
    button { cursor: pointer; }
    button:hover { border-color: var(--accent); }
    .list { padding: .5rem; display: flex; flex-direction: column; gap: .4rem; }
    .item {
      text-align: left; width: 100%; padding: .7rem .75rem; border-radius: 10px;
      border: 1px solid var(--border); background: var(--panel);
      display: flex; flex-direction: column; gap: .25rem; cursor: pointer;
    }
    .item:hover, .item.active { border-color: var(--accent); background: #22324a; }
    .item .when { font-family: var(--mono); font-size: .78rem; color: var(--muted); }
    .item .purpose { font-weight: 600; font-size: .92rem; }
    .item .row { display: flex; gap: .5rem; flex-wrap: wrap; align-items: center; }
    .badge {
      font-size: .72rem; padding: .12rem .4rem; border-radius: 999px;
      border: 1px solid var(--border); color: var(--muted);
    }
    .badge.ok { color: var(--ok); border-color: #1f6b48; }
    .badge.warn { color: var(--warn); border-color: #7a5a16; }
    .badge.bad { color: var(--bad); border-color: #7a1838; }
    main { padding: 1rem 1.25rem 2rem; overflow: auto; max-height: calc(100vh - 64px); }
    .empty { color: var(--muted); padding: 2rem 0; }
    .tabs { display: flex; gap: .4rem; flex-wrap: wrap; margin: .75rem 0 1rem; }
    .tab {
      border: 1px solid var(--border); background: var(--panel); color: var(--muted);
      border-radius: 999px; padding: .35rem .75rem; cursor: pointer;
    }
    .tab.active { color: var(--text); border-color: var(--accent); background: #22324a; }
    .card {
      background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
      padding: 1rem; position: relative;
    }
    .summary-grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: .75rem; margin-bottom: 1rem;
    }
    .kv { background: var(--panel-2); border-radius: 10px; padding: .65rem .75rem; }
    .kv .k { color: var(--muted); font-size: .75rem; }
    .kv .v { margin-top: .2rem; word-break: break-word; }
    .block {
      position: relative;
      border: 1px solid var(--border);
      border-radius: 10px;
      background: #0b1017;
      margin-bottom: .75rem;
      overflow: hidden;
    }
    .block-head {
      display: flex; align-items: center; justify-content: space-between; gap: .5rem;
      padding: .4rem .65rem; background: var(--panel-2); border-bottom: 1px solid var(--border);
      min-height: 2.1rem;
    }
    .block-head .label {
      font-size: .72rem; color: var(--accent); text-transform: uppercase;
      letter-spacing: .04em; font-weight: 600;
    }
    .copy-btn {
      flex: 0 0 auto; padding: .2rem .55rem; font-size: .72rem; border-radius: 6px;
      background: #1a2740; color: var(--muted); border: 1px solid var(--border);
    }
    .copy-btn:hover { color: var(--text); border-color: var(--accent); }
    .copy-btn.copied { color: var(--ok); border-color: #1f6b48; }
    pre {
      margin: 0; color: #d7e3f4; padding: 1rem; overflow: auto; max-height: 70vh;
      font-family: var(--mono); font-size: .8rem; line-height: 1.45;
      white-space: pre-wrap; word-break: break-word;
    }
    .turn {
      border: 1px solid var(--border); border-radius: 10px; margin-bottom: .75rem;
      overflow: hidden;
    }
    .turn > h3 {
      margin: 0; padding: .55rem .75rem; background: var(--panel-2);
      font-size: .85rem; font-weight: 600;
    }
  </style>
</head>
<body>
  <header>
    <h1>Student Assessment AI Debug</h1>
    <div class="meta">JSON logs · <code>__DIR__</code> · không lưu DB</div>
  </header>
  <div class="layout">
    <aside>
      <div class="toolbar">
        <input id="q" placeholder="Lọc purpose / target / status…" />
        <select id="purpose">
          <option value="">Tất cả</option>
          <option value="OVERVIEW">OVERVIEW</option>
          <option value="KNOWLEDGE">KNOWLEDGE</option>
          <option value="HIGHLIGHTS">HIGHLIGHTS</option>
        </select>
        <button id="reload" type="button" title="Tải lại">↻</button>
      </div>
      <div id="list" class="list"></div>
    </aside>
    <main>
      <div id="detail" class="empty">Chọn một lần call AI ở danh sách bên trái.</div>
    </main>
  </div>
  <script>
    const INITIAL = __ITEMS__;
    let items = INITIAL;
    let activeId = null;
    let activeDoc = null;
    let activeTab = "summary";

    const listEl = document.getElementById("list");
    const detailEl = document.getElementById("detail");
    const qEl = document.getElementById("q");
    const purposeEl = document.getElementById("purpose");

    function statusClass(status) {
      const s = String(status || "").toUpperCase();
      if (s === "READY") return "ok";
      if (s === "SAFE_FALLBACK" || s === "INSUFFICIENT_DATA" || s === "INSUFFICIENT_EVIDENCE") return "warn";
      if (s === "FAILED") return "bad";
      return "";
    }

    function fmtTime(iso) {
      if (!iso) return "—";
      try {
        return new Date(iso).toLocaleString("vi-VN", { hour12: false });
      } catch {
        return iso;
      }
    }

    function fmtTok(n) {
      if (n == null || n === "") return "—";
      return Number(n).toLocaleString("vi-VN");
    }

    function filtered() {
      const q = (qEl.value || "").trim().toLowerCase();
      const p = purposeEl.value;
      return items.filter((it) => {
        if (p && it.purpose !== p) return false;
        if (!q) return true;
        const blob = [it.purpose, it.purposeLabel, it.targetRef, it.status, it.id, it.error]
          .join(" ").toLowerCase();
        return blob.includes(q);
      });
    }

    function escapeHtml(s) {
      return String(s ?? "").replace(/[&<>"']/g, (c) => ({
        "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
      })[c]);
    }

    function pretty(obj) {
      try { return JSON.stringify(obj, null, 2); }
      catch { return String(obj); }
    }

    function copyBlock(label, text) {
      return `
        <div class="block">
          <div class="block-head">
            <span class="label">${escapeHtml(label)}</span>
            <button type="button" class="copy-btn">Copy</button>
          </div>
          <pre>${escapeHtml(text)}</pre>
        </div>
      `;
    }

    function bindCopyButtons(root) {
      root.querySelectorAll(".copy-btn").forEach((btn) => {
        btn.addEventListener("click", async (e) => {
          e.stopPropagation();
          const pre = btn.closest(".block")?.querySelector("pre");
          const raw = pre ? pre.textContent : "";
          try {
            await navigator.clipboard.writeText(raw || "");
            btn.classList.add("copied");
            const prev = btn.textContent;
            btn.textContent = "Copied";
            setTimeout(() => {
              btn.classList.remove("copied");
              btn.textContent = prev || "Copy";
            }, 1200);
          } catch {
            alert("Không copy được — trình duyệt chặn clipboard.");
          }
        });
      });
    }

    function renderList() {
      const rows = filtered();
      if (!rows.length) {
        listEl.innerHTML = '<div class="empty" style="padding:.75rem">Không có log.</div>';
        return;
      }
      listEl.innerHTML = rows.map((it) => `
        <button type="button" class="item ${it.id === activeId ? "active" : ""}" data-id="${escapeHtml(it.id)}">
          <div class="when">${escapeHtml(fmtTime(it.at))}</div>
          <div class="purpose">${escapeHtml(it.purposeLabel || it.purpose || "")}</div>
          <div class="row">
            <span class="badge">${escapeHtml(it.purpose || "")}</span>
            <span class="badge ${statusClass(it.status)}">${escapeHtml(it.status || "—")}</span>
            <span class="badge">${it.durationMs != null ? it.durationMs + " ms" : "—"}</span>
            <span class="badge">in ${fmtTok(it.inputTokens)} / out ${fmtTok(it.outputTokens)}</span>
            ${it.targetRef ? `<span class="badge">${escapeHtml(it.targetRef)}</span>` : ""}
          </div>
        </button>
      `).join("");
      listEl.querySelectorAll(".item").forEach((btn) => {
        btn.addEventListener("click", () => openLog(btn.dataset.id));
      });
    }

    async function reload() {
      const res = await fetch("/api/v1/student-assessment/debug/logs?limit=200");
      if (!res.ok) throw new Error("Không tải được danh sách log");
      const data = await res.json();
      items = data.items || [];
      renderList();
    }

    async function openLog(id) {
      activeId = id;
      activeTab = "summary";
      renderList();
      detailEl.innerHTML = '<div class="empty">Đang tải…</div>';
      const res = await fetch("/api/v1/student-assessment/debug/logs/" + encodeURIComponent(id));
      if (!res.ok) {
        detailEl.innerHTML = '<div class="empty">Không đọc được log.</div>';
        return;
      }
      activeDoc = await res.json();
      renderDetail();
    }

    function renderMessages(turns) {
      if (!turns.length) return '<div class="empty">Chưa có LLM turn.</div>';
      return turns.map((t, idx) => {
        const tok = `in ${fmtTok(t.inputTokens)} · out ${fmtTok(t.outputTokens)} · total ${fmtTok(t.totalTokens)}`;
        const msgs = (t.messages || []).map((m) =>
          copyBlock(m.role || "message", m.content || "")
        ).join("");
        return `
          <div class="turn">
            <h3>Turn ${t.attempt || idx + 1} · ${escapeHtml(fmtTime(t.at))} · ${escapeHtml(tok)}${t.error ? " · ERROR" : ""}</h3>
            ${msgs}
          </div>
        `;
      }).join("");
    }

    function renderLlmRaw(turns) {
      if (!turns.length) return '<div class="empty">Chưa có output LLM.</div>';
      return turns.map((t, idx) => {
        const body = pretty(t.llmRaw) + (t.error ? "\n\nERROR:\n" + t.error : "");
        return `
          <div class="turn">
            <h3>llmRaw · turn ${t.attempt || idx + 1} · in ${fmtTok(t.inputTokens)} / out ${fmtTok(t.outputTokens)}</h3>
            ${copyBlock("llmRaw", body)}
          </div>
        `;
      }).join("");
    }

    function renderDetail() {
      const d = activeDoc;
      if (!d) return;
      const totals = d.totals || {};
      const tabs = [
        ["summary", "Tóm tắt"],
        ["request", "Input request"],
        ["messages", "Messages LLM"],
        ["llm", "Output LLM thô"],
        ["response", "Response cuối"],
        ["raw", "JSON đầy đủ"],
      ];
      detailEl.innerHTML = `
        <div class="summary-grid">
          <div class="kv"><div class="k">Thời gian</div><div class="v">${escapeHtml(fmtTime(d.at))}</div></div>
          <div class="kv"><div class="k">Chức năng</div><div class="v">${escapeHtml(d.purposeLabel || d.purpose || "")}</div></div>
          <div class="kv"><div class="k">Scope</div><div class="v">${escapeHtml(d.purpose || "")}</div></div>
          <div class="kv"><div class="k">Target</div><div class="v">${escapeHtml(d.targetRef || "—")}</div></div>
          <div class="kv"><div class="k">Status</div><div class="v">${escapeHtml(d.status || "—")}</div></div>
          <div class="kv"><div class="k">Thời lượng</div><div class="v">${d.durationMs != null ? d.durationMs + " ms" : "—"}</div></div>
          <div class="kv"><div class="k">Model</div><div class="v">${escapeHtml(d.model || "—")}</div></div>
          <div class="kv"><div class="k">LLM calls</div><div class="v">${totals.llmCalls || (d.llmTurns || []).length || 0}</div></div>
          <div class="kv"><div class="k">Input tokens</div><div class="v">${fmtTok(totals.inputTokens)}</div></div>
          <div class="kv"><div class="k">Output tokens</div><div class="v">${fmtTok(totals.outputTokens)}</div></div>
          <div class="kv"><div class="k">Cached / reasoning</div><div class="v">${fmtTok(totals.cachedTokens)} / ${fmtTok(totals.reasoningTokens)}</div></div>
          <div class="kv"><div class="k">Total tokens</div><div class="v">${fmtTok(totals.totalTokens)}</div></div>
        </div>
        ${d.error ? `<div class="card" style="margin-bottom:1rem;border-color:#7a1838;color:var(--bad)">Lỗi: ${escapeHtml(d.error)}</div>` : ""}
        <div class="tabs">
          ${tabs.map(([id, label]) =>
            `<button type="button" class="tab ${activeTab===id?"active":""}" data-tab="${id}">${label}</button>`
          ).join("")}
        </div>
        <div class="card" id="panel"></div>
      `;
      detailEl.querySelectorAll(".tab").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeTab = btn.dataset.tab;
          renderDetail();
        });
      });
      const panel = document.getElementById("panel");
      const turns = d.llmTurns || [];
      if (activeTab === "summary") {
        const interp = (((d.response || {}).insights || [])[0] || {}).interpretation || "";
        panel.innerHTML = copyBlock("interpretation", interp || "(trống)");
      } else if (activeTab === "request") {
        panel.innerHTML = copyBlock("request", pretty(d.request));
      } else if (activeTab === "messages") {
        panel.innerHTML = renderMessages(turns);
      } else if (activeTab === "llm") {
        panel.innerHTML = renderLlmRaw(turns);
      } else if (activeTab === "response") {
        panel.innerHTML = copyBlock("response", pretty(d.response));
      } else {
        panel.innerHTML = copyBlock("full json", pretty(d));
      }
      bindCopyButtons(panel);
    }

    qEl.addEventListener("input", renderList);
    purposeEl.addEventListener("change", renderList);
    document.getElementById("reload").addEventListener("click", () => reload().catch(alert));
    renderList();
  </script>
</body>
</html>
"""


def _require_debug(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Settings:
    if not settings.student_assessment_debug:
        raise HTTPException(status_code=404, detail="Not found")
    return settings


DebugSettings = Annotated[Settings, Depends(_require_debug)]


@router.get("/logs")
async def list_student_assessment_debug_logs(
    settings: DebugSettings,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    """Newest-first call summaries."""
    items = list_debug_logs(settings=settings, limit=limit)
    return {
        "dir": str(resolve_debug_dir(settings)),
        "count": len(items),
        "items": items,
    }


@router.get("/logs/{call_id}")
async def get_student_assessment_debug_log(
    call_id: str,
    settings: DebugSettings,
) -> dict[str, Any]:
    """Return one saved insight debug log, or 404 when the id is unknown."""

    data = load_debug_log(call_id, settings=settings)
    if data is None:
        raise HTTPException(status_code=404, detail="Debug log not found")
    return data


@router.get("/viewer", response_class=HTMLResponse)
async def student_assessment_debug_viewer(settings: DebugSettings) -> HTMLResponse:
    """Single-page UI: list calls by time + inspect request/messages/response."""
    items = list_debug_logs(settings=settings, limit=200)
    html = _VIEWER_HTML.replace(
        "__DIR__", escape(str(resolve_debug_dir(settings)))
    ).replace("__ITEMS__", json.dumps(items, ensure_ascii=False))
    return HTMLResponse(content=html)
