(function () {
    const months = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ];
    const input = document.querySelector("[data-week-start]");
    const summary = document.querySelector("[data-week-summary]");
    if (!input || !summary) {
        return;
    }

    function parseIso(value) {
        const parts = value.split("-").map(Number);
        if (parts.length !== 3 || parts.some((part) => Number.isNaN(part))) {
            return null;
        }
        return new Date(parts[0], parts[1] - 1, parts[2]);
    }

    function iso(day) {
        const month = String(day.getMonth() + 1).padStart(2, "0");
        const date = String(day.getDate()).padStart(2, "0");
        return day.getFullYear() + "-" + month + "-" + date;
    }

    function period(monday) {
        const end = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6);
        const startLabel = months[monday.getMonth()] + " " + monday.getDate();
        if (monday.getFullYear() === end.getFullYear() && monday.getMonth() === end.getMonth()) {
            return startLabel + "–" + end.getDate() + ", " + monday.getFullYear();
        }
        const endLabel = months[end.getMonth()] + " " + end.getDate();
        if (monday.getFullYear() === end.getFullYear()) {
            return startLabel + "–" + endLabel + ", " + monday.getFullYear();
        }
        return startLabel + ", " + monday.getFullYear() + "–" + endLabel + ", " + end.getFullYear();
    }

    function refresh() {
        const selected = parseIso(input.value);
        if (!selected) {
            summary.textContent = "";
            return;
        }
        const mondayOffset = (selected.getDay() + 6) % 7;
        const monday = new Date(
            selected.getFullYear(),
            selected.getMonth(),
            selected.getDate() - mondayOffset
        );
        const adjusted = iso(monday);
        if (input.value !== adjusted) {
            input.value = adjusted;
        }
        summary.textContent = period(monday);
    }

    input.addEventListener("change", refresh);
    refresh();
})();
