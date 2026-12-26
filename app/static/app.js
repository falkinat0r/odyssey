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
        return postAction("/settings", body).then(function (result) {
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
      var fields = ["mode", "max_minutes", "budget", "ort"];
      var body = {};
      fields.forEach(function (name) {
        var field = settingsForm.elements[name];
        if (!field) return;
        if (field.length !== undefined && !field.value) {
          body[name] = ""; // Radio-Gruppe ohne Auswahl (sollte nicht passieren)
        } else if (field.value !== undefined) {
          body[name] = field.value;
        }
      });
      body.action_id = newActionId(); // jede Änderung ist eine eigene Aktion
      queueSettings(body);
    });
  }
})();