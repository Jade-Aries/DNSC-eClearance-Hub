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
        const getUserStorageKey = (wrap) => {
            const userKey = (wrap?.dataset?.notifUser || "guest").trim() || "guest";
            return `dnsc-read-notifications-v2:${userKey}`;
        };

        const loadReadIds = (wrap) => {
            try {
                const raw = localStorage.getItem(getUserStorageKey(wrap));
                const parsed = raw ? JSON.parse(raw) : [];
                return new Set(Array.isArray(parsed) ? parsed : []);
            } catch (err) {
                return new Set();
            }
        };

        const saveReadIds = (wrap, idSet) => {
            try {
                localStorage.setItem(getUserStorageKey(wrap), JSON.stringify(Array.from(idSet)));
            } catch (err) {
                console.error("Unable to save read notifications.", err);
            }
        };

        const getNotifId = (li, index) => {
            const explicitId = (li.dataset.notifId || "").trim();
            if (explicitId) return explicitId;
            const title = (li.dataset.notifTitle || "").trim();
            const time = (li.dataset.notifTime || "").trim();
            return `${index}::${title}::${time}`;
        };

        const syncReadStateToDom = () => {
            document.querySelectorAll(".topbar-notif-wrap").forEach((wrap) => {
                const readIds = loadReadIds(wrap);
                const items = Array.from(wrap.querySelectorAll(".topbar-notif-list li"));
                const badge = wrap.querySelector(".topbar-notif-badge");
                let unreadCount = 0;
                items.forEach((li, idx) => {
                    const id = getNotifId(li, idx);
                    const isRead = readIds.has(id);
                    li.classList.toggle("is-read", isRead);
                    if (!isRead) unreadCount += 1;
                });
                if (badge) {
                    badge.textContent = String(unreadCount);
                    badge.classList.toggle("is-read", unreadCount === 0);
                }
            });
        };

        syncReadStateToDom();

        if (document.documentElement.dataset.notifDelegated === "1") return;
        document.documentElement.dataset.notifDelegated = "1";

        const ensureAllContainer = (wrap, detailEl) => {
            let allEl = wrap.querySelector(".topbar-notif-all");
            if (!allEl && detailEl?.parentNode) {
                allEl = document.createElement("div");
                allEl.className = "topbar-notif-all";
                allEl.hidden = true;
                detailEl.parentNode.insertBefore(allEl, detailEl.nextSibling);
            }
            return allEl;
        };

        const showListView = (wrap) => {
            const listEl = wrap.querySelector(".topbar-notif-list");
            const detailEl = wrap.querySelector(".topbar-notif-detail");
            const allEl = wrap.querySelector(".topbar-notif-all");
            if (listEl) listEl.hidden = false;
            if (detailEl) detailEl.hidden = true;
            if (allEl) allEl.hidden = true;
        };

        const closeAllPopovers = () => {
            document.querySelectorAll(".topbar-notif-wrap").forEach((wrap) => {
                const popover = wrap.querySelector(".topbar-notif-popover");
                const btn = wrap.querySelector(".topbar-notif-btn");
                if (popover) {
                    popover.setAttribute("hidden", "");
                    popover.classList.remove("is-open");
                }
                if (btn) btn.setAttribute("aria-expanded", "false");
                showListView(wrap);
            });
        };

        document.addEventListener("click", (e) => {
            const target = e.target;
            if (!(target instanceof Element)) return;

            const bellBtn = target.closest(".topbar-notif-btn");
            if (bellBtn) {
                e.preventDefault();
                const wrap = bellBtn.closest(".topbar-notif-wrap");
                const popover = wrap?.querySelector(".topbar-notif-popover");
                if (!wrap || !popover) return;
                const willOpen = popover.hasAttribute("hidden");
                closeAllPopovers();
                if (willOpen) {
                    showListView(wrap);
                    popover.removeAttribute("hidden");
                    popover.classList.add("is-open");
                    bellBtn.setAttribute("aria-expanded", "true");
                }
                return;
            }

            const clearBtn = target.closest(".topbar-notif-clear");
            if (clearBtn) {
                e.preventDefault();
                const wrap = clearBtn.closest(".topbar-notif-wrap");
                if (!wrap) return;
                const readIds = loadReadIds(wrap);
                wrap.querySelectorAll(".topbar-notif-list li").forEach((li, idx) => {
                    readIds.add(getNotifId(li, idx));
                });
                saveReadIds(wrap, readIds);
                syncReadStateToDom();
                return;
            }

            const closeBtn = target.closest(".topbar-notif-close");
            if (closeBtn) {
                e.preventDefault();
                closeAllPopovers();
                return;
            }

            const viewLink = target.closest(".notif-view-link");
            if (viewLink) {
                e.preventDefault();
                const wrap = viewLink.closest(".topbar-notif-wrap");
                const item = viewLink.closest("li");
                const listEl = wrap?.querySelector(".topbar-notif-list");
                const detailEl = wrap?.querySelector(".topbar-notif-detail");
                if (!wrap || !item || !listEl || !detailEl) return;
                const allListItems = Array.from(wrap.querySelectorAll(".topbar-notif-list li"));
                const itemIdx = allListItems.indexOf(item);
                const readIds = loadReadIds(wrap);
                readIds.add(getNotifId(item, Math.max(0, itemIdx)));
                saveReadIds(wrap, readIds);
                syncReadStateToDom();
                const titleNode = detailEl.querySelector(".notif-detail-title");
                const timeNode = detailEl.querySelector(".notif-detail-time");
                const bodyNode = detailEl.querySelector(".notif-detail-body");
                const actionNode = detailEl.querySelector(".notif-detail-action-link");
                if (titleNode) titleNode.textContent = item.dataset.notifTitle || "Notification";
                if (timeNode) timeNode.textContent = item.dataset.notifTime || "";
                if (bodyNode) bodyNode.textContent = item.dataset.notifDetail || "";
                if (actionNode) {
                    const actionUrl = (item.dataset.notifUrl || "").trim();
                    const actionLabel = (item.dataset.notifActionLabel || "").trim();
                    if (actionUrl && actionUrl !== "#" && actionLabel) {
                        actionNode.href = actionUrl;
                        actionNode.textContent = `${actionLabel} →`;
                        actionNode.hidden = false;
                    } else {
                        actionNode.hidden = true;
                    }
                }
                listEl.hidden = true;
                detailEl.hidden = false;
                return;
            }

            const backBtn = target.closest(".notif-back-btn");
            if (backBtn) {
                e.preventDefault();
                const wrap = backBtn.closest(".topbar-notif-wrap");
                if (wrap) showListView(wrap);
                return;
            }

            const seeAllLink = target.closest(".topbar-notif-see-all");
            if (seeAllLink) {
                e.preventDefault();
                const wrap = seeAllLink.closest(".topbar-notif-wrap");
                const listEl = wrap?.querySelector(".topbar-notif-list");
                const detailEl = wrap?.querySelector(".topbar-notif-detail");
                if (!wrap || !listEl) return;
                const allEl = ensureAllContainer(wrap, detailEl);
                if (!allEl) return;
                const items = Array.from(listEl.querySelectorAll("li"));
                const readIds = loadReadIds(wrap);
                items.forEach((li, idx) => readIds.add(getNotifId(li, idx)));
                saveReadIds(wrap, readIds);
                syncReadStateToDom();
                allEl.innerHTML =
                    '<button type="button" class="notif-back-btn notif-all-back">&larr; Back to notifications</button>' +
                    items
                        .map(
                            () =>
                                '<div class="topbar-notif-all-item">' +
                                '<p class="notif-detail-title"></p>' +
                                '<small class="notif-detail-time"></small>' +
                                '<p class="notif-detail-body"></p>' +
                                '<a href="#" class="notif-detail-action-link" hidden></a>' +
                                "</div>"
                        )
                        .join("");
                const cards = allEl.querySelectorAll(".topbar-notif-all-item");
                items.forEach((li, idx) => {
                    const card = cards[idx];
                    if (!card) return;
                    card.querySelector(".notif-detail-title").textContent = li.dataset.notifTitle || "Notification";
                    card.querySelector(".notif-detail-time").textContent = li.dataset.notifTime || "";
                    card.querySelector(".notif-detail-body").textContent = li.dataset.notifDetail || "";
                    const aLink = card.querySelector(".notif-detail-action-link");
                    const u = (li.dataset.notifUrl || "").trim();
                    const lbl = (li.dataset.notifActionLabel || "").trim();
                    if (aLink && u && u !== "#" && lbl) {
                        aLink.href = u;
                        aLink.textContent = `${lbl} →`;
                        aLink.hidden = false;
                    }
                });
                listEl.hidden = true;
                if (detailEl) detailEl.hidden = true;
                allEl.hidden = false;
                return;
            }

            if (!target.closest(".topbar-notif-wrap")) {
                closeAllPopovers();
            }
        });

        document.addEventListener("keydown", (e) => {
            if (e.key === "Escape") {
                closeAllPopovers();
            }
        });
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
