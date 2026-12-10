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
    const shortMonths = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const letters = ["M", "T", "W", "T", "F", "S", "S"];
    const input = document.querySelector("[data-week-start]");
    const summary = document.querySelector("[data-week-summary]");
    const range = document.querySelector("[data-week-range]");
    const days = document.querySelector("[data-week-days]");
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

    function weekRange(monday) {
        const end = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6);
        const startLabel = shortMonths[monday.getMonth()] + " " + monday.getDate();
        const endLabel = shortMonths[end.getMonth()] + " " + end.getDate();
        if (monday.getFullYear() === end.getFullYear()) {
            return startLabel + " – " + endLabel + ", " + monday.getFullYear();
        }
        return startLabel + ", " + monday.getFullYear() + " – " + endLabel + ", " + end.getFullYear();
    }

    function renderDays(monday) {
        if (!days) {
            return;
        }
        days.replaceChildren();
        letters.forEach((letter, offset) => {
            const current = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + offset);
            const item = document.createElement("li");
            const weekday = document.createElement("span");
            const number = document.createElement("strong");
            weekday.textContent = letter;
            number.textContent = String(current.getDate());
            item.append(weekday, number);
            days.append(item);
        });
    }

    function refresh() {
        const selected = parseIso(input.value);
        if (!selected) {
            summary.textContent = "";
            if (range) {
                range.textContent = "";
            }
            if (days) {
                days.replaceChildren();
            }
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
        if (range) {
            range.textContent = weekRange(monday);
        }
        renderDays(monday);
    }

    input.addEventListener("change", refresh);
    input.addEventListener("input", refresh);
    refresh();
})();
