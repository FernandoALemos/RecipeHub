(function () {
    const STORAGE_KEY = "recipehub.recipeView";
    const root = document.querySelector("[data-recipe-results]");
    if (!root) {
        return;
    }

    const layout = root.querySelector("[data-recipes-layout]");
    const buttons = Array.from(
        document.querySelectorAll("[data-recipe-view-btn]")
    );

    const CLASS_MAP = {
        grid: {
            layout: "recipes-grid",
            card: "recipe-grid-card",
            main: "recipe-grid-card-main",
            image: "recipe-grid-image",
            body: "recipe-grid-body",
            title: "recipe-grid-title",
            category: "recipe-grid-category",
            meta: "recipe-grid-meta",
            footer: "recipe-grid-footer",
            actions: "recipe-grid-actions",
        },
        list: {
            layout: "recipes-list",
            card: "recipe-list-card",
            main: "recipe-list-main",
            image: "recipe-list-image",
            body: "recipe-list-info",
            title: "recipe-list-title",
            category: "recipe-list-category",
            meta: "recipe-list-meta",
            footer: "recipe-list-side",
            actions: "recipe-list-actions",
        },
    };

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

    function swapClass(element, fromClass, toClass) {
        if (!element || fromClass === toClass) {
            return;
        }
        element.classList.remove(fromClass);
        element.classList.add(toClass);
    }

    function applyLayoutClasses(view) {
        if (!layout) {
            return;
        }
        const next = CLASS_MAP[view];
        const previous = CLASS_MAP[view === "list" ? "grid" : "list"];

        swapClass(layout, previous.layout, next.layout);

        layout.querySelectorAll("[data-recipe-card]").forEach((card) => {
            swapClass(card, previous.card, next.card);
            swapClass(card.querySelector("[data-recipe-main]"), previous.main, next.main);
            swapClass(card.querySelector("[data-recipe-image]"), previous.image, next.image);
            swapClass(card.querySelector("[data-recipe-body]"), previous.body, next.body);
            swapClass(card.querySelector("[data-recipe-title]"), previous.title, next.title);
            swapClass(
                card.querySelector("[data-recipe-category]"),
                previous.category,
                next.category
            );
            swapClass(card.querySelector("[data-recipe-meta]"), previous.meta, next.meta);
            swapClass(card.querySelector("[data-recipe-footer]"), previous.footer, next.footer);
            swapClass(
                card.querySelector("[data-recipe-actions]"),
                previous.actions,
                next.actions
            );
        });
    }

    function applyView(view) {
        const next = normalize(view);
        root.setAttribute("data-recipe-view", next);
        applyLayoutClasses(next);
        buttons.forEach((button) => {
            const selected = button.getAttribute("data-recipe-view-btn") === next;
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
            applyView(button.getAttribute("data-recipe-view-btn"));
        });
    });

    applyView(readStoredView());
})();
