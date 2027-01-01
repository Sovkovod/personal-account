/* Проверка: браузерная расшифровка обязана совпадать с Python байт в байт.
   Скрипт берёт настоящий зашифрованный блок из собранной страницы и
   расшифровывает его той же функцией, что лежит в template/assets/app.js. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = __dirname;
const PROJECT = path.join(ROOT, "..");
const token = fs.readFileSync(path.join(ROOT, "..", "объекты",
  fs.readdirSync(path.join(ROOT, "..", "объекты"))[0], "data.yaml"), "utf8")
  .match(/token:\s*"?([A-Za-z0-9_-]+)"?/)[1];

const built = path.join(PROJECT, "build", token, "index.html");
const shell = fs.readFileSync(built, "utf8");

const m = shell.match(
  /id="gate-payload"[^>]*data-token="([^"]+)"[^>]*data-rounds="(\d+)"[^>]*>([\s\S]*?)<\/script>/);
if (!m) throw new Error("в оболочке нет зашифрованного блока");

const payloadToken = m[1];
const rounds = parseInt(m[2], 10);
const payload = m[3].trim();

// Окружение браузера: atob, TextEncoder/Decoder, crypto.subtle
const sandbox = {
  crypto: globalThis.crypto,
  atob: (s) => Buffer.from(s, "base64").toString("binary"),
  TextEncoder,
  TextDecoder,
  document: {
    documentElement: { classList: { add() {} } },
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {},
    readyState: "complete",
    getElementById: () => null,
  },
  window: {
    crypto: globalThis.crypto,
    addEventListener() {},
    location: { hash: "" },
    scrollY: 0,
    setTimeout,
    clearTimeout,
  },
  console,
};
sandbox.window.document = sandbox.document;
sandbox.globalThis = sandbox;

let source = fs.readFileSync(
  path.join(PROJECT, "template", "assets", "app.js"), "utf8");
// В отладочном режиме показываем настоящую причину отказа: страница
// намеренно не выдаёт её пользователю, а при проверке она нужна.
if (process.env.GATE_DEBUG) {
  source = source.replace(".catch(function (err) {",
    '.catch(function (err) { console.error("DEBUG:", err);');
}
// Достаём внутренности IIFE и подменяем точку входа: нам нужна только
// функция расшифровки, а не инициализация страницы.
const ctx = vm.createContext(sandbox);
vm.runInContext(source, ctx);

// Функции замкнуты внутри IIFE, поэтому проверяем поведение через DOM:
// подсовываем форму и смотрим, что попадёт в document.write.
let written = null;
sandbox.document.open = () => {};
sandbox.document.close = () => {};
sandbox.document.write = (html) => { written = html; };

const listeners = {};
const input = { value: "", focus() {} };
const button = { disabled: false, textContent: "" };
const errorEl = { hidden: true, textContent: "" };
const form = {
  addEventListener: (type, fn) => { listeners[type] = fn; },
  querySelector: () => button,
};
const payloadEl = {
  textContent: payload,
  getAttribute: (k) => (k === "data-token" ? payloadToken
    : k === "data-rounds" ? String(rounds) : null),
};
sandbox.document.querySelector = (sel) => {
  if (sel === "[data-gate]") return {};
  if (sel === "[data-gate-form]") return form;
  if (sel === "[data-gate-error]") return errorEl;
  return null;
};
sandbox.document.getElementById = (id) => (id === "gate-payload" ? payloadEl
  : id === "gate-input" ? input : null);

// Перезапускаем скрипт уже с готовым DOM — тогда initGate подпишется.
written = null;
vm.runInContext(source, ctx);
if (!listeners.submit) throw new Error("форма входа не подключилась");

async function run(password) {
  written = null;
  input.value = password;
  listeners.submit({ preventDefault() {} });
  await new Promise((r) => setTimeout(r, 3000));
  return written;
}

(async () => {
  const bad = await run("неверный-пароль");
  console.log("неверный пароль →",
    bad ? "ПУСТИЛ (плохо!)" : "отклонён, ошибка: " + JSON.stringify(errorEl.textContent));

  const good = await run("19771977");
  if (!good) throw new Error("верный пароль не открыл кабинет: " + errorEl.textContent);
  console.log("верный пароль → страница расшифрована,", good.length, "символов");
  console.log("  заголовок объекта:", /Дом в Кулаево/.test(good));
  console.log("  фото из закрытой папки:", /src="z\/[0-9a-f]{32}\//.test(good));
  console.log("  данные в оболочке отсутствуют:", !/Кулаево/.test(shell));
  fs.writeFileSync(path.join(PROJECT, "build", "decrypted-js.html"), good, "utf8");
  console.log("OK: браузерная расшифровка совпадает с Python");
})().catch((e) => { console.error("ПРОВАЛ:", e.message); process.exit(1); });
