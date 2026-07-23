document.addEventListener("DOMContentLoaded", () => {
  const repeatToggle = document.getElementById("id_repeat_service");
  if (!repeatToggle) return;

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
});
