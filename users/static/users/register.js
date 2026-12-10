(function () {
    const form = document.getElementById("register-form");
    if (!form) {
        return;
    }

    const password = document.getElementById("register-password");
    const confirmPassword = document.getElementById("register-confirm");
    if (!password || !confirmPassword) {
        return;
    }

    function updateRule(id, valid) {
        const rule = document.getElementById(id);
        if (!rule) {
            return;
        }
        const icon = rule.querySelector("i");
        rule.classList.toggle("text-success", valid);
        rule.classList.toggle("text-body-secondary", !valid);
        if (icon) {
            icon.className = valid
                ? "fa-solid fa-circle-check me-2"
                : "fa-regular fa-circle me-2";
        }
    }

    function validatePassword() {
        const value = password.value;
        const hasLength = value.length >= 8;
        const hasUppercase = /\p{Lu}/u.test(value);
        const hasNumbers = (value.match(/[0-9]/g) || []).length >= 2;
        const hasSpecial = /[\p{P}\p{S}]/u.test(value);
        const passwordsMatch = value.length > 0 && value === confirmPassword.value;

        updateRule("rule-length", hasLength);
        updateRule("rule-uppercase", hasUppercase);
        updateRule("rule-numbers", hasNumbers);
        updateRule("rule-special", hasSpecial);
        updateRule("rule-match", passwordsMatch);

        const met = [hasLength, hasUppercase, hasNumbers, hasSpecial, passwordsMatch].filter(Boolean).length;
        const count = document.getElementById("password-requirement-count");
        if (count) {
            count.textContent = met + " of 5 requirements met";
        }

        return hasLength && hasUppercase && hasNumbers && hasSpecial && passwordsMatch;
    }

    password.addEventListener("input", validatePassword);
    confirmPassword.addEventListener("input", validatePassword);
    validatePassword();
})();
