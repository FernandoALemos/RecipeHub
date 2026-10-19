(function () {
    function parseNav(scriptId) {
        const node = document.getElementById(scriptId);
        if (!node) {
            return null;
        }
        try {
            return JSON.parse(node.textContent);
        } catch (error) {
            return null;
        }
    }

    function buildUrl(nav, paramKey, selectedIds, multi) {
        const params = new URLSearchParams();
        const current = (nav && nav.params) || {};
        Object.keys(current).forEach((key) => {
            if (key === paramKey) {
                return;
            }
            const value = current[key];
            if (
                !value ||
                (key === "status" && value === "all") ||
                (key === "ingredient_match" && value === "all")
            ) {
                return;
            }
            params.set(key, value);
        });

        if (nav) {
            Object.keys(nav).forEach((key) => {
                if (key === "basePath" || key === "params" || key === paramKey) {
                    return;
                }
                if (!Array.isArray(nav[key])) {
                    return;
                }
                nav[key].forEach((id) => {
                    if (id) {
                        params.append(key, id);
                    }
                });
            });
        }

        if (multi) {
            selectedIds.forEach((id) => {
                if (id) {
                    params.append(paramKey, id);
                }
            });
        } else if (selectedIds[0]) {
            params.set(paramKey, selectedIds[0]);
        }

        const basePath = (nav && nav.basePath) || window.location.pathname;
        const query = params.toString();
        return query ? `${basePath}?${query}` : basePath;
    }

    function initModal(modal) {
        const paramKey = modal.dataset.paramKey || "ingredients";
        const nav = parseNav(modal.dataset.navScriptId || "");
        const multi = modal.dataset.multi !== "false";
        const search = modal.querySelector(".filter-modal-search");
        const countNode = modal.querySelector(".filter-modal-count");
        const applyBtn = modal.querySelector(".filter-modal-apply");
        const clearBtn = modal.querySelector(".filter-modal-clear");
        const optionNodes = Array.from(modal.querySelectorAll(".filter-modal-option"));
        const groupNodes = Array.from(modal.querySelectorAll(".filter-modal-group"));

        let selected = new Set();

        function readChecked() {
            return Array.from(
                modal.querySelectorAll(".filter-modal-input:checked")
            ).map((input) => input.value);
        }

        function setCheckedFromSelected() {
            optionNodes.forEach((option) => {
                const input = option.querySelector(".filter-modal-input");
                if (!input) {
                    return;
                }
                input.checked = selected.has(input.value);
            });
        }

        function selectedFromNav() {
            if (!nav) {
                return [];
            }
            if (Array.isArray(nav[paramKey])) {
                return nav[paramKey].slice();
            }
            const single = nav.params && nav.params[paramKey];
            return single ? [single] : [];
        }

        function updateCount() {
            if (!countNode || !search) {
                return;
            }
            const query = search.value.trim();
            if (!query) {
                countNode.hidden = true;
                countNode.textContent = "";
                return;
            }
            const visible = optionNodes.filter((option) => !option.hidden).length;
            countNode.hidden = false;
            countNode.textContent = `${visible} match${visible === 1 ? "" : "es"}`;
        }

        function filterOptions() {
            const needle = (search.value || "").trim().toLowerCase();
            optionNodes.forEach((option) => {
                const name = (option.dataset.name || "").toLowerCase();
                option.hidden = Boolean(needle) && !name.includes(needle);
            });
            groupNodes.forEach((group) => {
                const visible = group.querySelectorAll(
                    ".filter-modal-option:not([hidden])"
                ).length;
                group.hidden = visible === 0;
            });
            updateCount();
        }

        function syncSelectedFromInputs() {
            if (multi) {
                selected = new Set(readChecked());
                return;
            }
            const checked = modal.querySelector(".filter-modal-input:checked");
            selected = new Set(checked ? [checked.value] : []);
        }

        modal.addEventListener("show.bs.modal", () => {
            selected = new Set(selectedFromNav());
            setCheckedFromSelected();
            if (search) {
                search.value = "";
            }
            filterOptions();
        });

        modal.addEventListener("shown.bs.modal", () => {
            if (search) {
                search.focus();
            }
        });

        if (search) {
            search.addEventListener("input", filterOptions);
        }

        modal.addEventListener("change", (event) => {
            if (!event.target.classList.contains("filter-modal-input")) {
                return;
            }
            syncSelectedFromInputs();
        });

        if (clearBtn) {
            clearBtn.addEventListener("click", () => {
                selected = new Set();
                setCheckedFromSelected();
            });
        }

        if (applyBtn) {
            applyBtn.addEventListener("click", () => {
                syncSelectedFromInputs();
                window.location = buildUrl(
                    nav,
                    paramKey,
                    Array.from(selected),
                    multi
                );
            });
        }
    }

    document.querySelectorAll("[data-filter-modal]").forEach(initModal);
})();
