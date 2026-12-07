import { createApp } from "vue";
import { createPinia } from "pinia";
import "@vue-flow/core/dist/style.css";
import "../style.css";
import "./prototype.css";
import { api } from "../api";
import { sync } from "../router";
import { ALL_MEMBERS, useCanvas } from "../stores/canvas";
import App from "../App.vue";
import { prototypeIrReport } from "./irReport";

async function start() {
  api.registerDoc(prototypeIrReport);
  const pinia = createPinia();
  const canvas = useCanvas(pinia);
  canvas.login(ALL_MEMBERS[0].employeeNo);

  if (!canvas.canvases.length && canvas.user) {
    await canvas.newCanvas({ name: "2026년 CapEx 예산 검토" });
    const tableId = "SKT_2026Q1:1:1";
    const table = await api.table(tableId);
    const source = canvas.addTableCard(tableId, table.rows.slice(0, 7).map((row) => row.r), [0, 1], 1, { x: 0, y: 0 });
    const chart = canvas.addDash("peer_capex", { x: 430, y: 0 });
    const report = canvas.addDocCard(prototypeIrReport.id, { x: 430, y: 460 });
    const memo = canvas.addMemo("통신 3사의 CapEx와 SKT 1분기 실적을 함께 확인하기", { x: 0, y: 460 });
    canvas.addLink(source, memo);
    canvas.addLink(chart, report);
    await canvas.flush();
    sync({ canvasId: canvas.canvasId, view: "canvas", homePage: "pages" }, true);
  } else if (!location.hash && canvas.canvases[0]) {
    sync({ canvasId: canvas.canvases[0].id, view: "canvas", homePage: "pages" }, true);
  }

  createApp(App).use(pinia).mount("#app");
}

void start();
