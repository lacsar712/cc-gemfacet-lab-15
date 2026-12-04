/* 宝石切磨鉴证台 · 公共 */
window.GF = {
  canWrite: false,
  LABELS: {
    id: "编号", stone_no: "原石号", origin: "产地", carat_raw: "原克拉", status: "状态", note: "备注",
    plan_no: "规划号", cut_style: "切向款式", rough_no: "粗磨号", grit: "砂轮目数",
    facet_no: "精琢号", face_count: "琢面数", clarity_no: "鉴级号", grade: "净度分",
    rank: "净度档", weigh_no: "复称号", carat_final: "终克拉", mount_no: "镶托号",
    mount_style: "镶托款式", cert_no: "证书号", created_at: "创建", updated_at: "更新", actor: "操作人",
    gate_state: "齐套闸", gate_reason: "拒因", missing_keys: "缺项",
    pack_no: "烙包号", facet_key: "琢面键", clarity_key: "净度键", carat_key: "克拉键",
    shadow_no: "影子号", mount_id: "镶托ID", attempt_action: "立证动作",
    reject_reason: "拒因", result: "分流", track_token: "轨道令牌", state: "轨道态",
  },
  STATUS_CLASS: {
    "已点收": "st-ok", "待点收": "st-warn",
    "正式切向": "st-ok", "试切": "st-warn",
    "粗磨完工": "st-ok", "粗磨中": "st-warn", "待开磨": "st-warn",
    "精琢齐": "st-ok", "精琢中": "st-warn",
    "净度已过": "st-ok", "待鉴": "st-warn", "退琢": "st-bad",
    "已复称": "st-ok", "未复称": "st-warn",
    "已出证": "st-ok", "草稿出证": "st-warn",
    "已封存": "st-ok", "草稿证书": "st-warn", "作废": "st-bad",
    "VVS": "st-ok", "VS": "st-warn", "SI": "st-warn", "FL": "st-ok", "待定": "st-warn", "退琢档": "st-bad",
    "齐套可证": "st-ok", "缺项拒证": "st-bad",
    "rejected": "st-bad", "issued": "st-ok", "claim": "st-warn",
  },
  STAGES: ["入库", "规划", "粗磨", "精琢", "鉴级", "复称", "出证", "封存"],
  NAV: [
    { href: "/stones", key: "stones", label: "原石入库", stage: 0 },
    { href: "/plans", key: "plans", label: "切向规划", stage: 1 },
    { href: "/roughs", key: "roughs", label: "粗磨台", stage: 2 },
    { href: "/facets", key: "facets", label: "精琢面", stage: 3 },
    { href: "/clarities", key: "clarities", label: "净度鉴级", stage: 4 },
    { href: "/carats", key: "carats", label: "克拉复称", stage: 5 },
    { href: "/mounts", key: "mounts", label: "镶托出证", stage: 6 },
    { href: "/certificates", key: "certificates", label: "证书封存", stage: 7 },
  ],
  esc(v) {
    return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
  },
  async api(method, url, body) {
    const opt = { method, headers: { "Content-Type": "application/json" }, credentials: "same-origin" };
    if (body !== undefined) opt.body = JSON.stringify(body);
    const res = await fetch(url, opt);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || data.message || res.statusText);
    return data;
  },
  flash(msg, bad) {
    const bar = document.getElementById("flash-bar");
    if (!bar) return;
    bar.textContent = msg;
    bar.classList.remove("hidden");
    bar.style.borderColor = bad ? "var(--bad)" : "var(--ok)";
  },
  renderNav(active) {
    const host = document.getElementById("gem-aside");
    if (!host) return;
    const stages = this.STAGES.map((s, i) =>
      `<span class="${this.NAV.find(n=>n.key===active)?.stage===i?"active":""}">${this.esc(s)}</span>`
    ).join("");
    const links = this.NAV.map((n) =>
      `<a class="${n.key===active?"active":""}" href="${n.href}">${this.esc(n.label)}</a>`
    ).join("");
    host.innerHTML = `<nav class="gem-rail-stage">${stages}</nav>` +
      `<nav class="gem-rail-nav"><span class="brand">切磨鉴证台</span>${links}<a href="#" id="btn-logout">退出</a></nav>`;
    document.getElementById("btn-logout")?.addEventListener("click", async (e) => {
      e.preventDefault();
      await this.api("POST", "/api/logout", {});
      location.href = "/login";
    });
  },
  async loadSession(active) {
    this.renderNav(active);
    const banner = document.getElementById("session-banner");
    try {
      const s = await this.api("GET", "/api/session");
      if (!s.ok) { location.href = "/login"; return null; }
      this.canWrite = !!s.can_write;
      if (banner) banner.textContent = `${s.user.label}（${s.user.username}）· ${s.can_write ? "可写" : "只读"}`;
      if (!s.can_write) {
        document.querySelectorAll("[data-write-only]").forEach((el) => {
          el.disabled = true;
          if (el.tagName === "FORM") el.querySelectorAll("input,button,select").forEach((x) => { x.disabled = true; });
        });
      }
      return s;
    } catch (ex) {
      if (banner) banner.textContent = String(ex.message || ex);
      location.href = "/login";
      return null;
    }
  },
  renderTable(host, items, keys, extra) {
    if (!host) return;
    if (!items?.length) { host.innerHTML = "<p class='muted'>暂无数据</p>"; return; }
    const ks = keys?.length ? keys : Object.keys(items[0]);
    const actionCell = extra?.actionCell;
    const head = ks.map((k) => `<th>${this.esc(this.LABELS[k]||k)}</th>`).join("")
      + (actionCell ? "<th>立证</th>" : "");
    const body = items.map((row) => `<tr>${ks.map((k) => {
      const v = row[k];
      if (k === "status") {
        const cls = this.STATUS_CLASS[v] || "";
        const chip = row.gate_reason
          ? `<div class="chip-reason" title="${this.esc(row.gate_reason)}">拒因：${this.esc(row.gate_reason)}</div>`
          : (row.gate_state === "齐套可证" ? `<div class="chip-ok">齐套可证</div>` : "");
        return `<td><span class="${cls}">${this.esc(v)}</span>${chip}</td>`;
      }
      if (k === "rank") return `<td><span class="${this.STATUS_CLASS[v]||""}">${this.esc(v || "—")}</span></td>`;
      if (k === "gate_state") return `<td>${v ? `<span class="${this.STATUS_CLASS[v]||""}">${this.esc(v)}</span>` : "<span class='muted'>—</span>"}</td>`;
      return `<td>${this.esc(v)}</td>`;
    }).join("") + (actionCell ? `<td class="row-actions">${actionCell(row)}</td>` : "")}</tr>`).join("");
    host.innerHTML = `<table class="data"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
  },
  async loadTriageHint(hostId) {
    const host = document.getElementById(hostId);
    if (!host) return;
    try {
      const data = await this.api("GET", "/api/gem/triage");
      const items = (data.items || []).slice(0, 5);
      if (!items.length) {
        host.innerHTML = "<p class='muted'>当前无琢链阻断原石</p>";
        return;
      }
      host.innerHTML = "<ul>" + items.map((it) =>
        `<li><strong>${this.esc(it.stone_no)}</strong> · ${it.blocker_count} 项阻断 · ${(it.top||[]).map((t)=>this.esc(t)).join("；")}</li>`
      ).join("") + "</ul>";
    } catch (ex) {
      host.innerHTML = `<p class='muted'>${this.esc(ex.message || ex)}</p>`;
    }
  },
  // ---- MT-COL-06：齐套三灯 / 物化包 / 夹层册 ----
  renderTriadBox(data) {
    const lamp = (key, label) => {
      const ok = !!(data.lights && data.lights[key]);
      return `<span class="triad-lamp ${ok ? "lamp-on" : "lamp-off"}">`
        + `<i class="lamp-dot"></i>${this.esc(label)}<em>${ok ? "齐" : "缺"}</em></span>`;
    };
    const reasons = (data.reasons || []).map((r) => `<li>${this.esc(r)}</li>`).join("");
    return `<div class="triad-lamps">${lamp("facet", "精琢面")}${lamp("clarity", "净度鉴级")}${lamp("carat", "克拉复称")}</div>`
      + `<p class="triad-verdict ${data.complete ? "st-ok" : "st-bad"}">${this.esc(data.verdict || (data.complete ? "齐套可证" : "缺项禁证"))}</p>`
      + (reasons ? `<ul class="gate-reasons">${reasons}</ul>` : "<p class='muted'>三键齐备，可开镶托出证。</p>");
  },
  async loadTriadInto(stone, box) {
    if (!box) return null;
    const sn = (stone || "").trim();
    if (!sn) { box.innerHTML = "<p class='muted'>请填写原石号后核对三项灯。</p>"; return null; }
    try {
      const data = await this.api("GET", `/api/gem/triad?stone_no=${encodeURIComponent(sn)}`);
      box.innerHTML = this.renderTriadBox(data);
      return data;
    } catch (ex) {
      box.innerHTML = `<p class="st-bad">联读失败：${this.esc(ex.message || ex)}</p>`;
      return null;
    }
  },
  renderPackBox(pack) {
    const keyRow = (label, val) => `<div class="pack-key"><span>${label}</span><code class="${val ? "st-ok" : "st-bad"}">${this.esc(val || "（缺键）")}</code></div>`;
    const missing = (pack.missing || []).map((m) => this.esc(m)).join("、") || "无";
    return `<div class="pack-head">烙包号 <code>${this.esc(pack.pack_no || "")}</code> · `
      + `<span class="${pack.complete ? "st-ok" : "st-bad"}">${pack.complete ? "三键齐套" : "缺项：" + missing}</span> · 旁锁 ${pack.locked ? "已锁" : "未锁"}</div>`
      + keyRow("精琢键", pack.facet_key || pack.keys?.facet || "")
      + keyRow("净度键", pack.clarity_key || pack.keys?.clarity || "")
      + keyRow("克拉键", pack.carat_key || pack.keys?.carat || "")
      + `<p class="muted">三键由源工序记录烙定，刷新只重算、不接受外部刷写。</p>`;
  },
  async loadPackInto(stone, box) {
    if (!box) return;
    const sn = (stone || "").trim();
    if (!sn) { box.innerHTML = "<p class='muted'>请填写原石号。</p>"; return; }
    box.innerHTML = "<p class='muted'>烙包联读中…</p>";
    try {
      const data = await this.api("GET", `/api/facets/triad-pack?stone_no=${encodeURIComponent(sn)}`);
      box.innerHTML = this.renderPackBox(data.pack || data);
    } catch (ex) {
      box.innerHTML = `<p class="st-bad">物化包读取失败：${this.esc(ex.message || ex)}</p>`;
    }
  },
  async loadShadowBoard() {
    const box = document.getElementById("shadow-box");
    if (!box) return;
    try {
      const [sh, rec] = await Promise.all([
        this.api("GET", "/api/mounts/shadow"),
        this.api("GET", "/api/mounts/reconcile"),
      ]);
      const items = sh.items || [];
      const recLine = `<p class="reconcile-line ${rec.ok ? "st-ok" : "st-bad"}">账实对账：现行已出证 ${rec.issued_count} · 夹层影子 ${rec.shadow_count} · 占用轨道 ${rec.track_count} ｜ ${rec.ok ? "无「缺项叠出证」" : "存在缺项叠证！"}</p>`;
      const table = items.length ? `<table class="data shadow-table"><thead><tr>
          <th>影子号</th><th>原石号</th><th>动作</th><th>缺项</th><th>拒因</th><th>操作人</th><th>时间</th>
        </tr></thead><tbody>${items.slice(0, 12).map((s) => `<tr>
          <td>${this.esc(s.shadow_no)}</td><td>${this.esc(s.stone_no)}</td><td>${this.esc(s.attempt_action)}</td>
          <td>${this.esc(s.missing_keys)}</td><td class="shadow-reason">${this.esc(s.reject_reason)}</td>
          <td>${this.esc(s.actor)}</td><td>${this.esc(s.created_at)}</td></tr>`).join("")}</tbody></table>`
        : "<p class='muted'>暂无未齐偷证影子。</p>";
      box.innerHTML = recLine + table;
    } catch (ex) {
      box.innerHTML = `<p class="st-bad">夹层册读取失败：${this.esc(ex.message || ex)}</p>`;
    }
  },
  async doIssue(body) {
    return this.api("POST", "/api/mounts/issue", body);
  },
  bindPage(cfg) {
    const run = async () => {
      const session = await this.loadSession(cfg.active);
      let lastData = null;
      const refresh = async () => {
        try {
          const data = await this.api("GET", cfg.apiBase);
          lastData = data;
          const actionCell = cfg.issueColumn ? (row) => {
            const disabled = row.status === "已出证" || !this.canWrite;
            const label = row.status === "已出证" ? "已立证" : "立证";
            return `<button type="button" class="btn-issue" data-issue-id="${row.id}" data-stone="${this.esc(row.stone_no || "")}" ${disabled ? "disabled" : ""}>${label}</button>`;
          } : null;
          this.renderTable(document.getElementById("data-table"), data.items || [], cfg.preferredKeys, { actionCell });
          const box = document.getElementById("summary-box");
          if (box) box.textContent = JSON.stringify({ summary: data.summary, page: data.page }, null, 2);
          await this.loadTriageHint("triage-hint");
          if (typeof cfg.onRefresh === "function") await cfg.onRefresh(data);
        } catch (ex) { this.flash(String(ex.message || ex), true); }
      };
      document.getElementById("btn-refresh")?.addEventListener("click", refresh);
      document.getElementById("btn-cross")?.addEventListener("click", async () => {
        const stone = document.getElementById("cross-stone")?.value?.trim();
        if (!stone) { this.flash("请填写原石号", true); return; }
        try {
          const data = await this.api("GET", `/api/stone/${encodeURIComponent(stone)}/cross`);
          const report = await this.api("GET", `/api/stone/${encodeURIComponent(stone)}/report`);
          const out = document.getElementById("cross-out");
          if (out) out.textContent = JSON.stringify({ cross: data, report }, null, 2);
        } catch (ex) { this.flash(String(ex.message || ex), true); }
      });
      document.getElementById("action-form")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const body = {};
        for (const [k, v] of fd.entries()) body[k] = (cfg.formMap && cfg.formMap[k]) ? cfg.formMap[k](v) : v;
        try {
          await this.api("POST", cfg.apiBase, body);
          this.flash("写入成功", false);
          e.target.reset();
          await refresh();
        } catch (ex) { this.flash(String(ex.message || ex), true); }
      });

      // 镶托大屏行内「立证」按钮（事件委托，表格重渲染后仍有效）
      document.getElementById("data-table")?.addEventListener("click", async (e) => {
        const btn = e.target.closest?.("[data-issue-id]");
        if (!btn || btn.disabled) return;
        btn.disabled = true;
        try {
          const res = await this.doIssue({ mount_id: Number(btn.dataset.issueId) });
          this.flash(res.idempotent
            ? `同批单轨：后到请求挂回同一镶托档 ${res.item?.mount_no || ""}`
            : `立证成功：${res.item?.mount_no || ""}（齐套三键齐备，单轨落账）`, false);
          await refresh();
          const triadBox = document.getElementById("triad-box");
          const triadInput = document.getElementById("triad-stone");
          if (triadBox && triadInput?.value?.trim()) await this.loadTriadInto(triadInput.value, triadBox);
        } catch (ex) {
          this.flash(String(ex.message || ex), true);
          await refresh();
          const triadBox = document.getElementById("triad-box");
          const triadInput = document.getElementById("triad-stone");
          if (triadBox && triadInput?.value?.trim()) await this.loadTriadInto(triadInput.value, triadBox);
        } finally {
          btn.disabled = false;
        }
      });

      // 齐套三灯联读屏（按页面约定 id 自动接线）
      const triadInput = document.getElementById("triad-stone");
      const triadBox = document.getElementById("triad-box");
      if (triadInput && triadBox) {
        document.getElementById("btn-triad")?.addEventListener("click", () => this.loadTriadInto(triadInput.value, triadBox));
        const issueBtn = document.getElementById("btn-issue-triad");
        issueBtn?.addEventListener("click", async () => {
          const stone = triadInput.value?.trim();
          if (!stone) { this.flash("请填写原石号", true); return; }
          issueBtn.disabled = true;
          try {
            const res = await this.doIssue({ stone_no: stone });
            this.flash(res.idempotent ? "同批单轨：已挂同一镶托档" : `立证成功：${res.item?.mount_no || ""}`, false);
            await this.loadTriadInto(stone, triadBox);
            await refresh();
          } catch (ex) {
            this.flash(String(ex.message || ex), true);
            await this.loadTriadInto(stone, triadBox);
            await refresh();
          } finally {
            issueBtn.disabled = false;
          }
        });
        if (triadInput.value?.trim()) await this.loadTriadInto(triadInput.value, triadBox);
      }

      // 切面物化包卡片（精琢面页）
      const packInput = document.getElementById("pack-stone");
      const packBox = document.getElementById("pack-box");
      if (packInput && packBox) {
        document.getElementById("btn-pack")?.addEventListener("click", () => this.loadPackInto(packInput.value, packBox));
        if (packInput.value?.trim()) await this.loadPackInto(packInput.value, packBox);
      }

      // 琢台夹层册手动刷新（镶托页）
      const shadowBox = document.getElementById("shadow-box");
      if (shadowBox) {
        document.getElementById("btn-shadow")?.addEventListener("click", () => this.loadShadowBoard());
      }

      await refresh();
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run);
    else run();
  },
};
