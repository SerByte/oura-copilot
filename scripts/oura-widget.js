// Oura Copilot — Scriptable widget
// 1. Run: ./oura-copilot serve --host 0.0.0.0 --port 8787
// 2. Paste the Mac address and token printed by serve.
// 3. Scriptable → new script → paste this file → add a widget.

const OURA_URL = "http://192.168.1.10:8787";
const OURA_TOKEN = "PASTE_TOKEN_HERE";
const LANG = "en"; // "en" or "ru"

const T = (en, ru) => (LANG === "ru" ? ru : en);
const LOCALE = LANG === "ru" ? "ru-RU" : "en-GB";

const ACCENT = new Color("#5eead4");
const TEXT = new Color("#e8eef6");
const MUTED = new Color("#8a98ab");
const WARN = new Color("#fbbf24");
const BAD = new Color("#fb7185");

function value(value, digits = 0) {
  return value === null || value === undefined ? "—" : Number(value).toFixed(digits);
}

function addMetric(parent, label, current, suffix = "") {
  const row = parent.addStack();
  row.layoutHorizontally();
  row.centerAlignContent();
  const left = row.addText(label);
  left.font = Font.systemFont(11);
  left.textColor = MUTED;
  row.addSpacer();
  const right = row.addText(`${current}${suffix}`);
  right.font = Font.semiboldSystemFont(14);
  right.textColor = TEXT;
}

async function loadSummary() {
  const request = new Request(
    `${OURA_URL.replace(/\/$/, "")}/api/summary?token=${encodeURIComponent(OURA_TOKEN)}`
  );
  request.timeoutInterval = 12;
  return await request.loadJSON();
}

function buildError(message) {
  const widget = new ListWidget();
  widget.backgroundColor = new Color("#0b1018");
  const title = widget.addText("Oura Copilot");
  title.font = Font.boldSystemFont(14);
  title.textColor = TEXT;
  widget.addSpacer(6);
  const text = widget.addText(message);
  text.font = Font.systemFont(11);
  text.textColor = BAD;
  widget.addSpacer();
  return widget;
}

async function main() {
  const data = await loadSummary().catch((error) => ({ error: String(error) }));
  if (data.error) {
    Script.setWidget(
      buildError(T("No connection to the Mac. Check serve and the URL.", "Нет связи с Mac. Проверь serve и URL."))
    );
    Script.complete();
    return;
  }
  if (data.empty) {
    Script.setWidget(
      buildError(T("No data. Run oura-copilot sync.", "Нет данных. Запусти oura-copilot sync."))
    );
    Script.complete();
    return;
  }

  const widget = new ListWidget();
  const gradient = new LinearGradient();
  gradient.colors = [new Color("#0b1018"), new Color("#111827")];
  gradient.locations = [0, 1];
  widget.backgroundGradient = gradient;
  widget.setPadding(14, 15, 14, 15);
  widget.refreshAfterDate = new Date(Date.now() + 15 * 60 * 1000);

  const header = widget.addStack();
  header.layoutHorizontally();
  header.centerAlignContent();
  const title = header.addText("OURA");
  title.font = Font.boldSystemFont(10);
  title.textColor = ACCENT;
  header.addSpacer();
  const stamp = header.addText(
    new Date(data.generated_at).toLocaleTimeString(LOCALE, {
      hour: "2-digit",
      minute: "2-digit",
    })
  );
  stamp.font = Font.systemFont(9);
  stamp.textColor = MUTED;

  widget.addSpacer(8);
  const score = widget.addText(value(data.scores.readiness));
  score.font = Font.boldSystemFont(46);
  score.textColor = TEXT;
  const scoreLabel = widget.addText(T("readiness", "readiness"));
  scoreLabel.font = Font.systemFont(10);
  scoreLabel.textColor = MUTED;
  scoreLabel.textOpacity = 0.9;

  widget.addSpacer(8);
  addMetric(widget, T("Sleep", "Сон"), value(data.sleep.hours, 1), T(" h", " ч"));
  addMetric(widget, "HRV", value(data.vitals.hrv), T(" ms", " мс"));
  addMetric(widget, T("Pulse", "Пульс"), value(data.vitals.rhr), T(" bpm", " уд/мин"));

  const family = config.widgetFamily || device.widgetFamily;
  if (family === "medium" || family === "large") {
    widget.addSpacer(6);
    const status = {
      ok: T("normal", "норма"),
      watch: T("attention", "внимание"),
      alert: T("alert", "тревога"),
      insufficient: T("not enough data", "мало данных"),
    }[data.radar.status] || data.radar.status;
    const statusText = widget.addText(
      T(
        `Radar: ${status} · battery ${value(data.battery.level)}%`,
        `Радар: ${status} · батарея ${value(data.battery.level)}%`
      )
    );
    statusText.font = Font.systemFont(10);
    statusText.textColor =
      data.radar.status === "alert"
        ? BAD
        : data.radar.status === "watch"
        ? WARN
        : MUTED;
  }

  if (family === "large") {
    widget.addSpacer(8);
    for (const day of data.week.slice(-5)) {
      const row = widget.addStack();
      row.layoutHorizontally();
      const label = row.addText(
        new Date(day.day + "T12:00:00").toLocaleDateString(LOCALE, { weekday: "short" })
      );
      label.font = Font.systemFont(10);
      label.textColor = MUTED;
      row.addSpacer();
      const summary = row.addText(
        T(
          `sleep ${value(day.sleep)} · readiness ${value(day.readiness)}`,
          `сон ${value(day.sleep)} · readiness ${value(day.readiness)}`
        )
      );
      summary.font = Font.systemFont(10);
      summary.textColor = TEXT;
    }
  }

  widget.addSpacer();
  const footer = widget.addText(T("local data · not medical advice", "локальные данные · не медицина"));
  footer.font = Font.systemFont(8);
  footer.textColor = MUTED;
  footer.textOpacity = 0.7;

  Script.setWidget(widget);
  Script.complete();
}

await main();
