(function () {
    var form = document.querySelector("[data-profile-image-form]");
    if (!form) {
        return;
    }

    var frame = form.querySelector("[data-profile-image-preview-frame]");
    var fileInput = form.querySelector("[data-profile-image-file]");
    var clearInput = form.querySelector("[data-profile-image-clear]");
    var removeButton = form.querySelector("[data-profile-image-remove]");
    var dropzone = form.querySelector("[data-profile-image-dropzone]");
    var objectUrl = null;

    function revoke() {
        if (objectUrl) {
            URL.revokeObjectURL(objectUrl);
            objectUrl = null;
        }
    }

    function showFallback() {
        if (!frame) {
            return;
        }
        revoke();
        var mode = frame.getAttribute("data-avatar-mode") || "generic";
        var initials = frame.getAttribute("data-initials") || "";
        frame.innerHTML = "";
        if (mode === "initials" && initials) {
            var initialsEl = document.createElement("span");
            initialsEl.className = "profile-image-preview-initials";
            initialsEl.setAttribute("data-profile-image-fallback", "");
            initialsEl.textContent = initials;
            frame.appendChild(initialsEl);
            return;
        }
        var generic = document.createElement("span");
        generic.className = "profile-image-preview-generic";
        generic.setAttribute("data-profile-image-fallback", "");
        generic.innerHTML = '<i class="fa-solid fa-user" aria-hidden="true"></i>';
        frame.appendChild(generic);
    }

    function showPreview(url) {
        if (!frame || !url) {
            return;
        }
        var img = frame.querySelector("[data-profile-image-preview]");
        if (!img) {
            frame.innerHTML = "";
            img = document.createElement("img");
            img.setAttribute("data-profile-image-preview", "");
            img.alt = "Profile photo preview";
            frame.appendChild(img);
        }
        img.setAttribute("src", url);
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
            showPreview(objectUrl);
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
            showFallback();
        });
    }
})();
