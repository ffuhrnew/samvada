<script setup>
import { computed, onMounted, onUnmounted, ref } from "vue";
import { state, start, setToken } from "./api.js";
import Conversations from "./components/Conversations.vue";
import Network from "./components/Network.vue";
import Settings from "./components/Settings.vue";
import PluginPage from "./components/PluginPage.vue";

const hash = ref(location.hash || "#/conv");
const onHash = () => { hash.value = location.hash || "#/conv"; };
const token = ref("");

onMounted(() => { window.addEventListener("hashchange", onHash); start(); });
onUnmounted(() => window.removeEventListener("hashchange", onHash));

const parts = computed(() => hash.value.replace(/^#\//, "").split("/"));
const view = computed(() => parts.value[0] || "conv");
const pluginKey = computed(() => (view.value === "p" ? parts.value.slice(1).join("/") : ""));

const ICONS = {
  conv: "M20.25 8.511c.884.284 1.5 1.128 1.5 2.097v4.286c0 1.136-.847 2.1-1.98 2.193-.34.027-.68.052-1.02.072v3.091l-3-3c-1.354 0-2.694-.055-4.02-.163a2.115 2.115 0 0 1-.825-.242m9.345-8.334a2.126 2.126 0 0 0-.476-.095 48.64 48.64 0 0 0-8.048 0c-1.131.094-1.976 1.057-1.976 2.192v4.286c0 .837.46 1.58 1.155 1.951m9.345-8.334V6.637c0-1.621-1.152-3.026-2.76-3.235A48.455 48.455 0 0 0 11.25 3c-2.115 0-4.198.137-6.24.402-1.608.209-2.76 1.614-2.76 3.235v6.226c0 1.621 1.152 3.026 2.76 3.235.577.075 1.157.14 1.74.194V21l4.155-4.155",
  net: "M12 21a9.004 9.004 0 0 0 8.716-6.747M12 21a9.004 9.004 0 0 1-8.716-6.747M12 21c2.485 0 4.5-4.03 4.5-9S14.485 3 12 3m0 18c-2.485 0-4.5-4.03-4.5-9S9.515 3 12 3m0 0a8.997 8.997 0 0 1 7.843 4.582M12 3a8.997 8.997 0 0 0-7.843 4.582m15.686 0A11.953 11.953 0 0 1 12 10.5c-2.998 0-5.74-1.1-7.843-2.918m15.686 0A8.959 8.959 0 0 1 21 12c0 .778-.099 1.533-.284 2.253m0 0A17.919 17.919 0 0 1 12 16.5c-3.162 0-6.133-.815-8.716-2.247m0 0A9.015 9.015 0 0 1 3 12c0-1.605.42-3.113 1.157-4.418",
  cfg: "M9.594 3.94c.09-.542.56-.94 1.11-.94h2.593c.55 0 1.02.398 1.11.94l.213 1.281c.063.374.313.686.645.87.074.04.147.083.22.127.325.196.72.257 1.075.124l1.217-.456a1.125 1.125 0 0 1 1.37.49l1.296 2.247a1.125 1.125 0 0 1-.26 1.431l-1.003.827c-.293.241-.438.613-.43.992a7.723 7.723 0 0 1 0 .255c-.008.378.137.75.43.991l1.004.827c.424.35.534.955.26 1.43l-1.298 2.247a1.125 1.125 0 0 1-1.369.491l-1.217-.456c-.355-.133-.75-.072-1.076.124a6.47 6.47 0 0 1-.22.128c-.331.183-.581.495-.644.869l-.213 1.281c-.09.543-.56.94-1.11.94h-2.594c-.55 0-1.019-.398-1.11-.94l-.213-1.281c-.062-.374-.312-.686-.644-.87a6.52 6.52 0 0 1-.22-.127c-.325-.196-.72-.257-1.076-.124l-1.217.456a1.125 1.125 0 0 1-1.369-.49l-1.297-2.247a1.125 1.125 0 0 1 .26-1.431l1.004-.827c.292-.24.437-.613.43-.991a6.932 6.932 0 0 1 0-.255c.007-.38-.138-.751-.43-.992l-1.004-.827a1.125 1.125 0 0 1-.26-1.43l1.297-2.247a1.125 1.125 0 0 1 1.37-.491l1.216.456c.356.133.751.072 1.076-.124.072-.044.146-.086.22-.128.332-.183.582-.495.644-.869l.214-1.28ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
  puzzle: "M14.25 6.087c0-.355.186-.676.401-.959.221-.29.349-.634.349-1.003 0-1.036-1.007-1.875-2.25-1.875s-2.25.84-2.25 1.875c0 .369.128.713.349 1.003.215.283.401.604.401.959v0a.64.64 0 0 1-.657.643 48.39 48.39 0 0 1-4.163-.3c.186 1.613.293 3.25.315 4.907a.656.656 0 0 1-.658.663v0c-.355 0-.676-.186-.959-.401a1.647 1.647 0 0 0-1.003-.349c-1.036 0-1.875 1.007-1.875 2.25s.84 2.25 1.875 2.25c.369 0 .713-.128 1.003-.349.283-.215.604-.401.959-.401v0c.31 0 .555.26.532.57a48.039 48.039 0 0 1-.642 5.056c1.518.19 3.058.309 4.616.354a.64.64 0 0 0 .657-.643v0c0-.355-.186-.676-.401-.959a1.647 1.647 0 0 1-.349-1.003c0-1.035 1.008-1.875 2.25-1.875 1.243 0 2.25.84 2.25 1.875 0 .369-.128.713-.349 1.003-.215.283-.401.604-.401.959v0c0 .333.277.599.61.58a48.1 48.1 0 0 0 5.427-.63 48.05 48.05 0 0 0 .582-4.717.532.532 0 0 0-.533-.57v0c-.355 0-.676.186-.959.401-.29.221-.634.349-1.003.349-1.035 0-1.875-1.007-1.875-2.25s.84-2.25 1.875-2.25c.37 0 .713.128 1.003.349.283.215.604.401.959.401v0a.656.656 0 0 0 .658-.663 48.422 48.422 0 0 0-.37-5.36c-1.886.342-3.81.574-5.766.689a.578.578 0 0 1-.61-.58v0Z",
};
const unread = computed(() => state.convs.reduce((n, c) => n + (c.unread || 0), 0));
</script>

<template>
  <div class="app">
    <header class="top">
      <div>
        <div class="brand">samvada</div>
        <div class="sub" v-if="state.status">{{ state.status.display_name }} · <span class="mono">{{ state.status.address }}</span></div>
      </div>
      <div class="status" :class="{ on: state.connected }" :title="state.connected ? 'connected' : 'not connected'"></div>
    </header>

    <div class="body">
      <nav class="side">
        <a href="#/conv" :class="{ active: view === 'conv' }">
          <svg viewBox="0 0 24 24"><path :d="ICONS.conv" /></svg><span>Messages</span><b v-if="unread" class="badge">{{ unread }}</b>
        </a>
        <a href="#/net" :class="{ active: view === 'net' }"><svg viewBox="0 0 24 24"><path :d="ICONS.net" /></svg><span>Network</span></a>
        <a v-for="s in state.sidebar" :key="s.plugin + s.path" :href="'#/p/' + s.plugin + '/' + s.path.replace(/^\//, '')"
           :class="{ active: view === 'p' && pluginKey === s.plugin + '/' + s.path.replace(/^\//, '') }">
          <svg viewBox="0 0 24 24"><path :d="ICONS.puzzle" /></svg><span>{{ s.title }}</span>
        </a>
        <a href="#/cfg" :class="{ active: view === 'cfg' }"><svg viewBox="0 0 24 24"><path :d="ICONS.cfg" /></svg><span>Settings</span></a>
      </nav>

      <main class="main">
        <form v-if="state.needToken" class="card token" @submit.prevent="setToken(token)">
          <h2>Access token</h2>
          <p>This core needs a token (<code>--token</code>).</p>
          <input v-model="token" type="password" autofocus placeholder="Token" />
          <button class="primary">Connect</button>
        </form>
        <template v-else>
          <Conversations v-if="view === 'conv'" :peer-from-url="parts[1]" />
          <Network v-else-if="view === 'net'" />
          <Settings v-else-if="view === 'cfg'" />
          <PluginPage v-else-if="view === 'p'" :key="pluginKey" :plugin="parts[1]" :path="'/' + parts.slice(2).join('/')" />
        </template>
      </main>
    </div>
    <div v-if="state.toast" class="toast" @click="state.toast = ''">{{ state.toast }}</div>
  </div>
</template>
