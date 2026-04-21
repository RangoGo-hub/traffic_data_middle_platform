document.addEventListener("DOMContentLoaded", () => {
    const cards = document.querySelectorAll(".domain-card");

    cards.forEach((card) => {
        card.addEventListener("mouseenter", () => {
            cards.forEach((item) => item.classList.remove("is-active"));
            card.classList.add("is-active");
        });
    });
});
