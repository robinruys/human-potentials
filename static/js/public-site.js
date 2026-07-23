(() => {
  const menuButton = document.querySelector(".menu-button");
  const navigation = document.querySelector(".site-navigation");

  if (menuButton && navigation) {
    const openLabel = document.getElementById("menu-open-label")?.textContent.trim() || "Menu openen";
    const closeLabel = document.getElementById("menu-close-label")?.textContent.trim() || "Menu sluiten";
    const closeMenu = () => {
      navigation.classList.remove("is-open");
      menuButton.setAttribute("aria-expanded", "false");
      menuButton.setAttribute("aria-label", openLabel);
    };

    menuButton.addEventListener("click", () => {
      const open = navigation.classList.toggle("is-open");
      menuButton.setAttribute("aria-expanded", String(open));
      menuButton.setAttribute("aria-label", open ? closeLabel : openLabel);
    });

    navigation.querySelectorAll("a").forEach((link) => link.addEventListener("click", closeMenu));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeMenu();
    });
  }

  document.querySelectorAll("[data-process-tabs]").forEach((component) => {
    const tabs = [...component.querySelectorAll('[role="tab"]')];
    const panels = tabs.map((tab) => document.getElementById(tab.getAttribute("aria-controls")));

    const activate = (index, moveFocus = false) => {
      tabs.forEach((tab, tabIndex) => {
        const active = tabIndex === index;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
        if (panels[tabIndex]) panels[tabIndex].hidden = !active;
      });
      if (moveFocus) tabs[index].focus();
    };

    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => activate(index));
      tab.addEventListener("keydown", (event) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        let next = index;
        if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
        if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
        if (event.key === "Home") next = 0;
        if (event.key === "End") next = tabs.length - 1;
        activate(next, true);
      });
    });
  });

  const checker = document.getElementById("staffing-checker");
  const checkerResult = document.getElementById("checker-result");
  if (checker && checkerResult) {
    checker.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!checker.reportValidity()) return;
      checkerResult.hidden = false;
      checkerResult.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  }

  const jobseekerForm = document.getElementById("jobseeker-form");
  const applicationResult = document.getElementById("application-result");
  const applicationEmail = document.getElementById("application-email");
  if (jobseekerForm && applicationResult && applicationEmail) {
    jobseekerForm.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!jobseekerForm.reportValidity()) return;
      const data = new FormData(jobseekerForm);
      const lines = [
        "Aanmelding Human Potentials",
        "",
        `Naam: ${data.get("name")}`,
        `Telefoon: ${data.get("phone")}`,
        `Woonplaats: ${data.get("city")}`,
        `Vervoer: ${data.get("transport")}`,
        `Beschikbaar per: ${data.get("available_from")}`,
        `Uren per week: ${data.get("hours")}`,
        `Gewenste sector: ${data.get("sector")}`,
        "",
        "Ervaring:",
        data.get("experience"),
      ];
      applicationEmail.href = `mailto:contact@humanpotentials.nl?subject=${encodeURIComponent("Aanmelding voor werk")}&body=${encodeURIComponent(lines.join("\n"))}`;
      applicationResult.hidden = false;
      applicationResult.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  }
})();
