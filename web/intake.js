export function initCaseIntake({ createCase, onCreated }) {
  const dialog = document.querySelector("#intake-dialog");
  const form = document.querySelector("#intake-form");
  const trigger = document.querySelector("#add-case-button");
  const cancel = document.querySelector("#cancel-intake");
  const submit = document.querySelector("#submit-intake");
  const error = document.querySelector("#intake-error");
  let saving = false;

  trigger.addEventListener("click", () => {
    error.hidden = true;
    dialog.showModal();
  });
  cancel.addEventListener("click", () => dialog.close());
  dialog.addEventListener("cancel", (event) => {
    if (saving) event.preventDefault();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (saving || !form.reportValidity()) return;
    const values = new FormData(form);
    const file = values.get("html");
    error.hidden = true;
    saving = true;
    submit.disabled = true;
    cancel.disabled = true;
    try {
      if (!(file instanceof File) || !/\.html?$/i.test(file.name) || file.size > 48 * 1024) {
        throw new Error("Select an .html or .htm file of at most 48 KiB.");
      }
      const item = await createCase({
        title: values.get("title"), report: values.get("report"),
        filename: file.name, html: await file.text(),
      });
      dialog.close();
      form.reset();
      onCreated(item);
    } catch (cause) {
      error.textContent = cause.message || "The case could not be added.";
      error.hidden = false;
    } finally {
      saving = false;
      submit.disabled = false;
      cancel.disabled = false;
    }
  });
}
