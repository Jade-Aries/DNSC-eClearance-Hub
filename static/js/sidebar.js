(() => {
    const sidebar = document.querySelector(".app-sidebar");
    const toggle = sidebar?.querySelector(".sidebar-toggle");
    if (!sidebar || !toggle) return;

    const storageKey = "dnsc-sidebar-collapsed";
    const setCollapsed = (collapsed) => {
        document.body.classList.toggle("sidebar-collapsed", collapsed);
        toggle.setAttribute("aria-expanded", String(!collapsed));
        toggle.setAttribute("aria-label", collapsed ? "Open sidebar" : "Close sidebar");
        toggle.title = collapsed ? "Open sidebar" : "Close sidebar";
    };

    let collapsed = false;
    try {
        collapsed = localStorage.getItem(storageKey) === "true";
    } catch (error) {
        console.error("Unable to read the sidebar preference.", error);
    }

    setCollapsed(collapsed);
    toggle.addEventListener("click", () => {
        collapsed = !document.body.classList.contains("sidebar-collapsed");
        setCollapsed(collapsed);
        try {
            localStorage.setItem(storageKey, String(collapsed));
        } catch (error) {
            console.error("Unable to save the sidebar preference.", error);
        }
    });
})();
