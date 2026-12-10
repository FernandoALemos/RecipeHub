(function () {
    const select = document.querySelector("[data-category-image-select]");
    const preview = document.getElementById("category-image-preview");
    if (!select || !preview) {
        return;
    }

    function updatePreview() {
        const option = select.options[select.selectedIndex];
        if (!option) {
            return;
        }
        const url = option.getAttribute("data-preview-url");
        if (url) {
            preview.src = url;
        }
    }

    select.addEventListener("change", updatePreview);
})();
