// API client and shared state of the web UI.
import { reactive } from "vue";

export const state = reactive({
  status: null, settings: null, propagation: null,
  convs: [], peer: null, messages: [],
  announces: [], plugins: [], sidebar: [], pluginErrors: [],
  needToken: false, connected: false, toast: "",
});

let token = "";
try { token = sessionStorage.getItem("samvada_token") || ""; } catch (e) { /* private mode */ }

export function setToken(t) {
  token = t.trim();
  try { sessionStorage.setItem("samvada_token", token); } catch (e) { /* ignore */ }
  state.needToken = false;
  start();
}

export function toast(text, ms = 5000) {
  state.toast = text;
  setTimeout(() => { if (state.toast === text) state.toast = ""; }, ms);
}

export class ApiError extends Error {
  constructor(status, code, detail) { super(detail || code); this.status = status; this.code = code; }
}

async function call(method, path, body, query) {
  const url = new URL(path, location.origin);
  for (const [k, v] of Object.entries(query || {})) if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  let data = {};
  try { data = await r.json(); } catch (e) { /* empty body */ }
  if (r.status === 401) state.needToken = true;
  if (!r.ok) throw new ApiError(r.status, data.error || r.statusText, data.detail || "");
  return data;
}

const fail = (e) => toast(e.message || String(e));
const short = (h) => (h ? h.slice(0, 8) + "…" + h.slice(-4) : "");
export const shortHash = short;
export const nameOf = (peer) => (state.convs.find((c) => c.peer === peer) || {}).name || short(peer);

// -- loading -----------------------------------------------------------------
export async function loadStatus() { state.status = await call("GET", "/api/v1/status"); }
export async function loadConvs() { state.convs = await call("GET", "/api/v1/conversations"); }
export async function loadAnnounces(aspect, q) { state.announces = await call("GET", "/api/v1/announces", undefined, { aspect, q, limit: 300 }); }
export async function loadSettings() {
  state.settings = await call("GET", "/api/v1/settings");
  state.propagation = await call("GET", "/api/v1/propagation");
}
export async function loadPlugins() {
  const d = await call("GET", "/api/v1/plugins");
  state.plugins = d.plugins; state.sidebar = d.sidebar; state.pluginErrors = d.errors || [];
}
export async function openPeer(peer) {
  state.peer = peer;
  state.messages = peer ? await call("GET", `/api/v1/conversations/${peer}/messages`, undefined, { limit: 200 }) : [];
  if (peer) { await call("POST", `/api/v1/conversations/${peer}/read`, {}); await loadConvs(); }
}

// -- actions ------------------------------------------------------------------
export async function sendMessage(peer, content) {
  try { await call("POST", `/api/v1/conversations/${peer}/messages`, { content }); }
  catch (e) { fail(e); return false; }
  await openPeer(peer); await loadConvs();
  return true;
}
export async function deleteConversation(peer) {
  await call("DELETE", `/api/v1/conversations/${peer}`);
  if (state.peer === peer) { state.peer = null; state.messages = []; }
  await loadConvs();
}
export const renameContact = (peer, name) => call("PUT", `/api/v1/directory/${peer}`, { name: name || null, favourite: false }).then(loadConvs).catch(fail);
export const saveContact = (peer, name) => call("PUT", `/api/v1/directory/${peer}`, { name: name || null, favourite: true }).then(() => toast("Saved to directory")).catch(fail);
export const saveSettings = (display_name, announce_interval_minutes) =>
  call("PATCH", "/api/v1/settings", { display_name, announce_interval_minutes }).then(() => { toast("Saved"); return Promise.all([loadSettings(), loadStatus()]); }).catch(fail);
export const announceNow = () => call("POST", "/api/v1/announce", {}).then(() => toast("Announce sent")).catch(fail);
export const syncPropagation = () => call("POST", "/api/v1/propagation/sync", {}).then(() => toast("Sync started")).catch(fail);
export const setPropagation = (node) => call("PUT", "/api/v1/propagation", { node }).then(() => { toast("Propagation node set"); return loadSettings(); }).catch(fail);
export const setPlugin = (name, on) =>
  call("POST", `/api/v1/plugins/${name}/${on ? "enable" : "disable"}`, {}).then(loadPlugins).catch(fail);
export const pluginPage = (name, path) => call("GET", `/api/v1/plugins/${name}/page`, undefined, { path });
export const pluginAction = (name, action, values) => call("POST", `/api/v1/plugins/${name}/actions/${action}`, values);

// -- live events -----------------------------------------------------------------
let ws = null;
let timer = null;
export const listeners = new Set();   // views can subscribe to ("event", data)

function connect() {
  clearTimeout(timer);
  const url = (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws" + (token ? "?token=" + encodeURIComponent(token) : "");
  ws = new WebSocket(url);
  ws.onopen = () => { state.connected = true; };
  ws.onmessage = (m) => {
    let b; try { b = JSON.parse(m.data); } catch (e) { return; }
    onEvent(b.event, b.data || {});
    listeners.forEach((fn) => fn(b.event, b.data || {}));
  };
  ws.onclose = () => { state.connected = false; timer = setTimeout(connect, 3000); };
}

let annTimer = null;
async function onEvent(name, data) {
  if (name === "lxmf.received" || name === "lxmf.state") {
    await loadConvs();
    if (state.peer && data.peer === state.peer) await openPeer(state.peer);
    else if (name === "lxmf.received") toast("New message from " + nameOf(data.peer));
  } else if (name === "announce.received") {
    clearTimeout(annTimer);
    annTimer = setTimeout(() => listeners.forEach((fn) => fn("announces.changed", {})), 1500);
  }
}

export async function start() {
  try {
    await loadStatus();
    await Promise.all([loadConvs(), loadSettings(), loadPlugins()]);
  } catch (e) { if (!state.needToken) fail(e); }
  if (ws) ws.close();
  connect();
}
