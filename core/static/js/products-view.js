(function () {
    const STORAGE_KEY = "recipehub.productView";
    const root = document.querySelector("[data-product-results]");
    if (!root) {
        return;
    }

    const layout = root.querySelector("[data-products-layout]");
    const buttons = Array.from(
        document.querySelectorAll("[data-product-view-btn]")
    );

    const CLASS_MAP = {
        grid: {
            layout: "products-grid",
            card: "product-grid-card",
            main: "product-grid-card-main",
            image: "product-grid-image",
            body: "product-grid-body",
            title: "product-grid-title",
            category: "product-grid-category",
            count: "product-grid-count",
            footer: "product-grid-footer",
            actions: "product-grid-actions",
        },
        list: {
            layout: "products-list",
            card: "product-list-card",
            main: "product-list-main",
            image: "product-list-image",
            body: "product-list-info",
            title: "product-list-title",
            category: "product-list-category",
            count: "product-list-count",
            footer: "product-list-meta",
            actions: "product-list-actions",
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

        layout.querySelectorAll("[data-product-card]").forEach((card) => {
            swapClass(card, previous.card, next.card);
            swapClass(card.querySelector("[data-product-main]"), previous.main, next.main);
            swapClass(card.querySelector("[data-product-image]"), previous.image, next.image);
            swapClass(card.querySelector("[data-product-body]"), previous.body, next.body);
            swapClass(card.querySelector("[data-product-title]"), previous.title, next.title);
            swapClass(
                card.querySelector("[data-product-category]"),
                previous.category,
                next.category
            );
            swapClass(card.querySelector("[data-product-count]"), previous.count, next.count);
            swapClass(card.querySelector("[data-product-footer]"), previous.footer, next.footer);
            swapClass(
                card.querySelector("[data-product-actions]"),
                previous.actions,
                next.actions
            );
        });
    }

    function applyView(view) {
        const next = normalize(view);
        root.setAttribute("data-product-view", next);
        applyLayoutClasses(next);
        buttons.forEach((button) => {
            const selected = button.getAttribute("data-product-view-btn") === next;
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
            applyView(button.getAttribute("data-product-view-btn"));
        });
    });

    applyView(readStoredView());
})();
