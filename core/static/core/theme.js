(function () {
    const STORAGE_KEY = "theme";
    const toggle = document.getElementById("themeToggle");

    function normalize(theme) {
        return theme === "dark" ? "dark" : "light";
    }

    function currentTheme() {
        return normalize(document.documentElement.getAttribute("data-bs-theme"));
    }

    function applyTheme(theme) {
        const next = normalize(theme);
        document.documentElement.setAttribute("data-bs-theme", next);
        try {
            localStorage.setItem(STORAGE_KEY, next);
        } catch (error) {
            // Ignore quota / private-mode failures; theme still applies for this page.
        }
        if (toggle) {
            const isDark = next === "dark";
            const icon = toggle.querySelector("i");
            if (icon) {
                icon.classList.toggle("fa-sun", isDark);
                icon.classList.toggle("fa-moon", !isDark);
            }
            toggle.setAttribute(
                "aria-label",
                isDark ? "Switch to light theme" : "Switch to dark theme"
            );
            toggle.setAttribute(
                "title",
                isDark ? "Switch to light theme" : "Switch to dark theme"
            );
        }
    }

    applyTheme(currentTheme());

    if (!toggle) {
        return;
    }

    toggle.addEventListener("click", () => {
        applyTheme(currentTheme() === "dark" ? "light" : "dark");
    });
})();
