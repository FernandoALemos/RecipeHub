(function () {
    var root = document.querySelector("[data-recipe-ingredients]");
    if (!root) {
        return;
    }

    var baseServings = Math.max(1, parseInt(root.getAttribute("data-base-servings"), 10) || 1);
    var recipeId = root.getAttribute("data-recipe-id") || "recipe";
    var valueNode = root.querySelector("[data-servings-value]");
    var qtyNodes = Array.from(root.querySelectorAll("[data-ingredient-qty]"));
    var checkNodes = Array.from(root.querySelectorAll("[data-ingredient-check]"));
    var currentServings = baseServings;
    var CHECK_KEY = "recipehub.recipeChecks." + recipeId;

    function formatQuantity(value, unit) {
        if (value === null || value === undefined || value === "") {
            return unit === "to_taste" ? "to taste" : "—";
        }
        var rounded = Math.round(value * 100) / 100;
        if (Math.abs(rounded - Math.round(rounded)) < 0.001) {
            rounded = Math.round(rounded);
        }
        var unitLabel = (unit || "").trim();
        if (!unitLabel || unitLabel === "to_taste") {
            return String(rounded);
        }
        return rounded + " " + unitLabel;
    }

    function renderQuantities() {
        var ratio = currentServings / baseServings;
        qtyNodes.forEach(function (node) {
            var raw = node.getAttribute("data-base-qty");
            var unit = node.getAttribute("data-unit") || "";
            if (raw === null || raw === "") {
                node.textContent = formatQuantity(null, unit);
                return;
            }
            var base = Number(raw);
            if (!Number.isFinite(base)) {
                node.textContent = formatQuantity(null, unit);
                return;
            }
            node.textContent = formatQuantity(base * ratio, unit);
        });
        if (valueNode) {
            valueNode.textContent = String(currentServings);
        }
    }

    function readChecks() {
        try {
            var raw = localStorage.getItem(CHECK_KEY);
            return raw ? JSON.parse(raw) : {};
        } catch (error) {
            return {};
        }
    }

    function writeChecks(map) {
        try {
            localStorage.setItem(CHECK_KEY, JSON.stringify(map));
        } catch (error) {
            // Ignore private-mode / quota failures.
        }
    }

    function applyCheckState() {
        var saved = readChecks();
        checkNodes.forEach(function (input) {
            var key = input.getAttribute("data-ingredient-key");
            var checked = Boolean(saved[key]);
            input.checked = checked;
            var label = input.closest(".recipe-ingredient-product");
            if (label) {
                label.classList.toggle("is-checked", checked);
            }
        });
    }

    root.querySelectorAll("[data-servings-delta]").forEach(function (button) {
        button.addEventListener("click", function () {
            var delta = parseInt(button.getAttribute("data-servings-delta"), 10) || 0;
            currentServings = Math.max(1, Math.min(99, currentServings + delta));
            renderQuantities();
        });
    });

    checkNodes.forEach(function (input) {
        input.addEventListener("change", function () {
            var saved = readChecks();
            var key = input.getAttribute("data-ingredient-key");
            if (!key) {
                return;
            }
            if (input.checked) {
                saved[key] = true;
            } else {
                delete saved[key];
            }
            writeChecks(saved);
            var label = input.closest(".recipe-ingredient-product");
            if (label) {
                label.classList.toggle("is-checked", input.checked);
            }
        });
    });

    applyCheckState();
    renderQuantities();
})();
