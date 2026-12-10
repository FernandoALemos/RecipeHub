(function () {
    const catalogNode = document.getElementById("shop-product-catalog");
    const productSelect = document.getElementById("shop-product");
    const variantSelect = document.getElementById("shop-variant");
    const unitSelect = document.getElementById("shop-unit");
    if (!catalogNode || !productSelect || !variantSelect || !unitSelect) {
        return;
    }
    const catalog = JSON.parse(catalogNode.textContent);
    const favoriteOnly = document.getElementById("shop-favorite-products");
    const productChoices = [...productSelect.options].map((option) => ({
        value: option.value,
        text: option.textContent,
        favorite: option.getAttribute("data-favorite") === "1",
        selected: option.selected,
    }));

    function filterProducts() {
        const selected = productSelect.value;
        const onlyFavorites = Boolean(favoriteOnly && favoriteOnly.checked);
        productSelect.innerHTML = "";
        productChoices.forEach((choice) => {
            if (choice.value && onlyFavorites && !choice.favorite && choice.value !== selected) {
                return;
            }
            const option = document.createElement("option");
            option.value = choice.value;
            option.textContent = choice.text;
            option.setAttribute("data-favorite", choice.favorite ? "1" : "0");
            if (choice.value === selected) {
                option.selected = true;
            }
            productSelect.appendChild(option);
        });
    }

    if (favoriteOnly) {
        favoriteOnly.addEventListener("change", filterProducts);
    }

    function fillVariants(productId, preferred) {
        const meta = catalog[productId];
        const current = preferred || variantSelect.dataset.selected || "";
        variantSelect.innerHTML = "";
        const any = document.createElement("option");
        any.value = "";
        any.textContent = "Any compatible variant";
        variantSelect.appendChild(any);
        if (!meta) {
            return;
        }
        meta.variants.forEach((variant) => {
            const option = document.createElement("option");
            option.value = variant.id;
            option.textContent = variant.name;
            if (variant.id === current) {
                option.selected = true;
            }
            variantSelect.appendChild(option);
        });
    }

    function fillUnits(productId, preferred) {
        const meta = catalog[productId];
        const current = preferred || unitSelect.dataset.selected || "";
        unitSelect.innerHTML = "";
        const blank = document.createElement("option");
        blank.value = "";
        blank.textContent = "Unit";
        unitSelect.appendChild(blank);
        if (!meta) {
            return;
        }
        const chosen =
            current && meta.allowed_units.includes(current)
                ? current
                : meta.default_unit;
        meta.allowed_units.forEach((code) => {
            const option = document.createElement("option");
            option.value = code;
            option.textContent = code;
            if (code === chosen) {
                option.selected = true;
            }
            unitSelect.appendChild(option);
        });
    }

    function sync(preserveSelection) {
        const productId = productSelect.value;
        fillVariants(productId, preserveSelection ? variantSelect.dataset.selected : "");
        fillUnits(productId, preserveSelection ? unitSelect.dataset.selected : "");
        if (!preserveSelection) {
            variantSelect.dataset.selected = "";
            unitSelect.dataset.selected = "";
        }
    }

    productSelect.addEventListener("change", () => sync(false));
    sync(true);
})();
