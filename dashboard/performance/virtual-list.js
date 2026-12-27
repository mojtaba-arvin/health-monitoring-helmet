(function (root) {
  "use strict";

  function createVirtualList(options) {
    const viewport = options && options.viewport;
    const list = options && options.list;
    const renderRow = options && options.renderRow;
    const rowHeight = options && options.rowHeight;
    const overscan = options && options.overscan;
    if (!viewport || !list || typeof renderRow !== "function" ||
        !Number.isInteger(rowHeight) || rowHeight < 1 ||
        !Number.isInteger(overscan) || overscan < 0) {
      throw new TypeError("Virtual list requires a viewport, list, renderer, row height and overscan.");
    }

    let items = [];
    let frame = null;
    let destroyed = false;

    function spacer(height) {
      const item = list.ownerDocument.createElement("li");
      item.className = "virtual-list-spacer";
      item.setAttribute("aria-hidden", "true");
      item.style.height = Math.max(0, height) + "px";
      item.style.minHeight = "0";
      item.style.padding = "0";
      item.style.border = "0";
      return item;
    }

    function visibleRange() {
      const height = viewport.clientHeight || rowHeight * 2;
      const start = Math.max(0, Math.floor(viewport.scrollTop / rowHeight) - overscan);
      const end = Math.min(items.length, Math.ceil((viewport.scrollTop + height) / rowHeight) + overscan);
      return { start, end };
    }

    function render(preserveFocus = true) {
      if (destroyed) return;
      frame = null;
      const range = visibleRange();
      const indexes = [];
      for (let index = range.start; index < range.end; index += 1) indexes.push(index);

      const active = preserveFocus ? list.ownerDocument.activeElement : null;
      const focusedRow = active && typeof active.closest === "function"
        ? active.closest("[data-virtual-index]") : null;
      const focusedIndex = focusedRow && list.contains(focusedRow)
        ? Number(focusedRow.dataset.virtualIndex) : -1;
      if (focusedRow && list.contains(focusedRow)) {
        if (Number.isInteger(focusedIndex) && focusedIndex >= 0 &&
            focusedIndex < items.length && !indexes.includes(focusedIndex)) {
          indexes.push(focusedIndex);
          indexes.sort((left, right) => left - right);
        }
      }

      const fragment = list.ownerDocument.createDocumentFragment();
      let cursor = 0;
      for (const index of indexes) {
        if (index > cursor) fragment.append(spacer((index - cursor) * rowHeight));
        const row = index === focusedIndex ? focusedRow : renderRow(items[index], index);
        if (!row || row.tagName !== "LI") {
          throw new TypeError("Virtual list renderer must return an LI element.");
        }
        row.dataset.virtualIndex = String(index);
        row.setAttribute("aria-posinset", String(index + 1));
        row.setAttribute("aria-setsize", String(items.length));
        fragment.append(row);
        cursor = index + 1;
      }
      if (cursor < items.length) fragment.append(spacer((items.length - cursor) * rowHeight));
      list.replaceChildren(fragment);
    }

    function browserRoot() {
      if (root) return root;
      if (typeof window !== "undefined") return window;
      return null;
    }

    function scheduleRender() {
      if (destroyed || frame !== null) return;
      const host = browserRoot();
      if (!host || typeof host.requestAnimationFrame !== "function") return;
      frame = host.requestAnimationFrame(() => render(true));
    }

    function setItems(nextItems) {
      if (!Array.isArray(nextItems)) throw new TypeError("Virtual list items must be an array.");
      items = nextItems;
      viewport.scrollTop = 0;
      render(false);
    }

    viewport.addEventListener("scroll", scheduleRender, { passive: true });
    const host = browserRoot();
    if (host && typeof host.addEventListener === "function") {
      host.addEventListener("resize", scheduleRender);
    }

    return {
      setItems,
      refresh: scheduleRender,
      destroy() {
        destroyed = true;
        viewport.removeEventListener("scroll", scheduleRender);
        const host = browserRoot();
        if (host && typeof host.removeEventListener === "function") {
          host.removeEventListener("resize", scheduleRender);
        }
        if (frame !== null && host && typeof host.cancelAnimationFrame === "function") {
          host.cancelAnimationFrame(frame);
        }
        frame = null;
        list.replaceChildren();
        items = [];
      },
      getRenderedCount() {
        return list.querySelectorAll("[data-virtual-index]").length;
      },
    };
  }

  if (root) root.HelmetVirtualList = { createVirtualList };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { createVirtualList };
  }
})(typeof window !== "undefined" ? window : null);
