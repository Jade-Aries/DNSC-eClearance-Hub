(() => {
    const initSidebar = () => {
        const sidebar = document.querySelector(".app-sidebar");
        const toggle = sidebar?.querySelector(".sidebar-toggle");
        if (!sidebar || !toggle) return;

        const storageKey = "dnsc-sidebar-collapsed";
        const mobileQuery = window.matchMedia("(max-width: 760px)");

        let backdrop = document.querySelector(".mobile-sidebar-backdrop");
        if (!backdrop) {
            backdrop = document.createElement("div");
            backdrop.className = "mobile-sidebar-backdrop";
            backdrop.setAttribute("aria-hidden", "true");
            document.body.appendChild(backdrop);
        }

        const topbar = document.querySelector(".app-topbar");
        let mobileOpenBtn = topbar?.querySelector(".mobile-menu-trigger");
        if (topbar && !mobileOpenBtn) {
            mobileOpenBtn = document.createElement("button");
            mobileOpenBtn.type = "button";
            mobileOpenBtn.className = "mobile-menu-trigger";
            mobileOpenBtn.setAttribute("aria-label", "Open navigation menu");
            mobileOpenBtn.setAttribute("aria-expanded", "false");
            mobileOpenBtn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>';
            topbar.insertBefore(mobileOpenBtn, topbar.firstChild);
        }

        const setMobileOpen = (open) => {
            const active = Boolean(open && mobileQuery.matches);
            document.body.classList.toggle("mobile-sidebar-open", active);
            if (mobileOpenBtn) {
                mobileOpenBtn.setAttribute("aria-expanded", String(active));
            }
            toggle.setAttribute("aria-expanded", String(active));
            toggle.setAttribute("aria-label", "Close navigation menu");
            toggle.title = "Close navigation menu";
        };

        const setDesktopCollapsed = (collapsed) => {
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

        const syncMode = () => {
            if (mobileQuery.matches) {
                document.body.classList.remove("sidebar-collapsed");
                setMobileOpen(false);
            } else {
                setMobileOpen(false);
                setDesktopCollapsed(collapsed);
            }
        };

        syncMode();

        mobileOpenBtn?.addEventListener("click", () => {
            setMobileOpen(!document.body.classList.contains("mobile-sidebar-open"));
        });

        backdrop.addEventListener("click", () => {
            setMobileOpen(false);
        });

        toggle.addEventListener("click", () => {
            if (mobileQuery.matches) {
                setMobileOpen(false);
                return;
            }
            collapsed = !document.body.classList.contains("sidebar-collapsed");
            setDesktopCollapsed(collapsed);
            try {
                localStorage.setItem(storageKey, String(collapsed));
            } catch (error) {
                console.error("Unable to save the sidebar preference.", error);
            }
        });

        sidebar.querySelectorAll(".sidebar-nav a, .sidebar-logout").forEach((link) => {
            link.addEventListener("click", () => {
                if (mobileQuery.matches) {
                    setMobileOpen(false);
                }
            });
        });

        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape" && document.body.classList.contains("mobile-sidebar-open")) {
                setMobileOpen(false);
            }
        });

        if (typeof mobileQuery.addEventListener === "function") {
            mobileQuery.addEventListener("change", syncMode);
        } else if (typeof mobileQuery.addListener === "function") {
            mobileQuery.addListener(syncMode);
        }
    };

    const initNotifications = () => {
        const closeAllPopovers = () => {
            document.querySelectorAll(".topbar-notif-popover").forEach((p) => {
                p.setAttribute("hidden", "");
                p.classList.remove("is-open");
                const listEl = p.querySelector(".topbar-notif-list");
                const detailEl = p.querySelector(".topbar-notif-detail");
                if (listEl) listEl.hidden = false;
                if (detailEl) detailEl.hidden = true;
                if (allEl) allEl.hidden = true;
            });
            document.querySelectorAll(".topbar-notif-btn").forEach((b) => {
                b.setAttribute("aria-expanded", "false");
            });
        };

        document.querySelectorAll(".topbar-notif-wrap").forEach((wrap) => {
            const btn = wrap.querySelector(".topbar-notif-btn");
            const popover = wrap.querySelector(".topbar-notif-popover");
            const badge = wrap.querySelector(".topbar-notif-badge");
            const clearBtn = wrap.querySelector(".topbar-notif-clear");
            const closeBtn = wrap.querySelector(".topbar-notif-close");
            const listEl = wrap.querySelector(".topbar-notif-list");
            const detailEl = wrap.querySelector(".topbar-notif-detail");
            const backBtn = wrap.querySelector(".notif-back-btn");
            if (!btn || !popover || btn.dataset.notifBound === "1") return;
            btn.dataset.notifBound = "1";

            const seeAllLink = wrap.querySelector(".topbar-notif-see-all");
        let allEl = wrap.querySelector(".topbar-notif-all");
        if (!allEl && detailEl?.parentNode) {
            allEl = document.createElement("div");
            allEl.className = "topbar-notif-all";
            allEl.hidden = true;
            detailEl.parentNode.insertBefore(allEl, detailEl.nextSibling);
        }

        const showListView = () => {
            if (listEl) listEl.hidden = false;
            if (detailEl) detailEl.hidden = true;
                if (allEl) allEl.hidden = true;
            if (allEl) allEl.hidden = true;
        };

        const renderAllNotifications = () => {
            if (!allEl || !listEl) return;
            const items = Array.from(listEl.querySelectorAll("li"));
            allEl.innerHTML =
                '<button type="button" class="notif-back-btn notif-all-back">&larr; Back to recent</button>' +
                items
                    .map((li) => {
                        const t = li.dataset.notifTitle || "Notification";
                        const tm = li.dataset.notifTime || "";
                        const d = li.dataset.notifDetail || "";
                        return (
                            '<div class="topbar-notif-all-item">' +
                            '<p class="notif-detail-title"></p>' +
                            '<small class="notif-detail-time"></small>' +
                            '<p class="notif-detail-body"></p>' +
                            "</div>"
                        );
                    })
                    .join("");
            const cards = allEl.querySelectorAll(".topbar-notif-all-item");
            items.forEach((li, idx) => {
                const card = cards[idx];
                if (!card) return;
                card.querySelector(".notif-detail-title").textContent = li.dataset.notifTitle || "Notification";
                card.querySelector(".notif-detail-time").textContent = li.dataset.notifTime || "";
                card.querySelector(".notif-detail-body").textContent = li.dataset.notifDetail || "";
            });
            allEl.querySelector(".notif-all-back")?.addEventListener("click", (e) => {
                e.preventDefault();
                showListView();
            });
        };

        seeAllLink?.addEventListener("click", (e) => {
            e.preventDefault();
            e.stopPropagation();
            if (!allEl) return;
            renderAllNotifications();
            if (listEl) listEl.hidden = true;
            if (detailEl) detailEl.hidden = true;
                if (allEl) allEl.hidden = true;
            allEl.hidden = false;
        });

            btn.addEventListener("click", (e) => {
                e.preventDefault();
                e.stopPropagation();
                const isOpen = !popover.hasAttribute("hidden");
                closeAllPopovers();
                if (!isOpen) {
                    showListView();
                    popover.removeAttribute("hidden");
                    popover.classList.add("is-open");
                    btn.setAttribute("aria-expanded", "true");
                }
            });

            popover.addEventListener("click", (e) => {
                e.stopPropagation();
            });

            clearBtn?.addEventListener("click", (e) => {
                e.preventDefault();
                badge?.classList.add("is-read");
                wrap.querySelectorAll(".topbar-notif-list li").forEach((li) => li.classList.add("is-read"));
            });

            closeBtn?.addEventListener("click", (e) => {
                e.preventDefault();
                closeAllPopovers();
            });

            wrap.querySelectorAll(".notif-view-link").forEach((link) => {
                link.addEventListener("click", (e) => {
                    const item = link.closest("li");
                    if (!item || !detailEl || !listEl) return;
                    e.preventDefault();
                    item.classList.add("is-read");
                    const titleNode = detailEl.querySelector(".notif-detail-title");
                    const timeNode = detailEl.querySelector(".notif-detail-time");
                    const bodyNode = detailEl.querySelector(".notif-detail-body");
                    if (titleNode) titleNode.textContent = item.dataset.notifTitle || "Notification";
                    if (timeNode) timeNode.textContent = item.dataset.notifTime || "";
                    if (bodyNode) bodyNode.textContent = item.dataset.notifDetail || "";
                    listEl.hidden = true;
                    detailEl.hidden = false;
                });
            });

            backBtn?.addEventListener("click", (e) => {
                e.preventDefault();
                showListView();
            });
        });

        if (!document.body.dataset.notifDocBound) {
            document.body.dataset.notifDocBound = "1";
            document.addEventListener("click", (e) => {
                if (!e.target.closest(".topbar-notif-wrap")) {
                    closeAllPopovers();
                }
            });
            document.addEventListener("keydown", (e) => {
                if (e.key === "Escape") {
                    closeAllPopovers();
                }
            });
        }
    };

    const onReady = () => {
        initSidebar();
        initNotifications();
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", onReady, { once: true });
    } else {
        onReady();
    }
})();
