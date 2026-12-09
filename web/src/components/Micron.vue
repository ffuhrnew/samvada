<script setup>
import { computed } from "vue";
import { parse } from "../micron.js";
import { toast } from "../api.js";

const props = defineProps({ source: String });
const lines = computed(() => parse(props.source || ""));
const css = (s) => ({
  color: s.fg || undefined, background: s.bg || undefined, fontWeight: s.bold ? "bold" : undefined,
  fontStyle: s.italic ? "italic" : undefined, textDecoration: s.underline ? "underline" : undefined,
});
const follow = (l) => toast("Link: " + l.target + " (the page browser follows in M3)");
</script>

<template>
  <div class="micron">
    <template v-for="(l, i) in lines" :key="i">
      <hr v-if="l.kind === 'divider'" :style="{ marginLeft: l.depth * 1.5 + 'em' }" />
      <div v-else :class="['mc-' + l.kind, 'mc-h' + l.level]" :style="{ textAlign: l.align, paddingLeft: l.depth * 1.5 + 'em' }">
        <template v-for="(s, j) in l.segs" :key="j">
          <a v-if="s.link" href="#" :style="css(s.style)" @click.prevent="follow(s.link)">{{ s.text }}</a>
          <span v-else-if="s.input" class="mc-input">{{ s.input.kind === "checkbox" || s.input.kind === "radio" ? (s.input.checked ? "[x] " : "[ ] ") + s.input.label : "[" + (s.input.value || s.input.name) + "]" }}</span>
          <span v-else :style="css(s.style)">{{ s.text }}</span>
        </template>
        <br v-if="!l.segs.length" />
      </div>
    </template>
  </div>
</template>
