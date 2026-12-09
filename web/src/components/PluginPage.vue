<script setup>
import { onMounted, reactive, ref } from "vue";
import { pluginPage, pluginAction, toast } from "../api.js";
import Micron from "./Micron.vue";

const props = defineProps({ plugin: String, path: String });
const page = ref(null);
const forms = reactive({});

function adopt(p) {
  page.value = p;
  (p.children || []).forEach((n, i) => {
    if (n.type === "form") forms[i] = Object.fromEntries((n.fields || []).map((f) => [f.name, f.kind === "checkbox" ? false : ""]));
  });
}
async function load() {
  try { adopt(await pluginPage(props.plugin, props.path)); }
  catch (e) { page.value = { title: props.plugin, children: [{ type: "text", text: "Cannot load page: " + e.message }] }; }
}
async function submit(i, node) {
  const values = { ...forms[i] };
  for (const f of node.fields || []) if (f.kind === "number" && values[f.name] !== "") values[f.name] = Number(values[f.name]);
  try {
    const r = await pluginAction(props.plugin, node.action, values);
    if (r.page) adopt(r.page); else await load();
  } catch (e) { toast(e.message); }
}
onMounted(load);
</script>

<template>
  <section class="page" v-if="page">
    <h1>{{ page.title }}</h1>
    <template v-for="(n, i) in page.children" :key="i">
      <h2 v-if="n.type === 'heading'">{{ n.text }}</h2>
      <p v-else-if="n.type === 'text'" class="pre">{{ n.text }}</p>
      <Micron v-else-if="n.type === 'micron'" :source="n.source" />
      <div v-else-if="n.type === 'table'" class="tablewrap">
        <table>
          <thead><tr><th v-for="c in n.columns" :key="c">{{ c }}</th></tr></thead>
          <tbody><tr v-for="(row, r) in n.rows" :key="r"><td v-for="(c, k) in row" :key="k">{{ c }}</td></tr></tbody>
        </table>
      </div>
      <form v-else-if="n.type === 'form'" class="card" @submit.prevent="submit(i, n)">
        <label v-for="f in n.fields" :key="f.name" :class="{ check: f.kind === 'checkbox' }">
          <template v-if="f.kind === 'checkbox'"><input type="checkbox" v-model="forms[i][f.name]" /> {{ f.label || f.name }}</template>
          <template v-else>{{ f.label || f.name }} <input v-model="forms[i][f.name]" :type="f.kind === 'number' ? 'number' : 'text'" /></template>
        </label>
        <button class="primary">{{ n.submit || "Send" }}</button>
      </form>
    </template>
  </section>
</template>
