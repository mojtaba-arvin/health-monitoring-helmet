"use strict";

(function attachAccessibility(root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) {
    root.HelmetAccessibility = api;
    if (root.document) api.init(root.document, root);
  }
})(typeof window !== "undefined" ? window : null, function createAccessibilityApi() {
  const SUPPORTED_LOCALES = new Set(["en", "fa"]);

  function normalizeLocale(value) {
    return SUPPORTED_LOCALES.has(value) ? value : "en";
  }

  function formatNumber(value, locale = "en", options = {}) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    return new Intl.NumberFormat(normalizeLocale(locale), options).format(value);
  }

  function formatDateTime(value, locale = "en", options = {}) {
    const date = value instanceof Date ? value : new Date(value);
    if (!Number.isFinite(date.getTime())) return "—";
    return new Intl.DateTimeFormat(normalizeLocale(locale), {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "UTC",
      ...options
    }).format(date);
  }

  function applyDictionary(document, dictionary, locale) {
    const selected = normalizeLocale(locale);
    const strings = dictionary && dictionary.strings && typeof dictionary.strings === "object"
      ? dictionary.strings
      : {};
    document.documentElement.lang = selected;
    document.documentElement.dir = selected === "fa" ? "rtl" : "ltr";

    for (const element of document.querySelectorAll("[data-i18n]")) {
      const value = strings[element.getAttribute("data-i18n")];
      if (typeof value !== "string") continue;
      const textNode = Array.from(element.childNodes || []).find(
        node => node.nodeType === 3 && node.textContent.trim()
      );
      if (textNode) textNode.textContent = value + (element.tagName === "LABEL" ? " " : "");
      else element.textContent = value;
    }
    for (const element of document.querySelectorAll("[data-i18n-aria-label]")) {
      const value = strings[element.getAttribute("data-i18n-aria-label")];
      if (typeof value === "string") element.setAttribute("aria-label", value);
    }
    for (const element of document.querySelectorAll("[data-i18n-placeholder]")) {
      const value = strings[element.getAttribute("data-i18n-placeholder")];
      if (typeof value === "string") element.setAttribute("placeholder", value);
    }
    return selected;
  }

  async function loadDictionary(locale, fetcher) {
    const selected = normalizeLocale(locale);
    const request = fetcher || (typeof fetch === "function" ? fetch : null);
    if (!request) throw new Error("Locale loading is unavailable.");
    const response = await request("/i18n/" + selected + ".json", {
      method: "GET",
      cache: "no-store",
      credentials: "same-origin",
      headers: { Accept: "application/json" }
    });
    if (!response || !response.ok) throw new Error("Locale dictionary is unavailable.");
    return response.json();
  }

  function init(document, windowObject) {
    if (!document || !document.querySelector) return;
    const selector = document.querySelector("#locale-selector");
    if (!selector) return;
    const fetcher = windowObject && typeof windowObject.fetch === "function"
      ? windowObject.fetch.bind(windowObject)
      : null;

    async function selectLocale(value) {
      const locale = normalizeLocale(value);
      try {
        const dictionary = await loadDictionary(locale, fetcher);
        applyDictionary(document, dictionary, locale);
        selector.value = locale;
        document.dispatchEvent(new Event("helmet:locale-changed"));
      } catch (_error) {
        if (locale !== "en") {
          try {
            const fallback = await loadDictionary("en", fetcher);
            applyDictionary(document, fallback, "en");
            selector.value = "en";
          } catch (_fallbackError) {
            document.documentElement.lang = "en";
            document.documentElement.dir = "ltr";
          }
        }
      }
    }

    selector.addEventListener("change", () => selectLocale(selector.value));
    const initialLocale = document.body.dataset.defaultLocale || document.documentElement.lang || "en";
    selector.value = normalizeLocale(initialLocale);
    selectLocale(selector.value);
  }

  return { normalizeLocale, formatNumber, formatDateTime, applyDictionary, loadDictionary, init };
});
