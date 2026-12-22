"use strict";
const traces = [[[0, 0], [10, 1], [12, 1], [15, 1], [25, 1], [40, 1], [50, 2]], [[0, 0], [10, 1], [12, 1], [15, 1], [25, 1], [40, 1], [50, 1], [55, 1], [60, 1], [80, 1]]];
const select = s => document.querySelector(s);
const slider = select("input[type=range]");
const play = select("#play");
const plot = select(".plot canvas");
const events = [
  [0, "Checkout sends the first payment request."],
  [10, "Both policies record one debit and save the order key."],
  [12, "The worker crashes. Only the durable key survives."],
  [15, "The crash cancels the reply. Checkout is still waiting."],
  [25, "The worker restarts. Its in-memory record is empty."],
  [40, "Checkout retries the same order after the timeout."],
  [50, "Only the in-memory policy charges the customer again."],
  [60, "The durable key survives and blocks the second debit."]
];

function draw(canvas) {
  const {width: w, height: h} = canvas.getBoundingClientRect();
  const scale = Math.min(3, window.devicePixelRatio || 1);
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  function dot(x, y, radius, color) {
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
  }
  function curve(color, ...points) {
    ctx.strokeStyle = color;
    ctx.beginPath();
    ctx.moveTo(points[0], points[1]);
    ctx.bezierCurveTo(...points.slice(2));
    ctx.stroke();
  }
  const green = "#16604d", orange = "#d54919";
  if (canvas.id === "scatter") {
    for (let i = 0; i < 21; i++) {
      for (let j = 0; j < 7; j++) {
        const hit = Math.abs(i - 13 + j / 2) + Math.abs(j - 3) < 3;
        dot(w * (i + 1) / 22, h * (j + 1) / 8, hit ? 4 : 2.5, hit ? orange : green + "80");
      }
    }
    return;
  }
  if (canvas.id === "reduce") {
    for (let i = 0; i < 20; i++) {
      const y = (.1 + i * .042) * h, end = h * (i < 10 ? .36 : .64);
      const color = i === 5 || i === 14 ? orange : green + "60";
      curve(color, w*.05, y, w*.55, y, w*.42, end, w*.94, end);
      dot(w*.05, y, 1.8, color);
      dot(w*.94, end, 5, orange);
    }
    return;
  }
  const hero = canvas === plot;
  const start = .04 * w, split = .2 * w;
  const end = w * (hero ? (window.innerWidth <= 520 ? .68 : .71) : .95);
  const time = Number(slider.value);
  const cursor = time <= 12 ? start + (split - start) * time / 12
    : split + (end - split) * (time - 12) / 48;
  if (hero) {
    ctx.strokeStyle = "#ffa47c99";
    ctx.setLineDash([3, 5]);
    ctx.beginPath();
    ctx.moveTo(split, .27*h);
    ctx.lineTo(split, .83*h);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  for (const sign of [-1, 1]) {
    const color = hero ? (sign < 0 ? "#ff915d" : "#81f1bb") : (sign < 0 ? orange : green);
    const strands = hero ? 52 : 13;
    for (let i = 0; i <= strands; i++) {
      const f = i / strands;
      const y = h * (.5 + .24 * sign);
      ctx.lineWidth = i === 0 ? 1.6 : .8;
      ctx.globalAlpha = i === 0 ? 1 : .34;
      ctx.beginPath();
      ctx.moveTo(start, h*.5);
      ctx.quadraticCurveTo(w*.11, h*(.5 + sign*.16*(f-.5)), split, h*.5);
      const length = end - split;
      for (let j = 1; j <= 130; j++) {
        const u = j / 130;
        const wave = Math.sin(u*8 - f*4) * Math.sin(Math.PI*u) * .17;
        const offset = .24 * u * (2-u) + wave;
        ctx.lineTo(split + u*length, h*(.5 + sign*offset));
      }
      ctx.strokeStyle = color;
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    dot(end, h*(.5+.24*sign), 12, color+"26");
    dot(end, h*(.5+.24*sign), 5, color);
  }
  dot(start, h*.5, 4, hero ? "#fff" : green);
  dot(split, h*.5, 12, "#ff925940");
  dot(split, h*.5, 5, hero ? "#fff3d9" : orange);
  if (hero && time < 60) {
    ctx.fillStyle = "#102e26bd";
    ctx.fillRect(cursor, h*.25, end+14-cursor, h*.7);
    ctx.fillStyle = "#fffb";
    ctx.fillRect(cursor, h*.25, 1, h*.7);
  }
}

const observer = new ResizeObserver(entries => entries.forEach(entry => draw(entry.target)));
document.querySelectorAll("canvas").forEach(canvas => observer.observe(canvas));

function render() {
  const time = Number(slider.value);
  select("#clock").textContent = time + " ms";
  const summary = events.filter(([ms]) => ms <= time).pop()[1];
  select("#event").textContent = summary;
  slider.setAttribute("aria-valuetext", time + " milliseconds. " + summary);
  traces.forEach((trace, i) => {
    const count = trace.filter(([ms]) => ms <= time).pop()[1];
    select(i ? "#disk" : "#memory").textContent = count + (count === 1 ? " debit" : " debits");
  });
  draw(plot);
}
let timer;
function pause() {
  clearInterval(timer);
  timer = undefined;
  play.textContent = slider.value === "60" ? "↻ Replay" : "▶ Play";
}
slider.addEventListener("input", () => { pause(); render(); });
play.addEventListener("click", () => {
  if (timer) return pause();
  if (slider.value === "60") slider.value = 0;
  render();
  play.textContent = "Ⅱ Pause";
  timer = setInterval(() => {
    slider.stepUp();
    render();
    if (slider.value === "60") pause();
  }, 140);
});
render();

const copy = select("#copy");
copy.addEventListener("click", async () => {
  const code = select("pre code");
  try {
    await navigator.clipboard.writeText(code.textContent);
    copy.textContent = "Copied ✓";
  } catch {
    window.getSelection().selectAllChildren(code);
    copy.textContent = "Selected · Ctrl/Cmd+C";
  }
  setTimeout(() => { copy.textContent = "Copy commands"; }, 2500);
});
