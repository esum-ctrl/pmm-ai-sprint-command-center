#!/usr/bin/env python3
"""
Fetches PMM AI Sprint data from Asana, generates a static index.html.
Requires: ASANA_TOKEN, ANTHROPIC_API_KEY (env vars or GitHub secrets)
"""
import os, json, re, urllib.request, urllib.error
from datetime import datetime

ASANA_TOKEN     = os.environ["ASANA_TOKEN"]
ANTHROPIC_KEY   = os.environ.get("ANTHROPIC_API_KEY", "")
PROJECT_ID      = "1214584955689085"
ASANA_TRACKER_2 = "1214584535411084"
WORKSPACE_ID    = "20970010229586"

SKIP = ["📌", "[Template]", "FRIDAY RITUAL", "Master AI Project"]
SECTION_MAP = {
    "🔵 Active AI Projects": "active",
    "🟡 Testing & Piloting": "testing",
    "🟢 Shipped & Live": "shipped",
    "📥 Backlog & Ideas": "backlog",
}
STAGE_ORDER = ["active", "testing", "applied", "shipped", "backlog"]
BADGE_LABEL = {"active": "Active", "testing": "Testing", "applied": "Applied", "shipped": "Shipped", "backlog": "Backlog"}


def asana_get(path):
    req = urllib.request.Request(
        f"https://app.asana.com/api/1.0{path}",
        headers={"Authorization": f"Bearer {ASANA_TOKEN}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())["data"]


def claude_sample(prompt, content):
    if not ANTHROPIC_KEY:
        return None
    body = json.dumps({
        "model": "claude-sonnet-4-6",
        "max_tokens": 400,
        "messages": [{"role": "user", "content": f"{prompt}\n\nDATA:\n{content}"}],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "x-api-key": ANTHROPIC_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())["content"][0]["text"]


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def get_stage(task):
    n = task.get("notes", "") or ""
    if re.search(r"Category:\s*Applied", n, re.I):  return "applied"
    if re.search(r"Category:\s*Backlog", n, re.I):  return "backlog"
    if re.search(r"Category:\s*Testing", n, re.I):  return "testing"
    if re.search(r"Category:\s*Active", n, re.I):   return "active"
    if re.search(r"Category:\s*Shipped", n, re.I):  return "shipped"
    sec = (task.get("memberships") or [{}])[0].get("section") or {}
    return SECTION_MAP.get(sec.get("name", ""), "backlog")


def extract(notes, heading):
    if not notes: return ""
    m = re.search(heading + r"\s*\n([\s\S]+?)(?:\n\n|\n[A-Z][a-zA-Z &/]+\n|$)", notes, re.I)
    return m.group(1).replace("\n", " ").strip()[:220] if m else ""


def extract_owners(notes):
    if not notes: return None
    m = re.search(r"^Owners?:\s*(.+)", notes, re.I | re.M)
    if not m: return None
    return re.sub(r"\s*\([^)]*\)", "", m.group(1)).replace(" / ", " · ").strip()


def extract_soundbite(notes):
    if not notes: return None
    m = re.search(r'(?:⚡\s*)?Rachita Soundbite\n["“]?([^\n"”\[\]]+)["”]?', notes, re.I)
    if not m: return None
    t = m.group(1).strip()
    return None if t.startswith("[TBD") or t == "" else t


def extract_sprint_results(notes):
    if not notes: return []
    m = re.search(r"Sprint Results\n([\s\S]+?)(?=\n⚡ Rachita Soundbite|\n---|\n📅 Week of|$)", notes, re.I)
    if not m: return []
    lines = [l.strip() for l in m.group(1).strip().split("\n")
             if l.strip() and "TBD" not in l.upper() and not l.strip().startswith("[TBD") and not l.strip().startswith("📅 Completion")]
    return lines


def to_chip(line):
    t = line.strip()
    idx = t.find(":")
    if idx < 0: return t[:32]
    label, value = t[:idx].strip(), t[idx+1:].strip()
    if re.search(r"time saved", label, re.I):
        m = re.search(r"(~?\d[\d,–\-]*)\s*(?:hrs?|hours?)", value, re.I)
        return (label.split()[0] + " " + m.group(1) + " hrs/wk") if m else label[:30]
    if re.search(r"efficiency", label, re.I): return label.split()[0] + " Cost unlock"
    if re.search(r"accuracy", label, re.I):  return re.sub(r"\s*/\s*quality.*", "", label).strip()[:28]
    return label[:32]


def status_color(s):
    if not s: return "#888"
    l = s.lower()
    if re.search(r"in production|live|shipped|✅", l): return "#1a7a36"
    if re.search(r"applied|first use|in use", l):       return "#5b21b6"
    if re.search(r"blocked", l):                        return "#9b1c1c"
    if re.search(r"testing|piloting|in progress|active|brief", l): return "#854f0b"
    return "#666"


def build_health(groups, tasks):
    project_lines = []
    for t in tasks:
        stage = get_stage(t)
        owner = extract_owners(t.get("notes")) or (t.get("assignee") or {}).get("name") or "Unassigned"
        status = extract(t.get("notes", ""), "Current Status")
        soundbite = extract_soundbite(t.get("notes"))
        results = extract_sprint_results(t.get("notes", ""))
        line = f"[{BADGE_LABEL[stage]}] {t['name']} · {owner} — {status or 'No status'}"
        if soundbite: line += f' | Soundbite: "{soundbite}"'
        if results:   line += f" | Results: {'; '.join(results)}"
        project_lines.append(line)

    PROMPT = (
        "You are briefing Rachita (VP of Product Marketing) on her team's AI sprint. Sharp, specific, exec-appropriate — no fluff.\n\n"
        "CONTEXT: Sprint formally kicked off May 8, 2026. The team is early and on track. There are NO active blockers.\n\n"
        "Return exactly six labelled lines, nothing else:\n"
        "STATUS: Green (default unless data shows a genuine problem)\n"
        "PARAGRAPH: 2–3 sentences. State sprint kicked off May 8, team is on track. Name active project count and a standout theme.\n"
        "WIN: One sentence — strongest result. Name project and person.\n"
        "WATCH: One sentence. Only flag a real confirmed concern. If none, write exactly: No critical risks — team is executing well.\n"
        "SOUNDBITE: One punchy sentence Rachita can use in leadership comms — specific, results-oriented.\n"
        "NEXT_STEPS: 1–2 sentences. Concrete action or decision for Rachita this week."
    )

    rag_class, rag_label = "rag-green", "Green"
    para = watch = win = soundbite_h = next_steps = ""
    watch = "No critical risks — team is executing well."

    ai_text = claude_sample(PROMPT, "\n".join(project_lines))
    if ai_text:
        for line in ai_text.splitlines():
            l = line.strip()
            if re.match(r"^STATUS:", l, re.I):
                if re.search(r"amber", l, re.I): rag_class, rag_label = "rag-amber", "Amber"
                elif re.search(r"red", l, re.I): rag_class, rag_label = "rag-red", "Red"
            elif re.match(r"^PARAGRAPH:", l, re.I):    para        = re.sub(r"^PARAGRAPH:\s*", "", l, flags=re.I)
            elif re.match(r"^WIN:", l, re.I):           win         = re.sub(r"^WIN:\s*", "", l, flags=re.I)
            elif re.match(r"^WATCH:", l, re.I):         watch       = re.sub(r"^WATCH:\s*", "", l, flags=re.I)
            elif re.match(r"^SOUNDBITE:", l, re.I):     soundbite_h = re.sub(r"^SOUNDBITE:\s*", "", l, flags=re.I)
            elif re.match(r"^NEXT_STEPS?:", l, re.I):  next_steps  = re.sub(r"^NEXT_STEPS?:\s*", "", l, flags=re.I)
    else:
        # Fallback: rule-based summary
        n_active  = len(groups.get("active", []))
        n_shipped = len(groups.get("shipped", []))
        para = f"Sprint kicked off May 8, 2026 — team is on track. {n_active} projects active, {n_shipped} shipped & live."
        shipped = groups.get("shipped", [])
        win = f"{shipped[0]['name']} — shipped and live." if shipped else "Team is actively building."

    return rag_class, rag_label, para, win, watch, soundbite_h, next_steps


def render_project_cards(groups):
    html = ""
    for stage in STAGE_ORDER:
        for t in groups.get(stage, []):
            owner     = extract_owners(t.get("notes")) or (t.get("assignee") or {}).get("name") or "Unassigned"
            status    = extract(t.get("notes", ""), "Current Status")
            desc      = extract(t.get("notes", ""), "Overview") or extract(t.get("notes", ""), "Purpose") or ""
            url       = t.get("permalink_url", "")
            soundbite = extract_soundbite(t.get("notes"))
            results   = extract_sprint_results(t.get("notes", ""))
            panel_id  = f"sb-{t['gid']}"

            title_html = (
                f'<span class="card-title card-link" onclick="goTo(\'{esc(url)}\')" title="{esc(t["name"])}">{esc(t["name"])}</span>'
                if url else
                f'<span class="card-title" title="{esc(t["name"])}">{esc(t["name"])}</span>'
            )
            copy_btn = (
                f'<button class="icon-btn copy-icon" onclick="copyUrl(\'{esc(url)}\',this)" title="Copy Asana link">{COPY_SVG}</button>'
                if url else ""
            )
            bolt_btn = (
                f'<button class="icon-btn bolt-btn" onclick="toggleSoundbite(this,\'{panel_id}\')" title="View soundbite">⚡</button>'
                if soundbite else ""
            )
            status_line = (
                f'<div class="card-status-line" style="color:{status_color(status)}">{esc(status or desc)}</div>'
                if (status or desc) else ""
            )
            chips_inner = "".join(f'<span class="chip">{esc(to_chip(r))}</span>' for r in results)
            chips_html = f'<div class="card-chips">{chips_inner}</div>' if results else ""
            soundbite_panel = (
                f'<div class="soundbite-panel" id="{panel_id}" style="display:none;">"{esc(soundbite)}"</div>'
                if soundbite else ""
            )
            html += f"""
        <div class="project-card card-border-{stage}">
          <div class="card-header">
            {title_html}
            <div class="card-actions">
              <span class="stage-pill pill-{stage}">{BADGE_LABEL[stage]}</span>
              {copy_btn}{bolt_btn}
            </div>
          </div>
          <div class="card-owner">{esc(owner)}</div>
          {status_line}{chips_html}{soundbite_panel}
        </div>"""
    return html


COPY_SVG = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>'

CSS = """
  :root { color-scheme: light; }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #f8f7f4; color: #1a1a1a; font-size: 14px; line-height: 1.6; padding: 24px; }
  .page-header { margin-bottom: 24px; padding-bottom: 16px; border-bottom: 1px solid #e5e3dc; }
  .page-title  { font-size: 20px; font-weight: 600; color: #1a1a1a; margin-bottom: 4px; display: flex; align-items: center; flex-wrap: wrap; }
  .page-meta   { font-size: 12px; color: #888; }
  .pill { display: inline-flex; align-items: center; gap: 5px; font-size: 11px; background: #eeecfe; color: #4a41b0; padding: 3px 10px; border-radius: 99px; font-weight: 500; margin-left: 10px; }
  .pill-dot { width: 6px; height: 6px; border-radius: 50%; background: #4a41b0; }
  .section-label { font-size: 10px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.07em; color: #999; margin-bottom: 10px; margin-top: 20px; }
  .card { background: #fff; border: 1px solid #e8e5de; border-radius: 10px; padding: 16px; }
  .rag-badge { display: inline-flex; align-items: center; gap: 7px; padding: 4px 12px; border-radius: 99px; font-size: 11px; font-weight: 600; margin-bottom: 6px; }
  .rag-green { background: #e6f5ea; color: #1a7a36; } .rag-amber { background: #fdf0d9; color: #8a5500; } .rag-red { background: #fde8e8; color: #9b1c1c; }
  .rag-dot { width: 8px; height: 8px; border-radius: 50%; }
  .rag-green .rag-dot { background: #22c55e; } .rag-amber .rag-dot { background: #f59e0b; } .rag-red .rag-dot { background: #ef4444; }
  .sprint-context { font-size: 11px; color: #888; margin-bottom: 12px; display: flex; align-items: center; gap: 6px; }
  .sprint-context-dot { width: 6px; height: 6px; border-radius: 50%; background: #22c55e; flex-shrink: 0; }
  .health-para { font-size: 13px; color: #333; line-height: 1.75; margin-bottom: 14px; }
  .signal-row { display: flex; gap: 10px; align-items: flex-start; padding: 10px 0; border-top: 1px solid #f0ede6; }
  .signal-row:first-of-type { border-top: none; padding-top: 0; }
  .signal-icon { font-size: 15px; flex-shrink: 0; margin-top: 1px; }
  .signal-body { flex: 1; }
  .signal-label { font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.07em; margin-bottom: 2px; }
  .label-win { color: #1a7a36; } .label-watch { color: #8a5500; } .label-soundbite-h { color: #6d28d9; } .label-next { color: #4a41b0; }
  .signal-text { font-size: 13px; color: #333; line-height: 1.6; }
  .signal-text.soundbite-health { font-style: italic; color: #5b21b6; }
  .health-footer { font-size: 11px; color: #bbb; margin-top: 12px; padding-top: 10px; border-top: 1px solid #f0ede6; }
  .stage-counts { display: flex; gap: 7px; flex-wrap: wrap; margin-bottom: 14px; }
  .count-chip { display: inline-flex; align-items: center; gap: 4px; padding: 2px 9px; border-radius: 99px; font-size: 11px; font-weight: 500; }
  .count-active { background: #e6f1fb; color: #185fa5; } .count-testing { background: #faeeda; color: #854f0b; }
  .count-applied { background: #f0eeff; color: #5b21b6; } .count-shipped { background: #e6f5ea; color: #1a7a36; } .count-backlog { background: #f1efe8; color: #5f5e5a; }
  .legend { display: flex; gap: 16px; flex-wrap: wrap; margin-bottom: 12px; }
  .legend-item { display: flex; align-items: center; gap: 5px; }
  .legend-item span { font-size: 12px; color: #999; }
  .legend-dot { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }
  .dot-active { background: #378ADD; } .dot-testing { background: #EF9F27; }
  .dot-applied { background: #8b5cf6; } .dot-shipped { background: #22c55e; } .dot-backlog { background: #ccc; }
  .legend-divider { height: 1px; background: #eae7de; margin-bottom: 14px; }
  .project-card { background: #fff; border: 1px solid #e8e5de; border-left-width: 3px; border-radius: 0 8px 8px 0; padding: 11px 14px; margin-bottom: 8px; }
  .project-card:last-child { margin-bottom: 0; }
  .card-border-active { border-left-color: #378ADD; } .card-border-testing { border-left-color: #EF9F27; }
  .card-border-applied { border-left-color: #8b5cf6; } .card-border-shipped { border-left-color: #22c55e; } .card-border-backlog { border-left-color: #d4d1c9; }
  .card-header { display: flex; align-items: center; gap: 8px; margin-bottom: 3px; }
  .card-title { flex: 1; font-size: 13px; font-weight: 500; color: #1a1a1a; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .card-title.card-link { color: #3b82c4; cursor: pointer; }
  .card-title.card-link:hover { text-decoration: underline; }
  .card-actions { display: flex; align-items: center; gap: 5px; flex-shrink: 0; }
  .stage-pill { font-size: 10px; padding: 2px 8px; border-radius: 99px; font-weight: 500; white-space: nowrap; }
  .pill-active { background: #e6f1fb; color: #185fa5; } .pill-testing { background: #faeeda; color: #854f0b; }
  .pill-applied { background: #f0eeff; color: #5b21b6; } .pill-shipped { background: #e6f5ea; color: #1a7a36; } .pill-backlog { background: #f1efe8; color: #5f5e5a; }
  .icon-btn { background: none; border: none; cursor: pointer; padding: 3px 4px; border-radius: 4px; color: #c5c1b8; display: inline-flex; align-items: center; justify-content: center; line-height: 1; transition: background 0.1s, color 0.1s; }
  .icon-btn:hover { background: #f0ede6; color: #555; }
  .bolt-btn { font-size: 13px; } .bolt-btn.bolt-active { color: #7c3aed; background: #f0eeff; }
  .copy-icon.copy-done { color: #1a7a36; background: #e6f5ea; }
  .card-owner { font-size: 11px; color: #aaa; margin-bottom: 2px; }
  .card-status-line { font-size: 12px; font-style: italic; margin-top: 4px; line-height: 1.4; }
  .card-chips { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 8px; }
  .chip { font-size: 11px; color: #555; background: #f5f4f0; border: 1px solid #ebe8e0; padding: 2px 9px; border-radius: 99px; white-space: nowrap; }
  .soundbite-panel { margin-top: 10px; padding: 9px 11px; background: #f9f7ff; border-radius: 6px; font-size: 12px; color: #5b21b6; font-style: italic; line-height: 1.6; }
  .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .bot-row { display: flex; gap: 12px; padding: 10px 0; border-bottom: 1px solid #f0ede6; align-items: flex-start; }
  .bot-row:last-child { border-bottom: none; padding-bottom: 0; } .bot-row:first-child { padding-top: 0; }
  .bot-time  { font-size: 11px; font-weight: 600; color: #4a41b0; background: #f0efff; padding: 3px 8px; border-radius: 5px; white-space: nowrap; flex-shrink: 0; margin-top: 2px; }
  .bot-title { font-size: 13px; font-weight: 500; color: #1a1a1a; margin-bottom: 2px; }
  .bot-desc  { font-size: 12px; color: #555; }
  .asana-row { display: flex; align-items: flex-start; gap: 10px; padding: 10px 0; border-bottom: 1px solid #f0ede6; }
  .asana-row:last-child { border-bottom: none; padding-bottom: 0; } .asana-row:first-child { padding-top: 0; }
  .asana-link { font-size: 13px; font-weight: 500; color: #3b82c4; cursor: pointer; flex: 1; }
  .asana-link:hover { text-decoration: underline; }
  .asana-meta { font-size: 12px; color: #888; margin-top: 3px; }
  .channel-row { display: flex; align-items: center; gap: 8px; padding: 7px 0; border-bottom: 1px solid #f0ede6; }
  .channel-row:last-child { border-bottom: none; }
  .channel-name { font-size: 13px; color: #1a1a1a; font-weight: 500; }
  .channel-desc { font-size: 11px; color: #888; }
  .channel-hash { font-size: 15px; color: #ccc; font-weight: 300; flex-shrink: 0; }
  @media (max-width: 560px) { .grid-2{ grid-template-columns: 1fr; } }
"""

JS = """
function goTo(url) {
  try { const a=document.createElement('a'); a.href=url; a.target='_blank'; a.rel='noopener noreferrer'; a.style.display='none'; document.body.appendChild(a); a.click(); document.body.removeChild(a); } catch(e) { window.open(url,'_blank','noopener,noreferrer'); }
}
function copyUrl(url, btn) {
  navigator.clipboard.writeText(url).then(() => {
    const orig=btn.innerHTML;
    btn.innerHTML='<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>';
    btn.classList.add('copy-done');
    setTimeout(()=>{btn.innerHTML=orig;btn.classList.remove('copy-done');},1400);
  }).catch(()=>{});
}
function toggleSoundbite(btn, panelId) {
  const panel=document.getElementById(panelId);
  if(!panel) return;
  const open=panel.style.display!=='none';
  panel.style.display=open?'none':'block';
  btn.classList.toggle('bolt-active',!open);
}
"""


def build_count_chips(groups):
    count_class = {"active": "count-active", "testing": "count-testing", "applied": "count-applied", "shipped": "count-shipped", "backlog": "count-backlog"}
    chips = ""
    for k in STAGE_ORDER:
        n = len(groups.get(k, []))
        if n:
            chips += f'<span class="count-chip {count_class[k]}">{n} {BADGE_LABEL[k]}</span>'
    return chips


def main():
    tasks_raw = asana_get(
        f"/projects/{PROJECT_ID}/tasks"
        "?opt_fields=name,gid,assignee.name,notes,memberships.section.name,permalink_url"
        "&limit=100"
    )
    tasks = [t for t in tasks_raw if not any(s in t["name"] for s in SKIP)]

    groups = {k: [] for k in STAGE_ORDER}
    for t in tasks:
        groups[get_stage(t)].append(t)

    rag_class, rag_label, para, win, watch, soundbite_h, next_steps = build_health(groups, tasks)
    count_chips = build_count_chips(groups)
    project_cards = render_project_cards(groups)
    now = datetime.utcnow().strftime("%b %-d, %Y %H:%M UTC")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>PMM AI Sprint — Command Center</title>
<style>{CSS}</style>
</head>
<body>

<div class="page-header">
  <div class="page-title">🤖 PMM AI Sprint — Command Center <span class="pill"><span class="pill-dot"></span>Live</span></div>
  <div class="page-meta">Marketing @ Justworks &nbsp;·&nbsp; Owner: Evelyn Sum</div>
</div>

<div class="section-label">Sprint health</div>
<div class="card" style="margin-bottom:14px;">
  <div class="rag-badge {rag_class}"><span class="rag-dot"></span>{rag_label} momentum</div>
  <div class="sprint-context"><span class="sprint-context-dot"></span>Sprint kicked off May 8, 2026 — early &amp; on track</div>
  <div class="stage-counts">{count_chips}</div>
  <p class="health-para">{esc(para or "Sprint is active — early and on track.")}</p>
  <div class="signal-row">
    <div class="signal-icon">🏆</div>
    <div class="signal-body"><div class="signal-label label-win">Win</div><div class="signal-text">{esc(win or "—")}</div></div>
  </div>
  <div class="signal-row">
    <div class="signal-icon">👁️</div>
    <div class="signal-body"><div class="signal-label label-watch">Watch</div><div class="signal-text">{esc(watch)}</div></div>
  </div>
  <div class="signal-row">
    <div class="signal-icon">⚡</div>
    <div class="signal-body"><div class="signal-label label-soundbite-h">Rachita Soundbite</div><div class="signal-text soundbite-health">{esc(soundbite_h or "—")}</div></div>
  </div>
  <div class="signal-row">
    <div class="signal-icon">➡️</div>
    <div class="signal-body"><div class="signal-label label-next">Suggested next steps</div><div class="signal-text">{esc(next_steps or "—")}</div></div>
  </div>
  <div class="health-footer">Live from Asana · {now}</div>
</div>

<div class="section-label">Project registry</div>
<div class="legend">
  <div class="legend-item"><div class="legend-dot dot-active"></div><span>Active</span></div>
  <div class="legend-item"><div class="legend-dot dot-testing"></div><span>Testing &amp; Piloting</span></div>
  <div class="legend-item"><div class="legend-dot dot-applied"></div><span>Applied — In Use</span></div>
  <div class="legend-item"><div class="legend-dot dot-shipped"></div><span>Shipped &amp; Live</span></div>
  <div class="legend-item"><div class="legend-dot dot-backlog"></div><span>Backlog</span></div>
</div>
<div style="height:1px;background:#eae7de;margin-bottom:14px;"></div>
<div style="margin-bottom:20px;">{project_cards}</div>

<div class="grid-2" style="margin-bottom:0;">
  <div>
    <div class="section-label">Asana trackers</div>
    <div class="card">
      <div class="asana-row">
        <div style="width:100%">
          <div class="asana-link" onclick="goTo('https://app.asana.com/1/{WORKSPACE_ID}/project/{PROJECT_ID}')">🤖 PMM AI Sprint Tracker</div>
          <div class="asana-meta">All AI projects · board view · live</div>
        </div>
      </div>
      <div class="asana-row">
        <div style="width:100%">
          <div class="asana-link" onclick="goTo('https://app.asana.com/1/{WORKSPACE_ID}/project/{ASANA_TRACKER_2}')">🚀 FY27 Hire &amp; Onboard Launch Tracker</div>
          <div class="asana-meta">Launch tracker · July 20 go-live</div>
        </div>
      </div>
    </div>
  </div>
  <div>
    <div class="section-label">Automated workflow</div>
    <div class="card">
      <div class="bot-row"><div class="bot-time">Fri 10am ET</div><div><div class="bot-title">Team check-in → #pmm_team</div><div class="bot-desc">Posts weekly update prompt. Team replies with results + soundbite.</div></div></div>
      <div class="bot-row"><div class="bot-time">Fri 6pm ET</div><div><div class="bot-title">Asana sync</div><div class="bot-desc">Reads thread replies, syncs confirmed results + soundbites to tasks.</div></div></div>
      <div class="bot-row"><div class="bot-time">Mon 8am ET</div><div><div class="bot-title">QA draft → Evelyn DM</div><div class="bot-desc">Drafts exec summary for Evelyn's review. Reply 👍 to approve.</div></div></div>
      <div class="bot-row"><div class="bot-time">Mon 9am ET</div><div><div class="bot-title">Exec summary → Rachita DM</div><div class="bot-desc">Sends approved summary with soundbite highlights to Rachita.</div></div></div>
    </div>
  </div>
</div>

<div class="section-label">Key Slack channels</div>
<div class="card">
  <div class="channel-row"><span class="channel-hash">#</span><div><div class="channel-name">pmm_team</div><div class="channel-desc">Friday check-in fires here · weekly update thread lives here</div></div></div>
  <div class="channel-row"><span class="channel-hash">#</span><div><div class="channel-name">pmm-ai-sprint</div><div class="channel-desc">Sprint setup and onboarding messages · team reference</div></div></div>
  <div class="channel-row"><span class="channel-hash">#</span><div><div class="channel-name">marketing-team-ai-hub</div><div class="channel-desc">Broader marketing AI work · launch tracker announced here</div></div></div>
</div>

<script>{JS}</script>
</body>
</html>"""

    os.makedirs("docs", exist_ok=True)
    with open("docs/index.html", "w") as f:
        f.write(html)
    print(f"✓ Generated docs/index.html ({len(tasks)} tasks, {now})")


if __name__ == "__main__":
    main()
