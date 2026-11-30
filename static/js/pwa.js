(function () {
  "use strict";

  var deferredPrompt = null;
  var waitingWorker = null;
  var refreshing = false;
  var userRequestedUpdate = false;
  var lastUpdateCheck = 0;

  var standaloneMedia = window.matchMedia
    ? window.matchMedia("(display-mode: standalone)")
    : null;

  function isStandalone() {
    if (standaloneMedia && standaloneMedia.matches) return true;
    if (window.navigator && window.navigator.standalone === true) return true;
    if (
      window.matchMedia &&
      window.matchMedia("(display-mode: window-controls-overlay)").matches
    ) {
      return true;
    }
    return false;
  }

  function isSecureForPwa() {
    if (window.isSecureContext) return true;
    var host = window.location.hostname;
    return host === "localhost" || host === "127.0.0.1";
  }

  function installButtons() {
    return Array.prototype.slice.call(
      document.querySelectorAll("[data-pwa-install]")
    );
  }

  function refreshInstallUi() {
    var installed = isStandalone();
    var canPrompt = Boolean(deferredPrompt) && !installed;

    installButtons().forEach(function (btn) {
      var mode = btn.getAttribute("data-pwa-install");
      if (installed) {
        btn.hidden = true;
        return;
      }
      if (mode === "eligible-only") {
        btn.hidden = !canPrompt;
      } else {
        btn.hidden = false;
      }
    });

    var badge = document.getElementById("pwaStatusBadge");
    var statusText = document.getElementById("pwaStatusText");
    var instructions = document.getElementById("pwaInstructions");
    var settingsBtn = document.getElementById("pwaSettingsInstallBtn");

    if (badge && statusText && instructions) {
      if (installed) {
        badge.className = "badge text-bg-success";
        badge.textContent = "Installed";
        statusText.textContent =
          "Running in standalone desktop app mode.";
        instructions.hidden = true;
        if (settingsBtn) settingsBtn.hidden = true;
      } else if (canPrompt) {
        badge.className = "badge text-bg-primary";
        badge.textContent = "Ready to install";
        statusText.textContent =
          "Click Install App to add Artyflakes POS to your Desktop and Start Menu.";
        instructions.hidden = true;
        if (settingsBtn) settingsBtn.hidden = false;
      } else if (!isSecureForPwa()) {
        badge.className = "badge text-bg-warning";
        badge.textContent = "HTTPS required";
        statusText.textContent =
          "Browsers require HTTPS (or localhost during testing) to install a PWA.";
        instructions.hidden = false;
        if (settingsBtn) settingsBtn.hidden = true;
      } else {
        badge.className = "badge text-bg-secondary";
        badge.textContent = "Browser menu install";
        statusText.textContent =
          "If the Install App prompt is not shown automatically, you can install directly from Chrome or Edge.";
        instructions.hidden = false;
        if (settingsBtn) settingsBtn.hidden = true;
      }
    }
  }

  function showUpdateBanner(worker) {
    waitingWorker = worker;
    var banner = document.getElementById("pwaUpdateBanner");
    if (banner) banner.hidden = false;
  }

  function hideUpdateBanner() {
    var banner = document.getElementById("pwaUpdateBanner");
    if (banner) banner.hidden = true;
  }

  function showInstalledBanner() {
    var banner = document.getElementById("pwaInstalledBanner");
    if (banner) banner.hidden = false;
  }

  function registerServiceWorker() {
    if (!("serviceWorker" in navigator)) return;
    window.addEventListener("load", function () {
      navigator.serviceWorker
        .register("/sw.js", { scope: "/", updateViaCache: "none" })
        .then(function (reg) {
          if (reg.waiting && navigator.serviceWorker.controller) {
            showUpdateBanner(reg.waiting);
          }

          reg.addEventListener("updatefound", function () {
            var newWorker = reg.installing;
            if (!newWorker) return;
            newWorker.addEventListener("statechange", function () {
              if (
                newWorker.state === "installed" &&
                navigator.serviceWorker.controller
              ) {
                showUpdateBanner(newWorker);
              }
            });
          });

          document.addEventListener("visibilitychange", function () {
            if (document.visibilityState !== "visible") return;
            var now = Date.now();
            if (now - lastUpdateCheck < 300000) return;
            lastUpdateCheck = now;
            reg.update().catch(function () {});
          });
        })
        .catch(function () {});

      navigator.serviceWorker.addEventListener("controllerchange", function () {
        if (!userRequestedUpdate || refreshing) return;
        refreshing = true;
        window.location.reload();
      });
    });
  }

  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    deferredPrompt = event;
    refreshInstallUi();
  });

  window.addEventListener("appinstalled", function () {
    deferredPrompt = null;
    refreshInstallUi();
    showInstalledBanner();
  });

  if (standaloneMedia) {
    if (typeof standaloneMedia.addEventListener === "function") {
      standaloneMedia.addEventListener("change", refreshInstallUi);
    } else if (typeof standaloneMedia.addListener === "function") {
      standaloneMedia.addListener(refreshInstallUi);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    refreshInstallUi();

    document.addEventListener("click", function (event) {
      var installBtn = event.target.closest("[data-pwa-install]");
      if (installBtn) {
        if (deferredPrompt) {
          var promptEvent = deferredPrompt;
          deferredPrompt = null;
          promptEvent
            .prompt()
            .then(function () {
              return promptEvent.userChoice;
            })
            .catch(function () {
              return null;
            })
            .finally(function () {
              refreshInstallUi();
            });
        } else {
          var instructions = document.getElementById("pwaInstructions");
          if (instructions) {
            instructions.hidden = false;
            instructions.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
        }
        return;
      }

      if (event.target.closest("#pwaUpdateBtn")) {
        if (waitingWorker) {
          var btn = document.getElementById("pwaUpdateBtn");
          if (btn) {
            btn.disabled = true;
            btn.textContent = "Updating...";
          }
          userRequestedUpdate = true;
          waitingWorker.postMessage({ type: "SKIP_WAITING" });
        } else {
          window.location.reload();
        }
        return;
      }

      if (event.target.closest("#pwaUpdateDismiss")) {
        hideUpdateBanner();
        return;
      }

      if (event.target.closest("#pwaInstalledDismiss")) {
        var instBanner = document.getElementById("pwaInstalledBanner");
        if (instBanner) instBanner.hidden = true;
      }
    });
  });

  registerServiceWorker();
})();
