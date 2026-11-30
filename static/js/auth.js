"use strict";
const authForm = document.getElementById("authForm");
const confirmation = document.getElementById("confirmPassword");
function checkConfirmation() {
    if (confirmation) confirmation.setCustomValidity(confirmation.value &&
        confirmation.value !== authForm.elements.password.value ? "The two passwords must match." : "");
}
authForm.addEventListener("input", checkConfirmation);
authForm.addEventListener("submit", async event => {
    event.preventDefault();
    const button = authForm.querySelector("button");
    if (button.hasAttribute("aria-disabled")) return;
    button.setAttribute("aria-disabled","true");
    try {
        await apiFetch(authForm.action, {method:"POST", body:JSON.stringify(Object.fromEntries(new FormData(authForm)))});
        window.location.assign("/");
    } catch (error) {
        showToast(error.message, "error");
        button.removeAttribute("aria-disabled");
    }
});
