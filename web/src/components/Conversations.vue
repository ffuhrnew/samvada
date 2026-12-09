<script setup>
import { onMounted, ref, watch, nextTick } from "vue";
import { state, openPeer, sendMessage, deleteConversation, renameContact, nameOf, shortHash } from "../api.js";

const props = defineProps({ peerFromUrl: String });
const text = ref("");
const newPeer = ref("");
const log = ref(null);

const isHash = (h) => /^[0-9a-f]{32}$/.test(h);
function select(peer) { location.hash = "#/conv/" + peer; }

onMounted(() => { if (props.peerFromUrl) openPeer(props.peerFromUrl); });
watch(() => props.peerFromUrl, (p) => { if (p) openPeer(p); else state.peer = null; });
watch(() => state.messages, async () => { await nextTick(); if (log.value) log.value.scrollTop = log.value.scrollHeight; });

async function send() {
  const t = text.value.trim();
  if (!t || !state.peer) return;
  if (await sendMessage(state.peer, t)) text.value = "";
}
function startNew() {
  const h = newPeer.value.trim().toLowerCase().replace(/[<>]/g, "");
  if (!isHash(h)) { alert("An address has 32 hexadecimal characters."); return; }
  newPeer.value = ""; select(h);
}
function rename() {
  const n = prompt("Name for this peer", nameOf(state.peer) === shortHash(state.peer) ? "" : nameOf(state.peer));
  if (n !== null) renameContact(state.peer, n.trim());
}
async function remove() {
  if (confirm("Delete this conversation?")) { await deleteConversation(state.peer); location.hash = "#/conv"; }
}
const when = (t) => new Date(t * 1000).toLocaleString([], { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const mark = (s) => ({ delivered: "✓", failed: "✗", rejected: "✗", cancelled: "✗" }[s] || "…");
</script>

<template>
  <div class="split" :class="{ chosen: state.peer }">
    <section class="list">
      <form class="newrow" @submit.prevent="startNew">
        <input v-model="newPeer" placeholder="New: address (32 hex)" />
        <button>+</button>
      </form>
      <ul>
        <li v-for="c in state.convs" :key="c.peer" :class="{ active: c.peer === state.peer }" @click="select(c.peer)">
          <div class="name">{{ c.name || shortHash(c.peer) }} <b v-if="c.unread" class="badge">{{ c.unread }}</b></div>
          <div class="preview">{{ c.last_content }}</div>
        </li>
        <li v-if="!state.convs.length" class="empty">No conversations yet.</li>
      </ul>
    </section>
    <section class="chat">
      <template v-if="state.peer">
        <div class="chathead">
          <a class="back" href="#/conv">←</a>
          <div><div class="name">{{ nameOf(state.peer) }}</div><div class="mono small">{{ state.peer }}</div></div>
          <div class="grow"></div>
          <button @click="rename">Rename</button>
          <button @click="remove">Delete</button>
        </div>
        <div class="msgs" ref="log">
          <div v-for="m in state.messages" :key="m.hash" class="msg" :class="m.direction">
            <div v-if="m.title" class="title">{{ m.title }}</div>
            <div class="content">{{ m.content }}</div>
            <div class="meta">{{ when(m.timestamp) }} <span v-if="m.direction === 'out'" :class="'st-' + m.state">{{ mark(m.state) }}</span></div>
          </div>
        </div>
        <form class="compose" @submit.prevent="send">
          <input v-model="text" placeholder="Message" autofocus />
          <button class="primary">Send</button>
        </form>
      </template>
      <div v-else class="empty center">Select a conversation or enter an address.</div>
    </section>
  </div>
</template>
