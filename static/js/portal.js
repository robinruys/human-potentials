document.addEventListener("DOMContentLoaded", () => {
  const repeatToggle = document.getElementById("id_repeat_service");
  if (repeatToggle) {
    const conditionalFields = ["id_repeat_weekdays", "id_repeat_until"]
      .map((id) => document.getElementById(id)?.closest(".field"))
      .filter(Boolean);

    const updateRepeatFields = () => {
      conditionalFields.forEach((field) => {
        field.hidden = !repeatToggle.checked;
      });
    };

    repeatToggle.addEventListener("change", updateRepeatFields);
    updateRepeatFields();
  }

  document.querySelectorAll('input[type="datetime-local"], input[type="time"]').forEach((input) => {
    input.classList.add("time-picker-input");
    input.addEventListener("click", () => {
      if (typeof input.showPicker === "function") input.showPicker();
    });
  });

  const durationInput = document.getElementById("id_expected_duration_days");
  if (durationInput && !document.querySelector(".duration-presets")) {
    const presets = document.createElement("div");
    presets.className = "duration-presets";
    presets.setAttribute("aria-label", "Kies verwachte duur");
    [1, 3, 7, 14, 30].forEach((days) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "duration-preset";
      button.textContent = `${days} ${days === 1 ? "dag" : "dagen"}`;
      button.addEventListener("click", () => {
        durationInput.value = days;
        durationInput.dispatchEvent(new Event("change", { bubbles: true }));
      });
      presets.appendChild(button);
    });
    durationInput.insertAdjacentElement("afterend", presets);
  }
});
