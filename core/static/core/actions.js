document.addEventListener("DOMContentLoaded", () => {
    if (!window.bootstrap) {
        return;
    }

    document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach((element) => {
        new bootstrap.Tooltip(element);
    });

    const modalElement = document.getElementById("confirmActionModal");
    const title = document.getElementById("confirmActionTitle");
    const body = document.getElementById("confirmActionBody");
    const submit = document.getElementById("confirmActionSubmit");
    if (!modalElement || !title || !body || !submit) {
        return;
    }

    const modal = new bootstrap.Modal(modalElement);
    let pendingForm = null;

    document.querySelectorAll(".js-confirm-action").forEach((button) => {
        button.addEventListener("click", () => {
            const tooltip = bootstrap.Tooltip.getInstance(button);
            if (tooltip) {
                tooltip.hide();
            }
            pendingForm = button.closest("form");
            title.textContent = button.dataset.confirmTitle || "Confirm";
            body.textContent = button.dataset.confirmBody || "";
            submit.textContent = button.dataset.confirmLabel || "Confirm";
            const reactivate = button.dataset.confirmVariant === "reactivate";
            submit.classList.toggle("btn-success", reactivate);
            submit.classList.toggle("btn-danger", !reactivate);
            modal.show();
        });
    });

    submit.addEventListener("click", () => {
        if (pendingForm) {
            pendingForm.submit();
        }
    });
});
