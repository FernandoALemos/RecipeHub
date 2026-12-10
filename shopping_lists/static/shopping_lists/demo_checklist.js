(function () {
    const root = document.querySelector("[data-shopping-demo]");
    if (!root) {
        return;
    }
    const items = [...root.querySelectorAll("[data-demo-item]")];
    const count = root.querySelector("[data-demo-count]");
    const percent = root.querySelector("[data-demo-percent]");
    const bar = root.querySelector("[data-demo-bar]");
    const reset = root.querySelector("[data-demo-reset]");

    function refresh() {
        const total = items.length;
        const bought = items.filter((item) => item.checked).length;
        const value = total ? Math.round((bought / total) * 100) : 0;
        if (count) {
            count.textContent = bought + "/" + total;
        }
        if (percent) {
            percent.textContent = value + "% completed";
        }
        if (bar) {
            bar.style.width = value + "%";
        }
        items.forEach((item) => {
            const row = item.closest("[data-demo-row]");
            if (row) {
                row.classList.toggle("is-purchased", item.checked);
            }
        });
    }

    items.forEach((item) => {
        item.addEventListener("change", refresh);
    });
    if (reset) {
        reset.addEventListener("click", () => {
            items.forEach((item) => {
                item.checked = item.dataset.demoDefault === "1";
            });
            refresh();
        });
    }
    refresh();
})();
