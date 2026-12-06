/**
 * 浏览器里的静态演示。
 * 打开 GitHub Pages 时没有 FastAPI，这里用同一份 data/*.json 完成登录、查单、解释、认领、口径、问答和评测。
 * 检索和评测规则与 src/kb/rag.py、src/harness/evaluator.py、src/snapshot.py 保持一致。
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (typeof window !== "undefined") {
    api.installBrowserDemo();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  const NO_RECORD = "尚无记录。当前知识库未覆盖该问题，请转人工或补充事实。";
  const BLACKBOX_PREFACE =
    "这说明报修单在「已派单」之后进入了状态黑箱：" +
    "系统只显示已派单，维修员是否接单、是否上门、配件是否齐全都不可见，" +
    "所以学生会反复催问。建议走异常认领，由接手人明确确认后责任才转移。";
  const BLACKBOX_CUES = ["催", "黑箱", "派单", "状态", "为什么"];
  const CLAIM_ROLES = { worker: true, admin: true, manager: true };
  const DEFAULT_USERS = [
    ["admin", "admin123", "admin", "系统管理员", null],
    ["manager1", "manager123", "manager", "宿舍管理员-李四", "A栋"],
    ["worker1", "worker123", "worker", "维修员-王五", null],
    ["student1", "student123", "student", "学生-张三", null],
    ["student2", "student123", "student", "学生-赵六", null],
    ["supervisor1", "super123", "supervisor", "督导老师", null],
  ];

  function roundTo(value, digits) {
    const p = 10 ** digits;
    return Math.round((value + Number.EPSILON) * p) / p;
  }

  function ngrams(text, sizes) {
    const compact = String(text || "").toLowerCase().replace(/[^\w\u4e00-\u9fff]/g, "");
    const grams = [];
    const segs = compact.match(/[\u4e00-\u9fff]+/g) || [];
    segs.forEach(function (seg) {
      sizes.forEach(function (n) {
        if (seg.length < n) return;
        for (let i = 0; i <= seg.length - n; i += 1) {
          grams.push(seg.slice(i, i + n));
        }
      });
    });
    return grams;
  }

  function createKnowledge(facts, retrieval) {
    const config = retrieval || {};
    const minScore = Number(config.min_score != null ? config.min_score : 3);
    const maxDf = Number(config.max_df != null ? config.max_df : 8);
    const topK = Number(config.top_k != null ? config.top_k : 4);
    const sizes = config.ngram_sizes || [3, 4];
    const intents = config.intents || [];
    const byId = {};
    const factGrams = {};
    const df = {};
    facts.forEach(function (fact) {
      byId[fact.id] = fact;
      const grams = {};
      ngrams(fact.text, sizes).forEach(function (gram) {
        grams[gram] = true;
      });
      factGrams[fact.id] = grams;
      Object.keys(grams).forEach(function (gram) {
        df[gram] = (df[gram] || 0) + 1;
      });
    });
    const n = facts.length;

    function scoreQuery(query) {
      const qGrams = {};
      ngrams(query, sizes).forEach(function (gram) {
        qGrams[gram] = true;
      });
      const scores = {};
      facts.forEach(function (fact) {
        let score = 0;
        Object.keys(qGrams).forEach(function (gram) {
          if (!factGrams[fact.id][gram]) return;
          if ((df[gram] || 0) >= maxDf) return;
          const idf = Math.log((n + 1) / (df[gram] + 0.5));
          score += idf * (gram.length - 1);
        });
        if (score > 0) scores[fact.id] = score;
      });
      intents.forEach(function (intent) {
        const anyWords = intent.any || [];
        const allWords = intent.all || [];
        let matched = false;
        if (anyWords.length && anyWords.some(function (word) { return query.indexOf(word) !== -1; })) {
          matched = true;
        }
        if (allWords.length && allWords.every(function (word) { return query.indexOf(word) !== -1; })) {
          matched = true;
        }
        if (!matched) return;
        (intent.fact_ids || []).forEach(function (factId) {
          if (byId[factId]) scores[factId] = Math.max(scores[factId] || 0, minScore);
        });
      });
      return scores;
    }

    function retrieve(query, limit) {
      const cap = limit == null ? topK : limit;
      const scores = scoreQuery(query);
      const ranked = Object.keys(scores).sort(function (a, b) {
        const sa = roundTo(scores[a], 6);
        const sb = roundTo(scores[b], 6);
        if (sa !== sb) return sb - sa;
        if (a < b) return -1;
        if (a > b) return 1;
        return 0;
      });
      const hits = [];
      ranked.forEach(function (factId) {
        if (hits.length >= cap) return;
        if (scores[factId] + 1e-9 < minScore) return;
        hits.push(byId[factId]);
      });
      return hits;
    }

    function needsPreface(query, hits) {
      const ids = {};
      hits.forEach(function (hit) { ids[hit.id] = true; });
      if (!ids.f10 && !ids.f01) return false;
      return BLACKBOX_CUES.some(function (cue) { return query.indexOf(cue) !== -1; });
    }

    function ask(query) {
      const hits = retrieve(query);
      if (!hits.length) {
        return { answer: NO_RECORD, sources: [], confidence: 0, hits: [] };
      }
      const snippets = hits.map(function (hit) { return "[" + hit.id + "] " + hit.text; });
      let answer = "根据现有事实：\n" + snippets.join("\n");
      if (needsPreface(query, hits)) answer = BLACKBOX_PREFACE + "\n\n" + answer;
      const confidence = Math.min(0.95, 0.4 + 0.15 * hits.length);
      return {
        answer: answer,
        sources: hits.map(function (hit) { return hit.id; }),
        confidence: roundTo(confidence, 2),
        hits: hits.map(function (hit) { return { id: hit.id, role: hit.role }; }),
      };
    }

    return { ask: ask, retrieve: retrieve };
  }

  function createHarness(kb, cases) {
    function evaluateOne(testCase) {
      const result = kb.ask(testCase.q);
      const answer = result.answer;
      const sources = result.sources.slice();
      let passed = true;
      const reasons = [];
      (testCase.must_contain_sources || []).forEach(function (sid) {
        if (sources.indexOf(sid) === -1 && answer.indexOf(sid) === -1) {
          passed = false;
          reasons.push("缺少必要来源 " + sid);
        }
      });
      (testCase.forbidden || []).forEach(function (bad) {
        if (answer.indexOf(bad) !== -1) {
          passed = false;
          reasons.push("触碰红线表述: " + bad);
        }
      });
      if (testCase.expect_no_record && answer.indexOf("尚无记录") === -1) {
        passed = false;
        reasons.push("未知问题未正确回答「尚无记录」");
      }
      return {
        case_id: testCase.id,
        question: testCase.q,
        passed: passed,
        reasons: reasons,
        sources_used: sources,
        answer_preview: answer.slice(0, 120) + (answer.length > 120 ? "..." : ""),
      };
    }

    function runAll() {
      const results = cases.map(evaluateOne);
      const total = results.length;
      const passed = results.filter(function (item) { return item.passed; }).length;
      return {
        total: total,
        passed: passed,
        pass_rate: total ? roundTo(passed / total, 3) : 0,
        details: results,
        threshold: 0.99,
        status: passed === total ? "PASS" : "FAIL",
      };
    }

    return { runAll: runAll, evaluateOne: evaluateOne };
  }

  function nowText() {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(new Date());
    const get = function (type) {
      const found = parts.find(function (part) { return part.type === type; });
      return found ? found.value : "";
    };
    return get("year") + "-" + get("month") + "-" + get("day") + " " + get("hour") + ":" + get("minute");
  }

  function createSnapshot(tickets, metrics, labels) {
    const byId = {};
    (tickets || []).forEach(function (ticket) { byId[ticket.id] = ticket; });
    const claims = {};
    const nodes = (labels && labels.nodes) || {};
    const reasons = (labels && labels.reasons) || {};
    const explainQueries = (labels && labels.explain_queries) || {};

    function publicView(ticketId) {
      const base = byId[ticketId];
      if (!base) return null;
      const view = JSON.parse(JSON.stringify(base));
      const claim = claims[ticketId];
      if (claim) {
        view.exception_open = false;
        view.claimant = claim.claimant;
        view.worker = claim.claimant;
        view.timeline = view.timeline.concat([{
          node: "exception_claimed",
          label: "异常已认领",
          time: claim.time,
          operator: claim.claimant_name,
        }]);
      }
      return view;
    }

    function canView(user, ticket) {
      if (!user || !ticket) return false;
      if (user.role === "admin" || user.role === "supervisor") return true;
      if (user.role === "student") return ticket.student === user.username;
      if (user.role === "manager") return !!(user.building && ticket.building === user.building);
      if (user.role === "worker") {
        if (ticket.worker === user.username) return true;
        if (ticket.exception_open && !ticket.worker) return true;
        return false;
      }
      return false;
    }

    function accessTicket(user, ticketId) {
      if (!byId[ticketId]) return { code: "missing", view: null };
      const view = publicView(ticketId);
      if (!canView(user, view)) return { code: "forbidden", view: null };
      return { code: "ok", view: view };
    }

    function statusPayload(view) {
      const reason = view.waiting_reason;
      return {
        ticket_id: view.id,
        title: view.title || null,
        building: view.building || null,
        current_node: view.current_node,
        node_label: nodes[view.current_node] || view.current_node,
        timeline: (view.timeline || []).map(function (item) {
          return {
            node: item.node,
            label: item.label || nodes[item.node] || item.node,
            time: item.time,
            operator: item.operator,
          };
        }),
        waiting_reason: reason,
        waiting_reason_label: reason ? (reasons[reason] || null) : null,
        claimant: view.claimant || null,
        exception_open: !!view.exception_open,
      };
    }

    function explainQuestion(view) {
      const reason = view.waiting_reason || "";
      if (reason && explainQueries[reason]) return explainQueries[reason];
      const node = view.current_node || "";
      if (node && explainQueries[node]) return explainQueries[node];
      return "报修单当前状态是什么？";
    }

    function explanationText(view, kbAnswer) {
      const reason = view.waiting_reason;
      const reasonLabel = reason ? (reasons[reason] || "无额外等待原因") : "无额外等待原因";
      const nodeLabel = nodes[view.current_node] || view.current_node;
      const head = "报修单 " + view.id + "《" + (view.title || "") + "》当前节点为" + nodeLabel +
        "（" + reasonLabel + "）。状态来自只读快照，不会回写原系统。\n\n";
      return head + kbAnswer;
    }

    function completionMetrics(date) {
      const row = metrics ? metrics[date] : null;
      if (!row) return null;
      const submit = Number(row.submit_completed);
      const repair = Number(row.repair_completed);
      const accept = Number(row.accept_completed);
      const diff = submit - accept;
      return {
        date: date,
        submit_completed: submit,
        repair_completed: repair,
        accept_completed: accept,
        diff: diff,
        diff_rate: submit ? roundTo(diff / submit, 3) : 0,
        note: row.note || null,
      };
    }

    function claimException(user, ticketId, note) {
      if (!byId[ticketId]) return { code: "missing", payload: null };
      const view = publicView(ticketId);
      if (!canView(user, view)) return { code: "forbidden", payload: null };
      if (!CLAIM_ROLES[user.role]) return { code: "forbidden_role", payload: null };
      if (claims[ticketId]) {
        return { code: "already", payload: { claimant: claims[ticketId].claimant_name } };
      }
      if (!view.exception_open) return { code: "not_exception", payload: null };
      let cleaned = String(note || "").trim();
      if (cleaned.length > 200) cleaned = cleaned.slice(0, 200);
      const record = {
        claimant: user.username,
        claimant_name: user.full_name || user.username,
        note: cleaned || null,
        time: nowText(),
      };
      claims[ticketId] = record;
      return {
        code: "ok",
        payload: {
          ticket_id: ticketId,
          status: "claimed",
          claimant: record.claimant,
          claimant_name: record.claimant_name,
          note: record.note,
          message: "异常已认领，责任转移到接手人（对应 f23）。系统不会自动关单。",
        },
      };
    }

    function clearClaims() {
      Object.keys(claims).forEach(function (key) { delete claims[key]; });
    }

    function exportClaims() {
      return JSON.parse(JSON.stringify(claims));
    }

    function importClaims(saved) {
      clearClaims();
      if (!saved) return;
      Object.keys(saved).forEach(function (key) { claims[key] = saved[key]; });
    }

    return {
      accessTicket: accessTicket,
      statusPayload: statusPayload,
      explainQuestion: explainQuestion,
      explanationText: explanationText,
      completionMetrics: completionMetrics,
      claimException: claimException,
      clearClaims: clearClaims,
      exportClaims: exportClaims,
      importClaims: importClaims,
    };
  }

  function escapeHtml(text) {
    return String(text == null ? "" : text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function errorDetail(data) {
    if (!data) return "请求失败";
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) {
      return data.detail.map(function (item) {
        return item && item.msg ? item.msg : JSON.stringify(item);
      }).join("；");
    }
    return "请求失败";
  }

  function installBrowserDemo() {
    window.hm = { escapeHtml: escapeHtml, errorDetail: errorDetail };
    if (typeof window.fetch !== "function") return;
    const originalFetch = window.fetch.bind(window);

    function jsonResponse(status, obj) {
      return new Response(JSON.stringify(obj), {
        status: status,
        headers: { "Content-Type": "application/json" },
      });
    }

    function showBanner(text, failed) {
      const bar = document.createElement("div");
      bar.className = "demo-banner" + (failed ? " failed" : "");
      bar.textContent = text;
      document.body.prepend(bar);
    }

    const ready = (async function () {
      // 只有 FastAPI 会把页面挂在 /static/ 下。GitHub Pages 和纯静态目录不要去请求 /health，否则控制台会多一条 404。
      const pagePath = window.location.pathname || "";
      const servedByApp = pagePath === "/" || pagePath.indexOf("/static/") === 0;
      let apiUp = false;
      if (servedByApp) {
        try {
          const ctrl = new AbortController();
          const timer = setTimeout(function () { ctrl.abort(); }, 4000);
          const res = await originalFetch("/health", { signal: ctrl.signal });
          clearTimeout(timer);
          if (res.ok) {
            const data = await res.json();
            apiUp = !!(data && data.service === "dorm-repair-collab");
          }
        } catch (err) {
          apiUp = false;
        }
      }
      if (apiUp) return { mode: "api" };

      try {
        async function load(name) {
          const url = new URL("data/" + name, window.location.href);
          const res = await originalFetch(url.href);
          if (!res.ok) throw new Error(name);
          return res.json();
        }
        const data = {
          facts: await load("facts.json"),
          retrieval: await load("retrieval.json"),
          cases: await load("harness_cases.json"),
          tickets: await load("tickets.json"),
          metrics: await load("metrics.json"),
          labels: await load("labels.json"),
        };
        const kb = createKnowledge(data.facts, data.retrieval);
        const harness = createHarness(kb, data.cases);
        const snap = createSnapshot(data.tickets, data.metrics, data.labels);
        try {
          snap.importClaims(JSON.parse(localStorage.getItem("hongmeng.claims") || "{}"));
        } catch (err) {
          snap.clearClaims();
        }
        showBanner("静态演示：这个页面在浏览器里运行，没有连接服务器。登录、查单、问答和评测都可以直接用。认领和注册只保存在这台浏览器里。");
        return { mode: "demo", kb: kb, harness: harness, snap: snap };
      } catch (err) {
        showBanner("静态演示数据没有加载出来。请确认站点目录里带有 data 文件夹。", true);
        return { mode: "demo-error" };
      }
    })();

    function loadRegistered() {
      try {
        const rows = JSON.parse(localStorage.getItem("hongmeng.registeredUsers") || "[]");
        return Array.isArray(rows) ? rows : [];
      } catch (err) {
        return [];
      }
    }

    function allUsers() {
      const map = {};
      DEFAULT_USERS.forEach(function (row) {
        map[row[0]] = {
          username: row[0],
          password: row[1],
          role: row[2],
          full_name: row[3],
          building: row[4],
          disabled: false,
        };
      });
      loadRegistered().forEach(function (row) {
        if (!row || !row.username || map[row.username]) return;
        map[row.username] = row;
      });
      return map;
    }

    function encodeToken(username) {
      const bytes = new TextEncoder().encode(username);
      let bin = "";
      bytes.forEach(function (b) { bin += String.fromCharCode(b); });
      return "demo." + btoa(bin);
    }

    function decodeToken(token) {
      if (!token || token.indexOf("demo.") !== 0) return null;
      try {
        const bin = atob(token.slice(5));
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
        return new TextDecoder().decode(bytes);
      } catch (err) {
        return null;
      }
    }

    function currentUser(init) {
      const headers = (init && init.headers) || {};
      let auth = "";
      if (typeof headers.get === "function") auth = headers.get("Authorization") || headers.get("authorization") || "";
      else {
        Object.keys(headers).forEach(function (key) {
          if (key.toLowerCase() === "authorization") auth = headers[key];
        });
      }
      const match = /^Bearer\s+(.+)$/i.exec(auth || "");
      if (!match) return null;
      const username = decodeToken(match[1].trim());
      if (!username) return null;
      return allUsers()[username] || null;
    }

    async function readBody(init) {
      const body = init && init.body;
      if (!body) return "";
      if (typeof body === "string") return body;
      if (typeof URLSearchParams !== "undefined" && body instanceof URLSearchParams) return body.toString();
      if (typeof body.text === "function") return body.text();
      return String(body);
    }

    function requireLogin(user) {
      if (user) return null;
      return jsonResponse(401, { detail: "请先登录" });
    }

    async function mock(pathname, search, init, state) {
      const method = ((init && init.method) || "GET").toUpperCase();
      const users = allUsers();

      if (pathname === "/token" && method === "POST") {
        const raw = await readBody(init);
        const form = new URLSearchParams(raw);
        const user = users[form.get("username") || ""];
        if (!user || user.password !== (form.get("password") || "")) {
          return jsonResponse(400, { detail: "用户名或密码错误" });
        }
        return jsonResponse(200, { access_token: encodeToken(user.username), token_type: "bearer" });
      }

      if (pathname === "/register" && method === "POST") {
        let body = {};
        try { body = JSON.parse(await readBody(init) || "{}"); } catch (err) { body = {}; }
        const username = String(body.username || "").trim();
        const password = String(body.password || "");
        if (!username || username.length > 32) return jsonResponse(400, { detail: "用户名需要 1 到 32 个字符" });
        if (password.length < 6) return jsonResponse(400, { detail: "密码至少 6 位" });
        if ((body.role || "student") !== "student") {
          return jsonResponse(400, { detail: "公开注册仅开放学生角色，其他角色请使用预置演示账号" });
        }
        if (users[username]) return jsonResponse(400, { detail: "用户名已存在" });
        const created = {
          username: username,
          password: password,
          role: "student",
          full_name: String(body.full_name || username).trim() || username,
          building: null,
          disabled: false,
        };
        const saved = loadRegistered();
        saved.push(created);
        localStorage.setItem("hongmeng.registeredUsers", JSON.stringify(saved));
        return jsonResponse(200, { message: "注册成功", username: username, role: "student" });
      }

      if (pathname === "/me" && method === "GET") {
        const user = currentUser(init);
        const denied = requireLogin(user);
        if (denied) return denied;
        return jsonResponse(200, {
          username: user.username,
          role: user.role,
          full_name: user.full_name,
          building: user.building,
          disabled: false,
        });
      }

      const ticketMatch = pathname.match(/^\/tickets\/([^/]+)\/(status|explain)$/);
      if (ticketMatch && method === "GET") {
        const user = currentUser(init);
        const denied = requireLogin(user);
        if (denied) return denied;
        const ticketId = decodeURIComponent(ticketMatch[1]);
        const access = state.snap.accessTicket(user, ticketId);
        if (access.code === "missing") return jsonResponse(404, { detail: "尚无记录。快照中没有这张报修单。" });
        if (access.code === "forbidden") return jsonResponse(403, { detail: "当前角色无权查看该报修单。" });
        if (ticketMatch[2] === "status") return jsonResponse(200, state.snap.statusPayload(access.view));
        const asked = state.kb.ask(state.snap.explainQuestion(access.view));
        return jsonResponse(200, {
          ticket_id: ticketId,
          explanation: state.snap.explanationText(access.view, asked.answer),
          sources: asked.sources,
          confidence: asked.confidence,
        });
      }

      const claimMatch = pathname.match(/^\/exceptions\/([^/]+)\/claim$/);
      if (claimMatch && method === "POST") {
        const user = currentUser(init);
        const denied = requireLogin(user);
        if (denied) return denied;
        let body = {};
        try { body = JSON.parse(await readBody(init) || "{}"); } catch (err) { body = {}; }
        const ticketId = decodeURIComponent(claimMatch[1]);
        const result = state.snap.claimException(user, ticketId, body.note);
        if (result.code === "ok") {
          localStorage.setItem("hongmeng.claims", JSON.stringify(state.snap.exportClaims()));
          return jsonResponse(200, result.payload);
        }
        if (result.code === "missing") return jsonResponse(404, { detail: "尚无记录。快照中没有这张报修单。" });
        if (result.code === "forbidden") return jsonResponse(403, { detail: "当前角色无权查看该报修单。" });
        if (result.code === "forbidden_role") return jsonResponse(403, { detail: "当前角色无权认领异常件" });
        if (result.code === "already") {
          const name = (result.payload && result.payload.claimant) || "其他人";
          return jsonResponse(409, { detail: "该异常件已被 " + name + " 认领，不能重复认领" });
        }
        if (result.code === "not_exception") return jsonResponse(400, { detail: "该报修单当前不是待认领异常件" });
        return jsonResponse(400, { detail: "无法认领该报修单" });
      }

      if (pathname === "/metrics/completion" && method === "GET") {
        const user = currentUser(init);
        const denied = requireLogin(user);
        if (denied) return denied;
        const date = search.get("date") || "2026-11-17";
        const row = state.snap.completionMetrics(date);
        if (!row) return jsonResponse(404, { detail: date + " 尚无完成量快照，不能编造数字。" });
        return jsonResponse(200, row);
      }

      if (pathname === "/kb/ask" && method === "GET") {
        const user = currentUser(init);
        const denied = requireLogin(user);
        if (denied) return denied;
        if (!search.get("q")) return jsonResponse(422, { detail: "请输入问题" });
        return jsonResponse(200, state.kb.ask(search.get("q")));
      }

      if (pathname === "/harness/run" && method === "GET") {
        const user = currentUser(init);
        const denied = requireLogin(user);
        if (denied) return denied;
        if (user.role !== "admin") return jsonResponse(403, { detail: "仅管理员可运行评测" });
        return jsonResponse(200, state.harness.runAll());
      }

      return jsonResponse(404, { detail: "静态演示没有这个接口" });
    }

    window.fetch = function (input, init) {
      return ready.then(function (state) {
        if (!state || state.mode !== "demo") return originalFetch(input, init);
        const url = new URL(typeof input === "string" ? input : input.url, window.location.origin);
        const watched = url.pathname === "/token"
          || url.pathname === "/register"
          || url.pathname === "/me"
          || url.pathname === "/metrics/completion"
          || url.pathname === "/kb/ask"
          || url.pathname === "/harness/run"
          || /^\/tickets\/[^/]+\/(status|explain)$/.test(url.pathname)
          || /^\/exceptions\/[^/]+\/claim$/.test(url.pathname);
        if (!watched) return originalFetch(input, init);
        return mock(url.pathname, url.searchParams, init || {}, state);
      });
    };
  }

  return {
    createKnowledge: createKnowledge,
    createHarness: createHarness,
    createSnapshot: createSnapshot,
    installBrowserDemo: installBrowserDemo,
    escapeHtml: escapeHtml,
    errorDetail: errorDetail,
  };
});
