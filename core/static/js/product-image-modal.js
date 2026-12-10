(function () {
    function bindImageForm(form) {
        var preview = form.querySelector("[data-product-image-preview]");
        var fileInput = form.querySelector("[data-product-image-file]");
        var urlInput = form.querySelector("[data-product-image-url]");
        var clearInput = form.querySelector("[data-product-image-clear]");
        var removeButton = form.querySelector("[data-product-image-remove]");
        var dropzone = form.querySelector("[data-product-image-dropzone]");
        var sourceInputs = form.querySelectorAll("[data-product-image-source]");
        var panels = form.querySelectorAll("[data-product-image-panel]");
        var objectUrl = null;

        function fallbackUrl() {
            return preview ? preview.getAttribute("data-fallback-url") || "" : "";
        }

        function revoke() {
            if (objectUrl) {
                URL.revokeObjectURL(objectUrl);
                objectUrl = null;
            }
        }

        function showPreview(url) {
            if (!preview || !url) {
                return;
            }
            preview.setAttribute("src", url);
        }

        function setSource(source) {
            panels.forEach(function (panel) {
                var active = panel.getAttribute("data-product-image-panel") === source;
                panel.hidden = !active;
                panel.classList.toggle("is-active", active);
            });
            if (source === "upload") {
                if (urlInput) {
                    urlInput.value = "";
                }
            } else if (fileInput) {
                fileInput.value = "";
                revoke();
            }
            if (clearInput) {
                clearInput.checked = false;
            }
        }

        sourceInputs.forEach(function (input) {
            input.addEventListener("change", function () {
                if (input.checked) {
                    setSource(input.value);
                }
            });
        });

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
                showPreview(objectUrl);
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
                revoke();
                showPreview(value);
            });
        }

        if (dropzone && fileInput) {
            ["dragenter", "dragover"].forEach(function (eventName) {
                dropzone.addEventListener(eventName, function (event) {
                    event.preventDefault();
                    dropzone.classList.add("is-dragging");
                });
            });
            ["dragleave", "drop"].forEach(function (eventName) {
                dropzone.addEventListener(eventName, function (event) {
                    event.preventDefault();
                    dropzone.classList.remove("is-dragging");
                });
            });
            dropzone.addEventListener("drop", function (event) {
                var files = event.dataTransfer && event.dataTransfer.files;
                if (!files || !files.length) {
                    return;
                }
                fileInput.files = files;
                fileInput.dispatchEvent(new Event("change", { bubbles: true }));
            });
        }

        if (removeButton && clearInput) {
            removeButton.addEventListener("click", function () {
                clearInput.checked = true;
                if (fileInput) {
                    fileInput.value = "";
                }
                if (urlInput) {
                    urlInput.value = "";
                }
                revoke();
                showPreview(fallbackUrl());
            });
        }

        form.addEventListener("submit", function () {
            var selected = form.querySelector("[data-product-image-source]:checked");
            if (clearInput && clearInput.checked) {
                return;
            }
            if (selected && selected.value === "upload" && urlInput) {
                urlInput.value = "";
            }
            if (selected && selected.value === "url" && fileInput) {
                fileInput.value = "";
            }
        });

        form.__productImageApi = {
            reset: function (options) {
                var settings = options || {};
                revoke();
                if (fileInput) {
                    fileInput.value = "";
                }
                if (urlInput) {
                    urlInput.value = settings.imageUrlValue || "";
                }
                if (clearInput) {
                    clearInput.checked = false;
                }
                if (preview) {
                    preview.setAttribute(
                        "data-fallback-url",
                        settings.fallbackUrl || fallbackUrl()
                    );
                    showPreview(settings.previewUrl || fallbackUrl());
                }
                var uploadSource = form.querySelector(
                    '[data-product-image-source][value="upload"]'
                );
                if (uploadSource) {
                    uploadSource.checked = true;
                }
                setSource("upload");
                if (removeButton) {
                    var hasOwn = Boolean(settings.hasOwnImage);
                    removeButton.hidden = !hasOwn;
                    var spacer = form.querySelector("[data-variant-image-remove-spacer]");
                    if (spacer) {
                        spacer.hidden = hasOwn;
                    }
                }
            },
        };

        setSource("upload");
    }

    document.querySelectorAll("[data-product-image-form]").forEach(bindImageForm);

    var variantForm = document.querySelector("[data-variant-image-form]");
    if (!variantForm || !variantForm.__productImageApi) {
        return;
    }

    var label = variantForm.querySelector("[data-variant-image-label]");

    document.querySelectorAll("[data-variant-image-open]").forEach(function (button) {
        button.addEventListener("click", function () {
            var actionUrl = button.getAttribute("data-action-url") || "";
            variantForm.setAttribute("action", actionUrl);
            if (label) {
                var name = button.getAttribute("data-variant-name") || "";
                label.textContent = name ? "Variant: " + name : "";
            }
            variantForm.__productImageApi.reset({
                previewUrl: button.getAttribute("data-preview-url") || "",
                fallbackUrl: button.getAttribute("data-fallback-url") || "",
                imageUrlValue: button.getAttribute("data-image-url-value") || "",
                hasOwnImage: button.getAttribute("data-has-own-image") === "1",
            });
        });
    });
})();
