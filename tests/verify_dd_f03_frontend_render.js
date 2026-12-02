#!/usr/bin/env node
/*
 * drydock-03 · 前端渲染链路核验（无浏览器环境的最小 DOM 桩）
 *
 * 真实加载 frontend/js/common.js 与三个 03 页面 JS（vm 上下文），
 * fetch 桩返回 tests/verify_dd_f03_closure.py 导出的同库 API 夹具
 * (_dd_f03_frontend_fixtures.json)，触发 DOMContentLoaded 后递归收集
 * 渲染表格文本，断言「浙甬运7」与闸态确实上屏到 03 切口表。
 *
 * 用法：node tests/verify_dd_f03_frontend_render.js [fixtures.json]
 * 退出码非 0 即渲染链路核验失败。
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");
const fixturePath = process.argv[2] || path.join(ROOT, "_dd_f03_frontend_fixtures.json");
const fixtures = JSON.parse(fs.readFileSync(fixturePath, "utf8"));
const routes = fixtures.routes || fixtures;

const failures = [];
function assert(cond, msg) {
  console.log(`[${cond ? "PASS" : "FAIL"}] ${msg}`);
  if (!cond) failures.push(msg);
}

function makeNode(tag) {
  const node = {
    tagName: String(tag || "DIV").toUpperCase(),
    nodeType: 1,
    id: "",
    className: "",
    name: "",
    type: "",
    value: "",
    title: "",
    textContent: "",
    dataset: {},
    children: [],
    attributes: {},
    _listeners: {},
    classList: {
      _set: new Set(),
      add(c) { this._set.add(c); },
      remove(c) { this._set.delete(c); },
      contains(c) { return this._set.has(c); },
    },
    appendChild(child) { this.children.push(child); return child; },
    removeChild(child) {
      const i = this.children.indexOf(child);
      if (i >= 0) this.children.splice(i, 1);
      return child;
    },
    addEventListener(ev, cb) { (this._listeners[ev] ||= []).push(cb); },
    removeEventListener() {},
    setAttribute(k, v) { this.attributes[k] = String(v); if (k === "id") this.id = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null; },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    focus() {},
    click() {},
  };
  Object.defineProperty(node, "innerHTML", {
    get() { return node._innerHTML || ""; },
    set(v) { node._innerHTML = String(v); if (v === "") node.children = []; },
    configurable: true,
  });
  return node;
}

function collectText(node) {
  if (!node) return "";
  let out = typeof node.textContent === "string" ? node.textContent : "";
  for (const child of node.children) out += "\n" + collectText(child);
  return out;
}

function createEnv(pagePath) {
  const byId = new Map();
  const doc = {
    _listeners: {},
    addEventListener(ev, cb) { (this._listeners[ev] ||= []).push(cb); },
    createElement(tag) { return makeNode(tag); },
    getElementById(id) {
      if (!byId.has(id)) {
        const n = makeNode("DIV");
        n.id = id;
        byId.set(id, n);
      }
      return byId.get(id);
    },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    body: makeNode("BODY"),
  };

  function fetchStub(url) {
    const key = String(url).split("?")[0];
    if (key === "/session-info") {
      return Promise.resolve({
        ok: true, status: 200,
        text: () => Promise.resolve("当前：dispatcher（调度写库）审计：dispatcher"),
        json: () => Promise.resolve({}),
      });
    }
    const data = routes[key];
    if (data === undefined) return Promise.reject(new Error(`DOM 桩遇到未桩接的 fetch: ${key}`));
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(data) });
  }

  const sandbox = {
    console,
    fetch: fetchStub,
    document: doc,
    location: { pathname: pagePath, href: `http://localhost:12920${pagePath}`, search: "", hash: "", replace() {} },
    URL,
    Promise,
    JSON,
    Math,
    Date,
    Set,
    Map,
    Array,
    Object,
    String,
    Number,
    Boolean,
    Error,
    setTimeout() { return 0; }, // flash 自动隐藏定时器在渲染核验中无需触发
    clearTimeout() {},
    setInterval() { return 0; },
    clearInterval() {},
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  return { sandbox, doc, byId };
}

async function flushMicrotasks(ms = 80) {
  await new Promise((r) => setTimeout(r, ms));
}

async function renderPage(spec) {
  console.log(`\n========== 渲染核验：${spec.label} (${spec.pagePath}) ==========`);
  const env = createEnv(spec.pagePath);
  const errors = [];
  const onRej = (err) => errors.push(`unhandledRejection: ${err && err.stack || err}`);
  process.on("unhandledRejection", onRej);
  try {
    vm.runInContext(fs.readFileSync(path.join(ROOT, "frontend/js/common.js"), "utf8"), env.sandbox, { filename: "common.js" });
    vm.runInContext(fs.readFileSync(path.join(ROOT, spec.js), "utf8"), env.sandbox, { filename: spec.js });
    const domReady = env.doc._listeners["DOMContentLoaded"] || [];
    assert(domReady.length >= 1, "页面注册了 DOMContentLoaded 渲染入口");
    domReady.forEach((cb) => cb());
    await flushMicrotasks();
  } catch (err) {
    errors.push(`脚本执行异常: ${err && err.stack || err}`);
  } finally {
    process.removeListener("unhandledRejection", onRej);
  }

  assert(errors.length === 0, `页面脚本无异常${errors.length ? " -> " + errors.join(" | ") : ""}`);

  for (const target of spec.targets) {
    const host = env.byId.get(target.id);
    const text = collectText(host);
    console.log(`--- 表 ${target.id} 渲染文本（截断）---\n${text.split("\n").filter((l) => l.trim()).slice(0, 12).join("\n")}`);
    for (const needle of target.needles) {
      assert(text.includes(needle), `${spec.label} · ${target.id} 上屏含「${needle}」`);
    }
    if (target.absent) {
      for (const needle of target.absent) {
        assert(!text.includes(needle), `${spec.label} · ${target.id} 不得含「${needle}」（读口不并轨）`);
      }
    }
  }
}

(async () => {
  const ship3 = "浙甬运7";
  await renderPage({
    label: "1_进坞申请",
    pagePath: "/dock-intake",
    js: "frontend/js/pages/dock_intake.js",
    targets: [
      {
        id: "unberthed-table",
        needles: [ship3, "恒岳粮运", "远航十八", "未排坞禁测厚", "测厚闸"],
      },
      {
        id: "data-table",
        needles: ["申请号", "船名", "计划坞位"],
      },
    ],
  });
  await renderPage({
    label: "2_船体测厚",
    pagePath: "/hull-thickness",
    js: "frontend/js/pages/hull_thickness.js",
    targets: [
      {
        id: "unmeasurable-table",
        needles: [ship3, "D-BOT-03", "未排坞禁测厚", "占用边三键核验未命中"],
      },
      {
        id: "data-table",
        needles: ["海岚号", "B-PORT-14"],
        absent: [ship3, "D-BOT-03"], // 正式读集合不得并入偷写影
      },
    ],
  });
  await renderPage({
    label: "3_船名册",
    pagePath: "/ships",
    js: "frontend/js/pages/ships.js",
    targets: [
      {
        id: "unberthed-table",
        needles: [ship3, "未排坞禁测厚", "闸态"],
      },
      {
        id: "data-table",
        needles: ["测厚闸", ship3, "未排坞禁测厚", "海岚号", "已排坞可测厚"],
      },
    ],
  });

  console.log("\n===== 前端渲染链路核验汇总 =====");
  if (failures.length) {
    console.log(`RENDER_FAIL=${failures.length}`);
    process.exit(1);
  }
  console.log("RENDER_ALL_PASS=true（浙甬运7 在进坞页/测厚页/船名册 03 切口表均真实渲染上屏）");
  process.exit(0);
})().catch((err) => {
  console.error("HARNESS_FATAL", err);
  process.exit(2);
});
