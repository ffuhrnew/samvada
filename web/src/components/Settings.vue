<script setup>
import { onMounted, ref, watch } from "vue";
import { state, loadSettings, loadPlugins, saveSettings, announceNow, syncPropagation, setPlugin } from "../api.js";

const name = ref("");
const interval = ref(0);
onMounted(async () => { await Promise.all([loadSettings(), loadPlugins()]); });
watch(() => state.settings, (s) => { if (s) { name.value = s.display_name; interval.value = s.announce_interval_minutes; } }, { immediate: true });
</script>

<template>
  <section class="page">
    <h1>Settings</h1>
    <div class="card" v-if="state.status">
      <h2>Identity</h2>
      <dl>
        <dt>LXMF address</dt><dd class="mono">{{ state.status.address }}</dd>
        <dt>Identity</dt><dd class="mono">{{ state.status.identity_hash }}</dd>
        <dt>Announce</dt><dd>{{ state.status.announce_ready ? "ready" : "computing proof-of-work, the first announce follows" }}</dd>
      </dl>
      <label>Display name <input v-model="name" /></label>
      <label>Announce interval in minutes (0 = only manually) <input v-model.number="interval" type="number" min="0" max="1440" /></label>
      <div class="row">
        <button class="primary" @click="saveSettings(name, interval)">Save</button>
        <button @click="announceNow">Announce now</button>
      </div>
    </div>
    <div class="card" v-if="state.propagation">
      <h2>Propagation node</h2>
      <p>Preferred node: <span class="mono">{{ state.propagation.node || "none" }}</span></p>
      <button @click="syncPropagation">Sync messages</button>
    </div>
    <div class="card">
      <h2>Plugins</h2>
      <p class="hint">Plugins run with the rights of samvada. Enable only ones you trust. Changes apply at once.</p>
      <p v-for="e in state.pluginErrors" :key="e" class="error">{{ e }}</p>
      <label v-for="p in state.plugins" :key="p.name" class="plugin">
        <input type="checkbox" :checked="p.enabled" @change="setPlugin(p.name, $event.target.checked)" />
        <span><b>{{ p.title }}</b> <span class="small">{{ p.version }}</span><br /><span class="small">{{ p.description }}</span>
          <span v-if="p.permissions && p.permissions.length" class="small"><br />asks for: {{ p.permissions.join(", ") }}</span></span>
      </label>
      <p v-if="!state.plugins.length" class="empty">No plugins found.</p>
    </div>
  </section>
</template>
