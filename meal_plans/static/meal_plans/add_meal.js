(function () {
    const form = document.querySelector(".meal-add-form");
    if (!form) {
        return;
    }
    const dateInput = form.querySelector("[name=date]");
    const dayInput = document.getElementById("addMealDay");
    const mealType = form.querySelector("[data-meal-type]");
    const servingsInput = form.querySelector("[name=servings]");
    const searchInput = form.querySelector("[data-recipe-search]");
    const favoritesOnly = form.querySelector("[data-recipe-favorites]");
    const preview = document.getElementById("addMealPreview");
    const emptyNote = form.querySelector("[data-recipe-empty]");
    const countNode = form.querySelector("[data-recipe-count]");
    const clearButton = form.querySelector("[data-recipe-clear]");
    const options = [...form.querySelectorAll("[data-recipe-option]")];
    let servingsTouched = false;

    function checkedRecipes() {
        return [...form.querySelectorAll("[name=recipe_id]:checked")];
    }

    function applyServings() {
        if (!servingsInput || servingsTouched) {
            return;
        }
        const selected = checkedRecipes();
        if (selected.length === 1) {
            servingsInput.value = selected[0].getAttribute("data-servings") || "1";
        }
    }

    function refreshSelection() {
        options.forEach((option) => {
            const box = option.querySelector("[name=recipe_id]");
            option.classList.toggle("is-selected", Boolean(box && box.checked));
        });
        if (!countNode) {
            return;
        }
        const count = checkedRecipes().length;
        countNode.textContent = count === 1 ? "1 recipe selected" : count + " recipes selected";
    }

    function refreshPreview() {
        refreshSelection();
        if (!preview) {
            return;
        }
        const selected = checkedRecipes();
        const meal = mealType ? mealType.value : "";
        const count = Number(servingsInput ? servingsInput.value : "");
        const servingsLabel = count === 1 ? "1 serving" : (servingsInput ? servingsInput.value : "") + " servings";
        if (!selected.length || !meal || !servingsInput || !servingsInput.value) {
            preview.textContent = "";
            return;
        }
        preview.textContent = selected
            .map((box) => "Preview: " + meal + " · " + (box.getAttribute("data-recipe-name") || "Recipe") + " · " + servingsLabel)
            .join("\n");
    }

    function filterRecipes() {
        const query = (searchInput ? searchInput.value : "").trim().toLowerCase();
        let visible = 0;
        options.forEach((option) => {
            const name = (option.getAttribute("data-recipe-name") || option.textContent || "").toLowerCase();
            const favorite = option.getAttribute("data-recipe-favorite") === "1";
            const show = (!query || name.includes(query)) && (!favoritesOnly || !favoritesOnly.checked || favorite);
            option.hidden = !show;
            if (show) {
                visible += 1;
            }
        });
        if (emptyNote) {
            emptyNote.hidden = visible !== 0;
        }
    }

    function clearSelection() {
        form.querySelectorAll("[name=recipe_id]").forEach((box) => {
            box.checked = false;
        });
        refreshPreview();
    }

    function resetForm() {
        servingsTouched = false;
        if (searchInput) {
            searchInput.value = "";
        }
        if (favoritesOnly) {
            favoritesOnly.checked = false;
        }
        form.querySelectorAll("[name=recipe_id]").forEach((box) => {
            box.checked = false;
        });
        if (mealType) {
            mealType.selectedIndex = 0;
        }
        if (servingsInput) {
            servingsInput.value = "1";
        }
        filterRecipes();
        refreshPreview();
    }

    document.querySelectorAll("[data-meal-date]").forEach((button) => {
        button.addEventListener("click", () => {
            resetForm();
            if (dateInput) {
                dateInput.value = button.getAttribute("data-meal-date") || "";
            }
            if (dayInput) {
                dayInput.value = button.getAttribute("data-meal-label") || "";
            }
        });
    });

    form.querySelectorAll("[name=recipe_id]").forEach((box) => {
        box.addEventListener("change", () => {
            applyServings();
            refreshPreview();
        });
    });
    if (mealType) {
        mealType.addEventListener("change", refreshPreview);
    }
    if (servingsInput) {
        servingsInput.addEventListener("input", () => {
            servingsTouched = true;
            refreshPreview();
        });
    }
    if (searchInput) {
        searchInput.addEventListener("input", filterRecipes);
    }
    if (favoritesOnly) {
        favoritesOnly.addEventListener("change", filterRecipes);
    }
    if (clearButton) {
        clearButton.addEventListener("click", clearSelection);
    }
    refreshSelection();
})();
