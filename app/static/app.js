/* ODYSSEY – dünne Interaktionsschicht (bewusst wenig JavaScript).
 *
 * Der Server rendert; dieses Skript nur:
 *  - Formulare per fetch absenden (JSON), bei Erfolg Seite neu laden
 *    ("Nach bestätigter Transaktion aus Serverstand rendern"),
 *  - Filteränderungen sofort per POST /settings sichern (Queue; die
 *    Ziehung wartet auf offene Änderungen),
 *  - Netzwerkfehler als "Nicht gespeichert · Erneut versuchen" melden;
 *    fehlgeschlagene Schritte (Filter + Aktion) überleben den Reload über
 *    sessionStorage und lassen sich mit DERSelben Aktions-IDs wiederholen
 *    (Idempotenz schützt doppelt),
 *  - bei unklarem Ausgang den Serverstand neu laden.
 * Ohne JavaScript bleiben alle Formulare voll funktionsfähig.
 */
(function () {
  "use strict";

  var meta = document.querySelector('meta[name="csrf-token"]');
  var csrfToken = meta ? meta.content : "";
  var toast = document.getElementById("toast");
  var toastTimer = null;
  var RETRY_KEY = "odyssey-retry";
  var RETRY_MAX_AGE_MS = 120000; // höchstens 2 Minuten alt

  function newActionId() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return "id-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  }

  function showToast(message, retryLabel, onRetry) {
    if (!toast) return;
    toast.textContent = "";
    var span = document.createElement("span");
    span.textContent = message;
    toast.appendChild(span);
    if (onRetry) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "toast-retry";
      button.textContent = retryLabel || "Erneut versuchen";
      button.addEventListener("click", function () {
        hideToast();
        onRetry();
      });
      toast.appendChild(button);
    }
    toast.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    if (!onRetry) toastTimer = setTimeout(hideToast, 6000);
  }

  function hideToast() {
    if (toast) toast.hidden = true;
  }

  function postAction(path, body) {
    return fetch(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-CSRF-Token": csrfToken,
        "X-Requested-With": "fetch",
      },
      body: JSON.stringify(body),
    }).then(function (response) {
      return response
        .json()
        .catch(function () {
          return null;
        })
        .then(function (data) {
          return { status: response.status, data: data };
        });
    });
  }

  function errorMessage(result, fallback) {
    if (result.data && result.data.error && result.data.error.message) {
      return result.data.error.message;
    }
    return fallback;
  }

  /* --- Persistenz fehlgeschlagener Schritte über den Reload hinweg --------- */

  function rememberRetry(action) {
    try {
      sessionStorage.setItem(
        RETRY_KEY,
        JSON.stringify({
          ts: Date.now(),
          settings: unsavedSettings.slice(),
          action: action || null,
        })
      );
    } catch (e) {
      /* sessionStorage blockiert? Dann geht der Retry-Plan verloren –
         der Nutzer sieht den Serverstand nach dem Reload. */
    }
  }

  function takeRetry() {
    try {
      var raw = sessionStorage.getItem(RETRY_KEY);
      if (!raw) return null;
      sessionStorage.removeItem(RETRY_KEY);
      var data = JSON.parse(raw);
      if (!data || Date.now() - (data.ts || 0) > RETRY_MAX_AGE_MS) return null;
      return data;
    } catch (e) {
      return null;
    }
  }

  function runRetryPlan(plan) {
    var chain = Promise.resolve();
    (plan.settings || []).forEach(function (body) {
      chain = chain.then(function () {
        return postAction("/settings", body).then(function (result) {
          if (result.status >= 200 && result.status < 300) {
            removeUnsaved(body);
          }
        });
      });
    });
    if (plan.action) {
      chain = chain.then(function () {
        return postAction(plan.action.path, plan.action.body);
      });
    }
    return chain
      .then(function () {
        window.location.reload();
      })
      .catch(function () {
        showToast("Wiederholen fehlgeschlagen. Bitte erneut versuchen.", null, null);
      });
  }

  var pendingRetry = takeRetry();
  if (pendingRetry) {
    showToast(
      "Letzte Änderung wurde nicht gespeichert.",
      "Wiederholen",
      function () {
        runRetryPlan(pendingRetry);
      }
    );
  }

  /* --- Formular-Absendung (fetch + Reload bei Erfolg) ---------------------- */

  function formBody(form) {
    var data = new FormData(form);
    var body = {};
    data.forEach(function (value, key) {
      body[key] = typeof value === "string" ? value : value.toString();
    });
    if (!body.csrf_token) body.csrf_token = csrfToken;
    if (!body.action_id) body.action_id = newActionId();
    return body;
  }

  /* Doppelklick-Schutz: eine Formulardaten wird pro Absendung nur einmal
     losschicken; der Server schützt zusätzlich über action_id (Replay). */
  function setFormBusy(form, busy) {
    if (!form) return;
    if (busy) {
      form.setAttribute("data-submitting", "1");
    } else {
      form.removeAttribute("data-submitting");
    }
    var buttons = form.querySelectorAll("button[type=submit]");
    for (var i = 0; i < buttons.length; i++) buttons[i].disabled = busy;
  }

  function submitForm(form) {
    if (form.getAttribute("data-submitting")) return; // läuft bereits
    setFormBusy(form, true);
    var path = form.getAttribute("action") || form.action;
    var body = formBody(form); // action_id bleibt bei Retries identisch
    postAction(path, body)
      .then(function (result) {
        if (result.status >= 200 && result.status < 300) {
          window.location.reload(); // Serverstand rendern
          return;
        }
        setFormBusy(form, false);
        var message = errorMessage(result, "Aktion fehlgeschlagen.");
        if (result.status === 409) {
          // Konflikt: Serverstand ist maßgeblich → neu laden.
          showToast(message, "Stand neu laden", function () {
            window.location.reload();
          });
          return;
        }
        showToast(message + " · Nicht gespeichert.", "Erneut versuchen", function () {
          submitForm(form);
        });
      })
      .catch(function () {
        // Unklarer Ausgang (Netzwerk/Timeout): Retry-Plan (Filter + Aktion)
        // sichern, mit derselben Aktions-ID wiederholbar, Serverstand laden.
        setFormBusy(form, false);
        rememberRetry({ path: path, body: body });
        window.location.reload();
      });
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || !form.matches || !form.matches("form[data-js-enhance]")) return;
    event.preventDefault();
    if (form.getAttribute("data-submitting")) return;
    var path = form.getAttribute("action") || "";
    if (path.indexOf("/draw") !== -1) {
      // Ziehung wartet auf offene Filteränderungen.
      settingsQueue.then(function () {
        // BUG-006: Ist eine Filteränderung fehlgeschlagen und wurde nie
        // gespeichert, darf die Ziehung nicht unbemerkt mit alten Filtern
        // laufen – erst speichern lassen, dann ziehen.
        if (settingsSave.failed && unsavedSettings.length) {
          var failedBody = unsavedSettings[unsavedSettings.length - 1];
          showToast(
            "Filteränderung wurde nicht gespeichert – die Ziehung wurde nicht ausgeführt.",
            "Speichern und ziehen",
            function () {
              queueSettings(failedBody).then(function (saved) {
                if (saved) submitForm(form);
              });
            }
          );
          return;
        }
        submitForm(form);
      });
    } else {
      submitForm(form);
    }
  });

  /* --- Live-Trefferzahl (POST /filter-count, rein lesend) ------------------ */

  function renderCount(count) {
    var sheetCount = document.querySelector("[data-filter-count]");
    var chipCount = document.querySelector("[data-available-count]");
    var text =
      count === 1 ? "1 Quest passt" : count + " Quests passen";
    if (sheetCount) {
      sheetCount.textContent = text;
      sheetCount.classList.toggle("filter-count--empty", count === 0);
    }
    if (chipCount) {
      chipCount.textContent = "";
      var icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      icon.setAttribute("class", "icon");
      icon.setAttribute("aria-hidden", "true");
      var use = document.createElementNS("http://www.w3.org/2000/svg", "use");
      use.setAttribute("href", "#i-compass");
      icon.appendChild(use);
      chipCount.appendChild(icon);
      chipCount.appendChild(
        document.createTextNode(
          count === 1 ? "1 Quest verfügbar" : count + " Quests verfügbar"
        )
      );
    }
  }

  function updateCount(body) {
    var countBody = { csrf_token: csrfToken };
    ["mode", "max_minutes", "budget", "ort", "exclusive"].forEach(function (name) {
      if (body[name] !== undefined) countBody[name] = body[name];
    });
    return postAction("/filter-count", countBody)
      .then(function (result) {
        if (result.status >= 200 && result.status < 300 && result.data && typeof result.data.count === "number") {
          renderCount(result.data.count);
        }
      })
      .catch(function () {
        /* Zählung ist nur Komfort: bei Netzwerkfehler bleibt der letzte
           servergerenderte Wert stehen – kein Fehler-Toastauffälligung. */
      });
  }

  /* --- Filter: sofort sichern (Queue, in Reihenfolge) ---------------------- */

  var settingsQueue = Promise.resolve();

  /* Speicherzustand der Filter: failed := die letzte Änderung wurde nie
     erfolgreich gespeichert; unsavedSettings := noch nicht gesicherte bodies
     (in Reihenfolge), die der Retry-Plan erneut senden darf. */
  var settingsSave = { failed: false };
  var unsavedSettings = [];

  function removeUnsaved(body) {
    var index = unsavedSettings.indexOf(body);
    if (index !== -1) unsavedSettings.splice(index, 1);
    if (!unsavedSettings.length) settingsSave.failed = false;
  }

  function queueSettings(body) {
    if (unsavedSettings.indexOf(body) === -1) unsavedSettings.push(body);
    settingsQueue = settingsQueue
      .then(function () {
        return postAction("/settings", body)
          .then(function (result) {
            if (result.status >= 200 && result.status < 300) {
              removeUnsaved(body);
              return true;
            }
            settingsSave.failed = true;
            var message = errorMessage(result, "Filteränderung fehlgeschlagen.");
            showToast("Nicht gespeichert · " + message, "Erneut versuchen", function () {
              queueSettings(body);
            });
            return false;
          })
          .then(function (saved) {
            // Zählung spiegelt die gewählten Filter – auch wenn Speichern
            // scheiterte, bleibt der Nutzerorientierung halber sichtbar.
            return updateCount(body).then(function () {
              return saved;
            });
          });
      })
      .catch(function () {
        /* Netzwerkfehler: als nicht gespeichert markieren (der Ziehungspfad
         bzw. der Retry-Plan meldet/es sichert), Queue bleibt funktionsfähig. */
        settingsSave.failed = true;
        return false;
      });
    return settingsQueue;
  }

  var settingsForm = document.querySelector("form[data-js-settings]");
  if (settingsForm) {
    settingsForm.addEventListener("change", function (event) {
      var input = event.target;
      if (!input || !input.name) return;
      /* Body explizit bauen: Das neue Formular sendet exclusive immer
         (auch als "0"), damit die Legacy-Mode-Übersetzung nicht
         überschreibt. Radios liefern .value, die Checkbox .checked. */
      var body = {};
      var maxField = settingsForm.elements["max_minutes"];
      if (maxField && maxField.value) body.max_minutes = maxField.value;
      var modeField = settingsForm.elements["mode"];
      if (modeField && modeField.value) body.mode = modeField.value;
      var exclusiveField = settingsForm.elements["exclusive"];
      body.exclusive = exclusiveField && exclusiveField.checked ? "1" : "0";
      var budgetField = settingsForm.elements["budget"];
      body.budget = budgetField ? budgetField.value : "";
      var ortField = settingsForm.elements["ort"];
      if (ortField && ortField.value) body.ort = ortField.value;
      body.action_id = newActionId(); // jede Änderung ist eine eigene Aktion
      queueSettings(body);
    });
  }

  /* --- Bottom-Sheet: ESC schließt (rein unterstützend) --------------------- */

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    var sheet = document.querySelector("details[data-filter-sheet][open]");
    if (sheet) sheet.removeAttribute("open");
  });

  /* --- Laufende Zeitspanne der gestarteten Quest (alle 30 s) --------------- */

  function tickElapsed() {
    var element = document.querySelector("[data-elapsed]");
    if (!element) return;
    var startedAt = element.getAttribute("data-started-at");
    if (!startedAt) return;
    var start = Date.parse(startedAt);
    if (isNaN(start)) return;
    var minutes = Math.max(0, Math.floor((Date.now() - start) / 60000));
    var label;
    if (minutes < 60) {
      label = minutes + " Min";
    } else {
      var hours = Math.floor(minutes / 60);
      var rest = minutes % 60;
      label = hours + " Std" + (rest ? " " + rest + " Min" : "");
    }
    element.textContent = label;
  }

  if (document.querySelector("[data-elapsed]")) {
    tickElapsed();
    setInterval(tickElapsed, 30000);
  }
})();