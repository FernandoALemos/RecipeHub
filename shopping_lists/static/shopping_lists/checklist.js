(function () {
    document.querySelectorAll("[data-shop-toggle]").forEach((input) => {
        input.addEventListener("change", () => {
            if (input.form) {
                input.form.submit();
            }
        });
    });

    const printButton = document.querySelector("[data-shop-print]");
    if (printButton) {
        printButton.addEventListener("click", () => window.print());
    }
})();
