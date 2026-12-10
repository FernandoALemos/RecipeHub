(function () {
    function csrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") || "" : "";
    }

    function setFavoriteState(button, favorite) {
        button.classList.toggle("is-favorite", favorite);
        button.setAttribute("aria-pressed", favorite ? "true" : "false");
        const icon = button.querySelector("i");
        if (icon) {
            icon.classList.toggle("fa-solid", favorite);
            icon.classList.toggle("fa-regular", !favorite);
        }
        const label = button.getAttribute("aria-label") || "";
        if (favorite) {
            button.setAttribute("aria-label", label.replace("Add ", "Remove ").replace(" to favorites", " from favorites"));
        } else {
            button.setAttribute("aria-label", label.replace("Remove ", "Add ").replace(" from favorites", " to favorites"));
        }
        document.querySelectorAll('[data-favorite-toggle][data-favorite-id="' + button.getAttribute("data-favorite-id") + '"]').forEach((other) => {
            if (other === button) {
                return;
            }
            other.classList.toggle("is-favorite", favorite);
            other.setAttribute("aria-pressed", favorite ? "true" : "false");
            const otherIcon = other.querySelector("i");
            if (otherIcon) {
                otherIcon.classList.toggle("fa-solid", favorite);
                otherIcon.classList.toggle("fa-regular", !favorite);
            }
        });
    }

    function askToSignIn() {
        const modal = document.getElementById("loginRequiredModal");
        if (modal && window.bootstrap) {
            window.bootstrap.Modal.getOrCreateInstance(modal).show();
            return;
        }
        window.location.href = "/login/?next=" + encodeURIComponent(window.location.pathname);
    }

    document.querySelectorAll("[data-favorite-toggle]").forEach((button) => {
        button.addEventListener("click", async (event) => {
            event.preventDefault();
            event.stopPropagation();
            if (button.getAttribute("data-favorite-auth") !== "1") {
                askToSignIn();
                return;
            }
            const body = new URLSearchParams();
            body.set("target_type", button.getAttribute("data-favorite-type") || "");
            body.set("target_id", button.getAttribute("data-favorite-id") || "");
            button.disabled = true;
            try {
                const response = await fetch("/favorites/toggle/", {
                    method: "POST",
                    headers: {
                        "X-CSRFToken": csrfToken(),
                        "X-Requested-With": "XMLHttpRequest",
                    },
                    body: body,
                });
                if (response.status === 401) {
                    askToSignIn();
                    return;
                }
                if (!response.ok) {
                    return;
                }
                const payload = await response.json();
                setFavoriteState(button, Boolean(payload.favorite));
                if (!payload.favorite && button.getAttribute("data-favorite-remove-card") === "1") {
                    const card = button.closest("[data-favorite-card]");
                    if (card) {
                        card.remove();
                    }
                }
            } finally {
                button.disabled = false;
            }
        });
    });
})();
