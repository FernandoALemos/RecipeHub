(function () {
    const STORAGE_KEY = "recipehub.categoryView";
    const root = document.querySelector("[data-category-results]");
    if (!root) {
        return;
    }

    const buttons = Array.from(
        document.querySelectorAll("[data-category-view-btn]")
    );

    function normalize(view) {
        return view === "list" ? "list" : "grid";
    }

    function readStoredView() {
        try {
            return normalize(localStorage.getItem(STORAGE_KEY));
        } catch (error) {
            return "grid";
        }
    }

    function applyView(view) {
        const next = normalize(view);
        root.setAttribute("data-category-view", next);
        buttons.forEach((button) => {
            const selected = button.getAttribute("data-category-view-btn") === next;
            button.classList.toggle("is-selected", selected);
            button.setAttribute("aria-pressed", selected ? "true" : "false");
        });
        try {
            localStorage.setItem(STORAGE_KEY, next);
        } catch (error) {
            // Ignore private-mode / quota failures; the view still applies.
        }
    }

    buttons.forEach((button) => {
        button.addEventListener("click", () => {
            applyView(button.getAttribute("data-category-view-btn"));
        });
    });

    applyView(readStoredView());
})();
