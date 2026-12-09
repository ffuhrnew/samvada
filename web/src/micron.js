// Micron parser (the page format of NomadNet) for the web UI. Same behaviour as samvada/micron.py.
const HEX = /^[0-9a-fA-F]+$/;

function color(code) {
  if (code.length === 3 && HEX.test(code)) return "#" + [...code.toLowerCase()].map((c) => c + c).join("");
  if (code.length === 3 && code[0] === "g" && /^\d\d$/.test(code.slice(1))) {
    const v = Math.round((Math.min(99, parseInt(code.slice(1), 10)) * 255) / 99).toString(16).padStart(2, "0");
    return "#" + v + v + v;
  }
  return null;
}

function parseLink(body) {
  const p = body.split("`");
  if (p.length === 1) return { label: p[0], target: p[0], fields: [] };
  return { label: p[0] || p[1], target: p[1], fields: p[2] ? p[2].split("|").filter(Boolean) : [] };
}

function parseInput(body) {
  let kind = "text";
  let rest = body;
  if (rest[0] === "!") { kind = "password"; rest = rest.slice(1); }
  else if (rest[0] === "?" || rest[0] === "^") {
    kind = rest[0] === "?" ? "checkbox" : "radio";
    const p = rest.slice(1).split("|");
    const label = p[2] || "";
    return { kind, name: p[0], value: p[1] || "1", label: label.replace(/\*$/, ""), checked: label.endsWith("*") };
  }
  let width = 24;
  const head = rest.split("`")[0];
  if (head.includes("|")) {
    const [w, r] = [head.split("|")[0], rest.slice(rest.indexOf("|") + 1)];
    if (/^\d+$/.test(w)) { width = Math.max(1, Math.min(parseInt(w, 10), 200)); rest = r; }
  }
  const i = rest.indexOf("`");
  return { kind, name: i < 0 ? rest : rest.slice(0, i), value: i < 0 ? "" : rest.slice(i + 1), width };
}

function parseText(raw, style) {
  const segs = [];
  let buf = "";
  let align = null;
  const flush = () => { if (buf) { segs.push({ text: buf, style: { ...style } }); buf = ""; } };
  let i = 0;
  while (i < raw.length) {
    const ch = raw[i];
    if (ch === "\\" && i + 1 < raw.length) { buf += raw[i + 1]; i += 2; continue; }
    if (ch !== "`") { buf += ch; i += 1; continue; }
    i += 1;
    if (i >= raw.length) break;
    const code = raw[i];
    if (code === "`") { flush(); style = {}; align = "left"; i += 1; }
    else if (code === "!") { flush(); style = { ...style, bold: !style.bold }; i += 1; }
    else if (code === "*") { flush(); style = { ...style, italic: !style.italic }; i += 1; }
    else if (code === "_") { flush(); style = { ...style, underline: !style.underline }; i += 1; }
    else if ((code === "F" || code === "B") && i + 1 < raw.length) {
      flush();
      let col = null;
      if (raw[i + 1] === "T") {
        const six = raw.slice(i + 2, i + 8);
        col = six.length === 6 && HEX.test(six) ? "#" + six.toLowerCase() : null;
        i += col ? 8 : 1;
      } else {
        col = color(raw.slice(i + 1, i + 4));
        i += col ? 4 : 1;
      }
      style = code === "F" ? { ...style, fg: col } : { ...style, bg: col };
    }
    else if (code === "f") { flush(); style = { ...style, fg: null }; i += 1; }
    else if (code === "b") { flush(); style = { ...style, bg: null }; i += 1; }
    else if ("clra".includes(code)) { flush(); align = { c: "center", l: "left", r: "right", a: "left" }[code]; i += 1; }
    else if (code === "[") {
      const end = raw.indexOf("]", i);
      if (end < 0) { buf += "`["; i += 1; continue; }
      flush();
      const link = parseLink(raw.slice(i + 1, end));
      segs.push({ text: link.label, style: { ...style, underline: true }, link });
      i = end + 1;
    }
    else if (code === "<") {
      const end = raw.indexOf(">", i);
      if (end < 0) { buf += "`<"; i += 1; continue; }
      flush();
      segs.push({ text: "", style: { ...style }, input: parseInput(raw.slice(i + 1, end)) });
      i = end + 1;
    }
    else { buf += "`" + code; i += 1; }
  }
  flush();
  return { segs, style, align };
}

export function parse(source) {
  const lines = [];
  let style = {};
  let align = "left";
  let depth = 0;
  let literal = false;
  for (let raw of source.replace(/\r\n/g, "\n").split("\n")) {
    if (raw.trim() === "`=") { literal = !literal; continue; }
    if (literal) { lines.push({ kind: "text", level: 0, depth, align: "left", segs: [{ text: raw, style: {} }] }); continue; }
    if (raw.startsWith("#")) continue;
    if (raw.startsWith("<")) { depth = 0; raw = raw.slice(1); }
    if (raw.startsWith(">")) {
      const level = raw.length - raw.replace(/^>+/, "").length;
      depth = level;
      const r = parseText(raw.slice(level), style);
      style = r.style;
      if (r.align) align = r.align;
      if (r.segs.length) lines.push({ kind: "heading", level: Math.min(level, 3), depth: depth - 1, align, segs: r.segs });
      continue;
    }
    if (raw.startsWith("-")) { lines.push({ kind: "divider", level: 0, depth, align: "left", segs: [] }); continue; }
    const r = parseText(raw, style);
    style = r.style;
    if (r.align) align = r.align;
    lines.push({ kind: "text", level: 0, depth, align, segs: r.segs });
  }
  return lines;
}
