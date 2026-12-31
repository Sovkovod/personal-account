/* Личный кабинет объекта — минимальный JS.
   Отвечает только за то, что нельзя сделать на CSS:
     1) фильтр дефектов по статусу;
     2) появление картинок по мере прокрутки (плюс лайтбокс);
     3) подсветка активного раздела в меню;
     4) PIN-запрос на раздел «Документы».

   Всё остальное — статичный HTML: страница читается и без этого файла. */
(function () {
  "use strict";

  var root = document.documentElement;
  root.classList.add("js");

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

    // Ссылки из плитки «открытые дефекты» сразу включают нужный фильтр.
    document.querySelectorAll("[data-filter-jump]").forEach(function (link) {
      link.addEventListener("click", function () {
        apply(link.getAttribute("data-filter-jump"));
      });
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
      box.querySelector("[data-lb-close]").focus();
    }

    function close() {
      box.hidden = true;
      document.body.classList.remove("is-locked");
      img.removeAttribute("src");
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

    document.addEventListener("keydown", function (e) {
      if (box.hidden) return;
      if (e.key === "Escape") close();
      if (e.key === "ArrowLeft") show(current - 1);
      if (e.key === "ArrowRight") show(current + 1);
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

  /* ---------- 6. PIN на документы ---------------------------------------- */
  /* PIN в разметке не хранится. Из него и токена объекта выводится имя
     папки, где лежат файлы документов: PBKDF2(PIN, соль=токен).
     Совпадает с private_dir_name() в pin.py — поэтому после перегенерации
     с другим PIN старая ссылка перестаёт открывать документы.
     Проверка «верный ли PIN» — загрузка картинки-маячка из этой папки:
     fetch на file:// не работает, а Image работает везде. */
  function pbkdf2Hex(pin, token, rounds) {
    var enc = new TextEncoder();
    return crypto.subtle.importKey(
      "raw", enc.encode(pin), { name: "PBKDF2" }, false, ["deriveBits"]
    ).then(function (key) {
      return crypto.subtle.deriveBits(
        { name: "PBKDF2", salt: enc.encode(token),
          iterations: rounds, hash: "SHA-256" },
        key, 128
      );
    }).then(function (bits) {
      return Array.from(new Uint8Array(bits))
        .map(function (b) { return b.toString(16).padStart(2, "0"); })
        .join("");
    });
  }

  function probeImage(url) {
    return new Promise(function (resolve) {
      var im = new Image();
      im.onload = function () { resolve(true); };
      im.onerror = function () { resolve(false); };
      im.src = url;
    });
  }

  function initPinGate() {
    var gate = document.querySelector("[data-doc-gate]");
    var body = document.querySelector("[data-doc-body]");
    var form = document.querySelector("[data-pin-form]");
    if (!gate || !body || !form) return;

    var token = gate.getAttribute("data-token") || "";
    var rounds = parseInt(gate.getAttribute("data-rounds"), 10) || 200000;
    if (!token) { // PIN не настроен — показываем документы сразу
      gate.hidden = true;
      body.hidden = false;
      return;
    }

    var input = form.querySelector("input");
    var error = gate.querySelector("[data-pin-error]");
    var links = Array.prototype.slice.call(
      document.querySelectorAll("[data-doc-link]"));

    function reveal(hex) {
      var base = "z/" + hex + "/docs/";
      links.forEach(function (a) {
        var name = a.getAttribute("data-filename");
        if (name) {
          a.setAttribute("href", base + name);
          a.hidden = false;
        }
      });
      gate.hidden = true;
      body.hidden = false;
      if (error) error.hidden = true;
      body.setAttribute("tabindex", "-1");
      body.focus({ preventScroll: true });
    }

    function fail() {
      if (error) error.hidden = false;
      input.value = "";
      input.focus();
    }

    function submit() {
      var pin = input.value.trim();
      if (!/^\d{4,8}$/.test(pin)) { fail(); return; }
      pbkdf2Hex(pin, token, rounds).then(function (hex) {
        return probeImage("z/" + hex + "/p.png").then(function (ok) {
          if (ok) reveal(hex); else fail();
        });
      }).catch(function () {
        if (error) {
          error.textContent = "Не удалось проверить PIN в этом браузере.";
          error.hidden = false;
        }
      });
    }

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      submit();
    });
  }

  function boot() {
    initDefectFilter();
    initLazyImages();
    initLightbox();
    initNavSpy();
    initHeader();
    initPinGate();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
