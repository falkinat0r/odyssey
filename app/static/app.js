/* ODYSSEY – dünne Interaktionsschicht (bewusst wenig JavaScript).
 *
 * Der Server rendert; dieses Skript nur:
 *  - Formulare per fetch absenden (JSON), bei Erfolg Seite neu laden
 *    ("Nach bestätigter Transaktion aus Serverstand rendern"),
 *  - Filteränderungen sofort per POST /settings sichern (Queue; die
 *    Ziehung wartet auf offene Änderungen),
 *  - Netzwerkfehler als "Nicht gespeichert · Erneut versuchen" melden und
 *    Retries mit DERSelben Aktions-ID ausführen,
 *  - bei unklarem Ausgang den Serverstand neu laden.
 * Ohne JavaScript bleiben alle Formulare voll funktionsfähig.
 */
(function () {
  "use strict";

  var meta = document.querySelector('meta[name="csrf-token"]');
  var csrfToken = meta ? meta.content : "";
  var toast = document.getElementById("toast");
  var toastTimer = null;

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

  function submitForm(form) {
    var path = form.getAttribute("action") || form.action;
    var body = formBody(form); // action_id bleibt bei Retries identisch
    postAction(path, body)
      .then(function (result) {
        if (result.status >= 200 && result.status < 300) {
          window.location.reload(); // Serverstand rendern
          return;
        }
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
        // Unklarer Ausgang (Netzwerk/Timeout): Retry mit derselben
        // Aktions-ID und Serverstand neu laden.
        showToast("Nicht gespeichert · Erneut versuchen", "Erneut versuchen", function () {
          submitForm(form);
        });
        window.location.reload();
      });
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || !form.matches || !form.matches("form[data-js-enhance]")) return;
    event.preventDefault();
    var path = form.getAttribute("action") || "";
    if (path.indexOf("/draw") !== -1) {
      // Ziehung wartet auf offene Filteränderungen.
      settingsQueue.then(function () {
        submitForm(form);
      });
    } else {
      submitForm(form);
    }
  });

  /* --- Filter: sofort sichern (Queue, in Reihenfolge) ---------------------- */

  var settingsQueue = Promise.resolve();

  function queueSettings(body) {
    settingsQueue = settingsQueue
      .then(function () {
        return postAction("/settings", body).then(function (result) {
          if (result.status >= 400) {
            var message = errorMessage(result, "Filteränderung fehlgeschlagen.");
            showToast("Nicht gespeichert · " + message, "Erneut versuchen", function () {
              queueSettings(body);
            });
          }
        });
      })
      .catch(function () {
        /* Fehler sind bereits gemeldet; Queue bleibt funnelfähig. */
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
