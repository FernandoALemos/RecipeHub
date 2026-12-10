(function () {
    function bindField(root) {
        var preview = root.querySelector("[data-entity-image-preview]");
        var fileInput = root.querySelector("[data-entity-image-file]");
        var urlInput = root.querySelector("[data-entity-image-url]");
        var clearInput = root.querySelector("[data-entity-image-clear]");
        if (!preview) {
            return;
        }

        var fallback = preview.getAttribute("data-fallback-url") || preview.getAttribute("src");
        var objectUrl = null;

        function revoke() {
            if (objectUrl) {
                URL.revokeObjectURL(objectUrl);
                objectUrl = null;
            }
        }

        function show(url) {
            preview.setAttribute("src", url);
        }

        if (fileInput) {
            fileInput.addEventListener("change", function () {
                var file = fileInput.files && fileInput.files[0];
                if (!file) {
                    return;
                }
                if (clearInput) {
                    clearInput.checked = false;
                }
                revoke();
                objectUrl = URL.createObjectURL(file);
                show(objectUrl);
            });
        }

        if (urlInput) {
            urlInput.addEventListener("input", function () {
                var value = (urlInput.value || "").trim();
                if (!value) {
                    return;
                }
                if (clearInput) {
                    clearInput.checked = false;
                }
                if (fileInput) {
                    fileInput.value = "";
                }
                revoke();
                show(value);
            });
        }

        if (clearInput) {
            clearInput.addEventListener("change", function () {
                if (!clearInput.checked) {
                    return;
                }
                if (fileInput) {
                    fileInput.value = "";
                }
                if (urlInput) {
                    urlInput.value = "";
                }
                revoke();
                show(fallback);
            });
        }
    }

    document.querySelectorAll(".entity-image-field").forEach(bindField);
})();
