/* Личный кабинет объекта — минимальный JS.
   Отвечает только за то, что нельзя сделать на CSS:
     1) вход по паролю — расшифровка содержимого кабинета;
     2) фильтр дефектов по статусу;
     3) появление картинок по мере прокрутки (плюс лайтбокс);
     4) подсветка активного раздела в меню;
     5) подсветка карточки, к которой пришёл переход по ссылке.

   Всё остальное — статичный HTML. Раскрытие этапов, выездов и отчётов
   сделано на <details>, поэтому работает и без этого файла. */
(function () {
  "use strict";

  var root = document.documentElement;
  root.classList.add("js");

  /* ---------- 0. Вход по паролю ----------------------------------------- */
  /* Страница собрана в два слоя: оболочка с запросом пароля и содержимое,
     зашифрованное целиком. Здесь содержимое расшифровывается.

     Схема обязана совпадать с gate.py байт в байт:
       ключ  = PBKDF2-HMAC-SHA256(пароль, соль=токен объекта, 200000, 32 байта)
       enc   = HMAC-SHA256(ключ, "enc")     mac = HMAC-SHA256(ключ, "mac")
       поток = HMAC-SHA256(enc, nonce || счётчик) по 32 байта
       текст = шифр XOR поток
       метка = HMAC-SHA256(mac, nonce || шифр)[:16]   (проверяется первой)

     Пароль никуда не отправляется и нигде не сохраняется: проверка — это
     и есть расшифровка. Не подошёл пароль — не сойдётся метка. */
  var LABEL_ENC = "enc";
  var LABEL_MAC = "mac";
  var NONCE_LEN = 16;
  var TAG_LEN = 16;

  function utf8(text) {
    return new TextEncoder().encode(text);
  }

  function fromBase64(text) {
    var bin = atob(text.replace(/\s+/g, ""));
    var out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
    return out;
  }

  function concat(a, b) {
    var out = new Uint8Array(a.length + b.length);
    out.set(a, 0);
    out.set(b, a.length);
    return out;
  }

  function equalBytes(a, b) {
    if (a.length !== b.length) return false;
    var diff = 0;
    for (var i = 0; i < a.length; i += 1) diff |= a[i] ^ b[i];
    return diff === 0;
  }

  function pbkdf2(password, token, rounds) {
    return crypto.subtle.importKey(
      "raw", utf8(password), { name: "PBKDF2" }, false, ["deriveBits"]
    ).then(function (base) {
      return crypto.subtle.deriveBits(
        {
          name: "PBKDF2",
          salt: utf8(token),
          iterations: rounds,
          hash: "SHA-256"
        },
        base,
        256
      );
    });
  }

  function hmacKey(raw) {
    return crypto.subtle.importKey(
      "raw", raw, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]
    );
  }

  function sign(key, data) {
    return crypto.subtle.sign("HMAC", key, data).then(function (buf) {
      return new Uint8Array(buf);
    });
  }

  /* Подключ для отдельной задачи: один ключ на шифр и на метку — плохая
     привычка, поэтому каждый получает свой. Возвращаются сырые байты —
     ровно то, что считает subkey() в gate.py; ключом HMAC их делает
     вызывающий. */
  function subkey(key, label) {
    return hmacKey(key).then(function (k) {
      return sign(k, utf8(label));
    });
  }

  function decrypt(payload, password, token, rounds) {
    var raw = fromBase64(payload);
    if (raw.length < NONCE_LEN + TAG_LEN + 1) {
      return Promise.reject(new Error("empty"));
    }
    var nonce = raw.subarray(0, NONCE_LEN);
    var tag = raw.subarray(raw.length - TAG_LEN);
    var cipher = raw.subarray(NONCE_LEN, raw.length - TAG_LEN);

    return pbkdf2(password, token, rounds).then(function (keyBytes) {
      var key = new Uint8Array(keyBytes);
      return Promise.all([subkey(key, LABEL_ENC), subkey(key, LABEL_MAC)])
        .then(function (raw) {
          return Promise.all([hmacKey(raw[0]), hmacKey(raw[1])]);
        })
        .then(function (keys) {
          var encKey = keys[0];
          var macKey = keys[1];

          // Сначала подлинность: расшифровывать подделанное незачем.
          return sign(macKey, concat(nonce, cipher)).then(function (mac) {
            if (!equalBytes(mac.subarray(0, TAG_LEN), tag)) {
              throw new Error("wrong-password");
            }

            // Гамма: HMAC(enc, nonce || счётчик), по 32 байта на блок.
            var blocks = Math.ceil(cipher.length / 32);
            var jobs = [];
            for (var i = 0; i < blocks; i += 1) {
              var counter = new Uint8Array(4);
              counter[0] = (i >>> 24) & 255;
              counter[1] = (i >>> 16) & 255;
              counter[2] = (i >>> 8) & 255;
              counter[3] = i & 255;
              jobs.push(sign(encKey, concat(nonce, counter)));
            }
            return Promise.all(jobs).then(function (parts) {
              var stream = new Uint8Array(blocks * 32);
              parts.forEach(function (part, n) {
                stream.set(part, n * 32);
              });
              var plain = new Uint8Array(cipher.length);
              for (var j = 0; j < cipher.length; j += 1) {
                plain[j] = cipher[j] ^ stream[j];
              }
              return new TextDecoder().decode(plain);
            });
          });
        });
    });
  }

  function initGate() {
    var gate = document.querySelector("[data-gate]");
    var form = document.querySelector("[data-gate-form]");
    var payloadEl = document.getElementById("gate-payload");
    if (!gate || !form || !payloadEl) return;

    var input = document.getElementById("gate-input");
    var error = document.querySelector("[data-gate-error]");
    var button = form.querySelector("button");
    var payload = payloadEl.textContent.trim();
    var token = payloadEl.getAttribute("data-token") || "";
    var rounds = parseInt(payloadEl.getAttribute("data-rounds"), 10) || 200000;

    function fail(message) {
      if (error) {
        error.textContent = message;
        error.hidden = false;
      }
      if (input) {
        input.value = "";
        input.focus();
      }
    }

    function busy(state) {
      if (!button) return;
      button.disabled = state;
      button.textContent = state ? "Открываем…" : "Открыть кабинет";
    }

    // crypto.subtle есть только в защищённом контексте. По http:// он
    // отсутствует — тогда пароль проверить нечем, и об этом надо сказать
    // прямо, иначе клиент решит, что пароль неверный.
    if (!window.crypto || !crypto.subtle) {
      if (input) input.disabled = true;
      if (button) button.disabled = true;
      if (error) {
        error.textContent = "Страница открыта по незащищённому адресу. " +
          "Откройте ссылку вида https://… — иначе кабинет не открыть.";
        error.hidden = false;
      }
      return;
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var password = input ? input.value : "";
      if (!password) {
        fail("Введите пароль.");
        return;
      }
      if (error) error.hidden = true;
      busy(true);

      decrypt(payload, password, token, rounds).then(function (html) {
        // Содержимое — целая страница. Заменяем документ целиком: так
        // относительные ссылки на фото и документы остаются рабочими.
        document.open();
        document.write(html);
        document.close();
      }).catch(function (err) {
        busy(false);
        fail(err && err.message === "wrong-password"
          ? "Неверный пароль. Проверьте раскладку и попробуйте снова."
          : "Не удалось открыть кабинет. Обновите страницу и попробуйте ещё раз.");
      });
    });

    if (input) input.focus();
  }

  /* ---------- 0.5. Блокировка прокрутки под просмотрщиком ----------------- */
  /* overflow:hidden на body не работает в Safari на iPhone: страница
     под лайтбоксом продолжает ездить. Классический обход — зафиксировать
     body и вернуть прокрутку на место при закрытии.

     Держим это отдельными функциями, а не наблюдателем за class: лайтбокс
     сам зовёт lockPage()/unlockPage(). Наблюдатель падал бы в средах без
     MutationObserver и уносил за собой весь остальной boot(). */
  var pageLocked = false;
  var lockedY = 0;

  function lockPage() {
    if (pageLocked) return;
    lockedY = window.scrollY || window.pageYOffset || 0;
    document.body.style.position = "fixed";
    document.body.style.top = -lockedY + "px";
    document.body.style.width = "100%";
    pageLocked = true;
  }

  function unlockPage() {
    if (!pageLocked) return;
    document.body.style.position = "";
    document.body.style.top = "";
    document.body.style.width = "";
    pageLocked = false;
    window.scrollTo(0, lockedY);
  }

  /* ---------- 1. Фильтр дефектов -------------------------------------- */
  function initDefectFilter() {
    var wrap = document.querySelector("[data-defects]");
    var buttons = Array.prototype.slice.call(
      document.querySelectorAll("[data-defect-filter]")
    );
    if (!wrap || !buttons.length) return;

    var cards = Array.prototype.slice.call(wrap.querySelectorAll("[data-defect]"));
    var empty = document.querySelector("[data-defect-empty]");
    var summary = document.querySelector("[data-defect-summary]");
    var summaryText = summary ? summary.textContent : "";

    function apply(mode) {
      var shown = 0;
      cards.forEach(function (card) {
        var state = card.getAttribute("data-state");
        var visible = mode === "all" || state === mode;
        card.hidden = !visible;
        if (visible) shown += 1;
      });
      if (empty) empty.hidden = shown !== 0;

      if (summary) {
        summary.textContent = shown
          ? "Показано " + shown + " из " + cards.length
          : summaryText;
      }

      buttons.forEach(function (btn) {
        btn.setAttribute(
          "aria-pressed",
          btn.getAttribute("data-defect-filter") === mode ? "true" : "false"
        );
      });
    }

    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        apply(btn.getAttribute("data-defect-filter"));
      });
    });

    // Переход из плитки «Актуальные дефекты»: снимаем фильтр, иначе
    // карточка, к которой ведёт ссылка, может оказаться скрытой.
    document.querySelectorAll("[data-tile-jump]").forEach(function (link) {
      link.addEventListener("click", function () { apply("all"); });
    });

    apply("all");
  }

  /* ---------- 2. Ленивые изображения ----------------------------------- */
  function initLazyImages() {
    var imgs = Array.prototype.slice.call(document.querySelectorAll(".ph__img"));

    function reveal(img) {
      var mark = function () { img.classList.add("is-loaded"); };
      if (img.complete && img.naturalWidth) mark();
      else img.addEventListener("load", mark, { once: true });
    }

    if (!("IntersectionObserver" in window)) {
      imgs.forEach(reveal);
      return;
    }

    // Нативный loading="lazy" уже стоит в разметке; здесь только
    // плавное проявление и подстраховка для старых браузеров.
    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          reveal(entry.target);
          io.unobserve(entry.target);
        });
      },
      { rootMargin: "200px 0px" }
    );

    imgs.forEach(function (img) {
      reveal(img);
      io.observe(img);
    });
  }

  /* ---------- 3. Лайтбокс ----------------------------------------------- */
  function initLightbox() {
    var box = document.querySelector("[data-lightbox]");
    if (!box) return;
    var items = Array.prototype.slice.call(document.querySelectorAll("[data-zoom]"));
    if (!items.length) return;

    var img = box.querySelector("[data-lb-img]");
    var cap = box.querySelector("[data-lb-cap]");
    var current = 0;
    var lastFocus = null;
    var openedByHistory = false;

    function show(index) {
      current = (index + items.length) % items.length;
      var source = items[current];
      img.src = source.getAttribute("src");
      img.alt = source.getAttribute("alt") || "";
      cap.textContent = source.getAttribute("data-caption") || "";
    }

    function open(index) {
      lastFocus = document.activeElement;
      show(index);
      box.hidden = false;
      document.body.classList.add("is-locked");
      lockPage();
      // На телефоне «назад» — привычный способ закрыть полноэкранный
      // просмотр. Кладём состояние в историю, чтобы жест не уводил
      // со страницы целиком (иначе клиент теряет место, где читал).
      openedByHistory = true;
      try {
        history.pushState({ lb: current }, "");
      } catch (e) {
        openedByHistory = false;
      }
      box.querySelector("[data-lb-close]").focus();
    }

    function close(fromHistory) {
      if (box.hidden) return;
      box.hidden = true;
      document.body.classList.remove("is-locked");
      unlockPage();
      img.removeAttribute("src");
      if (openedByHistory && !fromHistory) {
        openedByHistory = false;
        // Снимаем наше состояние: иначе следующий «назад» вернул бы
        // пустой просмотрщик.
        try { history.back(); } catch (e) {}
      }
      openedByHistory = false;
      if (lastFocus && lastFocus.focus) lastFocus.focus();
    }

    items.forEach(function (el, i) {
      el.addEventListener("click", function () { open(i); });
    });

    box.addEventListener("click", function (e) {
      if (e.target === box || e.target.hasAttribute("data-lb-close")) close();
    });
    box.querySelector("[data-lb-prev]").addEventListener("click", function (e) {
      e.stopPropagation();
      show(current - 1);
    });
    box.querySelector("[data-lb-next]").addEventListener("click", function (e) {
      e.stopPropagation();
      show(current + 1);
    });

    // Свайп: на телефоне листать фото стрелками невозможно — их
    // не видно под пальцем. Порог в 40 px отсекает случайные сдвиги
    // при обычном тапе.
    var startX = 0, startY = 0, tracking = false;
    box.addEventListener("touchstart", function (e) {
      if (e.touches.length !== 1) return;
      var t = e.touches[0];
      startX = t.clientX; startY = t.clientY;
      tracking = true;
    }, { passive: true });

    box.addEventListener("touchend", function (e) {
      if (!tracking) return;
      tracking = false;
      var t = e.changedTouches[0];
      if (!t) return;
      var dx = t.clientX - startX;
      var dy = t.clientY - startY;
      // Только явно горизонтальный жест: вертикальный — это прокрутка
      // или попытка закрыть, их не перехватываем.
      if (Math.abs(dx) < 40 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
      show(dx < 0 ? current + 1 : current - 1);
    }, { passive: true });

    document.addEventListener("keydown", function (e) {
      if (box.hidden) return;
      if (e.key === "Escape") close();
      if (e.key === "ArrowLeft") show(current - 1);
      if (e.key === "ArrowRight") show(current + 1);
    });

    // «Назад» в браузере или системный жест Android закрывают просмотр,
    // а не уводят со страницы.
    window.addEventListener("popstate", function () {
      if (!box.hidden) close(true);
    });
  }

  /* ---------- 4. Активный раздел в меню --------------------------------- */
  function initNavSpy() {
    var links = Array.prototype.slice.call(document.querySelectorAll("[data-nav] .nav__link"));
    if (!links.length || !("IntersectionObserver" in window)) return;

    var map = {};
    var sections = [];
    links.forEach(function (link) {
      var id = link.getAttribute("href");
      if (!id || id.charAt(0) !== "#") return;
      var el = document.querySelector(id);
      if (el) {
        map[el.id] = link;
        sections.push(el);
      }
    });

    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          links.forEach(function (l) { l.classList.remove("is-active"); });
          var link = map[entry.target.id];
          if (link) link.classList.add("is-active");
        });
      },
      { rootMargin: "-45% 0px -50% 0px", threshold: 0 }
    );

    sections.forEach(function (s) { io.observe(s); });
  }

  /* ---------- 5. Шапка: граница при прокрутке ---------------------------- */
  function initHeader() {
    var hdr = document.querySelector("[data-hdr]");
    if (!hdr) return;
    var onScroll = function () {
      hdr.classList.toggle("is-stuck", window.scrollY > 8);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  /* ---------- 6. Подсветка цели перехода --------------------------------- */
  /* Клиент приходит к дефекту или отчёту по ссылке из ленты активности.
     Без подсветки непонятно, куда именно он попал. */
  function initTargetFlash() {
    var timer = null;

    function flash() {
      var id = window.location.hash.slice(1);
      if (!id) return;
      var el = document.getElementById(id);
      if (!el) return;

      // Карточка может лежать внутри закрытого <details> — раскрываем
      // все родительские, иначе подсветить нечего.
      var node = el;
      while (node) {
        if (node.tagName === "DETAILS") node.open = true;
        node = node.parentElement;
      }

      el.classList.add("is-target");
      if (timer) window.clearTimeout(timer);
      timer = window.setTimeout(function () {
        el.classList.remove("is-target");
      }, 2600);

      // С телефона переход по якорю прилипает к самому верху — шапка
      // накрывает карточку. Досдвигаем на высоту шапки.
      var hdr = document.querySelector("[data-hdr]");
      if (hdr) {
        window.setTimeout(function () {
          var top = el.getBoundingClientRect().top + window.scrollY
                    - hdr.offsetHeight - 16;
          if (top < window.scrollY) window.scrollTo({ top: top, behavior: "smooth" });
        }, 60);
      }
    }

    window.addEventListener("hashchange", flash);
    flash();
  }

  /* ---------- 7. Блокировка прокрутки под просмотрщиком ------------------- */
  /* Сама блокировка объявлена выше (lockPage/unlockPage): её вызывают
     лайтбокс и карточки, которым нужен неподвижный фон. Здесь только
     возврат прокрутки, если страницу покинули с открытым просмотрщиком. */
  function initScrollLock() {
    window.addEventListener("pagehide", function () {
      // Без этого браузер восстановит страницу с зафиксированным body
      // и клиент увидит её неподвижной после возврата из истории.
      if (pageLocked) unlockPage();
    });
  }

  /* ---------- 6. Сборка дома -------------------------------------------- */
  /* Дом на экране «Готовность объекта» собирается снизу вверх — тем же
     порядком, каким идёт стройка. Запускаем анимацию один раз, когда блок
     подходит к экрану: если запустить её при загрузке, на телефоне клиент
     её просто не увидит, потому что блок ниже сгиба.

     Без IntersectionObserver (или если он уже прошёл) дом показывается
     сразу собранным: анимация — украшение, а не условие видимости. */
  function initHouseBuild() {
    // Анимация живёт на общем предке: дом растёт на снимке, а легенда
    // загорается вровень с ним, поэтому класс ставим контейнеру блока.
    var block = document.querySelector("[data-house]");
    if (!block) return;

    function build() {
      block.classList.add("is-built");
    }

    if (!("IntersectionObserver" in window)) {
      build();
      return;
    }

    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          build();
          io.disconnect();
        });
      },
      { threshold: .25 }
    );
    io.observe(block);
  }

  function boot() {
    initGate();
    initDefectFilter();
    initLazyImages();
    initHouseBuild();
    initLightbox();
    initNavSpy();
    initHeader();
    initTargetFlash();
    initScrollLock();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
