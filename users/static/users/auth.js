(function () {
    document.querySelectorAll("[data-reveal]").forEach((button) => {
        button.addEventListener("click", () => {
            const input = document.getElementById(button.getAttribute("data-reveal"));
            if (!input) {
                return;
            }
            const showing = input.type === "password";
            input.type = showing ? "text" : "password";
            button.setAttribute("aria-pressed", showing ? "true" : "false");
            button.setAttribute("aria-label", showing ? "Hide password" : "Show password");
            const icon = button.querySelector("i");
            if (icon) {
                icon.classList.toggle("fa-eye", !showing);
                icon.classList.toggle("fa-eye-slash", showing);
            }
        });
    });
})();
