<script setup>
import { onMounted, onUnmounted, ref, watch } from "vue";
import { state, loadAnnounces, listeners, saveContact, setPropagation } from "../api.js";

const aspect = ref("");
const q = ref("");
const kinds = { "lxmf.delivery": "peer", "nomadnetwork.node": "node", "lxmf.propagation": "propagation" };
const load = () => loadAnnounces(aspect.value, q.value).catch(() => {});
const onEvent = (name) => { if (name === "announces.changed") load(); };

onMounted(() => { load(); listeners.add(onEvent); });
onUnmounted(() => listeners.delete(onEvent));
watch(aspect, load);

function ago(t) {
  const d = Math.max(0, Math.floor(Date.now() / 1000 - t));
  return d < 60 ? d + "s" : d < 3600 ? Math.floor(d / 60) + "m" : d < 86400 ? Math.floor(d / 3600) + "h" : Math.floor(d / 86400) + "d";
}
function open(a) {
  if (a.aspect === "lxmf.delivery") location.hash = "#/conv/" + a.destination_hash;
  else if (a.aspect === "lxmf.propagation") setPropagation(a.destination_hash);
  else alert("Page: " + a.destination_hash + ":/page/index.mu\n(the NomadNet page browser follows in M3)");
}
const act = (a) => ({ "lxmf.delivery": "Message", "lxmf.propagation": "Use as propagation node" }[a.aspect] || "Open page");
</script>

<template>
  <section class="page">
    <h1>Network</h1>
    <div class="toolbar">
      <select v-model="aspect">
        <option value="">All</option>
        <option value="lxmf.delivery">Peers</option>
        <option value="nomadnetwork.node">Nodes</option>
        <option value="lxmf.propagation">Propagation nodes</option>
      </select>
      <input v-model="q" placeholder="Search name or hash" @keyup.enter="load" />
      <button @click="load">Search</button>
    </div>
    <div class="tablewrap">
      <table>
        <thead><tr><th>Name</th><th>Kind</th><th>Hash</th><th>Hops</th><th>Seen</th><th></th></tr></thead>
        <tbody>
          <tr v-for="a in state.announces" :key="a.destination_hash">
            <td>{{ a.display_name || "—" }}</td><td>{{ kinds[a.aspect] || a.aspect }}</td>
            <td class="mono small">{{ a.destination_hash }}</td><td>{{ a.hops ?? "" }}</td><td>{{ ago(a.last_seen) }}</td>
            <td class="actions"><button @click="open(a)">{{ act(a) }}</button><button @click="saveContact(a.destination_hash, a.display_name)">Save</button></td>
          </tr>
          <tr v-if="!state.announces.length"><td colspan="6" class="empty">Nothing heard yet.</td></tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
